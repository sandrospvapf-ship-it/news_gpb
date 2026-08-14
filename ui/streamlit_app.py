from __future__ import annotations

from contextlib import redirect_stdout
from datetime import datetime, time
from io import StringIO
import os
from pathlib import Path
import socket
import sys
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import database.repositories as repositorios
from database.init_db import init_db
from database.models import Fonte, Noticia, TextoExtraido, UrlProcessada
from database.repositories import (
    atualizar_status_url,
    ativar_fonte,
    criar_fonte,
    desativar_fonte,
    atualizar_tipo_fonte,
    criar_tipo_fonte,
    listar_tipos_fonte_catalogo,
    listar_municipios,
    listar_palavras_chave,
    listar_temas,
    listar_tipos_fonte_disponiveis,
    listar_todas_fontes,
    marcar_noticia_como_revisada,
)
from services.cadastro_service import (
    ativar_desativar_municipio,
    ativar_desativar_palavra_chave,
    ativar_desativar_tema,
    cadastrar_municipio,
    cadastrar_palavra_chave,
    cadastrar_tema,
)
from services.export_service import (
    exportar_noticias_csv,
    exportar_noticias_html,
    exportar_noticias_json,
    gerar_csv_noticias_em_memoria,
    gerar_json_noticias_em_memoria,
)
from services.news_service import (
    consultar_noticias,
    detalhar_noticia,
    gerar_resumo_texto,
    salvar_texto_extraido_como_noticia_manual,
)
from services.auth_service import (
    autenticar_usuario,
    auth_configurada,
    criar_token_sessao,
    obter_config_auth,
)
from services.report_service import resumo_banco
from ui.components import (
    card_metrica,
    seletor_fonte,
    seletor_municipio,
    seletor_palavra_chave,
    seletor_tema,
    tabela_noticias,
)
from ui.consulta_page import renderizar_painel_consulta
from ui.helpers import (
    exibir_mensagem_erro,
    formatar_data,
    limitar_texto,
    obter_sessao,
    registros_data_editor,
    transformar_lista_para_texto,
)
from ui.scheduler_page import renderizar_pagina_agendamento
from ui.theme import aplicar_tema_pf, renderizar_marca_lateral


def obter_ip_rede_servidor() -> str:
    try:
        ips = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        ips = []

    for ip in ips:
        if not ip.startswith(("127.", "169.254.")):
            return ip

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as conexao:
            conexao.connect(("8.8.8.8", 80))
            return conexao.getsockname()[0]
    except OSError:
        return socket.gethostname()


def obter_url_pagina_dinamica() -> str:
    url_configurada = os.getenv(
        "REVISADAS_PUBLIC_URL",
        "http://127.0.0.1:8600/noticias-revisadas",
    ).strip()
    url = urlparse(url_configurada)

    if url.hostname not in {"127.0.0.1", "localhost", "::1"}:
        return url_configurada

    host_rede = obter_ip_rede_servidor()
    netloc = host_rede
    if url.port:
        netloc = f"{host_rede}:{url.port}"

    return urlunparse(
        (
            url.scheme or "http",
            netloc,
            url.path or "/noticias-revisadas",
            url.params,
            url.query,
            url.fragment,
        )
    )


def obter_url_pagina_dinamica_autenticada() -> str:
    url_base = obter_url_pagina_dinamica()
    config = obter_config_auth()
    usuario = st.session_state.get("auth_usuario")

    if not config.enabled or not usuario:
        return url_base

    token = criar_token_sessao(
        str(usuario),
        ambiente="dynamic",
        validade_segundos=90,
    )
    url = urlparse(url_base)
    parametros = dict(parse_qsl(url.query, keep_blank_values=True))
    parametros["auth_token"] = token

    return urlunparse(
        (
            url.scheme,
            url.netloc,
            url.path,
            url.params,
            urlencode(parametros),
            url.fragment,
        )
    )


def renderizar_login_streamlit() -> bool:
    """Exibe login quando a autenticacao estiver ativa."""
    config = obter_config_auth()
    if not config.enabled:
        return True

    if not auth_configurada(config):
        st.error(
            "Autenticacao ativa, mas AUTH_USERNAME, AUTH_PASSWORD_HASH ou "
            "AUTH_SESSION_SECRET nao foram configurados."
        )
        return False

    if st.session_state.get("auth_ok"):
        return True

    st.title("Acesso ao Monitor Noticias")
    with st.form("form_login"):
        usuario = st.text_input("Usuario")
        senha = st.text_input("Senha", type="password")
        entrar = st.form_submit_button("Entrar", type="primary")

    if entrar:
        if autenticar_usuario(usuario, senha, ambiente="streamlit"):
            st.session_state["auth_ok"] = True
            st.session_state["auth_usuario"] = usuario.strip()
            st.rerun()
        else:
            st.error("Usuario ou senha invalidos.")

    return False


@st.cache_resource
def inicializar_banco_streamlit() -> bool:
    buffer = StringIO()
    with redirect_stdout(buffer):
        init_db()
    return True


def sincronizar_scheduler_background_streamlit():
    """Sincroniza o agendador sem depender de import direto que possa ficar em cache."""
    try:
        from ui import scheduler_page

        sincronizar = getattr(
            scheduler_page,
            "sincronizar_scheduler_background_streamlit",
            None,
        )
        if callable(sincronizar):
            return sincronizar()

        sincronizar_interno = getattr(
            scheduler_page,
            "_sincronizar_scheduler_background",
            None,
        )
        if callable(sincronizar_interno):
            return sincronizar_interno()

        return None
    except Exception as erro:
        st.warning(f"Agendador em background nao foi iniciado: {erro}")
        return None


def _periodo_para_datetime(usar_periodo: bool) -> tuple[datetime | None, datetime | None]:
    if not usar_periodo:
        return None, None
    col1, col2 = st.columns(2)
    with col1:
        data_inicio = st.date_input("Data inicial")
    with col2:
        data_fim = st.date_input("Data final")
    return (
        datetime.combine(data_inicio, time.min),
        datetime.combine(data_fim, time.max),
    )


def _mostrar_dict_tabela(titulo: str, dados: dict):
    st.subheader(titulo)
    linhas = [{"item": chave, "total": valor} for chave, valor in dados.items()]
    st.dataframe(linhas, width="stretch", hide_index=True)


def _texto_celula(valor) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def _id_inteiro_celula(valor) -> int | None:
    texto = _texto_celula(valor)
    if not texto or texto.lower() in {"nan", "none", "null"}:
        return None
    try:
        return int(float(texto))
    except (TypeError, ValueError):
        return None


def _bool_celula(valor, padrao: bool = False) -> bool:
    if valor is None:
        return padrao
    if isinstance(valor, bool):
        return valor
    texto = _texto_celula(valor).lower()
    if not texto:
        return padrao
    return texto in {"1", "true", "sim", "s", "yes", "y"}


def _int_celula(valor, padrao: int = 1, minimo: int = 1) -> int:
    try:
        return max(minimo, int(float(_texto_celula(valor))))
    except (TypeError, ValueError):
        return padrao


def _id_linha_validacao(item) -> str:
    """Identifica a origem do registro exibido na tela de validacao."""
    if isinstance(item, TextoExtraido):
        return f"T-{item.id}"
    return f"N-{item.id}"


