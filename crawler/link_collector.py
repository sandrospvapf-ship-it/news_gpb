from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup
from dotenv import load_dotenv

from config.date_filter import (
    converter_para_datetime,
    data_publicacao_permitida,
    obter_data_minima_publicacao,
)
from crawler.downloader import baixar_html, obter_config_requisicao


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


PADROES_URL_IGNORADA = (
    "/wp-content/",
    "/wp-json/",
    "/feed/",
    "/tag/",
    "/tags/",
    "/author/",
    "/categoria/",
    "/category/",
    "/page/",
    "/login",
    "/sobre",
    "/contato",
    "/expediente",
    "/politica-de-privacidade",
    "/termos",
    "/privacy",
    "/?s=",
    "/anteriores/",
    "/acesso-a-informacao/",
    "/canais-de-atendimento/",
    "/servicos/",
    "/serviços/",
    "/albuns-de-fotos",
    "/album",
    "/galeria",
    "mailto:",
    "tel:",
    "javascript:",
    "facebook.com",
    "instagram.com",
    "x.com",
    "twitter.com",
    "youtube.com",
    "whatsapp",
)

EXTENSOES_IGNORADAS = (
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".webp",
    ".svg",
    ".pdf",
    ".zip",
    ".rar",
    ".mp3",
    ".mp4",
    ".avi",
    ".mov",
)

SEGMENTOS_GOVBR_NAO_NOTICIA = {
    "noticias",
    "nacionais",
    "ultimas",
    "estaduais",
    "anteriores",
    "janeiro",
    "fevereiro",
    "marco",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
    "leiloes",
    "leilões",
}

SEGMENTOS_LISTAGEM_NAO_NOTICIA = {
    "noticias",
    "noticia",
    "seguranca",
    "segurança",
    "politica",
    "política",
    "regiao",
    "região",
    "regional",
    "geral",
    "ultimas-noticias",
    "ultimas",
}

ORDEM_MESES_GOVBR = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "marÃ§o": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}

MESES_URL = {
    "janeiro": 1,
    "fevereiro": 2,
    "marco": 3,
    "marco": 3,
    "abril": 4,
    "maio": 5,
    "junho": 6,
    "julho": 7,
    "agosto": 8,
    "setembro": 9,
    "outubro": 10,
    "novembro": 11,
    "dezembro": 12,
}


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


def _fonte_govbr(fonte: dict) -> bool:
    dominio = (fonte.get("dominio") or "").lower()
    base_url = (fonte.get("base_url") or "").lower()
    return "gov.br" in dominio or "gov.br" in base_url


def _normalizar_govbr(valor: str | None) -> str:
    """Normaliza rotulos do gov.br para comparar tipos sem depender de acento."""
    if not valor:
        return ""
    texto = unicodedata.normalize("NFKD", valor)
    texto = "".join(
        caractere for caractere in texto if not unicodedata.combining(caractere)
    )
    return texto.strip().lower()


def _tipo_govbr(item: dict) -> str:
    return _normalizar_govbr(
        item.get("type_title")
        or item.get("Type")
        or item.get("@type")
        or item.get("portal_type")
        or ""
    )


def _data_item_govbr(item: dict):
    return converter_para_datetime(
        item.get("effective")
        or item.get("EffectiveDate")
        or item.get("created")
        or item.get("CreationDate")
        or item.get("modified")
        or item.get("ModificationDate")
        or item.get("date")
        or item.get("Date")
    )


def _url_item_govbr(item: dict) -> str:
    dados_noticia = item.get("dados_noticia")
    if isinstance(dados_noticia, list):
        for dados in dados_noticia:
            if isinstance(dados, dict) and dados.get("url_noticia"):
                return str(dados["url_noticia"])

    return str(
        item.get("getURL")
        or item.get("@id")
        or item.get("url")
        or item.get("href")
        or ""
    )


