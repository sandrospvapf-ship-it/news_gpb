from __future__ import annotations

import re
from typing import Any


def _obter_valor(item: Any, chave: str):
    if isinstance(item, dict):
        return item.get(chave)
    return getattr(item, chave, None)


def _padrao_termo(termo: str) -> re.Pattern[str]:
    termo_regex = re.escape(termo).replace(r"\ ", r"\s+")
    return re.compile(rf"(?<![a-z0-9]){termo_regex}(?![a-z0-9])")


def encontrar_palavras_chave_no_texto(
    texto_normalizado: str,
    palavras_chave: list,
) -> dict:
    """Encontra palavras-chave ativas e organiza por tema."""
    encontrados_por_tema: dict[str, list[dict]] = {}
    chaves_encontradas: set[tuple[int, str]] = set()

    for palavra in palavras_chave:
        palavra_id = _obter_valor(palavra, "id")
        termo = _obter_valor(palavra, "termo") or ""
        termo_normalizado = _obter_valor(palavra, "termo_normalizado") or ""
        tema_nome = _obter_valor(palavra, "tema_nome") or "sem_tema"
        peso = _obter_valor(palavra, "peso") or 1

        if not termo_normalizado:
            continue

        chave = (palavra_id, termo_normalizado)
        if chave in chaves_encontradas:
            continue

        if not _padrao_termo(termo_normalizado).search(texto_normalizado):
            continue

        encontrados_por_tema.setdefault(tema_nome, []).append(
            {
                "id": palavra_id,
                "termo": termo,
                "termo_encontrado": termo_normalizado,
                "peso": peso,
            }
        )
        chaves_encontradas.add(chave)

    return encontrados_por_tema
