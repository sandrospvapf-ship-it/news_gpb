from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy.orm import Session

from config.fontes import FONTES_MONITORADAS
from crawler.link_collector import coletar_links_fonte, normalizar_url
from crawler.rss_collector import coletar_links_feed
from crawler.sitemap_collector import coletar_links_sitemap
from database.models import Fonte
from database.repositories import (
    listar_fontes_ativas_para_coleta,
    listar_todas_fontes,
    registrar_url_processada,
    url_ja_processada,
)
from services.logging_service import obter_logger
from validators.text_normalizer import normalizar_texto


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
logger = obter_logger("monitor_service")


def _obter_max_links_por_fonte() -> int:
    try:
        return int(os.getenv("MAX_LINKS_PER_SOURCE", "100"))
    except ValueError:
        return 100


def _deduplicar_links(links: list[str]) -> list[str]:
    vistos: set[str] = set()
    deduplicados: list[str] = []
    for link in links:
        if link not in vistos:
            vistos.add(link)
            deduplicados.append(link)
    return deduplicados


def _chave_fonte(nome: str, dominio: str | None = None) -> str:
    nome_normalizado = normalizar_texto(nome)
    if dominio:
        return f"{nome_normalizado}|{dominio.lower().removeprefix('www.')}"
    return nome_normalizado


def montar_mapa_fontes_configuradas() -> dict[str, dict[str, Any]]:
    """Monta mapa para relacionar fontes do banco com config/fontes.py."""
    mapa: dict[str, dict[str, Any]] = {}
    for fonte in FONTES_MONITORADAS:
        mapa[_chave_fonte(fonte["nome"])] = fonte
        mapa[_chave_fonte(fonte["nome"], fonte["dominio"])] = fonte
    return mapa


def obter_config_fonte_por_nome(nome: str) -> dict[str, Any] | None:
    return montar_mapa_fontes_configuradas().get(_chave_fonte(nome))


def _deduplicar_paginas_entrada(paginas: list[str]) -> list[str]:
    return _deduplicar_links([normalizar_url(pagina) for pagina in paginas if pagina])


