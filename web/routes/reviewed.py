from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Path, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from database.repositories import marcar_noticia_como_irrelevante
from services.reviewed_news_service import (
    listar_noticias_revisadas,
    obter_noticia_revisada,
)
from web.dependencies import (
    get_db,
    optional_reviewed_user,
    require_reviewed_admin,
)
from web.schemas import IrrelevantePayload


router = APIRouter(prefix="/api/noticias-revisadas", tags=["noticias-revisadas"])
SLUG_PATTERN = re.compile(r"^[a-z0-9-]+$")


@router.get("")
def listar(request: Request, session: Session = Depends(get_db)):
    admin = optional_reviewed_user(request) == "admin"
    return listar_noticias_revisadas(session, admin=admin)


@router.get("/{identificador}")
def detalhe(
    request: Request,
    identificador: str = Path(min_length=1, max_length=200),
    session: Session = Depends(get_db),
):
    if not identificador.isdigit() and not SLUG_PATTERN.fullmatch(identificador):
        return JSONResponse(
            status_code=404,
            content={"erro": "Noticia revisada nao encontrada."},
        )
    dados = obter_noticia_revisada(
        session,
        identificador,
        admin=optional_reviewed_user(request) == "admin",
    )
    if not dados:
        return JSONResponse(
            status_code=404,
            content={"erro": "Noticia revisada nao encontrada."},
        )
    return dados


@router.post("/{noticia_id}/irrelevante")
def irrelevante(
    payload: IrrelevantePayload | None = None,
    noticia_id: int = Path(ge=1),
    _admin: str = Depends(require_reviewed_admin),
    session: Session = Depends(get_db),
):
    url = marcar_noticia_como_irrelevante(
        session,
        noticia_id,
        motivo_descarte=(
            (payload.motivo if payload else None)
            or "Marcada como irrelevante pela pagina de noticias revisadas."
        ),
    )
    return {"ok": True, "url": url}
