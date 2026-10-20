from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any
from urllib.parse import urlparse, urlunparse

from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config.date_filter import converter_para_datetime, obter_data_minima_publicacao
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
from validators.text_normalizer import normalizar_texto


STATUS_URL_VALIDOS = {
    "pendente",
    "texto_extraido",
    "processada_relevante",
    "processada_irrelevante",
    "erro",
}

TIPOS_FONTE_PADRAO = {"jornalistica", "oficial"}
PRIORIDADES_FONTE_VALIDAS = {"baixa", "normal", "alta"}


def _data_inicio_com_corte_global(data_inicio=None) -> datetime:
    data_minima = obter_data_minima_publicacao()
    data_informada = converter_para_datetime(data_inicio)
    if data_informada is None:
        return data_minima
    return max(data_informada, data_minima)


def _validar_status_url(status: str) -> None:
    if status not in STATUS_URL_VALIDOS:
        status_validos = ", ".join(sorted(STATUS_URL_VALIDOS))
        raise ValueError(f"Status de URL invalido: {status}. Use: {status_validos}.")


def _serializar_json_se_necessario(valor: Any) -> str | None:
    if valor is None:
        return None
    if isinstance(valor, str):
        return valor
    return json.dumps(valor, ensure_ascii=False)


def _normalizar_base_url_fonte(base_url: str) -> str:
    """Normaliza o link que sera usado como pagina inicial da coleta."""
    valor = (base_url or "").strip()
    if not valor:
        raise ValueError("Base URL da fonte nao pode ser vazia.")

    if not valor.startswith(("http://", "https://")):
        valor = f"https://{valor}"

    partes = urlparse(valor)
    if not partes.netloc:
        raise ValueError(f"Base URL invalida: {base_url}")

    caminho = partes.path or "/"
    if caminho != "/" and caminho.endswith("/"):
        caminho = caminho.rstrip("/")

    return urlunparse(
        (
            partes.scheme.lower(),
            partes.netloc.lower(),
            caminho,
            "",
            partes.query,
            "",
        )
    )


def _obter_dominio_base_url(base_url: str) -> str:
    dominio = urlparse(_normalizar_base_url_fonte(base_url)).netloc.lower()
    if not dominio:
        raise ValueError(f"Nao foi possivel identificar dominio em: {base_url}")
    return dominio


def _normalizar_tipo_fonte(tipo_fonte: str) -> str:
    tipo = normalizar_texto(tipo_fonte).replace(" ", "_")
    if not tipo:
        raise ValueError("Tipo de fonte nao pode ser vazio.")
    return tipo


def _normalizar_prioridade_fonte(prioridade: str | None) -> str:
    prioridade_normalizada = (prioridade or "normal").strip().lower()
    if prioridade_normalizada not in PRIORIDADES_FONTE_VALIDAS:
        prioridades = ", ".join(sorted(PRIORIDADES_FONTE_VALIDAS))
        raise ValueError(
            f"Prioridade invalida: {prioridade}. Use: {prioridades}."
        )
    return prioridade_normalizada


def _normalizar_confiabilidade_fonte(confiabilidade: str | None) -> str | None:
    valor = (confiabilidade or "").strip().lower()
    return valor or None


def obter_fonte_por_nome_dominio(
    session: Session,
    nome: str,
    dominio: str,
) -> Fonte | None:
    return (
        session.query(Fonte)
        .filter(Fonte.nome == nome, Fonte.dominio == dominio)
        .first()
    )


def obter_tipo_fonte_por_nome(session: Session, nome: str) -> TipoFonte | None:
    tipo_normalizado = _normalizar_tipo_fonte(nome)
    return session.query(TipoFonte).filter(TipoFonte.nome == tipo_normalizado).first()


def criar_tipo_fonte(session: Session, nome: str, ativo: bool = True) -> TipoFonte:
    """Cria um tipo de fonte no catalogo se ainda nao existir."""
    tipo_normalizado = _normalizar_tipo_fonte(nome)
    try:
        tipo_existente = obter_tipo_fonte_por_nome(session, tipo_normalizado)
        if tipo_existente:
            return tipo_existente

        tipo = TipoFonte(nome=tipo_normalizado, ativo=bool(ativo))
        session.add(tipo)
        session.commit()
        session.refresh(tipo)
        return tipo
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao criar tipo de fonte: {exc}") from exc


def atualizar_tipo_fonte(
    session: Session,
    tipo_id: int,
    nome: str,
    ativo: bool | None = None,
) -> TipoFonte:
    """Renomeia um tipo e sincroniza fontes/noticias que usavam o nome anterior."""
    nome_normalizado = _normalizar_tipo_fonte(nome)
    try:
        tipo = session.get(TipoFonte, tipo_id)
        if not tipo:
            raise ValueError(f"Tipo de fonte nao encontrado: {tipo_id}")

        tipo_existente = (
            session.query(TipoFonte)
            .filter(TipoFonte.id != tipo_id, TipoFonte.nome == nome_normalizado)
            .first()
        )
        if tipo_existente:
            raise ValueError("Ja existe outro tipo de fonte com esse nome.")

        nome_anterior = tipo.nome
        tipo.nome = nome_normalizado
        if ativo is not None:
            tipo.ativo = bool(ativo)
        session.query(Fonte).filter(Fonte.tipo_fonte == nome_anterior).update(
            {Fonte.tipo_fonte: nome_normalizado},
            synchronize_session=False,
        )
        session.query(Noticia).filter(Noticia.tipo_fonte == nome_anterior).update(
            {Noticia.tipo_fonte: nome_normalizado},
            synchronize_session=False,
        )
        session.commit()
        session.refresh(tipo)
        return tipo
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao atualizar tipo de fonte: {exc}") from exc


def sincronizar_tipos_fonte_catalogo(session: Session) -> int:
    """Garante que tipos padrao e tipos ja usados existam no catalogo."""
    tipos_fontes = (
        session.query(Fonte.tipo_fonte)
        .filter(Fonte.tipo_fonte.is_not(None), Fonte.tipo_fonte != "")
        .distinct()
        .all()
    )
    tipos_noticias = (
        session.query(Noticia.tipo_fonte)
        .filter(Noticia.tipo_fonte.is_not(None), Noticia.tipo_fonte != "")
        .distinct()
        .all()
    )
    nomes = {
        *TIPOS_FONTE_PADRAO,
        *(valor[0] for valor in tipos_fontes if valor[0]),
        *(valor[0] for valor in tipos_noticias if valor[0]),
    }
    criados = 0
    for nome in sorted(nomes):
        tipo_normalizado = _normalizar_tipo_fonte(nome)
        if not session.query(TipoFonte.id).filter(TipoFonte.nome == tipo_normalizado).first():
            session.add(TipoFonte(nome=tipo_normalizado, ativo=True))
            criados += 1
    session.commit()
    return criados


