from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config.date_filter import (
    converter_para_datetime,
    data_publicacao_permitida,
    motivo_data_antiga,
    obter_data_minima_publicacao,
)
from database.models import Fonte, Noticia, TextoExtraido, UrlProcessada
from database.repositories import (
    atualizar_status_url,
    listar_noticias_relevantes,
    listar_ocorrencias_por_noticia,
    obter_noticia_por_id,
    salvar_noticia,
    salvar_ocorrencia_termo_noticia,
)
from services.summary_service import gerar_resumo_extrativo
from validators.text_normalizer import normalizar_texto


@dataclass
class ResultadoTextoIrrelevante:
    id: int
    fonte: Fonte | None
    fonte_id: int
    url: str
    titulo: str | None
    subtitulo: str | None
    autor: str | None
    data_publicacao: datetime | None
    data_coleta: datetime | None
    texto: str
    municipios_encontrados: str | None
    temas_encontrados: str | None
    palavras_chave_encontradas: str | None
    tipo_fonte: str | None
    orgao_oficial: str | None
    texto_resumo: str | None
    score_relevancia: int
    revisada: bool
    observacao: str | None
    url_processada: UrlProcessada | None
    consulta_somente_leitura: bool = True
    consulta_status: str = "processada_irrelevante"


def _carregar_json(valor: str | None, padrao):
    if not valor:
        return padrao
    try:
        return json.loads(valor)
    except json.JSONDecodeError:
        return padrao


def gerar_resumo_texto(
    texto: str | None,
    limite: int = 500,
    titulo: str | None = None,
    subtitulo: str | None = None,
) -> str:
    """Gera o resumo oficial do sistema usando tecnica extrativa em Python."""
    return gerar_resumo_extrativo(
        texto,
        titulo=titulo,
        subtitulo=subtitulo,
        limite=limite,
    )


def calcular_score_relevancia(
    municipios_encontrados: list,
    temas_encontrados: dict,
    palavras_chave_encontradas: list,
) -> int:
    """Calcula uma pontuacao simples baseada nos termos que justificaram a noticia."""
    score = 0
    score += len(municipios_encontrados) * 10
    score += len([tema for tema, itens in temas_encontrados.items() if itens]) * 5

    for palavra in palavras_chave_encontradas:
        try:
            score += int(palavra.get("peso", 1))
        except (TypeError, ValueError):
            score += 1

    return score


def preparar_dados_noticia_relevante(
    texto_extraido,
    resultado_validacao: dict,
) -> dict[str, Any]:
    """Monta o dicionario completo que sera persistido em noticias."""
    texto = texto_extraido.texto_limpo or texto_extraido.texto or ""
    fonte = texto_extraido.fonte
    municipios = resultado_validacao.get("municipios_encontrados", [])
    temas = resultado_validacao.get("temas_encontrados", {})
    palavras = resultado_validacao.get("palavras_chave_encontradas", [])

    return {
        "fonte_id": texto_extraido.fonte_id,
        "url": texto_extraido.url,
        "titulo": texto_extraido.titulo,
        "subtitulo": texto_extraido.subtitulo,
        "autor": texto_extraido.autor,
        "data_publicacao": texto_extraido.data_publicacao,
        "data_coleta": datetime.utcnow(),
        "texto": texto,
        "municipios_encontrados": json.dumps(municipios, ensure_ascii=False),
        "temas_encontrados": json.dumps(temas, ensure_ascii=False),
        "palavras_chave_encontradas": json.dumps(palavras, ensure_ascii=False),
        "hash_conteudo": texto_extraido.hash_conteudo,
        "tipo_fonte": fonte.tipo_fonte if fonte else None,
        "orgao_oficial": fonte.orgao if fonte else None,
        "confiabilidade_fonte": fonte.confiabilidade_fonte if fonte else None,
        "texto_resumo": gerar_resumo_texto(
            texto,
            titulo=texto_extraido.titulo,
            subtitulo=texto_extraido.subtitulo,
        ),
        "texto_tamanho": len(texto),
        "url_processada_id": texto_extraido.url_processada_id,
        "texto_extraido_id": texto_extraido.id,
        "quantidade_municipios": len(municipios),
        "quantidade_temas": len([tema for tema, itens in temas.items() if itens]),
        "quantidade_palavras_chave": len(palavras),
        "score_relevancia": calcular_score_relevancia(municipios, temas, palavras),
    }