def _tabela_noticias_relevantes(
    itens: list,
    key: str,
    somente_leitura: bool = False,
):
    """Tabela enxuta da pagina de noticias relevantes."""
    linhas = []
    for item in itens:
        if isinstance(item, TextoExtraido):
            resumo = gerar_resumo_texto(
                item.texto_limpo or item.texto,
                titulo=item.titulo,
                subtitulo=item.subtitulo,
            )
            linhas.append(
                {
                    "id": _id_linha_validacao(item),
                    "data": formatar_data(item.data_publicacao or item.created_at),
                    "fonte": item.fonte.nome if item.fonte else "",
                    "subtitulo": item.subtitulo or item.titulo or "",
                    "resumo": limitar_texto(resumo, 220),
                    "url": item.url,
                    "score": 0,
                    "revisada": False,
                    "irrelevante": False,
                    "municipios": "",
                    "temas": "",
                }
            )
        else:
            resumo = item.texto_resumo or gerar_resumo_texto(
                item.texto,
                titulo=item.titulo,
                subtitulo=item.subtitulo,
            )
            linhas.append(
                {
                    "id": _id_linha_validacao(item),
                    "data": formatar_data(item.data_publicacao or item.data_coleta),
                    "fonte": item.fonte.nome if item.fonte else "",
                    "subtitulo": item.subtitulo or "",
                    "resumo": limitar_texto(resumo, 220),
                    "url": item.url,
                    "score": item.score_relevancia,
                    "revisada": item.revisada,
                    "irrelevante": False,
                    "municipios": transformar_lista_para_texto(
                        item.municipios_encontrados
                    ),
                    "temas": transformar_lista_para_texto(item.temas_encontrados),
                }
            )

    return st.data_editor(
        linhas,
        width="stretch",
        hide_index=True,
        num_rows="fixed",
        disabled=True
        if somente_leitura
        else ["id", "data", "fonte", "resumo", "municipios", "temas"],
        column_config={
            "id": st.column_config.TextColumn("ID"),
            "data": st.column_config.TextColumn("Data"),
            "fonte": st.column_config.TextColumn("Fonte"),
            "subtitulo": st.column_config.TextColumn(
                "Subtitulo",
                help="Passe o cursor sobre celulas longas para visualizar o conteudo completo.",
            ),
            "resumo": st.column_config.TextColumn("Resumo"),
            "url": st.column_config.TextColumn(
                "URL",
                help="Passe o cursor sobre celulas longas para visualizar a URL completa.",
            ),
            "score": st.column_config.NumberColumn("Score", min_value=0),
            "revisada": st.column_config.CheckboxColumn("Revisada"),
            "irrelevante": st.column_config.CheckboxColumn("Irrelevante"),
            "municipios": st.column_config.TextColumn("Municipios"),
            "temas": st.column_config.TextColumn("Temas"),
        },
        key=key,
    )


def _id_selecionado_dataframe(estado, linhas: list[dict]) -> int | None:
    try:
        selecao = estado.get("selection", {})
        linhas_selecionadas = selecao.get("rows", [])
    except AttributeError:
        selecao = getattr(estado, "selection", None)
        linhas_selecionadas = getattr(selecao, "rows", []) if selecao else []

    if not linhas_selecionadas:
        return None
    indice = int(linhas_selecionadas[0])
    if indice < 0 or indice >= len(linhas):
        return None
    return _id_inteiro_celula(str(linhas[indice]["id"]).removeprefix("N-"))


def _ids_selecionados_editor(dados_editados) -> list[int]:
    """Retorna as noticias marcadas na coluna Selecionar."""
    ids: list[int] = []
    for linha in registros_data_editor(dados_editados):
        if not _bool_celula(linha.get("selecionar")):
            continue
        noticia_id = _id_inteiro_celula(str(linha.get("id", "")).removeprefix("N-"))
        if noticia_id is not None:
            ids.append(noticia_id)
    return ids


def _sincronizar_selecao_unica_a_validar(
    dados_editados,
    chave_estado: str,
) -> int | None:
    """Mantem apenas uma noticia selecionada para o detalhe."""
    ids_selecionados = _ids_selecionados_editor(dados_editados)
    if not ids_selecionados:
        return st.session_state.get(chave_estado)

    selecionado_atual = st.session_state.get(chave_estado)
    if len(ids_selecionados) == 1:
        novo_selecionado = ids_selecionados[0]
    else:
        novos = [
            noticia_id
            for noticia_id in ids_selecionados
            if noticia_id != selecionado_atual
        ]
        novo_selecionado = novos[-1] if novos else ids_selecionados[-1]

    if selecionado_atual != novo_selecionado or len(ids_selecionados) > 1:
        st.session_state[chave_estado] = novo_selecionado
        st.rerun()

    return novo_selecionado


def _id_selecionado_editor(dados_editados) -> int | None:
    """Compatibilidade: retorna a primeira noticia marcada."""
    ids = _ids_selecionados_editor(dados_editados)
    if ids:
        return ids[0]
    return None


def _tabela_noticias_a_validar(
    noticias: list,
    key: str,
    noticia_id_selecionada: int | None = None,
):
    """Exibe tabela editavel para selecionar, revisar ou marcar irrelevante."""
    linhas = [
        {
            "id": _id_linha_validacao(noticia),
            "resumo": limitar_texto(
                noticia.texto_resumo
                or gerar_resumo_texto(
                    noticia.texto,
                    titulo=noticia.titulo,
                    subtitulo=noticia.subtitulo,
                ),
                220,
            ),
            "selecionar": noticia.id == noticia_id_selecionada,
            "url": noticia.url,
            "revisada": noticia.revisada,
            "irrelevante": False,
            "score": noticia.score_relevancia,
            "municipios": transformar_lista_para_texto(noticia.municipios_encontrados),
            "temas": transformar_lista_para_texto(noticia.temas_encontrados),
            "data": formatar_data(noticia.data_publicacao or noticia.data_coleta),
            "fonte": noticia.fonte.nome if noticia.fonte else "",
        }
        for noticia in noticias
    ]

    return st.data_editor(
        linhas,
        width="stretch",
        hide_index=True,
        num_rows="fixed",
        disabled=[
            "id",
            "resumo",
            "url",
            "score",
            "municipios",
            "temas",
            "data",
            "fonte",
        ],
        column_config={
            "id": st.column_config.TextColumn("ID"),
            "resumo": st.column_config.TextColumn("Resumo"),
            "url": st.column_config.TextColumn(
                "URL",
                help=(
                    "A URL completa fica disponivel ao passar o cursor. "
                    "Use a coluna Selecionar para carregar o detalhe abaixo."
                ),
            ),
            "selecionar": st.column_config.CheckboxColumn(
                "Selecionar",
                help="Marque para carregar esta noticia em Detalhar noticia.",
            ),
            "revisada": st.column_config.CheckboxColumn("Revisada"),
            "irrelevante": st.column_config.CheckboxColumn("Irrelevante"),
            "score": st.column_config.NumberColumn("Score"),
            "municipios": st.column_config.TextColumn("Municipios"),
            "temas": st.column_config.TextColumn("Temas"),
            "data": st.column_config.TextColumn("Data"),
            "fonte": st.column_config.TextColumn("Fonte"),
        },
        key=key,
    )


def _salvar_edicoes_noticias_tabela(session, itens: list, dados_editados) -> int:
    originais = {_id_linha_validacao(item): item for item in itens}
    alteracoes = 0

    for linha in registros_data_editor(dados_editados):
        item_id = str(linha["id"])
        item = originais.get(item_id)
        if not item:
            continue

        if _bool_celula(linha.get("irrelevante")):
            if isinstance(item, TextoExtraido):
                atualizar_status_url(
                    session,
                    item.url,
                    "processada_irrelevante",
                    motivo_descarte=(
                        "Marcada como irrelevante pela tabela de noticias."
                    ),
                    erro=None,
                )
            else:
                repositorios.marcar_noticia_como_irrelevante(
                    session,
                    item.id,
                    motivo_descarte=(
                        "Marcada como irrelevante pela tabela de noticias."
                    ),
                )
            alteracoes += 1
            continue

        if isinstance(item, TextoExtraido):
            subtitulo_atual = item.subtitulo or item.titulo or ""
            resumo_atual = gerar_resumo_texto(
                item.texto_limpo or item.texto,
                titulo=item.titulo,
                subtitulo=item.subtitulo,
            )
            subtitulo = _texto_celula(linha.get("subtitulo"))
            resumo = _texto_celula(linha.get("resumo"))
            score = _int_celula(linha.get("score"), padrao=0, minimo=0)
            revisada = _bool_celula(linha.get("revisada"))
            mudou = (
                revisada
                or score != 0
                or subtitulo != subtitulo_atual
                or resumo != resumo_atual
            )
            if mudou:
                salvar_texto_extraido_como_noticia_manual(
                    session,
                    item,
                    revisada=revisada,
                    subtitulo=subtitulo,
                    texto_resumo=resumo,
                    score_relevancia=score,
                    observacao="Classificada manualmente como relevante.",
                )
                alteracoes += 1
            continue

        dados = {}
        valores_atuais = {}

        if "titulo" in linha:
            dados["titulo"] = _texto_celula(linha.get("titulo"))
            valores_atuais["titulo"] = item.titulo or ""
        if "subtitulo" in linha:
            dados["subtitulo"] = _texto_celula(linha.get("subtitulo"))
            valores_atuais["subtitulo"] = item.subtitulo or ""
        if "autor" in linha:
            dados["autor"] = _texto_celula(linha.get("autor"))
            valores_atuais["autor"] = item.autor or ""
        if "url" in linha:
            dados["url"] = _texto_celula(linha.get("url"))
            valores_atuais["url"] = item.url or ""
        if "resumo" in linha:
            dados["texto_resumo"] = _texto_celula(linha.get("resumo"))
            valores_atuais["texto_resumo"] = item.texto_resumo or ""
        elif "texto_resumo" in linha:
            dados["texto_resumo"] = _texto_celula(linha.get("texto_resumo"))
            valores_atuais["texto_resumo"] = item.texto_resumo or ""
        if "score" in linha:
            dados["score_relevancia"] = _int_celula(
                linha.get("score"),
                padrao=int(item.score_relevancia or 0),
                minimo=0,
            )
            valores_atuais["score_relevancia"] = int(
                item.score_relevancia or 0
            )
        if "revisada" in linha:
            dados["revisada"] = _bool_celula(
                linha.get("revisada"),
                padrao=bool(item.revisada),
            )
            valores_atuais["revisada"] = bool(item.revisada)
        if "observacao" in linha:
            dados["observacao"] = _texto_celula(linha.get("observacao"))
            valores_atuais["observacao"] = item.observacao or ""

        mudou = any(
            dados[chave] != valores_atuais[chave]
            for chave in dados
        )

        if mudou:
            repositorios.atualizar_noticia_basica(
                session,
                item.id,
                titulo=dados.get("titulo"),
                subtitulo=dados.get("subtitulo"),
                autor=dados.get("autor"),
                url=dados.get("url"),
                texto_resumo=dados.get("texto_resumo"),
                score_relevancia=dados.get("score_relevancia"),
                revisada=dados.get("revisada"),
                observacao=dados.get("observacao"),
            )
            alteracoes += 1

    return alteracoes


