"""Agrupa coberturas com evidencias conservadoras, sem servicos externos.

Datas de publicacao diferentes sao permitidas. Apenas repeticoes de alta
confianca saem da fila compacta; sugestoes e desdobramentos ficam visiveis.
"""
from __future__ import annotations

import math
import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import or_, func, inspect
from sqlalchemy.orm import Session, joinedload

from database.models import MunicipioMonitorado, Noticia, TextoExtraido, UrlProcessada, VinculoAcontecimento, PublicacaoAcontecimento
from validators.text_normalizer import normalizar_texto

JANELA_DIAS = 30
JANELA_OPERACAO_DIAS = 180
STOP = set("a ao aos as o os de da das do dos e em no nos na nas um uma uns umas para por com que se foi foram sera ser sao esta este nesta neste apos durante entre mais como pela pelo pelos pelas sobre ate ja seu sua seus suas nesta nesta feira segunda terca quarta quinta sexta sabado domingo policia militar civil parana pr policias reportagem redacao publicado atualizada atualizado noticia noticias".split())
GENERICO = set("Polícia Militar Civil Paraná Ministério Público Federal Justiça Operação Secretaria Prefeitura Governo Estado Brasil Guarapuava Pato Branco".split())
CORTE = re.compile(r"\b(?:ARTIGOS RELACIONADOS|LEIA TAMBÉM|DEIXE UMA RESPOSTA|VEJA TAMBÉM)\b", re.I)


@dataclass(frozen=True)
class Perfil:
    titulo: frozenset
    termos: Counter
    locais: frozenset
    nomes: frozenset
    numeros: frozenset
    datas: frozenset
    fases: frozenset
    corpo: str
    hash_corpo: str
    publicado: object


def _tokens(texto):
    return [w for w in normalizar_texto(texto).split() if len(w) > 2 and w not in STOP]


def criar_perfil(item, municipios) -> Perfil:
    corpo_original = CORTE.split(item.texto_limpo or item.texto or "", maxsplit=1)[0]
    hash_corpo = hashlib.sha256(re.sub(r"\s+", " ", corpo_original).strip().encode("utf-8")).hexdigest()
    # O inicio recebe prioridade; listas de rodape nao devem definir o fato.
    entrada = f"{item.titulo or ''} {item.subtitulo or ''} {corpo_original[:1800]}"
    normal = normalizar_texto(entrada)
    locais = frozenset(m for m in municipios if re.search(rf"(?<!\w){re.escape(m)}(?!\w)", normal))
    nomes = set()
    for nome in re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿ]+(?:\s+(?:d[aeo]s?\s+)?[A-ZÀ-Ý][a-zà-ÿ]+){1,3}", entrada):
        palavras = [w for w in nome.split() if w not in GENERICO]
        if len(palavras) >= 2:
            nomes.add(normalizar_texto(" ".join(palavras)))
    for operacao in re.findall(r"(?i:opera[cç][aã]o)\s+[\"“]?([A-ZÀ-Ý][\wÀ-ÿ]+(?:\s+[A-ZÀ-Ý][\wÀ-ÿ]+){0,2})", entrada):
        nomes.add("operacao " + normalizar_texto(operacao))
    numeros = frozenset(re.findall(r"\b\d+(?:[.,]\d+)?\s*(?:kg|quilos?|toneladas?|milhoes?|mil|mandados?|armas?|presos?|cigarros?)\b", normal))
    datas = frozenset(re.findall(r"\b\d{1,2}/\d{1,2}/\d{4}\b", normal))
    titulo = normalizar_texto(item.titulo or "")
    fases = set()
    for fase, padrao in {
        "investigacao": r"\b(?:investiga(?:m|r|cao|coes)?|deflagra\w*|cumpre\w*|apreende\w*|prende\w*)\b",
        "denuncia": r"\b(?:denunciad\w*|denuncia(?:m)?|indiciad\w*)\b",
        "julgamento": r"\b(?:condenad\w*|absolvid\w*|condena|absolve|sentenca)\b",
        "soltura": r"\b(?:soltura|solto\w*|libertad\w*|revoga\w*)\b",
        "defesa": r"\b(?:defesa|contesta\w*|pronuncia\w*)\b",
        "cautelar": r"\b(?:afasta\w*|afastamento)\b",
    }.items():
        if re.search(padrao, titulo):
            fases.add(fase)
    return Perfil(frozenset(_tokens(item.titulo or "")), Counter(_tokens(entrada)), locais,
                  frozenset(nomes), numeros, datas, frozenset(fases), normalizar_texto(corpo_original[:5000]), hash_corpo, item.data_publicacao)


