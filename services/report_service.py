from __future__ import annotations

from collections import Counter
import json
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from database.models import (
    ExecucaoMonitoramento,
    Fonte,
    MunicipioMonitorado,
    Noticia,
    OcorrenciaTermoNoticia,
    PalavraChaveMonitorada,
    TemaMonitorado,
    TextoExtraido,
    UrlProcessada,
)
from database.repositories import (
    contar_textos_extraidos,
    contar_noticias,
    contar_urls_por_status,
    contar_urls_processadas,
    listar_textos_extraidos_para_validacao,
)
from services.timezone_service import formatar_data_execucao_local


def _carregar_json(valor: str | None, padrao):
    if not valor:
        return padrao
    try:
        return json.loads(valor)
    except json.JSONDecodeError:
        return padrao


def _top_termos_linhas_noticias(linhas: list[tuple]) -> dict[str, dict[str, int]]:
    municipios: Counter[str] = Counter()
    temas: Counter[str] = Counter()
    palavras: Counter[str] = Counter()

    for municipios_json, temas_json_texto, palavras_json in linhas:
        for municipio in _carregar_json(municipios_json, []):
            if isinstance(municipio, dict):
                nome = municipio.get("nome") or municipio.get("termo_encontrado")
            else:
                nome = str(municipio)
            if nome:
                municipios[nome] += 1

        temas_json = _carregar_json(temas_json_texto, {})
        if isinstance(temas_json, dict):
            for tema, itens in temas_json.items():
                if itens:
                    temas[tema] += 1

        for palavra in _carregar_json(palavras_json, []):
            if isinstance(palavra, dict):
                termo = palavra.get("termo") or palavra.get("termo_encontrado")
            else:
                termo = str(palavra)
            if termo:
                palavras[termo] += 1

    return {
        "municipios": dict(municipios.most_common(10)),
        "temas": dict(temas.most_common(10)),
        "palavras_chave": dict(palavras.most_common(10)),
    }


def _top_ocorrencias(session: Session) -> dict[str, dict[str, int]]:
    """Calcula rankings usando tabela estruturada, sem carregar textos das noticias."""

    def consultar(tipo: str) -> dict[str, int]:
        total = func.count(OcorrenciaTermoNoticia.id).label("total")
        linhas = (
            session.query(OcorrenciaTermoNoticia.termo, total)
            .filter(OcorrenciaTermoNoticia.tipo_ocorrencia == tipo)
            .group_by(OcorrenciaTermoNoticia.termo)
            .order_by(total.desc(), OcorrenciaTermoNoticia.termo.asc())
            .limit(10)
            .all()
        )
        return {termo: quantidade for termo, quantidade in linhas if termo}

    top_termos = {
        "municipios": consultar("municipio"),
        "temas": consultar("tema"),
        "palavras_chave": consultar("palavra_chave"),
    }

    if any(top_termos.values()):
        return top_termos

    linhas_noticias = (
        session.query(
            Noticia.municipios_encontrados,
            Noticia.temas_encontrados,
            Noticia.palavras_chave_encontradas,
        )
        .limit(5000)
        .all()
    )
    return _top_termos_linhas_noticias(linhas_noticias)


