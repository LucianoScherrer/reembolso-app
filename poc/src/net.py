"""Retry com backoff para chamadas de rede.

Durante os testes reais, a Ollama Cloud caiu no meio de algumas chamadas
(RemoteDisconnected / read timeout) de forma transiente. Numa demo ao vivo,
uma falha dessas não deveria derrubar o pipeline inteiro -- este helper
tenta de novo, com espera crescente, antes de desistir.
"""

from __future__ import annotations

import time
from typing import Callable, TypeVar

import requests

T = TypeVar("T")

# Exceções que valem retry: quedas/timeouts de conexão, não erros de lógica.
# Inclui as do `requests` (Ollama) e as equivalentes do SDK da Anthropic, se
# instalado -- assim o mesmo helper cobre os dois provedores.
_RETRYABLE: tuple[type[BaseException], ...] = (
    requests.exceptions.ConnectionError,
    requests.exceptions.Timeout,
    requests.exceptions.ChunkedEncodingError,
)

try:
    import anthropic

    _RETRYABLE = _RETRYABLE + (
        anthropic.APIConnectionError,
        anthropic.APITimeoutError,
        anthropic.InternalServerError,
    )
except ImportError:
    pass


def with_retry(fn: Callable[[], T], attempts: int = 3, base_delay: float = 2.0) -> T:
    """Executa `fn`, repetindo em falhas transientes de rede com backoff exponencial.

    Erros que não são de conexão (ex.: 400/401 da API, JSON inválido) sobem na
    primeira ocorrência -- não adianta repetir.
    """
    last_exc: Exception | None = None
    for attempt in range(attempts):
        try:
            return fn()
        except _RETRYABLE as exc:
            last_exc = exc
            if attempt < attempts - 1:
                time.sleep(base_delay * (2**attempt))
        except requests.exceptions.HTTPError as exc:
            # 5xx é transiente (servidor); 4xx é erro nosso e não deve repetir.
            status = exc.response.status_code if exc.response is not None else 0
            if status >= 500 and attempt < attempts - 1:
                last_exc = exc
                time.sleep(base_delay * (2**attempt))
            else:
                raise
    assert last_exc is not None
    raise last_exc