def salvar_noticia_relevante_com_ocorrencias(
    session: Session,
    texto_extraido,
    resultado_validacao: dict,
):
    """Salva a noticia relevante e registra os termos que justificaram a selecao."""
    if not data_publicacao_permitida(texto_extraido.data_publicacao):
        raise ValueError(motivo_data_antiga(texto_extraido.data_publicacao))

    dados_noticia = preparar_dados_noticia_relevante(
        texto_extraido,
        resultado_validacao,
    )
    noticia = salvar_noticia(session, dados_noticia)

    municipios = resultado_validacao.get("municipios_encontrados", [])
    temas = resultado_validacao.get("temas_encontrados", {})
    palavras = resultado_validacao.get("palavras_chave_encontradas", [])

    for municipio in municipios:
        nome = municipio.get("nome") or municipio.get("termo_encontrado") or ""
        if not nome:
            continue
        salvar_ocorrencia_termo_noticia(
            session,
            noticia_id=noticia.id,
            tipo_ocorrencia="municipio",
            termo=nome,
            termo_normalizado=municipio.get("termo_encontrado")
            or normalizar_texto(nome),
            municipio=nome,
        )

    for tema, itens in temas.items():
        if not itens:
            continue
        salvar_ocorrencia_termo_noticia(
            session,
            noticia_id=noticia.id,
            tipo_ocorrencia="tema",
            termo=tema,
            termo_normalizado=normalizar_texto(tema),
            tema=tema,
            peso=len(itens),
        )

    for palavra in palavras:
        termo = palavra.get("termo") or palavra.get("termo_encontrado") or ""
        if not termo:
            continue
        salvar_ocorrencia_termo_noticia(
            session,
            noticia_id=noticia.id,
            tipo_ocorrencia="palavra_chave",
            termo=termo,
            termo_normalizado=palavra.get("termo_encontrado")
            or normalizar_texto(termo),
            tema=palavra.get("tema"),
            peso=palavra.get("peso", 1),
        )

    return noticia


def salvar_texto_extraido_como_noticia_manual(
    session: Session,
    texto_extraido,
    revisada: bool = False,
    subtitulo: str | None = None,
    texto_resumo: str | None = None,
    score_relevancia: int | None = None,
    observacao: str | None = None,
):
    """Promove um texto extraido para noticia relevante por decisao manual."""
    if not data_publicacao_permitida(texto_extraido.data_publicacao):
        raise ValueError(motivo_data_antiga(texto_extraido.data_publicacao))

    texto = texto_extraido.texto_limpo or texto_extraido.texto or ""
    fonte = texto_extraido.fonte
    # O parametro texto_resumo e mantido por compatibilidade com chamadas antigas,
    # mas o resumo oficial do sistema e sempre gerado pelo resumidor extrativo.
    resumo = gerar_resumo_texto(
        texto,
        titulo=texto_extraido.titulo,
        subtitulo=texto_extraido.subtitulo,
    )

    dados_noticia = {
        "fonte_id": texto_extraido.fonte_id,
        "url": texto_extraido.url,
        "titulo": texto_extraido.titulo,
        "subtitulo": subtitulo if subtitulo is not None else texto_extraido.subtitulo,
        "autor": texto_extraido.autor,
        "data_publicacao": texto_extraido.data_publicacao,
        "data_coleta": datetime.utcnow(),
        "texto": texto,
        "municipios_encontrados": json.dumps([], ensure_ascii=False),
        "temas_encontrados": json.dumps({}, ensure_ascii=False),
        "palavras_chave_encontradas": json.dumps([], ensure_ascii=False),
        "hash_conteudo": texto_extraido.hash_conteudo,
        "tipo_fonte": fonte.tipo_fonte if fonte else None,
        "orgao_oficial": fonte.orgao if fonte else None,
        "confiabilidade_fonte": fonte.confiabilidade_fonte if fonte else None,
        "texto_resumo": resumo,
        "texto_tamanho": len(texto),
        "url_processada_id": texto_extraido.url_processada_id,
        "texto_extraido_id": texto_extraido.id,
        "quantidade_municipios": 0,
        "quantidade_temas": 0,
        "quantidade_palavras_chave": 0,
        "score_relevancia": max(0, int(score_relevancia or 0)),
        "revisada": bool(revisada),
        "observacao": observacao,
    }

    noticia = salvar_noticia(session, dados_noticia)

    if noticia.url == texto_extraido.url:
        if revisada:
            noticia.revisada = True
        if subtitulo is not None:
            noticia.subtitulo = subtitulo.strip() or None
        noticia.texto_resumo = resumo
        if score_relevancia is not None:
            noticia.score_relevancia = max(0, int(score_relevancia))
        if observacao is not None:
            noticia.observacao = observacao.strip() or None
        session.commit()
        session.refresh(noticia)

    atualizar_status_url(
        session,
        texto_extraido.url,
        "processada_relevante",
        motivo_descarte=None,
        erro=None,
    )
    return noticia


