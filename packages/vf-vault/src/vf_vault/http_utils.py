"""Cliente HTTP resiliente: retry 429/5xx, circuit-breaker e limite de bytes."""

from __future__ import annotations

import contextlib
import math
import os
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx

from vf_vault import __version__

USER_AGENT = f"BrollFactory/{__version__} (+local) httpx"
HTTP_TIMEOUT_SEC = 20.0
MAX_DOWNLOAD_BYTES = 40 * 1024 * 1024
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAYS: tuple[float, ...] = (0.4, 1.2)


def _require_positive_timeout(timeout: float) -> float:
    try:
        value = float(timeout)
    except (TypeError, ValueError) as exc:
        raise ValueError("timeout deve ser finito e > 0") from exc
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("timeout deve ser finito e > 0")
    return value


def _validate_http_url(url: str) -> str:
    candidate = str(url or "").strip()
    if not candidate.lower().startswith(("http://", "https://")):
        raise ValueError("url_invalida")
    return candidate


def _validate_retry_delays(
    retry_delays: Sequence[float] | None,
) -> tuple[float, ...]:
    raw_delays: Sequence[float] = (
        RETRY_DELAYS if retry_delays is None else retry_delays
    )
    delays: list[float] = []
    for delay in raw_delays:
        try:
            value = float(delay)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "retry_delays devem ser finitos e >= 0.0"
            ) from exc
        if not math.isfinite(value) or value < 0.0:
            raise ValueError("retry_delays devem ser finitos e >= 0.0")
        delays.append(value)
    return tuple(delays)


class DownloadTooLargeError(ValueError):
    """Download excedeu o limite de bytes permitido."""


class RateLimitBreaker:
    """Circuit-breaker por provedor após N respostas 429 (thread-safe)."""

    def __init__(self, threshold: int = 3) -> None:
        if int(threshold) < 1:
            raise ValueError("threshold do RateLimitBreaker deve ser >= 1")
        self.threshold = int(threshold)
        self._lock = threading.Lock()
        self._counts: dict[str, int] = {}
        self._open: set[str] = set()

    def is_open(self, provider: str) -> bool:
        with self._lock:
            return str(provider) in self._open

    def record_rate_limit(self, provider: str) -> bool:
        """Registra um 429; retorna ``True`` apenas na transição para aberto."""
        key = str(provider)
        with self._lock:
            self._counts[key] = self._counts.get(key, 0) + 1
            if self._counts[key] >= self.threshold and key not in self._open:
                self._open.add(key)
                return True
            return False


def build_http_client(
    timeout: float = HTTP_TIMEOUT_SEC,
    transport: httpx.BaseTransport | None = None,
) -> httpx.Client:
    """Cria um cliente HTTP com User-Agent do projeto e redirects."""
    validated_timeout = _require_positive_timeout(timeout)
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
        timeout=validated_timeout,
        transport=transport,
    )


def retry_delay_for(
    response: httpx.Response, fallback: float, max_retry_after: float = 5.0
) -> float:
    """Delay de retry: respeita ``Retry-After`` numérico positivo (teto 5s)."""
    raw = response.headers.get("retry-after")
    if raw is not None:
        try:
            value = float(raw)
        except ValueError:
            return float(fallback)
        if math.isfinite(value) and value > 0:
            return min(value, float(max_retry_after))
    return float(fallback)


_retry_delay_for = retry_delay_for


def request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: Mapping[str, Any] | None = None,
    headers: Mapping[str, str] | None = None,
    retry_delays: Sequence[float] | None = None,
    timeout: float | None = None,
) -> httpx.Response:
    """GET com retry em timeout ou status 429/5xx configurado."""
    delays = _validate_retry_delays(retry_delays)
    kwargs: dict[str, Any] = {}
    if params is not None:
        kwargs["params"] = params
    if headers is not None:
        kwargs["headers"] = headers
    if timeout is not None:
        kwargs["timeout"] = _require_positive_timeout(timeout)
    attempts = len(delays) + 1
    for attempt in range(attempts):
        try:
            response = client.get(url, **kwargs)
        except httpx.TimeoutException:
            if attempt >= len(delays):
                raise
            time.sleep(delays[attempt])
            continue
        if response.status_code in RETRY_STATUS_CODES and attempt < len(delays):
            time.sleep(retry_delay_for(response, delays[attempt]))
            continue
        return response
    raise RuntimeError("request_with_retry sem resposta")  # pragma: no cover


