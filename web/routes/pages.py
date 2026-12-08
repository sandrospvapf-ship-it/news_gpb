from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Path as ApiPath, Query, Request
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from services.auth_service import (
    SESSION_COOKIE_NAME,
    autenticar_usuario,
    criar_token_sessao,
    obter_config_auth,
    obter_usuario_token_sessao,
)
from services.reviewed_news_service import obter_noticia_revisada
from web.dependencies import cookie_secure, get_db, optional_reviewed_user


PROJECT_ROOT = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = PROJECT_ROOT / "templates"
INDEX_HTML = TEMPLATES_DIR / "index.html"
REVIEWED_HTML = TEMPLATES_DIR / "reviewed.html"
LOGIN_HTML = TEMPLATES_DIR / "login.html"
SLUG_PATTERN = re.compile(r"^[a-z0-9-]+$")

router = APIRouter(include_in_schema=False)


def _arquivo_html(caminho: Path) -> FileResponse:
    if not caminho.is_file():
        raise HTTPException(status_code=503, detail="Interface web indisponivel.")
    return FileResponse(caminho, media_type="text/html; charset=utf-8")


def _pagina_revisadas() -> FileResponse:
    return _arquivo_html(REVIEWED_HTML)


def _handoff_token(
    request: Request,
    auth_token: str | None,
    destino: str,
) -> RedirectResponse | None:
    if not auth_token:
        return None
    usuario = obter_usuario_token_sessao(auth_token, ambiente="dynamic")
    if not usuario:
        return None
    resposta = RedirectResponse(url=destino, status_code=303)
    config = obter_config_auth()
    resposta.set_cookie(
        SESSION_COOKIE_NAME,
        criar_token_sessao(usuario, ambiente="dynamic"),
        max_age=config.session_hours * 3600,
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
        path="/",
    )
    return resposta


@router.get("/")
def pagina_principal():
    return _arquivo_html(INDEX_HTML)


@router.get("/noticias-revisadas")
def pagina_noticias_revisadas(
    request: Request,
    auth_token: str | None = Query(default=None, max_length=4096),
):
    handoff = _handoff_token(request, auth_token, "/noticias-revisadas")
    if handoff:
        return handoff
    return _pagina_revisadas()


@router.get("/noticias-revisadas/{identificador}")
def pagina_detalhe_revisada(
    request: Request,
    identificador: str = ApiPath(min_length=1, max_length=200),
    auth_token: str | None = Query(default=None, max_length=4096),
    session: Session = Depends(get_db),
):
    destino = f"/noticias-revisadas/{identificador}"
    handoff = _handoff_token(request, auth_token, destino)
    if handoff:
        return handoff
    if identificador.isdigit():
        dados = obter_noticia_revisada(session, identificador)
        if not dados:
            raise HTTPException(status_code=404, detail="Noticia revisada nao encontrada.")
        slug = (dados.get("noticia") or {}).get("slug")
        if slug:
            return RedirectResponse(
                url=f"/noticias-revisadas/{slug}",
                status_code=308,
            )
    elif not SLUG_PATTERN.fullmatch(identificador):
        raise HTTPException(status_code=404, detail="Noticia revisada nao encontrada.")
    return _pagina_revisadas()


@router.get("/login")
def login_legado(request: Request):
    if optional_reviewed_user(request) == "admin" or not obter_config_auth().enabled:
        return RedirectResponse(url="/noticias-revisadas", status_code=303)
    if LOGIN_HTML.is_file():
        return _arquivo_html(LOGIN_HTML)
    return RedirectResponse(url="/?view=dashboard", status_code=302)


@router.post("/login")
async def login_legado_post(request: Request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip()
    if content_type != "application/x-www-form-urlencoded":
        raise HTTPException(status_code=415, detail="Formato de formulario invalido.")
    try:
        tamanho_declarado = int(request.headers.get("content-length", "0") or 0)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Formulario invalido.") from exc
    if tamanho_declarado > 8192:
        raise HTTPException(status_code=413, detail="Formulario muito grande.")
    corpo = await request.body()
    if len(corpo) > 8192:
        raise HTTPException(status_code=413, detail="Formulario muito grande.")
    try:
        dados = parse_qs(corpo.decode("utf-8"), keep_blank_values=True)
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="Formulario invalido.") from exc
    usuario = (dados.get("usuario") or [""])[0]
    senha = (dados.get("senha") or [""])[0]
    config = obter_config_auth()
    if (
        config.enabled
        and usuario.strip() == "admin"
        and autenticar_usuario(usuario, senha, ambiente="dynamic")
    ):
        resposta = RedirectResponse(url="/noticias-revisadas", status_code=303)
        resposta.set_cookie(
            SESSION_COOKIE_NAME,
            criar_token_sessao("admin", ambiente="dynamic"),
            max_age=config.session_hours * 3600,
            httponly=True,
            secure=cookie_secure(request),
            samesite="lax",
            path="/",
        )
        return resposta
    if not config.enabled:
        return RedirectResponse(url="/noticias-revisadas", status_code=303)
    destino = "/login?erro=credenciais_invalidas"
    return RedirectResponse(url=destino, status_code=303)


@router.get("/logout")
def logout_legado(request: Request):
    resposta = RedirectResponse(url="/noticias-revisadas", status_code=302)
    resposta.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
    )
    return resposta


@router.get("/images/pf.png")
def imagem_pf_legada():
    caminho = PROJECT_ROOT / "images" / "pf.png"
    if not caminho.is_file():
        raise HTTPException(status_code=404, detail="Imagem nao encontrada.")
    return FileResponse(caminho, media_type="image/png")
