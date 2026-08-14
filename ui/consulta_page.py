from __future__ import annotations

from datetime import datetime, time
import streamlit as st

import database.repositories as repositorios
from database.repositories import (
    listar_fontes_ativas,
    listar_municipios,
    listar_orgaos_oficiais_disponiveis,
    listar_palavras_chave,
    listar_temas,
    listar_tipos_fonte_disponiveis,
)
from services.export_service import (
    exportar_noticias_csv,
    exportar_noticias_html,
    exportar_noticias_json,
    gerar_csv_noticias_em_memoria,
    gerar_html_noticias_em_memoria,
    gerar_json_noticias_em_memoria,
)
from services.news_service import (
    atualizar_revisao_noticia,
    calcular_estatisticas_noticias,
    consultar_noticias_avancado,
)
from ui.components import (
    exibir_cards_noticias,
    exibir_detalhe_noticia_card,
    exibir_estatisticas_consulta,
    exibir_rankings_consulta,
    exibir_tabela_resultados,
)
from ui.helpers import (
    exibir_mensagem_erro,
    json_para_lista_termos,
    obter_sessao,
    registros_data_editor,
)


FILTROS_KEYS = [
    "consulta_texto_livre",
    "consulta_fonte",
    "consulta_tipo_fonte",
    "consulta_orgao",
    "consulta_municipio",
    "consulta_tema",
    "consulta_palavra",
    "consulta_revisada",
    "consulta_usar_periodo",
    "consulta_data_inicio",
    "consulta_data_fim",
    "consulta_score_minimo",
    "consulta_limite",
]


def _limpar_filtros():
    for chave in FILTROS_KEYS:
        st.session_state.pop(chave, None)
    st.session_state["consulta_executada"] = False


def _periodo_filtro() -> tuple[datetime | None, datetime | None]:
    if not st.session_state.get("consulta_usar_periodo"):
        return None, None

    data_inicio = st.session_state.get("consulta_data_inicio")
    data_fim = st.session_state.get("consulta_data_fim")
    inicio = datetime.combine(data_inicio, time.min) if data_inicio else None
    fim = datetime.combine(data_fim, time.max) if data_fim else None
    return inicio, fim


def _valor_selectbox_atual(opcoes: list, chave: str, padrao=0) -> int:
    valor = st.session_state.get(chave)
    if valor in opcoes:
        return opcoes.index(valor)
    return padrao


def _renderizar_filtros(session):
    fontes = listar_fontes_ativas(session)
    municipios = listar_municipios(session, somente_ativos=True)
    temas = listar_temas(session, somente_ativos=True)
    palavras = listar_palavras_chave(session, somente_ativas=True)
    tipos_fonte = ["Todas"] + listar_tipos_fonte_disponiveis(session)
    orgaos = ["Todos"] + listar_orgaos_oficiais_disponiveis(session)

    st.subheader("Filtros")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.text_input("Texto livre", key="consulta_texto_livre")
        st.selectbox(
            "Fonte",
            [None] + fontes,
            key="consulta_fonte",
            format_func=lambda fonte: "Todas" if fonte is None else fonte.nome,
        )
        st.selectbox(
            "Municipio",
            [None] + municipios,
            key="consulta_municipio",
            format_func=lambda municipio: "Todos"
            if municipio is None
            else municipio.nome,
        )
    with col2:
        st.selectbox(
            "Tipo de fonte",
            tipos_fonte,
            index=_valor_selectbox_atual(tipos_fonte, "consulta_tipo_fonte"),
            key="consulta_tipo_fonte",
        )
        st.selectbox(
            "Tema",
            [None] + temas,
            key="consulta_tema",
            format_func=lambda tema: "Todos" if tema is None else tema.nome,
        )
        st.number_input(
            "Score minimo",
            min_value=0,
            max_value=1000,
            value=st.session_state.get("consulta_score_minimo", 0),
            step=1,
            key="consulta_score_minimo",
        )
    with col3:
        st.selectbox(
            "Orgao oficial",
            orgaos,
            index=_valor_selectbox_atual(orgaos, "consulta_orgao"),
            key="consulta_orgao",
        )
        st.selectbox(
            "Palavra-chave",
            [None] + palavras,
            key="consulta_palavra",
            format_func=lambda palavra: "Todas"
            if palavra is None
            else f"{palavra.termo} ({palavra.tema.nome if palavra.tema else '-'})",
        )
        st.selectbox(
            "Revisao",
            ["Todas", "Revisadas", "Nao revisadas"],
            key="consulta_revisada",
        )

    col4, col5, col6 = st.columns(3)
    with col4:
        st.checkbox("Filtrar por periodo", key="consulta_usar_periodo")
    with col5:
        if st.session_state.get("consulta_usar_periodo"):
            st.date_input("Data inicial", key="consulta_data_inicio")
    with col6:
        if st.session_state.get("consulta_usar_periodo"):
            st.date_input("Data final", key="consulta_data_fim")

    st.number_input(
        "Limite de resultados",
        min_value=1,
        max_value=5000,
        value=st.session_state.get("consulta_limite", 100),
        step=10,
        key="consulta_limite",
    )


