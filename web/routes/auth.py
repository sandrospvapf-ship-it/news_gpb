from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from services.auth_service import (
    SESSION_COOKIE_NAME,
    autenticar_usuario,
    auth_configurada,
    criar_token_sessao,
    obter_config_auth,
)
from web.dependencies import cookie_secure, optional_user, require_user, success
from web.schemas import LoginPayload


router = APIRouter(prefix="/api/auth", tags=["autenticacao"])


@router.get("/status")
def status_auth(request: Request):
    config = obter_config_auth()
    usuario = optional_user(request)
    return success(
        {
            "enabled": config.enabled,
            "configured": auth_configurada(config),
            "authenticated": bool(usuario),
            "usuario": usuario,
            "admin": usuario == "admin",
            "session_hours": config.session_hours,
        }
    )


@router.post("/login")
def login(payload: LoginPayload, request: Request):
    config = obter_config_auth()
    if config.enabled and not auth_configurada(config):
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "error": {
                    "code": "auth_not_configured",
                    "message": "Autenticacao ativa, mas credenciais nao configuradas.",
                },
            },
        )
    if config.enabled and not autenticar_usuario(
        payload.usuario,
        payload.senha,
        ambiente=payload.ambiente,
    ):
        return JSONResponse(
            status_code=401,
            content={
                "ok": False,
                "error": {
                    "code": "invalid_credentials",
                    "message": "Usuario ou senha invalidos.",
                },
            },
        )

    usuario = payload.usuario.strip() if config.enabled else "admin"
    resposta = JSONResponse(
        success(
            {
                "usuario": usuario,
                "admin": usuario == "admin",
                "ambiente": payload.ambiente,
            },
            message="Autenticacao realizada com sucesso.",
        )
    )
    if config.enabled:
        token = criar_token_sessao(usuario, ambiente=payload.ambiente)
        resposta.set_cookie(
            SESSION_COOKIE_NAME,
            token,
            max_age=config.session_hours * 3600,
            httponly=True,
            secure=cookie_secure(request),
            samesite="lax",
            path="/",
        )
    return resposta


@router.post("/logout")
def logout(request: Request):
    resposta = JSONResponse(success(None, message="Sessao encerrada."))
    resposta.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
    )
    return resposta


@router.get("/me")
def me(usuario: str = Depends(require_user)):
    return success({"usuario": usuario, "admin": usuario == "admin"})