def _montar_config_fonte_banco(
    fonte_db: Fonte,
    config_inicial: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Monta configuracao de coleta usando a base_url do banco como entrada."""
    config = dict(config_inicial or {})
    base_url = normalizar_url(fonte_db.base_url)
    paginas_configuradas = config.get("paginas_entrada", []) or []
    paginas_entrada = _deduplicar_paginas_entrada([base_url, *paginas_configuradas])

    return {
        **config,
        "nome": fonte_db.nome,
        "tipo_fonte": fonte_db.tipo_fonte,
        "orgao": fonte_db.orgao,
        "dominio": fonte_db.dominio,
        "base_url": base_url,
        "paginas_entrada": paginas_entrada or [base_url],
        "padroes_url_noticia": config.get("padroes_url_noticia", []),
        "prioridade": fonte_db.prioridade,
        "ativo": fonte_db.ativo,
        "confiabilidade_fonte": fonte_db.confiabilidade_fonte,
    }


def _obter_config_fonte_db(fonte_db: Fonte) -> dict[str, Any] | None:
    mapa = montar_mapa_fontes_configuradas()
    chave_com_dominio = _chave_fonte(fonte_db.nome, fonte_db.dominio)
    config_inicial = mapa.get(chave_com_dominio) or mapa.get(_chave_fonte(fonte_db.nome))
    return _montar_config_fonte_banco(fonte_db, config_inicial)


def coletar_urls_da_fonte(session: Session, fonte_db: Fonte) -> dict[str, Any]:
    """Coleta URLs candidatas de uma fonte do banco usando a configuracao inicial."""
    erros: list[str] = []
    links: list[str] = []
    config_fonte = _obter_config_fonte_db(fonte_db)
    logger.info("Iniciando coleta da fonte %s.", fonte_db.nome)

    if not config_fonte.get("paginas_entrada"):
        erro = f"Base URL de coleta nao configurada para {fonte_db.nome}."
        logger.warning(erro)
        return {
            "fonte": fonte_db.nome,
            "links_encontrados": 0,
            "links_novos": 0,
            "links_existentes": 0,
            "links": [],
            "links_novos_urls": [],
            "links_existentes_urls": [],
            "erros": [erro],
        }

    for origem, coletor in (
        ("html", coletar_links_fonte),
        ("rss", coletar_links_feed),
        ("sitemap", coletar_links_sitemap),
    ):
        try:
            logger.info(
                "Coletando links via %s na fonte %s.",
                origem,
                fonte_db.nome,
            )
            resultado = coletor(config_fonte)
            links.extend(resultado.get("links", []))
            erros.extend(
                f"{origem}: {erro}" for erro in resultado.get("erros", [])
            )
            logger.info(
                "Coleta %s da fonte %s retornou %s link(s) e %s erro(s).",
                origem,
                fonte_db.nome,
                len(resultado.get("links", []) or []),
                len(resultado.get("erros", []) or []),
            )
        except Exception as exc:
            erros.append(f"{origem}: {exc}")
            logger.warning("Erro na coleta %s da fonte %s: %s", origem, fonte_db.nome, exc)

    max_links = _obter_max_links_por_fonte()
    links_unicos = _deduplicar_links(
        [normalizar_url(link, config_fonte["base_url"]) for link in links if link]
    )[:max_links]

    links_novos = 0
    links_existentes = 0
    links_novos_urls: list[str] = []
    links_existentes_urls: list[str] = []

    for link in links_unicos:
        try:
            ja_existia = url_ja_processada(session, link)
            registrar_url_processada(
                session,
                fonte_id=fonte_db.id,
                url=link,
                status="pendente",
            )
            if ja_existia:
                links_existentes += 1
                links_existentes_urls.append(link)
            else:
                links_novos += 1
                links_novos_urls.append(link)
        except Exception as exc:
            erros.append(f"registro {link}: {exc}")
            logger.warning("Erro ao registrar URL %s: %s", link, exc)

    logger.info(
        "Coleta da fonte %s finalizada: encontrados=%s novos=%s existentes=%s erros=%s.",
        fonte_db.nome,
        len(links_unicos),
        links_novos,
        links_existentes,
        len(erros),
    )
    return {
        "fonte": fonte_db.nome,
        "links_encontrados": len(links_unicos),
        "links_novos": links_novos,
        "links_existentes": links_existentes,
        "links": links_unicos,
        "links_novos_urls": links_novos_urls,
        "links_existentes_urls": links_existentes_urls,
        "erros": erros,
    }


def coletar_urls_todas_fontes(
    session: Session,
    somente_ativas: bool = True,
) -> dict[str, Any]:
    """Executa a coleta de URLs para todas as fontes selecionadas."""
    fontes = (
        listar_fontes_ativas_para_coleta(session)
        if somente_ativas
        else listar_todas_fontes(session)
    )
    resumo = {
        "fontes_processadas": 0,
        "total_links_encontrados": 0,
        "total_links_novos": 0,
        "total_links_existentes": 0,
        "links": [],
        "links_novos_urls": [],
        "links_existentes_urls": [],
        "erros": [],
        "por_fonte": [],
    }

    for fonte in fontes:
        try:
            resultado_fonte = coletar_urls_da_fonte(session, fonte)
            resumo["fontes_processadas"] += 1
            resumo["total_links_encontrados"] += resultado_fonte["links_encontrados"]
            resumo["total_links_novos"] += resultado_fonte["links_novos"]
            resumo["total_links_existentes"] += resultado_fonte["links_existentes"]
            resumo["links"].extend(resultado_fonte.get("links", []))
            resumo["links_novos_urls"].extend(
                resultado_fonte.get("links_novos_urls", [])
            )
            resumo["links_existentes_urls"].extend(
                resultado_fonte.get("links_existentes_urls", [])
            )
            resumo["erros"].extend(resultado_fonte["erros"])
            resumo["por_fonte"].append(resultado_fonte)
        except Exception as exc:
            erro = f"{fonte.nome}: {exc}"
            resumo["erros"].append(erro)
            resumo["por_fonte"].append(
                {
                    "fonte": fonte.nome,
                    "links_encontrados": 0,
                    "links_novos": 0,
                    "links_existentes": 0,
                    "links": [],
                    "links_novos_urls": [],
                    "links_existentes_urls": [],
                    "erros": [erro],
                }
            )

    return resumo
