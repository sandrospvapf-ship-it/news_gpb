from __future__ import annotations

import os
import time
from datetime import datetime

import feedparser

from config.date_filter import converter_para_datetime, data_publicacao_permitida
from crawler.downloader import baixar_conteudo, obter_config_requisicao
from crawler.link_collector import normalizar_url, url_parece_noticia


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


def _erro_recurso_opcional_inexistente(erro: Exception) -> bool:
    """Ignora 404 em feeds opcionais testados por convencao."""
    mensagem = str(erro).lower()
    return "404 client error" in mensagem or "not found" in mensagem


def gerar_urls_feed(fonte: dict) -> list[str]:
    base_url = fonte["base_url"].rstrip("/")
    urls = [
        f"{base_url}/feed/",
        f"{base_url}/rss/",
        f"{base_url}/feed",
        f"{base_url}/rss",
    ]
    return _deduplicar_links([normalizar_url(url) for url in urls])


def _data_entrada_feed(entrada) -> datetime | None:
    for campo_parseado in ("published_parsed", "updated_parsed", "created_parsed"):
        valor = entrada.get(campo_parseado)
        if valor:
            try:
                return datetime(*valor[:6])
            except (TypeError, ValueError):
                pass
    return converter_para_datetime(
        entrada.get("published")
        or entrada.get("updated")
        or entrada.get("created")
        or entrada.get("date")
    )


def coletar_links_feed(fonte: dict) -> dict:
    """Tenta coletar links por feeds RSS comuns."""
    config = obter_config_requisicao()
    max_links = _obter_max_links_por_fonte()
    links_com_data: list[tuple[datetime | None, str]] = []
    erros: list[str] = []

    for url_feed in gerar_urls_feed(fonte):
        try:
            conteudo = baixar_conteudo(url_feed)
            feed = feedparser.parse(conteudo)
            for entrada in feed.entries:
                data_entrada = _data_entrada_feed(entrada)
                if data_entrada is not None and not data_publicacao_permitida(data_entrada):
                    continue
                link = entrada.get("link")
                if not link:
                    continue
                link_normalizado = normalizar_url(link, fonte["base_url"])
                if url_parece_noticia(link_normalizado, fonte):
                    links_com_data.append((data_entrada, link_normalizado))

            links_com_data.sort(key=lambda item: item[0] or datetime.min, reverse=True)
            links = _deduplicar_links([link for _data, link in links_com_data])
            if len(links) >= max_links:
                links_com_data = [(None, link) for link in links[:max_links]]
                break
        except Exception as exc:
            if _erro_recurso_opcional_inexistente(exc):
                continue
            erros.append(f"{url_feed}: {exc}")
        finally:
            time.sleep(config["sleep_seconds"])

    return {
        "fonte": fonte.get("nome", ""),
        "total_coletados": len(_deduplicar_links([link for _data, link in links_com_data])),
        "links": _deduplicar_links([link for _data, link in links_com_data])[:max_links],
        "erros": erros,
    }