def pagina_dashboard():
    st.title("Dashboard")
    try:
        with obter_sessao() as session:
            resumo = resumo_banco(session)
    except Exception as exc:
        st.error(f"Erro ao carregar resumo do banco: {exc}")
        st.info(
            "Se aparecer 'sqlite3.OperationalError: disk I/O error', feche "
            "outras execucoes do Streamlit/CLI que estejam usando o banco e "
            "abra a interface novamente. O projeto usa SQLite local; leituras "
            "simultaneas durante escrita podem deixar um journal temporario."
        )
        return

    metricas = [
        ("Fontes", resumo["total_fontes"]),
        ("Fontes ativas", resumo["fontes_ativas"]),
        ("Municipios", resumo["total_municipios"]),
        ("Municipios ativos", resumo["municipios_ativos"]),
        ("Temas", resumo["total_temas"]),
        ("Temas ativos", resumo["temas_ativos"]),
        ("Palavras-chave", resumo["total_palavras_chave"]),
        ("Palavras ativas", resumo["palavras_chave_ativas"]),
        ("URLs pendentes", resumo["urls_pendentes"]),
        ("URLs com texto", resumo["urls_texto_extraido"]),
        ("URLs relevantes", resumo["urls_processada_relevante"]),
        ("URLs irrelevantes", resumo["urls_processada_irrelevante"]),
        ("URLs com erro", resumo["urls_erro"]),
        ("Textos extraidos", resumo["total_textos_extraidos"]),
        ("Noticias", resumo["total_noticias"]),
        ("Revisadas", resumo["noticias_revisadas"]),
        ("Nao revisadas", resumo["noticias_nao_revisadas"]),
        ("Score medio", resumo["media_score_relevancia"]),
        ("Execucoes", resumo["total_execucoes_monitoramento"]),
        ("Execucoes OK", resumo["execucoes_concluidas"]),
        ("Execucoes com erro", resumo["execucoes_com_erro"]),
    ]

    for inicio in range(0, len(metricas), 4):
        colunas = st.columns(4)
        for coluna, (titulo, valor) in zip(colunas, metricas[inicio : inicio + 4]):
            with coluna:
                card_metrica(titulo, valor)

    col1, col2 = st.columns(2)
    with col1:
        _mostrar_dict_tabela("Noticias por fonte", resumo["noticias_por_fonte"])
        _mostrar_dict_tabela("Top municipios", resumo["top_municipios_encontrados"])
    with col2:
        _mostrar_dict_tabela(
            "Noticias por tipo de fonte",
            resumo["noticias_por_tipo_fonte"],
        )
        _mostrar_dict_tabela("Top temas", resumo["top_temas_encontrados"])

    _mostrar_dict_tabela(
        "Top palavras-chave",
        resumo["top_palavras_chave_encontradas"],
    )


