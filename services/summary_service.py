from __future__ import annotations

import math
import re
import unicodedata


PALAVRAS_PARADA = {
    "a",
    "ao",
    "aos",
    "as",
    "com",
    "como",
    "da",
    "das",
    "de",
    "do",
    "dos",
    "e",
    "em",
    "entre",
    "foi",
    "foram",
    "na",
    "nas",
    "no",
    "nos",
    "o",
    "os",
    "ou",
    "para",
    "pela",
    "pelas",
    "pelo",
    "pelos",
    "por",
    "que",
    "se",
    "sem",
    "sua",
    "suas",
    "seu",
    "seus",
    "um",
    "uma",
    "uns",
    "umas",
    "tambem",
    "também",
    "apos",
    "após",
    "sobre",
    "contra",
    "mais",
    "menos",
    "ja",
    "já",
    "ser",
    "sao",
    "são",
    "ter",
    "tem",
    "esta",
    "está",
    "este",
    "essa",
    "esse",
    "isso",
    "pela",
    "nesta",
    "neste",
}


def _normalizar_espacos(texto: str | None) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip()


def _normalizar_token(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(caractere for caractere in texto if not unicodedata.combining(caractere))
    return texto


def _tokenizar(texto: str | None) -> list[str]:
    texto_normalizado = _normalizar_token(str(texto or ""))
    tokens = re.findall(r"[a-z0-9][a-z0-9-]{2,}", texto_normalizado)
    return [
        token
        for token in tokens
        if token not in PALAVRAS_PARADA and len(token) >= 3
    ]


def _dividir_frases(texto: str) -> list[str]:
    texto = re.sub(r"\n{2,}", ". ", texto)
    partes = re.split(r"(?<=[.!?])\s+(?=[A-ZÁÀÂÃÉÊÍÓÔÕÚÇ0-9])", texto)
    frases = [_normalizar_espacos(parte) for parte in partes]
    return [frase for frase in frases if len(frase) >= 35]


def _limitar_sem_cortar_palavra(texto: str, limite: int) -> str:
    texto = _normalizar_espacos(texto)
    if len(texto) <= limite:
        return texto

    limite_util = max(1, limite - 3)
    corte = texto[:limite_util].rstrip()
    ultimo_espaco = corte.rfind(" ")
    if ultimo_espaco > limite_util * 0.65:
        corte = corte[:ultimo_espaco]
    return f"{corte.rstrip()}..."


def gerar_resumo_extrativo(
    texto: str | None,
    titulo: str | None = None,
    subtitulo: str | None = None,
    limite: int = 500,
    max_frases: int = 3,
) -> str:
    """Gera um resumo extrativo simples, sem servicos externos.

    O metodo escolhe frases do proprio texto por frequencia de termos,
    proximidade com titulo/subtitulo e posicao no artigo.
    """
    texto_limpo = _normalizar_espacos(texto)
    if not texto_limpo:
        return _limitar_sem_cortar_palavra(subtitulo or titulo or "", limite)

    frases = _dividir_frases(texto_limpo)
    if not frases:
        return _limitar_sem_cortar_palavra(texto_limpo, limite)

    tokens_texto = _tokenizar(texto_limpo)
    if not tokens_texto:
        return _limitar_sem_cortar_palavra(" ".join(frases[:max_frases]), limite)

    frequencias: dict[str, int] = {}
    for token in tokens_texto:
        frequencias[token] = frequencias.get(token, 0) + 1

    tokens_titulo = set(_tokenizar(titulo))
    tokens_subtitulo = set(_tokenizar(subtitulo))
    pontuadas: list[tuple[int, float, str]] = []

    for indice, frase in enumerate(frases):
        tokens = _tokenizar(frase)
        if not tokens:
            continue

        pontuacao = sum(frequencias.get(token, 0) for token in tokens)
        pontuacao = pontuacao / math.sqrt(len(tokens))

        conjunto = set(tokens)
        if tokens_titulo:
            pontuacao += len(conjunto & tokens_titulo) * 1.8
        if tokens_subtitulo:
            pontuacao += len(conjunto & tokens_subtitulo) * 1.2

        if indice == 0:
            pontuacao += 2.0
        elif indice <= 2:
            pontuacao += 1.0

        if re.search(r"\d", frase):
            pontuacao += 0.25

        pontuadas.append((indice, pontuacao, frase))

    if not pontuadas:
        return _limitar_sem_cortar_palavra(texto_limpo, limite)

    melhores = sorted(pontuadas, key=lambda item: item[1], reverse=True)[:max_frases]
    melhores_ordenadas = sorted(melhores, key=lambda item: item[0])
    resumo = " ".join(frase for _, _, frase in melhores_ordenadas)

    return _limitar_sem_cortar_palavra(resumo, limite)
