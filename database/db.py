from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, declarative_base, sessionmaker


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(Path(os.getenv("MONITOR_ENV_FILE", str(PROJECT_ROOT / ".env"))))

def _normalizar_database_url(database_url: str) -> str:
    """Resolve caminhos SQLite relativos a partir da raiz do projeto."""
    if not database_url.startswith("sqlite:///"):
        return database_url
    if database_url.startswith("sqlite:////"):
        return database_url

    caminho = database_url.replace("sqlite:///", "", 1)
    if caminho == ":memory:":
        return database_url

    caminho_path = Path(caminho)
    if caminho_path.is_absolute():
        return database_url
    caminho_absoluto = (PROJECT_ROOT / caminho_path).resolve()
    return f"sqlite:///{caminho_absoluto.as_posix()}"


def _obter_timeout_sqlite() -> int:
    try:
        return int(os.getenv("SQLITE_TIMEOUT_SECONDS", "60"))
    except ValueError:
        return 60


DATABASE_URL = _normalizar_database_url(
    os.getenv("DATABASE_URL", "sqlite:///monitor_noticias.db")
)

connect_args = (
    {"check_same_thread": False, "timeout": _obter_timeout_sqlite()}
    if DATABASE_URL.startswith("sqlite")
    else {}
)

engine = create_engine(
    DATABASE_URL,
    connect_args=connect_args,
    future=True,
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _configurar_sqlite(dbapi_connection, connection_record) -> None:
    """Ajusta SQLite para reduzir conflitos entre interface web, CLI e coleta."""
    if not DATABASE_URL.startswith("sqlite"):
        return

    cursor = dbapi_connection.cursor()
    try:
        cursor.execute(f"PRAGMA busy_timeout={_obter_timeout_sqlite() * 1000}")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
    finally:
        cursor.close()

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    future=True,
)

Base = declarative_base()


@contextmanager
def get_db_session() -> Iterator[Session]:
    """Fornece uma sessao do banco e garante o fechamento correto."""
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def testar_conexao() -> bool:
    """Executa uma consulta simples para validar a conexao com o banco."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as exc:
        print(f"Falha ao testar a conexao com o banco: {exc}")
        return False
