from __future__ import annotations

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from config.scheduler_config import (
    PROJECT_ROOT,
    atualizar_scheduler_e_reinicio_env,
    obter_log_config,
    obter_reinicio_servicos_habilitado,
    obter_reinicio_servicos_horario,
    obter_scheduler_enabled,
    obter_scheduler_horarios,
    obter_scheduler_max_extractions_per_run,
    obter_scheduler_max_validations_per_run,
    obter_scheduler_run_on_start,
)
from services.logging_service import configurar_logging, obter_logger
from services.scheduler_service import executar_fluxo_monitoramento


logger = obter_logger("web_runtime")
_CONFIG_LOCK = threading.Lock()
MAX_JOB_LOGS = 2000
MAX_COMPLETED_JOBS = 100
_ACTIVE_JOB_STATUSES = {"na_fila", "executando"}


class ExecucaoEmAndamentoError(RuntimeError):
    pass


class _JobLogHandler(logging.Handler):
    def __init__(self, job: dict[str, Any]) -> None:
        super().__init__(logging.INFO)
        self.job = job
        self.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            linha = self.format(record)
        except Exception:
            linha = record.getMessage()
        with self.job["log_lock"]:
            self.job["logs"].append(linha)
            self.job["log_proximo"] += 1
            excedente = len(self.job["logs"]) - MAX_JOB_LOGS
            if excedente > 0:
                del self.job["logs"][:excedente]
                self.job["log_inicio"] += excedente


class ManualJobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="monitor-web")
        self._jobs: dict[str, dict[str, Any]] = {}
        self._active_job_id: str | None = None

    def iniciar(self, limite_extracao: int, limite_validacao: int) -> dict[str, Any]:
        with self._lock:
            if self._active_job_id:
                ativo = self._jobs.get(self._active_job_id)
                if ativo and ativo["status"] in {"na_fila", "executando"}:
                    raise ExecucaoEmAndamentoError(
                        "Ja existe uma execucao manual em andamento."
                    )

            job_id = uuid4().hex
            job = {
                "id": job_id,
                "status": "na_fila",
                "criado_em": datetime.utcnow().isoformat(),
                "iniciado_em": None,
                "finalizado_em": None,
                "limite_extracao": int(limite_extracao),
                "limite_validacao": int(limite_validacao),
                "resumo": None,
                "erro": None,
                "logs": [],
                "log_inicio": 0,
                "log_proximo": 0,
                "log_lock": threading.Lock(),
            }
            self._jobs[job_id] = job
            self._active_job_id = job_id
            self._executor.submit(self._executar, job_id)
            return self._publico(job)

    def _executar(self, job_id: str) -> None:
        job = self._jobs[job_id]
        handler = _JobLogHandler(job)
        logger_base = configurar_logging()
        logger_base.addHandler(handler)
        job["status"] = "executando"
        job["iniciado_em"] = datetime.utcnow().isoformat()
        try:
            resumo = executar_fluxo_monitoramento(
                tipo_execucao="manual",
                limite_extracao=job["limite_extracao"],
                limite_validacao=job["limite_validacao"],
            )
            job["resumo"] = resumo
            status = resumo.get("status") if isinstance(resumo, dict) else None
            if status == "ignorada_em_andamento":
                job["status"] = "rejeitada_em_andamento"
            elif status == "erro":
                job["status"] = "erro"
            elif status == "concluida_com_erros":
                job["status"] = "concluida_com_erros"
            else:
                job["status"] = "concluida"
        except Exception as exc:
            logger.exception("Falha na execucao manual iniciada pela interface web.")
            job["status"] = "erro"
            job["erro"] = str(exc)
        finally:
            job["finalizado_em"] = datetime.utcnow().isoformat()
            logger_base.removeHandler(handler)
            handler.close()
            with self._lock:
                if self._active_job_id == job_id:
                    self._active_job_id = None
                self._remover_jobs_concluidos_excedentes()

    def _remover_jobs_concluidos_excedentes(self) -> None:
        """Mantem somente os jobs terminais mais recentes, preservando o ativo."""
        concluidos = [
            identificador
            for identificador, item in self._jobs.items()
            if identificador != self._active_job_id
            and item.get("status") not in _ACTIVE_JOB_STATUSES
        ]
        excedente = len(concluidos) - MAX_COMPLETED_JOBS
        for identificador in concluidos[: max(0, excedente)]:
            self._jobs.pop(identificador, None)

    def _publico(self, job: dict[str, Any]) -> dict[str, Any]:
        dados = {
            chave: valor
            for chave, valor in job.items()
            if chave not in {"logs", "log_lock", "log_inicio", "log_proximo"}
        }
        with job["log_lock"]:
            dados["quantidade_logs"] = len(job["logs"])
        return dados

    def obter(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return self._publico(job) if job else None

    def logs(self, job_id: str, desde: int = 0) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
        if not job:
            return None
        with job["log_lock"]:
            solicitado = max(0, int(desde))
            primeiro = int(job["log_inicio"])
            proximo = int(job["log_proximo"])
            inicio = min(max(solicitado, primeiro), proximo)
            linhas = list(job["logs"][inicio - primeiro :])
        return {"job_id": job_id, "desde": inicio, "proximo": proximo, "linhas": linhas}

    def encerrar(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=False)


job_manager = ManualJobManager()


def obter_configuracao_agendador() -> dict[str, Any]:
    return {
        "scheduler_enabled": obter_scheduler_enabled(),
        "scheduler_run_on_start": obter_scheduler_run_on_start(),
        "scheduler_horarios": obter_scheduler_horarios(),
        "scheduler_max_extractions_per_run": obter_scheduler_max_extractions_per_run(),
        "scheduler_max_validations_per_run": obter_scheduler_max_validations_per_run(),
        "reinicio_servicos_habilitado": obter_reinicio_servicos_habilitado(),
        "reinicio_servicos_horario": obter_reinicio_servicos_horario(),
        "fuso_horario": "America/Sao_Paulo",
    }


def atualizar_configuracao_agendador(dados: dict[str, Any]) -> dict[str, Any]:
    with _CONFIG_LOCK:
        atualizar_scheduler_e_reinicio_env(
            scheduler_enabled=bool(dados["scheduler_enabled"]),
            scheduler_run_on_start=bool(dados["scheduler_run_on_start"]),
            scheduler_horarios=list(dados["scheduler_horarios"]),
            scheduler_max_extractions_per_run=int(
                dados["scheduler_max_extractions_per_run"]
            ),
            scheduler_max_validations_per_run=int(
                dados["scheduler_max_validations_per_run"]
            ),
            reinicio_servicos_habilitado=bool(
                dados["reinicio_servicos_habilitado"]
            ),
        )
    return obter_configuracao_agendador()


def obter_status_supervisor() -> dict[str, Any]:
    caminho = PROJECT_ROOT / "logs" / "service_supervisor.status.json"
    if not caminho.exists():
        return {"ativo": False, "servicos": {}}
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("Nao foi possivel ler o status do supervisor.")
        return {"ativo": False, "servicos": {}}
    atualizado_em = dados.get("atualizado_em")
    ativo = False
    if atualizado_em:
        try:
            ativo = (datetime.now() - datetime.fromisoformat(atualizado_em)).total_seconds() < 45
        except (TypeError, ValueError):
            pass
    servicos = {
        nome: {"ativo": bool(item.get("ativo")), "pid": item.get("pid")}
        for nome, item in (dados.get("servicos") or {}).items()
        if isinstance(item, dict)
    }
    return {
        "ativo": ativo,
        "supervisor_pid": dados.get("supervisor_pid"),
        "atualizado_em": atualizado_em,
        "reinicio_habilitado": dados.get("reinicio_habilitado"),
        "horario_reinicio": dados.get("horario_reinicio"),
        "ultimo_reinicio": dados.get("ultimo_reinicio"),
        "motivo_ultimo_reinicio": dados.get("motivo_ultimo_reinicio"),
        "servicos": servicos,
    }


def obter_status_agendador() -> dict[str, Any]:
    supervisor = obter_status_supervisor()
    servicos = supervisor.get("servicos", {})
    agendador = servicos.get("agendador", {})
    return {
        "configuracao": obter_configuracao_agendador(),
        "supervisor": supervisor,
        "servico_agendador": agendador,
    }


def _caminho_log() -> Path:
    config = obter_log_config()
    diretorio = Path(config["log_dir"])
    if not diretorio.is_absolute():
        diretorio = PROJECT_ROOT / diretorio
    return (diretorio / config["log_file"]).resolve()


def ler_logs_recentes(limite: int = 100) -> dict[str, Any]:
    limite_seguro = max(1, min(int(limite), 500))
    caminho = _caminho_log()
    if not caminho.exists():
        return {"linhas": [], "total_retornado": 0}
    try:
        linhas = caminho.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        raise RuntimeError("Nao foi possivel ler o arquivo de log.") from exc
    recentes = list(reversed(linhas[-limite_seguro:]))
    return {"linhas": recentes, "total_retornado": len(recentes)}
