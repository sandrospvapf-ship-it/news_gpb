from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


FUSO_HORARIO_LOCAL = ZoneInfo("America/Sao_Paulo")


def converter_utc_para_horario_local(data: datetime | None) -> datetime | None:
    """Converte datas gravadas em UTC para o horario local do projeto."""
    if data is None:
        return None

    if data.tzinfo is None:
        data = data.replace(tzinfo=timezone.utc)

    return data.astimezone(FUSO_HORARIO_LOCAL).replace(tzinfo=None)


def formatar_data_execucao_local(
    data: datetime | None,
    formato: str = "%d/%m/%Y %H:%M",
    vazio: str = "",
) -> str:
    """Formata timestamps de execucao, gravados em UTC, no horario de Sao Paulo."""
    data_local = converter_utc_para_horario_local(data)
    if data_local is None:
        return vazio
    return data_local.strftime(formato)
