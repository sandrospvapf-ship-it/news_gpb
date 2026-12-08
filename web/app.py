from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from database.db import engine
from database.init_db import init_db
from web.dependencies import error_payload, origin_is_allowed, success
from web.routes import admin, auth, exports, news, pages, reviewed, runtime


PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = PROJECT_ROOT / "static"
ASSETS_DIR = (
    STATIC_DIR / "assets"
    if (STATIC_DIR / "assets").is_dir()
    else PROJECT_ROOT / "images"
)
MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
LIMITED_BODY_MEDIA_TYPES = {
    "application/json",
    "application/x-www-form-urlencoded",
    "multipart/form-data",
}
DEFAULT_MAX_REQUEST_BODY_BYTES = 1024 * 1024
logger = logging.getLogger("monitor_noticias.web")


def _max_request_body_bytes() -> int:
    configurado = os.getenv("WEB_MAX_REQUEST_BODY_BYTES")
    if configurado is None or not configurado.strip():
        return DEFAULT_MAX_REQUEST_BODY_BYTES
    try:
        limite = int(configurado)
    except ValueError:
        logger.warning(
            "WEB_MAX_REQUEST_BODY_BYTES invalido; usando o limite padrao de %s bytes.",
            DEFAULT_MAX_REQUEST_BODY_BYTES,
        )
        return DEFAULT_MAX_REQUEST_BODY_BYTES
    if limite <= 0:
        logger.warning(
            "WEB_MAX_REQUEST_BODY_BYTES deve ser positivo; usando %s bytes.",
            DEFAULT_MAX_REQUEST_BODY_BYTES,
        )
        return DEFAULT_MAX_REQUEST_BODY_BYTES
    return limite


def _media_type_tem_corpo_limitado(request: Request) -> bool:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    return media_type in LIMITED_BODY_MEDIA_TYPES or media_type.endswith("+json")


def _codigo_http(status_code: int) -> str:
    return {
        400: "bad_request",
        401: "authentication_required",
        403: "forbidden",
        404: "not_found",
        405: "method_not_allowed",
        409: "conflict",
        413: "payload_too_large",
        415: "unsupported_media_type",
        422: "validation_error",
        429: "too_many_requests",
        503: "service_unavailable",
    }.get(status_code, "http_error")


def _mensagem_detail(detail) -> str:
    if isinstance(detail, str):
        return detail
    return "A requisicao nao pode ser processada."


def create_app(*, initialize_database: bool = True) -> FastAPI:
    max_request_body_bytes = _max_request_body_bytes()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if initialize_database:
            await run_in_threadpool(init_db)
        yield

    app = FastAPI(
        title="Monitor de Noticias",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def seguranca_http(request: Request, call_next):
        if request.method.upper() in MUTATING_METHODS and _media_type_tem_corpo_limitado(request):
            tamanho = request.headers.get("content-length")
            if tamanho is not None:
                try:
                    tamanho_bytes = int(tamanho)
                except ValueError:
                    return JSONResponse(
                        status_code=400,
                        content=error_payload(
                            "invalid_content_length",
                            "O tamanho declarado da requisicao e invalido.",
                        ),
                    )
                if tamanho_bytes < 0:
                    return JSONResponse(
                        status_code=400,
                        content=error_payload(
                            "invalid_content_length",
                            "O tamanho declarado da requisicao e invalido.",
                        ),
                    )
                if tamanho_bytes > max_request_body_bytes:
                    return JSONResponse(
                        status_code=413,
                        content=error_payload(
                            "payload_too_large",
                            "O corpo da requisicao excede o limite permitido.",
                            {"limite_bytes": max_request_body_bytes},
                        ),
                    )
        if request.method.upper() in MUTATING_METHODS and not origin_is_allowed(request):
            return JSONResponse(
                status_code=403,
                content=error_payload(
                    "cross_site_request_blocked",
                    "A origem da requisicao nao e permitida.",
                ),
            )
        resposta = await call_next(request)
        resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        resposta.headers.setdefault("X-Frame-Options", "DENY")
        resposta.headers.setdefault("Referrer-Policy", "same-origin")
        resposta.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; connect-src 'self'; object-src 'none'; "
            "base-uri 'self'; frame-ancestors 'none'",
        )
        if request.url.path.startswith("/api/"):
            resposta.headers.setdefault("Cache-Control", "no-store")
        return resposta

    @app.exception_handler(HTTPException)
    async def tratar_http_exception(_request: Request, exc: HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=error_payload(
                _codigo_http(exc.status_code),
                _mensagem_detail(exc.detail),
                None if isinstance(exc.detail, str) else exc.detail,
            ),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def tratar_validacao(_request: Request, exc: RequestValidationError):
        detalhes = [
            {
                "campo": ".".join(str(parte) for parte in erro.get("loc", [])[1:]),
                "mensagem": erro.get("msg", "Valor invalido."),
                "tipo": erro.get("type", "value_error"),
            }
            for erro in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=error_payload(
                "validation_error",
                "Existem campos invalidos na requisicao.",
                detalhes,
            ),
        )

    @app.exception_handler(ValueError)
    async def tratar_valor_invalido(_request: Request, exc: ValueError):
        mensagem = str(exc) or "Valor invalido."
        status_code = 404 if "nao encontrad" in mensagem.lower() else 400
        return JSONResponse(
            status_code=status_code,
            content=error_payload(_codigo_http(status_code), mensagem),
        )

    @app.exception_handler(IntegrityError)
    async def tratar_integridade(request: Request, exc: IntegrityError):
        logger.warning(
            "Conflito de integridade em %s %s: %s",
            request.method,
            request.url.path,
            exc,
        )
        return JSONResponse(
            status_code=409,
            content=error_payload(
                "integrity_conflict",
                "A operacao conflita com um registro existente.",
            ),
        )

    @app.exception_handler(Exception)
    async def tratar_erro_inesperado(request: Request, exc: Exception):
        logger.exception(
            "Erro inesperado em %s %s.", request.method, request.url.path
        )
        return JSONResponse(
            status_code=500,
            content=error_payload(
                "internal_error",
                "O servidor encontrou um erro ao processar a operacao.",
            ),
        )

    @app.get("/api/health", tags=["sistema"])
    def health():
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            logger.exception("Falha no health check do banco de dados.")
            return JSONResponse(
                status_code=503,
                content=error_payload(
                    "database_unavailable",
                    "Banco de dados indisponivel.",
                ),
            )
        return success({"status": "ok", "database": "ok"})

    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(news.router)
    app.include_router(exports.router)
    app.include_router(runtime.router)
    app.include_router(reviewed.router)
    app.include_router(pages.router)

    app.mount(
        "/static",
        StaticFiles(directory=str(STATIC_DIR), check_dir=False),
        name="static",
    )
    app.mount(
        "/assets",
        StaticFiles(directory=str(ASSETS_DIR), check_dir=False),
        name="assets",
    )
    return app


app = create_app()
