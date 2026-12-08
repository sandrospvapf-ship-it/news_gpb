from __future__ import annotations

import csv
import html
from io import StringIO
import json
from datetime import datetime
from pathlib import Path
from typing import Any, TextIO

from services.summary_service import gerar_resumo_extrativo


def garantir_pasta_exportacoes() -> Path:
    """Cria a pasta local de exportacoes, se necessario."""
    pasta = Path("exports")
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def _formatar_data(valor) -> str | None:
    if valor is None:
        return None
    if hasattr(valor, "isoformat"):
        return valor.isoformat()
    return str(valor)


def _carregar_json(valor: str | None):
    if not valor:
        return []
    try:
        return json.loads(valor)
    except json.JSONDecodeError:
        return valor


def _texto_municipios(valor: str | None) -> str:
    dados = _carregar_json(valor)
    if not dados:
        return ""
    if isinstance(dados, list):
        nomes: list[str] = []
        for item in dados:
            if isinstance(item, dict):
                nome = item.get("nome") or item.get("termo_encontrado")
            else:
                nome = str(item)
            if nome:
                nomes.append(str(nome))
        return ", ".join(dict.fromkeys(nomes))
    return str(dados)


def _titulo_ou_subtitulo(noticia) -> str:
    return noticia.titulo or noticia.subtitulo or "Noticia sem titulo"


def _trecho_texto_noticia(noticia, limite: int = 280) -> str:
    texto = _resumo_noticia(noticia, limite=500)
    texto_limpo = " ".join(str(texto).split())
    if len(texto_limpo) <= limite:
        return texto_limpo

    corte = texto_limpo[:limite].rstrip()
    ultimo_espaco = corte.rfind(" ")
    if ultimo_espaco > limite * 0.6:
        corte = corte[:ultimo_espaco]
    return f"{corte.rstrip()}..."


def _resumo_noticia(noticia, limite: int = 500) -> str:
    return noticia.texto_resumo or gerar_resumo_extrativo(
        noticia.texto,
        titulo=noticia.titulo,
        subtitulo=noticia.subtitulo,
        limite=limite,
    )


def _formatar_data_brasileira(valor) -> str:
    if valor is None:
        return ""
    if hasattr(valor, "strftime"):
        return valor.strftime("%d/%m/%Y")
    return str(valor)


def _campo_json_csv(valor: str | None) -> str:
    carregado = _carregar_json(valor)
    return json.dumps(carregado, ensure_ascii=False)


def _noticia_para_linha_csv(noticia) -> dict[str, Any]:
    return {
        "id": noticia.id,
        "fonte": noticia.fonte.nome if noticia.fonte else "",
        "tipo_fonte": noticia.tipo_fonte,
        "orgao_oficial": noticia.orgao_oficial,
        "titulo": noticia.titulo,
        "subtitulo": noticia.subtitulo,
        "autor": noticia.autor,
        "data_publicacao": _formatar_data(noticia.data_publicacao),
        "data_coleta": _formatar_data(noticia.data_coleta),
        "municipios_encontrados": _campo_json_csv(noticia.municipios_encontrados),
        "temas_encontrados": _campo_json_csv(noticia.temas_encontrados),
        "palavras_chave_encontradas": _campo_json_csv(
            noticia.palavras_chave_encontradas
        ),
        "score_relevancia": noticia.score_relevancia,
        "revisada": noticia.revisada,
        "url": noticia.url,
        "texto_resumo": _resumo_noticia(noticia),
    }


def _noticia_para_dict_json(noticia) -> dict[str, Any]:
    return {
        "id": noticia.id,
        "fonte": noticia.fonte.nome if noticia.fonte else "",
        "tipo_fonte": noticia.tipo_fonte,
        "orgao_oficial": noticia.orgao_oficial,
        "titulo": noticia.titulo,
        "subtitulo": noticia.subtitulo,
        "autor": noticia.autor,
        "data_publicacao": _formatar_data(noticia.data_publicacao),
        "data_coleta": _formatar_data(noticia.data_coleta),
        "municipios_encontrados": _carregar_json(noticia.municipios_encontrados),
        "temas_encontrados": _carregar_json(noticia.temas_encontrados),
        "palavras_chave_encontradas": _carregar_json(
            noticia.palavras_chave_encontradas
        ),
        "score_relevancia": noticia.score_relevancia,
        "revisada": noticia.revisada,
        "url": noticia.url,
        "texto_resumo": _resumo_noticia(noticia),
    }


