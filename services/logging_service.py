from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from config.scheduler_config import obter_log_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOGGER_NAME = "monitor_noticias"


def _obter_log_level() -> int:
    nome_level = os.getenv("LOG_LEVEL", "INFO").upper()
    return getattr(logging, nome_level, logging.INFO)


def configurar_logging() -> logging.Logger:
    """Configura logs em arquivo com rotacao e tambem no console."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(_obter_log_level())
    logger.propagate = False

    if logger.handlers:
        return logger

    config = obter_log_config()
    log_dir = Path(config["log_dir"])
    if not log_dir.is_absolute():
        log_dir = PROJECT_ROOT / log_dir
    log_dir.mkdir(parents=True, exist_ok=True)
    caminho_log = log_dir / config["log_file"]

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    arquivo_handler = RotatingFileHandler(
        caminho_log,
        maxBytes=config["max_bytes"],
        backupCount=config["backup_count"],
        encoding="utf-8",
    )
    arquivo_handler.setFormatter(formatter)
    arquivo_handler.setLevel(_obter_log_level())

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(_obter_log_level())

    logger.addHandler(arquivo_handler)
    logger.addHandler(console_handler)
    return logger


def obter_logger(nome: str | None = None) -> logging.Logger:
    logger_base = configurar_logging()
    if not nome:
        return logger_base
    return logging.getLogger(f"{LOGGER_NAME}.{nome}")