def resumo_banco(session: Session) -> dict[str, Any]:
    """Monta um resumo simples do estado atual do banco."""
    top_termos = _top_ocorrencias(session)

    noticias_por_tipo = {
        tipo_fonte or "nao_informado": total
        for tipo_fonte, total in (
            session.query(Noticia.tipo_fonte, func.count(Noticia.id))
            .group_by(Noticia.tipo_fonte)
            .all()
        )
    }

    urls_por_status = {
        status or "nao_informado": total
        for status, total in (
            session.query(UrlProcessada.status, func.count(UrlProcessada.id))
            .group_by(UrlProcessada.status)
            .all()
        )
    }

    noticias_por_fonte = {
        nome_fonte or "nao_informado": total
        for nome_fonte, total in (
            session.query(Fonte.nome, func.count(Noticia.id))
            .join(Noticia, Noticia.fonte_id == Fonte.id)
            .group_by(Fonte.nome)
            .order_by(Fonte.nome)
            .all()
        )
    }
    media_score = session.query(func.avg(Noticia.score_relevancia)).scalar()
    ultima_execucao = (
        session.query(ExecucaoMonitoramento)
        .order_by(ExecucaoMonitoramento.data_inicio.desc())
        .first()
    )

    return {
        "total_fontes": session.query(Fonte).count(),
        "fontes_ativas": session.query(Fonte).filter(Fonte.ativo.is_(True)).count(),
        "total_municipios": session.query(MunicipioMonitorado).count(),
        "municipios_ativos": session.query(MunicipioMonitorado)
        .filter(MunicipioMonitorado.ativo.is_(True))
        .count(),
        "total_temas": session.query(TemaMonitorado).count(),
        "temas_ativos": session.query(TemaMonitorado)
        .filter(TemaMonitorado.ativo.is_(True))
        .count(),
        "total_palavras_chave": session.query(PalavraChaveMonitorada).count(),
        "palavras_chave_ativas": session.query(PalavraChaveMonitorada)
        .filter(PalavraChaveMonitorada.ativo.is_(True))
        .count(),
        "total_urls_processadas": contar_urls_processadas(session),
        "urls_pendentes": contar_urls_por_status(session, "pendente"),
        "urls_texto_extraido": contar_urls_por_status(session, "texto_extraido"),
        "urls_erro": contar_urls_por_status(session, "erro"),
        "urls_processada_relevante": contar_urls_por_status(
            session,
            "processada_relevante",
        ),
        "urls_processada_irrelevante": contar_urls_por_status(
            session,
            "processada_irrelevante",
        ),
        "urls_processadas_relevantes": contar_urls_por_status(
            session,
            "processada_relevante",
        ),
        "urls_processadas_irrelevantes": contar_urls_por_status(
            session,
            "processada_irrelevante",
        ),
        "urls_com_erro": contar_urls_por_status(session, "erro"),
        "total_textos_extraidos": contar_textos_extraidos(session),
        "textos_aguardando_validacao": len(
            listar_textos_extraidos_para_validacao(session, limite=1000)
        ),
        "total_noticias": contar_noticias(session),
        "noticias_revisadas": session.query(Noticia)
        .filter(Noticia.revisada.is_(True))
        .count(),
        "noticias_nao_revisadas": session.query(Noticia)
        .filter(Noticia.revisada.is_(False))
        .count(),
        "media_score_relevancia": round(float(media_score or 0), 2),
        "noticias_por_tipo_fonte": noticias_por_tipo,
        "noticias_por_fonte": noticias_por_fonte,
        "top_municipios_encontrados": top_termos["municipios"],
        "top_temas_encontrados": top_termos["temas"],
        "top_palavras_chave_encontradas": top_termos["palavras_chave"],
        "urls_por_status": urls_por_status,
        "total_execucoes_monitoramento": session.query(
            ExecucaoMonitoramento
        ).count(),
        "ultima_execucao": ultima_execucao.id if ultima_execucao else None,
        "ultima_execucao_status": ultima_execucao.status if ultima_execucao else None,
        "ultima_execucao_data": ultima_execucao.data_inicio if ultima_execucao else None,
        "execucoes_com_erro": session.query(ExecucaoMonitoramento)
        .filter(ExecucaoMonitoramento.status.in_(["erro", "concluida_com_erros"]))
        .count(),
        "execucoes_concluidas": session.query(ExecucaoMonitoramento)
        .filter(ExecucaoMonitoramento.status == "concluida")
        .count(),
    }


def resumo_resultados_consulta(noticias: list[Noticia]) -> dict[str, Any]:
    """Resumo reutilizavel para resultados filtrados do painel de consulta."""
    from services.news_service import calcular_estatisticas_noticias

    return calcular_estatisticas_noticias(noticias)


