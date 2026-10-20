from __future__ import annotations

import hashlib
import re
import unicodedata


SLUG_MAX_LENGTH = 180


def criar_slug_base(titulo: str | None) -> str:
    texto = unicodedata.normalize("NFKD", str(titulo or ""))
    texto = texto.encode("ascii", "ignore").decode("ascii").lower()
    texto = re.sub(r"[^a-z0-9]+", "-", texto).strip("-")
    return texto[:SLUG_MAX_LENGTH].rstrip("-") or "noticia"


def gerar_slug_unico(
    session,
    titulo: str | None,
    url: str,
    noticia_id: int | None = None,
) -> str:
    """Gera um slug legivel, estavel e unico sem expor o ID da noticia."""
    from database.models import Noticia

    base = criar_slug_base(titulo)
    query = session.query(Noticia.id).filter(Noticia.slug == base)
    if noticia_id is not None:
        query = query.filter(Noticia.id != noticia_id)
    if query.first() is None:
        return base

    hash_url = hashlib.sha256(url.encode("utf-8")).hexdigest()[:8]
    limite_base = SLUG_MAX_LENGTH - len(hash_url) - 1
    candidato_base = base[:limite_base].rstrip("-")
    candidato = f"{candidato_base}-{hash_url}"
    contador = 2
    while True:
        query = session.query(Noticia.id).filter(Noticia.slug == candidato)
        if noticia_id is not None:
            query = query.filter(Noticia.id != noticia_id)
        if query.first() is None:
            return candidato
        sufixo = f"-{hash_url}-{contador}"
        candidato = f"{base[:SLUG_MAX_LENGTH - len(sufixo)].rstrip('-')}{sufixo}"
        contador += 1
