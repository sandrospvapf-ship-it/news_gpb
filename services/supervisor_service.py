from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from datetime import datetime
from typing import IO
from urllib.request import urlopen

from dotenv import dotenv_values


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = Path(os.getenv("MONITOR_ENV_FILE", str(PROJECT_ROOT / ".env")))
LOG_DIR = PROJECT_ROOT / "logs"
STATUS_PATH = LOG_DIR / "service_supervisor.status.json"
LOCK_PATH = LOG_DIR / "service_supervisor.lock"
SUPERVISOR_LOG = LOG_DIR / "service_supervisor.log"
DEFAULT_WEB_PORT = 8600
CHECK_INTERVAL_SECONDS = 10
HEALTH_INTERVAL_SECONDS = 30
STARTUP_GRACE_SECONDS = 30
MAX_HEALTH_FAILURES = 3


def _bool(valor: str | None, padrao: bool = True) -> bool:
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "yes", "sim", "s"}


def _config_reinicio() -> tuple[bool, str]:
    config = dotenv_values(ENV_PATH)
    habilitado = _bool(config.get("SERVICES_RESTART_ENABLED"), True)
    horario = str(config.get("SERVICES_RESTART_TIME") or "04:00").strip()
    try:
        hora, minuto = (int(parte) for parte in horario.split(":"))
        if not (0 <= hora <= 23 and 0 <= minuto <= 59):
            raise ValueError
        horario = f"{hora:02d}:{minuto:02d}"
    except (TypeError, ValueError):
        horario = "04:00"
    return habilitado, horario


def _config_agendador() -> tuple[bool, tuple[str, ...], str, str, str]:
    """Le a configuracao que exige reinicio do processo do agendador."""
    config = dotenv_values(ENV_PATH)
    habilitado = _bool(config.get("SCHEDULER_ENABLED"), False)
    horarios = tuple(
        item.strip()
        for item in str(config.get("SCHEDULER_TIMES") or "").split(",")
        if item.strip()
    )
    return (
        habilitado,
        horarios,
        str(config.get("SCHEDULER_MAX_EXTRACTIONS_PER_RUN") or "100"),
        str(config.get("SCHEDULER_MAX_VALIDATIONS_PER_RUN") or "100"),
        str(config.get("SCHEDULER_RUN_ON_START") or "false"),
    )


def _config_web_port() -> int:
    config = dotenv_values(ENV_PATH)
    valor = str(
        os.getenv("WEB_PORT") or config.get("WEB_PORT") or DEFAULT_WEB_PORT
    ).strip()
    try:
        porta = int(valor)
    except ValueError:
        return DEFAULT_WEB_PORT
    if not 1 <= porta <= 65535:
        return DEFAULT_WEB_PORT
    return porta


def _configurar_logger() -> logging.Logger:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("monitor_noticias.supervisor")
    if not logger.handlers:
        handler = RotatingFileHandler(
            SUPERVISOR_LOG,
            maxBytes=2_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
        )
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
    return logger


def _adquirir_lock() -> IO[bytes]:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    arquivo = LOCK_PATH.open("a+b")
    arquivo.seek(0)
    if arquivo.read(1) != b"1":
        arquivo.seek(0)
        arquivo.write(b"1")
        arquivo.flush()
    arquivo.seek(0)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(arquivo.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, IOError) as exc:
        arquivo.close()
        raise RuntimeError("Ja existe um supervisor ativo para este projeto.") from exc
    return arquivo


def _finalizar_execucoes_interrompidas(motivo: str) -> int:
    from database.db import SessionLocal
    from database.models import ExecucaoMonitoramento

    session = SessionLocal()
    try:
        agora = datetime.utcnow()
        execucoes = (
            session.query(ExecucaoMonitoramento)
            .filter(ExecucaoMonitoramento.status == "iniciada")
            .all()
        )
        for execucao in execucoes:
            execucao.status = "interrompida_reinicio"
            execucao.data_fim = agora
            execucao.duracao_segundos = max(
                0, int((agora - execucao.data_inicio).total_seconds())
            )
            execucao.erros = json.dumps([motivo], ensure_ascii=False)
            execucao.resumo_json = json.dumps(
                {
                    "tipo_execucao": execucao.tipo_execucao,
                    "status": "interrompida_reinicio",
                    "erros": [motivo],
                },
                ensure_ascii=False,
            )
        session.commit()
        return len(execucoes)
    finally:
        session.close()