def _consultar(session):
    fonte = st.session_state.get("consulta_fonte")
    municipio = st.session_state.get("consulta_municipio")
    tema = st.session_state.get("consulta_tema")
    palavra = st.session_state.get("consulta_palavra")
    tipo_fonte = st.session_state.get("consulta_tipo_fonte")
    orgao = st.session_state.get("consulta_orgao")
    revisao = st.session_state.get("consulta_revisada")
    data_inicio, data_fim = _periodo_filtro()

    revisada: bool | None
    if revisao == "Revisadas":
        revisada = True
    elif revisao == "Nao revisadas":
        revisada = False
    else:
        revisada = None

    return consultar_noticias_avancado(
        session,
        texto_livre=st.session_state.get("consulta_texto_livre") or None,
        fonte_id=fonte.id if fonte else None,
        tipo_fonte=None if tipo_fonte in (None, "Todas") else tipo_fonte,
        orgao_oficial=None if orgao in (None, "Todos") else orgao,
        municipio=municipio.nome if municipio else None,
        tema=tema.nome if tema else None,
        palavra_chave=palavra.termo if palavra else None,
        revisada=revisada,
        data_inicio=data_inicio,
        data_fim=data_fim,
        score_minimo=st.session_state.get("consulta_score_minimo", 0),
        limite=st.session_state.get("consulta_limite", 100),
        incluir_irrelevantes=True,
    )


def _termos_para_destaque(noticia, texto_livre: str | None) -> list[str]:
    termos: list[str] = []
    if texto_livre:
        termos.extend([parte for parte in texto_livre.split() if len(parte) >= 3])
        termos.append(texto_livre)
    termos.extend(json_para_lista_termos(noticia.municipios_encontrados))
    termos.extend(json_para_lista_termos(noticia.temas_encontrados))
    termos.extend(json_para_lista_termos(noticia.palavras_chave_encontradas))
    return list(dict.fromkeys(termos))


def _texto_celula(valor) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def _salvar_edicoes_noticias_tabela(session, noticias: list, dados_editados) -> int:
    originais = {noticia.id: noticia for noticia in noticias}
    alteracoes = 0

    for linha in registros_data_editor(dados_editados):
        noticia_id = int(linha["id"])
        noticia = originais.get(noticia_id)
        if not noticia:
            continue
        if getattr(noticia, "consulta_somente_leitura", False):
            continue

        dados = {
            "titulo": _texto_celula(linha.get("titulo")),
            "subtitulo": _texto_celula(linha.get("subtitulo")),
            "autor": _texto_celula(linha.get("autor")),
            "url": _texto_celula(linha.get("url")),
            "texto_resumo": _texto_celula(linha.get("texto_resumo")),
            "score_relevancia": int(linha.get("score") or 0),
            "revisada": bool(linha.get("revisada")),
            "observacao": _texto_celula(linha.get("observacao")),
        }

        mudou = (
            dados["titulo"] != (noticia.titulo or "")
            or dados["subtitulo"] != (noticia.subtitulo or "")
            or dados["autor"] != (noticia.autor or "")
            or dados["url"] != (noticia.url or "")
            or dados["texto_resumo"] != (noticia.texto_resumo or "")
            or dados["score_relevancia"] != int(noticia.score_relevancia or 0)
            or dados["revisada"] != bool(noticia.revisada)
            or dados["observacao"] != (noticia.observacao or "")
        )

        if mudou:
            repositorios.atualizar_noticia_basica(
                session,
                noticia_id,
                titulo=dados["titulo"],
                subtitulo=dados["subtitulo"],
                autor=dados["autor"],
                url=dados["url"],
                texto_resumo=dados["texto_resumo"],
                score_relevancia=dados["score_relevancia"],
                revisada=dados["revisada"],
                observacao=dados["observacao"],
            )
            alteracoes += 1

    return alteracoes


