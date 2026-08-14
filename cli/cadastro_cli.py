from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

from database.db import SessionLocal
from database.repositories import (
    listar_municipios,
    listar_palavras_chave,
    listar_temas,
)
from services.cadastro_service import (
    cadastrar_municipio,
    cadastrar_palavra_chave,
    cadastrar_tema,
)


def _imprimir_status(ativo: bool) -> str:
    return "ativo" if ativo else "inativo"


def _listar_municipios(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        municipios = listar_municipios(session, somente_ativos=args.somente_ativos)
        if not municipios:
            print("Nenhum municipio cadastrado.")
            return

        for municipio in municipios:
            print(
                f"{municipio.id} - {municipio.nome} ({municipio.estado}) "
                f"- {_imprimir_status(municipio.ativo)}"
            )
    finally:
        session.close()


def _adicionar_municipio(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        municipio = cadastrar_municipio(
            session,
            nome=args.nome,
            estado=args.estado,
            observacao=args.observacao,
        )
        print(f"Municipio cadastrado/localizado: {municipio.id} - {municipio.nome}")
    finally:
        session.close()


def _listar_temas(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        temas = listar_temas(session, somente_ativos=args.somente_ativos)
        if not temas:
            print("Nenhum tema cadastrado.")
            return

        for tema in temas:
            descricao = f" - {tema.descricao}" if tema.descricao else ""
            print(
                f"{tema.id} - {tema.nome} - {_imprimir_status(tema.ativo)}"
                f"{descricao}"
            )
    finally:
        session.close()


def _adicionar_tema(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        tema = cadastrar_tema(
            session,
            nome=args.nome,
            descricao=args.descricao,
        )
        print(f"Tema cadastrado/localizado: {tema.id} - {tema.nome}")
    finally:
        session.close()


def _listar_palavras(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        palavras = listar_palavras_chave(
            session,
            somente_ativas=args.somente_ativas,
        )
        if not palavras:
            print("Nenhuma palavra-chave cadastrada.")
            return

        for palavra in palavras:
            tema = palavra.tema.nome if palavra.tema else "sem tema"
            print(
                f"{palavra.id} - [{tema}] {palavra.termo} "
                f"(peso {palavra.peso}) - {_imprimir_status(palavra.ativo)}"
            )
    finally:
        session.close()


def _adicionar_palavra(args: argparse.Namespace) -> None:
    session = SessionLocal()
    try:
        palavra = cadastrar_palavra_chave(
            session,
            nome_tema=args.nome_tema,
            termo=args.termo,
            peso=args.peso,
            observacao=args.observacao,
        )
        tema = palavra.tema.nome if palavra.tema else args.nome_tema
        print(
            "Palavra-chave cadastrada/localizada: "
            f"{palavra.id} - [{tema}] {palavra.termo}"
        )
    finally:
        session.close()


def criar_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Cadastro basico de fontes auxiliares do monitor de noticias.",
    )
    subparsers = parser.add_subparsers(dest="comando", required=True)

    listar_municipios_parser = subparsers.add_parser(
        "listar-municipios",
        help="Lista municipios cadastrados.",
    )
    listar_municipios_parser.add_argument(
        "--somente-ativos",
        action="store_true",
        help="Lista apenas municipios ativos.",
    )
    listar_municipios_parser.set_defaults(func=_listar_municipios)

    adicionar_municipio_parser = subparsers.add_parser(
        "adicionar-municipio",
        help="Adiciona um municipio monitorado.",
    )
    adicionar_municipio_parser.add_argument("nome")
    adicionar_municipio_parser.add_argument("--estado", default="PR")
    adicionar_municipio_parser.add_argument("--observacao")
    adicionar_municipio_parser.set_defaults(func=_adicionar_municipio)

    listar_temas_parser = subparsers.add_parser(
        "listar-temas",
        help="Lista temas cadastrados.",
    )
    listar_temas_parser.add_argument(
        "--somente-ativos",
        action="store_true",
        help="Lista apenas temas ativos.",
    )
    listar_temas_parser.set_defaults(func=_listar_temas)

    adicionar_tema_parser = subparsers.add_parser(
        "adicionar-tema",
        help="Adiciona um tema monitorado.",
    )
    adicionar_tema_parser.add_argument("nome")
    adicionar_tema_parser.add_argument("--descricao")
    adicionar_tema_parser.set_defaults(func=_adicionar_tema)

    listar_palavras_parser = subparsers.add_parser(
        "listar-palavras",
        help="Lista palavras-chave cadastradas.",
    )
    listar_palavras_parser.add_argument(
        "--somente-ativas",
        action="store_true",
        help="Lista apenas palavras-chave ativas.",
    )
    listar_palavras_parser.set_defaults(func=_listar_palavras)

    adicionar_palavra_parser = subparsers.add_parser(
        "adicionar-palavra",
        help="Adiciona uma palavra-chave a um tema existente.",
    )
    adicionar_palavra_parser.add_argument("nome_tema")
    adicionar_palavra_parser.add_argument("termo")
    adicionar_palavra_parser.add_argument("--peso", type=int, default=1)
    adicionar_palavra_parser.add_argument("--observacao")
    adicionar_palavra_parser.set_defaults(func=_adicionar_palavra)

    return parser


def main() -> None:
    parser = criar_parser()
    args = parser.parse_args()
    func: Callable[[argparse.Namespace], None] = args.func

    try:
        func(args)
    except Exception as exc:
        print(f"Erro ao executar comando: {exc}")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
