from __future__ import annotations

import json
from datetime import date, datetime, time
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

import database.repositories as repositorios
from config.date_filter import converter_para_datetime
from database.models import (
    ExecucaoMonitoramento,
    Fonte,
    MunicipioMonitorado,
    Noticia,
    PalavraChaveMonitorada,
    TemaMonitorado,
    TextoExtraido,
    TipoFonte,
    UrlProcessada,
)
from services.news_service import (
    ResultadoTextoIrrelevante,
    atualizar_revisao_noticia,
    calcular_estatisticas_noticias,
    consultar_noticias,
    consultar_noticias_avancado,
    detalhar_noticia,
    gerar_resumo_texto,
    salvar_texto_extraido_como_noticia_manual,
)
from services.report_service import resumo_banco
from services.event_grouping_service import metadados_noticias
from services.timezone_service import formatar_data_execucao_local


def _iso(valor: Any) -> str | None:
    if valor is None:
        return None
    if hasattr(valor, "isoformat"):
        return valor.isoformat()
    return str(valor)


def _json(valor: str | None, padrao: Any) -> Any:
    if not valor:
        return padrao
    try:
        return json.loads(valor)
    except (TypeError, json.JSONDecodeError):
        return padrao


def _data_filtro(valor: str | date | datetime | None, *, fim: bool = False):
    if valor is None or valor == "":
        return None
    convertido = converter_para_datetime(valor)
    if convertido is None:
        raise ValueError(f"Data invalida: {valor}")
    if fim and isinstance(valor, (str, date)):
        texto = str(valor).strip()
        if isinstance(valor, date) and not isinstance(valor, datetime) or len(texto) == 10:
            return datetime.combine(convertido.date(), time.max)
    return convertido


def _validar_url_http(valor: str, *, campo: str) -> str:
    """Valida somente o esquema sem alterar URLs persistidas existentes."""
    url = (valor or "").strip()
    if not url:
        raise ValueError(f"{campo} nao pode ser vazia.")
    try:
        partes = urlparse(url)
        porta = partes.port
    except ValueError as exc:
        raise ValueError(f"{campo} invalida.") from exc
    if partes.scheme.lower() not in {"http", "https"} or not partes.netloc:
        raise ValueError(f"{campo} deve usar HTTP ou HTTPS.")
    if partes.username or partes.password or porta is not None and not 1 <= porta <= 65535:
        raise ValueError(f"{campo} invalida.")
    return url


def _validar_base_url_fonte(valor: str) -> str:
    url = (valor or "").strip()
    if "://" not in url:
        url = f"https://{url}"
    return _validar_url_http(url, campo="Base URL da fonte")


def serializar_fonte(fonte: Fonte) -> dict[str, Any]:
    return {
        "id": fonte.id,
        "nome": fonte.nome,
        "tipo_fonte": fonte.tipo_fonte,
        "orgao": fonte.orgao,
        "dominio": fonte.dominio,
        "base_url": fonte.base_url,
        "ativo": bool(fonte.ativo),
        "prioridade": fonte.prioridade,
        "confiabilidade_fonte": fonte.confiabilidade_fonte,
        "created_at": _iso(fonte.created_at),
        "updated_at": _iso(fonte.updated_at),
    }


def serializar_tipo_fonte(
    tipo: TipoFonte,
    quantidade_fontes: int = 0,
    quantidade_noticias: int = 0,
) -> dict[str, Any]:
    return {
        "id": tipo.id,
        "nome": tipo.nome,
        "ativo": bool(tipo.ativo),
        "quantidade_fontes": int(quantidade_fontes or 0),
        "quantidade_noticias": int(quantidade_noticias or 0),
    }


def serializar_municipio(item: MunicipioMonitorado) -> dict[str, Any]:
    return {
        "id": item.id,
        "nome": item.nome,
        "nome_normalizado": item.nome_normalizado,
        "estado": item.estado,
        "ativo": bool(item.ativo),
        "observacao": item.observacao,
    }


