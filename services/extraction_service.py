from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy.orm import Session

from config.date_filter import data_publicacao_permitida, motivo_data_antiga
from crawler.article_extractor import extrair_artigo_de_html
from crawler.downloader import baixar_html, obter_config_requisicao
from crawler.link_collector import url_parece_noticia
from database.models import UrlProcessada
from database.repositories import (
    atualizar_status_url,
    obter_url_processada,
    listar_urls_pendentes_para_extracao,
    salvar_texto_extraido,
)
from services.deduplication_service import gerar_hash_noticia
from services.event_grouping_service import agrupar_texto
from services.logging_service import obter_logger
from services.monitor_service import obter_config_fonte_por_nome


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
logger = obter_logger("extraction_service")


def _obter_int_env(nome: str, padrao: int) -> int:
    try:
        return int(os.getenv(nome, str(padrao)))
    except ValueError:
        return padrao


def obter_limite_extracao_padrao() -> int:
    return _obter_int_env("MAX_EXTRACTIONS_PER_RUN", 50)


def obter_tamanho_minimo_texto() -> int:
    return _obter_int_env("MIN_ARTICLE_TEXT_LENGTH", 200)


def _montar_config_fonte_url(url_processada: UrlProcessada) -> dict[str, Any] | None:
    fonte = url_processada.fonte
    if not fonte:
        return None

    config_inicial = obter_config_fonte_por_nome(fonte.nome) or {}
    return {
        **config_inicial,
        "nome": fonte.nome,
        "dominio": fonte.dominio,
        "base_url": fonte.base_url,
        "padroes_url_noticia": config_inicial.get("padroes_url_noticia", []),
    }


def _url_pendente_parece_noticia(url_processada: UrlProcessada) -> bool:
    config_fonte = _montar_config_fonte_url(url_processada)
    if not config_fonte:
        return True
    return url_parece_noticia(url_processada.url, config_fonte)


def extrair_texto_url(session: Session, url_processada: UrlProcessada) -> dict[str, Any]:
    """Extrai e persiste o texto de uma URL pendente."""
    config = obter_config_requisicao()
    logger.info("Iniciando extracao de texto: %s", url_processada.url)
    try:
        if not _url_pendente_parece_noticia(url_processada):
            motivo = "URL de listagem ou categoria ignorada antes da extracao."
            atualizar_status_url(
                session,
                url_processada.url,
                "processada_irrelevante",
                motivo_descarte=motivo,
                erro=None,
            )
            logger.info("%s URL=%s", motivo, url_processada.url)
            return {
                "url": url_processada.url,
                "sucesso": False,
                "ignorada": True,
                "titulo": None,
                "texto_tamanho": 0,
                "metodo_extracao": "ignorada",
                "erro": None,
            }

        html = baixar_html(url_processada.url)
        artigo = extrair_artigo_de_html(html, url_processada.url)
        data_publicacao = artigo.get("data_publicacao")
        if not data_publicacao_permitida(data_publicacao):
            motivo = motivo_data_antiga(data_publicacao)
            atualizar_status_url(
                session,
                url_processada.url,
                "processada_irrelevante",
                motivo_descarte=motivo,
                erro=None,
            )
            logger.info("%s URL=%s", motivo, url_processada.url)
            return {
                "url": url_processada.url,
                "sucesso": False,
                "ignorada": True,
                "titulo": artigo.get("titulo"),
                "texto_tamanho": 0,
                "metodo_extracao": "ignorada_por_data",
                "erro": None,
            }

        texto_limpo = artigo.get("texto_limpo") or artigo.get("texto") or ""
        texto_tamanho = len(texto_limpo)

        if texto_tamanho < obter_tamanho_minimo_texto():
            raise ValueError(
                "Texto extraido abaixo do tamanho minimo "
                f"({texto_tamanho} caracteres)."
            )

        hash_conteudo = gerar_hash_noticia(
            artigo.get("titulo"),
            texto_limpo,
        )

        texto_extraido = salvar_texto_extraido(
            session,
            {
                "url_processada_id": url_processada.id,
                "fonte_id": url_processada.fonte_id,
                "url": url_processada.url,
                "titulo": artigo.get("titulo"),
                "subtitulo": artigo.get("subtitulo"),
                "autor": artigo.get("autor"),
                "data_publicacao": data_publicacao,
                "texto": artigo.get("texto") or texto_limpo,
                "texto_limpo": texto_limpo,
                "html_tamanho": artigo.get("html_tamanho"),
                "texto_tamanho": texto_tamanho,
                "metodo_extracao": artigo.get("metodo_extracao"),
                "hash_conteudo": hash_conteudo,
                "erro_extracao": None,
            },
        )
        atualizar_status_url(session, url_processada.url, "texto_extraido")
        # Uma falha de agrupamento nao invalida uma extracao ja preservada.
        agrupamento = None
        try:
            vinculo = agrupar_texto(session, texto_extraido)
            agrupamento = vinculo.tipo if vinculo else None
        except Exception:
            session.rollback()
            logger.exception("Agrupamento adiado para a validacao: %s", url_processada.url)
        logger.info(
            "Texto extraido com sucesso: %s (%s caracteres).",
            url_processada.url,
            texto_tamanho,
        )

        return {
            "url": url_processada.url,
            "sucesso": True,
            "agrupamento": agrupamento,
            "ignorada": False,
            "titulo": artigo.get("titulo"),
            "texto_tamanho": texto_tamanho,
            "metodo_extracao": artigo.get("metodo_extracao"),
            "erro": None,
        }
    except Exception as exc:
        mensagem = str(exc)
        logger.warning("Falha ao extrair texto de %s: %s", url_processada.url, mensagem)
        try:
            atualizar_status_url(
                session,
                url_processada.url,
                "erro",
                erro=mensagem,
            )
        except Exception as erro_status:
            mensagem = f"{mensagem} | falha ao atualizar status: {erro_status}"

        return {
            "url": url_processada.url,
            "sucesso": False,
            "ignorada": False,
            "titulo": None,
            "texto_tamanho": 0,
            "metodo_extracao": "falha",
            "erro": mensagem,
        }
    finally:
        time.sleep(config["sleep_seconds"])


