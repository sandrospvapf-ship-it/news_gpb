from datetime import datetime
from types import SimpleNamespace

from services.reviewed_news_service import _serializar


def test_filtros_estruturados_preservam_termos_e_ocorrencias():
    noticia = SimpleNamespace(
        id=1, slug="teste", data_publicacao=datetime(2020, 1, 1),
        titulo="Teste", subtitulo="Teste", texto="Texto", texto_resumo="Resumo",
        municipios_encontrados='[{"nome": "Guarapuava"}, {"termo_encontrado": "Pinhão"}]',
        temas_encontrados='{"Segurança": ["operação"], "Sem ocorrência": []}',
        palavras_chave_encontradas='[{"termo": "Polícia Federal"}, "prisão"]',
        fonte=SimpleNamespace(nome="Fonte de teste"), tipo_fonte="oficial",
        url="https://example.test/noticia",
        ocorrencias=[
            SimpleNamespace(tipo_ocorrencia="municipio", termo="Guarapuava"),
            SimpleNamespace(tipo_ocorrencia="tema", termo="Justiça"),
            SimpleNamespace(tipo_ocorrencia="palavra_chave", termo="operação"),
        ],
    )

    dados = _serializar(noticia, datetime(2026, 1, 1))

    assert dados["ultimos_30_dias"] is False
    assert dados["fonte"] == "Fonte de teste"
    assert dados["tipo_fonte"] == "oficial"
    assert dados["filtros"] == {
        "municipio": ["Guarapuava", "Pinhão"],
        "tema": ["Segurança", "Justiça"],
        "palavra_chave": ["Polícia Federal", "prisão", "operação"],
    }

    noticia.tipo_fonte = None
    noticia.municipios_encontrados = None
    noticia.temas_encontrados = None
    noticia.palavras_chave_encontradas = None
    noticia.ocorrencias = []
    dados = _serializar(noticia, datetime(2026, 1, 1))
    assert dados["tipo_fonte"] == "nao_informado"
    assert dados["filtros"] == {"municipio": [], "tema": [], "palavra_chave": []}
