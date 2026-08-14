from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from database.repositories import (
    ativar_municipio,
    ativar_palavra_chave,
    ativar_tema,
    criar_municipio,
    criar_palavra_chave,
    criar_tema,
    desativar_municipio,
    desativar_palavra_chave,
    desativar_tema,
    listar_municipios,
    listar_palavras_chave,
    listar_temas,
    obter_tema_por_nome_normalizado,
)
from validators.text_normalizer import normalizar_texto


def cadastrar_municipio(
    session: Session,
    nome: str,
    estado: str = "PR",
    observacao: str | None = None,
):
    """Cadastra municipio para uso administrativo futuro."""
    return criar_municipio(
        session,
        nome=nome,
        estado=estado,
        ativo=True,
        observacao=observacao,
    )


def cadastrar_tema(
    session: Session,
    nome: str,
    descricao: str | None = None,
):
    """Cadastra tema monitorado para agrupar palavras-chave."""
    return criar_tema(
        session,
        nome=nome,
        descricao=descricao,
        ativo=True,
    )


def cadastrar_palavra_chave(
    session: Session,
    nome_tema: str,
    termo: str,
    peso: int = 1,
    observacao: str | None = None,
):
    """Cadastra palavra-chave em um tema existente."""
    nome_tema_normalizado = normalizar_texto(nome_tema)
    tema = obter_tema_por_nome_normalizado(session, nome_tema_normalizado)
    if not tema:
        raise ValueError(f"Tema nao encontrado: {nome_tema}")

    return criar_palavra_chave(
        session,
        tema_id=tema.id,
        termo=termo,
        peso=peso,
        ativo=True,
        observacao=observacao,
    )


def listar_cadastros(session: Session) -> dict[str, list[dict[str, Any]]]:
    """Retorna cadastros em estruturas simples para CLI e futura interface."""
    municipios = [
        {
            "id": municipio.id,
            "nome": municipio.nome,
            "estado": municipio.estado,
            "ativo": municipio.ativo,
        }
        for municipio in listar_municipios(session)
    ]

    temas = [
        {
            "id": tema.id,
            "nome": tema.nome,
            "ativo": tema.ativo,
            "descricao": tema.descricao,
        }
        for tema in listar_temas(session)
    ]

    palavras_chave = [
        {
            "id": palavra.id,
            "termo": palavra.termo,
            "ativo": palavra.ativo,
            "peso": palavra.peso,
            "tema": palavra.tema.nome if palavra.tema else None,
        }
        for palavra in listar_palavras_chave(session)
    ]

    return {
        "municipios": municipios,
        "temas": temas,
        "palavras_chave": palavras_chave,
    }


def ativar_desativar_municipio(
    session: Session,
    municipio_id: int,
    ativo: bool,
):
    """Alterna o status de um municipio monitorado."""
    if ativo:
        return ativar_municipio(session, municipio_id)
    return desativar_municipio(session, municipio_id)


def ativar_desativar_tema(
    session: Session,
    tema_id: int,
    ativo: bool,
):
    """Alterna o status de um tema monitorado."""
    if ativo:
        return ativar_tema(session, tema_id)
    return desativar_tema(session, tema_id)


def ativar_desativar_palavra_chave(
    session: Session,
    palavra_id: int,
    ativo: bool,
):
    """Alterna o status de uma palavra-chave monitorada."""
    if ativo:
        return ativar_palavra_chave(session, palavra_id)
    return desativar_palavra_chave(session, palavra_id)