def consultar_noticias(
    session: Session,
    fonte_id: int | None = None,
    municipio: str | None = None,
    tema: str | None = None,
    palavra_chave: str | None = None,
    data_inicio=None,
    data_fim=None,
    somente_nao_revisadas: bool = False,
    limite: int = 100,
):
    return listar_noticias_relevantes(
        session,
        fonte_id=fonte_id,
        municipio=municipio,
        tema=tema,
        palavra_chave=palavra_chave,
        data_inicio=data_inicio,
        data_fim=data_fim,
        somente_nao_revisadas=somente_nao_revisadas,
        limite=limite,
    )


def consultar_noticias_avancado(
    session: Session,
    texto_livre: str | None = None,
    fonte_id: int | None = None,
    tipo_fonte: str | None = None,
    orgao_oficial: str | None = None,
    municipio: str | None = None,
    tema: str | None = None,
    palavra_chave: str | None = None,
    revisada: bool | None = None,
    data_inicio=None,
    data_fim=None,
    score_minimo: int | None = None,
    limite: int = 100,
    incluir_irrelevantes: bool = False,
) -> list[Noticia | ResultadoTextoIrrelevante]:
    """Consulta noticias relevantes com filtros operacionais avancados."""
    query = session.query(Noticia)

    if texto_livre:
        termo = f"%{texto_livre.strip()}%"
        query = query.filter(
            or_(
                Noticia.titulo.ilike(termo),
                Noticia.subtitulo.ilike(termo),
                Noticia.texto_resumo.ilike(termo),
                Noticia.texto.ilike(termo),
            )
        )
    if fonte_id is not None:
        query = query.filter(Noticia.fonte_id == fonte_id)
    if tipo_fonte:
        query = query.filter(Noticia.tipo_fonte == tipo_fonte)
    if orgao_oficial:
        query = query.filter(Noticia.orgao_oficial == orgao_oficial)
    if municipio:
        query = query.filter(Noticia.municipios_encontrados.ilike(f"%{municipio}%"))
    if tema:
        query = query.filter(Noticia.temas_encontrados.ilike(f"%{tema}%"))
    if palavra_chave:
        query = query.filter(
            Noticia.palavras_chave_encontradas.ilike(f"%{palavra_chave}%")
        )
    if revisada is not None:
        query = query.filter(Noticia.revisada.is_(revisada))
    if score_minimo is not None:
        query = query.filter(Noticia.score_relevancia >= score_minimo)

    data_referencia = func.coalesce(Noticia.data_publicacao, Noticia.data_coleta)
    data_inicio_informada = converter_para_datetime(data_inicio)
    data_inicio_final = max(
        data_inicio_informada or obter_data_minima_publicacao(),
        obter_data_minima_publicacao(),
    )
    query = query.filter(data_referencia >= data_inicio_final)
    if data_fim is not None:
        query = query.filter(data_referencia <= data_fim)

    limite_seguro = max(1, min(limite, 5000))
    noticias = (
        query.order_by(
            Noticia.data_publicacao.desc().nullslast(),
            Noticia.data_coleta.desc(),
            Noticia.id.desc(),
        )
        .limit(limite_seguro)
        .all()
    )

    incluir_textos_irrelevantes = (
        incluir_irrelevantes
        and revisada is not True
        and (score_minimo is None or score_minimo <= 0)
    )
    if not incluir_textos_irrelevantes:
        return noticias

    irrelevantes = consultar_textos_irrelevantes_avancado(
        session,
        texto_livre=texto_livre,
        fonte_id=fonte_id,
        tipo_fonte=tipo_fonte,
        orgao_oficial=orgao_oficial,
        municipio=municipio,
        tema=tema,
        palavra_chave=palavra_chave,
        data_inicio=data_inicio_final,
        data_fim=data_fim,
        limite=limite_seguro,
    )
    resultados = [*noticias, *irrelevantes]

    def data_resultado(item) -> datetime:
        return item.data_publicacao or item.data_coleta or datetime.min

    return sorted(
        resultados,
        key=lambda item: (data_resultado(item), item.id),
        reverse=True,
    )[:limite_seguro]