def pagina_fontes():
    st.title("Fontes das notícias")
    with obter_sessao() as session:
        aba_lista, aba_editar, aba_tipos = st.tabs(
            ["Lista", "Editar fonte", "Editar tipo de fonte"]
        )

        tipos_fonte = listar_tipos_fonte_disponiveis(session)
        prioridades = ["normal", "alta", "baixa"]
        confiabilidades = ["media", "alta", "baixa", ""]

        with aba_editar:
            fontes = listar_todas_fontes(session)
            if not fontes:
                st.info("Nenhuma fonte cadastrada.")
            else:
                fonte_acao = st.selectbox(
                    "Fonte para editar",
                    fontes,
                    format_func=lambda fonte: f"{fonte.id} - {fonte.nome}",
                    key="fonte_edicao",
                )

                st.caption(
                    "Ao alterar a base_url, o dominio sera recalculado e esse "
                    "link passara a ser a primeira pagina acessada na coleta."
                )
                with st.form(f"form_editar_fonte_{fonte_acao.id}"):
                    nome_editado = st.text_input(
                        "Nome da fonte",
                        value=fonte_acao.nome,
                        key=f"edit_fonte_nome_{fonte_acao.id}",
                    )
                    opcoes_tipo_edicao = tipos_fonte
                    tipo_index = (
                        opcoes_tipo_edicao.index(fonte_acao.tipo_fonte)
                        if fonte_acao.tipo_fonte in opcoes_tipo_edicao
                        else 0
                    )
                    tipo_editado_opcao = st.selectbox(
                        "Tipo da fonte",
                        opcoes_tipo_edicao,
                        index=tipo_index,
                        key=f"edit_fonte_tipo_{fonte_acao.id}",
                    )
                    base_url_editada = st.text_input(
                        "Base URL / link inicial da coleta",
                        value=fonte_acao.base_url,
                        key=f"edit_fonte_base_url_{fonte_acao.id}",
                    )
                    orgao_editado = st.text_input(
                        "Orgao",
                        value=fonte_acao.orgao or "",
                        key=f"edit_fonte_orgao_{fonte_acao.id}",
                    )
                    col1, col2 = st.columns(2)
                    with col1:
                        prioridade_index = (
                            prioridades.index(fonte_acao.prioridade)
                            if fonte_acao.prioridade in prioridades
                            else 0
                        )
                        prioridade_editada = st.selectbox(
                            "Prioridade",
                            prioridades,
                            index=prioridade_index,
                            key=f"edit_fonte_prioridade_{fonte_acao.id}",
                        )
                    with col2:
                        confiabilidade_atual = fonte_acao.confiabilidade_fonte or ""
                        confiabilidade_index = (
                            confiabilidades.index(confiabilidade_atual)
                            if confiabilidade_atual in confiabilidades
                            else 0
                        )
                        confiabilidade_editada = st.selectbox(
                            "Confiabilidade",
                            confiabilidades,
                            index=confiabilidade_index,
                            key=f"edit_fonte_confiabilidade_{fonte_acao.id}",
                            format_func=lambda valor: (
                                "Nao informar" if valor == "" else valor
                            ),
                        )

                    if st.form_submit_button("Salvar alteracoes"):
                        try:
                            fonte_atualizada = repositorios.atualizar_fonte(
                                session,
                                fonte_acao.id,
                                nome=nome_editado,
                                tipo_fonte=tipo_editado_opcao,
                                base_url=base_url_editada,
                                prioridade=prioridade_editada,
                                confiabilidade_fonte=confiabilidade_editada or None,
                                orgao=orgao_editado or None,
                            )
                            st.success(
                                "Fonte atualizada: "
                                f"{fonte_atualizada.nome} ({fonte_atualizada.dominio})."
                            )
                            st.rerun()
                        except Exception as exc:
                            exibir_mensagem_erro(exc)

                col1, col2 = st.columns(2)
                with col1:
                    if st.button("Ativar fonte", key=f"ativar_fonte_{fonte_acao.id}"):
                        try:
                            ativar_fonte(session, fonte_acao.id)
                            st.success("Fonte ativada.")
                        except Exception as exc:
                            exibir_mensagem_erro(exc)
                with col2:
                    if st.button(
                        "Desativar fonte",
                        key=f"desativar_fonte_{fonte_acao.id}",
                    ):
                        try:
                            desativar_fonte(session, fonte_acao.id)
                            st.success("Fonte desativada.")
                        except Exception as exc:
                            exibir_mensagem_erro(exc)

        with aba_tipos:
            st.caption(
                "Edite os tipos existentes ou adicione novas linhas na tabela. "
                "Ao renomear um tipo, fontes e noticias ja associadas tambem "
                "sao atualizadas."
            )
            tipos_catalogo = listar_tipos_fonte_catalogo(session)
            linhas_tipos = [
                {
                    "id": tipo.id,
                    "nome": tipo.nome,
                    "ativo": tipo.ativo,
                    "fontes": session.query(Fonte)
                    .filter(Fonte.tipo_fonte == tipo.nome)
                    .count(),
                    "noticias": session.query(Noticia)
                    .filter(Noticia.tipo_fonte == tipo.nome)
                    .count(),
                }
                for tipo in tipos_catalogo
            ]
            originais_tipos = {linha["id"]: dict(linha) for linha in linhas_tipos}

            dados_tipos = st.data_editor(
                linhas_tipos,
                width="stretch",
                hide_index=True,
                num_rows="dynamic",
                disabled=["id", "fontes", "noticias"],
                column_config={
                    "id": st.column_config.NumberColumn("ID"),
                    "nome": st.column_config.TextColumn(
                        "Tipo de fonte",
                        required=True,
                        help=(
                            "O valor sera normalizado ao salvar. "
                            "Ex.: 'Blog Regional' vira 'blog_regional'."
                        ),
                    ),
                    "ativo": st.column_config.CheckboxColumn(
                        "Ativo para coleta",
                        help=(
                            "Quando desativado, nenhuma fonte desse tipo entra "
                            "nas coletas automáticas ou manuais."
                        ),
                    ),
                    "fontes": st.column_config.NumberColumn("Fontes"),
                    "noticias": st.column_config.NumberColumn("Noticias"),
                },
                key="tabela_tipos_fonte_editavel",
            )

            if st.button("Salvar tipos de fonte"):
                try:
                    registros_tipos = (
                        dados_tipos.to_dict("records")
                        if hasattr(dados_tipos, "to_dict")
                        else dados_tipos
                    )
                    alteracoes = 0
                    for linha in registros_tipos:
                        nome_tipo = _texto_celula(linha.get("nome"))
                        ativo_tipo = _bool_celula(
                            linha.get("ativo"),
                            padrao=True,
                        )
                        tipo_id = _id_inteiro_celula(linha.get("id"))
                        if not nome_tipo:
                            continue

                        if tipo_id is None:
                            criar_tipo_fonte(session, nome_tipo, ativo=ativo_tipo)
                            alteracoes += 1
                            continue

                        original = originais_tipos.get(tipo_id)
                        if original and (
                            nome_tipo != (original.get("nome") or "")
                            or ativo_tipo != bool(original.get("ativo"))
                        ):
                            atualizar_tipo_fonte(
                                session,
                                tipo_id,
                                nome_tipo,
                                ativo=ativo_tipo,
                            )
                            alteracoes += 1

                    if alteracoes:
                        st.success(f"Tipos de fonte salvos: {alteracoes}.")
                        st.rerun()
                    else:
                        st.info("Nenhuma alteracao para salvar.")
                except Exception as exc:
                    exibir_mensagem_erro(exc)

        linhas = [
            {
                "id": fonte.id,
                "nome": fonte.nome,
                "tipo_fonte": fonte.tipo_fonte,
                "orgao": fonte.orgao or "",
                "dominio": fonte.dominio,
                "base_url": fonte.base_url,
                "prioridade": fonte.prioridade,
                "confiabilidade": fonte.confiabilidade_fonte or "",
                "ativo": fonte.ativo,
            }
            for fonte in listar_todas_fontes(session)
        ]
        with aba_lista:
            st.caption(
                "Edite fontes existentes ou adicione novas linhas diretamente "
                "na tabela. O dominio e calculado automaticamente pela base_url."
            )
            originais = {linha["id"]: dict(linha) for linha in linhas}
            dados_editados = st.data_editor(
                linhas,
                width="stretch",
                hide_index=True,
                num_rows="dynamic",
                disabled=["id", "dominio"],
                column_config={
                    "id": st.column_config.NumberColumn("ID"),
                    "nome": st.column_config.TextColumn(
                        "Nome",
                        required=True,
                    ),
                    "tipo_fonte": st.column_config.SelectboxColumn(
                        "Tipo",
                        options=tipos_fonte,
                        required=True,
                    ),
                    "orgao": st.column_config.TextColumn("Orgao"),
                    "dominio": st.column_config.TextColumn(
                        "Dominio",
                        help="Recalculado automaticamente a partir da base_url.",
                    ),
                    "base_url": st.column_config.LinkColumn(
                        "Base URL / link inicial",
                        required=True,
                    ),
                    "prioridade": st.column_config.SelectboxColumn(
                        "Prioridade",
                        options=prioridades,
                        required=True,
                    ),
                    "confiabilidade": st.column_config.SelectboxColumn(
                        "Confiabilidade",
                        options=confiabilidades,
                    ),
                    "ativo": st.column_config.CheckboxColumn("Ativa"),
                },
                key="tabela_fontes_editavel",
            )

            if st.button("Salvar fontes da tabela"):
                try:
                    linhas_editadas = (
                        dados_editados.to_dict("records")
                        if hasattr(dados_editados, "to_dict")
                        else dados_editados
                    )
                    alteracoes = 0
                    for linha in linhas_editadas:
                        fonte_id = _id_inteiro_celula(linha.get("id"))
                        dados_linha = {
                            "nome": (linha.get("nome") or "").strip(),
                            "tipo_fonte": linha.get("tipo_fonte")
                            or (tipos_fonte[0] if tipos_fonte else ""),
                            "base_url": (linha.get("base_url") or "").strip(),
                            "orgao": _texto_celula(linha.get("orgao")),
                            "prioridade": linha.get("prioridade") or "normal",
                            "confiabilidade": linha.get("confiabilidade") or "",
                            "ativo": _bool_celula(linha.get("ativo"), padrao=True),
                        }

                        if fonte_id is None:
                            if not any(
                                dados_linha[chave]
                                for chave in ("nome", "base_url", "orgao")
                            ):
                                continue
                            criar_fonte(
                                session,
                                {
                                    "nome": dados_linha["nome"],
                                    "tipo_fonte": dados_linha["tipo_fonte"],
                                    "base_url": dados_linha["base_url"],
                                    "orgao": dados_linha["orgao"] or None,
                                    "prioridade": dados_linha["prioridade"],
                                    "confiabilidade_fonte": (
                                        dados_linha["confiabilidade"] or None
                                    ),
                                    "ativo": dados_linha["ativo"],
                                },
                            )
                            alteracoes += 1
                            continue

                        original = originais.get(fonte_id)
                        if not original:
                            continue

                        mudou_dados = any(
                            dados_linha[chave] != (original.get(chave) or "")
                            for chave in (
                                "nome",
                                "tipo_fonte",
                                "base_url",
                                "orgao",
                                "prioridade",
                                "confiabilidade",
                            )
                        )
                        mudou_ativo = dados_linha["ativo"] != bool(
                            original.get("ativo")
                        )

                        if mudou_dados:
                            repositorios.atualizar_fonte(
                                session,
                                fonte_id,
                                nome=dados_linha["nome"],
                                tipo_fonte=dados_linha["tipo_fonte"],
                                base_url=dados_linha["base_url"],
                                prioridade=dados_linha["prioridade"],
                                confiabilidade_fonte=(
                                    dados_linha["confiabilidade"] or None
                                ),
                                orgao=dados_linha["orgao"] or None,
                            )
                            alteracoes += 1

                        if mudou_ativo:
                            if dados_linha["ativo"]:
                                ativar_fonte(session, fonte_id)
                            else:
                                desativar_fonte(session, fonte_id)
                            alteracoes += 1

                    if alteracoes:
                        st.success(f"Fontes salvas na tabela: {alteracoes}.")
                        st.rerun()
                    else:
                        st.info("Nenhuma alteracao para salvar.")
                except Exception as exc:
                    exibir_mensagem_erro(exc)


