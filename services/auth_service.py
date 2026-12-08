from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(Path(os.getenv("MONITOR_ENV_FILE", str(PROJECT_ROOT / ".env"))))

HASH_ALGORITHM = "pbkdf2_sha256"
DEFAULT_ITERATIONS = 260000
SESSION_COOKIE_NAME = "monitor_noticias_session"


@dataclass(frozen=True)
class AuthConfig:
    enabled: bool
    username: str
    password_hash: str
    session_secret: str
    session_hours: int
    users: dict[str, dict[str, object]]


def _b64encode(valor: bytes) -> str:
    return base64.urlsafe_b64encode(valor).decode("ascii").rstrip("=")


def _b64decode(valor: str) -> bytes:
    padding = "=" * (-len(valor) % 4)
    return base64.urlsafe_b64decode(f"{valor}{padding}".encode("ascii"))


def _env_bool(nome: str, padrao: bool = False) -> bool:
    valor = os.getenv(nome)
    if valor is None:
        return padrao
    return valor.strip().lower() in {"1", "true", "sim", "s", "yes", "y"}


def _env_int(nome: str, padrao: int) -> int:
    try:
        return int(os.getenv(nome, str(padrao)))
    except ValueError:
        return padrao


def _normalizar_ambientes(valor: str) -> set[str]:
    ambientes = {
        item.strip().lower()
        for item in (valor or "").split(",")
        if item.strip()
    }
    return ambientes or {"streamlit", "dynamic"}


def _carregar_usuarios_env() -> dict[str, dict[str, object]]:
    usuarios: dict[str, dict[str, object]] = {}
    for item in os.getenv("AUTH_USERS", "").split(";"):
        partes = item.strip().split("|")
        if len(partes) != 3:
            continue
        usuario, password_hash, ambientes = partes
        usuario = usuario.strip()
        password_hash = password_hash.strip()
        if usuario and password_hash:
            usuarios[usuario] = {
                "password_hash": password_hash,
                "ambientes": _normalizar_ambientes(ambientes),
            }
    return usuarios


def obter_config_auth() -> AuthConfig:
    username = os.getenv("AUTH_USERNAME", "").strip()
    password_hash = os.getenv("AUTH_PASSWORD_HASH", "").strip()
    users = _carregar_usuarios_env()
    if username and password_hash and username not in users:
        users[username] = {
            "password_hash": password_hash,
            "ambientes": {"streamlit", "dynamic"},
        }

    return AuthConfig(
        enabled=_env_bool("AUTH_ENABLED", False),
        username=username,
        password_hash=password_hash,
        session_secret=os.getenv("AUTH_SESSION_SECRET", "").strip(),
        session_hours=max(1, _env_int("AUTH_SESSION_HOURS", 12)),
        users=users,
    )


def auth_configurada(config: AuthConfig | None = None) -> bool:
    config = config or obter_config_auth()
    if not config.enabled:
        return True
    return bool(config.users and config.session_secret)


def gerar_hash_senha(senha: str, iterations: int = DEFAULT_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    chave = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt, iterations)
    return f"{HASH_ALGORITHM}${iterations}${_b64encode(salt)}${_b64encode(chave)}"


def verificar_senha(senha: str, hash_armazenado: str) -> bool:
    try:
        algoritmo, iterations, salt_b64, chave_b64 = hash_armazenado.split("$", 3)
        if algoritmo != HASH_ALGORITHM:
            return False
        salt = _b64decode(salt_b64)
        chave_esperada = _b64decode(chave_b64)
        chave = hashlib.pbkdf2_hmac(
            "sha256",
            senha.encode("utf-8"),
            salt,
            int(iterations),
        )
        return hmac.compare_digest(chave, chave_esperada)
    except Exception:
        return False


def autenticar_usuario(usuario: str, senha: str, ambiente: str = "streamlit") -> bool:
    config = obter_config_auth()
    if not config.enabled:
        return True
    if not auth_configurada(config):
        return False
    usuario = usuario.strip()
    dados_usuario = config.users.get(usuario)
    if not dados_usuario:
        return False
    ambientes = dados_usuario.get("ambientes", set())
    if ambiente.strip().lower() not in ambientes:
        return False
    return verificar_senha(senha, str(dados_usuario.get("password_hash", "")))


def _assinar(valor: str, segredo: str) -> str:
    assinatura = hmac.new(
        segredo.encode("utf-8"),
        valor.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return _b64encode(assinatura)


def criar_token_sessao(
    usuario: str,
    ambiente: str = "dynamic",
    validade_segundos: int | None = None,
) -> str:
    config = obter_config_auth()
    duracao = validade_segundos if validade_segundos is not None else config.session_hours * 3600
    expira_em = int(time.time() + max(1, duracao))
    nonce = secrets.token_urlsafe(12)
    payload = f"{usuario}|{ambiente.strip().lower()}|{expira_em}|{nonce}"
    assinatura = _assinar(payload, config.session_secret)
    return f"{_b64encode(payload.encode('utf-8'))}.{assinatura}"


def verificar_token_sessao(token: str | None, ambiente: str = "dynamic") -> bool:
    return obter_usuario_token_sessao(token, ambiente=ambiente) is not None


def obter_usuario_token_sessao(
    token: str | None,
    ambiente: str = "dynamic",
) -> str | None:
    config = obter_config_auth()
    if not config.enabled:
        return "admin"
    if not token or not auth_configurada(config):
        return None

    try:
        payload_b64, assinatura = token.split(".", 1)
        payload = _b64decode(payload_b64).decode("utf-8")
        if not hmac.compare_digest(assinatura, _assinar(payload, config.session_secret)):
            return None
        partes = payload.split("|")
        if len(partes) == 3:
            usuario, expira_em, _nonce = partes
            ambiente_token = "dynamic"
        elif len(partes) == 4:
            usuario, ambiente_token, expira_em, _nonce = partes
        else:
            return None
        dados_usuario = config.users.get(usuario)
        if not dados_usuario:
            return None
        ambientes = dados_usuario.get("ambientes", set())
        if ambiente.strip().lower() not in ambientes:
            return None
        if ambiente_token != ambiente.strip().lower():
            return None
        if int(expira_em) < int(time.time()):
            return None
        return usuario
    except Exception:
        return None