def listar_tipos_fonte_catalogo(session: Session) -> list[TipoFonte]:
    sincronizar_tipos_fonte_catalogo(session)
    return session.query(TipoFonte).order_by(TipoFonte.nome).all()


def criar_fonte(session: Session, dados_fonte: dict[str, Any]) -> Fonte:
    """Cria uma fonte se ela ainda nao existir por nome e dominio."""
    try:
        nome = (dados_fonte.get("nome") or "").strip()
        if not nome:
            raise ValueError("Nome da fonte nao pode ser vazio.")

        base_url = _normalizar_base_url_fonte(dados_fonte["base_url"])
        dominio = (dados_fonte.get("dominio") or _obter_dominio_base_url(base_url)).strip().lower()
        tipo_fonte = _normalizar_tipo_fonte(dados_fonte["tipo_fonte"])
        criar_tipo_fonte(session, tipo_fonte)
        prioridade = _normalizar_prioridade_fonte(dados_fonte.get("prioridade"))
        confiabilidade = _normalizar_confiabilidade_fonte(
            dados_fonte.get("confiabilidade_fonte")
        )

        fonte_existente = obter_fonte_por_nome_dominio(
            session,
            nome,
            dominio,
        )
        if fonte_existente:
            return fonte_existente

        fonte = Fonte(
            nome=nome,
            tipo_fonte=tipo_fonte,
            orgao=dados_fonte.get("orgao"),
            dominio=dominio,
            base_url=base_url,
            ativo=dados_fonte.get("ativo", True),
            prioridade=prioridade,
            confiabilidade_fonte=confiabilidade,
        )
        session.add(fonte)
        session.commit()
        session.refresh(fonte)
        return fonte
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao criar fonte: {exc}") from exc


def listar_fontes_ativas(session: Session) -> list[Fonte]:
    return session.query(Fonte).filter(Fonte.ativo.is_(True)).order_by(Fonte.nome).all()


def listar_fontes_ativas_para_coleta(session: Session) -> list[Fonte]:
    """Lista fontes ativas cujo tipo tambem esta ativo para coleta."""
    return (
        session.query(Fonte)
        .outerjoin(TipoFonte, Fonte.tipo_fonte == TipoFonte.nome)
        .filter(Fonte.ativo.is_(True))
        .filter(or_(TipoFonte.id.is_(None), TipoFonte.ativo.is_(True)))
        .order_by(Fonte.nome)
        .all()
    )


def listar_todas_fontes(session: Session) -> list[Fonte]:
    return session.query(Fonte).order_by(Fonte.nome).all()


def obter_fonte_por_id(session: Session, fonte_id: int) -> Fonte | None:
    return session.query(Fonte).filter(Fonte.id == fonte_id).first()


def atualizar_fonte(
    session: Session,
    fonte_id: int,
    nome: str,
    tipo_fonte: str,
    base_url: str,
    prioridade: str = "normal",
    confiabilidade_fonte: str | None = None,
    orgao: str | None = None,
) -> Fonte:
    """Atualiza dados administrativos da fonte e recalcula dominio pela base_url."""
    try:
        fonte = obter_fonte_por_id(session, fonte_id)
        if not fonte:
            raise ValueError(f"Fonte nao encontrada: {fonte_id}")

        nome_normalizado = (nome or "").strip()
        if not nome_normalizado:
            raise ValueError("Nome da fonte nao pode ser vazio.")

        base_url_normalizada = _normalizar_base_url_fonte(base_url)
        dominio = _obter_dominio_base_url(base_url_normalizada)
        tipo_normalizado = _normalizar_tipo_fonte(tipo_fonte)
        criar_tipo_fonte(session, tipo_normalizado)
        prioridade_normalizada = _normalizar_prioridade_fonte(prioridade)
        confiabilidade_normalizada = _normalizar_confiabilidade_fonte(
            confiabilidade_fonte
        )

        fonte_conflitante = (
            session.query(Fonte)
            .filter(
                Fonte.id != fonte_id,
                Fonte.nome == nome_normalizado,
                Fonte.dominio == dominio,
            )
            .first()
        )
        if fonte_conflitante:
            raise ValueError(
                "Ja existe outra fonte cadastrada com o mesmo nome e dominio."
            )

        fonte.nome = nome_normalizado
        fonte.tipo_fonte = tipo_normalizado
        fonte.orgao = orgao.strip() if orgao else None
        fonte.dominio = dominio
        fonte.base_url = base_url_normalizada
        fonte.prioridade = prioridade_normalizada
        fonte.confiabilidade_fonte = confiabilidade_normalizada
        session.commit()
        session.refresh(fonte)
        return fonte
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao atualizar fonte: {exc}") from exc


def ativar_fonte(session: Session, fonte_id: int) -> Fonte:
    """Ativa uma fonte cadastrada."""
    try:
        fonte = obter_fonte_por_id(session, fonte_id)
        if not fonte:
            raise ValueError(f"Fonte nao encontrada: {fonte_id}")
        fonte.ativo = True
        session.commit()
        session.refresh(fonte)
        return fonte
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao ativar fonte: {exc}") from exc


def desativar_fonte(session: Session, fonte_id: int) -> Fonte:
    """Desativa uma fonte cadastrada sem remover historico."""
    try:
        fonte = obter_fonte_por_id(session, fonte_id)
        if not fonte:
            raise ValueError(f"Fonte nao encontrada: {fonte_id}")
        fonte.ativo = False
        session.commit()
        session.refresh(fonte)
        return fonte
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao desativar fonte: {exc}") from exc


def url_ja_processada(session: Session, url: str) -> bool:
    return session.query(UrlProcessada.id).filter(UrlProcessada.url == url).first() is not None


def obter_url_processada(session: Session, url: str) -> UrlProcessada | None:
    return session.query(UrlProcessada).filter(UrlProcessada.url == url).first()


