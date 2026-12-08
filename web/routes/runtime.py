from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from services import web_admin_service, web_runtime_service
from web.dependencies import get_db, model_data, require_user, success
from web.schemas import MonitorJobPayload, SchedulerConfigPayload


router = APIRouter(
    prefix="/api",
    tags=["operacao"],
    dependencies=[Depends(require_user)],
)


@router.get("/agendador/configuracao")
def configuracao_agendador():
    return success(web_runtime_service.obter_configuracao_agendador())


@router.put("/agendador/configuracao")
def salvar_configuracao_agendador(payload: SchedulerConfigPayload):
    return success(
        web_runtime_service.atualizar_configuracao_agendador(model_data(payload)),
        message="Configuracao do agendador salva.",
    )


@router.get("/agendador/status")
def status_agendador():
    return success(web_runtime_service.obter_status_agendador())


@router.get("/execucoes")
def execucoes(
    limite: int = Query(default=50, ge=1, le=500),
    tipo_execucao: Literal["manual", "agendada"] | None = None,
    status: Literal[
        "iniciada", "concluida", "concluida_com_erros", "erro"
    ] | None = None,
    session: Session = Depends(get_db),
):
    itens = web_admin_service.listar_execucoes(
        session,
        limite=limite,
        tipo_execucao=tipo_execucao,
        status=status,
    )
    return success({"total": len(itens), "items": itens})


@router.get("/execucoes/{execucao_id}")
def detalhe_execucao(
    execucao_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(web_admin_service.obter_execucao(session, execucao_id))


@router.get("/logs")
def logs_recentes(limite: int = Query(default=100, ge=1, le=500)):
    return success(web_runtime_service.ler_logs_recentes(limite))


@router.post("/monitoramento/jobs", status_code=202)
def iniciar_job(payload: MonitorJobPayload):
    try:
        job = web_runtime_service.job_manager.iniciar(
            payload.limite_extracao,
            payload.limite_validacao,
        )
    except web_runtime_service.ExecucaoEmAndamentoError as exc:
        return JSONResponse(
            status_code=409,
            content={
                "ok": False,
                "error": {"code": "execution_in_progress", "message": str(exc)},
            },
        )
    return success(job, message="Execucao manual iniciada.")


@router.get("/monitoramento/jobs/{job_id}")
def consultar_job(
    job_id: str = Path(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$"),
):
    job = web_runtime_service.job_manager.obter(job_id)
    if not job:
        return JSONResponse(
            status_code=404,
            content={
                "ok": False,
                "error": {"code": "job_not_found", "message": "Execucao nao encontrada."},
            },
        )
    return success(job)


@router.get("/monitoramento/jobs/{job_id}/logs")
def consultar_logs_job(
    job_id: str = Path(
        min_length=32,
        max_length=32,
        pattern=r"^[0-9a-f]{32}$",
    ),
    desde: int = Query(default=0, ge=0),
):
    dados = web_runtime_service.job_manager.logs(job_id, desde)
    if not dados:
        return JSONResponse(
            status_code=404,
            content={
                "ok": False,
                "error": {"code": "job_not_found", "message": "Execucao nao encontrada."},
            },
        )
    return success(dados)
