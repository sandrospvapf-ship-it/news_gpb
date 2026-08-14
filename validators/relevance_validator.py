from __future__ import annotations

from validators.keyword_validator import encontrar_palavras_chave_no_texto
from validators.municipality_validator import encontrar_municipios_no_texto
from validators.text_normalizer import preparar_texto_para_busca


def _achatar_palavras_chave(temas_encontrados: dict) -> list[dict]:
    palavras: list[dict] = []
    for tema, itens in temas_encontrados.items():
        for item in itens:
            item_com_tema = dict(item)
            item_com_tema["tema"] = tema
            palavras.append(item_com_tema)
    return palavras


def validar_relevancia_texto(
    titulo: str | None,
    subtitulo: str | None,
    texto: str | None,
    municipios: list,
    palavras_chave: list,
) -> dict:
    """Valida a regra central: municipio monitorado + palavra-chave tematica."""
    texto_normalizado = preparar_texto_para_busca(titulo, subtitulo, texto)
    if len(texto_normalizado) < 20:
        return {
            "relevante": False,
            "municipios_encontrados": [],
            "temas_encontrados": {},
            "palavras_chave_encontradas": [],
            "motivo": "Texto vazio ou insuficiente.",
        }

    municipios_encontrados = encontrar_municipios_no_texto(
        texto_normalizado,
        municipios,
    )
    temas_encontrados = encontrar_palavras_chave_no_texto(
        texto_normalizado,
        palavras_chave,
    )
    palavras_encontradas = _achatar_palavras_chave(temas_encontrados)

    tem_municipio = bool(municipios_encontrados)
    tem_palavra = bool(palavras_encontradas)

    if tem_municipio and tem_palavra:
        motivo = "Contém município monitorado e palavra-chave temática."
    elif not tem_municipio and not tem_palavra:
        motivo = "Não contém município monitorado nem palavra-chave temática."
    elif not tem_municipio:
        motivo = "Não contém município monitorado."
    else:
        motivo = "Não contém palavra-chave temática."

    return {
        "relevante": tem_municipio and tem_palavra,
        "municipios_encontrados": municipios_encontrados,
        "temas_encontrados": temas_encontrados,
        "palavras_chave_encontradas": palavras_encontradas,
        "motivo": motivo,
    }
