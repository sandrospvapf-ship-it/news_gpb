from __future__ import annotations

import re
from typing import Any


MUNICIPIOS_AMBIGUOS = {"palmas", "sao joao", "turvo"}


def _obter_valor(item: Any, chave: str):
    if isinstance(item, dict):
        return item.get(chave)
    return getattr(item, chave, None)


def _padrao_expressao_completa(termo: str) -> re.Pattern[str]:
    termo_regex = re.escape(termo).replace(r"\ ", r"\s+")
    return re.compile(rf"(?<![a-z0-9]){termo_regex}(?![a-z0-9])")


def _tem_contexto_ambiguo(texto_normalizado: str, termo: str) -> bool:
    termo_regex = re.escape(termo).replace(r"\ ", r"\s+")
    padroes = [
        rf"(?<![a-z0-9]){termo_regex}/pr(?![a-z0-9])",
        rf"(?<![a-z0-9])em\s+{termo_regex}(?![a-z0-9])",
        rf"(?<![a-z0-9])de\s+{termo_regex}(?![a-z0-9])",
        rf"(?<![a-z0-9])cidade\s+de\s+{termo_regex}(?![a-z0-9])",
        rf"(?<![a-z0-9])municipio\s+de\s+{termo_regex}(?![a-z0-9])",
    ]
    return any(re.search(padrao, texto_normalizado) for padrao in padroes)


def encontrar_municipios_no_texto(texto_normalizado: str, municipios: list) -> list[dict]:
    """Encontra municipios monitorados usando termo completo e contexto simples."""
    encontrados: list[dict] = []
    ids_encontrados: set[int] = set()

    for municipio in municipios:
        municipio_id = _obter_valor(municipio, "id")
        nome = _obter_valor(municipio, "nome") or ""
        termo = _obter_valor(municipio, "nome_normalizado") or ""
        if not termo or municipio_id in ids_encontrados:
            continue

        if termo == "reserva do iguacu":
            valido = bool(_padrao_expressao_completa(termo).search(texto_normalizado))
        elif termo in MUNICIPIOS_AMBIGUOS:
            valido = _tem_contexto_ambiguo(texto_normalizado, termo)
        else:
            valido = bool(_padrao_expressao_completa(termo).search(texto_normalizado))

        if not valido:
            continue

        encontrados.append(
            {
                "id": municipio_id,
                "nome": nome,
                "termo_encontrado": termo,
            }
        )
        ids_encontrados.add(municipio_id)

    return encontrados
