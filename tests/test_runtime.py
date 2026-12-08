from __future__ import annotations

import importlib
import logging
import os
import sys
import threading
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def restaurar_variaveis_de_ambiente(monkeypatch):
    """Impede que configuracoes exercitadas pelos testes vazem para o processo."""
    ambiente_original = os.environ.copy()
    monkeypatch.delenv("MONITOR_ENV_FILE", raising=False)
    yield
    os.environ.clear()
    os.environ.update(ambiente_original)


def _importar_sem_carregar_dotenv(nome: str, monkeypatch: pytest.MonkeyPatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *_args, **_kwargs: False)
    return importlib.import_module(nome)


def test_web_server_usa_defaults_e_target_correto(monkeypatch):
    web_server = _importar_sem_carregar_dotenv("web_server", monkeypatch)
    monkeypatch.delenv("WEB_HOST", raising=False)
    monkeypatch.delenv("WEB_PORT", raising=False)

    chamadas: list[tuple[tuple, dict]] = []
    monkeypatch.setattr(
        web_server.uvicorn,
        "run",
        lambda *args, **kwargs: chamadas.append((args, kwargs)),
    )

    web_server.main()

    assert web_server._obter_porta() == 8600
    assert chamadas == [
        (("web.app:app",), {"host": "127.0.0.1", "port": 8600})
    ]


def test_web_server_aceita_host_e_porta_do_ambiente(monkeypatch):
    web_server = _importar_sem_carregar_dotenv("web_server", monkeypatch)
    monkeypatch.setenv("WEB_HOST", "0.0.0.0")
    monkeypatch.setenv("WEB_PORT", "9123")

    parametros: dict = {}

    def uvicorn_run(_app, **kwargs):
        parametros.update(kwargs)

    monkeypatch.setattr(web_server.uvicorn, "run", uvicorn_run)
    web_server.main()

    assert web_server._obter_porta() == 9123
    assert parametros == {"host": "0.0.0.0", "port": 9123}


@pytest.mark.parametrize("valor", ["invalida", "0", "65536", ""])
def test_web_server_rejeita_porta_invalida(monkeypatch, valor):
    web_server = _importar_sem_carregar_dotenv("web_server", monkeypatch)
    monkeypatch.setenv("WEB_PORT", valor)

    with pytest.raises(ValueError, match="WEB_PORT"):
        web_server._obter_porta()


@pytest.mark.parametrize(
    ("scheduler_habilitado", "servicos_esperados"),
    [(False, ["web"]), (True, ["web", "agendador"])],
)
def test_supervisor_usa_nome_web_e_agendador_separado(
    monkeypatch,
    scheduler_habilitado,
    servicos_esperados,
):
    supervisor_service = importlib.import_module("services.supervisor_service")
    config_agendador = (
        scheduler_habilitado,
        ("08:00",),
        "10",
        "20",
        "false",
    )
    monkeypatch.setattr(
        supervisor_service,
        "_config_agendador",
        lambda: config_agendador,
    )

    supervisor = object.__new__(supervisor_service.ServiceSupervisor)
    servicos_iniciados: list[str] = []
    supervisor._iniciar_servico = servicos_iniciados.append
    supervisor._gravar_status = lambda: None
    supervisor.config_agendador = config_agendador
    supervisor.falhas_saude = 99

    supervisor.iniciar_servicos()

    assert servicos_iniciados == servicos_esperados
    assert supervisor.falhas_saude == 0


def test_supervisor_comando_web_e_health_sao_os_novos(monkeypatch):
    supervisor_service = importlib.import_module("services.supervisor_service")
    supervisor = object.__new__(supervisor_service.ServiceSupervisor)

    assert supervisor._comando_servico("web") == [
        sys.executable,
        "-u",
        "web_server.py",
    ]
    with pytest.raises(ValueError, match="Servico desconhecido"):
        supervisor._comando_servico("pagina_desconhecida")

    urls_verificadas: list[str] = []
    monkeypatch.setattr(supervisor_service, "_config_web_port", lambda: 9123)
    monkeypatch.setattr(
        supervisor_service,
        "_saudavel",
        lambda url: urls_verificadas.append(url) or True,
    )

    assert supervisor._verificar_saude() is True
    assert urls_verificadas == ["http://127.0.0.1:9123/api/health"]


def test_lock_interprocesso_impede_segunda_aquisicao_e_pode_ser_reusado(
    monkeypatch,
    tmp_path,
):
    scheduler_service = _importar_sem_carregar_dotenv(
        "services.scheduler_service",
        monkeypatch,
    )
    lock_path = tmp_path / "logs" / "monitoramento.lock"
    monkeypatch.setattr(scheduler_service, "EXECUTION_LOCK_PATH", lock_path)

    primeiro = scheduler_service._tentar_adquirir_lock_execucao()
    assert primeiro is not None
    try:
        segundo = scheduler_service._tentar_adquirir_lock_execucao()
        if segundo is not None:
            scheduler_service._liberar_lock_execucao(segundo)
        assert segundo is None
    finally:
        scheduler_service._liberar_lock_execucao(primeiro)

    terceiro = scheduler_service._tentar_adquirir_lock_execucao()
    assert terceiro is not None
    scheduler_service._liberar_lock_execucao(terceiro)
    assert lock_path.exists()


