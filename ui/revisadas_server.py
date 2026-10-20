from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlparse

from sqlalchemy import func


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from database.db import SessionLocal
from database.models import ExecucaoMonitoramento, Noticia
from services.auth_service import (
    SESSION_COOKIE_NAME,
    autenticar_usuario,
    auth_configurada,
    criar_token_sessao,
    obter_config_auth,
    obter_usuario_token_sessao,
)
from database.repositories import marcar_noticia_como_irrelevante
from services.summary_service import gerar_resumo_extrativo
from services.timezone_service import formatar_data_execucao_local


HTML_PATH = Path(__file__).with_name("noticias_revisadas.html")
PF_IMAGE_PATH = PROJECT_ROOT / "images" / "pf.png"
DEFAULT_HOST = os.getenv("REVISADAS_HOST", "0.0.0.0")
DEFAULT_PORT = int(os.getenv("REVISADAS_PORT", "8600"))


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


def _texto_palavras_chave(valor: str | None) -> str:
    dados = _carregar_json(valor)
    if not dados:
        return ""

    termos: list[str] = []
    if isinstance(dados, list):
        for item in dados:
            if isinstance(item, dict):
                termo = item.get("termo") or item.get("termo_encontrado")
            else:
                termo = str(item)
            if termo:
                termos.append(str(termo))
    elif isinstance(dados, dict):
        for tema, itens in dados.items():
            if isinstance(itens, list):
                for item in itens:
                    if isinstance(item, dict):
                        termo = item.get("termo") or item.get("termo_encontrado")
                    else:
                        termo = str(item)
                    if termo:
                        termos.append(str(termo))
            elif itens:
                termos.append(str(tema))
    else:
        termos.append(str(dados))

    return ", ".join(dict.fromkeys(termos))


def _resumir_texto(texto: str | None, limite: int = 340) -> str:
    return gerar_resumo_extrativo(texto, limite=limite)


def _limitar_primeiros_caracteres(texto: str | None, limite: int = 500) -> str:
    texto_limpo = " ".join(str(texto or "").split())
    return texto_limpo[:limite].rstrip()


def _data_iso(valor: datetime | None) -> str:
    return valor.isoformat() if valor else ""


def _data_exibicao(valor: datetime | None) -> str:
    return valor.strftime("%d/%m/%Y") if valor else ""


def _url_segura(url: str | None) -> str:
    valor = (url or "").strip()
    partes = urlparse(valor)
    if partes.scheme in {"http", "https"} and partes.netloc:
        return valor
    return "#"


def _data_referencia_noticia(noticia: Noticia) -> datetime | None:
    """Define a data exibida na pagina dinamica.

    A prioridade segue a tela do Streamlit, mas acrescenta a data da extracao
    antes da coleta quando a data real de publicacao nao foi encontrada.
    """
    if noticia.data_publicacao:
        return noticia.data_publicacao
    if noticia.texto_extraido and noticia.texto_extraido.data_publicacao:
        return noticia.texto_extraido.data_publicacao
    if noticia.texto_extraido and noticia.texto_extraido.created_at:
        return noticia.texto_extraido.created_at
    if noticia.data_coleta:
        return noticia.data_coleta
    return None


def _ultima_validacao_em(session) -> str:
    execucoes = (
        session.query(ExecucaoMonitoramento)
        .filter(ExecucaoMonitoramento.data_fim.isnot(None))
        .order_by(ExecucaoMonitoramento.data_fim.desc())
        .limit(100)
        .all()
    )
    for execucao in execucoes:
        try:
            resumo = json.loads(execucao.resumo_json or "{}")
        except json.JSONDecodeError:
            continue
        validacao = resumo.get("validacao")
        if isinstance(validacao, dict) and "total_processados" in validacao:
            return formatar_data_execucao_local(execucao.data_fim)
    return "Nenhuma validacao registrada"


