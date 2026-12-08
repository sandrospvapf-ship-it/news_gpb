from __future__ import annotations

from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import threading
from typing import Any, IO

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from config.scheduler_config import (
    obter_scheduler_horarios,
    obter_scheduler_max_extractions_per_run,
    obter_scheduler_max_validations_per_run,
    obter_scheduler_run_on_start,
)
from database.db import SessionLocal
from database.init_db import init_db
from database.repositories import (
    criar_execucao_monitoramento,
    finalizar_execucao_monitoramento,
)
from services.extraction_service import extrair_textos_pendentes
from services.logging_service import obter_logger
from services.monitor_service import coletar_urls_todas_fontes
from services.relevance_service import validar_textos_extraidos


SCHEDULER_TIMEZONE = "America/Sao_Paulo"
_EXECUCAO_AGENDADA_LOCK = threading.Lock()
PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXECUTION_LOCK_PATH = PROJECT_ROOT / "logs" / "monitoramento.lock"


def _tentar_adquirir_lock_execucao() -> IO[bytes] | None:
    """Adquire um lock interprocesso sem bloquear o servidor ou o agendador."""
    EXECUTION_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    arquivo: IO[bytes] | None = None
    try:
        arquivo = EXECUTION_LOCK_PATH.open("a+b")
        arquivo.seek(0)
        if arquivo.read(1) != b"1":
            arquivo.seek(0)
            arquivo.write(b"1")
            arquivo.flush()
        arquivo.seek(0)

        if os.name == "nt":
            import msvcrt

            msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(arquivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, IOError):
        if arquivo is not None:
            arquivo.close()
        return None
    return arquivo


