from __future__ import annotations

import json
import re
from datetime import datetime

import trafilatura
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from readability import Document


def _extrair_window_data_govbr(html: str) -> dict:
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
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        return {}

    conteudo = dados.get("content", {}).get("data", {})
    return conteudo if isinstance(conteudo, dict) else {}


def limpar_texto(texto: str | None) -> str:
    """Limpa texto preservando paragrafos quando possivel."""
    if not texto:
        return ""

    texto_normalizado = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto_normalizado = re.sub(r"[ \t]+", " ", texto_normalizado)
    linhas = [linha.strip() for linha in texto_normalizado.split("\n")]

    linhas_limpas: list[str] = []
    linha_vazia_anterior = False
    for linha in linhas:
        if not linha:
            if not linha_vazia_anterior:
                linhas_limpas.append("")
            linha_vazia_anterior = True
            continue
        linhas_limpas.append(linha)
        linha_vazia_anterior = False

    texto_limpo = "\n".join(linhas_limpas)
    texto_limpo = re.sub(r"\n{3,}", "\n\n", texto_limpo)
    return texto_limpo.strip()


def _conteudo_meta(soup: BeautifulSoup, seletor: str) -> str:
    tag = soup.select_one(seletor)
    if not tag:
        return ""
    conteudo = tag.get("content") or tag.get_text(" ", strip=True)
    return limpar_texto(conteudo)


def _iterar_json_ld(valor):
    """Percorre estruturas JSON-LD comuns em paginas de noticias."""
    if isinstance(valor, dict):
        yield valor
        grafo = valor.get("@graph")
        if isinstance(grafo, list):
            for item in grafo:
                yield from _iterar_json_ld(item)
    elif isinstance(valor, list):
        for item in valor:
            yield from _iterar_json_ld(item)


def _extrair_json_ld(soup: BeautifulSoup) -> list[dict]:
    itens: list[dict] = []
    for script in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        conteudo = script.string or script.get_text("", strip=True)
        if not conteudo:
            continue
        try:
            dados = json.loads(conteudo)
        except json.JSONDecodeError:
            continue
        itens.extend(item for item in _iterar_json_ld(dados) if isinstance(item, dict))
    return itens


def _tipo_json_ld(item: dict) -> str:
    tipo = item.get("@type") or item.get("type") or ""
    if isinstance(tipo, list):
        return " ".join(str(parte) for parte in tipo).lower()
    return str(tipo).lower()


def extrair_titulo(soup) -> str:
    h1 = soup.find("h1")
    if h1:
        titulo = limpar_texto(h1.get_text(" ", strip=True))
        if titulo:
            return titulo

    for seletor in (
        'meta[property="og:title"]',
        'meta[name="twitter:title"]',
    ):
        titulo = _conteudo_meta(soup, seletor)
        if titulo:
            return titulo

    title = soup.find("title")
    return limpar_texto(title.get_text(" ", strip=True)) if title else ""


def extrair_subtitulo(soup) -> str:
    for seletor in (
        'meta[name="description"]',
        'meta[property="og:description"]',
    ):
        subtitulo = _conteudo_meta(soup, seletor)
        if subtitulo:
            return subtitulo

    h1 = soup.find("h1")
    if h1:
        paragrafo = h1.find_next("p")
        if paragrafo:
            return limpar_texto(paragrafo.get_text(" ", strip=True))
    return ""


def extrair_autor(soup) -> str:
    for seletor in (
        'meta[name="author"]',
        'meta[property="article:author"]',
    ):
        autor = _conteudo_meta(soup, seletor)
        if autor:
            return autor

    elemento = soup.find(
        attrs={
            "class": re.compile(
                r"(author|autor|byline|post-author)",
                re.IGNORECASE,
            )
        }
    )
    return limpar_texto(elemento.get_text(" ", strip=True)) if elemento else ""


def _converter_data(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        valor_limpo = str(valor).strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}", valor_limpo):
            data = date_parser.isoparse(valor_limpo)
        else:
            data = date_parser.parse(valor_limpo, fuzzy=True, dayfirst=True)
        return data.replace(tzinfo=None)
    except (ValueError, TypeError, OverflowError):
        return None