def _noticia_revisada_para_dict(
    noticia: Noticia,
    limite_30_dias: datetime,
) -> dict:
    data_referencia = _data_referencia_noticia(noticia)
    resumo = (
        noticia.texto_resumo
        or gerar_resumo_extrativo(
            noticia.texto,
            titulo=noticia.titulo,
            subtitulo=noticia.subtitulo,
            limite=500,
        )
        or noticia.subtitulo
        or noticia.titulo
        or ""
    )
    return {
        "id": noticia.id,
        "slug": noticia.slug,
        "data": _data_exibicao(data_referencia),
        "data_iso": _data_iso(data_referencia),
        "ultimos_30_dias": bool(
            data_referencia and data_referencia >= limite_30_dias
        ),
        "titulo": noticia.titulo or noticia.subtitulo or "Sem titulo",
        "subtitulo": noticia.subtitulo or noticia.titulo or "",
        "resumo": resumo,
        "texto": resumo,
        "texto_completo": noticia.texto or "",
        "cidade": _texto_municipios(noticia.municipios_encontrados),
        "fonte": noticia.fonte.nome if noticia.fonte else "",
        "palavras_chave": _texto_palavras_chave(
            noticia.palavras_chave_encontradas
        ),
        "url": _url_segura(noticia.url),
    }


def listar_noticias_revisadas(admin: bool = False) -> dict:
    """Consulta em tempo real as noticias revisadas para a pagina HTML."""
    limite_30_dias = datetime.utcnow() - timedelta(days=30)
    session = SessionLocal()
    try:
        noticias = (
            session.query(Noticia)
            .filter(Noticia.revisada.is_(True))
            .order_by(
                func.coalesce(Noticia.data_publicacao, Noticia.data_coleta).desc(),
                Noticia.id.desc(),
            )
            .all()
        )

        itens = [
            _noticia_revisada_para_dict(noticia, limite_30_dias)
            for noticia in noticias
        ]

        return {
            "ultima_validacao_em": _ultima_validacao_em(session),
            "total": len(itens),
            "admin": admin,
            "noticias": itens,
        }
    finally:
        session.close()


def obter_noticia_revisada(
    identificador: int | str,
    admin: bool = False,
) -> dict | None:
    limite_30_dias = datetime.utcnow() - timedelta(days=30)
    session = SessionLocal()
    try:
        query = session.query(Noticia).filter(Noticia.revisada.is_(True))
        if isinstance(identificador, int) or str(identificador).isdigit():
            query = query.filter(Noticia.id == int(identificador))
        else:
            query = query.filter(Noticia.slug == str(identificador))
        noticia = query.first()
        if not noticia:
            return None
        return {
            "ultima_validacao_em": _ultima_validacao_em(session),
            "admin": admin,
            "noticia": _noticia_revisada_para_dict(noticia, limite_30_dias),
        }
    finally:
        session.close()


