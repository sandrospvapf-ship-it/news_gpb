from __future__ import annotations

import hashlib
import re


TAMANHO_MINIMO_TEXTO_HASH = 20


def _normalizar_espacos(texto: str | None) -> str:
    if not texto:
        return ""
    return re.sub(r"\s+", " ", texto).strip()


def texto_valido_para_hash(texto: str | None) -> bool:
    """Verifica se ha texto suficiente para um hash de conteudo confiavel."""
    texto_normalizado = _normalizar_espacos(texto)
    return len(texto_normalizado) >= TAMANHO_MINIMO_TEXTO_HASH


def gerar_hash_conteudo(texto: str | None) -> str:
    """Gera hash SHA-256 do texto com espacos normalizados."""
    texto_normalizado = _normalizar_espacos(texto)
    return hashlib.sha256(texto_normalizado.encode("utf-8")).hexdigest()


def gerar_hash_noticia(titulo: str | None, texto: str | None) -> str:
    """Gera hash usando titulo e texto, tolerando conteudo vazio ou curto."""
    titulo_normalizado = _normalizar_espacos(titulo)
    texto_normalizado = _normalizar_espacos(texto)

    if texto_valido_para_hash(texto_normalizado):
        base_hash = f"{titulo_normalizado}\n{texto_normalizado}"
    else:
        base_hash = titulo_normalizado or texto_normalizado

    return hashlib.sha256(base_hash.encode("utf-8")).hexdigest()
