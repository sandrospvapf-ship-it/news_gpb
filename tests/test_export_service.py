from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from services import export_service


class _RelogioFixo:
    @classmethod
    def now(cls):
        return datetime(2026, 10, 20, 12, 34, 56)


def _noticia(identificador: int, titulo: str):
    return SimpleNamespace(
        id=identificador,
        fonte=SimpleNamespace(nome="Fonte de teste"),
        tipo_fonte="jornalistica",
        orgao_oficial=None,
        titulo=titulo,
        subtitulo="Subtitulo",
        autor="Autor",
        data_publicacao=datetime(2026, 10, 20, 10, 0),
        data_coleta=datetime(2026, 10, 20, 11, 0),
        municipios_encontrados="[]",
        temas_encontrados="{}",
        palavras_chave_encontradas="[]",
        score_relevancia=10,
        revisada=True,
        url="https://example.test/noticia",
        texto_resumo="Resumo",
        texto="Texto completo",
    )


@pytest.mark.parametrize(
    ("exportador", "extensao"),
    [
        (export_service.exportar_noticias_csv, "csv"),
        (export_service.exportar_noticias_json, "json"),
        (export_service.exportar_noticias_html, "html"),
    ],
)
def test_exportacao_persistente_nao_colide_no_mesmo_segundo(
    monkeypatch,
    tmp_path,
    exportador,
    extensao,
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(export_service, "datetime", _RelogioFixo)

    primeiro = Path(exportador([_noticia(1, "Primeira noticia")]))
    conteudo_original = primeiro.read_bytes()
    segundo = Path(exportador([_noticia(2, "Segunda noticia")]))

    assert primeiro.name == f"noticias_relevantes_20261020_123456.{extensao}"
    assert segundo.name == f"noticias_relevantes_20261020_123456_01.{extensao}"
    assert primeiro != segundo
    assert primeiro.read_bytes() == conteudo_original
    assert segundo.is_file()


def test_reserva_de_nome_e_atomica_em_exportacoes_concorrentes(
    monkeypatch,
    tmp_path,
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(export_service, "datetime", _RelogioFixo)

    with ThreadPoolExecutor(max_workers=8) as executor:
        caminhos = list(
            executor.map(
                lambda indice: export_service.exportar_noticias_json(
                    [_noticia(indice, f"Noticia {indice}")]
                ),
                range(20),
            )
        )

    assert len(set(caminhos)) == 20
    assert all(Path(caminho).is_file() for caminho in caminhos)