def pagina_municipios():
    st.title("Municipios")
    with obter_sessao() as session:
        with st.form("form_municipio"):
            nome = st.text_input("Nome do municipio")
            estado = st.text_input("Estado", value="PR", max_chars=2)
            observacao = st.text_area("Observacao", height=80)
            if st.form_submit_button("Adicionar municipio"):
                try:
                    cadastrar_municipio(session, nome, estado, observacao or None)
                    st.success("Municipio cadastrado.")
                except Exception as exc:
                    exibir_mensagem_erro(exc)

        municipios = listar_municipios(session)
        if municipios:
            municipio_acao = st.selectbox(
                "Municipio para alterar",
                municipios,
                format_func=lambda municipio: f"{municipio.id} - {municipio.nome}",
            )
            col1, col2 = st.columns(2)
            with col1:
                if st.button("Ativar municipio"):
                    ativar_desativar_municipio(session, municipio_acao.id, True)
                    st.success("Municipio ativado.")
            with col2:
                if st.button("Desativar municipio"):
                    ativar_desativar_municipio(session, municipio_acao.id, False)
                    st.success("Municipio desativado.")

        filtro = st.radio("Filtro", ["Todos", "Ativos", "Inativos"], horizontal=True)
        municipios = listar_municipios(session)
        if filtro == "Ativos":
            municipios = [municipio for municipio in municipios if municipio.ativo]
        elif filtro == "Inativos":
            municipios = [municipio for municipio in municipios if not municipio.ativo]

        linhas = [
            {
                "id": municipio.id,
                "nome": municipio.nome,
                "estado": municipio.estado,
                "ativo": municipio.ativo,
                "observacao": municipio.observacao or "",
            }
            for municipio in municipios
        ]
        st.caption(
            "Edite os municipios diretamente na tabela e clique em salvar."
        )
        dados_editados = st.data_editor(
            linhas,
            width="stretch",
            hide_index=True,
            num_rows="fixed",
            disabled=["id"],
            column_config={
                "id": st.column_config.NumberColumn("ID"),
                "nome": st.column_config.TextColumn("Nome", required=True),
                "estado": st.column_config.TextColumn("Estado", max_chars=2),
                "ativo": st.column_config.CheckboxColumn("Ativo"),
                "observacao": st.column_config.TextColumn("Observacao"),
            },
            key="tabela_municipios_editavel",
        )
        if st.button("Salvar alteracoes de municipios"):
            try:
                originais = {linha["id"]: linha for linha in linhas}
                alteracoes = 0
                for linha in registros_data_editor(dados_editados):
                    municipio_id = int(linha["id"])
                    original = originais.get(municipio_id)
                    if not original:
                        continue
                    dados = {
                        "nome": _texto_celula(linha.get("nome")),
                        "estado": _texto_celula(linha.get("estado")) or "PR",
                        "ativo": bool(linha.get("ativo")),
                        "observacao": _texto_celula(linha.get("observacao")),
                    }
                    mudou = any(
                        dados[chave] != (original.get(chave) or "")
                        for chave in ("nome", "estado", "observacao")
                    ) or dados["ativo"] != bool(original.get("ativo"))
                    if mudou:
                        repositorios.atualizar_municipio(
                            session,
                            municipio_id,
                            nome=dados["nome"],
                            estado=dados["estado"],
                            ativo=dados["ativo"],
                            observacao=dados["observacao"] or None,
                        )
                        alteracoes += 1
                if alteracoes:
                    st.success(f"Municipios atualizados: {alteracoes}.")
                    st.rerun()
                else:
                    st.info("Nenhuma alteracao para salvar.")
            except Exception as exc:
                exibir_mensagem_erro(exc)


def pagina_temas_palavras():
    st.title("Temas e palavras-chave")
    aba_temas, aba_palavras = st.tabs(["Temas", "Palavras-chave"])

    with obter_sessao() as session:
        with aba_temas:
            temas = listar_temas(session)
            linhas_temas = [
                {
                    "id": tema.id,
                    "excluir": False,
                    "nome": tema.nome,
                    "nome_normalizado": tema.nome_normalizado,
                    "ativo": tema.ativo,
                    "descricao": tema.descricao or "",
                }
                for tema in temas
            ]
            st.caption(
                "Edite, adicione ou marque temas para exclusao diretamente na tabela. "
                "Ao excluir um tema, suas palavras-chave vinculadas tambem serao removidas."
            )
            dados_temas_editados = st.data_editor(
                linhas_temas,
                width="stretch",
                hide_index=True,
                num_rows="dynamic",
                disabled=["id", "nome_normalizado"],
                column_config={
                    "id": st.column_config.NumberColumn("ID"),
                    "excluir": st.column_config.CheckboxColumn("Excluir"),
                    "nome": st.column_config.TextColumn("Nome", required=True),
                    "nome_normalizado": st.column_config.TextColumn(
                        "Nome normalizado",
                    ),
                    "ativo": st.column_config.CheckboxColumn("Ativo"),
                    "descricao": st.column_config.TextColumn("Descricao"),
                },
                key="tabela_temas_editavel",
            )
            if st.button("Salvar tabela de temas", type="primary"):
                try:
                    originais = {linha["id"]: linha for linha in linhas_temas}
                    linhas_editadas = registros_data_editor(dados_temas_editados)
                    ids_presentes = {
                        tema_id
                        for linha in linhas_editadas
                        if (tema_id := _id_inteiro_celula(linha.get("id")))
                    }
                    ids_para_excluir = {
                        tema_id
                        for tema_id in originais
                        if tema_id not in ids_presentes
                    }
                    for linha in linhas_editadas:
                        tema_id = _id_inteiro_celula(linha.get("id"))
                        if tema_id and _bool_celula(linha.get("excluir")):
                            ids_para_excluir.add(tema_id)

                    exclusoes = 0
                    for tema_id in sorted(ids_para_excluir):
                        repositorios.excluir_tema(session, tema_id)
                        exclusoes += 1

                    alteracoes = 0
                    inclusoes = 0
                    for linha in linhas_editadas:
                        tema_id = _id_inteiro_celula(linha.get("id"))
                        if tema_id in ids_para_excluir:
                            continue
                        nome_linha = _texto_celula(linha.get("nome"))
                        descricao_linha = _texto_celula(linha.get("descricao"))
                        if not tema_id and not nome_linha and not descricao_linha:
                            continue
                        dados = {
                            "nome": nome_linha,
                            "descricao": descricao_linha,
                            "ativo": _bool_celula(
                                linha.get("ativo"),
                                padrao=True if not tema_id else False,
                            ),
                        }
                        if not dados["nome"]:
                            raise ValueError("Tema sem nome na tabela.")

                        original = originais.get(tema_id) if tema_id else None
                        if not original:
                            repositorios.criar_tema(
                                session,
                                dados["nome"],
                                dados["descricao"] or None,
                                dados["ativo"],
                            )
                            inclusoes += 1
                            continue

                        mudou = (
                            dados["nome"] != (original.get("nome") or "")
                            or dados["descricao"]
                            != (original.get("descricao") or "")
                            or dados["ativo"] != bool(original.get("ativo"))
                        )
                        if mudou:
                            repositorios.atualizar_tema(
                                session,
                                tema_id,
                                nome=dados["nome"],
                                descricao=dados["descricao"] or None,
                                ativo=dados["ativo"],
                            )
                            alteracoes += 1
                    total = alteracoes + inclusoes + exclusoes
                    if total:
                        st.success(
                            "Tabela de temas salva. "
                            f"Novos: {inclusoes}. Atualizados: {alteracoes}. "
                            f"Excluidos: {exclusoes}."
                        )
                        st.rerun()
                    else:
                        st.info("Nenhuma alteracao para salvar.")
                except Exception as exc:
                    exibir_mensagem_erro(exc)

        with aba_palavras:
            temas = listar_temas(session)
            tema_filtro = st.selectbox(
                "Filtrar por tema",
                [None] + temas,
                format_func=lambda tema: "Todos" if tema is None else tema.nome,
            )
            palavras = listar_palavras_chave(
                session,
                tema_id=tema_filtro.id if tema_filtro else None,
            )
            linhas_palavras = [
                {
                    "id": palavra.id,
                    "excluir": False,
                    "tema": palavra.tema.nome if palavra.tema else "",
                    "termo": palavra.termo,
                    "termo_normalizado": palavra.termo_normalizado,
                    "peso": palavra.peso,
                    "ativo": palavra.ativo,
                    "observacao": palavra.observacao or "",
                }
                for palavra in palavras
            ]
            st.caption(
                "Edite, adicione ou marque palavras-chave para exclusao diretamente "
                "na tabela. Para criar um tema novo, digite o nome dele na coluna Tema."
            )
            dados_palavras_editados = st.data_editor(
                linhas_palavras,
                width="stretch",
                hide_index=True,
                num_rows="dynamic",
                disabled=["id", "termo_normalizado"],
                column_config={
                    "id": st.column_config.NumberColumn("ID"),
                    "excluir": st.column_config.CheckboxColumn("Excluir"),
                    "tema": st.column_config.TextColumn("Tema", required=True),
                    "termo": st.column_config.TextColumn("Termo", required=True),
                    "termo_normalizado": st.column_config.TextColumn(
                        "Termo normalizado",
                    ),
                    "peso": st.column_config.NumberColumn(
                        "Peso",
                        min_value=1,
                        step=1,
                    ),
                    "ativo": st.column_config.CheckboxColumn("Ativa"),
                    "observacao": st.column_config.TextColumn("Observacao"),
                },
                key="tabela_palavras_editavel",
            )
            if st.button("Salvar tabela de palavras-chave", type="primary"):
                try:
                    originais = {linha["id"]: linha for linha in linhas_palavras}
                    linhas_editadas = registros_data_editor(dados_palavras_editados)
                    ids_presentes = {
                        palavra_id
                        for linha in linhas_editadas
                        if (palavra_id := _id_inteiro_celula(linha.get("id")))
                    }
                    ids_para_excluir = {
                        palavra_id
                        for palavra_id in originais
                        if palavra_id not in ids_presentes
                    }
                    for linha in linhas_editadas:
                        palavra_id = _id_inteiro_celula(linha.get("id"))
                        if palavra_id and _bool_celula(linha.get("excluir")):
                            ids_para_excluir.add(palavra_id)

                    exclusoes = 0
                    for palavra_id in sorted(ids_para_excluir):
                        repositorios.excluir_palavra_chave(session, palavra_id)
                        exclusoes += 1

                    def obter_ou_criar_tema_id(nome_tema: str) -> int:
                        tema = repositorios.criar_tema(
                            session,
                            nome_tema,
                            descricao=None,
                            ativo=True,
                        )
                        return int(tema.id)

                    alteracoes = 0
                    inclusoes = 0
                    for linha in linhas_editadas:
                        palavra_id = _id_inteiro_celula(linha.get("id"))
                        if palavra_id in ids_para_excluir:
                            continue
                        tema_nome = _texto_celula(linha.get("tema"))
                        termo_linha = _texto_celula(linha.get("termo"))
                        observacao_linha = _texto_celula(linha.get("observacao"))
                        if (
                            not palavra_id
                            and not tema_nome
                            and not termo_linha
                            and not observacao_linha
                        ):
                            continue
                        if not tema_nome and tema_filtro:
                            tema_nome = tema_filtro.nome
                        dados = {
                            "tema": tema_nome,
                            "termo": termo_linha,
                            "peso": _int_celula(linha.get("peso"), padrao=1),
                            "ativo": _bool_celula(
                                linha.get("ativo"),
                                padrao=True if not palavra_id else False,
                            ),
                            "observacao": observacao_linha,
                        }
                        if not dados["tema"]:
                            raise ValueError("Palavra-chave sem tema na tabela.")
                        if not dados["termo"]:
                            raise ValueError("Palavra-chave sem termo na tabela.")

                        tema_id = obter_ou_criar_tema_id(dados["tema"])
                        original = originais.get(palavra_id) if palavra_id else None
                        if not original:
                            repositorios.criar_palavra_chave(
                                session,
                                tema_id=tema_id,
                                termo=dados["termo"],
                                peso=dados["peso"],
                                ativo=dados["ativo"],
                                observacao=dados["observacao"] or None,
                            )
                            inclusoes += 1
                            continue

                        mudou = (
                            dados["tema"] != (original.get("tema") or "")
                            or dados["termo"] != (original.get("termo") or "")
                            or dados["peso"] != int(original.get("peso") or 1)
                            or dados["ativo"] != bool(original.get("ativo"))
                            or dados["observacao"]
                            != (original.get("observacao") or "")
                        )
                        if mudou:
                            repositorios.atualizar_palavra_chave(
                                session,
                                palavra_id,
                                tema_id=tema_id,
                                termo=dados["termo"],
                                peso=dados["peso"],
                                ativo=dados["ativo"],
                                observacao=dados["observacao"] or None,
                            )
                            alteracoes += 1
                    total = alteracoes + inclusoes + exclusoes
                    if total:
                        st.success(
                            "Tabela de palavras-chave salva. "
                            f"Novas: {inclusoes}. Atualizadas: {alteracoes}. "
                            f"Excluidas: {exclusoes}."
                        )
                        st.rerun()
                    else:
                        st.info("Nenhuma alteracao para salvar.")
                except Exception as exc:
                    exibir_mensagem_erro(exc)