def consultar_textos_irrelevantes_avancado(
    session: Session,
    texto_livre: str | None = None,
    fonte_id: int | None = None,
    tipo_fonte: str | None = None,
    orgao_oficial: str | None = None,
    municipio: str | None = None,
    tema: str | None = None,
    palavra_chave: str | None = None,
    data_inicio=None,
    data_fim=None,
    limite: int = 100,
) -> list[ResultadoTextoIrrelevante]:
    """Consulta textos extraidos marcados como processada_irrelevante."""
    query = (
        session.query(TextoExtraido)
        .join(UrlProcessada, TextoExtraido.url_processada_id == UrlProcessada.id)
        .join(Fonte, TextoExtraido.fonte_id == Fonte.id)
        .filter(UrlProcessada.status == "processada_irrelevante")
    )

    if texto_livre:
        termo = f"%{texto_livre.strip()}%"
        query = query.filter(
            or_(
                TextoExtraido.titulo.ilike(termo),
                TextoExtraido.subtitulo.ilike(termo),
                TextoExtraido.texto.ilike(termo),
                TextoExtraido.texto_limpo.ilike(termo),
            )
        )
    if fonte_id is not None:
        query = query.filter(TextoExtraido.fonte_id == fonte_id)
    if tipo_fonte:
        query = query.filter(Fonte.tipo_fonte == tipo_fonte)
    if orgao_oficial:
        query = query.filter(Fonte.orgao == orgao_oficial)
    for termo_filtro in (municipio, tema, palavra_chave):
        if termo_filtro:
            termo = f"%{termo_filtro}%"
            query = query.filter(
                or_(
                    TextoExtraido.titulo.ilike(termo),
                    TextoExtraido.subtitulo.ilike(termo),
                    TextoExtraido.texto.ilike(termo),
                    TextoExtraido.texto_limpo.ilike(termo),
                )
            )

    data_referencia = func.coalesce(
        TextoExtraido.data_publicacao,
        TextoExtraido.created_at,
    )
    data_inicio_final = converter_para_datetime(data_inicio)
    if data_inicio_final is not None:
        query = query.filter(data_referencia >= data_inicio_final)
    if data_fim is not None:
        query = query.filter(data_referencia <= data_fim)

    limite_seguro = max(1, min(limite, 5000))
    textos = (
        query.order_by(
            TextoExtraido.data_publicacao.desc().nullslast(),
            TextoExtraido.created_at.desc(),
            TextoExtraido.id.desc(),
        )
        .limit(limite_seguro)
        .all()
    )

    resultados: list[ResultadoTextoIrrelevante] = []
    for texto in textos:
        fonte = texto.fonte
        resultados.append(
            ResultadoTextoIrrelevante(
                id=-int(texto.id),
                fonte=fonte,
                fonte_id=texto.fonte_id,
                url=texto.url,
                titulo=texto.titulo,
                subtitulo=texto.subtitulo,
                autor=texto.autor,
                data_publicacao=texto.data_publicacao,
                data_coleta=texto.created_at,
                texto=texto.texto_limpo or texto.texto,
                municipios_encontrados=None,
                temas_encontrados=None,
                palavras_chave_encontradas=None,
                tipo_fonte=fonte.tipo_fonte if fonte else None,
                orgao_oficial=fonte.orgao if fonte else None,
                texto_resumo=None,
                score_relevancia=0,
                revisada=False,
                observacao=(
                    texto.url_processada.motivo_descarte
                    if texto.url_processada
                    else "Processada como irrelevante."
                ),
                url_processada=texto.url_processada,
            )
        )
    return resultados


def _termos_municipios(valor: str | None) -> list[str]:
    municipios = _carregar_json(valor, [])
    termos: list[str] = []
    if isinstance(municipios, list):
        for municipio in municipios:
            if isinstance(municipio, dict):
                termo = municipio.get("nome") or municipio.get("termo_encontrado")
            else:
                termo = str(municipio)
            if termo:
                termos.append(termo)
    return termos


def _termos_temas(valor: str | None) -> list[str]:
    temas = _carregar_json(valor, {})
    if isinstance(temas, dict):
        return [tema for tema, itens in temas.items() if itens]
    return []


def _termos_palavras(valor: str | None) -> list[str]:
    palavras = _carregar_json(valor, [])
    termos: list[str] = []
    if isinstance(palavras, list):
        for palavra in palavras:
            if isinstance(palavra, dict):
                termo = palavra.get("termo") or palavra.get("termo_encontrado")
            else:
                termo = str(palavra)
            if termo:
                termos.append(termo)
    return termos