def registrar_url_processada(
    session: Session,
    fonte_id: int,
    url: str,
    status: str = "pendente",
    motivo_descarte: str | None = None,
    erro: str | None = None,
) -> UrlProcessada:
    """Registra uma URL coletada sem duplicar entradas existentes."""
    _validar_status_url(status)
    try:
        url_existente = obter_url_processada(session, url)
        if url_existente:
            url_existente.data_ultima_verificacao = datetime.utcnow()
            status_processados = {
                "texto_extraido",
                "processada_relevante",
                "processada_irrelevante",
            }
            if url_existente.status not in status_processados:
                if url_existente.status == "erro" and status == "pendente":
                    url_existente.status = "pendente"
                    url_existente.erro = None
                elif status != "pendente" or url_existente.status == "pendente":
                    url_existente.status = status
            if motivo_descarte is not None:
                url_existente.motivo_descarte = motivo_descarte
            if erro is not None:
                url_existente.erro = erro
            session.commit()
            session.refresh(url_existente)
            return url_existente

        url_processada = UrlProcessada(
            fonte_id=fonte_id,
            url=url,
            status=status,
            motivo_descarte=motivo_descarte,
            erro=erro,
        )
        session.add(url_processada)
        session.commit()
        session.refresh(url_processada)
        return url_processada
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao registrar URL processada: {exc}") from exc


def atualizar_status_url(
    session: Session,
    url: str,
    status: str,
    motivo_descarte: str | None = None,
    erro: str | None = None,
) -> UrlProcessada:
    """Atualiza o status de processamento de uma URL ja cadastrada."""
    _validar_status_url(status)
    try:
        url_processada = obter_url_processada(session, url)
        if not url_processada:
            raise ValueError(f"URL nao encontrada para atualizacao: {url}")

        url_processada.status = status
        url_processada.motivo_descarte = motivo_descarte
        url_processada.erro = erro
        url_processada.data_ultima_verificacao = datetime.utcnow()
        session.commit()
        session.refresh(url_processada)
        return url_processada
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao atualizar status da URL: {exc}") from exc


def noticia_ja_existe_por_url(session: Session, url: str) -> bool:
    return session.query(Noticia.id).filter(Noticia.url == url).first() is not None


def noticia_ja_existe_por_hash(session: Session, hash_conteudo: str) -> bool:
    if not hash_conteudo:
        return False
    return (
        session.query(Noticia.id)
        .filter(Noticia.hash_conteudo == hash_conteudo)
        .first()
        is not None
    )


def salvar_noticia(session: Session, dados_noticia: dict[str, Any]) -> Noticia:
    """Salva uma noticia relevante evitando duplicacao por URL ou hash."""
    try:
        noticia_existente = (
            session.query(Noticia)
            .filter(Noticia.url == dados_noticia["url"])
            .first()
        )
        if noticia_existente:
            return noticia_existente

        hash_conteudo = dados_noticia.get("hash_conteudo")
        if hash_conteudo:
            noticia_com_mesmo_hash = (
                session.query(Noticia)
                .filter(Noticia.hash_conteudo == hash_conteudo)
                .first()
            )
            if noticia_com_mesmo_hash:
                return noticia_com_mesmo_hash

        from services.slug_service import gerar_slug_unico

        noticia = Noticia(
            slug=gerar_slug_unico(
                session,
                dados_noticia.get("titulo") or dados_noticia.get("subtitulo"),
                dados_noticia["url"],
            ),
            fonte_id=dados_noticia["fonte_id"],
            url=dados_noticia["url"],
            titulo=dados_noticia.get("titulo"),
            subtitulo=dados_noticia.get("subtitulo"),
            autor=dados_noticia.get("autor"),
            data_publicacao=dados_noticia.get("data_publicacao"),
            data_coleta=dados_noticia.get("data_coleta", datetime.utcnow()),
            texto=dados_noticia.get("texto"),
            municipios_encontrados=_serializar_json_se_necessario(
                dados_noticia.get("municipios_encontrados")
            ),
            temas_encontrados=_serializar_json_se_necessario(
                dados_noticia.get("temas_encontrados")
            ),
            palavras_chave_encontradas=_serializar_json_se_necessario(
                dados_noticia.get("palavras_chave_encontradas")
            ),
            hash_conteudo=hash_conteudo,
            tipo_fonte=dados_noticia.get("tipo_fonte"),
            orgao_oficial=dados_noticia.get("orgao_oficial"),
            confiabilidade_fonte=dados_noticia.get("confiabilidade_fonte"),
            texto_resumo=dados_noticia.get("texto_resumo"),
            texto_tamanho=dados_noticia.get("texto_tamanho"),
            url_processada_id=dados_noticia.get("url_processada_id"),
            texto_extraido_id=dados_noticia.get("texto_extraido_id"),
            quantidade_municipios=dados_noticia.get("quantidade_municipios", 0),
            quantidade_temas=dados_noticia.get("quantidade_temas", 0),
            quantidade_palavras_chave=dados_noticia.get(
                "quantidade_palavras_chave",
                0,
            ),
            score_relevancia=dados_noticia.get("score_relevancia", 0),
            revisada=dados_noticia.get("revisada", False),
            observacao=dados_noticia.get("observacao"),
        )
        session.add(noticia)
        session.commit()
        session.refresh(noticia)
        return noticia
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao salvar noticia: {exc}") from exc


def listar_noticias(
    session: Session,
    fonte_id: int | None = None,
    municipio: str | None = None,
    tema: str | None = None,
    limite: int = 100,
) -> list[Noticia]:
    query = session.query(Noticia)
    data_referencia = func.coalesce(Noticia.data_publicacao, Noticia.data_coleta)
    query = query.filter(data_referencia >= obter_data_minima_publicacao())

    if fonte_id is not None:
        query = query.filter(Noticia.fonte_id == fonte_id)
    if municipio:
        query = query.filter(Noticia.municipios_encontrados.ilike(f"%{municipio}%"))
    if tema:
        query = query.filter(Noticia.temas_encontrados.ilike(f"%{tema}%"))

    limite_seguro = max(1, min(limite, 1000))
    return query.order_by(Noticia.data_coleta.desc()).limit(limite_seguro).all()


def contar_noticias(session: Session) -> int:
    return session.query(Noticia).count()


def obter_noticia_por_id(session: Session, noticia_id: int) -> Noticia | None:
    return session.get(Noticia, noticia_id)


def obter_noticia_por_url(session: Session, url: str) -> Noticia | None:
    return session.query(Noticia).filter(Noticia.url == url).first()


