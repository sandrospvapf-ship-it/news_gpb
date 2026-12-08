from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from database.models import ExecucaoMonitoramento, Noticia, TextoExtraido, UrlProcessada, VinculoAcontecimento, Fonte
from services.summary_service import gerar_resumo_extrativo
from services.event_grouping_service import filtrar_publicacoes_revisadas
from services.timezone_service import formatar_data_execucao_local


def _carregar_json(valor: str | None):
    if not valor:
        return []
    try:
        return json.loads(valor)
    except json.JSONDecodeError:
        return valor


def _texto_municipios(valor: str | None) -> str:
    dados = _carregar_json(valor)
    if not dados:
        return ""
    if isinstance(dados, list):
        nomes = []
        for item in dados:
            nome = (
                item.get("nome") or item.get("termo_encontrado")
                if isinstance(item, dict)
                else str(item)
            )
            if nome:
                nomes.append(str(nome))
        return ", ".join(dict.fromkeys(nomes))
    return str(dados)


def _texto_palavras_chave(valor: str | None) -> str:
    dados = _carregar_json(valor)
    if not dados:
        return ""
    termos: list[str] = []
    if isinstance(dados, list):
        itens = dados
    elif isinstance(dados, dict):
        itens = []
        for tema, valores in dados.items():
            if isinstance(valores, list):
                itens.extend(valores)
            elif valores:
                itens.append(tema)
    else:
        itens = [dados]
    for item in itens:
        termo = (
            item.get("termo") or item.get("termo_encontrado")
            if isinstance(item, dict)
            else str(item)
        )
        if termo:
            termos.append(str(termo))
    return ", ".join(dict.fromkeys(termos))


def _url_segura(url: str | None) -> str:
    valor = (url or "").strip()
    partes = urlparse(valor)
    return valor if partes.scheme in {"http", "https"} and partes.netloc else "#"


def _termos_filtro(valor: str | None, *chaves: str) -> list[str]:
    dados = _carregar_json(valor)
    if isinstance(dados, dict):
        return [str(termo) for termo, itens in dados.items() if itens]
    if not isinstance(dados, list):
        return [str(dados)] if dados else []
    termos = []
    for item in dados:
        termo = next((item[chave] for chave in chaves if item.get(chave)), "") if isinstance(item, dict) else item
        if termo:
            termos.append(str(termo))
    return list(dict.fromkeys(termos))


def _data_referencia(noticia: Noticia) -> datetime | None:
    if noticia.data_publicacao:
        return noticia.data_publicacao
    if noticia.texto_extraido and noticia.texto_extraido.data_publicacao:
        return noticia.texto_extraido.data_publicacao
    if noticia.texto_extraido and noticia.texto_extraido.created_at:
        return noticia.texto_extraido.created_at
    return noticia.data_coleta


def _ultima_validacao(session: Session) -> str:
    execucoes = (
        session.query(ExecucaoMonitoramento)
        .filter(ExecucaoMonitoramento.data_fim.isnot(None))
        .order_by(ExecucaoMonitoramento.data_fim.desc())
        .limit(100)
        .all()
    )
    for execucao in execucoes:
        try:
            resumo = json.loads(execucao.resumo_json or "{}")
        except json.JSONDecodeError:
            continue
        validacao = resumo.get("validacao")
        if isinstance(validacao, dict) and "total_processados" in validacao:
            return formatar_data_execucao_local(execucao.data_fim)
    return "Nenhuma validacao registrada"


def _serializar(noticia: Noticia, limite_30_dias: datetime) -> dict[str, Any]:
    data_referencia = _data_referencia(noticia)
    filtros = {
        "municipio": _termos_filtro(noticia.municipios_encontrados, "nome", "termo_encontrado"),
        "tema": _termos_filtro(noticia.temas_encontrados, "nome", "tema"),
        "palavra_chave": _termos_filtro(noticia.palavras_chave_encontradas, "termo", "termo_encontrado"),
    }
    for ocorrencia in noticia.ocorrencias:
        termos = filtros.get(ocorrencia.tipo_ocorrencia)
        if termos is not None and ocorrencia.termo and ocorrencia.termo not in termos:
            termos.append(ocorrencia.termo)
    resumo = (
        noticia.texto_resumo
        or gerar_resumo_extrativo(
            noticia.texto,
            titulo=noticia.titulo,
            subtitulo=noticia.subtitulo,
            limite=500,
        )
        or noticia.subtitulo
        or noticia.titulo
        or ""
    )
    return {
        "id": noticia.id,
        "slug": noticia.slug,
        "data": data_referencia.strftime("%d/%m/%Y") if data_referencia else "",
        "data_iso": data_referencia.isoformat() if data_referencia else "",
        "ultimos_30_dias": bool(data_referencia and data_referencia >= limite_30_dias),
        "titulo": noticia.titulo or noticia.subtitulo or "Sem titulo",
        "subtitulo": noticia.subtitulo or noticia.titulo or "",
        "resumo": resumo,
        "texto": resumo,
        "texto_completo": noticia.texto or "",
        "cidade": _texto_municipios(noticia.municipios_encontrados),
        "fonte": noticia.fonte.nome if noticia.fonte else "",
        "tipo_fonte": noticia.tipo_fonte or "nao_informado",
        "filtros": filtros,
        "palavras_chave": _texto_palavras_chave(noticia.palavras_chave_encontradas),
        "url": _url_segura(noticia.url),
    }


