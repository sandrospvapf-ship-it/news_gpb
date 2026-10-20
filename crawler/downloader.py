from __future__ import annotations

import os
import socket
import warnings
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv
from requests import Response
from requests.exceptions import ProxyError, RequestException, SSLError
from urllib3.exceptions import InsecureRequestWarning
from urllib3.util import connection as urllib3_connection


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")


def _obter_int_env(nome: str, padrao: int) -> int:
    try:
        return int(os.getenv(nome, str(padrao)))
    except ValueError:
        return padrao


def str_para_bool(valor: str | None, padrao: bool = False) -> bool:
    if valor is None:
        return padrao

    return valor.strip().lower() in {"1", "true", "yes", "sim", "s"}


def obter_ssl_verify() -> bool | str:
    """Nao exige certificado SSL das fontes monitoradas.

    A decisao e intencional para permitir que fontes oficiais ou regionais com
    cadeia de certificados incompleta sejam processadas pelo fluxo normal.
    """
    return False


def usar_proxies_do_ambiente() -> bool:
    """Controla se requests deve herdar HTTP_PROXY/HTTPS_PROXY do ambiente."""
    return str_para_bool(os.getenv("REQUEST_TRUST_ENV"), False)


def forcar_ipv4() -> bool:
    """Evita atrasos quando a rede anuncia IPv6, mas nao consegue conecta-lo."""
    return str_para_bool(os.getenv("REQUEST_FORCE_IPV4"), False)


def configurar_familia_enderecos() -> None:
    """Restringe as conexoes do urllib3 a IPv4 quando configurado no projeto."""
    if forcar_ipv4():
        urllib3_connection.allowed_gai_family = lambda: socket.AF_INET


configurar_familia_enderecos()


def obter_config_requisicao() -> dict[str, Any]:
    """Carrega configuracoes basicas para requisicoes HTTP."""
    timeout = _obter_int_env("REQUEST_TIMEOUT", 20)
    user_agent = os.getenv(
        "USER_AGENT",
        "Mozilla/5.0 (compatible; MonitorNoticias/1.0; uso-interno)",
    )
    sleep_seconds = _obter_int_env("REQUEST_SLEEP_SECONDS", 2)

    return {
        "timeout": timeout,
        "sleep_seconds": sleep_seconds,
        "headers": {
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    }


def _mensagem_erro_ssl(url: str, erro: SSLError) -> str:
    return (
        f"Erro SSL ao acessar {url}. "
        "A verificacao de certificado esta desativada no projeto, mas ainda houve "
        "falha de conexao TLS/SSL. O erro sera registrado e o restante do fluxo "
        "continuara normalmente. "
        f"Detalhes: {erro}"
    )


def _mensagem_erro_proxy(url: str, erro: ProxyError) -> str:
    return (
        f"Erro de proxy ao acessar {url}. "
        "A requisicao tentou usar um proxy configurado no ambiente e nao conseguiu "
        "conectar. Por padrao, o projeto ignora proxies de ambiente com "
        "REQUEST_TRUST_ENV=false no .env. Se voce precisar usar proxy corporativo, "
        "configure REQUEST_TRUST_ENV=true e confira HTTP_PROXY/HTTPS_PROXY. "
        f"Detalhes: {erro}"
    )


def _get_com_config(url: str, verify: bool | str) -> Response:
    config = obter_config_requisicao()
    sessao = requests.Session()
    sessao.trust_env = usar_proxies_do_ambiente()
    return sessao.get(
        url,
        headers=config["headers"],
        timeout=config["timeout"],
        verify=verify,
    )


def _requisicao_get(url: str) -> Response:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", InsecureRequestWarning)
            resposta = _get_com_config(url, obter_ssl_verify())
        resposta.raise_for_status()
        return resposta
    except ProxyError as erro_proxy:
        raise RuntimeError(_mensagem_erro_proxy(url, erro_proxy)) from erro_proxy
    except SSLError as erro_ssl:
        raise RuntimeError(_mensagem_erro_ssl(url, erro_ssl)) from erro_ssl


def baixar_html(url: str) -> str:
    """Baixa uma pagina HTML e retorna o texto da resposta."""
    try:
        resposta = _requisicao_get(url)
        if not resposta.encoding:
            resposta.encoding = resposta.apparent_encoding
        return resposta.text
    except RuntimeError:
        raise
    except SSLError as erro:
        raise RuntimeError(_mensagem_erro_ssl(url, erro)) from erro
    except RequestException as exc:
        raise RuntimeError(f"Erro ao baixar HTML de {url}: {exc}") from exc


def baixar_conteudo(url: str) -> bytes:
    """Baixa conteudo bruto e retorna bytes da resposta."""
    try:
        resposta = _requisicao_get(url)
        return resposta.content
    except RuntimeError:
        raise
    except SSLError as erro:
        raise RuntimeError(_mensagem_erro_ssl(url, erro)) from erro
    except RequestException as exc:
        raise RuntimeError(f"Erro ao baixar conteudo de {url}: {exc}") from exc