def _consultar_noticias_filtradas(session):
    fonte = seletor_fonte(session, incluir_todas=True)
    municipio = seletor_municipio(session, incluir_todos=True)
    tema = seletor_tema(session, incluir_todos=True)
    palavra = seletor_palavra_chave(session, incluir_todas=True)
    somente_nao_revisadas = st.checkbox("Somente nao revisadas")
    usar_periodo = st.checkbox("Filtrar por periodo")
    data_inicio, data_fim = _periodo_para_datetime(usar_periodo)
    limite = st.number_input(
        "Limite de resultados",
        min_value=1,
        max_value=5000,
        value=100,
    )

    noticias = consultar_noticias(
        session,
        fonte_id=fonte.id if fonte else None,
        municipio=municipio.nome if municipio else None,
        tema=tema.nome if tema else None,
        palavra_chave=palavra.termo if palavra else None,
        data_inicio=data_inicio,
        data_fim=data_fim,
        somente_nao_revisadas=somente_nao_revisadas,
        limite=int(limite),
    )
    return noticias


def _consultar_noticias_relevantes_padrao(session, limite: int = 500):
    """Carrega noticias salvas que nao estao marcadas como irrelevantes."""
    noticias = consultar_noticias(session, limite=limite)
    return [
        noticia
        for noticia in noticias
        if not noticia.url_processada
        or noticia.url_processada.status != "processada_irrelevante"
    ]


def _consultar_noticias_a_validar(session, limite: int = 500):
    """Carrega noticias ainda nao revisadas e nao marcadas como irrelevantes."""
    limite_seguro = max(1, min(limite, 5000))
    noticias = (
        session.query(Noticia)
        .outerjoin(UrlProcessada, Noticia.url_processada_id == UrlProcessada.id)
        .filter(Noticia.revisada.is_(False))
        .filter(
            (UrlProcessada.id.is_(None))
            | (UrlProcessada.status != "processada_irrelevante")
        )
        .order_by(
            Noticia.data_publicacao.desc().nullslast(),
            Noticia.data_coleta.desc().nullslast(),
            Noticia.id.desc(),
        )
        .limit(limite_seguro)
        .all()
    )
    return noticias


def _consultar_textos_nao_irrelevantes_sem_noticia(
    session,
    noticias: list,
    limite: int = 500,
):
    """Carrega textos extraidos ainda nao marcados como irrelevantes."""
    urls_noticias = {noticia.url for noticia in noticias if noticia.url}
    query = (
        session.query(TextoExtraido)
        .join(UrlProcessada, TextoExtraido.url_processada_id == UrlProcessada.id)
        .filter(UrlProcessada.status.in_(["texto_extraido", "processada_relevante"]))
    )
    if urls_noticias:
        query = query.filter(~TextoExtraido.url.in_(urls_noticias))
    return (
        query.order_by(TextoExtraido.created_at.desc())
        .limit(max(1, min(limite, 5000)))
        .all()
    )


def _consultar_itens_nao_irrelevantes_padrao(session, limite: int = 500):
    noticias = _consultar_noticias_relevantes_padrao(session, limite=limite)
    textos = _consultar_textos_nao_irrelevantes_sem_noticia(
        session,
        noticias,
        limite=limite,
    )
    return noticias + textos, noticias


def _consultar_textos_irrelevantes(session):
    """Carrega textos cujas URLs foram classificadas como irrelevantes."""
    return (
        session.query(TextoExtraido)
        .join(UrlProcessada, TextoExtraido.url_processada_id == UrlProcessada.id)
        .filter(UrlProcessada.status == "processada_irrelevante")
        .order_by(TextoExtraido.created_at.desc())
        .all()
    )


