from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import html
import json
import logging
from pathlib import Path
import threading
import time

import streamlit as st

from config.scheduler_config import (
    DEFAULT_SCHEDULER_TIMES,
    PROJECT_ROOT,
    atualizar_scheduler_env,
    obter_log_config,
    obter_scheduler_enabled,
    obter_scheduler_horarios,
    obter_scheduler_max_extractions_per_run,
    obter_scheduler_max_validations_per_run,
    obter_scheduler_run_on_start,
)
from database.repositories import (
    listar_execucoes_monitoramento,
    obter_execucao_monitoramento_por_id,
)
from services.scheduler_service import (
    executar_fluxo_monitoramento,
    iniciar_scheduler_background,
)
from services.timezone_service import formatar_data_execucao_local
from services.logging_service import configurar_logging
from ui.helpers import exibir_mensagem_erro, obter_sessao


_SCHEDULER_BACKGROUND = None
_SCHEDULER_SIGNATURE = None


class _BufferLogExecucao(logging.Handler):
    """Handler temporario para exibir logs da execucao manual em tempo real."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self._linhas: list[str] = []
        self._lock = threading.Lock()
        self.setFormatter(
            logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )

    def emit(self, record: logging.LogRecord) -> None:
        try:
            linha = self.format(record)
        except Exception:
            linha = record.getMessage()
        with self._lock:
            self._linhas.append(linha)

    def linhas(self) -> list[str]:
        with self._lock:
            return list(self._linhas)


def _adicionar_handler_log_temporario() -> _BufferLogExecucao:
    logger = configurar_logging()
    handler = _BufferLogExecucao()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    return handler


def _remover_handler_log_temporario(handler: logging.Handler) -> None:
    logger = logging.getLogger("monitor_noticias")
    logger.removeHandler(handler)
    handler.close()


def _forcar_flush_logs() -> None:
    logger = logging.getLogger("monitor_noticias")
    for handler in logger.handlers:
        try:
            handler.flush()
        except Exception:
            pass


def _texto_log_execucao(handler_memoria: _BufferLogExecucao, inicio_log: int) -> str:
    linhas_memoria = handler_memoria.linhas()
    if linhas_memoria:
        return "\n".join(reversed(linhas_memoria[-220:]))

    linhas_arquivo = _linhas_log_desde(inicio_log)
    return "\n".join(reversed(linhas_arquivo[-220:]))


def _renderizar_caixa_log(placeholder, texto_log: str) -> None:
    texto = texto_log or "Aguardando primeiras linhas de log..."
    conteudo = html.escape(texto)
    placeholder.markdown(
        f"""
        <div style="
            max-height: 360px;
            overflow-y: auto;
            white-space: pre-wrap;
            word-break: break-word;
            font-family: Consolas, 'Courier New', monospace;
            font-size: 0.85rem;
            line-height: 1.35;
            background: #0f172a;
            color: #e5e7eb;
            border: 1px solid #334155;
            border-radius: 6px;
            padding: 10px 12px;
        ">{conteudo}</div>
        """,
        unsafe_allow_html=True,
    )


def _obter_caminho_log() -> Path:
    config = obter_log_config()
    log_dir = Path(config["log_dir"])
    if not log_dir.is_absolute():
        log_dir = PROJECT_ROOT / log_dir
    return log_dir / config["log_file"]


def _carregar_json(valor: str | None):
    if not valor:
        return {}
    try:
        return json.loads(valor)
    except json.JSONDecodeError:
        return valor


def _assinatura_scheduler() -> tuple[tuple[str, ...], int, int, bool]:
    return (
        tuple(obter_scheduler_horarios()),
        obter_scheduler_max_extractions_per_run(),
        obter_scheduler_max_validations_per_run(),
        obter_scheduler_run_on_start(),
    )


def _sincronizar_scheduler_background():
    """Mantem o agendador ativo no processo do Streamlit quando habilitado."""
    global _SCHEDULER_BACKGROUND, _SCHEDULER_SIGNATURE

    if not obter_scheduler_enabled():
        if _SCHEDULER_BACKGROUND and _SCHEDULER_BACKGROUND.running:
            _SCHEDULER_BACKGROUND.shutdown(wait=False)
        _SCHEDULER_BACKGROUND = None
        _SCHEDULER_SIGNATURE = None
        return None

    assinatura = _assinatura_scheduler()
    if (
        _SCHEDULER_BACKGROUND
        and _SCHEDULER_BACKGROUND.running
        and _SCHEDULER_SIGNATURE == assinatura
    ):
        return _SCHEDULER_BACKGROUND

    if _SCHEDULER_BACKGROUND and _SCHEDULER_BACKGROUND.running:
        _SCHEDULER_BACKGROUND.shutdown(wait=False)

    _SCHEDULER_BACKGROUND = iniciar_scheduler_background()
    _SCHEDULER_SIGNATURE = assinatura
    return _SCHEDULER_BACKGROUND


def sincronizar_scheduler_background_streamlit():
    """Entrada publica para o app Streamlit ativar o agendador quando habilitado."""
    return _sincronizar_scheduler_background()


def _linhas_log_desde(indice_inicial: int) -> list[str]:
    caminho_log = _obter_caminho_log()
    if not caminho_log.exists():
        return []
    try:
        linhas = caminho_log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return linhas[indice_inicial:]


def _quantidade_linhas_log() -> int:
    caminho_log = _obter_caminho_log()
    if not caminho_log.exists():
        return 0
    try:
        return len(caminho_log.read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        return 0


def _tabela_execucoes(execucoes: list):
    linhas = [
        {
            "id": execucao.id,
            "tipo_execucao": execucao.tipo_execucao,
            "status": execucao.status,
            "data_inicio": formatar_data_execucao_local(execucao.data_inicio),
            "data_fim": formatar_data_execucao_local(execucao.data_fim),
            "duracao": execucao.duracao_segundos or 0,
            "links_novos": execucao.links_novos,
            "textos_extraidos": execucao.textos_extraidos,
            "noticias_relevantes": execucao.noticias_relevantes,
            "noticias_irrelevantes": execucao.noticias_irrelevantes,
            "erros": len(_carregar_json(execucao.erros) or []),
        }
        for execucao in execucoes
    ]
    st.dataframe(linhas, width="stretch", hide_index=True)


def _renderizar_configuracao():
    st.subheader("Configuracao do agendador")
    caminho_log = _obter_caminho_log()
    horarios_atuais = set(obter_scheduler_horarios())

    with st.form("form_configuracao_agendador"):
        col1, col2 = st.columns(2)
        with col1:
            scheduler_enabled = st.checkbox(
                "Scheduler habilitado",
                value=obter_scheduler_enabled(),
                help="Salva SCHEDULER_ENABLED no arquivo .env.",
            )
            scheduler_run_on_start = st.checkbox(
                "Run on start",
                value=obter_scheduler_run_on_start(),
                help="Executa uma rodada ao iniciar o agendador, se habilitado.",
            )
        with col2:
            limite_extracao_config = st.number_input(
                "Limite de extracao",
                min_value=1,
                max_value=1000,
                value=obter_scheduler_max_extractions_per_run(),
                step=10,
                help="Quantidade maxima de textos extraidos em cada execucao agendada.",
            )
            limite_validacao_config = st.number_input(
                "Limite de validacao",
                min_value=1,
                max_value=1000,
                value=obter_scheduler_max_validations_per_run(),
                step=10,
                help="Quantidade maxima de textos validados em cada execucao agendada.",
            )

        st.markdown("**Horarios das execucoes completas**")
        st.caption("Selecione os horarios diarios no fuso America/Sao_Paulo.")
        colunas_horarios = st.columns(3)
        horarios_selecionados = []
        for indice, horario in enumerate(DEFAULT_SCHEDULER_TIMES):
            with colunas_horarios[indice % 3]:
                if st.checkbox(
                    horario,
                    value=horario in horarios_atuais,
                    key=f"scheduler_horario_{horario.replace(':', '')}",
                ):
                    horarios_selecionados.append(horario)

        st.text_input("Arquivo de log", value=str(caminho_log), disabled=True)

        if st.form_submit_button("Salvar configuracao do agendador"):
            if not horarios_selecionados:
                st.error("Selecione pelo menos um horario para o agendador.")
            else:
                atualizar_scheduler_env(
                    scheduler_enabled=scheduler_enabled,
                    scheduler_run_on_start=scheduler_run_on_start,
                    scheduler_horarios=horarios_selecionados,
                    scheduler_max_extractions_per_run=int(limite_extracao_config),
                    scheduler_max_validations_per_run=int(limite_validacao_config),
                )
                st.success("Configuracao salva e aplicada ao agendador.")
                st.rerun()


def _renderizar_execucao_manual():
    st.subheader("Execucao manual")
    st.info(
        "A execucao manual considera somente cadastros ativos: fontes ativas na "
        "coleta e URLs de fontes ativas na extracao/validacao. A relevancia usa "
        "apenas municipios, temas e palavras-chave ativos."
    )
    col1, col2 = st.columns(2)
    with col1:
        limite_extracao = st.number_input(
            "Limite de extracao",
            min_value=1,
            max_value=1000,
            value=obter_scheduler_max_extractions_per_run(),
        )
    with col2:
        limite_validacao = st.number_input(
            "Limite de validacao",
            min_value=1,
            max_value=1000,
            value=obter_scheduler_max_validations_per_run(),
        )

    executar = st.button("Executar fluxo agora", type="primary")
    st.caption("Log em tempo real desta execucao")
    placeholder_log = st.empty()

    if executar:
        inicio_log = _quantidade_linhas_log()
        handler_log = _adicionar_handler_log_temporario()
        resumo = {}
        try:
            with st.spinner("Executando coleta, extracao e validacao..."):
                with ThreadPoolExecutor(max_workers=1) as executor:
                    futuro = executor.submit(
                        executar_fluxo_monitoramento,
                        "manual",
                        int(limite_extracao),
                        int(limite_validacao),
                    )
                    while not futuro.done():
                        _forcar_flush_logs()
                        texto_log = _texto_log_execucao(handler_log, inicio_log)
                        _renderizar_caixa_log(placeholder_log, texto_log)
                        time.sleep(1)
                    resumo = futuro.result()
        finally:
            _forcar_flush_logs()
            texto_log_final = _texto_log_execucao(handler_log, inicio_log)
            _remover_handler_log_temporario(handler_log)

        _renderizar_caixa_log(
            placeholder_log,
            texto_log_final or "Nenhuma linha de log gerada nesta execucao.",
        )
        if resumo.get("status") == "concluida":
            st.success("Fluxo concluido.")
        elif resumo.get("status") == "concluida_com_erros":
            st.warning("Fluxo concluido com erros.")
        else:
            st.error("Fluxo finalizado com erro.")
        st.json(resumo, expanded=False)


def _renderizar_historico():
    st.subheader("Historico de execucoes")
    limite = st.number_input(
        "Limite do historico",
        min_value=1,
        max_value=500,
        value=50,
        key="scheduler_limite_historico",
    )
    with obter_sessao() as session:
        execucoes = listar_execucoes_monitoramento(session, limite=int(limite))
        if not execucoes:
            st.info("Nenhuma execucao registrada.")
            return
        _tabela_execucoes(execucoes)


def _renderizar_detalhe_execucao():
    st.subheader("Detalhar execucao")
    with obter_sessao() as session:
        ultima_execucao = listar_execucoes_monitoramento(session, limite=1)
        ultimo_id = ultima_execucao[0].id if ultima_execucao else 1

    if st.session_state.get("scheduler_ultimo_id_default") != ultimo_id:
        st.session_state["scheduler_execucao_id"] = int(ultimo_id)
        st.session_state["scheduler_ultimo_id_default"] = int(ultimo_id)

    execucao_id = st.number_input(
        "ID da execucao",
        min_value=1,
        step=1,
        key="scheduler_execucao_id",
    )
    carregar = st.button("Carregar execucao")
    if not carregar and not ultima_execucao:
        return

    with obter_sessao() as session:
        execucao = obter_execucao_monitoramento_por_id(session, int(execucao_id))
        if not execucao:
            st.warning("Execucao nao encontrada.")
            return

        st.write(f"Tipo: {execucao.tipo_execucao}")
        st.write(f"Status: {execucao.status}")
        st.write(f"Inicio: {formatar_data_execucao_local(execucao.data_inicio)}")
        st.write(f"Fim: {formatar_data_execucao_local(execucao.data_fim)}")
        st.write(f"Duracao: {execucao.duracao_segundos or 0}s")
        st.write(f"Links novos: {execucao.links_novos}")
        st.write(f"Textos extraidos: {execucao.textos_extraidos}")
        st.write(f"Noticias relevantes: {execucao.noticias_relevantes}")
        st.write(f"Noticias irrelevantes: {execucao.noticias_irrelevantes}")

        st.caption("Erros")
        st.json(_carregar_json(execucao.erros), expanded=False)
        st.caption("Resumo completo")
        st.json(_carregar_json(execucao.resumo_json), expanded=False)


def _renderizar_logs_recentes():
    st.subheader("Logs recentes")
    caminho_log = _obter_caminho_log()
    if not caminho_log.exists():
        st.info("Arquivo de log ainda nao existe.")
        return

    try:
        linhas = caminho_log.read_text(encoding="utf-8", errors="replace").splitlines()
        ultimas_linhas = "\n".join(linhas[-100:])
        st.text_area("Ultimas 100 linhas", value=ultimas_linhas, height=320)
    except OSError as exc:
        exibir_mensagem_erro(exc)


def renderizar_pagina_agendamento():
    st.title("Agendamento e logs")
    try:
        scheduler = _sincronizar_scheduler_background()
        if obter_scheduler_enabled():
            if scheduler and scheduler.running:
                st.success("Agendador em background ativo neste processo do Streamlit.")
            else:
                st.warning("Scheduler habilitado, mas o agendador ainda nao esta ativo.")
        else:
            st.info("Scheduler desabilitado no .env.")

        _renderizar_configuracao()
        st.divider()
        _renderizar_execucao_manual()
        st.divider()
        _renderizar_historico()
        st.divider()
        _renderizar_detalhe_execucao()
        st.divider()
        _renderizar_logs_recentes()
    except Exception as exc:
        exibir_mensagem_erro(exc)