def serializar_tema(item: TemaMonitorado) -> dict[str, Any]:
    return {
        "id": item.id,
        "nome": item.nome,
        "nome_normalizado": item.nome_normalizado,
        "descricao": item.descricao,
        "ativo": bool(item.ativo),
    }


def serializar_palavra(item: PalavraChaveMonitorada) -> dict[str, Any]:
    return {
        "id": item.id,
        "tema_id": item.tema_id,
        "tema": item.tema.nome if item.tema else None,
        "termo": item.termo,
        "termo_normalizado": item.termo_normalizado,
        "peso": item.peso,
        "ativo": bool(item.ativo),
        "observacao": item.observacao,
    }


def serializar_noticia(
    item: Noticia | ResultadoTextoIrrelevante,
    *,
    incluir_texto: bool = False,
) -> dict[str, Any]:
    somente_leitura = bool(getattr(item, "consulta_somente_leitura", False))
    fonte = getattr(item, "fonte", None)
    data_publicacao = getattr(item, "data_publicacao", None)
    data_coleta = getattr(item, "data_coleta", None)
    texto = getattr(item, "texto", "") or ""
    resumo = getattr(item, "texto_resumo", None) or gerar_resumo_texto(
        texto,
        titulo=getattr(item, "titulo", None),
        subtitulo=getattr(item, "subtitulo", None),
    )
    dados = {
        "id": item.id,
        "slug": getattr(item, "slug", None),
        "fonte_id": getattr(item, "fonte_id", None),
        "fonte": fonte.nome if fonte else None,
        "tipo_fonte": getattr(item, "tipo_fonte", None),
        "orgao_oficial": getattr(item, "orgao_oficial", None),
        "confiabilidade_fonte": getattr(item, "confiabilidade_fonte", None),
        "titulo": getattr(item, "titulo", None),
        "subtitulo": getattr(item, "subtitulo", None),
        "autor": getattr(item, "autor", None),
        "data_publicacao": _iso(data_publicacao),
        "data_coleta": _iso(data_coleta),
        "data_referencia": _iso(data_publicacao or data_coleta),
        "municipios_encontrados": _json(
            getattr(item, "municipios_encontrados", None), []
        ),
        "temas_encontrados": _json(getattr(item, "temas_encontrados", None), {}),
        "palavras_chave_encontradas": _json(
            getattr(item, "palavras_chave_encontradas", None), []
        ),
        "score_relevancia": int(getattr(item, "score_relevancia", 0) or 0),
        "revisada": bool(getattr(item, "revisada", False)),
        "observacao": getattr(item, "observacao", None),
        "url": getattr(item, "url", None),
        "texto_resumo": resumo,
        "somente_leitura": somente_leitura,
        "status": getattr(item, "consulta_status", "processada_relevante"),
    }
    if incluir_texto:
        dados["texto"] = texto
    return dados


def serializar_texto_extraido(
    item: TextoExtraido,
    *,
    incluir_texto: bool = False,
) -> dict[str, Any]:
    url_processada = item.url_processada
    texto = item.texto_limpo or item.texto or ""
    dados = {
        "id": item.id,
        "fonte_id": item.fonte_id,
        "fonte": item.fonte.nome if item.fonte else None,
        "url": item.url,
        "titulo": item.titulo,
        "subtitulo": item.subtitulo,
        "autor": item.autor,
        "data_publicacao": _iso(item.data_publicacao),
        "data_coleta": _iso(item.created_at),
        "texto_resumo": gerar_resumo_texto(
            texto,
            titulo=item.titulo,
            subtitulo=item.subtitulo,
        ),
        "texto_tamanho": item.texto_tamanho or len(texto),
        "metodo_extracao": item.metodo_extracao,
        "status": url_processada.status if url_processada else None,
        "motivo": url_processada.motivo_descarte if url_processada else None,
        "erro": url_processada.erro if url_processada else item.erro_extracao,
        "irrelevante": bool(
            url_processada and url_processada.status == "processada_irrelevante"
        ),
    }
    if incluir_texto:
        dados["texto"] = texto
    return dados