def download_with_limit(
    client: httpx.Client,
    url: str,
    dest: Path,
    *,
    max_bytes: int = MAX_DOWNLOAD_BYTES,
    timeout: float = 60.0,
    retry_delays: Sequence[float] | None = None,
) -> int:
    """Baixa ``url`` para ``dest`` abortando acima de ``max_bytes`` (sem parcial).

    Retry (com ``Retry-After``) em timeout/429/5xx limpando o temporário entre
    tentativas; exceder ``max_bytes`` aborta sem retry.
    """
    safe_url = _validate_http_url(url)
    try:
        limit_bytes = int(max_bytes)
    except (TypeError, ValueError) as exc:
        raise ValueError("max_bytes deve ser > 0") from exc
    if limit_bytes <= 0:
        raise ValueError("max_bytes deve ser > 0")
    validated_timeout = _require_positive_timeout(timeout)
    delays = _validate_retry_delays(retry_delays)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        head = client.head(safe_url, timeout=validated_timeout)
        length_raw = head.headers.get("content-length")
        if length_raw is not None:
            length = int(length_raw)
            if length > limit_bytes:
                raise DownloadTooLargeError(
                    f"download excede o limite de {limit_bytes} bytes "
                    f"(Content-Length={length}): {safe_url}"
                )
    except DownloadTooLargeError:
        raise
    except (httpx.HTTPError, ValueError):
        pass
    for attempt in range(len(delays) + 1):
        tmp = dest.parent / f".{dest.name}.{uuid4().hex}.tmp"
        total = 0
        retry_delay: float | None = None
        try:
            with client.stream("GET", safe_url, timeout=validated_timeout) as response:
                redirect_url = safe_url
                with contextlib.suppress(AttributeError, RuntimeError):
                    redirect_url = str(response.url)
                _validate_http_url(redirect_url)
                if (
                    response.status_code in RETRY_STATUS_CODES
                    and attempt < len(delays)
                ):
                    retry_delay = retry_delay_for(response, delays[attempt])
                else:
                    response.raise_for_status()
                    length_raw = response.headers.get("content-length")
                    if length_raw is not None:
                        length = int(length_raw)
                        if length > limit_bytes:
                            raise DownloadTooLargeError(
                                "download excede o limite de "
                                f"{limit_bytes} bytes "
                                f"(Content-Length={length}): {safe_url}"
                            )
                    with tmp.open("wb") as handle:
                        for chunk in response.iter_bytes():
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > limit_bytes:
                                raise DownloadTooLargeError(
                                    "download excede o limite de "
                                    f"{limit_bytes} bytes: {safe_url}"
                                )
                            handle.write(chunk)
                    os.replace(tmp, dest)
                    return total
        except httpx.TimeoutException:
            tmp.unlink(missing_ok=True)
            if attempt >= len(delays):
                raise
            time.sleep(delays[attempt])
            continue
        finally:
            tmp.unlink(missing_ok=True)
        if retry_delay is not None:
            time.sleep(retry_delay)
            continue
    raise RuntimeError("download_with_limit sem resposta")  # pragma: no cover


def clean_source_url(value: object) -> str:
    """Retorna a URL se for http(s) limpa; caso contrário ``""``."""
    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if not cleaned:
        return ""
    if any(char.isspace() for char in cleaned):
        return ""
    if "..." in cleaned:
        return ""
    if not cleaned.startswith(("http://", "https://")):
        return ""
    return cleaned


__all__ = [
    "HTTP_TIMEOUT_SEC",
    "MAX_DOWNLOAD_BYTES",
    "RETRY_DELAYS",
    "RETRY_STATUS_CODES",
    "USER_AGENT",
    "DownloadTooLargeError",
    "RateLimitBreaker",
    "build_http_client",
    "clean_source_url",
    "download_with_limit",
    "request_with_retry",
    "retry_delay_for",
]
