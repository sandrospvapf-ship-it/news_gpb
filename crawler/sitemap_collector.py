from __future__ import annotations

import time
import xml.etree.ElementTree as ET
from datetime import datetime

from config.date_filter import converter_para_datetime, data_publicacao_permitida
from crawler.downloader import baixar_conteudo, obter_config_requisicao
from crawler.link_collector import normalizar_url, url_parece_noticia


def _deduplicar_links(links: list[str]) -> list[str]:
    vistos: set[str] = set()
    deduplicados: list[str] = []
    for link in links:
        if link not in vistos:
            vistos.add(link)
            deduplicados.append(link)
    return deduplicados


def _erro_recurso_opcional_inexistente(erro: Exception) -> bool:
    """Ignora 404 em sitemaps opcionais que muitos sites simplesmente nao possuem."""
    mensagem = str(erro).lower()
    return "404 client error" in mensagem or "not found" in mensagem


def gerar_urls_sitemap(fonte: dict) -> list[str]:
    base_url = fonte["base_url"].rstrip("/")
    urls = [
        f"{base_url}/sitemap.xml",
        f"{base_url}/sitemap_index.xml",
        f"{base_url}/post-sitemap.xml",
        f"{base_url}/news-sitemap.xml",
    ]
    return _deduplicar_links([normalizar_url(url) for url in urls])


def _extrair_urls_xml(conteudo: bytes) -> list[tuple[str, datetime | None]]:
    raiz = ET.fromstring(conteudo)
    urls: list[tuple[str, datetime | None]] = []

    for url_elemento in raiz.iter():
        if not url_elemento.tag.lower().endswith("url"):
            continue
        loc = ""
        lastmod = None
        for filho in list(url_elemento):
            tag = filho.tag.lower()
            if tag.endswith("loc") and filho.text:
                loc = filho.text.strip()
            elif tag.endswith("lastmod") and filho.text:
                lastmod = converter_para_datetime(filho.text.strip())
        if loc:
            urls.append((loc, lastmod))

    if urls:
        return urls

    # Sitemaps de indice usam <sitemap><loc>...</loc></sitemap>.
    for elemento in raiz.iter():
        if elemento.tag.lower().endswith("loc") and elemento.text:
            urls.append((elemento.text.strip(), None))
    return urls


def coletar_links_sitemap(fonte: dict, limite: int = 200) -> dict:
    """Tenta coletar links candidatos por sitemaps comuns."""
    config = obter_config_requisicao()
    links_com_data: list[tuple[datetime | None, str]] = []
    erros: list[str] = []

    for url_sitemap in gerar_urls_sitemap(fonte):
        try:
            conteudo = baixar_conteudo(url_sitemap)
            for loc, data_item in _extrair_urls_xml(conteudo):
                if data_item is not None and not data_publicacao_permitida(data_item):
                    continue
                link_normalizado = normalizar_url(loc, fonte["base_url"])
                if url_parece_noticia(link_normalizado, fonte):
                    links_com_data.append((data_item, link_normalizado))

            links_com_data.sort(key=lambda item: item[0] or datetime.min, reverse=True)
            links = _deduplicar_links([link for _data, link in links_com_data])
            if len(links) >= limite:
                links_com_data = [(None, link) for link in links[:limite]]
                break
        except Exception as exc:
            if _erro_recurso_opcional_inexistente(exc):
                continue
            erros.append(f"{url_sitemap}: {exc}")
        finally:
            time.sleep(config["sleep_seconds"])

    return {
        "fonte": fonte.get("nome", ""),
        "total_coletados": len(_deduplicar_links([link for _data, link in links_com_data])),
        "links": _deduplicar_links([link for _data, link in links_com_data])[:limite],
        "erros": erros,
    }