def _liberar_lock_execucao(arquivo: IO[bytes]) -> None:
    try:
        arquivo.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(arquivo.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(arquivo.fileno(), fcntl.LOCK_UN)
    finally:
        arquivo.close()


def _garantir_banco_sem_saida() -> None:
    buffer = StringIO()
    with redirect_stdout(buffer):
        init_db()


def _erros_coleta(coleta: dict[str, Any]) -> list:
    erros: list = []
    erros.extend(coleta.get("erros", []) or [])
    for item in coleta.get("por_fonte", []) or []:
        erros.extend(item.get("erros", []) or [])
    return [erro for erro in erros if erro]


def _erros_extracao(extracao: dict[str, Any]) -> list:
    erros: list = []
    if extracao.get("erros"):
        erros.append(f"Erros de extracao: {extracao.get('erros')}")
    for item in extracao.get("resultados", []) or []:
        if item.get("erro"):
            erros.append(item["erro"])
    return erros


def _erros_validacao(validacao: dict[str, Any]) -> list:
    erros: list = []
    if validacao.get("erros"):
        erros.append(f"Erros de validacao: {validacao.get('erros')}")
    for item in validacao.get("resultados", []) or []:
        if item.get("erro"):
            erros.append(item["erro"])
    return erros


def _consolidar_erros(
    coleta: dict[str, Any],
    extracao: dict[str, Any],
    validacao: dict[str, Any],
) -> list:
    erros: list = []
    erros.extend(_erros_coleta(coleta))
    erros.extend(_erros_extracao(extracao))
    erros.extend(_erros_validacao(validacao))
    return [str(erro) for erro in erros if erro]


def _executar_fluxo_monitoramento_sem_lock(
    tipo_execucao: str = "manual",
    limite_extracao: int | None = None,
    limite_validacao: int | None = None,
) -> dict[str, Any]:
    """Executa coleta, extracao e validacao em sequencia com historico."""
    logger = obter_logger("scheduler")
    _garantir_banco_sem_saida()

    session = SessionLocal()
    execucao_id: int | None = None
    resumo: dict[str, Any] = {
        "tipo_execucao": tipo_execucao,
        "coleta": {},
        "extracao": {},
        "validacao": {},
        "erros": [],
        "status": "iniciada",
    }

    try:
        execucao = criar_execucao_monitoramento(session, tipo_execucao)
        execucao_id = execucao.id
        logger.info("Execucao %s iniciada (%s).", execucao_id, tipo_execucao)

        logger.info("Execucao %s: iniciando fase de coleta de links.", execucao_id)
        coleta = coletar_urls_todas_fontes(session, somente_ativas=True)
        logger.info(
            "Coleta concluida: links=%s novos=%s existentes=%s erros=%s.",
            coleta.get("total_links_encontrados"),
            coleta.get("total_links_novos"),
            coleta.get("total_links_existentes"),
            len(coleta.get("erros", [])),
        )

        logger.info(
            "Execucao %s: iniciando fase de extracao de textos (limite=%s).",
            execucao_id,
            limite_extracao
            if limite_extracao is not None
            else obter_scheduler_max_extractions_per_run(),
        )
        extracao = extrair_textos_pendentes(
            session,
            limite=limite_extracao
            if limite_extracao is not None
            else obter_scheduler_max_extractions_per_run(),
            urls_prioritarias=[
                *coleta.get("links_novos_urls", []),
                *coleta.get("links_existentes_urls", []),
            ],
            preencher_com_pendentes=False,
        )
        logger.info(
            "Extracao concluida: processadas=%s sucessos=%s erros=%s.",
            extracao.get("total_processadas"),
            extracao.get("sucessos"),
            extracao.get("erros"),
        )

        logger.info(
            "Execucao %s: iniciando fase de validacao de relevancia (limite=%s).",
            execucao_id,
            limite_validacao
            if limite_validacao is not None
            else obter_scheduler_max_validations_per_run(),
        )
        validacao = validar_textos_extraidos(
            session,
            limite=limite_validacao
            if limite_validacao is not None
            else obter_scheduler_max_validations_per_run(),
        )
        logger.info(
            "Validacao concluida: relevantes=%s irrelevantes=%s duplicados=%s erros=%s.",
            validacao.get("relevantes"),
            validacao.get("irrelevantes"),
            validacao.get("duplicados"),
            validacao.get("erros"),
        )

        erros = _consolidar_erros(coleta, extracao, validacao)
        status = "concluida_com_erros" if erros else "concluida"
        resumo.update(
            {
                "coleta": coleta,
                "extracao": extracao,
                "validacao": validacao,
                "erros": erros,
                "status": status,
            }
        )

        finalizar_execucao_monitoramento(
            session,
            execucao_id,
            status,
            resumo,
            erros=erros,
        )
        logger.info("Execucao %s finalizada com status %s.", execucao_id, status)
        return resumo
    except Exception as exc:
        erro = str(exc)
        resumo["erros"] = [erro]
        resumo["status"] = "erro"
        logger.exception("Erro geral na execucao de monitoramento.")
        if execucao_id is not None:
            try:
                finalizar_execucao_monitoramento(
                    session,
                    execucao_id,
                    "erro",
                    resumo,
                    erros=[erro],
                )
            except Exception:
                logger.exception("Falha ao finalizar execucao com erro.")
        return resumo
    finally:
        session.close()


def executar_fluxo_monitoramento(
    tipo_execucao: str = "manual",
    limite_extracao: int | None = None,
    limite_validacao: int | None = None,
) -> dict[str, Any]:
    """Executa o fluxo sem permitir sobreposicao entre processos."""
    logger = obter_logger("scheduler")
    lock = _tentar_adquirir_lock_execucao()
    if lock is None:
        logger.warning(
            "Execucao %s ignorada porque outra rodada esta em andamento.",
            tipo_execucao,
        )
        return {
            "tipo_execucao": tipo_execucao,
            "status": "ignorada_em_andamento",
            "erros": ["Outra execucao de monitoramento esta em andamento."],
        }

    try:
        return _executar_fluxo_monitoramento_sem_lock(
            tipo_execucao=tipo_execucao,
            limite_extracao=limite_extracao,
            limite_validacao=limite_validacao,
        )
    finally:
        _liberar_lock_execucao(lock)


def executar_fluxo_monitoramento_agendado(
    limite_extracao: int | None = None,
    limite_validacao: int | None = None,
) -> dict[str, Any]:
    """Executa uma rodada agendada sem sobrepor outra rodada no processo."""
    logger = obter_logger("scheduler")
    if not _EXECUCAO_AGENDADA_LOCK.acquire(blocking=False):
        logger.warning(
            "Execucao agendada ignorada porque outra rodada ainda esta em andamento."
        )
        return {"tipo_execucao": "agendada", "status": "ignorada_em_andamento"}
    try:
        return executar_fluxo_monitoramento(
            tipo_execucao="agendada",
            limite_extracao=limite_extracao,
            limite_validacao=limite_validacao,
        )
    finally:
        _EXECUCAO_AGENDADA_LOCK.release()


def _adicionar_jobs_diarios(scheduler) -> None:
    horarios = obter_scheduler_horarios()
    if not horarios:
        raise RuntimeError("Nenhum horario valido foi configurado no agendador.")

    for horario in horarios:
        hora, minuto = (int(parte) for parte in horario.split(":"))
        scheduler.add_job(
            executar_fluxo_monitoramento_agendado,
            CronTrigger(hour=hora, minute=minuto, timezone=SCHEDULER_TIMEZONE),
            kwargs={
                "limite_extracao": obter_scheduler_max_extractions_per_run(),
                "limite_validacao": obter_scheduler_max_validations_per_run(),
            },
            max_instances=1,
            coalesce=True,
            id=f"monitoramento_noticias_{hora:02d}{minuto:02d}",
            replace_existing=True,
        )


def criar_scheduler() -> BlockingScheduler:
    """Cria o agendador bloqueante com uma execucao por vez."""
    scheduler = BlockingScheduler(timezone=SCHEDULER_TIMEZONE)
    _adicionar_jobs_diarios(scheduler)
    return scheduler


def criar_background_scheduler() -> BackgroundScheduler:
    """Cria agendador em background para integracoes que nao bloqueiam o processo."""
    scheduler = BackgroundScheduler(timezone=SCHEDULER_TIMEZONE)
    _adicionar_jobs_diarios(scheduler)
    return scheduler


def iniciar_scheduler_background() -> BackgroundScheduler:
    """Inicia o agendador em background e retorna a instancia ativa."""
    logger = obter_logger("scheduler")
    _garantir_banco_sem_saida()
    scheduler = criar_background_scheduler()
    scheduler.start()
    logger.info(
        "Agendador em background iniciado. Horarios diarios=%s.",
        ", ".join(obter_scheduler_horarios()),
    )
    if obter_scheduler_run_on_start():
        logger.info("Executando rodada inicial em background.")
        executar_fluxo_monitoramento_agendado(
            limite_extracao=obter_scheduler_max_extractions_per_run(),
            limite_validacao=obter_scheduler_max_validations_per_run(),
        )
    return scheduler


def iniciar_scheduler() -> None:
    """Inicializa banco, configura logs e inicia o loop do APScheduler."""
    logger = obter_logger("scheduler")
    _garantir_banco_sem_saida()
    scheduler = criar_scheduler()

    logger.info(
        "Agendador iniciado. Horarios diarios=%s.",
        ", ".join(obter_scheduler_horarios()),
    )
    if obter_scheduler_run_on_start():
        logger.info("Executando rodada inicial antes do loop do agendador.")
        executar_fluxo_monitoramento_agendado(
            limite_extracao=obter_scheduler_max_extractions_per_run(),
            limite_validacao=obter_scheduler_max_validations_per_run(),
        )

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Agendador interrompido pelo usuario.")
        scheduler.shutdown(wait=False)
