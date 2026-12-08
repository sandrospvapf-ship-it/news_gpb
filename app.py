from __future__ import annotations

import argparse
import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(Path(os.getenv("MONITOR_ENV_FILE", str(PROJECT_ROOT / ".env"))))

from database.db import get_db_session, testar_conexao
from database.init_db import init_db
from database.models import MunicipioMonitorado, PalavraChaveMonitorada, TemaMonitorado
from database.repositories import (
    contar_noticias,
    contar_textos_extraidos,
    contar_urls_processadas,
    listar_fontes_ativas,
    listar_todas_fontes,
)
from services.export_service import (
    exportar_noticias_csv,
    exportar_noticias_html,
    exportar_noticias_json,
)
from services.extraction_service import extrair_textos_pendentes
from services.monitor_service import coletar_urls_todas_fontes
from services.news_service import consultar_noticias
from services.relevance_service import validar_textos_extraidos
from services.report_service import imprimir_resumo_banco
from services.scheduler_service import executar_fluxo_monitoramento, iniciar_scheduler


def _imprimir_resumo_coleta(resumo: dict) -> None:
    print("\nResumo da coleta de links:")
    print(f"- Fontes processadas: {resumo['fontes_processadas']}")
    print(f"- Links encontrados: {resumo['total_links_encontrados']}")
    print(f"- Links novos: {resumo['total_links_novos']}")
    print(f"- Links ja existentes: {resumo['total_links_existentes']}")

    for item in resumo["por_fonte"]:
        print(
            f"- {item['fonte']}: encontrados={item['links_encontrados']}, "
            f"novos={item['links_novos']}, existentes={item['links_existentes']}, "
            f"erros={len(item['erros'])}"
        )


def _imprimir_resumo_extracao(resumo: dict) -> None:
    print("\nResumo da extracao de textos:")
    print(f"- URLs processadas: {resumo['total_processadas']}")
    print(f"- Sucessos: {resumo['sucessos']}")
    print(f"- Erros: {resumo['erros']}")

    for item in resumo["resultados"][:20]:
        status = "OK" if item["sucesso"] else "ERRO"
        print(
            f"- {status}: {item['texto_tamanho']} chars, "
            f"metodo={item['metodo_extracao']} - {item['url']}"
        )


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


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Inicializacao e verificacao do Monitor Noticias.",
    )
    parser.add_argument(
        "--coletar-links",
        action="store_true",
        help="Executa a coleta de URLs candidatas de todas as fontes ativas.",
    )
    parser.add_argument(
        "--extrair-textos",
        action="store_true",
        help="Extrai textos das URLs pendentes.",
    )
    parser.add_argument(
        "--validar-relevancia",
        action="store_true",
        help="Valida textos extraidos pela regra municipio + palavra-chave.",
    )
    parser.add_argument(
        "--limite",
        type=int,
        default=None,
        help="Limite para extracao, validacao ou exportacao.",
    )
    parser.add_argument(
        "--exportar-noticias",
        choices=["csv", "json", "html"],
        help="Exporta noticias relevantes no formato informado.",
    )
    parser.add_argument(
        "--executar-fluxo",
        action="store_true",
        help="Executa coleta, extracao e validacao em sequencia com historico.",
    )
    parser.add_argument(
        "--limite-extracao",
        type=int,
        default=None,
        help="Limite de extracoes para --executar-fluxo.",
    )
    parser.add_argument(
        "--limite-validacao",
        type=int,
        default=None,
        help="Limite de validacoes para --executar-fluxo.",
    )
    parser.add_argument(
        "--iniciar-agendador",
        action="store_true",
        help="Inicia o agendador bloqueante ate Ctrl+C.",
    )
    return parser


def main() -> None:
    """Executa a verificacao operacional do projeto."""
    args = criar_parser().parse_args()

    try:
        if not testar_conexao():
            raise RuntimeError("Nao foi possivel conectar ao banco de dados.")

        if args.iniciar_agendador:
            iniciar_scheduler()
            return

        if args.executar_fluxo:
            resumo_fluxo = executar_fluxo_monitoramento(
                tipo_execucao="manual",
                limite_extracao=args.limite_extracao,
                limite_validacao=args.limite_validacao,
            )
            print("\nResumo do fluxo completo:")
            print(f"- Status: {resumo_fluxo.get('status')}")
            print(
                "- Links novos: "
                f"{resumo_fluxo.get('coleta', {}).get('total_links_novos', 0)}"
            )
            print(
                "- Textos extraidos: "
                f"{resumo_fluxo.get('extracao', {}).get('sucessos', 0)}"
            )
            print(
                "- Noticias relevantes: "
                f"{resumo_fluxo.get('validacao', {}).get('relevantes', 0)}"
            )

        init_db()

        with get_db_session() as session:
            if args.coletar_links:
                resumo_coleta = coletar_urls_todas_fontes(session, somente_ativas=True)
                _imprimir_resumo_coleta(resumo_coleta)

            if args.extrair_textos:
                resumo_extracao = extrair_textos_pendentes(
                    session,
                    limite=args.limite,
                )
                _imprimir_resumo_extracao(resumo_extracao)

            if args.validar_relevancia:
                resumo_validacao = validar_textos_extraidos(
                    session,
                    limite=args.limite or 50,
                )
                _imprimir_resumo_validacao(resumo_validacao)

            if args.exportar_noticias:
                noticias = consultar_noticias(
                    session,
                    limite=args.limite or 1000,
                )
                if args.exportar_noticias == "csv":
                    caminho = exportar_noticias_csv(noticias)
                elif args.exportar_noticias == "html":
                    caminho = exportar_noticias_html(noticias)
                else:
                    caminho = exportar_noticias_json(noticias)
                print(f"Noticias exportadas: {len(noticias)}")
                print(f"Arquivo gerado: {caminho}")

            total_fontes = len(listar_todas_fontes(session))
            total_fontes_ativas = len(listar_fontes_ativas(session))
            total_municipios = session.query(MunicipioMonitorado).count()
            total_temas = session.query(TemaMonitorado).count()
            total_palavras = session.query(PalavraChaveMonitorada).count()
            total_urls = contar_urls_processadas(session)
            total_textos = contar_textos_extraidos(session)
            total_noticias = contar_noticias(session)

            print(f"Total de fontes cadastradas: {total_fontes}")
            print(f"Total de fontes ativas: {total_fontes_ativas}")
            print(f"Total de municipios cadastrados: {total_municipios}")
            print(f"Total de temas cadastrados: {total_temas}")
            print(f"Total de palavras-chave cadastradas: {total_palavras}")
            print(f"Total de URLs processadas: {total_urls}")
            print(f"Total de textos extraidos: {total_textos}")
            print(f"Total de noticias salvas: {total_noticias}")

            imprimir_resumo_banco(session)

        print("Fase 10 - Agendamento e logs disponiveis.")
    except Exception as exc:
        print(f"Erro ao executar o projeto: {exc}")
        raise


if __name__ == "__main__":
    main()