def _url_respeita_corte_temporal(url: str) -> bool:
    """Usa ano/mes no caminho da URL para descartar conteudo claramente antigo."""
    data_minima = obter_data_minima_publicacao()
    partes = [
        _normalizar_govbr(parte)
        for parte in urlparse(normalizar_url(url)).path.split("/")
        if parte
    ]

    for indice, parte in enumerate(partes):
        if not (parte.isdigit() and len(parte) == 4):
            continue

        ano = int(parte)
        if ano < data_minima.year:
            return False
        if ano > data_minima.year:
            return True

        proximo = partes[indice + 1] if indice + 1 < len(partes) else ""
        mes = MESES_URL.get(proximo)
        if mes is not None and mes < data_minima.month:
            return False
    return True


def _extrair_window_data_govbr(html: str) -> dict:
    """Extrai o JSON window.__data usado por paginas React do gov.br."""
    marcador = "window.__data="
    inicio = html.find(marcador)
    if inicio < 0:
        return {}

    inicio += len(marcador)
    fim = html.find("</script>", inicio)
    if fim < 0:
        return {}

    bruto = html[inicio:fim].strip().rstrip(";")
    bruto = re.sub(r":\s*undefined(?=,|\})", ": null", bruto)
    try:
        return json.loads(bruto)
    except json.JSONDecodeError:
        return {}


def _itens_govbr(html: str) -> list[dict]:
    dados = _extrair_window_data_govbr(html)
    conteudo = dados.get("content", {}).get("data", {})
    itens = conteudo.get("items", [])
    return [item for item in itens if isinstance(item, dict)]


def _itens_querystring_govbr(html: str) -> list[dict]:
    """Extrai resultados carregados dinamicamente pelo bloco de busca do gov.br."""
    dados = _extrair_window_data_govbr(html)
    querystring = dados.get("querystringsearch", {})
    itens: list[dict] = []

    if isinstance(querystring.get("items"), list):
        itens.extend(
            item for item in querystring["items"] if isinstance(item, dict)
        )

    subrequests = querystring.get("subrequests", {})
    if isinstance(subrequests, dict):
        for subrequest in subrequests.values():
            if not isinstance(subrequest, dict):
                continue
            sub_itens = subrequest.get("items", [])
            if isinstance(sub_itens, list):
                itens.extend(item for item in sub_itens if isinstance(item, dict))

    return itens


def _govbr_caminho_parece_noticia(caminho: str) -> bool:
    partes = [parte for parte in caminho.strip("/").split("/") if parte]
    if not partes:
        return False

    ultimo = partes[-1].lower()
    if ultimo in SEGMENTOS_GOVBR_NAO_NOTICIA:
        return False
    if ultimo.isdigit() and len(ultimo) == 4:
        return False
    if any(parte.lower() in {"@@images", "@@download"} for parte in partes):
        return False
    return _slug_parece_noticia(caminho) or (ultimo.isdigit() and len(ultimo) > 4)


def normalizar_url(url: str, base_url: str | None = None) -> str:
    """Normaliza URL preservando caminho, query e caracteres especiais."""
    if not url:
        return ""

    url_absoluta = urljoin(base_url, url.strip()) if base_url else url.strip()
    partes = urlparse(url_absoluta)

    if partes.scheme in {"mailto", "tel", "javascript"}:
        return url_absoluta

    esquema = partes.scheme.lower() or "https"
    dominio = partes.netloc.lower()
    caminho = partes.path or "/"

    if caminho != "/" and caminho.endswith("/"):
        caminho = caminho.rstrip("/")

    return urlunparse((esquema, dominio, caminho, "", partes.query, ""))


def obter_dominio(url: str) -> str:
    return urlparse(normalizar_url(url)).netloc.lower()


def _normalizar_dominio(dominio: str) -> str:
    dominio_limpo = dominio.lower().strip()
    if dominio_limpo.startswith("http://") or dominio_limpo.startswith("https://"):
        dominio_limpo = urlparse(dominio_limpo).netloc.lower()
    return dominio_limpo.removeprefix("www.")


def mesmo_dominio(url: str, dominio: str) -> bool:
    dominio_url = _normalizar_dominio(obter_dominio(url))
    dominio_fonte = _normalizar_dominio(dominio)
    return dominio_url == dominio_fonte or dominio_url.endswith(f".{dominio_fonte}")