def _cosine(a, b):
    denominador = math.sqrt(sum(v*v for v in a.values()) * sum(v*v for v in b.values()))
    return sum(v*b.get(k, 0) for k, v in a.items()) / denominador if denominador else 0


def comparar_perfis(a: Perfil, b: Perfil):
    """Retorna (tipo, percentual, explicacao), ou None sem evidencia suficiente."""
    if min(len(a.corpo), len(b.corpo)) < 120:
        return None
    fases_distintas = bool((a.fases ^ b.fases) & {"denuncia", "julgamento", "soltura", "defesa", "cautelar"})
    datas_distintas = bool(a.datas and b.datas and a.datas != b.datas)
    numeros_distintos = bool(a.numeros and b.numeros and a.numeros != b.numeros)
    if a.hash_corpo == b.hash_corpo and not fases_distintas and not datas_distintas and not numeros_distintos:
        return "duplicada", 100, "Corpo da reportagem idêntico, após normalizar espaços e acentos."
    comuns = a.titulo & b.titulo
    titulo = len(comuns) / max(1, len(a.titulo | b.titulo))
    corpo = _cosine(a.termos, b.termos)
    locais = a.locais & b.locais
    nomes = a.nomes & b.nomes
    numeros = a.numeros & b.numeros
    datas = a.datas & b.datas
    # Mesmo municipio ou assunto nao basta para afirmar que e o mesmo fato.
    if not nomes and not locais:
        return None
    if len(comuns) < 3 and not nomes:
        return None
    if corpo < .48 or (titulo < .18 and not nomes):
        return None
    score = round(100 * (.35*titulo + .65*corpo))
    evidencias = []
    if locais:
        evidencias.append("local: " + ", ".join(sorted(locais)))
    if nomes:
        evidencias.append("nomes/operação: " + ", ".join(sorted(nomes)))
    if numeros:
        evidencias.append("quantidades: " + ", ".join(sorted(numeros)))
    motivo = "; ".join(evidencias) + f"; semelhança textual {round(corpo*100)}%."
    if fases_distintas:
        return "desdobramento", score, "Etapas diferentes do caso; " + motivo
    # Sem data do fato, exigimos publicacoes proximas para ocultar automaticamente.
    distancia = abs((a.publicado - b.publicado).total_seconds()) / 86400 if a.publicado and b.publicado else None
    datas_seguras = bool(datas) or (distancia is not None and distancia <= 7)
    ancoras = bool(nomes and locais) or bool(numeros and locais) or bool(nomes and numeros)
    if (corpo >= .88 and titulo >= .55 and ancoras and datas_seguras
            and not datas_distintas and not numeros_distintos):
        return "duplicada", score, "Alta semelhança e identificadores coincidentes; " + motivo
    if score >= 42 and (nomes or titulo >= .35):
        return "sugestao", score, "Conferir se é o mesmo fato; " + motivo
    return None


