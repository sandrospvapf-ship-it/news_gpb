from __future__ import annotations

import json

from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError

from database.db import Base, DATABASE_URL, engine, get_db_session
from database.models import (
    ExecucaoMonitoramento,
    Fonte,
    MunicipioMonitorado,
    Noticia,
    OcorrenciaTermoNoticia,
    PalavraChaveMonitorada,
    TemaMonitorado,
    TipoFonte,
    TextoExtraido,
    UrlProcessada,
)
from database.repositories import sincronizar_tipos_fonte_catalogo
from database.seed import seed_fontes, seed_municipios, seed_temas_palavras_chave
from services.summary_service import gerar_resumo_extrativo
from validators.text_normalizer import normalizar_texto


def _carregar_json(valor: str | None, padrao):
    if not valor:
        return padrao
    try:
        return json.loads(valor)
    except json.JSONDecodeError:
        return padrao


def _gerar_resumo_texto(
    texto: str | None,
    titulo: str | None = None,
    subtitulo: str | None = None,
    limite: int = 500,
) -> str:
    return gerar_resumo_extrativo(
        texto,
        titulo=titulo,
        subtitulo=subtitulo,
        limite=limite,
    )


def _calcular_score_relevancia(
    municipios: list,
    temas: dict,
    palavras: list,
) -> int:
    score = len(municipios) * 10
    score += len([tema for tema, itens in temas.items() if itens]) * 5
    for palavra in palavras:
        if isinstance(palavra, dict):
            try:
                score += int(palavra.get("peso", 1))
            except (TypeError, ValueError):
                score += 1
        else:
            score += 1
    return score


def _obter_ocorrencia_existente(
    session,
    noticia_id: int,
    tipo_ocorrencia: str,
    termo_normalizado: str | None,
    tema: str | None,
    municipio: str | None,
):
    query = session.query(OcorrenciaTermoNoticia).filter(
        OcorrenciaTermoNoticia.noticia_id == noticia_id,
        OcorrenciaTermoNoticia.tipo_ocorrencia == tipo_ocorrencia,
        OcorrenciaTermoNoticia.termo_normalizado == termo_normalizado,
    )
    if tema is None:
        query = query.filter(OcorrenciaTermoNoticia.tema.is_(None))
    else:
        query = query.filter(OcorrenciaTermoNoticia.tema == tema)
    if municipio is None:
        query = query.filter(OcorrenciaTermoNoticia.municipio.is_(None))
    else:
        query = query.filter(OcorrenciaTermoNoticia.municipio == municipio)
    return query.first()


def _salvar_ocorrencia_se_necessario(
    session,
    noticia_id: int,
    tipo_ocorrencia: str,
    termo: str,
    termo_normalizado: str | None = None,
    tema: str | None = None,
    municipio: str | None = None,
    peso: int = 1,
) -> bool:
    termo_normalizado_final = termo_normalizado or normalizar_texto(termo)
    if _obter_ocorrencia_existente(
        session,
        noticia_id,
        tipo_ocorrencia,
        termo_normalizado_final,
        tema,
        municipio,
    ):
        return False

    session.add(
        OcorrenciaTermoNoticia(
            noticia_id=noticia_id,
            tipo_ocorrencia=tipo_ocorrencia,
            termo=termo,
            termo_normalizado=termo_normalizado_final,
            tema=tema,
            municipio=municipio,
            peso=peso,
        )
    )
    return True


