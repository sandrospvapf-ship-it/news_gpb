from __future__ import annotations

import streamlit as st

from database.repositories import (
    listar_municipios,
    listar_palavras_chave,
    listar_temas,
    listar_todas_fontes,
)
from services.summary_service import gerar_resumo_extrativo
from ui.helpers import (
    destacar_termos_html,
    formatar_data,
    json_para_lista_termos,
    limitar_texto,
    transformar_lista_para_texto,
)


def _resumo_noticia(noticia, limite: int = 500) -> str:
    return noticia.texto_resumo or gerar_resumo_extrativo(
        noticia.texto,
        titulo=getattr(noticia, "titulo", None),
        subtitulo=getattr(noticia, "subtitulo", None),
        limite=limite,
    )


def card_metrica(titulo: str, valor):
    st.metric(titulo, valor)


def tabela_noticias(
    noticias: list,
    editavel: bool = False,
    key: str = "tabela_noticias",
    formato_relevantes: bool = False,
    incluir_irrelevante: bool = False,
):
    linhas = []
    for noticia in noticias:
        if formato_relevantes:
            linha = {
                "id": noticia.id,
                "data": formatar_data(noticia.data_publicacao or noticia.data_coleta),
                "fonte": noticia.fonte.nome if noticia.fonte else "",
                "subtitulo": noticia.subtitulo or "",
                "resumo": _resumo_noticia(noticia),
                "url": noticia.url,
                "score": noticia.score_relevancia,
                "revisada": noticia.revisada,
            }
            if incluir_irrelevante:
                linha["irrelevante"] = False
            linha["municipios"] = transformar_lista_para_texto(
                noticia.municipios_encontrados
            )
            linha["temas"] = transformar_lista_para_texto(noticia.temas_encontrados)
            linhas.append(linha)
        else:
            linhas.append(
                {
                    "id": noticia.id,
                    "fonte": noticia.fonte.nome if noticia.fonte else "",
                    "titulo": noticia.titulo or "",
                    "subtitulo": noticia.subtitulo or "",
                    "autor": noticia.autor or "",
                    "data_publicacao": formatar_data(noticia.data_publicacao),
                    "municipios": transformar_lista_para_texto(
                        noticia.municipios_encontrados
                    ),
                    "temas": transformar_lista_para_texto(noticia.temas_encontrados),
                    "score": noticia.score_relevancia,
                    "revisada": noticia.revisada,
                    "url": noticia.url,
                    "texto_resumo": _resumo_noticia(noticia),
                    "observacao": noticia.observacao or "",
                }
            )

    if formato_relevantes:
        column_config = {
            "id": st.column_config.NumberColumn("ID"),
            "data": st.column_config.TextColumn("Data"),
            "fonte": st.column_config.TextColumn("Fonte"),
            "subtitulo": st.column_config.TextColumn("Subtitulo"),
            "resumo": st.column_config.TextColumn("Resumo"),
            "url": st.column_config.LinkColumn("URL"),
            "score": st.column_config.NumberColumn("Score", min_value=0),
            "revisada": st.column_config.CheckboxColumn("Revisada"),
            "irrelevante": st.column_config.CheckboxColumn("Irrelevante"),
            "municipios": st.column_config.TextColumn("Municipios"),
            "temas": st.column_config.TextColumn("Temas"),
        }
        colunas_desabilitadas = [
            "id",
            "data",
            "fonte",
            "resumo",
            "municipios",
            "temas",
        ]
    else:
        column_config = {
            "id": st.column_config.NumberColumn("ID"),
            "fonte": st.column_config.TextColumn("Fonte"),
            "titulo": st.column_config.TextColumn("Titulo"),
            "subtitulo": st.column_config.TextColumn("Subtitulo"),
            "autor": st.column_config.TextColumn("Autor"),
            "data_publicacao": st.column_config.TextColumn("Data"),
            "municipios": st.column_config.TextColumn("Municipios"),
            "temas": st.column_config.TextColumn("Temas"),
            "score": st.column_config.NumberColumn("Score", min_value=0),
            "revisada": st.column_config.CheckboxColumn("Revisada"),
            "url": st.column_config.LinkColumn("URL"),
            "texto_resumo": st.column_config.TextColumn("Resumo"),
            "observacao": st.column_config.TextColumn("Observacao"),
        }
        colunas_desabilitadas = [
            "id",
            "fonte",
            "data_publicacao",
            "municipios",
            "temas",
            "texto_resumo",
        ]

    if editavel:
        return st.data_editor(
            linhas,
            width="stretch",
            hide_index=True,
            num_rows="fixed",
            disabled=colunas_desabilitadas,
            column_config=column_config,
            key=key,
        )

    st.dataframe(
        linhas,
        width="stretch",
        hide_index=True,
        column_config=column_config,
    )
    return None


