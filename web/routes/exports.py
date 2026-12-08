from __future__ import annotations

from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy.orm import Session

from services import web_admin_service
from services.export_service import (
    exportar_noticias_csv,
    exportar_noticias_html,
    exportar_noticias_json,
    gerar_csv_noticias_em_memoria,
    gerar_html_noticias_em_memoria,
    gerar_json_noticias_em_memoria,
)
from web.dependencies import get_db, model_data, require_user
from web.schemas import ExportacaoPayload


router = APIRouter(
    prefix="/api/exportacoes",
    tags=["exportacoes"],
    dependencies=[Depends(require_user)],
)


@router.post("")
def exportar(payload: ExportacaoPayload, session: Session = Depends(get_db)):
    dados = model_data(payload)
    formato = dados.pop("formato")
    salvar = dados.pop("salvar")
    filtros = dados.pop("filtros") or {}
    noticias = web_admin_service.obter_itens_exportacao(session, filtros)
    arquivo_salvo: str | None = None

    if formato == "csv":
        conteudo = gerar_csv_noticias_em_memoria(noticias)
        media_type = "text/csv; charset=utf-8"
        if salvar:
            arquivo_salvo = exportar_noticias_csv(noticias)
    elif formato == "json":
        conteudo = gerar_json_noticias_em_memoria(noticias).encode("utf-8")
        media_type = "application/json; charset=utf-8"
        if salvar:
            arquivo_salvo = exportar_noticias_json(noticias)
    else:
        conteudo = gerar_html_noticias_em_memoria(noticias).encode("utf-8")
        media_type = "text/html; charset=utf-8"
        if salvar:
            arquivo_salvo = exportar_noticias_html(noticias)

    data = datetime.now().strftime("%Y%m%d_%H%M%S")
    nome = f"noticias_relevantes_{data}.{formato}"
    headers = {
        "Content-Disposition": f'attachment; filename="{nome}"',
        "Cache-Control": "no-store",
        "X-Total-Records": str(len(noticias)),
        "X-Export-Saved": "true" if salvar else "false",
    }
    if arquivo_salvo:
        headers["X-Export-Filename"] = Path(arquivo_salvo).name
    return Response(content=conteudo, media_type=media_type, headers=headers)