def listar_noticias_relevantes(
    session: Session,
    fonte_id: int | None = None,
    municipio: str | None = None,
    tema: str | None = None,
    palavra_chave: str | None = None,
    data_inicio=None,
    data_fim=None,
    somente_nao_revisadas: bool = False,
    limite: int = 100,
) -> list[Noticia]:
    """Lista noticias relevantes com filtros simples para consulta e exportacao."""
    query = session.query(Noticia)

    if fonte_id is not None:
        query = query.filter(Noticia.fonte_id == fonte_id)
    if municipio:
        query = query.filter(Noticia.municipios_encontrados.ilike(f"%{municipio}%"))
    if tema:
        query = query.filter(Noticia.temas_encontrados.ilike(f"%{tema}%"))
    if palavra_chave:
        query = query.filter(
            Noticia.palavras_chave_encontradas.ilike(f"%{palavra_chave}%")
        )
    data_referencia = func.coalesce(Noticia.data_publicacao, Noticia.data_coleta)
    query = query.filter(data_referencia >= _data_inicio_com_corte_global(data_inicio))
    if data_fim is not None:
        query = query.filter(data_referencia <= data_fim)
    if somente_nao_revisadas:
        query = query.filter(Noticia.revisada.is_(False))

    limite_seguro = max(1, min(limite, 10000))
    return (
        query.order_by(
            Noticia.data_publicacao.desc().nullslast(),
            Noticia.data_coleta.desc(),
        )
        .limit(limite_seguro)
        .all()
    )


def marcar_noticia_como_revisada(
    session: Session,
    noticia_id: int,
    observacao: str | None = None,
) -> Noticia:
    """Marca uma noticia como revisada para controle operacional."""
    try:
        noticia = obter_noticia_por_id(session, noticia_id)
        if not noticia:
            raise ValueError(f"Noticia nao encontrada: {noticia_id}")

        noticia.revisada = True
        if observacao is not None:
            noticia.observacao = observacao
        session.commit()
        session.refresh(noticia)
        return noticia
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao marcar noticia como revisada: {exc}") from exc


def marcar_noticia_como_irrelevante(
    session: Session,
    noticia_id: int,
    motivo_descarte: str | None = None,
) -> str:
    """Remove a noticia dos relevantes e preserva seu texto como irrelevante."""
    try:
        noticia = obter_noticia_por_id(session, noticia_id)
        if not noticia:
            raise ValueError(f"Noticia nao encontrada: {noticia_id}")

        url = noticia.url
        motivo = motivo_descarte or "Marcada como irrelevante pela interface."
        url_processada = noticia.url_processada or obter_url_processada(session, url)
        if not url_processada:
            url_processada = UrlProcessada(
                fonte_id=noticia.fonte_id,
                url=url,
                status="processada_irrelevante",
                motivo_descarte=motivo,
                erro=None,
            )
            session.add(url_processada)
            session.flush()

        if url_processada:
            url_processada.status = "processada_irrelevante"
            url_processada.motivo_descarte = motivo
            url_processada.erro = None
            url_processada.data_ultima_verificacao = datetime.utcnow()

        texto_extraido = noticia.texto_extraido or obter_texto_extraido_por_url(
            session,
            url,
        )
        if texto_extraido:
            texto_extraido.url_processada_id = url_processada.id
        else:
            texto = (
                noticia.texto
                or noticia.texto_resumo
                or noticia.subtitulo
                or noticia.titulo
                or ""
            )
            hash_conteudo = noticia.hash_conteudo or hashlib.sha256(
                texto.encode("utf-8")
            ).hexdigest()
            texto_extraido = TextoExtraido(
                url_processada_id=url_processada.id,
                fonte_id=noticia.fonte_id,
                url=url,
                titulo=noticia.titulo,
                subtitulo=noticia.subtitulo,
                autor=noticia.autor,
                data_publicacao=noticia.data_publicacao,
                texto=texto,
                texto_limpo=texto,
                texto_tamanho=noticia.texto_tamanho or len(texto),
                metodo_extracao="preservado_ao_marcar_irrelevante",
                hash_conteudo=hash_conteudo,
                erro_extracao=None,
            )
            session.add(texto_extraido)
            session.flush()

        session.delete(noticia)
        session.commit()
        return url
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(
            f"Erro ao marcar noticia como irrelevante: {exc}"
        ) from exc


def atualizar_noticia_basica(
    session: Session,
    noticia_id: int,
    titulo: str | None = None,
    subtitulo: str | None = None,
    autor: str | None = None,
    url: str | None = None,
    texto_resumo: str | None = None,
    score_relevancia: int | None = None,
    revisada: bool | None = None,
    observacao: str | None = None,
) -> Noticia:
    """Atualiza campos operacionais editaveis de uma noticia relevante."""
    try:
        noticia = obter_noticia_por_id(session, noticia_id)
        if not noticia:
            raise ValueError(f"Noticia nao encontrada: {noticia_id}")

        if url is not None:
            url_limpa = url.strip()
            if not url_limpa:
                raise ValueError("URL da noticia nao pode ser vazia.")
            noticia_com_url = (
                session.query(Noticia)
                .filter(Noticia.id != noticia_id, Noticia.url == url_limpa)
                .first()
            )
            if noticia_com_url:
                raise ValueError("Ja existe outra noticia com esta URL.")
            noticia.url = url_limpa

        if titulo is not None:
            noticia.titulo = titulo.strip() or None
        if subtitulo is not None:
            noticia.subtitulo = subtitulo.strip() or None
        if autor is not None:
            noticia.autor = autor.strip() or None
        if texto_resumo is not None:
            noticia.texto_resumo = texto_resumo.strip() or None
        if score_relevancia is not None:
            noticia.score_relevancia = max(0, int(score_relevancia))
        if revisada is not None:
            noticia.revisada = bool(revisada)
        if observacao is not None:
            noticia.observacao = observacao.strip() or None

        session.commit()
        session.refresh(noticia)
        return noticia
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao atualizar noticia: {exc}") from exc


def contar_noticias_relevantes(session: Session) -> int:
    return session.query(Noticia).count()


def listar_orgaos_oficiais_disponiveis(session: Session) -> list[str]:
    """Lista orgaos oficiais distintos presentes em noticias ou fontes."""
    orgaos_noticias = (
        session.query(Noticia.orgao_oficial)
        .filter(Noticia.orgao_oficial.is_not(None), Noticia.orgao_oficial != "")
        .distinct()
        .all()
    )
    orgaos_fontes = (
        session.query(Fonte.orgao)
        .filter(Fonte.orgao.is_not(None), Fonte.orgao != "")
        .distinct()
        .all()
    )
    orgaos = {valor[0] for valor in orgaos_noticias + orgaos_fontes if valor[0]}
    return sorted(orgaos)