def _preencher_noticias_existentes_fase7(session) -> int:
    """Enriquece noticias salvas antes da Fase 7 sem duplicar ocorrencias."""
    ocorrencias_novas = 0
    noticias = session.query(Noticia).all()

    for noticia in noticias:
        municipios = _carregar_json(noticia.municipios_encontrados, [])
        temas = _carregar_json(noticia.temas_encontrados, {})
        palavras = _carregar_json(noticia.palavras_chave_encontradas, [])
        texto = noticia.texto or ""

        resumo_extrativo = _gerar_resumo_texto(
            texto,
            titulo=noticia.titulo,
            subtitulo=noticia.subtitulo,
        )
        if resumo_extrativo and noticia.texto_resumo != resumo_extrativo:
            noticia.texto_resumo = resumo_extrativo
        if noticia.texto_tamanho is None:
            noticia.texto_tamanho = len(texto)
        if not noticia.quantidade_municipios and isinstance(municipios, list):
            noticia.quantidade_municipios = len(municipios)
        if not noticia.quantidade_temas and isinstance(temas, dict):
            noticia.quantidade_temas = len(
                [tema for tema, itens in temas.items() if itens]
            )
        if not noticia.quantidade_palavras_chave and isinstance(palavras, list):
            noticia.quantidade_palavras_chave = len(palavras)
        if not noticia.score_relevancia and isinstance(temas, dict):
            noticia.score_relevancia = _calcular_score_relevancia(
                municipios if isinstance(municipios, list) else [],
                temas,
                palavras if isinstance(palavras, list) else [],
            )
        if noticia.url_processada_id is None:
            url_processada = (
                session.query(UrlProcessada)
                .filter(UrlProcessada.url == noticia.url)
                .first()
            )
            if url_processada:
                noticia.url_processada_id = url_processada.id
        if noticia.texto_extraido_id is None:
            texto_extraido = (
                session.query(TextoExtraido)
                .filter(TextoExtraido.url == noticia.url)
                .first()
            )
            if texto_extraido:
                noticia.texto_extraido_id = texto_extraido.id

        if isinstance(municipios, list):
            for municipio in municipios:
                if isinstance(municipio, dict):
                    nome = municipio.get("nome") or municipio.get("termo_encontrado")
                    termo_normalizado = municipio.get("termo_encontrado")
                else:
                    nome = str(municipio)
                    termo_normalizado = normalizar_texto(nome)
                if nome and _salvar_ocorrencia_se_necessario(
                    session,
                    noticia.id,
                    "municipio",
                    nome,
                    termo_normalizado=termo_normalizado,
                    municipio=nome,
                ):
                    ocorrencias_novas += 1

        if isinstance(temas, dict):
            for tema, itens in temas.items():
                if itens and _salvar_ocorrencia_se_necessario(
                    session,
                    noticia.id,
                    "tema",
                    tema,
                    termo_normalizado=normalizar_texto(tema),
                    tema=tema,
                    peso=len(itens),
                ):
                    ocorrencias_novas += 1

        if isinstance(palavras, list):
            for palavra in palavras:
                if isinstance(palavra, dict):
                    termo = palavra.get("termo") or palavra.get("termo_encontrado")
                    termo_normalizado = palavra.get("termo_encontrado")
                    tema = palavra.get("tema")
                    peso = palavra.get("peso", 1)
                else:
                    termo = str(palavra)
                    termo_normalizado = normalizar_texto(termo)
                    tema = None
                    peso = 1
                if termo and _salvar_ocorrencia_se_necessario(
                    session,
                    noticia.id,
                    "palavra_chave",
                    termo,
                    termo_normalizado=termo_normalizado,
                    tema=tema,
                    peso=peso,
                ):
                    ocorrencias_novas += 1

    session.commit()
    return ocorrencias_novas


def _preencher_slugs_noticias(session) -> int:
    from services.slug_service import gerar_slug_unico

    noticias = (
        session.query(Noticia)
        .filter(Noticia.slug.is_(None))
        .order_by(Noticia.id)
        .all()
    )
    for noticia in noticias:
        noticia.slug = gerar_slug_unico(
            session,
            noticia.titulo or noticia.subtitulo,
            noticia.url,
            noticia_id=noticia.id,
        )
        session.flush()
    session.commit()
    return len(noticias)