def serializar_execucao(item: ExecucaoMonitoramento, *, detalhe: bool = False):
    dados = {
        "id": item.id,
        "tipo_execucao": item.tipo_execucao,
        "status": item.status,
        "data_inicio": _iso(item.data_inicio),
        "data_inicio_local": formatar_data_execucao_local(item.data_inicio),
        "data_fim": _iso(item.data_fim),
        "data_fim_local": formatar_data_execucao_local(item.data_fim),
        "duracao_segundos": item.duracao_segundos or 0,
        "fontes_processadas": item.fontes_processadas,
        "links_encontrados": item.links_encontrados,
        "links_novos": item.links_novos,
        "links_existentes": item.links_existentes,
        "textos_extraidos": item.textos_extraidos,
        "textos_com_erro": item.textos_com_erro,
        "noticias_relevantes": item.noticias_relevantes,
        "noticias_irrelevantes": item.noticias_irrelevantes,
        "noticias_duplicadas": item.noticias_duplicadas,
        "quantidade_erros": len(_json(item.erros, []) or []),
    }
    if detalhe:
        dados["erros"] = _json(item.erros, [])
        dados["resumo"] = _json(item.resumo_json, {})
    return dados


def obter_dashboard(session: Session) -> dict[str, Any]:
    dados = resumo_banco(session)
    return {
        chave: _iso(valor) if isinstance(valor, (date, datetime)) else valor
        for chave, valor in dados.items()
    }


def obter_opcoes(session: Session) -> dict[str, Any]:
    return {
        "fontes": [serializar_fonte(item) for item in repositorios.listar_todas_fontes(session)],
        "fontes_ativas": [
            serializar_fonte(item) for item in repositorios.listar_fontes_ativas(session)
        ],
        "tipos_fonte": repositorios.listar_tipos_fonte_disponiveis(session),
        "orgaos": repositorios.listar_orgaos_oficiais_disponiveis(session),
        "municipios": [
            serializar_municipio(item)
            for item in repositorios.listar_municipios(session)
        ],
        "municipios_ativos": [
            serializar_municipio(item)
            for item in repositorios.listar_municipios(
                session,
                somente_ativos=True,
            )
        ],
        "temas": [serializar_tema(item) for item in repositorios.listar_temas(session)],
        "temas_ativos": [
            serializar_tema(item)
            for item in repositorios.listar_temas(session, somente_ativos=True)
        ],
        "palavras_chave": [
            serializar_palavra(item)
            for item in repositorios.listar_palavras_chave(session)
        ],
        "palavras_chave_ativas": [
            serializar_palavra(item)
            for item in repositorios.listar_palavras_chave(
                session,
                somente_ativas=True,
            )
        ],
    }


def listar_fontes(session: Session) -> list[dict[str, Any]]:
    return [serializar_fonte(item) for item in repositorios.listar_todas_fontes(session)]


def criar_fonte(session: Session, dados: dict[str, Any]) -> dict[str, Any]:
    dados = dict(dados)
    dados["base_url"] = _validar_base_url_fonte(dados.get("base_url", ""))
    return serializar_fonte(repositorios.criar_fonte(session, dados))


def atualizar_fonte(session: Session, fonte_id: int, dados: dict[str, Any]):
    dados = dict(dados)
    dados["base_url"] = _validar_base_url_fonte(dados.get("base_url", ""))
    fonte = repositorios.atualizar_fonte(session, fonte_id=fonte_id, **dados)
    return serializar_fonte(fonte)


def alterar_status_fonte(session: Session, fonte_id: int, ativo: bool):
    fonte = (
        repositorios.ativar_fonte(session, fonte_id)
        if ativo
        else repositorios.desativar_fonte(session, fonte_id)
    )
    return serializar_fonte(fonte)