def listar_tipos_fonte_disponiveis(session: Session) -> list[str]:
    """Lista tipos de fonte disponiveis no catalogo e em dados historicos."""
    tipos_catalogo = (
        session.query(TipoFonte.nome)
        .filter(TipoFonte.nome.is_not(None), TipoFonte.nome != "")
        .distinct()
        .all()
    )
    tipos_fontes = (
        session.query(Fonte.tipo_fonte)
        .filter(Fonte.tipo_fonte.is_not(None), Fonte.tipo_fonte != "")
        .distinct()
        .all()
    )
    tipos_noticias = (
        session.query(Noticia.tipo_fonte)
        .filter(Noticia.tipo_fonte.is_not(None), Noticia.tipo_fonte != "")
        .distinct()
        .all()
    )
    tipos = {
        *TIPOS_FONTE_PADRAO,
        *(valor[0] for valor in tipos_catalogo if valor[0]),
        *(valor[0] for valor in tipos_fontes if valor[0]),
        *(valor[0] for valor in tipos_noticias if valor[0]),
    }
    return sorted(tipos)


def salvar_ocorrencia_termo_noticia(
    session: Session,
    noticia_id: int,
    tipo_ocorrencia: str,
    termo: str,
    termo_normalizado: str | None = None,
    tema: str | None = None,
    municipio: str | None = None,
    peso: int = 1,
) -> OcorrenciaTermoNoticia:
    """Salva uma ocorrencia estruturada sem duplicar a mesma justificativa."""
    termo_normalizado_final = termo_normalizado or normalizar_texto(termo)
    if tipo_ocorrencia not in {"municipio", "tema", "palavra_chave"}:
        raise ValueError(f"Tipo de ocorrencia invalido: {tipo_ocorrencia}")
    if not termo.strip():
        raise ValueError("Termo da ocorrencia nao pode ser vazio.")

    try:
        query = session.query(OcorrenciaTermoNoticia).filter(
            OcorrenciaTermoNoticia.noticia_id == noticia_id,
            OcorrenciaTermoNoticia.tipo_ocorrencia == tipo_ocorrencia,
            OcorrenciaTermoNoticia.termo_normalizado == termo_normalizado_final,
        )
        if tema is None:
            query = query.filter(OcorrenciaTermoNoticia.tema.is_(None))
        else:
            query = query.filter(OcorrenciaTermoNoticia.tema == tema)
        if municipio is None:
            query = query.filter(OcorrenciaTermoNoticia.municipio.is_(None))
        else:
            query = query.filter(OcorrenciaTermoNoticia.municipio == municipio)

        ocorrencia_existente = query.first()
        if ocorrencia_existente:
            return ocorrencia_existente

        ocorrencia = OcorrenciaTermoNoticia(
            noticia_id=noticia_id,
            tipo_ocorrencia=tipo_ocorrencia,
            termo=termo.strip(),
            termo_normalizado=termo_normalizado_final,
            tema=tema,
            municipio=municipio,
            peso=peso,
        )
        session.add(ocorrencia)
        session.commit()
        session.refresh(ocorrencia)
        return ocorrencia
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao salvar ocorrencia de termo: {exc}") from exc


def listar_ocorrencias_por_noticia(
    session: Session,
    noticia_id: int,
) -> list[OcorrenciaTermoNoticia]:
    return (
        session.query(OcorrenciaTermoNoticia)
        .filter(OcorrenciaTermoNoticia.noticia_id == noticia_id)
        .order_by(
            OcorrenciaTermoNoticia.tipo_ocorrencia,
            OcorrenciaTermoNoticia.termo,
        )
        .all()
    )


def listar_ocorrencias_por_tipo(
    session: Session,
    tipo_ocorrencia: str,
    limite: int = 100,
) -> list[OcorrenciaTermoNoticia]:
    if tipo_ocorrencia not in {"municipio", "tema", "palavra_chave"}:
        raise ValueError(f"Tipo de ocorrencia invalido: {tipo_ocorrencia}")

    limite_seguro = max(1, min(limite, 10000))
    return (
        session.query(OcorrenciaTermoNoticia)
        .filter(OcorrenciaTermoNoticia.tipo_ocorrencia == tipo_ocorrencia)
        .order_by(OcorrenciaTermoNoticia.created_at.desc())
        .limit(limite_seguro)
        .all()
    )


def contar_urls_processadas(session: Session) -> int:
    return session.query(UrlProcessada).count()


def listar_urls_por_status(
    session: Session,
    status: str,
    limite: int = 100,
) -> list[UrlProcessada]:
    _validar_status_url(status)
    limite_seguro = max(1, min(limite, 1000))
    return (
        session.query(UrlProcessada)
        .filter(UrlProcessada.status == status)
        .order_by(UrlProcessada.data_ultima_verificacao.desc())
        .limit(limite_seguro)
        .all()
    )


def contar_urls_por_status(session: Session, status: str) -> int:
    _validar_status_url(status)
    return session.query(UrlProcessada).filter(UrlProcessada.status == status).count()


def listar_urls_pendentes_para_extracao(
    session: Session,
    fonte_id: int | None = None,
    limite: int = 50,
    somente_fontes_ativas: bool = True,
) -> list[UrlProcessada]:
    limite_seguro = max(1, min(limite, 1000))
    query = session.query(UrlProcessada).filter(UrlProcessada.status == "pendente")
    if somente_fontes_ativas:
        query = query.join(Fonte).filter(Fonte.ativo.is_(True))
    if fonte_id is not None:
        query = query.filter(UrlProcessada.fonte_id == fonte_id)
    return (
        query.order_by(
            UrlProcessada.data_primeira_coleta.desc(),
            UrlProcessada.created_at.desc(),
        )
        .limit(limite_seguro)
        .all()
    )


def obter_texto_extraido_por_url(
    session: Session,
    url: str,
) -> TextoExtraido | None:
    return session.query(TextoExtraido).filter(TextoExtraido.url == url).first()


def texto_extraido_ja_existe(session: Session, url: str) -> bool:
    return obter_texto_extraido_por_url(session, url) is not None