def _aplicar_ajustes_sqlite_fase2() -> None:
    """Aplica ajustes simples sem apagar dados de bancos SQLite ja existentes."""
    if not DATABASE_URL.startswith("sqlite"):
        return

    inspector = inspect(engine)
    tabelas = set(inspector.get_table_names())

    with engine.begin() as connection:
        if "fontes" in tabelas:
            colunas_fontes = {
                coluna["name"] for coluna in inspector.get_columns("fontes")
            }
            if "confiabilidade_fonte" not in colunas_fontes:
                connection.execute(
                    text("ALTER TABLE fontes ADD COLUMN confiabilidade_fonte VARCHAR(50)")
                )

        if "tipos_fonte" in tabelas:
            colunas_tipos_fonte = {
                coluna["name"] for coluna in inspector.get_columns("tipos_fonte")
            }
            if "ativo" not in colunas_tipos_fonte:
                connection.execute(
                    text(
                        "ALTER TABLE tipos_fonte ADD COLUMN ativo "
                        "BOOLEAN DEFAULT 1 NOT NULL"
                    )
                )

        if "noticias" in tabelas:
            colunas_noticias = {
                coluna["name"] for coluna in inspector.get_columns("noticias")
            }
            colunas_fase7 = {
                "texto_resumo": "ALTER TABLE noticias ADD COLUMN texto_resumo TEXT",
                "texto_tamanho": "ALTER TABLE noticias ADD COLUMN texto_tamanho INTEGER",
                "url_processada_id": (
                    "ALTER TABLE noticias ADD COLUMN url_processada_id INTEGER"
                ),
                "texto_extraido_id": (
                    "ALTER TABLE noticias ADD COLUMN texto_extraido_id INTEGER"
                ),
                "quantidade_municipios": (
                    "ALTER TABLE noticias ADD COLUMN quantidade_municipios "
                    "INTEGER DEFAULT 0 NOT NULL"
                ),
                "quantidade_temas": (
                    "ALTER TABLE noticias ADD COLUMN quantidade_temas "
                    "INTEGER DEFAULT 0 NOT NULL"
                ),
                "quantidade_palavras_chave": (
                    "ALTER TABLE noticias ADD COLUMN quantidade_palavras_chave "
                    "INTEGER DEFAULT 0 NOT NULL"
                ),
                "score_relevancia": (
                    "ALTER TABLE noticias ADD COLUMN score_relevancia "
                    "INTEGER DEFAULT 0 NOT NULL"
                ),
                "revisada": (
                    "ALTER TABLE noticias ADD COLUMN revisada "
                    "BOOLEAN DEFAULT 0 NOT NULL"
                ),
                "observacao": "ALTER TABLE noticias ADD COLUMN observacao TEXT",
            }
            for coluna, sql in colunas_fase7.items():
                if coluna not in colunas_noticias:
                    connection.execute(text(sql))
            if "slug" not in colunas_noticias:
                connection.execute(
                    text("ALTER TABLE noticias ADD COLUMN slug VARCHAR(200)")
                )

        # Indices adicionados na Fase 2 para bancos que ja existiam na Fase 1.
        indices = [
            "CREATE INDEX IF NOT EXISTS ix_urls_processadas_status "
            "ON urls_processadas (status)",
            "CREATE INDEX IF NOT EXISTS ix_noticias_data_publicacao "
            "ON noticias (data_publicacao)",
            "CREATE INDEX IF NOT EXISTS ix_noticias_data_coleta "
            "ON noticias (data_coleta)",
            "CREATE INDEX IF NOT EXISTS ix_noticias_hash_conteudo "
            "ON noticias (hash_conteudo)",
            "CREATE INDEX IF NOT EXISTS ix_noticias_fonte_id "
            "ON noticias (fonte_id)",
            "CREATE INDEX IF NOT EXISTS ix_noticias_url_processada_id "
            "ON noticias (url_processada_id)",
            "CREATE INDEX IF NOT EXISTS ix_noticias_texto_extraido_id "
            "ON noticias (texto_extraido_id)",
            "CREATE INDEX IF NOT EXISTS ix_noticias_score_relevancia "
            "ON noticias (score_relevancia)",
            "CREATE INDEX IF NOT EXISTS ix_noticias_revisada "
            "ON noticias (revisada)",
            "CREATE UNIQUE INDEX IF NOT EXISTS ix_noticias_slug "
            "ON noticias (slug)",
            "CREATE INDEX IF NOT EXISTS ix_ocorrencias_termos_noticias_noticia_id "
            "ON ocorrencias_termos_noticias (noticia_id)",
            "CREATE INDEX IF NOT EXISTS ix_ocorrencias_termos_noticias_tipo_ocorrencia "
            "ON ocorrencias_termos_noticias (tipo_ocorrencia)",
            "CREATE INDEX IF NOT EXISTS ix_ocorrencias_termos_noticias_termo_normalizado "
            "ON ocorrencias_termos_noticias (termo_normalizado)",
            "CREATE INDEX IF NOT EXISTS ix_ocorrencias_termos_noticias_tema "
            "ON ocorrencias_termos_noticias (tema)",
            "CREATE INDEX IF NOT EXISTS ix_ocorrencias_termos_noticias_municipio "
            "ON ocorrencias_termos_noticias (municipio)",
            "CREATE INDEX IF NOT EXISTS ix_execucoes_monitoramento_tipo_execucao "
            "ON execucoes_monitoramento (tipo_execucao)",
            "CREATE INDEX IF NOT EXISTS ix_execucoes_monitoramento_status "
            "ON execucoes_monitoramento (status)",
            "CREATE INDEX IF NOT EXISTS ix_execucoes_monitoramento_data_inicio "
            "ON execucoes_monitoramento (data_inicio)",
        ]
        for sql in indices:
            connection.execute(text(sql))


