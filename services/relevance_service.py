from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from config.date_filter import data_publicacao_permitida, motivo_data_antiga
from database.repositories import (
    atualizar_status_url,
    listar_municipios_ativos_para_validacao,
    listar_palavras_chave_ativas_para_validacao,
    listar_textos_extraidos_para_validacao,
    noticia_ja_existe_por_hash,
    noticia_ja_existe_por_url,
)
from services.logging_service import obter_logger
from services.event_grouping_service import agrupar_texto
from services.news_service import salvar_noticia_relevante_com_ocorrencias
from validators.relevance_validator import validar_relevancia_texto


logger = obter_logger("relevance_service")


def validar_texto_extraido(session: Session, texto_extraido) -> dict[str, Any]:
    """Valida um texto extraido e atualiza o status da URL relacionada."""
    logger.info("Iniciando validacao de relevancia: %s", texto_extraido.url)
    try:
        if not data_publicacao_permitida(texto_extraido.data_publicacao):
            motivo = motivo_data_antiga(texto_extraido.data_publicacao)
            atualizar_status_url(
                session,
                texto_extraido.url,
                "processada_irrelevante",
                motivo_descarte=motivo,
                erro=None,
            )
            logger.info("Texto ignorado por data antiga: %s", texto_extraido.url)
            return {
                "url": texto_extraido.url,
                "relevante": False,
                "duplicado": False,
                "erro": None,
                "motivo": motivo,
                "municipios_encontrados": [],
                "palavras_chave_encontradas": [],
            }

        try:
            agrupar_texto(session, texto_extraido)
        except Exception:
            session.rollback()
            logger.exception("Falha ao agrupar; mantendo validacao individual: %s", texto_extraido.url)

        municipios = listar_municipios_ativos_para_validacao(session)
        palavras_chave = listar_palavras_chave_ativas_para_validacao(session)
        texto = texto_extraido.texto_limpo or texto_extraido.texto

        resultado = validar_relevancia_texto(
            titulo=texto_extraido.titulo,
            subtitulo=texto_extraido.subtitulo,
            texto=texto,
            municipios=municipios,
            palavras_chave=palavras_chave,
        )

        if not resultado["relevante"]:
            atualizar_status_url(
                session,
                texto_extraido.url,
                "processada_irrelevante",
                motivo_descarte=resultado["motivo"],
            )
            logger.info(
                "Texto classificado como irrelevante: %s (%s).",
                texto_extraido.url,
                resultado["motivo"],
            )
            return {
                "url": texto_extraido.url,
                "relevante": False,
                "duplicado": False,
                "erro": None,
                "motivo": resultado["motivo"],
                "municipios_encontrados": resultado["municipios_encontrados"],
                "palavras_chave_encontradas": resultado["palavras_chave_encontradas"],
            }

        if noticia_ja_existe_por_url(session, texto_extraido.url):
            atualizar_status_url(session, texto_extraido.url, "processada_relevante")
            logger.info("Noticia duplicada por URL: %s", texto_extraido.url)
            return {
                "url": texto_extraido.url,
                "relevante": True,
                "duplicado": True,
                "erro": None,
                "motivo": "Notícia duplicada por URL.",
                "municipios_encontrados": resultado["municipios_encontrados"],
                "palavras_chave_encontradas": resultado["palavras_chave_encontradas"],
            }

        if noticia_ja_existe_por_hash(session, texto_extraido.hash_conteudo):
            atualizar_status_url(session, texto_extraido.url, "processada_relevante")
            logger.info("Noticia duplicada por hash: %s", texto_extraido.url)
            return {
                "url": texto_extraido.url,
                "relevante": True,
                "duplicado": True,
                "erro": None,
                "motivo": "Notícia duplicada por hash de conteúdo.",
                "municipios_encontrados": resultado["municipios_encontrados"],
                "palavras_chave_encontradas": resultado["palavras_chave_encontradas"],
            }

        noticia = salvar_noticia_relevante_com_ocorrencias(
            session,
            texto_extraido,
            resultado,
        )
        atualizar_status_url(session, texto_extraido.url, "processada_relevante")
        logger.info("Noticia relevante salva: %s", texto_extraido.url)

        return {
            "url": texto_extraido.url,
            "noticia_id": noticia.id,
            "relevante": True,
            "duplicado": False,
            "erro": None,
            "motivo": resultado["motivo"],
            "municipios_encontrados": resultado["municipios_encontrados"],
            "palavras_chave_encontradas": resultado["palavras_chave_encontradas"],
        }
    except Exception as exc:
        mensagem = str(exc)
        logger.warning("Erro na validacao de %s: %s", texto_extraido.url, mensagem)
        try:
            atualizar_status_url(session, texto_extraido.url, "erro", erro=mensagem)
        except Exception as erro_status:
            mensagem = f"{mensagem} | falha ao atualizar status: {erro_status}"

        return {
            "url": texto_extraido.url,
            "relevante": False,
            "duplicado": False,
            "erro": mensagem,
            "motivo": "Erro durante validação de relevância.",
            "municipios_encontrados": [],
            "palavras_chave_encontradas": [],
        }


def validar_textos_extraidos(
    session: Session,
    fonte_id: int | None = None,
    limite: int = 50,
) -> dict[str, Any]:
    """Valida lote de textos extraidos sem interromper por falha individual."""
    textos = listar_textos_extraidos_para_validacao(
        session,
        fonte_id=fonte_id,
        limite=limite,
    )
    resumo: dict[str, Any] = {
        "total_processados": 0,
        "relevantes": 0,
        "irrelevantes": 0,
        "duplicados": 0,
        "erros": 0,
        "resultados": [],
    }

    if not textos:
        logger.info("Nenhum texto extraido aguardando validacao neste lote.")
        return resumo

    logger.info("Iniciando lote de validacao com %s texto(s).", len(textos))
    for indice, texto in enumerate(textos, start=1):
        logger.info("Validacao %s/%s: %s", indice, len(textos), texto.url)
        resultado = validar_texto_extraido(session, texto)
        resumo["total_processados"] += 1
        if resultado["erro"]:
            resumo["erros"] += 1
        elif resultado["duplicado"]:
            resumo["duplicados"] += 1
        elif resultado["relevante"]:
            resumo["relevantes"] += 1
        else:
            resumo["irrelevantes"] += 1
        resumo["resultados"].append(resultado)

    logger.info(
        "Lote de validacao finalizado: processados=%s relevantes=%s irrelevantes=%s duplicados=%s erros=%s.",
        resumo["total_processados"],
        resumo["relevantes"],
        resumo["irrelevantes"],
        resumo["duplicados"],
        resumo["erros"],
    )
    return resumo