def calcular_estatisticas_noticias(noticias: list[Noticia]) -> dict[str, Any]:
    """Calcula estatisticas simples a partir dos resultados filtrados."""
    total = len(noticias)
    revisadas = sum(1 for noticia in noticias if noticia.revisada)
    scores = [noticia.score_relevancia or 0 for noticia in noticias]

    por_fonte: Counter[str] = Counter()
    por_tipo_fonte: Counter[str] = Counter()
    por_municipio: Counter[str] = Counter()
    por_tema: Counter[str] = Counter()
    por_palavra_chave: Counter[str] = Counter()
    por_orgao_oficial: Counter[str] = Counter()

    for noticia in noticias:
        por_fonte[noticia.fonte.nome if noticia.fonte else "nao_informada"] += 1
        por_tipo_fonte[noticia.tipo_fonte or "nao_informado"] += 1
        if noticia.orgao_oficial:
            por_orgao_oficial[noticia.orgao_oficial] += 1

        por_municipio.update(_termos_municipios(noticia.municipios_encontrados))
        por_tema.update(_termos_temas(noticia.temas_encontrados))
        por_palavra_chave.update(_termos_palavras(noticia.palavras_chave_encontradas))

    return {
        "total_resultados": total,
        "revisadas": revisadas,
        "nao_revisadas": total - revisadas,
        "score_medio": round(sum(scores) / total, 2) if total else 0,
        "por_fonte": dict(por_fonte.most_common()),
        "por_tipo_fonte": dict(por_tipo_fonte.most_common()),
        "por_municipio": dict(por_municipio.most_common()),
        "por_tema": dict(por_tema.most_common()),
        "por_palavra_chave": dict(por_palavra_chave.most_common()),
        "por_orgao_oficial": dict(por_orgao_oficial.most_common()),
    }


def atualizar_revisao_noticia(
    session: Session,
    noticia_id: int,
    revisada: bool = True,
    observacao: str | None = None,
) -> Noticia:
    """Atualiza revisao e observacao de uma noticia relevante."""
    try:
        noticia = obter_noticia_por_id(session, noticia_id)
        if not noticia:
            raise ValueError(f"Noticia nao encontrada: {noticia_id}")
        noticia.revisada = revisada
        if observacao is not None:
            noticia.observacao = observacao
        session.commit()
        session.refresh(noticia)
        return noticia
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao atualizar revisao da noticia: {exc}") from exc


def atualizar_resumos_extrativos_noticias(
    session: Session,
    limite: int = 500,
) -> int:
    """Recalcula resumos existentes para manter o padrao extrativo unico."""
    try:
        atualizadas = 0
        noticias = session.query(Noticia).all()
        for noticia in noticias:
            resumo = gerar_resumo_texto(
                noticia.texto,
                limite=limite,
                titulo=noticia.titulo,
                subtitulo=noticia.subtitulo,
            )
            if resumo and resumo != (noticia.texto_resumo or ""):
                noticia.texto_resumo = resumo
                atualizadas += 1

        if atualizadas:
            session.commit()
        return atualizadas
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao recalcular resumos extrativos: {exc}") from exc


def detalhar_noticia(session: Session, noticia_id: int) -> dict[str, Any] | None:
    noticia = obter_noticia_por_id(session, noticia_id)
    if not noticia:
        return None

    ocorrencias = listar_ocorrencias_por_noticia(session, noticia.id)
    return {
        "id": noticia.id,
        "titulo": noticia.titulo,
        "subtitulo": noticia.subtitulo,
        "autor": noticia.autor,
        "data_publicacao": noticia.data_publicacao,
        "data_coleta": noticia.data_coleta,
        "fonte": noticia.fonte.nome if noticia.fonte else None,
        "tipo_fonte": noticia.tipo_fonte,
        "orgao_oficial": noticia.orgao_oficial,
        "url": noticia.url,
        "texto": noticia.texto or "",
        "texto_resumo": noticia.texto_resumo
        or gerar_resumo_texto(
            noticia.texto,
            titulo=noticia.titulo,
            subtitulo=noticia.subtitulo,
        ),
        "municipios_encontrados": _carregar_json(
            noticia.municipios_encontrados,
            [],
        ),
        "temas_encontrados": _carregar_json(noticia.temas_encontrados, {}),
        "palavras_chave_encontradas": _carregar_json(
            noticia.palavras_chave_encontradas,
            [],
        ),
        "ocorrencias": [
            {
                "id": ocorrencia.id,
                "tipo_ocorrencia": ocorrencia.tipo_ocorrencia,
                "termo": ocorrencia.termo,
                "termo_normalizado": ocorrencia.termo_normalizado,
                "tema": ocorrencia.tema,
                "municipio": ocorrencia.municipio,
                "peso": ocorrencia.peso,
            }
            for ocorrencia in ocorrencias
        ],
        "score_relevancia": noticia.score_relevancia,
        "revisada": noticia.revisada,
        "observacao": noticia.observacao,
    }