def test_config_scheduler_atualiza_atomicamente_e_preserva_linhas(
    monkeypatch,
    tmp_path,
):
    scheduler_config = _importar_sem_carregar_dotenv(
        "config.scheduler_config",
        monkeypatch,
    )
    monkeypatch.setattr(scheduler_config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        scheduler_config,
        "load_dotenv",
        lambda *_args, **_kwargs: False,
    )

    env_path = tmp_path / ".env"
    env_path.write_text(
        "# comentario preservado\n"
        "CHAVE_NAO_RELACIONADA=valor original\n"
        "VALOR_COM_IGUAL=a=b=c\n"
        "SCHEDULER_ENABLED=false\n"
        "\n",
        encoding="utf-8",
    )

    scheduler_config._atualizar_env(
        {
            "SCHEDULER_ENABLED": "true",
            "CHAVE_FICTICIA_TESTE": "novo valor",
        }
    )

    conteudo = env_path.read_text(encoding="utf-8")
    assert "# comentario preservado\n" in conteudo
    assert "CHAVE_NAO_RELACIONADA=valor original\n" in conteudo
    assert "VALOR_COM_IGUAL=a=b=c\n" in conteudo
    assert conteudo.count("SCHEDULER_ENABLED=true\n") == 1
    assert "SCHEDULER_ENABLED=false" not in conteudo
    assert conteudo.endswith("CHAVE_FICTICIA_TESTE=novo valor\n")
    assert not (tmp_path / ".env.tmp").exists()
    assert os.environ["SCHEDULER_ENABLED"] == "true"
    assert os.environ["CHAVE_FICTICIA_TESTE"] == "novo valor"


def test_config_operacional_usa_uma_reescrita_e_preserva_env(monkeypatch, tmp_path):
    scheduler_config = _importar_sem_carregar_dotenv(
        "config.scheduler_config",
        monkeypatch,
    )
    monkeypatch.setattr(scheduler_config, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(scheduler_config, "load_dotenv", lambda *_args, **_kwargs: False)

    env_path = tmp_path / ".env"
    env_path.write_text(
        "# manter comentario\n"
        "CHAVE_NAO_RELACIONADA=preservada\n"
        "SCHEDULER_ENABLED=false\n"
        "SERVICES_RESTART_ENABLED=true\n",
        encoding="utf-8",
    )
    atualizar_original = scheduler_config._atualizar_env
    chamadas: list[dict[str, str]] = []

    def registrar_reescrita(valores):
        chamadas.append(dict(valores))
        atualizar_original(valores)

    monkeypatch.setattr(scheduler_config, "_atualizar_env", registrar_reescrita)
    scheduler_config.atualizar_scheduler_e_reinicio_env(
        scheduler_enabled=True,
        scheduler_run_on_start=False,
        scheduler_horarios=["18:30", "07:00"],
        scheduler_max_extractions_per_run=12,
        scheduler_max_validations_per_run=34,
        reinicio_servicos_habilitado=False,
    )

    assert len(chamadas) == 1
    assert chamadas[0]["SERVICES_RESTART_ENABLED"] == "false"
    conteudo = env_path.read_text(encoding="utf-8")
    assert "# manter comentario\n" in conteudo
    assert "CHAVE_NAO_RELACIONADA=preservada\n" in conteudo
    assert "SCHEDULER_ENABLED=true\n" in conteudo
    assert "SCHEDULER_TIMES=07:00,18:30\n" in conteudo
    assert "SCHEDULER_MAX_EXTRACTIONS_PER_RUN=12\n" in conteudo
    assert "SCHEDULER_MAX_VALIDATIONS_PER_RUN=34\n" in conteudo
    assert "SERVICES_RESTART_ENABLED=false\n" in conteudo
    assert not (tmp_path / ".env.tmp").exists()


def test_logs_de_job_usam_cursor_absoluto_apos_mais_de_2000_linhas():
    runtime = importlib.import_module("services.web_runtime_service")
    job = {
        "id": "a" * 32,
        "status": "executando",
        "logs": [],
        "log_inicio": 0,
        "log_proximo": 0,
        "log_lock": threading.Lock(),
    }
    handler = runtime._JobLogHandler(job)
    total_emitido = runtime.MAX_JOB_LOGS + 5
    for indice in range(total_emitido):
        handler.emit(logging.LogRecord(
            "teste", logging.INFO, __file__, 1,
            f"linha-{indice}", (), None,
        ))

    manager = runtime.ManualJobManager()
    try:
        manager._jobs[job["id"]] = job
        desde_inicio = manager.logs(job["id"], 0)
        assert desde_inicio["desde"] == 5
        assert desde_inicio["proximo"] == total_emitido
        assert len(desde_inicio["linhas"]) == runtime.MAX_JOB_LOGS
        assert desde_inicio["linhas"][0].endswith("linha-5")
        assert desde_inicio["linhas"][-1].endswith(f"linha-{total_emitido - 1}")

        somente_nova = manager.logs(job["id"], total_emitido - 1)
        assert somente_nova["desde"] == total_emitido - 1
        assert somente_nova["proximo"] == total_emitido
        assert somente_nova["linhas"][0].endswith(f"linha-{total_emitido - 1}")
    finally:
        handler.close()
        manager.encerrar()


def test_retencao_de_jobs_limita_concluidos_sem_remover_ativo():
    runtime = importlib.import_module("services.web_runtime_service")
    manager = runtime.ManualJobManager()
    try:
        total_concluidos = runtime.MAX_COMPLETED_JOBS + 5
        for indice in range(total_concluidos):
            manager._jobs[f"concluido-{indice}"] = {"status": "concluida"}
        manager._jobs["ativo"] = {"status": "executando"}
        manager._active_job_id = "ativo"

        with manager._lock:
            manager._remover_jobs_concluidos_excedentes()

        assert "ativo" in manager._jobs
        concluidos_retidos = [
            chave for chave in manager._jobs if chave.startswith("concluido-")
        ]
        assert len(concluidos_retidos) == runtime.MAX_COMPLETED_JOBS
        assert concluidos_retidos[0] == "concluido-5"
        assert concluidos_retidos[-1] == f"concluido-{total_concluidos - 1}"
    finally:
        manager.encerrar()
