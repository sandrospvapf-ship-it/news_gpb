from __future__ import annotations

import argparse
import json
from contextlib import redirect_stdout
from io import StringIO

from database.db import SessionLocal
from database.init_db import init_db
from database.repositories import (
    listar_execucoes_monitoramento,
    obter_execucao_monitoramento_por_id,
)
from services.scheduler_service import executar_fluxo_monitoramento, iniciar_scheduler
from services.timezone_service import formatar_data_execucao_local


def _garantir_banco() -> None:
    buffer = StringIO()
    with redirect_stdout(buffer):
        init_db()


def _formatar_data(data) -> str:
    return formatar_data_execucao_local(
        data,
        formato="%Y-%m-%d %H:%M:%S",
        vazio="-",
    )


def _imprimir_resumo_fluxo(resumo: dict) -> None:
    coleta = resumo.get("coleta", {})
    extracao = resumo.get("extracao", {})
    validacao = resumo.get("validacao", {})
    print("\nResumo da execucao:")
    print(f"- Status: {resumo.get('status')}")
    print(f"- Tipo: {resumo.get('tipo_execucao')}")
    print(f"- Links encontrados: {coleta.get('total_links_encontrados', 0)}")
    print(f"- Links novos: {coleta.get('total_links_novos', 0)}")
    print(f"- Links existentes: {coleta.get('total_links_existentes', 0)}")
    print(f"- Textos extraidos: {extracao.get('sucessos', 0)}")
    print(f"- Erros de extracao: {extracao.get('erros', 0)}")
    print(f"- Noticias relevantes: {validacao.get('relevantes', 0)}")
    print(f"- Noticias irrelevantes: {validacao.get('irrelevantes', 0)}")
    print(f"- Noticias duplicadas: {validacao.get('duplicados', 0)}")
    print(f"- Total de erros registrados: {len(resumo.get('erros', []))}")


def _executar_agora(args: argparse.Namespace) -> None:
    resumo = executar_fluxo_monitoramento(
        tipo_execucao="manual",
        limite_extracao=args.limite_extracao,
        limite_validacao=args.limite_validacao,
    )
    _imprimir_resumo_fluxo(resumo)


def _iniciar(args: argparse.Namespace) -> None:
    iniciar_scheduler()


def _listar_execucoes(args: argparse.Namespace) -> None:
    _garantir_banco()
    session = SessionLocal()
    try:
        execucoes = listar_execucoes_monitoramento(
            session,
            limite=args.limite,
            tipo_execucao=args.tipo_execucao,
            status=args.status,
        )
        if not execucoes:
            print("Nenhuma execucao encontrada.")
            return

        for execucao in execucoes:
            print(
                f"{execucao.id} - {execucao.tipo_execucao} - {execucao.status} "
                f"- inicio={_formatar_data(execucao.data_inicio)} "
                f"- duracao={execucao.duracao_segundos or 0}s "
                f"- links_novos={execucao.links_novos} "
                f"- textos={execucao.textos_extraidos} "
                f"- relevantes={execucao.noticias_relevantes}"
            )
    finally:
        session.close()


def _detalhar_execucao(args: argparse.Namespace) -> None:
    _garantir_banco()
    session = SessionLocal()
    try:
        execucao = obter_execucao_monitoramento_por_id(session, args.id)
        if not execucao:
            print(f"Execucao nao encontrada: {args.id}")
            return

        print(f"ID: {execucao.id}")
        print(f"Tipo: {execucao.tipo_execucao}")
        print(f"Status: {execucao.status}")
        print(f"Inicio: {_formatar_data(execucao.data_inicio)}")
        print(f"Fim: {_formatar_data(execucao.data_fim)}")
        print(f"Duracao: {execucao.duracao_segundos or 0}s")
        print(f"Fontes processadas: {execucao.fontes_processadas}")
        print(f"Links encontrados: {execucao.links_encontrados}")
        print(f"Links novos: {execucao.links_novos}")
        print(f"Textos extraidos: {execucao.textos_extraidos}")
        print(f"Noticias relevantes: {execucao.noticias_relevantes}")
        print(f"Noticias irrelevantes: {execucao.noticias_irrelevantes}")
        print(f"Noticias duplicadas: {execucao.noticias_duplicadas}")
        print("\nErros:")
        try:
            erros = json.loads(execucao.erros or "[]")
        except json.JSONDecodeError:
            erros = [execucao.erros]
        if erros:
            for erro in erros:
                print(f"- {erro}")
        else:
            print("- nenhum")

        print("\nResumo JSON:")
        try:
            print(json.dumps(json.loads(execucao.resumo_json or "{}"), indent=2, ensure_ascii=False))
        except json.JSONDecodeError:
            print(execucao.resumo_json or "{}")
    finally:
        session.close()


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Agendamento do Monitor Noticias.")
    subparsers = parser.add_subparsers(dest="comando", required=True)

    executar_parser = subparsers.add_parser(
        "executar-agora",
        help="Executa uma rodada completa do fluxo de monitoramento.",
    )
    executar_parser.add_argument("--limite-extracao", type=int, default=None)
    executar_parser.add_argument("--limite-validacao", type=int, default=None)
    executar_parser.set_defaults(func=_executar_agora)

    iniciar_parser = subparsers.add_parser(
        "iniciar",
        help="Inicia o agendador bloqueante ate Ctrl+C.",
    )
    iniciar_parser.set_defaults(func=_iniciar)

    listar_parser = subparsers.add_parser(
        "listar-execucoes",
        help="Lista historico de execucoes.",
    )
    listar_parser.add_argument("--limite", type=int, default=50)
    listar_parser.add_argument("--tipo-execucao")
    listar_parser.add_argument("--status")
    listar_parser.set_defaults(func=_listar_execucoes)

    detalhe_parser = subparsers.add_parser(
        "detalhar-execucao",
        help="Detalha uma execucao pelo ID.",
    )
    detalhe_parser.add_argument("--id", type=int, required=True)
    detalhe_parser.set_defaults(func=_detalhar_execucao)

    return parser


def main() -> None:
    args = criar_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