def _outras_fontes(session: Session, noticias) -> dict:
    ids = {n.texto_extraido_id for n in noticias if n.texto_extraido_id}
    if not ids:
        return {}
    vinculos = session.query(VinculoAcontecimento).filter(
        VinculoAcontecimento.texto_id.in_(ids), VinculoAcontecimento.tipo == "duplicada").all()
    raizes_por_texto = {v.texto_id: v.principal_texto_id for v in vinculos}
    raizes = {raizes_por_texto.get(i, i) for i in ids}
    membros = session.query(VinculoAcontecimento.texto_id, VinculoAcontecimento.principal_texto_id).filter(
        VinculoAcontecimento.principal_texto_id.in_(raizes), VinculoAcontecimento.tipo == "duplicada").all()
    grupos = {raiz: raiz for raiz in raizes}
    grupos.update({m.texto_id: m.principal_texto_id for m in membros})
    coberturas = (session.query(TextoExtraido.id, TextoExtraido.fonte_id, TextoExtraido.url,
                               TextoExtraido.titulo, Fonte.nome.label("fonte"))
        .join(Fonte, Fonte.id == TextoExtraido.fonte_id)
        .join(UrlProcessada, UrlProcessada.id == TextoExtraido.url_processada_id)
        .filter(TextoExtraido.id.in_(grupos), UrlProcessada.status == "processada_relevante")
        .order_by(TextoExtraido.data_publicacao.desc().nullslast(), TextoExtraido.id.desc()).all())
    por_grupo = {}
    for c in coberturas:
        por_grupo.setdefault(grupos[c.id], []).append(c)
    resultado = {}
    for n in noticias:
        fontes = {}
        raiz = raizes_por_texto.get(n.texto_extraido_id, n.texto_extraido_id)
        for c in por_grupo.get(raiz, []):
            url = _url_segura(c.url)
            if c.fonte_id == n.fonte_id or url in {"#", n.url} or c.fonte_id in fontes:
                continue
            fontes[c.fonte_id] = {"fonte": c.fonte, "url": url, "titulo": c.titulo}
        resultado[n.id] = sorted(fontes.values(), key=lambda item: item["fonte"].casefold())
    return resultado


def listar_noticias_revisadas(session: Session, *, admin: bool = False):
    limite_30_dias = datetime.utcnow() - timedelta(days=30)
    noticias = (
        filtrar_publicacoes_revisadas(session.query(Noticia))
        .options(selectinload(Noticia.ocorrencias))
        .filter(Noticia.revisada.is_(True))
        .order_by(
            func.coalesce(Noticia.data_publicacao, Noticia.data_coleta).desc(),
            Noticia.id.desc(),
        )
        .all()
    )
    fontes = _outras_fontes(session, noticias)
    itens = [{**_serializar(item, limite_30_dias), "outras_fontes": fontes.get(item.id, [])} for item in noticias]
    return {
        "ultima_validacao_em": _ultima_validacao(session),
        "total": len(itens),
        "admin": admin,
        "noticias": itens,
    }


def obter_noticia_revisada(
    session: Session,
    identificador: int | str,
    *,
    admin: bool = False,
):
    limite_30_dias = datetime.utcnow() - timedelta(days=30)
    query = filtrar_publicacoes_revisadas(session.query(Noticia)).filter(Noticia.revisada.is_(True))
    if isinstance(identificador, int) or str(identificador).isdigit():
        query = query.filter(Noticia.id == int(identificador))
    else:
        query = query.filter(Noticia.slug == str(identificador))
    noticia = query.first()
    if not noticia:
        return None
    return {
        "ultima_validacao_em": _ultima_validacao(session),
        "admin": admin,
        "noticia": {**_serializar(noticia, limite_30_dias),
                    "outras_fontes": _outras_fontes(session, [noticia]).get(noticia.id, [])},
    }
