from __future__ import annotations

import argparse
from contextlib import redirect_stdout
from collections.abc import Callable
from io import StringIO
import json
from pathlib import Path

from dateutil import parser as date_parser
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

from database.db import SessionLocal
from database.init_db import init_db
from database.repositories import (
    listar_textos_extraidos,
    listar_todas_fontes,
    listar_urls_por_status,
    marcar_noticia_como_revisada,
)
from services.export_service import (
    exportar_noticias_csv,
    exportar_noticias_html,
    exportar_noticias_json,
)
from services.extraction_service import extrair_textos_pendentes
from services.monitor_service import coletar_urls_da_fonte, coletar_urls_todas_fontes
from services.news_service import consultar_noticias, detalhar_noticia
from services.relevance_service import validar_textos_extraidos
from services.report_service import imprimir_resumo_banco
from services.scheduler_service import executar_fluxo_monitoramento
from validators.text_normalizer import normalizar_texto


def _imprimir_resumo_coleta(resumo: dict) -> None:
    print("\nResumo da coleta:")
    print(f"- Fontes processadas: {resumo['fontes_processadas']}")
    print(f"- Links encontrados: {resumo['total_links_encontrados']}")
    print(f"- Links novos: {resumo['total_links_novos']}")
    print(f"- Links ja existentes: {resumo['total_links_existentes']}")

    print("\nPor fonte:")
    for item in resumo["por_fonte"]:
        print(
            f"- {item['fonte']}: encontrados={item['links_encontrados']}, "
            f"novos={item['links_novos']}, existentes={item['links_existentes']}, "
            f"erros={len(item['erros'])}"
        )
        for erro in item["erros"][:5]:
            print(f"  erro: {erro}")


def _imprimir_resumo_extracao(resumo: dict) -> None:
    print("\nResumo da extracao:")
    print(f"- URLs processadas: {resumo['total_processadas']}")
    print(f"- Sucessos: {resumo['sucessos']}")
    print(f"- Erros: {resumo['erros']}")

    for item in resumo["resultados"][:20]:
        status = "OK" if item["sucesso"] else "ERRO"
        print(
            f"- {status}: {item['texto_tamanho']} chars, "
            f"metodo={item['metodo_extracao']} - {item['url']}"
        )
        if item["erro"]:
            print(f"  erro: {item['erro']}")


def _imprimir_resumo_validacao(resumo: dict) -> None:
    print("\nResumo da validacao de relevancia:")
    print(f"- Textos processados: {resumo['total_processados']}")
    print(f"- Relevantes: {resumo['relevantes']}")
    print(f"- Irrelevantes: {resumo['irrelevantes']}")
    print(f"- Duplicados: {resumo['duplicados']}")
    print(f"- Erros: {resumo['erros']}")

    for item in resumo["resultados"][:20]:
        if item["erro"]:
            status = "ERRO"
        elif item["duplicado"]:
            status = "DUPLICADO"
        elif item["relevante"]:
            status = "RELEVANTE"
        else:
            status = "IRRELEVANTE"
        print(f"- {status}: {item['motivo']} - {item['url']}")


def _buscar_fonte_por_nome(session, nome: str):
    nome_normalizado = normalizar_texto(nome)
    for fonte in listar_todas_fontes(session):
        if normalizar_texto(fonte.nome) == nome_normalizado:
            return fonte
    return None