def listar_tipos_fonte(session: Session) -> list[dict[str, Any]]:
    tipos = repositorios.listar_tipos_fonte_catalogo(session)
    contagem_fontes = dict(
        session.query(Fonte.tipo_fonte, func.count(Fonte.id))
        .group_by(Fonte.tipo_fonte)
        .all()
    )
    contagem_noticias = dict(
        session.query(Noticia.tipo_fonte, func.count(Noticia.id))
        .group_by(Noticia.tipo_fonte)
        .all()
    )
    return [
        serializar_tipo_fonte(
            item,
            contagem_fontes.get(item.nome, 0),
            contagem_noticias.get(item.nome, 0),
        )
        for item in tipos
    ]


def criar_tipo_fonte(session: Session, nome: str, ativo: bool):
    return serializar_tipo_fonte(repositorios.criar_tipo_fonte(session, nome, ativo))


def atualizar_tipo_fonte(session: Session, tipo_id: int, nome: str, ativo: bool):
    return serializar_tipo_fonte(
        repositorios.atualizar_tipo_fonte(session, tipo_id, nome, ativo)
    )


def listar_municipios(
    session: Session,
    status: str = "todos",
) -> list[dict[str, Any]]:
    itens = repositorios.listar_municipios(session)
    if status == "ativos":
        itens = [item for item in itens if item.ativo]
    elif status == "inativos":
        itens = [item for item in itens if not item.ativo]
    elif status != "todos":
        raise ValueError("Status de filtro invalido. Use todos, ativos ou inativos.")
    return [serializar_municipio(item) for item in itens]


def criar_municipio(session: Session, dados: dict[str, Any]):
    return serializar_municipio(repositorios.criar_municipio(session, **dados))


def atualizar_municipio(session: Session, municipio_id: int, dados: dict[str, Any]):
    return serializar_municipio(
        repositorios.atualizar_municipio(session, municipio_id, **dados)
    )


def alterar_status_municipio(session: Session, municipio_id: int, ativo: bool):
    item = (
        repositorios.ativar_municipio(session, municipio_id)
        if ativo
        else repositorios.desativar_municipio(session, municipio_id)
    )
    return serializar_municipio(item)


def listar_temas(session: Session, somente_ativos: bool = False):
    return [
        serializar_tema(item)
        for item in repositorios.listar_temas(session, somente_ativos=somente_ativos)
    ]


def criar_tema(session: Session, dados: dict[str, Any]):
    return serializar_tema(repositorios.criar_tema(session, **dados))


def atualizar_tema(session: Session, tema_id: int, dados: dict[str, Any]):
    return serializar_tema(repositorios.atualizar_tema(session, tema_id, **dados))


def excluir_tema(session: Session, tema_id: int) -> None:
    repositorios.excluir_tema(session, tema_id)


def listar_palavras(
    session: Session,
    tema_id: int | None = None,
    somente_ativas: bool = False,
):
    return [
        serializar_palavra(item)
        for item in repositorios.listar_palavras_chave(
            session,
            tema_id=tema_id,
            somente_ativas=somente_ativas,
        )
    ]


def _resolver_tema(session: Session, tema_id: int | None, tema: str | None):
    if tema_id is not None:
        item = session.get(TemaMonitorado, tema_id)
        if not item:
            raise ValueError(f"Tema nao encontrado: {tema_id}")
        return item
    nome = (tema or "").strip()
    if not nome:
        raise ValueError("Informe tema_id ou o nome do tema.")
    return repositorios.criar_tema(session, nome=nome, ativo=True)


def criar_palavra(session: Session, dados: dict[str, Any]):
    tema = _resolver_tema(session, dados.pop("tema_id", None), dados.pop("tema", None))
    return serializar_palavra(
        repositorios.criar_palavra_chave(session, tema_id=tema.id, **dados)
    )