class RevisadasHandler(BaseHTTPRequestHandler):
    def _cookie_sessao(self) -> str | None:
        cookies = self.headers.get("Cookie", "")
        for item in cookies.split(";"):
            nome, separador, valor = item.strip().partition("=")
            if separador and nome == SESSION_COOKIE_NAME:
                return valor
        return None

    def _usuario_autenticado(self) -> str | None:
        config = obter_config_auth()
        if not config.enabled:
            return "admin"
        return obter_usuario_token_sessao(self._cookie_sessao(), ambiente="dynamic")

    def _usuario_admin(self) -> bool:
        return self._usuario_autenticado() == "admin"

    def _redirecionar(self, destino: str) -> None:
        self.send_response(303)
        self.send_header("Location", destino)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _redirecionar_permanente(self, destino: str) -> None:
        self.send_response(308)
        self.send_header("Location", destino)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _enviar_login(self, erro: str = "") -> None:
        config = obter_config_auth()
        if config.enabled and not auth_configurada(config):
            conteudo = """
<!doctype html>
<html lang="pt-BR">
<head><meta charset="utf-8"><title>Login</title></head>
<body><p>Autenticacao ativa, mas credenciais nao configuradas.</p></body>
</html>
""".encode("utf-8")
            self._enviar_bytes(conteudo, "text/html; charset=utf-8", status=500)
            return

        mensagem = (
            '<p class="erro">Usuario ou senha invalidos.</p>' if erro else ""
        )
        conteudo = f"""
<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Acesso - Noticias revisadas</title>
  <style>
    body {{
      margin: 0;
      min-height: 100vh;
      display: grid;
      place-items: center;
      font-family: "Segoe UI", Arial, sans-serif;
      background: #f3f6fa;
      color: #182235;
    }}
    form {{
      width: min(380px, calc(100% - 32px));
      padding: 24px;
      border: 1px solid #d5deea;
      border-radius: 8px;
      background: #ffffff;
      box-shadow: 0 14px 28px rgba(7, 24, 47, 0.08);
    }}
    h1 {{
      margin: 0 0 18px;
      color: #07182f;
      font-size: 24px;
    }}
    label {{
      display: block;
      margin-top: 12px;
      font-weight: 700;
    }}
    input {{
      width: 100%;
      margin-top: 6px;
      padding: 10px 12px;
      border: 1px solid #d5deea;
      border-radius: 6px;
      font-size: 15px;
      box-sizing: border-box;
    }}
    button {{
      width: 100%;
      margin-top: 18px;
      padding: 11px 14px;
      border: 0;
      border-radius: 6px;
      background: #0e3568;
      color: #ffffff;
      font-weight: 800;
      cursor: pointer;
    }}
    button:hover {{
      background: #07182f;
    }}
    .erro {{
      margin: 0 0 12px;
      color: #9f1239;
      font-weight: 700;
    }}
  </style>
</head>
<body>
  <form method="post" action="/login">
    <h1>Area administrativa</h1>
    {mensagem}
    <label>Usuario<input name="usuario" autocomplete="username" required></label>
    <label>Senha<input name="senha" type="password" autocomplete="current-password" required></label>
    <button type="submit">Entrar</button>
    <p><a href="/noticias-revisadas">Voltar para as noticias</a></p>
  </form>
</body>
</html>
""".encode("utf-8")
        self._enviar_bytes(conteudo, "text/html; charset=utf-8")

    def _enviar_cookie_sessao(self, token: str) -> None:
        max_age = obter_config_auth().session_hours * 3600
        self.send_header(
            "Set-Cookie",
            (
                f"{SESSION_COOKIE_NAME}={token}; Path=/; Max-Age={max_age}; "
                "HttpOnly; SameSite=Lax"
            ),
        )

    def _limpar_cookie_sessao(self) -> None:
        self.send_header(
            "Set-Cookie",
            f"{SESSION_COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax",
        )

    def _redirecionar_com_cookie_sessao(self, destino: str, token: str) -> None:
        self.send_response(303)
        self.send_header("Location", destino)
        self._enviar_cookie_sessao(token)
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _enviar_bytes(
        self,
        conteudo: bytes,
        content_type: str,
        status: int = 200,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(conteudo)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(conteudo)
        self.close_connection = True

    def _enviar_json(self, dados: dict, status: int = 200) -> None:
        conteudo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
        self._enviar_bytes(conteudo, "application/json; charset=utf-8", status)

    def do_GET(self) -> None:
        url_requisicao = urlparse(self.path)
        caminho = url_requisicao.path.rstrip("/") or "/"
        parametros = parse_qs(url_requisicao.query)

        if caminho == "/login":
            if self._usuario_admin():
                self._redirecionar("/noticias-revisadas")
            else:
                self._enviar_login()
            return

        if caminho == "/logout":
            self.send_response(303)
            self.send_header("Location", "/noticias-revisadas")
            self._limpar_cookie_sessao()
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            return

        if caminho == "/images/pf.png":
            if not PF_IMAGE_PATH.exists():
                self._enviar_json({"erro": "Imagem nao encontrada."}, status=404)
                return
            self._enviar_bytes(PF_IMAGE_PATH.read_bytes(), "image/png")
            return

        rota_noticia = caminho.startswith("/noticias-revisadas/")
        if caminho in {"/", "/noticias-revisadas"} or rota_noticia:
            if rota_noticia:
                identificador = caminho.removeprefix("/noticias-revisadas/")
                if not identificador or any(
                    caractere not in "abcdefghijklmnopqrstuvwxyz0123456789-"
                    for caractere in identificador
                ):
                    self._enviar_json({"erro": "Noticia invalida."}, status=404)
                    return
            auth_token = parametros.get("auth_token", [""])[0]
            usuario_token = obter_usuario_token_sessao(
                auth_token,
                ambiente="dynamic",
            )
            if usuario_token:
                self._redirecionar_com_cookie_sessao(
                    caminho if rota_noticia else "/noticias-revisadas",
                    criar_token_sessao(usuario_token, ambiente="dynamic"),
                )
                return


            if rota_noticia and identificador.isdigit():
                dados = obter_noticia_revisada(int(identificador))
                if not dados:
                    self._enviar_json(
                        {"erro": "Noticia revisada nao encontrada."},
                        status=404,
                    )
                    return
                self._redirecionar_permanente(
                    f"/noticias-revisadas/{dados['noticia']['slug']}"
                )
                return

            conteudo = HTML_PATH.read_bytes()
            self._enviar_bytes(conteudo, "text/html; charset=utf-8")
            return

        if caminho == "/api/noticias-revisadas":
            try:
                self._enviar_json(
                    listar_noticias_revisadas(admin=self._usuario_admin())
                )
            except Exception as exc:
                self._enviar_json({"erro": str(exc)}, status=500)
            return

        if caminho.startswith("/api/noticias-revisadas/"):
            identificador = caminho.removeprefix("/api/noticias-revisadas/")
            if not identificador:
                self._enviar_json({"erro": "Noticia invalida."}, status=404)
                return
            try:
                dados = obter_noticia_revisada(
                    identificador,
                    admin=self._usuario_admin(),
                )
                if not dados:
                    self._enviar_json(
                        {"erro": "Noticia revisada nao encontrada."},
                        status=404,
                    )
                else:
                    self._enviar_json(dados)
            except Exception as exc:
                self._enviar_json({"erro": str(exc)}, status=500)
            return

        self._enviar_json({"erro": "Rota nao encontrada."}, status=404)

    def do_POST(self) -> None:
        caminho = urlparse(self.path).path.rstrip("/") or "/"

        if caminho.startswith("/api/noticias-revisadas/") and caminho.endswith(
            "/irrelevante"
        ):
            if not self._usuario_admin():
                self._enviar_json(
                    {"erro": "Autenticacao de administrador necessaria."},
                    status=403,
                )
                return
            try:
                partes = [parte for parte in caminho.split("/") if parte]
                noticia_id = int(partes[2])
                session = SessionLocal()
                try:
                    url = marcar_noticia_como_irrelevante(
                        session,
                        noticia_id,
                        motivo_descarte=(
                            "Marcada como irrelevante pela pagina dinamica."
                        ),
                    )
                finally:
                    session.close()
                self._enviar_json({"ok": True, "url": url})
            except Exception as exc:
                self._enviar_json({"erro": str(exc)}, status=400)
            return

        if caminho == "/login":
            tamanho = int(self.headers.get("Content-Length", "0") or "0")
            corpo = self.rfile.read(tamanho).decode("utf-8")
            dados = parse_qs(corpo)
            usuario = dados.get("usuario", [""])[0]
            senha = dados.get("senha", [""])[0]

            if (
                usuario.strip() == "admin"
                and autenticar_usuario(usuario, senha, ambiente="dynamic")
            ):
                self.send_response(303)
                self.send_header("Location", "/noticias-revisadas")
                self._enviar_cookie_sessao(
                    criar_token_sessao(usuario, ambiente="dynamic")
                )
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                return

            self._enviar_login("credenciais_invalidas")
            return

        self._enviar_json({"erro": "Rota nao encontrada."}, status=404)

    def log_message(self, formato: str, *args) -> None:
        print(f"{self.address_string()} - {formato % args}")


def iniciar_servidor(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> None:
    servidor = ThreadingHTTPServer((host, port), RevisadasHandler)
    print(f"Pagina de noticias revisadas: http://{host}:{port}")
    print("Pressione Ctrl+C para encerrar.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    iniciar_servidor()