def salvar_texto_extraido(session: Session, dados: dict[str, Any]) -> TextoExtraido:
    """Salva texto extraido sem duplicar por URL."""
    try:
        texto_existente = obter_texto_extraido_por_url(session, dados["url"])
        if texto_existente:
            return texto_existente

        texto_extraido = TextoExtraido(
            url_processada_id=dados["url_processada_id"],
            fonte_id=dados["fonte_id"],
            url=dados["url"],
            titulo=dados.get("titulo"),
            subtitulo=dados.get("subtitulo"),
            autor=dados.get("autor"),
            data_publicacao=dados.get("data_publicacao"),
            texto=dados["texto"],
            texto_limpo=dados.get("texto_limpo"),
            html_tamanho=dados.get("html_tamanho"),
            texto_tamanho=dados.get("texto_tamanho"),
            metodo_extracao=dados.get("metodo_extracao"),
            hash_conteudo=dados["hash_conteudo"],
            erro_extracao=dados.get("erro_extracao"),
        )
        session.add(texto_extraido)
        session.commit()
        session.refresh(texto_extraido)
        return texto_extraido
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao salvar texto extraido: {exc}") from exc


def listar_textos_extraidos(
    session: Session,
    fonte_id: int | None = None,
    limite: int = 100,
) -> list[TextoExtraido]:
    limite_seguro = max(1, min(limite, 1000))
    query = session.query(TextoExtraido)
    if fonte_id is not None:
        query = query.filter(TextoExtraido.fonte_id == fonte_id)
    return query.order_by(TextoExtraido.created_at.desc()).limit(limite_seguro).all()


def contar_textos_extraidos(session: Session) -> int:
    return session.query(TextoExtraido).count()


def listar_textos_extraidos_para_validacao(
    session: Session,
    fonte_id: int | None = None,
    limite: int = 50,
    somente_fontes_ativas: bool = True,
) -> list[TextoExtraido]:
    limite_seguro = max(1, min(limite, 1000))
    query = (
        session.query(TextoExtraido)
        .join(UrlProcessada, TextoExtraido.url_processada_id == UrlProcessada.id)
        .filter(UrlProcessada.status == "texto_extraido")
    )
    if somente_fontes_ativas:
        query = query.join(Fonte, TextoExtraido.fonte_id == Fonte.id).filter(
            Fonte.ativo.is_(True)
        )
    if fonte_id is not None:
        query = query.filter(TextoExtraido.fonte_id == fonte_id)
    return query.order_by(TextoExtraido.created_at.asc()).limit(limite_seguro).all()


def listar_municipios_ativos_para_validacao(session: Session) -> list[dict[str, Any]]:
    municipios = (
        session.query(MunicipioMonitorado)
        .filter(MunicipioMonitorado.ativo.is_(True))
        .order_by(MunicipioMonitorado.nome)
        .all()
    )
    return [
        {
            "id": municipio.id,
            "nome": municipio.nome,
            "nome_normalizado": municipio.nome_normalizado,
        }
        for municipio in municipios
    ]


def listar_palavras_chave_ativas_para_validacao(
    session: Session,
) -> list[dict[str, Any]]:
    palavras = (
        session.query(PalavraChaveMonitorada)
        .join(TemaMonitorado)
        .filter(
            PalavraChaveMonitorada.ativo.is_(True),
            TemaMonitorado.ativo.is_(True),
        )
        .order_by(TemaMonitorado.nome, PalavraChaveMonitorada.termo)
        .all()
    )
    return [
        {
            "id": palavra.id,
            "termo": palavra.termo,
            "termo_normalizado": palavra.termo_normalizado,
            "tema_id": palavra.tema_id,
            "tema_nome": palavra.tema.nome if palavra.tema else "",
            "peso": palavra.peso,
        }
        for palavra in palavras
    ]


def obter_municipio_por_nome_normalizado(
    session: Session,
    nome_normalizado: str,
) -> MunicipioMonitorado | None:
    return (
        session.query(MunicipioMonitorado)
        .filter(MunicipioMonitorado.nome_normalizado == nome_normalizado)
        .first()
    )


def criar_municipio(
    session: Session,
    nome: str,
    estado: str = "PR",
    ativo: bool = True,
    observacao: str | None = None,
) -> MunicipioMonitorado:
    """Cria um municipio monitorado sem duplicar pelo nome normalizado."""
    nome_normalizado = normalizar_texto(nome)
    if not nome_normalizado:
        raise ValueError("Nome do municipio nao pode ser vazio.")

    try:
        municipio_existente = obter_municipio_por_nome_normalizado(
            session,
            nome_normalizado,
        )
        if municipio_existente:
            return municipio_existente

        municipio = MunicipioMonitorado(
            nome=nome.strip(),
            nome_normalizado=nome_normalizado,
            estado=estado.upper(),
            ativo=ativo,
            observacao=observacao,
        )
        session.add(municipio)
        session.commit()
        session.refresh(municipio)
        return municipio
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao criar municipio: {exc}") from exc


def atualizar_municipio(
    session: Session,
    municipio_id: int,
    nome: str,
    estado: str = "PR",
    ativo: bool = True,
    observacao: str | None = None,
) -> MunicipioMonitorado:
    """Atualiza municipio monitorado recalculando o nome normalizado."""
    nome_normalizado = normalizar_texto(nome)
    if not nome_normalizado:
        raise ValueError("Nome do municipio nao pode ser vazio.")

    try:
        municipio = session.get(MunicipioMonitorado, municipio_id)
        if not municipio:
            raise ValueError(f"Municipio nao encontrado: {municipio_id}")

        duplicado = (
            session.query(MunicipioMonitorado)
            .filter(
                MunicipioMonitorado.id != municipio_id,
                MunicipioMonitorado.nome_normalizado == nome_normalizado,
            )
            .first()
        )
        if duplicado:
            raise ValueError("Ja existe outro municipio com este nome.")

        municipio.nome = nome.strip()
        municipio.nome_normalizado = nome_normalizado
        municipio.estado = (estado or "PR").strip().upper()[:2]
        municipio.ativo = bool(ativo)
        municipio.observacao = observacao.strip() if observacao else None
        session.commit()
        session.refresh(municipio)
        return municipio
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao atualizar municipio: {exc}") from exc


def listar_municipios(
    session: Session,
    somente_ativos: bool = False,
) -> list[MunicipioMonitorado]:
    query = session.query(MunicipioMonitorado)
    if somente_ativos:
        query = query.filter(MunicipioMonitorado.ativo.is_(True))
    return query.order_by(MunicipioMonitorado.nome).all()


def ativar_municipio(session: Session, municipio_id: int) -> MunicipioMonitorado:
    try:
        municipio = session.get(MunicipioMonitorado, municipio_id)
        if not municipio:
            raise ValueError(f"Municipio nao encontrado: {municipio_id}")
        municipio.ativo = True
        session.commit()
        session.refresh(municipio)
        return municipio
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao ativar municipio: {exc}") from exc