def extrair_textos_pendentes(
    session: Session,
    fonte_id: int | None = None,
    limite: int | None = None,
    urls_prioritarias: list[str] | None = None,
    preencher_com_pendentes: bool = True,
) -> dict[str, Any]:
    """Processa lote de URLs pendentes sem interromper por erro individual."""
    limite_final = limite or obter_limite_extracao_padrao()
    urls: list[UrlProcessada] = []
    ids_priorizados: set[int] = set()

    # No fluxo completo, prioriza os links que acabaram de ser coletados.
    for url in urls_prioritarias or []:
        if len(urls) >= limite_final:
            break
        url_processada = obter_url_processada(session, url)
        if not url_processada or url_processada.status != "pendente":
            continue
        if fonte_id is not None and url_processada.fonte_id != fonte_id:
            continue
        if url_processada.id in ids_priorizados:
            continue
        if url_processada.fonte and not url_processada.fonte.ativo:
            continue
        urls.append(url_processada)
        ids_priorizados.add(url_processada.id)

    limite_restante = max(0, limite_final - len(urls))
    if limite_restante and preencher_com_pendentes:
        urls_complementares = listar_urls_pendentes_para_extracao(
            session,
            fonte_id=fonte_id,
            limite=limite_restante,
        )
        urls.extend(
            url
            for url in urls_complementares
            if url.id not in ids_priorizados
        )

    resumo: dict[str, Any] = {
        "total_processadas": 0,
        "sucessos": 0,
        "erros": 0,
        "ignoradas": 0,
        "resultados": [],
    }

    if not urls:
        logger.info("Nenhuma URL pendente encontrada para extracao neste lote.")
        return resumo

    logger.info("Iniciando lote de extracao com %s URL(s).", len(urls))
    for indice, url_processada in enumerate(urls, start=1):
        logger.info(
            "Extracao %s/%s: %s",
            indice,
            len(urls),
            url_processada.url,
        )
        resultado = extrair_texto_url(session, url_processada)
        resumo["total_processadas"] += 1
        if resultado["sucesso"]:
            resumo["sucessos"] += 1
        elif resultado.get("ignorada"):
            resumo["ignoradas"] += 1
        else:
            resumo["erros"] += 1
        resumo["resultados"].append(resultado)

    logger.info(
        "Lote de extracao finalizado: processadas=%s sucessos=%s ignoradas=%s erros=%s.",
        resumo["total_processadas"],
        resumo["sucessos"],
        resumo["ignoradas"],
        resumo["erros"],
    )
    return resumo