def _coletar_links(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        if args.fonte:
            fonte = _buscar_fonte_por_nome(session, args.fonte)
            if not fonte:
                print(f"Fonte nao encontrada: {args.fonte}")
                return
            resultado_fonte = coletar_urls_da_fonte(session, fonte)
            resumo = {
                "fontes_processadas": 1,
                "total_links_encontrados": resultado_fonte["links_encontrados"],
                "total_links_novos": resultado_fonte["links_novos"],
                "total_links_existentes": resultado_fonte["links_existentes"],
                "erros": resultado_fonte["erros"],
                "por_fonte": [resultado_fonte],
            }
        else:
            resumo = coletar_urls_todas_fontes(session, somente_ativas=True)

        _imprimir_resumo_coleta(resumo)
    finally:
        session.close()


def _listar_pendentes(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        urls = listar_urls_por_status(session, "pendente", limite=args.limite)
        if not urls:
            print("Nenhuma URL pendente encontrada.")
            return

        for item in urls:
            fonte = item.fonte.nome if item.fonte else f"fonte_id={item.fonte_id}"
            print(f"{item.id} - [{fonte}] {item.url}")
    finally:
        session.close()


def _extrair_textos(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        fonte_id = None
        if args.fonte:
            fonte = _buscar_fonte_por_nome(session, args.fonte)
            if not fonte:
                print(f"Fonte nao encontrada: {args.fonte}")
                return
            fonte_id = fonte.id

        resumo = extrair_textos_pendentes(
            session,
            fonte_id=fonte_id,
            limite=args.limite,
        )
        _imprimir_resumo_extracao(resumo)
    finally:
        session.close()


def _listar_textos(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        textos = listar_textos_extraidos(session, limite=args.limite)
        if not textos:
            print("Nenhum texto extraido encontrado.")
            return

        for texto in textos:
            fonte = texto.fonte.nome if texto.fonte else f"fonte_id={texto.fonte_id}"
            titulo = texto.titulo or "(sem titulo)"
            print(
                f"{texto.id} - [{fonte}] {titulo} "
                f"({texto.texto_tamanho or 0} chars, {texto.metodo_extracao})"
            )
            print(f"  {texto.url}")
    finally:
        session.close()


def _validar_relevancia(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        fonte_id = None
        if args.fonte:
            fonte = _buscar_fonte_por_nome(session, args.fonte)
            if not fonte:
                print(f"Fonte nao encontrada: {args.fonte}")
                return
            fonte_id = fonte.id

        resumo = validar_textos_extraidos(
            session,
            fonte_id=fonte_id,
            limite=args.limite,
        )
        _imprimir_resumo_validacao(resumo)
    finally:
        session.close()


def _carregar_json(valor: str | None):
    if not valor:
        return []
    try:
        return json.loads(valor)
    except json.JSONDecodeError:
        return valor


def _garantir_banco() -> None:
    """Garante tabelas e migracoes sem poluir a saida dos comandos do CLI."""
    buffer = StringIO()
    with redirect_stdout(buffer):
        init_db()


def _nomes_municipios(valor: str | None) -> str:
    municipios = _carregar_json(valor)
    if not municipios:
        return "-"
    if isinstance(municipios, list):
        nomes = [
            item.get("nome", str(item)) if isinstance(item, dict) else str(item)
            for item in municipios
        ]
        return ", ".join(nomes) or "-"
    return str(municipios)


def _nomes_temas(valor: str | None) -> str:
    temas = _carregar_json(valor)
    if not temas:
        return "-"
    if isinstance(temas, dict):
        return ", ".join([tema for tema, itens in temas.items() if itens]) or "-"
    return str(temas)


def _nomes_palavras(valor: str | None) -> str:
    palavras = _carregar_json(valor)
    if not palavras:
        return "-"
    if isinstance(palavras, list):
        termos = [
            item.get("termo", str(item)) if isinstance(item, dict) else str(item)
            for item in palavras
        ]
        return ", ".join(termos) or "-"
    return str(palavras)


def _parse_data_cli(valor: str | None):
    if not valor:
        return None
    return date_parser.parse(valor)


def _listar_noticias(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        fonte_id = None
        if args.fonte:
            fonte = _buscar_fonte_por_nome(session, args.fonte)
            if not fonte:
                print(f"Fonte nao encontrada: {args.fonte}")
                return
            fonte_id = fonte.id

        noticias = consultar_noticias(
            session,
            fonte_id=fonte_id,
            municipio=args.municipio,
            tema=args.tema,
            palavra_chave=args.palavra,
            data_inicio=_parse_data_cli(args.data_inicio),
            data_fim=_parse_data_cli(args.data_fim),
            somente_nao_revisadas=args.nao_revisadas,
            limite=args.limite,
        )
        if not noticias:
            print("Nenhuma noticia relevante salva.")
            return

        for noticia in noticias:
            fonte = noticia.fonte.nome if noticia.fonte else f"fonte_id={noticia.fonte_id}"
            print(f"{noticia.id} - [{fonte}] {noticia.titulo or '(sem titulo)'}")
            print(f"  Municipios: {_nomes_municipios(noticia.municipios_encontrados)}")
            print(f"  Temas: {_nomes_temas(noticia.temas_encontrados)}")
            print(f"  Score: {noticia.score_relevancia} | Revisada: {noticia.revisada}")
            print(f"  URL: {noticia.url}")
    finally:
        session.close()


def _detalhar_noticia(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        detalhe = detalhar_noticia(session, args.id)
        if not detalhe:
            print(f"Noticia nao encontrada: {args.id}")
            return

        data = detalhe["data_publicacao"] or detalhe["data_coleta"]
        data_texto = data.strftime("%Y-%m-%d %H:%M") if data else "sem data"
        texto = (detalhe["texto"] or "")[:1500]

        print(f"Titulo: {detalhe['titulo'] or '(sem titulo)'}")
        print(f"Fonte: {detalhe['fonte'] or '-'}")
        print(f"Data: {data_texto}")
        print(f"Autor: {detalhe['autor'] or '-'}")
        print(f"URL: {detalhe['url']}")
        print(f"Resumo: {detalhe['texto_resumo'] or '-'}")
        print(f"Municipios: {detalhe['municipios_encontrados']}")
        print(f"Temas: {detalhe['temas_encontrados']}")
        print(f"Palavras-chave: {detalhe['palavras_chave_encontradas']}")
        print(f"Score: {detalhe['score_relevancia']}")
        print(f"Revisada: {detalhe['revisada']}")
        print(f"Observacao: {detalhe['observacao'] or '-'}")
        print("Ocorrencias:")
        for ocorrencia in detalhe["ocorrencias"]:
            print(
                f"  - {ocorrencia['tipo_ocorrencia']}: {ocorrencia['termo']} "
                f"(tema={ocorrencia['tema']}, municipio={ocorrencia['municipio']})"
            )
        print("\nInicio do texto:")
        print(texto)
    finally:
        session.close()


def _revisar_noticia(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        noticia = marcar_noticia_como_revisada(
            session,
            args.id,
            observacao=args.observacao,
        )
        print(f"Noticia {noticia.id} marcada como revisada.")
    finally:
        session.close()


def _consultar_noticias_com_filtros(args: argparse.Namespace, session):
    fonte_id = None
    if getattr(args, "fonte", None):
        fonte = _buscar_fonte_por_nome(session, args.fonte)
        if not fonte:
            raise ValueError(f"Fonte nao encontrada: {args.fonte}")
        fonte_id = fonte.id

    return consultar_noticias(
        session,
        fonte_id=fonte_id,
        municipio=getattr(args, "municipio", None),
        tema=getattr(args, "tema", None),
        palavra_chave=getattr(args, "palavra", None),
        data_inicio=_parse_data_cli(getattr(args, "data_inicio", None)),
        data_fim=_parse_data_cli(getattr(args, "data_fim", None)),
        somente_nao_revisadas=getattr(args, "nao_revisadas", False),
        limite=getattr(args, "limite", 1000),
    )


def _exportar_noticias(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        noticias = _consultar_noticias_com_filtros(args, session)
        if args.formato == "csv":
            caminho = exportar_noticias_csv(noticias)
        elif args.formato == "html":
            caminho = exportar_noticias_html(noticias)
        else:
            caminho = exportar_noticias_json(noticias)

        print(f"Noticias exportadas: {len(noticias)}")
        print(f"Arquivo gerado: {caminho}")
    finally:
        session.close()


def _resumo(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        imprimir_resumo_banco(session)
    finally:
        session.close()


def _executar_fluxo(args: argparse.Namespace) -> None:
    resumo = executar_fluxo_monitoramento(
        tipo_execucao="manual",
        limite_extracao=args.limite_extracao,
        limite_validacao=args.limite_validacao,
    )
    coleta = resumo.get("coleta", {})
    extracao = resumo.get("extracao", {})
    validacao = resumo.get("validacao", {})
    print("\nResumo do fluxo completo:")
    print(f"- Status: {resumo.get('status')}")
    print(f"- Links encontrados: {coleta.get('total_links_encontrados', 0)}")
    print(f"- Links novos: {coleta.get('total_links_novos', 0)}")
    print(f"- Textos extraidos: {extracao.get('sucessos', 0)}")
    print(f"- Erros de extracao: {extracao.get('erros', 0)}")
    print(f"- Noticias relevantes: {validacao.get('relevantes', 0)}")
    print(f"- Noticias irrelevantes: {validacao.get('irrelevantes', 0)}")
    print(f"- Duplicados: {validacao.get('duplicados', 0)}")
    print(f"- Erros registrados: {len(resumo.get('erros', []))}")


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Comandos de monitoramento e coleta de links.",
    )
    subparsers = parser.add_subparsers(dest="comando", required=True)

    coletar_parser = subparsers.add_parser(
        "coletar-links",
        help="Coleta URLs candidatas das fontes monitoradas.",
    )
    coletar_parser.add_argument(
        "--fonte",
        help='Nome da fonte para coleta especifica, por exemplo "CGN".',
    )
    coletar_parser.set_defaults(func=_coletar_links)

    pendentes_parser = subparsers.add_parser(
        "listar-pendentes",
        help="Lista URLs pendentes de processamento.",
    )
    pendentes_parser.add_argument("--limite", type=int, default=20)
    pendentes_parser.set_defaults(func=_listar_pendentes)

    extrair_parser = subparsers.add_parser(
        "extrair-textos",
        help="Extrai texto das URLs pendentes.",
    )
    extrair_parser.add_argument(
        "--fonte",
        help='Nome da fonte para extracao especifica, por exemplo "CGN".',
    )
    extrair_parser.add_argument("--limite", type=int, default=None)
    extrair_parser.set_defaults(func=_extrair_textos)

    listar_textos_parser = subparsers.add_parser(
        "listar-textos",
        help="Lista textos extraidos.",
    )
    listar_textos_parser.add_argument("--limite", type=int, default=20)
    listar_textos_parser.set_defaults(func=_listar_textos)

    validar_parser = subparsers.add_parser(
        "validar-relevancia",
        help="Valida textos extraidos pela regra municipio + palavra-chave.",
    )
    validar_parser.add_argument(
        "--fonte",
        help='Nome da fonte para validacao especifica, por exemplo "CGN".',
    )
    validar_parser.add_argument("--limite", type=int, default=50)
    validar_parser.set_defaults(func=_validar_relevancia)

    listar_noticias_parser = subparsers.add_parser(
        "listar-noticias",
        help="Lista noticias relevantes salvas.",
    )
    listar_noticias_parser.add_argument("--limite", type=int, default=20)
    listar_noticias_parser.add_argument("--municipio")
    listar_noticias_parser.add_argument("--tema")
    listar_noticias_parser.add_argument("--palavra")
    listar_noticias_parser.add_argument("--fonte")
    listar_noticias_parser.add_argument("--data-inicio")
    listar_noticias_parser.add_argument("--data-fim")
    listar_noticias_parser.add_argument(
        "--nao-revisadas",
        action="store_true",
        help="Mostra apenas noticias ainda nao revisadas.",
    )
    listar_noticias_parser.set_defaults(func=_listar_noticias)

    detalhar_parser = subparsers.add_parser(
        "detalhar-noticia",
        help="Mostra os detalhes de uma noticia relevante.",
    )
    detalhar_parser.add_argument("--id", type=int, required=True)
    detalhar_parser.set_defaults(func=_detalhar_noticia)

    revisar_parser = subparsers.add_parser(
        "revisar-noticia",
        help="Marca uma noticia como revisada.",
    )
    revisar_parser.add_argument("--id", type=int, required=True)
    revisar_parser.add_argument("--observacao")
    revisar_parser.set_defaults(func=_revisar_noticia)

    exportar_parser = subparsers.add_parser(
        "exportar-noticias",
        help="Exporta noticias relevantes em CSV, JSON ou HTML.",
    )
    exportar_parser.add_argument(
        "--formato",
        choices=["csv", "json", "html"],
        required=True,
    )
    exportar_parser.add_argument("--limite", type=int, default=1000)
    exportar_parser.add_argument("--municipio")
    exportar_parser.add_argument("--tema")
    exportar_parser.add_argument("--palavra")
    exportar_parser.add_argument("--fonte")
    exportar_parser.add_argument("--data-inicio")
    exportar_parser.add_argument("--data-fim")
    exportar_parser.add_argument(
        "--nao-revisadas",
        action="store_true",
        help="Exporta apenas noticias ainda nao revisadas.",
    )
    exportar_parser.set_defaults(func=_exportar_noticias)

    resumo_parser = subparsers.add_parser(
        "resumo",
        help="Exibe resumo do banco.",
    )
    resumo_parser.set_defaults(func=_resumo)

    fluxo_parser = subparsers.add_parser(
        "executar-fluxo",
        help="Executa coleta, extracao e validacao em sequencia.",
    )
    fluxo_parser.add_argument("--limite-extracao", type=int, default=None)
    fluxo_parser.add_argument("--limite-validacao", type=int, default=None)
    fluxo_parser.set_defaults(func=_executar_fluxo)

    return parser


def main() -> None:
    parser = criar_parser()
    args = parser.parse_args()
    func: Callable[[argparse.Namespace], None] = args.func

    try:
        _garantir_banco()
        func(args)
    except Exception as exc:
        print(f"Erro ao executar comando: {exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