def atualizar_palavra(session: Session, palavra_id: int, dados: dict[str, Any]):
    tema = _resolver_tema(session, dados.pop("tema_id", None), dados.pop("tema", None))
    return serializar_palavra(
        repositorios.atualizar_palavra_chave(
            session,
            palavra_id=palavra_id,
            tema_id=tema.id,
            **dados,
        )
    )


def excluir_palavra(session: Session, palavra_id: int) -> None:
    repositorios.excluir_palavra_chave(session, palavra_id)


def obter_fila_validacao(session: Session, limite: int = 500, incluir_coberturas: bool = False):
    limite_seguro = max(1, min(int(limite), 5000))
    noticias = (
        session.query(Noticia)
        .outerjoin(UrlProcessada, Noticia.url_processada_id == UrlProcessada.id)
        .filter(Noticia.revisada.is_(False))
        .filter(or_(UrlProcessada.id.is_(None), UrlProcessada.status != "processada_irrelevante"))
        .order_by(
            Noticia.data_publicacao.desc().nullslast(),
            Noticia.data_coleta.desc().nullslast(),
            Noticia.id.desc(),
        )
        .all()
    )
    metadados = metadados_noticias(session, noticias)
    grupos = set()
    itens = []
    agrupadas = 0
    for item in noticias:
        evento = metadados.get(item.id, {})
        raiz = evento.get("principal_texto_id")
        repetida = raiz and (raiz in grupos or evento.get("tem_revisada"))
        if repetida:
            agrupadas += 1
        if incluir_coberturas or not repetida:
            itens.append({**serializar_noticia(item), "acontecimento": evento})
        if raiz:
            grupos.add(raiz)
    return {"items": itens[:limite_seguro], "total": len(itens),
            "total_noticias": len(noticias), "coberturas_agrupadas": agrupadas}


def listar_noticias_pendentes_validacao(session: Session, limite: int = 500):
    return obter_fila_validacao(session, limite)["items"]


def listar_noticias_relevantes_validacao(session: Session, limite: int = 500):
    noticias = consultar_noticias(session, limite=max(1, min(int(limite), 5000)))
    noticias = [
        item
        for item in noticias
        if not item.url_processada
        or item.url_processada.status != "processada_irrelevante"
    ]
    eventos = metadados_noticias(session, noticias)
    return [{**serializar_noticia(item), "acontecimento": eventos.get(item.id, {})} for item in noticias]


def listar_textos_irrelevantes(session: Session, limite: int = 5000):
    textos = (
        session.query(TextoExtraido)
        .join(UrlProcessada, TextoExtraido.url_processada_id == UrlProcessada.id)
        .filter(UrlProcessada.status == "processada_irrelevante")
        .order_by(TextoExtraido.created_at.desc())
        .limit(max(1, min(int(limite), 5000)))
        .all()
    )
    return [serializar_texto_extraido(item) for item in textos]


def pesquisar_noticias(
    session: Session,
    *,
    texto_livre: str | None = None,
    fonte_id: int | None = None,
    tipo_fonte: str | None = None,
    orgao_oficial: str | None = None,
    municipio: str | None = None,
    tema: str | None = None,
    palavra_chave: str | None = None,
    revisada: bool | None = None,
    data_inicio: str | date | datetime | None = None,
    data_fim: str | date | datetime | None = None,
    score_minimo: int | None = None,
    limite: int = 100,
    incluir_irrelevantes: bool = True,
    incluir_texto: bool = False,
) -> dict[str, Any]:
    itens = consultar_noticias_avancado(
        session,
        texto_livre=texto_livre,
        fonte_id=fonte_id,
        tipo_fonte=tipo_fonte,
        orgao_oficial=orgao_oficial,
        municipio=municipio,
        tema=tema,
        palavra_chave=palavra_chave,
        revisada=revisada,
        data_inicio=_data_filtro(data_inicio),
        data_fim=_data_filtro(data_fim, fim=True),
        score_minimo=score_minimo,
        limite=limite,
        incluir_irrelevantes=incluir_irrelevantes,
    )
    return {
        "total": len(itens),
        "items": [
            serializar_noticia(item, incluir_texto=incluir_texto) for item in itens
        ],
        "estatisticas": calcular_estatisticas_noticias(itens),
    }


