from __future__ import annotations

import os
from collections.abc import Iterator
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from database.db import SessionLocal
from services.auth_service import (
    SESSION_COOKIE_NAME,
    obter_config_auth,
    obter_usuario_token_sessao,
)


def success(data=None, *, message: str | None = None) -> dict:
    resposta = {"ok": True, "data": data}
    if message:
        resposta["message"] = message
    return resposta


def model_data(model, *, exclude_unset: bool = False) -> dict:
    if hasattr(model, "model_dump"):
        return model.model_dump(exclude_unset=exclude_unset)
    return model.dict(exclude_unset=exclude_unset)


def error_payload(code: str, message: str, details=None) -> dict:
    erro = {"code": code, "message": message}
    if details is not None:
        erro["details"] = details
    return {"ok": False, "error": erro}


def cookie_secure(request: Request) -> bool:
    """Resolve o atributo Secure de forma uniforme em todas as rotas.

    A configuracao explicita prevalece. Sem ela, HTTPS direto ou informado
    pelo proxy mantem o comportamento automatico ja utilizado pela API.
    """
    configurado = os.getenv("AUTH_COOKIE_SECURE")
    if configurado is not None:
        return configurado.strip().lower() in {"1", "true", "sim", "yes", "s"}
    forwarded = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip()
    return request.url.scheme == "https" or forwarded.lower() == "https"


def get_db() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _usuario_cookie(
    request: Request,
    ambientes: tuple[str, ...],
) -> tuple[str | None, str | None]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    for ambiente in ambientes:
        usuario = obter_usuario_token_sessao(token, ambiente=ambiente)
        if usuario:
            return usuario, ambiente
    return None, None


def optional_user(request: Request) -> str | None:
    """Usuario do painel administrativo (audiencia legada ``streamlit``)."""
    usuario, _ambiente = _usuario_cookie(request, ("streamlit",))
    return usuario


def optional_reviewed_user(request: Request) -> str | None:
    """Usuario da pagina publica, compativel com os dois tokens legados."""
    usuario, _ambiente = _usuario_cookie(request, ("streamlit", "dynamic"))
    return usuario


def require_user(request: Request) -> str:
    config = obter_config_auth()
    if not config.enabled:
        return "admin"
    usuario, _ambiente = _usuario_cookie(request, ("streamlit",))
    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticacao necessaria.",
        )
    return usuario


def require_admin(request: Request) -> str:
    usuario = require_user(request)
    if obter_config_auth().enabled and usuario != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Autenticacao de administrador necessaria.",
        )
    return usuario


def require_reviewed_admin(request: Request) -> str:
    """Permite a acao administrativa publica somente ao usuario ``admin``.

    A pagina de revisadas historicamente aceita tanto a audiencia ``dynamic``
    quanto a audiencia ``streamlit``. Essa compatibilidade fica restrita a
    esta dependencia e nunca concede acesso ao painel principal.
    """
    config = obter_config_auth()
    if not config.enabled:
        return "admin"
    usuario, _ambiente = _usuario_cookie(request, ("streamlit", "dynamic"))
    if not usuario:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Autenticacao de administrador necessaria.",
        )
    if usuario != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Autenticacao de administrador necessaria.",
        )
    return usuario


DbSession = Depends(get_db)
AuthenticatedUser = Depends(require_user)


def origin_is_allowed(request: Request) -> bool:
    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").lower()
    origin = request.headers.get("origin")
    if not origin:
        return sec_fetch_site != "cross-site"

    try:
        origem = urlparse(origin)
        if origem.scheme.lower() not in {"http", "https"} or not origem.netloc:
            return False
        host_origem = origem.netloc.lower()
    except ValueError:
        return False

    origem_normalizada = origin.rstrip("/").lower()
    permitidas = {
        item.strip().rstrip("/").lower()
        for item in os.getenv("WEB_ALLOWED_ORIGINS", "").split(",")
        if item.strip()
    }
    if origem_normalizada in permitidas:
        return True

    if sec_fetch_site == "cross-site":
        return False

    host_requisicao = request.headers.get("host", "").lower()
    if host_origem == host_requisicao:
        return True
    return False