def _caminho_padrao(extensao: str) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    pasta = garantir_pasta_exportacoes()
    caminho = pasta / f"noticias_relevantes_{timestamp}.{extensao}"
    sequencia = 1
    while caminho.exists():
        caminho = pasta / (
            f"noticias_relevantes_{timestamp}_{sequencia:02d}.{extensao}"
        )
        sequencia += 1
    return caminho


def _abrir_destino_exportacao(
    extensao: str,
    caminho_arquivo: str | None,
    *,
    encoding: str,
    newline: str | None = None,
) -> tuple[Path, TextIO]:
    """Abre um destino sem sobrescrever exportacoes automaticas concorrentes."""
    if caminho_arquivo:
        caminho = Path(caminho_arquivo)
        caminho.parent.mkdir(parents=True, exist_ok=True)
        return caminho, caminho.open("w", encoding=encoding, newline=newline)

    while True:
        caminho = _caminho_padrao(extensao)
        try:
            return caminho, caminho.open("x", encoding=encoding, newline=newline)
        except FileExistsError:
            # Outro processo reservou o mesmo nome entre a verificacao e a abertura.
            continue


def exportar_noticias_csv(
    noticias: list,
    caminho_arquivo: str | None = None,
) -> str:
    linhas = [_noticia_para_linha_csv(noticia) for noticia in noticias]

    campos = [
        "id",
        "fonte",
        "tipo_fonte",
        "orgao_oficial",
        "titulo",
        "subtitulo",
        "autor",
        "data_publicacao",
        "data_coleta",
        "municipios_encontrados",
        "temas_encontrados",
        "palavras_chave_encontradas",
        "score_relevancia",
        "revisada",
        "url",
        "texto_resumo",
    ]

    caminho, arquivo = _abrir_destino_exportacao(
        "csv",
        caminho_arquivo,
        encoding="utf-8-sig",
        newline="",
    )
    with arquivo:
        writer = csv.DictWriter(arquivo, fieldnames=campos)
        writer.writeheader()
        writer.writerows(linhas)

    return str(caminho)


def exportar_noticias_json(
    noticias: list,
    caminho_arquivo: str | None = None,
) -> str:
    dados = [_noticia_para_dict_json(noticia) for noticia in noticias]

    caminho, arquivo = _abrir_destino_exportacao(
        "json",
        caminho_arquivo,
        encoding="utf-8",
    )
    with arquivo:
        json.dump(dados, arquivo, ensure_ascii=False, indent=2)

    return str(caminho)