def imprimir_resumo_banco(session: Session) -> None:
    """Imprime o resumo do banco em formato legivel no terminal."""
    resumo = resumo_banco(session)

    print("\nResumo do banco:")
    print(f"- Total de fontes: {resumo['total_fontes']}")
    print(f"- Fontes ativas: {resumo['fontes_ativas']}")
    print(f"- Total de municipios: {resumo['total_municipios']}")
    print(f"- Municipios ativos: {resumo['municipios_ativos']}")
    print(f"- Total de temas: {resumo['total_temas']}")
    print(f"- Temas ativos: {resumo['temas_ativos']}")
    print(f"- Total de palavras-chave: {resumo['total_palavras_chave']}")
    print(f"- Palavras-chave ativas: {resumo['palavras_chave_ativas']}")
    print(f"- URLs processadas: {resumo['total_urls_processadas']}")
    print(f"- URLs pendentes: {resumo['urls_pendentes']}")
    print(f"- URLs com texto extraido: {resumo['urls_texto_extraido']}")
    print(f"- URLs relevantes: {resumo['urls_processadas_relevantes']}")
    print(f"- URLs irrelevantes: {resumo['urls_processadas_irrelevantes']}")
    print(f"- URLs com erro: {resumo['urls_com_erro']}")
    print(f"- Textos extraidos: {resumo['total_textos_extraidos']}")
    print(f"- Textos aguardando validacao: {resumo['textos_aguardando_validacao']}")
    print(f"- Noticias salvas: {resumo['total_noticias']}")
    print(f"- Noticias revisadas: {resumo['noticias_revisadas']}")
    print(f"- Noticias nao revisadas: {resumo['noticias_nao_revisadas']}")
    print(f"- Media de score de relevancia: {resumo['media_score_relevancia']}")
    print(f"- Execucoes de monitoramento: {resumo['total_execucoes_monitoramento']}")
    print(f"- Execucoes concluidas: {resumo['execucoes_concluidas']}")
    print(f"- Execucoes com erro: {resumo['execucoes_com_erro']}")
    if resumo["ultima_execucao"]:
        print(
            "- Ultima execucao: "
            f"#{resumo['ultima_execucao']} "
            f"({resumo['ultima_execucao_status']}) "
            f"em {formatar_data_execucao_local(resumo['ultima_execucao_data'])}"
        )

    print("- Noticias por tipo de fonte:")
    if resumo["noticias_por_tipo_fonte"]:
        for tipo_fonte, total in resumo["noticias_por_tipo_fonte"].items():
            print(f"  - {tipo_fonte}: {total}")
    else:
        print("  - nenhum registro")

    print("- Noticias por fonte:")
    if resumo["noticias_por_fonte"]:
        for fonte, total in resumo["noticias_por_fonte"].items():
            print(f"  - {fonte}: {total}")
    else:
        print("  - nenhum registro")

    print("- Top municipios encontrados:")
    if resumo["top_municipios_encontrados"]:
        for municipio, total in resumo["top_municipios_encontrados"].items():
            print(f"  - {municipio}: {total}")
    else:
        print("  - nenhum registro")

    print("- Top temas encontrados:")
    if resumo["top_temas_encontrados"]:
        for tema, total in resumo["top_temas_encontrados"].items():
            print(f"  - {tema}: {total}")
    else:
        print("  - nenhum registro")

    print("- Top palavras-chave encontradas:")
    if resumo["top_palavras_chave_encontradas"]:
        for palavra, total in resumo["top_palavras_chave_encontradas"].items():
            print(f"  - {palavra}: {total}")
    else:
        print("  - nenhum registro")

    print("- URLs por status:")
    if resumo["urls_por_status"]:
        for status, total in resumo["urls_por_status"].items():
            print(f"  - {status}: {total}")
    else:
        print("  - nenhum registro")
