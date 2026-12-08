"""Real PostgreSQL tests use an isolated schema and never the application tables."""
from datetime import datetime
import os
from pathlib import Path
import uuid

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url

from scripts.migrate_sqlite_postgres import Base, fingerprint, migrate, validate_source


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "source.db"
    engine = create_engine(f"sqlite:///{path.as_posix()}")
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.execute(Base.metadata.tables["fontes"].insert(), {
            "id": 42, "nome": "Fonte de migração", "tipo_fonte": "portal",
            "dominio": "example.test", "base_url": "https://example.test", "ativo": True,
        })
        conn.execute(Base.metadata.tables["noticias"].insert(), {
            "id": 90, "fonte_id": 42, "url": "https://example.test/noticia",
            "titulo": "Acentuação preservada: ação", "autor": "a" * 605,
            "data_publicacao": datetime(2026, 6, 1, 12, 3, 4, 123456),
            "revisada": True, "slug": "acao",
        })
    engine.dispose()
    return path


@pytest.fixture
def postgres_url():
    url = os.getenv("TEST_POSTGRES_URL")
    if not url:
        pytest.skip("Set TEST_POSTGRES_URL to run PostgreSQL integration tests")
    engine = create_engine(url)
    schema = "migration_test_" + uuid.uuid4().hex
    with engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    target = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    try:
        yield target.render_as_string(hide_password=False)
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        engine.dispose()


def test_preflight_reads_all_tables_and_long_author(source):
    report = migrate(source, "", check_only=True)
    assert report["fontes"]["rows"] == 1
    assert report["noticias"]["rows"] == 1
    assert set(report) == set(Base.metadata.tables)


def test_preflight_rejects_invalid_boolean(source):
    engine = create_engine(f"sqlite:///{source.as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE fontes SET ativo=2")
    with pytest.raises(ValueError, match="Invalid boolean"):
        migrate(source, "", check_only=True)
    engine.dispose()


def test_preflight_rejects_broken_relationship(source):
    engine = create_engine(f"sqlite:///{source.as_posix()}")
    with engine.begin() as conn:
        conn.exec_driver_sql("UPDATE noticias SET fonte_id=999")
    with pytest.raises(ValueError, match="foreign keys"):
        migrate(source, "", check_only=True)
    engine.dispose()


def test_copy_preserves_data_and_advances_sequences(source, postgres_url):
    report = migrate(source, postgres_url)
    engine = create_engine(postgres_url)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            assert fingerprint(conn, table) == report[table.name]
        fontes = Base.metadata.tables["fontes"]
        new_id = conn.execute(fontes.insert().values(
            nome="Nova fonte", dominio="new.test", base_url="https://new.test",
            tipo_fonte="portal", ativo=False,
        ).returning(fontes.c.id)).scalar_one()
        assert new_id > 42
    with pytest.raises(ValueError, match="not empty"):
        migrate(source, postgres_url)
    engine.dispose()


def test_postgres_failure_rolls_back_whole_migration(source, postgres_url):
    engine = create_engine(postgres_url)
    with engine.begin() as conn:
        Base.metadata.create_all(conn)
        conn.exec_driver_sql("ALTER TABLE noticias ADD CONSTRAINT forced_failure CHECK (id < 0)")
    from sqlalchemy.exc import IntegrityError
    with pytest.raises(IntegrityError):
        migrate(source, postgres_url)
    with engine.connect() as conn:
        for table in Base.metadata.sorted_tables:
            assert conn.execute(select(table).limit(1)).first() is None
    engine.dispose()


def test_api_on_postgres_after_migration(source, postgres_url, tmp_path):
    import subprocess
    import sys
    migrate(source, postgres_url)
    environment = os.environ.copy()
    environment.update(DATABASE_URL=postgres_url, MONITOR_ENV_FILE=str(tmp_path / '.env'),
                       AUTH_ENABLED='true', AUTH_USERNAME='admin', AUTH_USERS='',
                       AUTH_SESSION_SECRET='test-secret-only-for-isolated-postgres-schema',
                       AUTH_COOKIE_SECURE='false')
    code = r'''
import os
from services.auth_service import gerar_hash_senha
os.environ['AUTH_PASSWORD_HASH'] = gerar_hash_senha('test-password')
from fastapi.testclient import TestClient
from web.app import create_app
with TestClient(create_app()) as client:
    assert client.get('/api/health').status_code == 200
    assert client.get('/api/dashboard').status_code == 401
    assert client.post('/api/auth/login', json={'usuario':'admin','senha':'wrong'}).status_code == 401
    assert client.post('/api/auth/login', json={'usuario':'admin','senha':'test-password'}).status_code == 200
    for path in ['/', '/static/js/api.js', '/api/dashboard', '/api/fontes',
                 '/api/noticias?revisada=true', '/api/noticias/90', '/api/noticias-revisadas',
                 '/api/execucoes', '/api/agendador/configuracao']:
        response = client.get(path)
        assert response.status_code == 200, (path, response.status_code)
    assert client.patch('/api/noticias/90/revisao', json={'revisada':False}).status_code == 200
    assert client.patch('/api/noticias/90/revisao', json={'revisada':True}).status_code == 200
    for formato in ['csv', 'json', 'html']:
        response = client.post('/api/exportacoes', json={'formato':formato,'salvar':False})
        assert response.status_code == 200, (formato, response.status_code)
    from database.db import SessionLocal
    from database.models import Fonte, ExecucaoMonitoramento
    from services.scheduler_service import executar_fluxo_monitoramento
    with SessionLocal() as session:
        session.query(Fonte).update({Fonte.ativo: False})
        session.commit()
    result = executar_fluxo_monitoramento(tipo_execucao='manual', limite_extracao=1, limite_validacao=1)
    assert result['status'] == 'concluida', result['status']
    with SessionLocal() as session:
        assert session.query(ExecucaoMonitoramento).filter_by(tipo_execucao='manual', status='concluida').count() == 1
'''
    result = subprocess.run([sys.executable, '-c', code], env=environment,
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
