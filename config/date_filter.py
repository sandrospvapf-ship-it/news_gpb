from __future__ import annotations

import os
from datetime import date, datetime, time
from pathlib import Path

from dateutil import parser as date_parser
from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

DATA_MINIMA_PADRAO = "2026-06-01"


def obter_data_minima_publicacao() -> datetime:
    """Retorna a data minima global para processar noticias."""
    valor = (os.getenv("NEWS_MIN_PUBLICATION_DATE") or DATA_MINIMA_PADRAO).strip()
    try:
        data = date_parser.parse(valor, dayfirst=False).date()
    except (ValueError, TypeError, OverflowError):
        data = date_parser.parse(DATA_MINIMA_PADRAO, dayfirst=False).date()
    return datetime.combine(data, time.min)


def converter_para_datetime(valor) -> datetime | None:
    """Converte valores comuns de data para datetime sem timezone."""
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor.replace(tzinfo=None)
    if isinstance(valor, date):
        return datetime.combine(valor, time.min)

    try:
        texto = str(valor).strip()
        if not texto:
            return None
        if texto[:10].count("-") == 2 and texto[:4].isdigit():
            data = date_parser.isoparse(texto)
        else:
            data = date_parser.parse(texto, fuzzy=True, dayfirst=True)
        return data.replace(tzinfo=None)
    except (ValueError, TypeError, OverflowError):
        return None


def descrever_data_minima_publicacao() -> str:
    return obter_data_minima_publicacao().strftime("%d/%m/%Y")


def data_publicacao_permitida(data_publicacao: datetime | date | None) -> bool:
    """Permite datas desconhecidas, mas bloqueia datas conhecidas anteriores ao corte."""
    if data_publicacao is None:
        return True

    data_minima = obter_data_minima_publicacao()
    if isinstance(data_publicacao, datetime):
        data_comparacao = data_publicacao.replace(tzinfo=None)
    else:
        data_comparacao = datetime.combine(data_publicacao, time.min)
    return data_comparacao >= data_minima


def motivo_data_antiga(data_publicacao: datetime | date | None) -> str:
    data_texto = (
        data_publicacao.strftime("%d/%m/%Y")
        if data_publicacao is not None
        else "data desconhecida"
    )
    return (
        "Noticia ignorada por data de publicacao anterior a "
        f"{descrever_data_minima_publicacao()} (data encontrada: {data_texto})."
    )