def desativar_municipio(session: Session, municipio_id: int) -> MunicipioMonitorado:
    try:
        municipio = session.get(MunicipioMonitorado, municipio_id)
        if not municipio:
            raise ValueError(f"Municipio nao encontrado: {municipio_id}")
        municipio.ativo = False
        session.commit()
        session.refresh(municipio)
        return municipio
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao desativar municipio: {exc}") from exc


def obter_tema_por_nome_normalizado(
    session: Session,
    nome_normalizado: str,
) -> TemaMonitorado | None:
    return (
        session.query(TemaMonitorado)
        .filter(TemaMonitorado.nome_normalizado == nome_normalizado)
        .first()
    )


def criar_tema(
    session: Session,
    nome: str,
    descricao: str | None = None,
    ativo: bool = True,
) -> TemaMonitorado:
    """Cria um tema monitorado sem duplicar pelo nome normalizado."""
    nome_normalizado = normalizar_texto(nome)
    if not nome_normalizado:
        raise ValueError("Nome do tema nao pode ser vazio.")

    try:
        tema_existente = obter_tema_por_nome_normalizado(session, nome_normalizado)
        if tema_existente:
            return tema_existente

        tema = TemaMonitorado(
            nome=nome.strip(),
            nome_normalizado=nome_normalizado,
            descricao=descricao,
            ativo=ativo,
        )
        session.add(tema)
        session.commit()
        session.refresh(tema)
        return tema
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao criar tema: {exc}") from exc


def atualizar_tema(
    session: Session,
    tema_id: int,
    nome: str,
    descricao: str | None = None,
    ativo: bool = True,
) -> TemaMonitorado:
    """Atualiza tema monitorado recalculando o nome normalizado."""
    nome_normalizado = normalizar_texto(nome)
    if not nome_normalizado:
        raise ValueError("Nome do tema nao pode ser vazio.")

    try:
        tema = session.get(TemaMonitorado, tema_id)
        if not tema:
            raise ValueError(f"Tema nao encontrado: {tema_id}")

        duplicado = (
            session.query(TemaMonitorado)
            .filter(
                TemaMonitorado.id != tema_id,
                TemaMonitorado.nome_normalizado == nome_normalizado,
            )
            .first()
        )
        if duplicado:
            raise ValueError("Ja existe outro tema com este nome.")

        tema.nome = nome.strip()
        tema.nome_normalizado = nome_normalizado
        tema.descricao = descricao.strip() if descricao else None
        tema.ativo = bool(ativo)
        session.commit()
        session.refresh(tema)
        return tema
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao atualizar tema: {exc}") from exc


def listar_temas(
    session: Session,
    somente_ativos: bool = False,
) -> list[TemaMonitorado]:
    query = session.query(TemaMonitorado)
    if somente_ativos:
        query = query.filter(TemaMonitorado.ativo.is_(True))
    return query.order_by(TemaMonitorado.nome).all()


def ativar_tema(session: Session, tema_id: int) -> TemaMonitorado:
    try:
        tema = session.get(TemaMonitorado, tema_id)
        if not tema:
            raise ValueError(f"Tema nao encontrado: {tema_id}")
        tema.ativo = True
        session.commit()
        session.refresh(tema)
        return tema
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao ativar tema: {exc}") from exc


def desativar_tema(session: Session, tema_id: int) -> TemaMonitorado:
    try:
        tema = session.get(TemaMonitorado, tema_id)
        if not tema:
            raise ValueError(f"Tema nao encontrado: {tema_id}")
        tema.ativo = False
        session.commit()
        session.refresh(tema)
        return tema
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao desativar tema: {exc}") from exc


def excluir_tema(session: Session, tema_id: int) -> None:
    """Exclui um tema e suas palavras-chave vinculadas."""
    try:
        tema = session.get(TemaMonitorado, tema_id)
        if not tema:
            raise ValueError(f"Tema nao encontrado: {tema_id}")
        session.delete(tema)
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao excluir tema: {exc}") from exc


def obter_palavra_por_tema_e_termo(
    session: Session,
    tema_id: int,
    termo_normalizado: str,
) -> PalavraChaveMonitorada | None:
    return (
        session.query(PalavraChaveMonitorada)
        .filter(
            PalavraChaveMonitorada.tema_id == tema_id,
            PalavraChaveMonitorada.termo_normalizado == termo_normalizado,
        )
        .first()
    )


def criar_palavra_chave(
    session: Session,
    tema_id: int,
    termo: str,
    peso: int = 1,
    ativo: bool = True,
    observacao: str | None = None,
) -> PalavraChaveMonitorada:
    """Cria palavra-chave sem duplicar dentro do mesmo tema."""
    termo_normalizado = normalizar_texto(termo)
    if not termo_normalizado:
        raise ValueError("Termo da palavra-chave nao pode ser vazio.")

    try:
        tema = session.get(TemaMonitorado, tema_id)
        if not tema:
            raise ValueError(f"Tema nao encontrado: {tema_id}")

        palavra_existente = obter_palavra_por_tema_e_termo(
            session,
            tema_id,
            termo_normalizado,
        )
        if palavra_existente:
            return palavra_existente

        palavra = PalavraChaveMonitorada(
            tema_id=tema_id,
            termo=termo.strip(),
            termo_normalizado=termo_normalizado,
            ativo=ativo,
            peso=peso,
            observacao=observacao,
        )
        session.add(palavra)
        session.commit()
        session.refresh(palavra)
        return palavra
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao criar palavra-chave: {exc}") from exc


def atualizar_palavra_chave(
    session: Session,
    palavra_id: int,
    tema_id: int,
    termo: str,
    peso: int = 1,
    ativo: bool = True,
    observacao: str | None = None,
) -> PalavraChaveMonitorada:
    """Atualiza palavra-chave, incluindo troca de tema quando necessario."""
    termo_normalizado = normalizar_texto(termo)
    if not termo_normalizado:
        raise ValueError("Termo da palavra-chave nao pode ser vazio.")

    try:
        palavra = session.get(PalavraChaveMonitorada, palavra_id)
        if not palavra:
            raise ValueError(f"Palavra-chave nao encontrada: {palavra_id}")

        tema = session.get(TemaMonitorado, tema_id)
        if not tema:
            raise ValueError(f"Tema nao encontrado: {tema_id}")

        duplicada = (
            session.query(PalavraChaveMonitorada)
            .filter(
                PalavraChaveMonitorada.id != palavra_id,
                PalavraChaveMonitorada.tema_id == tema_id,
                PalavraChaveMonitorada.termo_normalizado == termo_normalizado,
            )
            .first()
        )
        if duplicada:
            raise ValueError("Ja existe esta palavra-chave neste tema.")

        palavra.tema_id = tema_id
        palavra.termo = termo.strip()
        palavra.termo_normalizado = termo_normalizado
        palavra.peso = max(1, int(peso))
        palavra.ativo = bool(ativo)
        palavra.observacao = observacao.strip() if observacao else None
        session.commit()
        session.refresh(palavra)
        return palavra
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao atualizar palavra-chave: {exc}") from exc


