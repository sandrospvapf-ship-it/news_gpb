from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class StrictModel(BaseModel):
    class Config:
        extra = "forbid"


class LoginPayload(StrictModel):
    usuario: str = Field(min_length=1, max_length=150)
    senha: str = Field(min_length=1, max_length=1000)
    ambiente: Literal["streamlit", "dynamic"] = "streamlit"


class StatusPayload(StrictModel):
    ativo: bool


class DecisaoAcontecimentoPayload(StrictModel):
    acao: Literal["revisada", "irrelevante"]
    textos_ids: list[int] = Field(min_length=1, max_length=1000)
    separados_ids: list[int] = Field(default_factory=list, max_length=1000)
    representante_texto_id: int | None = Field(default=None, ge=1)


class FonteCreate(StrictModel):
    nome: str = Field(min_length=1, max_length=255)
    tipo_fonte: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=500)
    orgao: str | None = Field(default=None, max_length=255)
    prioridade: Literal["baixa", "normal", "alta"] = "normal"
    confiabilidade_fonte: Literal["baixa", "media", "alta"] | None = None
    ativo: bool = True


class FonteUpdate(StrictModel):
    nome: str = Field(min_length=1, max_length=255)
    tipo_fonte: str = Field(min_length=1, max_length=100)
    base_url: str = Field(min_length=1, max_length=500)
    orgao: str | None = Field(default=None, max_length=255)
    prioridade: Literal["baixa", "normal", "alta"] = "normal"
    confiabilidade_fonte: Literal["baixa", "media", "alta"] | None = None


class TipoFontePayload(StrictModel):
    nome: str = Field(min_length=1, max_length=100)
    ativo: bool = True


class MunicipioPayload(StrictModel):
    nome: str = Field(min_length=1, max_length=255)
    estado: str = Field(default="PR", min_length=2, max_length=2)
    ativo: bool = True
    observacao: str | None = Field(default=None, max_length=4000)

    @field_validator("estado")
    @classmethod
    def validar_estado(cls, estado: str) -> str:
        valor = estado.strip().upper()
        if not re.fullmatch(r"[A-Z]{2}", valor):
            raise ValueError("Estado deve conter uma sigla de duas letras.")
        return valor


class TemaPayload(StrictModel):
    nome: str = Field(min_length=1, max_length=255)
    descricao: str | None = Field(default=None, max_length=4000)
    ativo: bool = True


class PalavraChavePayload(StrictModel):
    tema_id: int | None = Field(default=None, ge=1)
    tema: str | None = Field(default=None, max_length=255)
    termo: str = Field(min_length=1, max_length=255)
    peso: int = Field(default=1, ge=1)
    ativo: bool = True
    observacao: str | None = Field(default=None, max_length=4000)


class NoticiaUpdate(StrictModel):
    titulo: str | None = Field(default=None, max_length=500)
    subtitulo: str | None = Field(default=None, max_length=10000)
    autor: str | None = Field(default=None, max_length=255)
    url: str | None = Field(default=None, max_length=1000)
    texto_resumo: str | None = Field(default=None, max_length=20000)
    score_relevancia: int | None = Field(default=None, ge=0)
    revisada: bool | None = None
    observacao: str | None = Field(default=None, max_length=10000)


class RevisaoPayload(StrictModel):
    revisada: bool = True
    observacao: str | None = Field(default=None, max_length=10000)


class IrrelevantePayload(StrictModel):
    motivo: str | None = Field(default=None, max_length=4000)


class ReclassificacaoPayload(StrictModel):
    revisada: bool = False
    subtitulo: str | None = Field(default=None, max_length=10000)
    score_relevancia: int = Field(default=0, ge=0)
    observacao: str | None = Field(default=None, max_length=10000)


class SchedulerConfigPayload(StrictModel):
    scheduler_enabled: bool
    scheduler_run_on_start: bool
    scheduler_horarios: list[str] = Field(min_length=1, max_length=24)
    scheduler_max_extractions_per_run: int = Field(ge=1, le=1000)
    scheduler_max_validations_per_run: int = Field(ge=1, le=1000)
    reinicio_servicos_habilitado: bool = True

    @field_validator("scheduler_horarios")
    @classmethod
    def validar_horarios(cls, horarios: list[str]) -> list[str]:
        normalizados: list[str] = []
        for valor in horarios:
            horario = str(valor).strip()
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", horario):
                raise ValueError(f"Horario invalido: {valor}. Use HH:MM.")
            normalizados.append(horario)
        if len(set(normalizados)) != len(normalizados):
            raise ValueError("A lista de horarios nao pode conter duplicatas.")
        return sorted(normalizados)


class MonitorJobPayload(StrictModel):
    limite_extracao: int = Field(default=100, ge=1, le=1000)
    limite_validacao: int = Field(default=100, ge=1, le=1000)


class ExportacaoPayload(StrictModel):
    formato: Literal["csv", "json", "html"]
    filtros: "ExportacaoFiltros | None" = None
    salvar: bool = False


class ExportacaoFiltros(StrictModel):
    texto_livre: str | None = Field(default=None, max_length=500)
    fonte_id: int | None = Field(default=None, ge=1)
    tipo_fonte: str | None = Field(default=None, max_length=100)
    orgao_oficial: str | None = Field(default=None, max_length=255)
    municipio: str | None = Field(default=None, max_length=255)
    tema: str | None = Field(default=None, max_length=255)
    palavra_chave: str | None = Field(default=None, max_length=255)
    revisada: bool | None = None
    data_inicio: str | None = Field(default=None, max_length=40)
    data_fim: str | None = Field(default=None, max_length=40)
    score_minimo: int | None = Field(default=None, ge=0)
    limite: int = Field(default=1000, ge=1, le=5000)
    incluir_irrelevantes: bool = False
    somente_nao_revisadas: bool = False


ExportacaoPayload.model_rebuild()