def agrupar_texto(session: Session, texto: TextoExtraido, *, persistir: bool = True):
    """Persiste um vinculo idempotente. Uma separacao manual nunca e refeita."""
    tabela_existe = persistir or session.info.setdefault("tabela_acontecimentos", inspect(session.get_bind()).has_table("vinculos_acontecimentos"))
    existente = session.get(VinculoAcontecimento, texto.id) if tabela_existe else None
    if existente:
        return existente
    municipios = [r[0] for r in session.query(MunicipioMonitorado.nome_normalizado).filter_by(ativo=True)]
    perfil = criar_perfil(texto, municipios)
    referencia = texto.data_publicacao or texto.created_at
    janela = JANELA_OPERACAO_DIAS if any(n.startswith("operacao ") for n in perfil.nomes) else JANELA_DIAS
    data_candidata = func.coalesce(TextoExtraido.data_publicacao, TextoExtraido.created_at)
    candidatos = (session.query(TextoExtraido)
        .join(UrlProcessada, TextoExtraido.url_processada_id == UrlProcessada.id)
        .filter(TextoExtraido.id != texto.id, TextoExtraido.id < texto.id)
        .filter(UrlProcessada.status.in_(["texto_extraido", "processada_relevante"]))
        .filter(or_(TextoExtraido.hash_conteudo == texto.hash_conteudo,
                    data_candidata.between(referencia-timedelta(days=janela), referencia+timedelta(days=janela))))
        .with_entities(TextoExtraido.id, TextoExtraido.titulo, TextoExtraido.hash_conteudo)
        .order_by(TextoExtraido.id.desc()).all())
    # Compara titulos leves antes de carregar corpos; limita o custo por extracao.
    candidatos = sorted(candidatos, key=lambda c: (
        c.hash_conteudo == texto.hash_conteudo,
        len(perfil.titulo & set(_tokens(c.titulo or ""))) / max(1, len(perfil.titulo | set(_tokens(c.titulo or "")))),
        c.id,
    ), reverse=True)
    ids = [c.id for c in candidatos if c.hash_conteudo == texto.hash_conteudo
           or len(perfil.titulo & set(_tokens(c.titulo or ""))) >= 2][:150]
    candidatos = session.query(TextoExtraido).filter(TextoExtraido.id.in_(ids)).all() if ids else []
    melhor = None
    cache = session.info.setdefault("perfis_acontecimentos", {})
    def perfil_candidato(item):
        chave = (item.id, item.updated_at, tuple(municipios))
        if chave not in cache:
            cache[chave] = criar_perfil(item, municipios)
        return cache[chave]
    for candidato in candidatos:
        resultado = comparar_perfis(perfil, perfil_candidato(candidato))
        if resultado and (melhor is None or (resultado[0] == "duplicada", resultado[1]) > (melhor[1][0] == "duplicada", melhor[1][1])):
            melhor = candidato, resultado
    if not melhor:
        return None
    candidato, (tipo, score, motivo) = melhor
    # Nao propagamos semelhança por cadeias: cada repeticao compara com a raiz.
    vinculo = session.get(VinculoAcontecimento, candidato.id) if tabela_existe else None
    if vinculo and vinculo.tipo == "duplicada":
        raiz = session.get(TextoExtraido, vinculo.principal_texto_id)
        direto = comparar_perfis(perfil, perfil_candidato(raiz))
        if not direto or direto[0] != "duplicada":
            tipo = "sugestao"
        else:
            candidato = raiz
            tipo, score, motivo = direto
    item = VinculoAcontecimento(texto_id=texto.id, principal_texto_id=candidato.id,
                               tipo=tipo, similaridade=score, motivo=motivo)
    if persistir:
        session.add(item)
        session.commit()
    return item


def metadados_noticias(session: Session, noticias):
    """Consulta em lote; representantes e coberturas nao herdam revisao."""
    ids = {n.texto_extraido_id for n in noticias if n.texto_extraido_id}
    if not ids:
        return {}
    vinculos = session.query(VinculoAcontecimento).filter(or_(
        VinculoAcontecimento.texto_id.in_(ids), VinculoAcontecimento.principal_texto_id.in_(ids))).all()
    por_id = {v.texto_id: v for v in vinculos}
    raizes = {v.principal_texto_id for v in vinculos if v.tipo == "duplicada"} | ids
    repetidas = session.query(VinculoAcontecimento).filter(
        VinculoAcontecimento.principal_texto_id.in_(raizes), VinculoAcontecimento.tipo == "duplicada").all()
    contagens = Counter(v.principal_texto_id for v in repetidas)
    relacionadas = set(raizes) | {v.texto_id for v in repetidas}
    revisadas = {n.texto_extraido_id for n in session.query(Noticia).filter(
        Noticia.texto_extraido_id.in_(relacionadas), Noticia.revisada.is_(True)).all()}
    resultado = {}
    for n in noticias:
        v = por_id.get(n.texto_extraido_id)
        raiz = v.principal_texto_id if v and v.tipo == "duplicada" else n.texto_extraido_id
        membros = {raiz} | {r.texto_id for r in repetidas if r.principal_texto_id == raiz}
        resultado[n.id] = {
            "texto_id": n.texto_extraido_id, "principal_texto_id": raiz,
            "tipo": v.tipo if v else None, "similaridade": v.similaridade if v else None,
            "motivo": v.motivo if v else None, "coberturas": contagens[raiz] + 1,
            "tem_revisada": bool(membros & revisadas),
        }
    return resultado


