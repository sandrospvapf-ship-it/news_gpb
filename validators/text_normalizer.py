from __future__ import annotations

import re
import unicodedata


def normalizar_texto(texto: str | None) -> str:
    """Normaliza texto para comparacoes e chaves unicas no banco."""
    if texto is None:
        return ""

    texto_normalizado = unicodedata.normalize("NFKD", texto)
    texto_sem_acentos = "".join(
        caractere
        for caractere in texto_normalizado
        if not unicodedata.combining(caractere)
    )
    texto_minusculo = texto_sem_acentos.lower()
    texto_filtrado = re.sub(r"[^a-z0-9\s\-/]", " ", texto_minusculo)
    texto_espacos = re.sub(r"\s+", " ", texto_filtrado)
    return texto_espacos.strip()


def preparar_texto_para_busca(*partes: str | None) -> str:
    """Junta partes textuais e retorna uma versao normalizada para busca."""
    texto_unificado = " ".join(parte for parte in partes if parte)
    return normalizar_texto(texto_unificado)