def init_db() -> None:
    """Cria tabelas e carrega fontes iniciais sem apagar dados existentes."""
    try:
        Base.metadata.create_all(bind=engine)
        _aplicar_ajustes_sqlite_fase2()

        with get_db_session() as session:
            fontes_inseridas = seed_fontes(session)
            tipos_fonte_inseridos = sincronizar_tipos_fonte_catalogo(session)
            municipios_inseridos = seed_municipios(session)
            resultado_palavras = seed_temas_palavras_chave(session)
            ocorrencias_inseridas = _preencher_noticias_existentes_fase7(session)
            slugs_inseridos = _preencher_slugs_noticias(session)

            total_fontes = session.query(Fonte).count()
            total_tipos_fonte = session.query(TipoFonte).count()
            total_municipios = session.query(MunicipioMonitorado).count()
            total_temas = session.query(TemaMonitorado).count()
            total_palavras = session.query(PalavraChaveMonitorada).count()
            total_urls = session.query(UrlProcessada).count()
            total_textos = session.query(TextoExtraido).count()
            total_noticias = session.query(Noticia).count()
            total_ocorrencias = session.query(OcorrenciaTermoNoticia).count()
            total_execucoes = session.query(ExecucaoMonitoramento).count()

        print("Banco de dados inicializado com sucesso.")
        print(f"Fontes novas inseridas: {fontes_inseridas}.")
        print(f"Tipos de fonte novos inseridos: {tipos_fonte_inseridos}.")
        print(f"Municipios novos inseridos: {municipios_inseridos}.")
        print(f"Temas novos inseridos: {resultado_palavras['temas_novos']}.")
        print(
            "Palavras-chave novas inseridas: "
            f"{resultado_palavras['palavras_novas']}."
        )
        print(f"Ocorrencias novas inseridas: {ocorrencias_inseridas}.")
        print(f"Slugs de noticias inseridos: {slugs_inseridos}.")
        print(f"Total de fontes cadastradas: {total_fontes}.")
        print(f"Total de tipos de fonte cadastrados: {total_tipos_fonte}.")
        print(f"Total de municipios cadastrados: {total_municipios}.")
        print(f"Total de temas cadastrados: {total_temas}.")
        print(f"Total de palavras-chave cadastradas: {total_palavras}.")
        print(f"Total de URLs processadas: {total_urls}.")
        print(f"Total de textos extraidos: {total_textos}.")
        print(f"Total de noticias salvas: {total_noticias}.")
        print(f"Total de ocorrencias de termos: {total_ocorrencias}.")
        print(f"Total de execucoes de monitoramento: {total_execucoes}.")
    except SQLAlchemyError as exc:
        print(f"Erro ao inicializar o banco de dados: {exc}")
        raise


def reset_db(confirmacao: bool = False) -> None:
    """Apaga e recria as tabelas somente com confirmacao explicita."""
    if not confirmacao:
        print(
            "Reset nao executado. Para apagar e recriar o banco em desenvolvimento, "
            "chame reset_db(confirmacao=True)."
        )
        return

    try:
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)

        with get_db_session() as session:
            fontes_inseridas = seed_fontes(session)
            tipos_fonte_inseridos = sincronizar_tipos_fonte_catalogo(session)
            municipios_inseridos = seed_municipios(session)
            resultado_palavras = seed_temas_palavras_chave(session)

        print("Banco de dados recriado com sucesso.")
        print(f"Fontes inseridas apos reset: {fontes_inseridas}.")
        print(f"Tipos de fonte inseridos apos reset: {tipos_fonte_inseridos}.")
        print(f"Municipios inseridos apos reset: {municipios_inseridos}.")
        print(f"Temas inseridos apos reset: {resultado_palavras['temas_novos']}.")
        print(
            "Palavras-chave inseridas apos reset: "
            f"{resultado_palavras['palavras_novas']}."
        )
    except SQLAlchemyError as exc:
        print(f"Erro ao resetar o banco de dados: {exc}")
        raise