def _renderizar_exportacoes(noticias: list):
    st.subheader("Exportacao dos resultados")
    if not noticias:
        st.info("Nao ha resultados para exportar.")
        return

    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("Exportar CSV"):
            caminho = exportar_noticias_csv(noticias)
            st.success(f"Arquivo CSV gerado: {caminho}")
        st.download_button(
            "Baixar CSV",
            data=gerar_csv_noticias_em_memoria(noticias),
            file_name="noticias_filtradas.csv",
            mime="text/csv",
        )
    with col2:
        if st.button("Exportar JSON"):
            caminho = exportar_noticias_json(noticias)
            st.success(f"Arquivo JSON gerado: {caminho}")
        st.download_button(
            "Baixar JSON",
            data=gerar_json_noticias_em_memoria(noticias),
            file_name="noticias_filtradas.json",
            mime="application/json",
        )
    with col3:
        if st.button("Exportar HTML"):
            caminho = exportar_noticias_html(noticias)
            st.success(f"Arquivo HTML gerado: {caminho}")
        st.download_button(
            "Baixar HTML",
            data=gerar_html_noticias_em_memoria(noticias).encode("utf-8"),
            file_name="noticias_filtradas.html",
            mime="text/html",
        )


def _renderizar_detalhe_e_revisao(session, noticias: list):
    if not noticias:
        return

    st.subheader("Detalhamento e revisao")
    ids = [noticia.id for noticia in noticias]
    noticia_id = st.selectbox("Noticia selecionada", ids, key="consulta_noticia_id")
    noticia = next((item for item in noticias if item.id == noticia_id), None)
    if not noticia:
        return

    observacao = st.text_area(
        "Observacao",
        value=noticia.observacao or "",
        height=100,
        key=f"consulta_observacao_{noticia.id}",
    )
    col1, col2 = st.columns(2)
    with col1:
        if not getattr(noticia, "consulta_somente_leitura", False) and st.button(
            "Marcar como revisada"
        ):
            atualizar_revisao_noticia(session, noticia.id, True, observacao)
            st.success("Noticia marcada como revisada.")
            st.session_state["consulta_executada"] = True
    with col2:
        if not getattr(noticia, "consulta_somente_leitura", False) and st.button(
            "Atualizar observacao"
        ):
            atualizar_revisao_noticia(session, noticia.id, noticia.revisada, observacao)
            st.success("Observacao atualizada.")
            st.session_state["consulta_executada"] = True
    if getattr(noticia, "consulta_somente_leitura", False):
        st.info("Este resultado foi marcado como irrelevante e fica disponivel apenas para consulta.")

    termos = _termos_para_destaque(
        noticia,
        st.session_state.get("consulta_texto_livre") or None,
    )
    exibir_detalhe_noticia_card(noticia, termos_destacar=termos)


def renderizar_painel_consulta():
    st.title("Painel de Consulta de Noticias")

    with obter_sessao() as session:
        try:
            _renderizar_filtros(session)

            col1, col2 = st.columns(2)
            with col1:
                if st.button("Pesquisar", type="primary"):
                    st.session_state["consulta_executada"] = True
            with col2:
                if st.button("Limpar filtros"):
                    _limpar_filtros()
                    st.rerun()

            if not st.session_state.get("consulta_executada"):
                st.info("Informe os filtros e clique em Pesquisar.")
                return

            noticias = _consultar(session)
            estatisticas = calcular_estatisticas_noticias(noticias)

            st.divider()
            exibir_estatisticas_consulta(estatisticas)
            exibir_rankings_consulta(estatisticas)

            st.subheader("Resultados")
            modo = st.radio("Modo de visualizacao", ["Tabela", "Cards"], horizontal=True)
            possui_somente_leitura = any(
                getattr(noticia, "consulta_somente_leitura", False)
                for noticia in noticias
            )
            if modo == "Tabela":
                dados_editados = exibir_tabela_resultados(
                    noticias,
                    editavel=not possui_somente_leitura,
                    key="consulta_resultados_editaveis",
                )
                if possui_somente_leitura:
                    st.caption(
                        "Resultados com noticias irrelevantes sao exibidos em modo somente leitura."
                    )
                elif st.button("Salvar alteracoes da tabela de resultados"):
                    alteracoes = _salvar_edicoes_noticias_tabela(
                        session,
                        noticias,
                        dados_editados,
                    )
                    if alteracoes:
                        st.success(f"Noticias atualizadas: {alteracoes}.")
                        st.session_state["consulta_executada"] = True
                        st.rerun()
                    else:
                        st.info("Nenhuma alteracao para salvar.")
            else:
                exibir_cards_noticias(noticias)

            _renderizar_detalhe_e_revisao(session, noticias)
            _renderizar_exportacoes(noticias)
        except Exception as exc:
            exibir_mensagem_erro(exc)
