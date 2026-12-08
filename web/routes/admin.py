from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from services import web_admin_service as service
from web.dependencies import get_db, model_data, require_user, success
from web.schemas import (
    FonteCreate,
    FonteUpdate,
    MunicipioPayload,
    PalavraChavePayload,
    StatusPayload,
    TemaPayload,
    TipoFontePayload,
)


router = APIRouter(
    prefix="/api",
    tags=["administracao"],
    dependencies=[Depends(require_user)],
)


@router.get("/dashboard")
def dashboard(session: Session = Depends(get_db)):
    return success(service.obter_dashboard(session))


@router.get("/opcoes")
def opcoes(session: Session = Depends(get_db)):
    return success(service.obter_opcoes(session))


@router.get("/fontes")
def fontes(session: Session = Depends(get_db)):
    return success(service.listar_fontes(session))


@router.post("/fontes", status_code=201)
def adicionar_fonte(payload: FonteCreate, session: Session = Depends(get_db)):
    return success(
        service.criar_fonte(session, model_data(payload)),
        message="Fonte cadastrada.",
    )


@router.put("/fontes/{fonte_id}")
def editar_fonte(
    payload: FonteUpdate,
    fonte_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.atualizar_fonte(session, fonte_id, model_data(payload)),
        message="Fonte atualizada.",
    )


@router.patch("/fontes/{fonte_id}/status")
def status_fonte(
    payload: StatusPayload,
    fonte_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.alterar_status_fonte(session, fonte_id, payload.ativo),
        message="Status da fonte atualizado.",
    )


@router.get("/tipos-fonte")
def tipos_fonte(session: Session = Depends(get_db)):
    return success(service.listar_tipos_fonte(session))


@router.post("/tipos-fonte", status_code=201)
def adicionar_tipo(payload: TipoFontePayload, session: Session = Depends(get_db)):
    return success(
        service.criar_tipo_fonte(session, payload.nome, payload.ativo),
        message="Tipo de fonte cadastrado.",
    )


@router.put("/tipos-fonte/{tipo_id}")
def editar_tipo(
    payload: TipoFontePayload,
    tipo_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.atualizar_tipo_fonte(session, tipo_id, payload.nome, payload.ativo),
        message="Tipo de fonte atualizado.",
    )


@router.get("/municipios")
def municipios(
    status: Literal["todos", "ativos", "inativos"] = "todos",
    session: Session = Depends(get_db),
):
    return success(service.listar_municipios(session, status=status))


@router.post("/municipios", status_code=201)
def adicionar_municipio(
    payload: MunicipioPayload,
    session: Session = Depends(get_db),
):
    return success(
        service.criar_municipio(session, model_data(payload)),
        message="Municipio cadastrado.",
    )


@router.put("/municipios/{municipio_id}")
def editar_municipio(
    payload: MunicipioPayload,
    municipio_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.atualizar_municipio(session, municipio_id, model_data(payload)),
        message="Municipio atualizado.",
    )


@router.patch("/municipios/{municipio_id}/status")
def status_municipio(
    payload: StatusPayload,
    municipio_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.alterar_status_municipio(session, municipio_id, payload.ativo),
        message="Status do municipio atualizado.",
    )


@router.get("/temas")
def temas(
    somente_ativos: bool = False,
    session: Session = Depends(get_db),
):
    return success(service.listar_temas(session, somente_ativos=somente_ativos))


@router.post("/temas", status_code=201)
def adicionar_tema(payload: TemaPayload, session: Session = Depends(get_db)):
    return success(
        service.criar_tema(session, model_data(payload)),
        message="Tema cadastrado.",
    )


@router.put("/temas/{tema_id}")
def editar_tema(
    payload: TemaPayload,
    tema_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.atualizar_tema(session, tema_id, model_data(payload)),
        message="Tema atualizado.",
    )


@router.delete("/temas/{tema_id}")
def remover_tema(
    tema_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    service.excluir_tema(session, tema_id)
    return success({"id": tema_id}, message="Tema excluido.")


@router.get("/palavras-chave")
def palavras_chave(
    tema_id: int | None = Query(default=None, ge=1),
    somente_ativas: bool = False,
    session: Session = Depends(get_db),
):
    return success(
        service.listar_palavras(
            session,
            tema_id=tema_id,
            somente_ativas=somente_ativas,
        )
    )


@router.post("/palavras-chave", status_code=201)
def adicionar_palavra(
    payload: PalavraChavePayload,
    session: Session = Depends(get_db),
):
    return success(
        service.criar_palavra(session, model_data(payload)),
        message="Palavra-chave cadastrada.",
    )


@router.put("/palavras-chave/{palavra_id}")
def editar_palavra(
    payload: PalavraChavePayload,
    palavra_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    return success(
        service.atualizar_palavra(
            session,
            palavra_id,
            model_data(payload),
        ),
        message="Palavra-chave atualizada.",
    )


@router.delete("/palavras-chave/{palavra_id}")
def remover_palavra(
    palavra_id: int = Path(ge=1),
    session: Session = Depends(get_db),
):
    service.excluir_palavra(session, palavra_id)
    return success({"id": palavra_id}, message="Palavra-chave excluida.")