def _ha_execucao_em_andamento() -> bool:
    from database.db import SessionLocal
    from database.models import ExecucaoMonitoramento

    session = SessionLocal()
    try:
        return (
            session.query(ExecucaoMonitoramento)
            .filter(ExecucaoMonitoramento.status == "iniciada")
            .first()
            is not None
        )
    finally:
        session.close()


def _process_creation_kwargs() -> dict:
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def _encerrar_arvore_processo(processo: subprocess.Popen | None) -> None:
    if not processo or processo.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(processo.pid), "/T", "/F"],
            capture_output=True,
            check=False,
            timeout=20,
        )
        return
    try:
        os.killpg(os.getpgid(processo.pid), signal.SIGTERM)
        processo.wait(timeout=10)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(os.getpgid(processo.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass


def _saudavel(url: str) -> bool:
    try:
        with urlopen(url, timeout=5) as resposta:
            return 200 <= resposta.status < 400
    except Exception:
        return False


class ServiceSupervisor:
    def __init__(self) -> None:
        self.logger = _configurar_logger()
        self.processos: dict[str, subprocess.Popen] = {}
        self.logs: dict[str, tuple[IO[bytes], IO[bytes]]] = {}
        self.executando = True
        self.iniciado_em = datetime.now()
        self.ultimo_reinicio: datetime | None = None
        self.ultimo_reinicio_agendado: str | None = None
        self.ultima_saude = 0.0
        self.falhas_saude = 0
        self.motivo_ultimo_reinicio = "inicio_do_supervisor"
        self.config_agendador = _config_agendador()

    def _comando_servico(self, nome: str) -> list[str]:
        if nome == "web":
            return [sys.executable, "-u", "web_server.py"]
        if nome == "agendador":
            return [sys.executable, "-u", "app.py", "--iniciar-agendador"]
        raise ValueError(f"Servico desconhecido: {nome}.")

    def _iniciar_servico(self, nome: str) -> None:
        stdout_path = LOG_DIR / f"{nome}_supervisor.out.log"
        stderr_path = LOG_DIR / f"{nome}_supervisor.err.log"
        stdout = stdout_path.open("ab")
        stderr = stderr_path.open("ab")
        try:
            processo = subprocess.Popen(
                self._comando_servico(nome),
                cwd=PROJECT_ROOT,
                stdout=stdout,
                stderr=stderr,
                env={
                    **os.environ,
                    **{
                        chave: valor
                        for chave, valor in dotenv_values(ENV_PATH).items()
                        if chave.startswith("SCHEDULER_") and valor is not None
                    },
                },
                **_process_creation_kwargs(),
            )
        except Exception:
            stdout.close()
            stderr.close()
            raise
        self.processos[nome] = processo
        self.logs[nome] = (stdout, stderr)
        self.logger.info("Servico %s iniciado. PID=%s.", nome, processo.pid)

    def _fechar_logs(self) -> None:
        for arquivos in self.logs.values():
            for arquivo in arquivos:
                arquivo.close()
        self.logs.clear()

    def _parar_servico(self, nome: str) -> None:
        processo = self.processos.pop(nome, None)
        _encerrar_arvore_processo(processo)
        arquivos = self.logs.pop(nome, None)
        if arquivos:
            for arquivo in arquivos:
                arquivo.close()

    def parar_servicos(self, motivo: str) -> None:
        self.logger.info("Encerrando servicos. Motivo=%s.", motivo)
        for processo in self.processos.values():
            _encerrar_arvore_processo(processo)
        self.processos.clear()
        self._fechar_logs()
        total = _finalizar_execucoes_interrompidas(
            f"Execucao interrompida pelo supervisor: {motivo}."
        )
        if total:
            self.logger.warning("%s execucao(oes) em andamento marcada(s) como interrompida(s).", total)

    def iniciar_servicos(self) -> None:
        self._iniciar_servico("web")
        self.config_agendador = _config_agendador()
        if self.config_agendador[0]:
            self._iniciar_servico("agendador")
        self.iniciado_em = datetime.now()
        self.falhas_saude = 0
        self._gravar_status()

    def reiniciar_servicos(self, motivo: str) -> None:
        self.parar_servicos(motivo)
        time.sleep(2)
        self.iniciar_servicos()
        self.ultimo_reinicio = datetime.now()
        self.motivo_ultimo_reinicio = motivo
        self.logger.info("Reinicio concluido. Motivo=%s.", motivo)

    def _sincronizar_agendador(self) -> None:
        config_atual = _config_agendador()
        if config_atual == self.config_agendador:
            return

        if "agendador" in self.processos and _ha_execucao_em_andamento():
            return

        self.logger.info("Configuracao do agendador alterada; recarregando servico.")
        self._parar_servico("agendador")
        self.config_agendador = config_atual
        if config_atual[0]:
            self._iniciar_servico("agendador")
        self._gravar_status()

    def _gravar_status(self) -> None:
        habilitado, horario = _config_reinicio()
        dados = {
            "supervisor_pid": os.getpid(),
            "atualizado_em": datetime.now().isoformat(timespec="seconds"),
            "reinicio_habilitado": habilitado,
            "horario_reinicio": horario,
            "ultimo_reinicio": (
                self.ultimo_reinicio.isoformat(timespec="seconds")
                if self.ultimo_reinicio
                else None
            ),
            "motivo_ultimo_reinicio": self.motivo_ultimo_reinicio,
            "servicos": {
                nome: {"pid": processo.pid, "ativo": processo.poll() is None}
                for nome, processo in self.processos.items()
            },
        }
        temporario = STATUS_PATH.with_suffix(".tmp")
        temporario.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        temporario.replace(STATUS_PATH)

    def _verificar_processos(self) -> bool:
        for nome, processo in self.processos.items():
            if processo.poll() is not None:
                self.logger.error(
                    "Servico %s encerrou inesperadamente. Codigo=%s.",
                    nome,
                    processo.returncode,
                )
                return False
        return True

    def _verificar_saude(self) -> bool:
        porta = _config_web_port()
        return _saudavel(f"http://127.0.0.1:{porta}/api/health")

    def executar(self) -> None:
        self.logger.info("Supervisor iniciado. PID=%s.", os.getpid())
        _finalizar_execucoes_interrompidas(
            "Execucao encontrada sem processo responsavel ao iniciar o supervisor."
        )
        self.iniciar_servicos()
        while self.executando:
            agora = datetime.now()
            habilitado, horario = _config_reinicio()
            chave_agendada = f"{agora:%Y-%m-%d} {horario}"
            if (
                habilitado
                and agora.strftime("%H:%M") == horario
                and self.ultimo_reinicio_agendado != chave_agendada
            ):
                self.ultimo_reinicio_agendado = chave_agendada
                self.reiniciar_servicos(f"reinicio_diario_{horario}")
                continue

            if not self._verificar_processos():
                self.reiniciar_servicos("processo_encerrado")
                continue

            self._sincronizar_agendador()

            tempo_ativo = (agora - self.iniciado_em).total_seconds()
            if (
                tempo_ativo >= STARTUP_GRACE_SECONDS
                and time.monotonic() - self.ultima_saude >= HEALTH_INTERVAL_SECONDS
            ):
                self.ultima_saude = time.monotonic()
                if self._verificar_saude():
                    self.falhas_saude = 0
                else:
                    self.falhas_saude += 1
                    self.logger.warning(
                        "Falha de saude %s/%s.",
                        self.falhas_saude,
                        MAX_HEALTH_FAILURES,
                    )
                    if self.falhas_saude >= MAX_HEALTH_FAILURES:
                        self.reiniciar_servicos("falha_de_saude")
                        continue

            self._gravar_status()
            time.sleep(CHECK_INTERVAL_SECONDS)

    def encerrar(self, *_args) -> None:
        self.executando = False


def main() -> None:
    lock = _adquirir_lock()
    supervisor = ServiceSupervisor()
    signal.signal(signal.SIGINT, supervisor.encerrar)
    signal.signal(signal.SIGTERM, supervisor.encerrar)
    try:
        supervisor.executar()
    finally:
        supervisor.parar_servicos("encerramento_do_supervisor")
        supervisor._gravar_status()
        lock.close()
        supervisor.logger.info("Supervisor encerrado.")


if __name__ == "__main__":
    main()
