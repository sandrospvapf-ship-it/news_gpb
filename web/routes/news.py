from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from services import web_admin_service as service
from services import event_grouping_service as grouping
from web.dependencies import get_db, model_data, require_user, success
from web.schemas import (
    DecisaoAcontecimentoPayload,
    IrrelevantePayload,
    NoticiaUpdate,
    ReclassificacaoPayload,
    RevisaoPayload,
)


router = APIRouter(
    prefix="/api",
    tags=["noticias"],
    dependencies=[Depends(require_user)],
)


@router.get("/validacao/pendentes")
def pendentes_validacao(
    limite: int = Query(default=500, ge=1, le=5000),
    incluir_coberturas: bool = False,
    session: Session = Depends(get_db),
):
    return success(service.obter_fila_validacao(session, limite, incluir_coberturas))


@router.get("/textos/{texto_id}/acontecimento")
def acontecimento_texto(texto_id: int = Path(ge=1), session: Session = Depends(get_db)):
    return success(grouping.detalhe_acontecimento(session, texto_id))


@router.post("/textos/{texto_id}/acontecimento/separar")
def separar_acontecimento(texto_id: int = Path(ge=1), session: Session = Depends(get_db)):
    return success(grouping.separar_texto(session, texto_id), message="Cobertura separada do acontecimento.")


@router.post("/textos/{texto_id}/acontecimento/confirmar")
def confirmar_acontecimento(texto_id: int = Path(ge=1), session: Session = Depends(get_db)):
    return success(grouping.confirmar_cobertura(session, texto_id), message="Cobertura confirmada.")


@router.post("/textos/{texto_id}/acontecimento/decisao")
def decidir_acontecimento(payload: DecisaoAcontecimentoPayload, texto_id: int = Path(ge=1), session: Session = Depends(get_db)):
    return success(grouping.decidir_acontecimento(session, texto_id, **model_data(payload)), message="Acontecimento atualizado.")


@router.get("/validacao/relevantes")
def relevantes_validacao(
    limite: int = Query(default=500, ge=1, le=5000),
    session: Session = Depends(get_db),
):
    itens = service.listar_noticias_relevantes_validacao(session, limite)
    return success({"total": len(itens), "items": itens})


@router.get("/validacao/irrelevantes")
def irrelevantes_validacao(
    limite: int = Query(default=5000, ge=1, le=5000),
    session: Session = Depends(get_db),
):
    itens = service.listar_textos_irrelevantes(session, limite)
    return success({"total": len(itens), "items": itens})


@router.get("/noticias")
def consultar_noticias(
    texto_livre: str | None = Query(default=None, max_length=500),
    fonte_id: int | None = Query(default=None, ge=1),
    tipo_fonte: str | None = Query(default=None, max_length=100),
    orgao_oficial: str | None = Query(default=None, max_length=255),
    municipio: str | None = Query(default=None, max_length=255),
    tema: str | None = Query(default=None, max_length=255),
    palavra_chave: str | None = Query(default=None, max_length=255),
    revisada: bool | None = None,
    somente_nao_revisadas: bool = False,
    data_inicio: str | None = Query(default=None, max_length=40),
    data_fim: str | None = Query(default=None, max_length=40),
    score_minimo: int | None = Query(default=None, ge=0),
    limite: int = Query(default=100, ge=1, le=5000),
    incluir_irrelevantes: bool = False,
    incluir_texto: bool = False,
    session: Session = Depends(get_db),
):
    if somente_nao_revisadas:
        if revisada is True:
            raise ValueError(
                "Os filtros revisada=true e somente_nao_revisadas=true sao incompatíveis."
            )
        revisada = False
    return success(
        service.pesquisar_noticias(
            session,
            texto_livre=texto_livre,
            fonte_id=fonte_id,
            tipo_fonte=tipo_fonte,
            orgao_oficial=orgao_oficial,
            municipio=municipio,
            tema=tema,
            palavra_chave=palavra_chave,
            revisada=revisada,
            data_inicio=data_inicio,
            data_fim=data_fim,
            score_minimo=score_minimo,
            limite=limite,
            incluir_irrelevantes=incluir_irrelevantes,
            incluir_texto=incluir_texto,
        )
    )


@router.get("/noticias/{noticia_id}")
def detalhe_noticia(
    noticia_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(service.obter_detalhe_noticia(session, noticia_id))


@router.patch("/noticias/{noticia_id}")
def atualizar_noticia(
    payload: NoticiaUpdate,
    noticia_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    dados = model_data(payload, exclude_unset=True)
    if not dados:
        raise ValueError("Nenhum campo foi informado para atualizacao.")
    return success(
        service.editar_noticia(session, noticia_id, dados),
        message="Noticia atualizada.",
    )


@router.patch("/noticias/{noticia_id}/revisao")
def revisao_noticia(
    payload: RevisaoPayload,
    noticia_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.revisar_noticia(
            session,
            noticia_id,
            payload.revisada,
            payload.observacao,
        ),
        message="Revisao atualizada.",
    )


@router.post("/noticias/{noticia_id}/irrelevante")
def noticia_irrelevante(
    payload: IrrelevantePayload | None = None,
    noticia_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    motivo = (
        (payload.motivo if payload else None)
        or "Marcada como irrelevante pela interface web."
    )
    url = service.marcar_irrelevante(session, noticia_id, motivo)
    return success({"id": noticia_id, "url": url}, message="Noticia marcada como irrelevante.")


@router.post("/textos/{texto_id}/reclassificar")
def reclassificar_texto(
    payload: ReclassificacaoPayload,
    texto_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.reclassificar_texto(
            session,
            texto_id,
            revisada=payload.revisada,
            subtitulo=payload.subtitulo,
            score_relevancia=payload.score_relevancia,
            observacao=payload.observacao,
        ),
        message="Texto reclassificado como relevante.",
    )