def url_deve_ser_ignorada(url: str) -> bool:
    url_normalizada = normalizar_url(url)
    url_minuscula = url_normalizada.lower()
    caminho = urlparse(url_normalizada).path.lower()

    if any(padrao in url_minuscula for padrao in PADROES_URL_IGNORADA):
        return True
    if "/http://" in caminho or "/https://" in caminho:
        return True
    if caminho.endswith(EXTENSOES_IGNORADAS):
        return True
    return False


def _slug_parece_noticia(caminho: str) -> bool:
    partes_caminho = [parte for parte in caminho.strip("/").split("/") if parte]
    if not partes_caminho:
        return False

    ultimo_segmento = partes_caminho[-1]
    palavras_slug = [parte for parte in ultimo_segmento.split("-") if len(parte) >= 2]
    return len(caminho) >= 18 and len(palavras_slug) >= 3


def _caminho_parece_listagem(caminho: str) -> bool:
    partes_caminho = [parte.lower() for parte in caminho.strip("/").split("/") if parte]
    if not partes_caminho:
        return True
    ultimo_segmento = partes_caminho[-1]
    if ultimo_segmento in SEGMENTOS_LISTAGEM_NAO_NOTICIA:
        return True
    return len(partes_caminho) <= 2 and not _slug_parece_noticia(caminho)


def url_parece_noticia(url: str, fonte: dict) -> bool:
    url_normalizada = normalizar_url(url, fonte.get("base_url"))
    if not mesmo_dominio(url_normalizada, fonte["dominio"]):
        return False
    if url_deve_ser_ignorada(url_normalizada):
        return False
    if not _url_respeita_corte_temporal(url_normalizada):
        return False

    url_minuscula = url_normalizada.lower()
    caminho = urlparse(url_normalizada).path
    if _caminho_parece_listagem(caminho):
        return False

    padroes = fonte.get("padroes_url_noticia") or []
    if padroes:
        contem_padrao = any(padrao.lower() in url_minuscula for padrao in padroes)
        if not contem_padrao:
            return False
        if _fonte_govbr(fonte):
            return _govbr_caminho_parece_noticia(urlparse(url_normalizada).path)
        return True

    return _slug_parece_noticia(caminho)


