from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_api_web_em_banco_sqlite_isolado(tmp_path):
    """Exercita a API em outro processo para nunca importar o banco principal."""
    banco_teste = tmp_path / "web_api.sqlite3"
    ambiente = os.environ.copy()
    ambiente.update(
        {
            "DATABASE_URL": f"sqlite:///{banco_teste.as_posix()}",
            "AUTH_ENABLED": "false",
            "WEB_MAX_REQUEST_BODY_BYTES": "512",
            "PYTHONPATH": str(PROJECT_ROOT),
        }
    )
    codigo = r'''
from fastapi.testclient import TestClient
import os
import threading
import time

from database.db import SessionLocal
from database.models import Fonte, Noticia
from services import web_runtime_service
from services.auth_service import criar_token_sessao, gerar_hash_senha
from web.app import create_app


with TestClient(create_app()) as client:
    with SessionLocal() as session:
        fonte = session.query(Fonte).order_by(Fonte.id).first()
        assert fonte is not None
        noticia = Noticia(
            fonte_id=fonte.id,
            url="https://example.test/noticia-original",
            titulo="Noticia de teste da API",
            subtitulo="Subtitulo inicial",
            texto="Conteudo usado apenas no banco temporario.",
            texto_resumo="Resumo de teste",
            tipo_fonte=fonte.tipo_fonte,
            score_relevancia=10,
            revisada=True,
            slug="noticia-de-teste-da-api",
        )
        session.add(noticia)
        session.commit()
        noticia_id = noticia.id

    resposta = client.get("/")
    assert resposta.status_code == 200
    assert "text/html" in resposta.headers["content-type"]
    assert client.get("/static/js/api.js").status_code == 200

    saude = client.get("/api/health")
    assert saude.status_code == 200
    assert saude.json()["data"]["database"] == "ok"
    assert client.get("/api/dashboard").status_code == 200

    corpo_excessivo = client.post(
        "/api/auth/login",
        json={"usuario": "teste", "senha": "x" * 600},
    )
    assert corpo_excessivo.status_code == 413
    assert corpo_excessivo.json()["error"]["code"] == "payload_too_large"
    formulario_excessivo = client.post(
        "/login",
        data={"usuario": "teste", "senha": "x" * 600},
        follow_redirects=False,
    )
    assert formulario_excessivo.status_code == 413

    fonte_criada = client.post(
        "/api/fontes",
        json={
            "nome": "Fonte temporaria da API",
            "tipo_fonte": "jornalistica",
            "base_url": "https://fonte-api.example.test/inicio/",
            "orgao": None,
            "prioridade": "normal",
            "confiabilidade_fonte": "media",
            "ativo": True,
        },
    )
    assert fonte_criada.status_code == 201
    fonte_id = fonte_criada.json()["data"]["id"]
    fonte_editada = client.put(
        f"/api/fontes/{fonte_id}",
        json={
            "nome": "Fonte temporaria editada",
            "tipo_fonte": "oficial",
            "base_url": "https://fonte-api.example.test/editada",
            "orgao": "Orgao temporario",
            "prioridade": "alta",
            "confiabilidade_fonte": "alta",
        },
    )
    assert fonte_editada.status_code == 200
    assert fonte_editada.json()["data"]["tipo_fonte"] == "oficial"
    assert client.patch(
        f"/api/fontes/{fonte_id}/status", json={"ativo": False}
    ).json()["data"]["ativo"] is False

    municipio_criado = client.post(
        "/api/municipios",
        json={
            "nome": "Municipio Temporario API",
            "estado": "PR",
            "ativo": True,
            "observacao": "Criado no banco isolado",
        },
    )
    assert municipio_criado.status_code == 201
    municipio_id = municipio_criado.json()["data"]["id"]
    assert client.patch(
        f"/api/municipios/{municipio_id}/status", json={"ativo": False}
    ).json()["data"]["ativo"] is False
    municipio_editado = client.put(
        f"/api/municipios/{municipio_id}",
        json={
            "nome": "Municipio Temporario Editado",
            "estado": "SC",
            "ativo": False,
            "observacao": None,
        },
    )
    assert municipio_editado.status_code == 200
    assert municipio_editado.json()["data"]["ativo"] is False

    tema_criado = client.post(
        "/api/temas",
        json={
            "nome": "Tema Temporario API",
            "descricao": "Somente teste isolado",
            "ativo": True,
        },
    )
    assert tema_criado.status_code == 201
    tema_id = tema_criado.json()["data"]["id"]
    palavra_criada = client.post(
        "/api/palavras-chave",
        json={
            "tema_id": tema_id,
            "termo": "termo temporario api",
            "peso": 3,
            "ativo": True,
            "observacao": None,
        },
    )
    assert palavra_criada.status_code == 201
    palavra_id = palavra_criada.json()["data"]["id"]
    palavra_editada = client.put(
        f"/api/palavras-chave/{palavra_id}",
        json={
            "tema_id": tema_id,
            "termo": "termo temporario editado",
            "peso": 5,
            "ativo": False,
            "observacao": "editada",
        },
    )
    assert palavra_editada.status_code == 200
    assert palavra_editada.json()["data"]["peso"] == 5
    assert client.delete(f"/api/palavras-chave/{palavra_id}").status_code == 200
    assert client.delete(f"/api/temas/{tema_id}").status_code == 200

    consulta = client.get(
        "/api/noticias",
        params={"somente_nao_revisadas": "false", "limite": 20},
    )
    assert consulta.status_code == 200
    assert any(item["id"] == noticia_id for item in consulta.json()["data"]["items"])

    detalhe = client.get(f"/api/noticias/{noticia_id}")
    assert detalhe.status_code == 200
    assert detalhe.json()["data"]["id"] == noticia_id
    revisao = client.patch(
        f"/api/noticias/{noticia_id}/revisao",
        json={"revisada": True, "observacao": "Revisada no teste isolado"},
    )
    assert revisao.status_code == 200
    assert revisao.json()["data"]["revisada"] is True

    url_insegura = client.patch(
        f"/api/noticias/{noticia_id}",
        json={"url": "javascript:alert(1)"},
    )
    assert url_insegura.status_code == 400
    assert url_insegura.json()["ok"] is False

    atualizada = client.patch(
        f"/api/noticias/{noticia_id}",
        json={"url": "https://example.test/noticia-atualizada"},
    )
    assert atualizada.status_code == 200
    assert atualizada.json()["data"]["url"].startswith("https://")

    exportacao = client.post(
        "/api/exportacoes",
        json={"formato": "csv", "filtros": {"limite": 20}, "salvar": False},
    )
    assert exportacao.status_code == 200
    assert "attachment" in exportacao.headers["content-disposition"]
    assert b"Noticia de teste da API" in exportacao.content

    revisadas = client.get("/api/noticias-revisadas")
    assert revisadas.status_code == 200
    assert revisadas.json()["admin"] is True
    assert any(item["id"] == noticia_id for item in revisadas.json()["noticias"])

    redirecionamento = client.get(
        f"/noticias-revisadas/{noticia_id}", follow_redirects=False
    )
    assert redirecionamento.status_code == 308
    assert redirecionamento.headers["location"].endswith("noticia-de-teste-da-api")

    horario_invalido = client.put(
        "/api/agendador/configuracao",
        json={
            "scheduler_enabled": True,
            "scheduler_run_on_start": False,
            "scheduler_horarios": ["25:99"],
            "scheduler_max_extractions_per_run": 10,
            "scheduler_max_validations_per_run": 10,
            "reinicio_servicos_habilitado": True,
        },
    )
    assert horario_invalido.status_code == 422

    origem_cruzada = client.post(
        "/api/fontes",
        headers={"origin": "https://origem-invalida.test"},
        json={
            "nome": "Fonte bloqueada",
            "tipo_fonte": "jornalistica",
            "base_url": "https://example.test",
        },
    )
    assert origem_cruzada.status_code == 403
    os.environ["WEB_ALLOWED_ORIGINS"] = "https://origem-permitida.test"
    origem_permitida = client.post(
        "/api/fontes",
        headers={
            "origin": "https://origem-permitida.test",
            "sec-fetch-site": "cross-site",
        },
        json={
            "nome": "Fonte de origem permitida",
            "tipo_fonte": "jornalistica",
            "base_url": "https://permitida.example.test",
        },
    )
    assert origem_permitida.status_code == 201
    os.environ.pop("WEB_ALLOWED_ORIGINS")
    fonte_url_invalida = client.post(
        "/api/fontes",
        json={
            "nome": "Fonte com URL invalida",
            "tipo_fonte": "jornalistica",
            "base_url": "ftp://example.test",
        },
    )
    assert fonte_url_invalida.status_code == 400

    fluxo_original = web_runtime_service.executar_fluxo_monitoramento
    iniciou = threading.Event()
    liberar = threading.Event()
    def fluxo_stub(**kwargs):
        limite = kwargs["limite_extracao"]
        if limite == 3:
            iniciou.set()
            assert liberar.wait(3)
        if limite == 4:
            raise RuntimeError("falha de rede controlada")
        return {
            "status": "concluida_com_erros" if limite == 2 else "concluida",
            "erros": ["erro controlado"] if limite == 2 else [],
        }
    web_runtime_service.executar_fluxo_monitoramento = fluxo_stub
    try:
        primeiro = client.post(
            "/api/monitoramento/jobs",
            json={"limite_extracao": 3, "limite_validacao": 3},
        )
        assert primeiro.status_code == 202
        assert iniciou.wait(2)
        conflito = client.post(
            "/api/monitoramento/jobs",
            json={"limite_extracao": 3, "limite_validacao": 3},
        )
        assert conflito.status_code == 409
        liberar.set()
        primeiro_id = primeiro.json()["data"]["id"]
        for _ in range(100):
            job = client.get(f"/api/monitoramento/jobs/{primeiro_id}").json()["data"]
            if job["status"] not in {"na_fila", "executando"}:
                break
            time.sleep(0.01)
        assert job["status"] == "concluida"

        com_erros = client.post(
            "/api/monitoramento/jobs",
            json={"limite_extracao": 2, "limite_validacao": 2},
        )
        assert com_erros.status_code == 202
        com_erros_id = com_erros.json()["data"]["id"]
        for _ in range(100):
            job_erros = client.get(
                f"/api/monitoramento/jobs/{com_erros_id}"
            ).json()["data"]
            if job_erros["status"] not in {"na_fila", "executando"}:
                break
            time.sleep(0.01)
        assert job_erros["status"] == "concluida_com_erros"

        falha_rede = client.post(
            "/api/monitoramento/jobs",
            json={"limite_extracao": 4, "limite_validacao": 4},
        )
        assert falha_rede.status_code == 202
        falha_rede_id = falha_rede.json()["data"]["id"]
        for _ in range(100):
            job_falhou = client.get(
                f"/api/monitoramento/jobs/{falha_rede_id}"
            ).json()["data"]
            if job_falhou["status"] not in {"na_fila", "executando"}:
                break
            time.sleep(0.01)
        assert job_falhou["status"] == "erro"
        assert "falha de rede controlada" in job_falhou["erro"]
    finally:
        liberar.set()
        web_runtime_service.executar_fluxo_monitoramento = fluxo_original

    senha_hash = gerar_hash_senha("senha-api", iterations=1000)
    os.environ.update(
        {
            "AUTH_ENABLED": "true",
            "AUTH_SESSION_SECRET": "segredo-temporario-exclusivo-dos-testes",
            "AUTH_USERNAME": "",
            "AUTH_PASSWORD_HASH": "",
            "AUTH_USERS": (
                f"admin|{senha_hash}|streamlit,dynamic;"
                f"visitante|{senha_hash}|dynamic"
            ),
        }
    )

    login_dynamic = client.post(
        "/api/auth/login",
        json={"usuario": "admin", "senha": "senha-api", "ambiente": "dynamic"},
    )
    assert login_dynamic.status_code == 200
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/noticias-revisadas").json()["admin"] is True

    client.cookies.clear()
    token_handoff = criar_token_sessao("admin", ambiente="dynamic")
    os.environ["AUTH_COOKIE_SECURE"] = "true"
    handoff = client.get(
        "/noticias-revisadas",
        params={"auth_token": token_handoff},
        follow_redirects=False,
    )
    assert handoff.status_code == 303
    assert handoff.headers["location"] == "/noticias-revisadas"
    assert "secure" in handoff.headers["set-cookie"].lower()
    os.environ["AUTH_COOKIE_SECURE"] = "false"
    client.cookies.clear()
    handoff = client.get(
        "/noticias-revisadas",
        params={"auth_token": token_handoff},
        follow_redirects=False,
    )
    assert "secure" not in handoff.headers["set-cookie"].lower()
    assert client.get("/api/noticias-revisadas").json()["admin"] is True

    client.cookies.clear()
    login_formulario = client.post(
        "/login",
        data={"usuario": "admin", "senha": "senha-api"},
        follow_redirects=False,
    )
    assert login_formulario.status_code == 303
    assert client.get("/api/noticias-revisadas").json()["admin"] is True

    login_visitante = client.post(
        "/api/auth/login",
        json={
            "usuario": "visitante",
            "senha": "senha-api",
            "ambiente": "dynamic",
        },
    )
    assert login_visitante.status_code == 200
    assert client.get("/api/noticias-revisadas").json()["admin"] is False
    assert client.post(
        f"/api/noticias-revisadas/{noticia_id}/irrelevante", json={}
    ).status_code == 403

    login_streamlit = client.post(
        "/api/auth/login",
        json={"usuario": "admin", "senha": "senha-api", "ambiente": "streamlit"},
    )
    assert login_streamlit.status_code == 200
    assert client.get("/api/dashboard").status_code == 200
    descartada = client.post(
        f"/api/noticias/{noticia_id}/irrelevante", json={"motivo": "Teste isolado"}
    )
    assert descartada.status_code == 200
    assert client.get(f"/api/noticias/{noticia_id}").status_code == 404
'''
    resultado = subprocess.run(
        [sys.executable, "-c", codigo],
        cwd=PROJECT_ROOT,
        env=ambiente,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert resultado.returncode == 0, (
        f"stdout:\n{resultado.stdout}\n\nstderr:\n{resultado.stderr}"
    )
    assert banco_teste.is_file()