def _tabela_textos_irrelevantes(textos: list):
    linhas = []
    for texto in textos:
        url_processada = texto.url_processada
        linhas.append(
            {
                "id": texto.id,
                "data": formatar_data(texto.data_publicacao or texto.created_at),
                "fonte": texto.fonte.nome if texto.fonte else "",
                "subtitulo": texto.subtitulo or texto.titulo or "",
                "resumo": limitar_texto(
                    gerar_resumo_texto(
                        texto.texto_limpo or texto.texto,
                        titulo=texto.titulo,
                        subtitulo=texto.subtitulo,
                    ),
                    220,
                ),
                "url": texto.url,
                "score": 0,
                "irrelevante": True,
                "municipios": "",
                "temas": "",
                "motivo": url_processada.motivo_descarte if url_processada else "",
            }
        )

    return st.data_editor(
        linhas,
        width="stretch",
        hide_index=True,
        num_rows="fixed",
        disabled=[
            "id",
            "data",
            "fonte",
            "subtitulo",
            "resumo",
            "url",
            "score",
            "municipios",
            "temas",
            "motivo",
        ],
        column_config={
            "id": st.column_config.NumberColumn("ID"),
            "data": st.column_config.TextColumn("Data"),
            "fonte": st.column_config.TextColumn("Fonte"),
            "subtitulo": st.column_config.TextColumn(
                "Subtitulo",
                help="Passe o cursor sobre celulas longas para visualizar o conteudo completo.",
            ),
            "resumo": st.column_config.TextColumn("Resumo"),
            "url": st.column_config.TextColumn(
                "URL",
                help="Passe o cursor sobre celulas longas para visualizar a URL completa.",
            ),
            "score": st.column_config.NumberColumn("Score"),
            "irrelevante": st.column_config.CheckboxColumn("Irrelevante"),
            "municipios": st.column_config.TextColumn("Municipios"),
            "temas": st.column_config.TextColumn("Temas"),
            "motivo": st.column_config.TextColumn("Motivo"),
        },
        key="tabela_textos_irrelevantes",
    )


def _salvar_edicoes_irrelevantes_tabela(
    session,
    textos: list,
    dados_editados,
) -> int:
    originais = {texto.id: texto for texto in textos}
    alteracoes = 0

    for linha in registros_data_editor(dados_editados):
        texto_id = _id_inteiro_celula(linha.get("id"))
        if texto_id is None:
            continue
        texto = originais.get(texto_id)
        if not texto:
            continue

        if not _bool_celula(linha.get("irrelevante"), padrao=True):
            salvar_texto_extraido_como_noticia_manual(
                session,
                texto,
                revisada=False,
                subtitulo=texto.subtitulo or texto.titulo or "",
                texto_resumo=limitar_texto(
                    gerar_resumo_texto(
                        texto.texto_limpo or texto.texto,
                        titulo=texto.titulo,
                        subtitulo=texto.subtitulo,
                    ),
                    500,
                ),
                score_relevancia=0,
                observacao="Reclassificada manualmente como relevante.",
            )
            alteracoes += 1

    return alteracoes


def _renderizar_detalhe_noticia(
    detalhe: dict,
    texto_completo_apos_titulo: bool = False,
):
    st.subheader(detalhe["titulo"] or "Noticia sem titulo")

    if texto_completo_apos_titulo:
        st.text_area(
            "Texto completo",
            value=detalhe["texto"] or "",
            height=420,
            key=f"texto_completo_aberto_{detalhe['id']}",
        )

    col1, col2 = st.columns(2)
    with col1:
        st.write(f"Fonte: {detalhe['fonte'] or ''}")
        st.write(f"Tipo: {detalhe['tipo_fonte'] or ''}")
        st.write(f"Orgao oficial: {detalhe['orgao_oficial'] or ''}")
        st.write(f"Autor: {detalhe['autor'] or ''}")
    with col2:
        st.write(f"Publicacao: {formatar_data(detalhe['data_publicacao'])}")
        st.write(f"Coleta: {formatar_data(detalhe['data_coleta'])}")
        st.write(f"Score: {detalhe['score_relevancia']}")
        st.write(f"Revisada: {detalhe['revisada']}")

    if detalhe["url"]:
        st.markdown(f"URL: [{detalhe['url']}]({detalhe['url']})")
        st.link_button("Abrir pagina da noticia", detalhe["url"])
    else:
        st.write("URL: ")

    st.write(f"Municipios: {transformar_lista_para_texto(detalhe['municipios_encontrados'])}")
    st.write(f"Temas: {transformar_lista_para_texto(detalhe['temas_encontrados'])}")
    st.write(
        "Palavras-chave: "
        f"{transformar_lista_para_texto(detalhe['palavras_chave_encontradas'])}"
    )
    st.write(f"Observacao: {detalhe['observacao'] or ''}")
    st.write(detalhe["texto_resumo"] or "")

    if detalhe["ocorrencias"]:
        st.dataframe(detalhe["ocorrencias"], width="stretch", hide_index=True)

    if not texto_completo_apos_titulo:
        with st.expander("Texto completo"):
            st.text_area("Texto", value=detalhe["texto"] or "", height=420)


def _renderizar_area_detalhar_noticia(
    session,
    noticias: list,
    key_prefix: str,
    noticia_id_padrao: int | None = None,
    permitir_marcar_irrelevante: bool = False,
    mostrar_seletor_id: bool = True,
    texto_completo_apos_titulo: bool = False,
):
    st.divider()
    st.subheader("Detalhar noticia")

    if not noticias:
        st.info("Nenhuma noticia disponivel para detalhamento.")
        return

    ids = [noticia.id for noticia in noticias]
    chave_selecao = f"{key_prefix}_noticia_selecionada"
    if noticia_id_padrao in ids:
        valor_padrao = int(noticia_id_padrao)
    elif st.session_state.get(chave_selecao) in ids:
        valor_padrao = int(st.session_state[chave_selecao])
    elif mostrar_seletor_id:
        valor_padrao = int(ids[0])
    else:
        st.info("Clique em uma linha da tabela acima para detalhar a noticia.")
        return

    chave_id = f"{key_prefix}_id_detalhe"
    if st.session_state.get(chave_selecao) != valor_padrao:
        st.session_state[chave_id] = int(valor_padrao)
        st.session_state[chave_selecao] = int(valor_padrao)

    if mostrar_seletor_id:
        noticia_id = st.number_input(
            "ID da noticia",
            min_value=1,
            step=1,
            key=chave_id,
        )
    else:
        noticia_id = int(valor_padrao)
        st.caption(f"Noticia selecionada: {noticia_id}")

    detalhe = detalhar_noticia(session, int(noticia_id))
    if not detalhe:
        st.info("Noticia nao encontrada.")
        return

    _renderizar_detalhe_noticia(
        detalhe,
        texto_completo_apos_titulo=texto_completo_apos_titulo,
    )
    observacao = st.text_area(
        "Observacao",
        value=detalhe["observacao"] or "",
        height=100,
        key=f"{key_prefix}_observacao_{noticia_id}",
    )
    col1, col2 = st.columns(2)
    with col1:
        if st.button(
            "Marcar como revisada / atualizar observacao",
            key=f"{key_prefix}_salvar_revisao",
        ):
            try:
                marcar_noticia_como_revisada(
                    session,
                    int(noticia_id),
                    observacao or None,
                )
                st.success("Noticia atualizada.")
                st.rerun()
            except Exception as exc:
                session.rollback()
                exibir_mensagem_erro(exc)
    with col2:
        if permitir_marcar_irrelevante and st.button(
            "Marcar como irrelevante",
            key=f"{key_prefix}_marcar_irrelevante",
        ):
            try:
                repositorios.marcar_noticia_como_irrelevante(
                    session,
                    int(noticia_id),
                    motivo_descarte="Marcada como irrelevante no detalhe da noticia.",
                )
                st.success("Noticia marcada como irrelevante.")
                st.rerun()
            except Exception as exc:
                session.rollback()
                exibir_mensagem_erro(exc)