def detalhe_acontecimento(session: Session, texto_id: int):
    texto = session.get(TextoExtraido, texto_id)
    if not texto:
        raise ValueError("Texto nao encontrado.")
    vinculo = session.get(VinculoAcontecimento, texto_id)
    raiz = vinculo.principal_texto_id if vinculo and vinculo.tipo == "duplicada" else texto_id
    raizes = {raiz}
    referencia = session.get(VinculoAcontecimento, raiz)
    if referencia and referencia.tipo in {"sugestao", "desdobramento"}:
        relacionada = referencia.principal_texto_id
        pai = session.get(VinculoAcontecimento, relacionada)
        raizes.add(pai.principal_texto_id if pai and pai.tipo == "duplicada" else relacionada)
    vinculos = session.query(VinculoAcontecimento).filter(
        VinculoAcontecimento.principal_texto_id.in_(raizes), VinculoAcontecimento.tipo != "separada").all()
    por_id = {v.texto_id: v for v in vinculos}
    ids = raizes | {texto_id} | set(por_id)
    textos = session.query(TextoExtraido).options(joinedload(TextoExtraido.fonte), joinedload(TextoExtraido.url_processada)).filter(TextoExtraido.id.in_(ids)).order_by(TextoExtraido.id).all()
    noticias = {n.texto_extraido_id: n for n in session.query(Noticia).filter(Noticia.texto_extraido_id.in_(ids))}
    itens = []
    for t in textos:
        v = por_id.get(t.id)
        n = noticias.get(t.id)
        itens.append({"texto_id": t.id, "noticia_id": n.id if n else None,
                      "titulo": t.titulo, "fonte": t.fonte.nome if t.fonte else None,
                      "url": t.url, "data_publicacao": t.data_publicacao.isoformat() if t.data_publicacao else None,
                      "texto": t.texto_limpo or t.texto,
                      "tipo": v.tipo if v else "principal", "motivo": v.motivo if v else None,
                      "similaridade": v.similaridade if v else None,
                      "revisada": n.revisada if n else False,
                      "status": t.url_processada.status if t.url_processada else None})
    publicacao = session.get(PublicacaoAcontecimento, raiz)
    return {"principal_texto_id": raiz, "items": itens,
            "representante_texto_id": publicacao.representante_texto_id if publicacao else None}


def separar_texto(session: Session, texto_id: int):
    texto = session.get(TextoExtraido, texto_id)
    if not texto:
        raise ValueError("Texto nao encontrado.")
    vinculo = session.get(VinculoAcontecimento, texto_id)
    if not vinculo:
        raise ValueError("Este texto não possui vínculo para desfazer.")
    vinculo.tipo = "separada"
    vinculo.motivo = "Separada manualmente; não reagrupar automaticamente."
    # O deduplicador antigo por hash podia preservar apenas TextoExtraido.
    # Ao desfazer esse vinculo, a cobertura precisa voltar a ter revisao propria.
    if (texto.url_processada and texto.url_processada.status == "processada_relevante"
            and not session.query(Noticia.id).filter(Noticia.texto_extraido_id == texto.id).first()):
        from database.repositories import listar_municipios_ativos_para_validacao, listar_palavras_chave_ativas_para_validacao
        from services.news_service import preparar_dados_noticia_relevante
        from services.slug_service import gerar_slug_unico
        from validators.relevance_validator import validar_relevancia_texto

        resultado = validar_relevancia_texto(texto.titulo, texto.subtitulo, texto.texto_limpo or texto.texto,
            listar_municipios_ativos_para_validacao(session), listar_palavras_chave_ativas_para_validacao(session))
        dados = preparar_dados_noticia_relevante(texto, resultado)
        noticia = Noticia(**dados, revisada=False,
                          slug=gerar_slug_unico(session, texto.titulo or texto.subtitulo, texto.url))
        session.add(noticia)
    session.commit()
    return {"texto_id": texto_id, "tipo": "separada"}


def confirmar_cobertura(session: Session, texto_id: int):
    vinculo = session.get(VinculoAcontecimento, texto_id)
    if not vinculo or vinculo.tipo not in {"sugestao", "desdobramento"}:
        raise ValueError("Nao ha sugestao de agrupamento para este texto.")
    pai = session.get(VinculoAcontecimento, vinculo.principal_texto_id)
    if pai and pai.tipo == "duplicada":
        vinculo.principal_texto_id = pai.principal_texto_id
    filhos = session.query(VinculoAcontecimento).filter_by(principal_texto_id=texto_id, tipo="duplicada").all()
    for filho in filhos:
        filho.principal_texto_id = vinculo.principal_texto_id
    vinculo.tipo = "duplicada"
    vinculo.motivo = "Cobertura do mesmo fato confirmada manualmente."
    session.commit()
    return {"texto_id": texto_id, "tipo": "duplicada"}