def obter_itens_exportacao(session: Session, filtros: dict[str, Any]):
    revisada = filtros.get("revisada")
    if filtros.get("somente_nao_revisadas"):
        if revisada is True:
            raise ValueError(
                "Os filtros revisada=true e somente_nao_revisadas=true sao incompatíveis."
            )
        revisada = False
    return consultar_noticias_avancado(
        session,
        texto_livre=filtros.get("texto_livre"),
        fonte_id=filtros.get("fonte_id"),
        tipo_fonte=filtros.get("tipo_fonte"),
        orgao_oficial=filtros.get("orgao_oficial"),
        municipio=filtros.get("municipio"),
        tema=filtros.get("tema"),
        palavra_chave=filtros.get("palavra_chave"),
        revisada=revisada,
        data_inicio=_data_filtro(filtros.get("data_inicio")),
        data_fim=_data_filtro(filtros.get("data_fim"), fim=True),
        score_minimo=filtros.get("score_minimo"),
        limite=filtros.get("limite", 1000),
        incluir_irrelevantes=bool(filtros.get("incluir_irrelevantes", False)),
    )


def obter_detalhe_noticia(session: Session, noticia_id: int):
    dados = detalhar_noticia(session, noticia_id)
    if not dados:
        raise ValueError(f"Noticia nao encontrada: {noticia_id}")
    return {
        chave: _iso(valor) if isinstance(valor, (date, datetime)) else valor
        for chave, valor in dados.items()
    }


def editar_noticia(session: Session, noticia_id: int, dados: dict[str, Any]):
    dados = dict(dados)
    if "url" in dados:
        dados["url"] = _validar_url_http(dados["url"], campo="URL da noticia")
    noticia = repositorios.atualizar_noticia_basica(session, noticia_id, **dados)
    return serializar_noticia(noticia, incluir_texto=True)


def revisar_noticia(
    session: Session,
    noticia_id: int,
    revisada: bool,
    observacao: str | None,
):
    return serializar_noticia(
        atualizar_revisao_noticia(session, noticia_id, revisada, observacao),
        incluir_texto=True,
    )


def marcar_irrelevante(session: Session, noticia_id: int, motivo: str | None):
    return repositorios.marcar_noticia_como_irrelevante(
        session,
        noticia_id,
        motivo_descarte=motivo,
    )


def reclassificar_texto(
    session: Session,
    texto_id: int,
    *,
    revisada: bool = False,
    subtitulo: str | None = None,
    score_relevancia: int = 0,
    observacao: str | None = None,
):
    texto = session.get(TextoExtraido, texto_id)
    if not texto:
        raise ValueError(f"Texto extraido nao encontrado: {texto_id}")
    noticia = salvar_texto_extraido_como_noticia_manual(
        session,
        texto,
        revisada=revisada,
        subtitulo=subtitulo if subtitulo is not None else texto.subtitulo or texto.titulo or "",
        score_relevancia=score_relevancia,
        observacao=observacao or "Reclassificada manualmente como relevante.",
    )
    return serializar_noticia(noticia, incluir_texto=True)


def listar_execucoes(
    session: Session,
    limite: int = 50,
    tipo_execucao: str | None = None,
    status: str | None = None,
):
    return [
        serializar_execucao(item)
        for item in repositorios.listar_execucoes_monitoramento(
            session,
            limite=limite,
            tipo_execucao=tipo_execucao,
            status=status,
        )
    ]


def obter_execucao(session: Session, execucao_id: int):
    item = repositorios.obter_execucao_monitoramento_por_id(session, execucao_id)
    if not item:
        raise ValueError(f"Execucao nao encontrada: {execucao_id}")
    return serializar_execucao(item, detalhe=True)
