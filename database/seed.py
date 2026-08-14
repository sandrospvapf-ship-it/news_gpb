from __future__ import annotations

from typing import Any

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from config.fontes import FONTES_MONITORADAS
from config.municipios import MUNICIPIOS_MONITORADOS
from config.palavras_chave import TEMAS_MONITORADOS
from database.repositories import (
    criar_fonte,
    criar_municipio,
    criar_palavra_chave,
    criar_tema,
    obter_fonte_por_nome_dominio,
    obter_municipio_por_nome_normalizado,
    obter_palavra_por_tema_e_termo,
    obter_tema_por_nome_normalizado,
)
from database.models import Fonte
from validators.text_normalizer import normalizar_texto


def _definir_confiabilidade(dados_fonte: dict[str, Any]) -> str:
    return "alta" if dados_fonte.get("tipo_fonte") == "oficial" else "media"


def _obter_fonte_seed_existente(
    session: Session,
    dados_fonte: dict[str, Any],
) -> Fonte | None:
    """Evita recriar uma fonte inicial que foi editada pela interface."""
    fonte = obter_fonte_por_nome_dominio(
        session,
        dados_fonte["nome"],
        dados_fonte["dominio"],
    )
    if fonte:
        return fonte

    query = session.query(Fonte).filter(Fonte.dominio == dados_fonte["dominio"])
    orgao = dados_fonte.get("orgao")
    if orgao:
        return query.filter(Fonte.orgao == orgao).first()

    return query.filter(
        Fonte.orgao.is_(None),
        Fonte.tipo_fonte == dados_fonte["tipo_fonte"],
    ).first()


def seed_fontes(session: Session) -> int:
    """Insere as fontes configuradas sem duplicar nome e dominio."""
    fontes_inseridas = 0
    try:
        for dados_fonte in FONTES_MONITORADAS:
            confiabilidade = _definir_confiabilidade(dados_fonte)
            fonte_existente = _obter_fonte_seed_existente(session, dados_fonte)

            if fonte_existente:
                if not fonte_existente.confiabilidade_fonte:
                    fonte_existente.confiabilidade_fonte = confiabilidade
                    session.commit()
                    session.refresh(fonte_existente)
                continue

            dados_para_banco = {
                "nome": dados_fonte["nome"],
                "tipo_fonte": dados_fonte["tipo_fonte"],
                "orgao": dados_fonte.get("orgao"),
                "dominio": dados_fonte["dominio"],
                "base_url": dados_fonte["base_url"],
                "ativo": dados_fonte.get("ativo", True),
                "prioridade": dados_fonte.get("prioridade", "normal"),
                "confiabilidade_fonte": confiabilidade,
            }
            criar_fonte(session, dados_para_banco)
            fontes_inseridas += 1

        return fontes_inseridas
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao carregar fontes iniciais: {exc}") from exc


def seed_municipios(session: Session) -> int:
    """Insere municipios configurados sem duplicar por nome normalizado."""
    municipios_inseridos = 0
    try:
        for nome_municipio in MUNICIPIOS_MONITORADOS:
            nome_normalizado = normalizar_texto(nome_municipio)
            municipio_existente = obter_municipio_por_nome_normalizado(
                session,
                nome_normalizado,
            )
            if municipio_existente:
                continue

            criar_municipio(
                session,
                nome=nome_municipio,
                estado="PR",
                ativo=True,
            )
            municipios_inseridos += 1

        return municipios_inseridos
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(f"Erro ao carregar municipios iniciais: {exc}") from exc


def seed_temas_palavras_chave(session: Session) -> dict[str, int]:
    """Insere temas e palavras-chave configurados sem duplicar registros."""
    temas_novos = 0
    palavras_novas = 0

    try:
        for nome_tema, palavras in TEMAS_MONITORADOS.items():
            nome_tema_normalizado = normalizar_texto(nome_tema)
            tema = obter_tema_por_nome_normalizado(session, nome_tema_normalizado)

            if not tema:
                tema = criar_tema(session, nome=nome_tema, ativo=True)
                temas_novos += 1

            for termo in palavras:
                termo_normalizado = normalizar_texto(termo)
                palavra_existente = obter_palavra_por_tema_e_termo(
                    session,
                    tema.id,
                    termo_normalizado,
                )
                if palavra_existente:
                    continue

                criar_palavra_chave(
                    session,
                    tema_id=tema.id,
                    termo=termo,
                    peso=1,
                    ativo=True,
                )
                palavras_novas += 1

        return {
            "temas_novos": temas_novos,
            "palavras_novas": palavras_novas,
        }
    except SQLAlchemyError as exc:
        session.rollback()
        raise RuntimeError(
            f"Erro ao carregar temas e palavras-chave iniciais: {exc}"
        ) from exc