def decidir_acontecimento(session: Session, texto_id: int, *, acao: str,
                         textos_ids: list[int], separados_ids: list[int],
                         representante_texto_id: int | None = None):
    """Aplica a decisao ao conjunto visto, em uma unica transacao."""
    if acao not in {"revisada", "irrelevante"}:
        raise ValueError("Acao invalida.")
    vistos = set(textos_ids)
    separados = set(separados_ids)
    atuais = {r["texto_id"] for r in detalhe_acontecimento(session, texto_id)["items"]}
    if vistos != atuais:
        raise ValueError("O conjunto de noticias mudou. Reabra o acontecimento antes de salvar.")
    if not separados <= vistos:
        raise ValueError("Ha noticias separadas que nao pertencem ao conjunto exibido.")
    incluidos = vistos - separados
    if not incluidos:
        raise ValueError("Mantenha pelo menos uma noticia no acontecimento.")
    if acao == "revisada" and representante_texto_id not in incluidos:
        raise ValueError("Selecione uma noticia nao separada para aparecer nas revisadas.")
    raiz = min(incluidos)
    try:
        textos = session.query(TextoExtraido).filter(TextoExtraido.id.in_(vistos)).all()
        noticias = {n.texto_extraido_id: n for n in session.query(Noticia).filter(Noticia.texto_extraido_id.in_(vistos))}
        # Substitui somente as escolhas e vinculos do conjunto que foi conferido.
        for escolha in session.query(PublicacaoAcontecimento).filter(PublicacaoAcontecimento.principal_texto_id.in_(vistos)).all():
            session.delete(escolha)
        session.flush()
        for t in textos:
            v = session.get(VinculoAcontecimento, t.id)
            if t.id in separados:
                if not v:
                    v = VinculoAcontecimento(texto_id=t.id, principal_texto_id=t.id, similaridade=0)
                    session.add(v)
                v.tipo = "separada"
                v.motivo = "Separada manualmente na validacao do acontecimento."
                if (t.url_processada and t.url_processada.status == "processada_relevante"
                        and t.id not in noticias):
                    _criar_noticia_cobertura(session, t)
                continue
            if t.id == raiz:
                if v:
                    session.delete(v)
            else:
                if not v:
                    v = VinculoAcontecimento(texto_id=t.id, principal_texto_id=raiz, similaridade=100)
                    session.add(v)
                v.principal_texto_id = raiz
                v.tipo = "duplicada"
                v.motivo = "Mesmo fato confirmado na validacao do conjunto."
            n = noticias.get(t.id)
            u = t.url_processada
            if not u:
                raise ValueError("Noticia sem URL processada; nao foi possivel salvar o conjunto.")
            if acao == "irrelevante":
                u.status = "processada_irrelevante"
                u.motivo_descarte = "Marcada como irrelevante na validacao do acontecimento."
                u.erro = None
                if n:
                    session.delete(n)
            else:
                if not n:
                    n = _criar_noticia_cobertura(session, t)
                n.revisada = True
                u.status = "processada_relevante"
                u.motivo_descarte = None
                u.erro = None
            session.flush()
        if acao == "revisada":
            session.add(PublicacaoAcontecimento(principal_texto_id=raiz, representante_texto_id=representante_texto_id))
        session.commit()
    except Exception:
        session.rollback()
        raise
    return {"acao": acao, "total": len(incluidos), "separadas": len(separados),
            "representante_texto_id": representante_texto_id if acao == "revisada" else None}


def filtrar_publicacoes_revisadas(query):
    """Oculta apenas coberturas cuja representante foi escolhida explicitamente."""
    from sqlalchemy import exists

    raiz_oculta = exists().where(
        PublicacaoAcontecimento.principal_texto_id == Noticia.texto_extraido_id,
        PublicacaoAcontecimento.representante_texto_id != Noticia.texto_extraido_id)
    cobertura_oculta = exists().where(
        VinculoAcontecimento.texto_id == Noticia.texto_extraido_id,
        VinculoAcontecimento.tipo == "duplicada",
        PublicacaoAcontecimento.principal_texto_id == VinculoAcontecimento.principal_texto_id,
        PublicacaoAcontecimento.representante_texto_id != Noticia.texto_extraido_id)
    return query.filter(~or_(raiz_oculta, cobertura_oculta))


def _criar_noticia_cobertura(session, texto):
    from services.news_service import preparar_dados_noticia_relevante
    from services.slug_service import gerar_slug_unico
    from database.repositories import listar_municipios_ativos_para_validacao, listar_palavras_chave_ativas_para_validacao
    from validators.relevance_validator import validar_relevancia_texto

    resultado = validar_relevancia_texto(texto.titulo, texto.subtitulo, texto.texto_limpo or texto.texto,
        listar_municipios_ativos_para_validacao(session), listar_palavras_chave_ativas_para_validacao(session))
    noticia = Noticia(**preparar_dados_noticia_relevante(texto, resultado), revisada=False,
        slug=gerar_slug_unico(session, texto.titulo or texto.subtitulo, texto.url))
    session.add(noticia)
    session.flush()
    return noticia