def extrair_links_html(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    links: list[str] = []

    for tag in soup.find_all("a", href=True):
        href = tag.get("href")
        if not href:
            continue
        link = normalizar_url(href, base_url)
        if link:
            links.append(link)

    return _deduplicar_links(links)


def extrair_links_govbr_json(html: str, base_url: str, fonte: dict) -> list[str]:
    """Extrai noticias declaradas no JSON embutido das paginas gov.br."""
    links_com_data: list[tuple[object, str]] = []
    for item in [*_itens_querystring_govbr(html), *_itens_govbr(html)]:
        tipo = _tipo_govbr(item)
        if "noticia" not in tipo and "news item" not in tipo:
            continue
        data_item = _data_item_govbr(item)
        if data_item is not None and not data_publicacao_permitida(data_item):
            continue
        url_item = _url_item_govbr(item)
        if not url_item:
            continue
        link = normalizar_url(url_item, base_url)
        if (
            mesmo_dominio(link, fonte["dominio"])
            and not url_deve_ser_ignorada(link)
            and _url_respeita_corte_temporal(link)
        ):
            links_com_data.append((data_item, link))

    links_com_data.sort(
        key=lambda item: item[0] or obter_data_minima_publicacao(),
        reverse=True,
    )
    return _deduplicar_links([link for _data, link in links_com_data])


def extrair_paginas_govbr_json(html: str, base_url: str, fonte: dict) -> list[str]:
    """Extrai paginas de listagem gov.br que podem conter noticias em subpastas."""
    paginas: list[str] = []
    for item in _itens_govbr(html):
        tipo = _tipo_govbr(item)
        if not any(
            marcador in tipo
            for marcador in ("pagina", "document", "pasta", "folder", "collection")
        ):
            continue
        url_item = item.get("@id") or item.get("url") or item.get("href")
        if not url_item:
            continue
        pagina = normalizar_url(url_item, base_url)
        if not mesmo_dominio(pagina, fonte["dominio"]):
            continue
        if url_deve_ser_ignorada(pagina):
            continue
        if not _url_respeita_corte_temporal(pagina):
            continue
        if any(padrao.lower() in pagina.lower() for padrao in fonte.get("padroes_url_noticia", [])):
            paginas.append(pagina)
    return _deduplicar_links(paginas)


def _ordenar_paginas_govbr(paginas: list[str]) -> list[str]:
    def chave(pagina: str) -> tuple[int, int, str]:
        partes = [parte.lower() for parte in urlparse(pagina).path.split("/") if parte]
        ultimo = partes[-1] if partes else ""
        if ultimo.isdigit() and len(ultimo) == 4:
            return (3, int(ultimo), pagina)
        if ultimo in ORDEM_MESES_GOVBR:
            return (2, ORDEM_MESES_GOVBR[ultimo], pagina)
        return (1, 0, pagina)

    return sorted(_deduplicar_links(paginas), key=chave, reverse=True)


def _deve_aprofundar_govbr(pagina_atual: str) -> bool:
    caminho = urlparse(pagina_atual).path.rstrip("/").lower()
    return not caminho.endswith("/noticias")


def _coletar_links_pagina_detalhado(url_pagina: str, fonte: dict) -> tuple[list[str], list[str]]:
    """Coleta e filtra links candidatos a noticia em uma pagina HTML."""
    config = obter_config_requisicao()
    try:
        html = baixar_html(url_pagina)
        links_extraidos = extrair_links_html(html, url_pagina)
        paginas_descobertas: list[str] = []
        if _fonte_govbr(fonte):
            links_extraidos.extend(extrair_links_govbr_json(html, url_pagina, fonte))
            paginas_descobertas = extrair_paginas_govbr_json(html, url_pagina, fonte)
        links_filtrados = [
            link
            for link in links_extraidos
            if mesmo_dominio(link, fonte["dominio"]) and url_parece_noticia(link, fonte)
        ]
        return _deduplicar_links(links_filtrados), paginas_descobertas
    finally:
        time.sleep(config["sleep_seconds"])


def coletar_links_pagina(url_pagina: str, fonte: dict) -> list[str]:
    links, _paginas = _coletar_links_pagina_detalhado(url_pagina, fonte)
    return links


def coletar_links_fonte(fonte: dict) -> dict:
    """Coleta links candidatos usando as paginas de entrada da fonte."""
    max_links = _obter_max_links_por_fonte()
    try:
        max_paginas_descobertas = int(os.getenv("MAX_DISCOVERY_PAGES_PER_SOURCE", "30"))
    except ValueError:
        max_paginas_descobertas = 30
    links: list[str] = []
    erros: list[str] = []
    fila_paginas: list[tuple[str, int]] = [
        (pagina, 0) for pagina in fonte.get("paginas_entrada", [])
    ]
    paginas_visitadas: set[str] = set()

    while fila_paginas:
        pagina, profundidade = fila_paginas.pop(0)
        pagina_normalizada = normalizar_url(pagina, fonte.get("base_url"))
        if pagina_normalizada in paginas_visitadas:
            continue
        paginas_visitadas.add(pagina_normalizada)
        try:
            links_pagina, paginas_descobertas = _coletar_links_pagina_detalhado(
                pagina_normalizada,
                fonte,
            )
            links.extend(links_pagina)
            links = _deduplicar_links(links)
            if _fonte_govbr(fonte) and profundidade < 3:
                novas_paginas: list[tuple[str, int]] = []
                for pagina_descoberta in _ordenar_paginas_govbr(paginas_descobertas):
                    if (
                        len(paginas_visitadas)
                        + len(fila_paginas)
                        + len(novas_paginas)
                        >= max_paginas_descobertas
                    ):
                        break
                    if pagina_descoberta not in paginas_visitadas:
                        novas_paginas.append((pagina_descoberta, profundidade + 1))
                if _deve_aprofundar_govbr(pagina_normalizada):
                    fila_paginas = novas_paginas + fila_paginas
                else:
                    fila_paginas.extend(novas_paginas)
            if len(links) >= max_links:
                links = links[:max_links]
                break
        except Exception as exc:
            erros.append(f"{pagina_normalizada}: {exc}")

    return {
        "fonte": fonte.get("nome", ""),
        "total_coletados": len(links),
        "links": links,
        "erros": erros,
    }
