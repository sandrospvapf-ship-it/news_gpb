from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(Path(os.getenv("MONITOR_ENV_FILE", str(PROJECT_ROOT / ".env"))))

DEFAULT_WEB_HOST = "127.0.0.1"
DEFAULT_WEB_PORT = 8600


def _obter_porta() -> int:
    valor = os.getenv("WEB_PORT", str(DEFAULT_WEB_PORT)).strip()
    try:
        porta = int(valor)
    except ValueError as exc:
        raise ValueError("WEB_PORT deve ser um numero inteiro.") from exc
    if not 1 <= porta <= 65535:
        raise ValueError("WEB_PORT deve estar entre 1 e 65535.")
    return porta


def main() -> None:
    host = os.getenv("WEB_HOST", DEFAULT_WEB_HOST).strip() or DEFAULT_WEB_HOST
    uvicorn.run(
        "web.app:app",
        host=host,
        port=_obter_porta(),
    )


if __name__ == "__main__":
    main()
