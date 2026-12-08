from __future__ import annotations

import os
from pathlib import Path
import threading

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = Path(os.getenv("MONITOR_ENV_FILE", str(PROJECT_ROOT / ".env")))
load_dotenv(ENV_PATH)

DEFAULT_SCHEDULER_TIMES = (
    "01:00",
    "07:00",
    "08:00",
    "09:30",
    "11:00",
    "13:00",
    "15:00",
    "18:30",
    "22:00",
)
_ENV_WRITE_LOCK = threading.Lock()


def str_para_bool(valor: str | None, padrao: bool = False) -> bool:
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "yes", "sim", "s"}


def _obter_int_env(nome: str, padrao: int) -> int:
    try:
        return int(os.getenv(nome, str(padrao)))
    except (TypeError, ValueError):
        return padrao


def obter_scheduler_enabled() -> bool:
    return str_para_bool(os.getenv("SCHEDULER_ENABLED"), False)


def normalizar_scheduler_horarios(valor: str | list[str] | tuple[str, ...]) -> list[str]:
    """Normaliza horarios diarios no formato HH:MM, removendo duplicacoes."""
    itens = valor.split(",") if isinstance(valor, str) else valor
    horarios: set[str] = set()
    for item in itens:
        horario = str(item).strip()
        partes = horario.split(":")
        if len(partes) != 2:
            continue
        try:
            hora, minuto = (int(parte) for parte in partes)
        except ValueError:
            continue
        if 0 <= hora <= 23 and 0 <= minuto <= 59:
            horarios.add(f"{hora:02d}:{minuto:02d}")
    return sorted(horarios)


def obter_scheduler_horarios() -> list[str]:
    valor = os.getenv("SCHEDULER_TIMES")
    if valor is None:
        return list(DEFAULT_SCHEDULER_TIMES)
    return normalizar_scheduler_horarios(valor)


def obter_scheduler_max_extractions_per_run() -> int:
    return max(1, _obter_int_env("SCHEDULER_MAX_EXTRACTIONS_PER_RUN", 100))


def obter_scheduler_max_validations_per_run() -> int:
    return max(1, _obter_int_env("SCHEDULER_MAX_VALIDATIONS_PER_RUN", 100))


def obter_scheduler_run_on_start() -> bool:
    return str_para_bool(os.getenv("SCHEDULER_RUN_ON_START"), False)


def obter_reinicio_servicos_habilitado() -> bool:
    return str_para_bool(os.getenv("SERVICES_RESTART_ENABLED"), True)


def obter_reinicio_servicos_horario() -> str:
    horarios = normalizar_scheduler_horarios(
        os.getenv("SERVICES_RESTART_TIME", "04:00")
    )
    return horarios[0] if horarios else "04:00"


def obter_log_config() -> dict:
    return {
        "log_dir": os.getenv("LOG_DIR", "logs"),
        "log_file": os.getenv("LOG_FILE", "monitor_noticias.log"),
        "max_bytes": max(1024, _obter_int_env("LOG_MAX_BYTES", 5_242_880)),
        "backup_count": max(1, _obter_int_env("LOG_BACKUP_COUNT", 5)),
    }


def _bool_para_env(valor: bool) -> str:
    return "true" if valor else "false"


def _atualizar_env(valores: dict[str, str]) -> None:
    env_path = Path(os.getenv("MONITOR_ENV_FILE", str(PROJECT_ROOT / ".env")))
    with _ENV_WRITE_LOCK:
        linhas = (
            env_path.read_text(encoding="utf-8").splitlines()
            if env_path.exists()
            else []
        )
        chaves_atualizadas: set[str] = set()
        novas_linhas: list[str] = []

        for linha in linhas:
            if not linha.strip() or linha.lstrip().startswith("#") or "=" not in linha:
                novas_linhas.append(linha)
                continue

            chave = linha.split("=", 1)[0].strip()
            if chave == "SCHEDULER_INTERVAL_MINUTES":
                continue
            if chave in valores:
                novas_linhas.append(f"{chave}={valores[chave]}")
                chaves_atualizadas.add(chave)
            else:
                novas_linhas.append(linha)

        for chave, valor in valores.items():
            if chave not in chaves_atualizadas:
                novas_linhas.append(f"{chave}={valor}")

        temporario = env_path.with_name(f"{env_path.name}.tmp")
        temporario.write_text(
            "\n".join(novas_linhas) + "\n",
            encoding="utf-8",
        )
        temporario.replace(env_path)

    for chave, valor in valores.items():
        os.environ[chave] = valor
    load_dotenv(env_path, override=True)


def atualizar_reinicio_servicos_env(habilitado: bool) -> None:
    """Habilita ou desabilita o reinicio diario executado pelo supervisor."""
    _atualizar_env({"SERVICES_RESTART_ENABLED": _bool_para_env(habilitado)})


def _valores_scheduler_env(
    scheduler_enabled: bool,
    scheduler_run_on_start: bool,
    scheduler_horarios: list[str],
    scheduler_max_extractions_per_run: int = 100,
    scheduler_max_validations_per_run: int = 100,
) -> dict[str, str]:
    horarios = normalizar_scheduler_horarios(scheduler_horarios)
    if not horarios:
        raise ValueError("Selecione pelo menos um horario para o agendador.")

    return {
        "SCHEDULER_ENABLED": _bool_para_env(scheduler_enabled),
        "SCHEDULER_RUN_ON_START": _bool_para_env(scheduler_run_on_start),
        "SCHEDULER_TIMES": ",".join(horarios),
        "SCHEDULER_MAX_EXTRACTIONS_PER_RUN": str(
            max(1, int(scheduler_max_extractions_per_run))
        ),
        "SCHEDULER_MAX_VALIDATIONS_PER_RUN": str(
            max(1, int(scheduler_max_validations_per_run))
        ),
    }


def atualizar_scheduler_env(
    scheduler_enabled: bool,
    scheduler_run_on_start: bool,
    scheduler_horarios: list[str],
    scheduler_max_extractions_per_run: int = 100,
    scheduler_max_validations_per_run: int = 100,
) -> None:
    """Atualiza as configuracoes editaveis do agendador no arquivo .env."""
    _atualizar_env(
        _valores_scheduler_env(
            scheduler_enabled,
            scheduler_run_on_start,
            scheduler_horarios,
            scheduler_max_extractions_per_run,
            scheduler_max_validations_per_run,
        )
    )


def atualizar_scheduler_e_reinicio_env(
    scheduler_enabled: bool,
    scheduler_run_on_start: bool,
    scheduler_horarios: list[str],
    scheduler_max_extractions_per_run: int = 100,
    scheduler_max_validations_per_run: int = 100,
    reinicio_servicos_habilitado: bool = True,
) -> None:
    """Persiste toda a configuracao operacional em uma unica troca atomica."""
    valores = _valores_scheduler_env(
        scheduler_enabled,
        scheduler_run_on_start,
        scheduler_horarios,
        scheduler_max_extractions_per_run,
        scheduler_max_validations_per_run,
    )
    valores["SERVICES_RESTART_ENABLED"] = _bool_para_env(
        reinicio_servicos_habilitado
    )
    _atualizar_env(valores)