def extrair_data_publicacao(soup) -> datetime | None:
    for seletor in (
        'meta[property="article:published_time"]',
        'meta[property="og:article:published_time"]',
        'meta[name="date"]',
        'meta[name="DC.date.issued"]',
        'meta[itemprop="datePublished"]',
    ):
        data = _converter_data(_conteudo_meta(soup, seletor))
        if data:
            return data

    # Sites WordPress como a RSN costumam declarar a data correta em JSON-LD.
    for item in _extrair_json_ld(soup):
        tipo = _tipo_json_ld(item)
        if not any(marcador in tipo for marcador in ("newsarticle", "article", "reportagenewsarticle")):
            continue
        data = _converter_data(
            item.get("datePublished")
            or item.get("dateCreated")
            or item.get("uploadDate")
        )
        if data:
            return data

    for item in _extrair_json_ld(soup):
        data = _converter_data(item.get("datePublished") or item.get("dateCreated"))
        if data:
            return data

    time_tag = soup.select_one("time[datetime]")
    if time_tag:
        data = _converter_data(time_tag.get("datetime"))
        if data:
            return data

    elemento = soup.find(
        attrs={
            "class": re.compile(
                r"(date|data|published|post-date)",
                re.IGNORECASE,
            )
        }
    )
    if elemento:
        return _converter_data(elemento.get_text(" ", strip=True))

    texto_publicacao = soup.find(string=re.compile(r"Publicado em", re.IGNORECASE))
    if texto_publicacao:
        return _converter_data(str(texto_publicacao))
    return None


def extrair_texto_com_trafilatura(html: str) -> str:
    texto = trafilatura.extract(
        html,
        include_comments=False,
        include_tables=False,
        favor_recall=True,
    )
    return limpar_texto(texto)


def extrair_texto_com_readability(html: str) -> str:
    documento = Document(html)
    resumo_html = documento.summary(html_partial=True)
    soup = BeautifulSoup(resumo_html, "lxml")
    return limpar_texto(soup.get_text("\n", strip=True))


def extrair_texto_com_beautifulsoup(soup) -> str:
    soup_fallback = BeautifulSoup(str(soup), "lxml")
    for tag in soup_fallback.find_all(
        ["script", "style", "nav", "footer", "header", "aside", "iframe", "noscript", "form"]
    ):
        tag.decompose()

    container = soup_fallback.find("article") or soup_fallback.find("main")
    if container:
        textos = [
            elemento.get_text(" ", strip=True)
            for elemento in container.find_all(["p", "h2", "h3", "li"])
        ]
    else:
        textos = [
            paragrafo.get_text(" ", strip=True)
            for paragrafo in soup_fallback.find_all("p")
        ]

    return limpar_texto("\n\n".join(texto for texto in textos if texto))


def _texto_suficiente(texto: str, minimo: int = 120) -> bool:
    return len(texto or "") >= minimo


def extrair_artigo_de_html(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    dados_govbr = _extrair_window_data_govbr(html)
    titulo = limpar_texto(dados_govbr.get("title")) or extrair_titulo(soup)
    subtitulo = limpar_texto(dados_govbr.get("description")) or extrair_subtitulo(soup)
    autor = extrair_autor(soup)
    data_publicacao = (
        _converter_data(dados_govbr.get("effective"))
        or _converter_data(dados_govbr.get("created"))
        or extrair_data_publicacao(soup)
    )

    metodo_extracao = "falha"
    texto = ""

    try:
        texto = extrair_texto_com_trafilatura(html)
        if _texto_suficiente(texto):
            metodo_extracao = "trafilatura"
    except Exception:
        texto = ""

    if not _texto_suficiente(texto):
        try:
            texto = extrair_texto_com_readability(html)
            if _texto_suficiente(texto):
                metodo_extracao = "readability"
        except Exception:
            texto = ""

    if not _texto_suficiente(texto):
        texto = extrair_texto_com_beautifulsoup(soup)
        metodo_extracao = "beautifulsoup" if _texto_suficiente(texto, 20) else "falha"

    texto_limpo = limpar_texto(texto)

    return {
        "url": url,
        "titulo": titulo,
        "subtitulo": subtitulo,
        "autor": autor,
        "data_publicacao": data_publicacao,
        "texto": texto,
        "texto_limpo": texto_limpo,
        "html_tamanho": len(html or ""),
        "texto_tamanho": len(texto_limpo),
        "metodo_extracao": metodo_extracao,
    }