def listar_palavras_chave(
    session: Session,
    tema_id: int | None = None,
    somente_ativas: bool = False,
) -> list[PalavraChaveMonitorada]:
    query = session.query(PalavraChaveMonitorada).join(TemaMonitorado)
    if tema_id is not None:
        query = query.filter(PalavraChaveMonitorada.tema_id == tema_id)
    if somente_ativas:
        query = query.filter(PalavraChaveMonitorada.ativo.is_(True))
    return query.order_by(TemaMonitorado.nome, PalavraChaveMonitorada.termo).all()


def ativar_palavra_chave(
    session: Session,
    palavra_id: int,
) -> PalavraChaveMonitorada:
    try:
        palavra = session.get(PalavraChaveMonitorada, palavra_id)
        if not palavra:
            raise ValueError(f"Palavra-chave nao encontrada: {palavra_id}")
        palavra.ativo = True
        session.commit()
        session.refresh(palavra)
        return palavra
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao ativar palavra-chave: {exc}") from exc


def desativar_palavra_chave(
    session: Session,
    palavra_id: int,
) -> PalavraChaveMonitorada:
    try:
        palavra = session.get(PalavraChaveMonitorada, palavra_id)
        if not palavra:
            raise ValueError(f"Palavra-chave nao encontrada: {palavra_id}")
        palavra.ativo = False
        session.commit()
        session.refresh(palavra)
        return palavra
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao desativar palavra-chave: {exc}") from exc


def excluir_palavra_chave(session: Session, palavra_id: int) -> None:
    """Exclui uma palavra-chave monitorada."""
    try:
        palavra = session.get(PalavraChaveMonitorada, palavra_id)
        if not palavra:
            raise ValueError(f"Palavra-chave nao encontrada: {palavra_id}")
        session.delete(palavra)
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao excluir palavra-chave: {exc}") from exc


def criar_execucao_monitoramento(
    session: Session,
    tipo_execucao: str,
    status: str = "iniciada",
) -> ExecucaoMonitoramento:
    """Registra o inicio de uma execucao do fluxo de monitoramento."""
    try:
        execucao = ExecucaoMonitoramento(
            tipo_execucao=tipo_execucao,
            status=status,
            data_inicio=datetime.utcnow(),
        )
        session.add(execucao)
        session.commit()
        session.refresh(execucao)
        return execucao
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao criar execucao de monitoramento: {exc}") from exc


def _normalizar_erros_execucao(
    resumo: dict[str, Any],
    erros: list | None = None,
) -> list:
    erros_normalizados: list = []
    if erros:
        erros_normalizados.extend(erros)
    erros_resumo = resumo.get("erros")
    if isinstance(erros_resumo, list):
        erros_normalizados.extend(erros_resumo)
    elif erros_resumo:
        erros_normalizados.append(erros_resumo)

    for chave in ("coleta", "extracao", "validacao"):
        item = resumo.get(chave, {})
        if isinstance(item.get("erros"), list):
            erros_normalizados.extend(item.get("erros", []))
        elif item.get("erros"):
            erros_normalizados.append(item.get("erros"))
    return [erro for erro in erros_normalizados if erro]


def finalizar_execucao_monitoramento(
    session: Session,
    execucao_id: int,
    status: str,
    resumo: dict,
    erros: list | None = None,
) -> ExecucaoMonitoramento:
    """Finaliza execucao, calculando duracao e persistindo resumo estruturado."""
    try:
        execucao = session.get(ExecucaoMonitoramento, execucao_id)
        if not execucao:
            raise ValueError(f"Execucao nao encontrada: {execucao_id}")

        agora = datetime.utcnow()
        coleta = resumo.get("coleta", {}) or {}
        extracao = resumo.get("extracao", {}) or {}
        validacao = resumo.get("validacao", {}) or {}
        erros_normalizados = _normalizar_erros_execucao(resumo, erros)

        execucao.status = status
        execucao.data_fim = agora
        execucao.duracao_segundos = max(
            0,
            int((agora - execucao.data_inicio).total_seconds()),
        )
        execucao.fontes_processadas = int(coleta.get("fontes_processadas", 0) or 0)
        execucao.links_encontrados = int(
            coleta.get("total_links_encontrados", 0) or 0
        )
        execucao.links_novos = int(coleta.get("total_links_novos", 0) or 0)
        execucao.links_existentes = int(
            coleta.get("total_links_existentes", 0) or 0
        )
        execucao.textos_extraidos = int(extracao.get("sucessos", 0) or 0)
        execucao.textos_com_erro = int(extracao.get("erros", 0) or 0)
        execucao.noticias_relevantes = int(validacao.get("relevantes", 0) or 0)
        execucao.noticias_irrelevantes = int(validacao.get("irrelevantes", 0) or 0)
        execucao.noticias_duplicadas = int(validacao.get("duplicados", 0) or 0)
        execucao.erros = json.dumps(erros_normalizados, ensure_ascii=False)
        execucao.resumo_json = json.dumps(resumo, ensure_ascii=False)

        session.commit()
        session.refresh(execucao)
        return execucao
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(
            f"Erro ao finalizar execucao de monitoramento: {exc}"
        ) from exc


def listar_execucoes_monitoramento(
    session: Session,
    limite: int = 50,
    tipo_execucao: str | None = None,
    status: str | None = None,
) -> list[ExecucaoMonitoramento]:
    limite_seguro = max(1, min(limite, 1000))
    query = session.query(ExecucaoMonitoramento)
    if tipo_execucao:
        query = query.filter(ExecucaoMonitoramento.tipo_execucao == tipo_execucao)
    if status:
        query = query.filter(ExecucaoMonitoramento.status == status)
    return (
        query.order_by(ExecucaoMonitoramento.data_inicio.desc())
        .limit(limite_seguro)
        .all()
    )


def obter_execucao_monitoramento_por_id(
    session: Session,
    execucao_id: int,
) -> ExecucaoMonitoramento | None:
    return session.get(ExecucaoMonitoramento, execucao_id)
