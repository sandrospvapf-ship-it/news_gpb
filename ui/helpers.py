from __future__ import annotations

from contextlib import contextmanager
import html
import json
import re
from typing import Any

import streamlit as st

from database.db import SessionLocal
from validators.text_normalizer import normalizar_texto


@contextmanager
def obter_sessao():
    """Abre e fecha uma sessao do banco para cada operacao da interface."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def formatar_data(data) -> str:
    if not data:
        return ""
    if hasattr(data, "strftime"):
        return data.strftime("%d/%m/%Y %H:%M")
    return str(data)


def carregar_json_seguro(valor: str | None):
    if not valor:
        return []
    try:
        return json.loads(valor)
    except (TypeError, json.JSONDecodeError):
        return valor


def transformar_lista_para_texto(valor: Any) -> str:
    if valor is None or valor == "":
        return ""

    if isinstance(valor, str):
        valor = carregar_json_seguro(valor)
        if isinstance(valor, str):
            return valor

    if isinstance(valor, list):
        partes: list[str] = []
        for item in valor:
            if isinstance(item, dict):
                partes.append(
                    str(
                        item.get("nome")
                        or item.get("termo")
                        or item.get("termo_encontrado")
                        or item
                    )
                )
            else:
                partes.append(str(item))
        return ", ".join(parte for parte in partes if parte)

    if isinstance(valor, dict):
        if all(isinstance(itens, list) for itens in valor.values()):
            return ", ".join(chave for chave, itens in valor.items() if itens)
        return ", ".join(f"{chave}: {conteudo}" for chave, conteudo in valor.items())

    return str(valor)


def exibir_mensagem_erro(erro: Exception):
    st.error(f"Erro: {erro}")


def registros_data_editor(dados) -> list[dict]:
    """Normaliza o retorno do st.data_editor para lista de dicionarios."""
    if dados is None:
        return []
    if hasattr(dados, "to_dict"):
        return dados.to_dict("records")
    return list(dados)


def texto_para_busca(valor: str | None) -> str:
    return normalizar_texto(valor)


def limitar_texto(texto: str | None, limite: int = 500) -> str:
    if not texto:
        return ""
    texto_limpo = re.sub(r"\s+", " ", texto).strip()
    if len(texto_limpo) <= limite:
        return texto_limpo
    corte = texto_limpo[:limite].rstrip()
    ultimo_espaco = corte.rfind(" ")
    if ultimo_espaco > limite * 0.7:
        corte = corte[:ultimo_espaco]
    return f"{corte.rstrip()}..."


def json_para_lista_termos(valor: str | None) -> list[str]:
    dados = carregar_json_seguro(valor)
    termos: list[str] = []

    if isinstance(dados, list):
        for item in dados:
            if isinstance(item, dict):
                termo = item.get("nome") or item.get("termo") or item.get(
                    "termo_encontrado"
                )
            else:
                termo = str(item)
            if termo:
                termos.append(str(termo))
    elif isinstance(dados, dict):
        for chave, conteudo in dados.items():
            if conteudo:
                termos.append(str(chave))
                if isinstance(conteudo, list):
                    for item in conteudo:
                        if isinstance(item, dict):
                            termo = item.get("termo") or item.get(
                                "termo_encontrado"
                            )
                            if termo:
                                termos.append(str(termo))
    return list(dict.fromkeys(termos))


def _padrao_termo_com_acentos(termo: str) -> str:
    grupos = {
        "a": "a\u00e1\u00e0\u00e2\u00e3\u00e4",
        "e": "e\u00e9\u00e8\u00ea\u00eb",
        "i": "i\u00ed\u00ec\u00ee\u00ef",
        "o": "o\u00f3\u00f2\u00f4\u00f5\u00f6",
        "u": "u\u00fa\u00f9\u00fb\u00fc",
        "c": "c\u00e7",
        "n": "n\u00f1",
    }
    partes: list[str] = []
    for caractere in termo:
        base = normalizar_texto(caractere)
        if len(base) == 1 and base in grupos:
            chars = grupos[base] + grupos[base].upper()
            partes.append(f"[{re.escape(chars)}]")
        else:
            partes.append(re.escape(caractere))
    return "".join(partes)


def destacar_termos_html(texto: str, termos: list[str]) -> str:
    if not texto:
        return ""

    texto_seguro = html.escape(texto)
    termos_limpos = [
        termo.strip()
        for termo in termos
        if termo and termo.strip() and len(termo.strip()) >= 2
    ]

    for termo in sorted(set(termos_limpos), key=len, reverse=True):
        padrao = _padrao_termo_com_acentos(html.escape(termo))
        try:
            texto_seguro = re.sub(
                padrao,
                lambda match: f"<mark>{match.group(0)}</mark>",
                texto_seguro,
                flags=re.IGNORECASE,
            )
        except re.error:
            continue
    return texto_seguro