def gerar_html_noticias_em_memoria(noticias: list) -> str:
    """Gera uma pagina HTML simples em memoria para download/arquivo."""
    linhas_html: list[str] = []
    for noticia in noticias:
        data = _formatar_data_brasileira(noticia.data_publicacao or noticia.data_coleta)
        titulo = _titulo_ou_subtitulo(noticia)
        municipios = _texto_municipios(noticia.municipios_encontrados)
        trecho = _trecho_texto_noticia(noticia)
        url = noticia.url or "#"

        linhas_html.append(
            "          <tr>"
            f"<td>{html.escape(data)}</td>"
            f"<td>{html.escape(titulo)}</td>"
            f"<td>{html.escape(municipios)}</td>"
            "<td>"
            f"<a href=\"{html.escape(url, quote=True)}\" target=\"_blank\" rel=\"noopener\">"
            f"{html.escape(trecho or 'Abrir noticia')}"
            "</a>"
            "</td>"
            "</tr>"
        )

    gerado_em = datetime.now().strftime("%d/%m/%Y %H:%M")
    total = len(noticias)
    corpo_tabela = "\n".join(linhas_html) or (
        "          <tr><td colspan=\"4\" class=\"vazio\">"
        "Nenhuma noticia encontrada.</td></tr>"
    )

    return f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Noticias extraidas e filtradas</title>
  <style>
    :root {{
      color-scheme: light;
      --borda: #d7dde5;
      --cabecalho: #eef3f8;
      --texto: #1f2937;
      --muted: #667085;
      --link: #0f5ca8;
      --linha: #fafbfd;
    }}
    body {{
      margin: 0;
      font-family: Arial, Helvetica, sans-serif;
      color: var(--texto);
      background: #ffffff;
    }}
    main {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 28px 18px 40px;
    }}
    h1 {{
      margin: 0 0 6px;
      font-size: 24px;
      line-height: 1.25;
    }}
    .meta {{
      margin: 0 0 22px;
      color: var(--muted);
      font-size: 14px;
    }}
    .tabela-wrap {{
      overflow-x: auto;
      border: 1px solid var(--borda);
      border-radius: 8px;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      min-width: 860px;
    }}
    th, td {{
      padding: 12px 14px;
      border-bottom: 1px solid var(--borda);
      text-align: left;
      vertical-align: top;
      font-size: 14px;
      line-height: 1.4;
    }}
    th {{
      background: var(--cabecalho);
      font-size: 13px;
      text-transform: uppercase;
      letter-spacing: .02em;
    }}
    tbody tr:nth-child(even) {{
      background: var(--linha);
    }}
    tbody tr:last-child td {{
      border-bottom: 0;
    }}
    td:nth-child(1) {{
      width: 105px;
      white-space: nowrap;
    }}
    td:nth-child(2) {{
      width: 28%;
      font-weight: 600;
    }}
    td:nth-child(3) {{
      width: 18%;
    }}
    a {{
      color: var(--link);
      text-decoration: none;
    }}
    a:hover {{
      text-decoration: underline;
    }}
    .vazio {{
      text-align: center;
      color: var(--muted);
      padding: 28px;
    }}
  </style>
</head>
<body>
  <main>
    <h1>Noticias extraidas e filtradas</h1>
    <p class="meta">Total: {total} noticia(s). Gerado em {html.escape(gerado_em)}.</p>
    <div class="tabela-wrap">
      <table>
        <thead>
          <tr>
            <th>Data</th>
            <th>Titulo ou subtitulo</th>
            <th>Municipio</th>
            <th>Trecho com link</th>
          </tr>
        </thead>
        <tbody>
{corpo_tabela}
        </tbody>
      </table>
    </div>
  </main>
</body>
</html>
"""


def exportar_noticias_html(
    noticias: list,
    caminho_arquivo: str | None = None,
) -> str:
    """Gera uma pagina HTML simples com as noticias relevantes filtradas."""
    conteudo = gerar_html_noticias_em_memoria(noticias)
    caminho, arquivo = _abrir_destino_exportacao(
        "html",
        caminho_arquivo,
        encoding="utf-8",
    )
    with arquivo:
        arquivo.write(conteudo)
    return str(caminho)


def gerar_csv_noticias_em_memoria(noticias: list) -> bytes:
    """Gera CSV em memoria para download pela interface web."""
    campos = [
        "id",
        "fonte",
        "tipo_fonte",
        "orgao_oficial",
        "titulo",
        "subtitulo",
        "autor",
        "data_publicacao",
        "data_coleta",
        "municipios_encontrados",
        "temas_encontrados",
        "palavras_chave_encontradas",
        "score_relevancia",
        "revisada",
        "url",
        "texto_resumo",
    ]
    buffer = StringIO()
    writer = csv.DictWriter(buffer, fieldnames=campos)
    writer.writeheader()
    writer.writerows(_noticia_para_linha_csv(noticia) for noticia in noticias)
    return buffer.getvalue().encode("utf-8-sig")


def gerar_json_noticias_em_memoria(noticias: list) -> str:
    """Gera JSON em memoria para download pela interface web."""
    dados = [_noticia_para_dict_json(noticia) for noticia in noticias]
    return json.dumps(dados, ensure_ascii=False, indent=2)