def pagina_noticias_relevantes():
    st.title("Validar notícias")
    with obter_sessao() as session:
        try:
            aba_a_validar, aba_relevantes, aba_irrelevantes, aba_pesquisar = st.tabs(
                [
                    "A validar",
                    "Notícias relevantes",
                    "Notícias irrelevantes",
                    "Pesquisar",
                ]
            )

            with aba_a_validar:
                noticias_a_validar = _consultar_noticias_a_validar(session)
                st.write(f"Resultados: {len(noticias_a_validar)}")
                st.caption(
                    "Use a coluna Selecionar, posicionada entre Resumo e URL, "
                    "para carregar o detalhe da noticia abaixo."
                )
                chave_selecao_unica = "aba_a_validar_id_selecionado_unico"
                ids_disponiveis = {noticia.id for noticia in noticias_a_validar}
                if st.session_state.get(chave_selecao_unica) not in ids_disponiveis:
                    st.session_state[chave_selecao_unica] = None

                dados_a_validar_editados = _tabela_noticias_a_validar(
                    noticias_a_validar,
                    key=(
                        "tabela_noticias_a_validar_selecionavel_"
                        f"{st.session_state.get(chave_selecao_unica) or 'nenhuma'}"
                    ),
                    noticia_id_selecionada=st.session_state.get(
                        chave_selecao_unica
                    ),
                )
                noticia_id_selecionada = _sincronizar_selecao_unica_a_validar(
                    dados_a_validar_editados,
                    chave_selecao_unica,
                )
                if st.button("Salvar alterações da tabela A validar"):
                    try:
                        alteracoes = _salvar_edicoes_noticias_tabela(
                            session,
                            noticias_a_validar,
                            dados_a_validar_editados,
                        )
                        if alteracoes:
                            st.success(f"Alteracoes salvas: {alteracoes}.")
                            st.rerun()
                        else:
                            st.info("Nenhuma alteracao para salvar.")
                    except Exception as exc:
                        session.rollback()
                        exibir_mensagem_erro(exc)
                _renderizar_area_detalhar_noticia(
                    session,
                    noticias_a_validar,
                    "aba_a_validar",
                    noticia_id_padrao=noticia_id_selecionada,
                    permitir_marcar_irrelevante=True,
                    mostrar_seletor_id=False,
                    texto_completo_apos_titulo=True,
                )

            with aba_relevantes:
                noticias_relevantes = _consultar_noticias_relevantes_padrao(session)
                st.write(f"Resultados: {len(noticias_relevantes)}")
                dados_relevantes_editados = _tabela_noticias_relevantes(
                    noticias_relevantes,
                    key="tabela_noticias_relevantes_somente_tabela",
                )
                if st.button("Salvar alterações da tabela de relevantes"):
                    try:
                        alteracoes = _salvar_edicoes_noticias_tabela(
                            session,
                            noticias_relevantes,
                            dados_relevantes_editados,
                        )
                        if alteracoes:
                            st.success(f"Alteracoes salvas: {alteracoes}.")
                            st.rerun()
                        else:
                            st.info("Nenhuma alteracao para salvar.")
                    except Exception as exc:
                        session.rollback()
                        exibir_mensagem_erro(exc)

            with aba_irrelevantes:
                textos_irrelevantes = _consultar_textos_irrelevantes(session)
                st.write(f"Resultados: {len(textos_irrelevantes)}")
                dados_irrelevantes_editados = _tabela_textos_irrelevantes(
                    textos_irrelevantes
                )
                if st.button("Salvar alterações da tabela de irrelevantes"):
                    try:
                        alteracoes = _salvar_edicoes_irrelevantes_tabela(
                            session,
                            textos_irrelevantes,
                            dados_irrelevantes_editados,
                        )
                        if alteracoes:
                            st.success(
                                f"Noticias devolvidas para validacao: {alteracoes}."
                            )
                            st.rerun()
                        else:
                            st.info("Nenhuma alteracao para salvar.")
                    except Exception as exc:
                        exibir_mensagem_erro(exc)

            with aba_pesquisar:
                noticias_filtradas = _consultar_noticias_filtradas(session)
                st.write(f"Total de resultados: {len(noticias_filtradas)}")
                _tabela_noticias_relevantes(
                    noticias_filtradas,
                    key="tabela_noticias_pesquisa",
                )
        except Exception as exc:
            exibir_mensagem_erro(exc)


def pagina_detalhar_noticia():
    st.title("Detalhar noticia")
    noticia_id = st.number_input("ID da noticia", min_value=1, step=1)

    with obter_sessao() as session:
        try:
            detalhe = detalhar_noticia(session, int(noticia_id))
            if not detalhe:
                st.info("Noticia nao encontrada.")
                return

            _renderizar_detalhe_noticia(detalhe)
            observacao = st.text_area(
                "Observacao",
                value=detalhe["observacao"] or "",
                height=100,
            )
            if st.button("Marcar como revisada / atualizar observacao"):
                marcar_noticia_como_revisada(
                    session,
                    int(noticia_id),
                    observacao or None,
                )
                st.success("Noticia atualizada.")
        except Exception as exc:
            exibir_mensagem_erro(exc)


def pagina_exportacoes():
    st.title("Exportacoes")
    with obter_sessao() as session:
        try:
            noticias = _consultar_noticias_filtradas(session)
            formato = st.radio("Formato", ["csv", "json", "html"], horizontal=True)
            if st.button("Exportar"):
                if formato == "csv":
                    caminho = exportar_noticias_csv(noticias)
                    conteudo = gerar_csv_noticias_em_memoria(noticias)
                    mime = "text/csv"
                    nome = "noticias_relevantes.csv"
                elif formato == "json":
                    caminho = exportar_noticias_json(noticias)
                    conteudo = gerar_json_noticias_em_memoria(noticias)
                    mime = "application/json"
                    nome = "noticias_relevantes.json"
                else:
                    caminho = exportar_noticias_html(noticias)
                    conteudo = Path(caminho).read_bytes()
                    mime = "text/html"
                    nome = "noticias_relevantes.html"

                st.success(f"Arquivo gerado: {caminho}")
                st.download_button(
                    "Baixar arquivo",
                    data=conteudo,
                    file_name=nome,
                    mime=mime,
                )
        except Exception as exc:
            exibir_mensagem_erro(exc)


def pagina_ajuda():
    st.title("Ajuda")
    st.markdown(
        """
        O sistema monitora fontes regionais e oficiais, coleta URLs candidatas,
        extrai texto e salva apenas noticias que contenham municipio monitorado
        e palavra-chave tematica.

        Fluxo principal:

        1. Coletar links.
        2. Extrair textos.
        3. Validar relevancia.
        4. Consultar ou exportar noticias.

        Comandos CLI principais:

        ```powershell
        python app.py
        python -m cli.monitor_cli coletar-links --fonte "CGN"
        python -m cli.monitor_cli extrair-textos --fonte "CGN" --limite 10
        python -m cli.monitor_cli validar-relevancia --fonte "CGN" --limite 10
        python -m cli.monitor_cli listar-noticias --limite 20
        python -m cli.monitor_cli exportar-noticias --formato csv
        ```

        Use a coleta com moderacao. O sistema nao exige validacao de certificado
        SSL das fontes cadastradas; se ainda houver erro TLS/SSL de conexao, ele
        sera registrado no log e o fluxo seguira com as demais URLs.
        """
    )


def main():
    st.set_page_config(
        page_title="Monitor Noticias",
        page_icon="MN",
        layout="wide",
    )
    aplicar_tema_pf()
    if not renderizar_login_streamlit():
        return

    inicializar_banco_streamlit()
    sincronizar_scheduler_background_streamlit()

    paginas = {
        "Dashboard": pagina_dashboard,
        "Agendamento e logs": renderizar_pagina_agendamento,
        "Validar notícias": pagina_noticias_relevantes,
        "Fontes da notícias": pagina_fontes,
        "Temas e palavras-chave": pagina_temas_palavras,
        "Municípios": pagina_municipios,
        "Painel de consulta": renderizar_painel_consulta,
        "Exportações": pagina_exportacoes,
        "Ajuda": pagina_ajuda,
    }
    paginas_dados_coleta = {
        "Fontes da notícias": pagina_fontes,
        "Temas e palavras-chave": pagina_temas_palavras,
        "Municípios": pagina_municipios,
    }

    if st.session_state.get("pagina_menu") not in paginas:
        st.session_state["pagina_menu"] = "Dashboard"
    if "mostrar_dados_coleta" not in st.session_state:
        st.session_state["mostrar_dados_coleta"] = False

    def botao_menu(rotulo: str, destino: str | None = None) -> None:
        destino_final = destino or rotulo
        ativo = st.session_state.get("pagina_menu") == destino_final
        if st.sidebar.button(
            rotulo,
            key=f"menu_{rotulo}",
            use_container_width=True,
            type="primary" if ativo else "secondary",
        ):
            st.session_state["pagina_menu"] = destino_final

    renderizar_marca_lateral()
    st.sidebar.link_button(
        "Página dinâmica",
        obter_url_pagina_dinamica_autenticada(),
        use_container_width=True,
    )

    st.sidebar.markdown("**Menu**")
    botao_menu("Dashboard")
    botao_menu("Agendamento e logs")
    botao_menu("Validar notícias")

    dados_aberto = bool(st.session_state.get("mostrar_dados_coleta"))
    if st.sidebar.button(
        "Dados para coleta",
        key="menu_dados_para_coleta",
        use_container_width=True,
        type="primary" if dados_aberto else "secondary",
    ):
        st.session_state["mostrar_dados_coleta"] = not dados_aberto
        st.rerun()

    if st.session_state.get("mostrar_dados_coleta"):
        for subpagina in paginas_dados_coleta:
            botao_menu(f"- {subpagina}", destino=subpagina)

    botao_menu("Painel de consulta")
    botao_menu("Exportações")
    botao_menu("Ajuda")
    if obter_config_auth().enabled and st.sidebar.button(
        "Sair",
        key="menu_logout",
        use_container_width=True,
    ):
        st.session_state.clear()
        st.rerun()

    pagina = st.session_state["pagina_menu"]
    paginas[pagina]()


if __name__ == "__main__":
    main()