def seletor_fonte(session, incluir_todas: bool = True):
    fontes = listar_todas_fontes(session)
    opcoes = ([None] if incluir_todas else []) + fontes
    return st.selectbox(
        "Fonte",
        opcoes,
        format_func=lambda fonte: "Todas" if fonte is None else fonte.nome,
    )


def seletor_municipio(session, incluir_todos: bool = True):
    municipios = listar_municipios(session)
    opcoes = ([None] if incluir_todos else []) + municipios
    return st.selectbox(
        "Municipio",
        opcoes,
        format_func=lambda municipio: "Todos" if municipio is None else municipio.nome,
    )


def seletor_tema(session, incluir_todos: bool = True):
    temas = listar_temas(session)
    opcoes = ([None] if incluir_todos else []) + temas
    return st.selectbox(
        "Tema",
        opcoes,
        format_func=lambda tema: "Todos" if tema is None else tema.nome,
    )


def seletor_palavra_chave(session, incluir_todas: bool = True):
    palavras = listar_palavras_chave(session)
    opcoes = ([None] if incluir_todas else []) + palavras
    return st.selectbox(
        "Palavra-chave",
        opcoes,
        format_func=lambda palavra: (
            "Todas"
            if palavra is None
            else f"{palavra.termo} ({palavra.tema.nome if palavra.tema else '-'})"
        ),
    )


def exibir_estatisticas_consulta(estatisticas: dict):
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Resultados", estatisticas.get("total_resultados", 0))
    with col2:
        st.metric("Revisadas", estatisticas.get("revisadas", 0))
    with col3:
        st.metric("Nao revisadas", estatisticas.get("nao_revisadas", 0))
    with col4:
        st.metric("Score medio", estatisticas.get("score_medio", 0))


def _ranking_para_linhas(dados: dict, limite: int = 10) -> list[dict]:
    return [
        {"termo": termo, "total": total}
        for termo, total in list(dados.items())[:limite]
    ]


def exibir_rankings_consulta(estatisticas: dict):
    rankings = [
        ("Fontes", "por_fonte"),
        ("Tipos de fonte", "por_tipo_fonte"),
        ("Municipios", "por_municipio"),
        ("Temas", "por_tema"),
        ("Palavras-chave", "por_palavra_chave"),
        ("Orgaos oficiais", "por_orgao_oficial"),
    ]
    for inicio in range(0, len(rankings), 3):
        colunas = st.columns(3)
        for coluna, (titulo, chave) in zip(colunas, rankings[inicio : inicio + 3]):
            with coluna:
                st.caption(titulo)
                st.dataframe(
                    _ranking_para_linhas(estatisticas.get(chave, {})),
                    width="stretch",
                    hide_index=True,
                )


def exibir_tabela_resultados(
    noticias: list,
    editavel: bool = False,
    key: str = "resultados_noticias",
):
    return tabela_noticias(noticias, editavel=editavel, key=key)


def _termos_noticia(noticia) -> list[str]:
    termos: list[str] = []
    termos.extend(json_para_lista_termos(noticia.municipios_encontrados))
    termos.extend(json_para_lista_termos(noticia.temas_encontrados))
    termos.extend(json_para_lista_termos(noticia.palavras_chave_encontradas))
    return list(dict.fromkeys(termos))


def exibir_detalhe_noticia_card(noticia, termos_destacar: list[str] | None = None):
    termos = _termos_noticia(noticia)
    if termos_destacar:
        termos.extend(termos_destacar)
    termos = list(dict.fromkeys([termo for termo in termos if termo]))

    st.write(f"Fonte: {noticia.fonte.nome if noticia.fonte else ''}")
    st.write(f"Data: {formatar_data(noticia.data_publicacao or noticia.data_coleta)}")
    st.write(f"Municipios: {transformar_lista_para_texto(noticia.municipios_encontrados)}")
    st.write(f"Temas: {transformar_lista_para_texto(noticia.temas_encontrados)}")
    st.write(f"Score: {noticia.score_relevancia} | Revisada: {noticia.revisada}")
    if noticia.url:
        st.markdown(f"[Abrir URL]({noticia.url})")

    resumo = _resumo_noticia(noticia)
    st.markdown(destacar_termos_html(resumo, termos), unsafe_allow_html=True)

    with st.expander("Texto completo"):
        texto = noticia.texto or ""
        if len(texto) > 20000:
            st.info("Texto longo: exibindo versao destacada completa pode ser mais lenta.")
        st.markdown(destacar_termos_html(texto, termos), unsafe_allow_html=True)


def exibir_cards_noticias(noticias: list):
    for noticia in noticias:
        titulo = noticia.titulo or f"Noticia {noticia.id}"
        fonte = noticia.fonte.nome if noticia.fonte else ""
        with st.expander(f"{noticia.id} - {titulo} [{fonte}]"):
            exibir_detalhe_noticia_card(noticia)
