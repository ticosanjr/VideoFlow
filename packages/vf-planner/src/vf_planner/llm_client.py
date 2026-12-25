"""OpenAI-compatible LLM client with strict JSON extraction."""

from __future__ import annotations

import contextlib
import inspect
import json
import math
import os
import re
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import httpx

from vf_core.env import load_workspace_env

DEFAULT_TIMEOUT_SEC = 60.0
_FENCE_RE = re.compile(
    r"^```(?:json)?[ \t]*\r?\n?(.*?)\r?\n?```$",
    re.DOTALL | re.IGNORECASE,
)
_REDACTED = "[REDACTED]"
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+")
_QUERY_SECRET_RE = re.compile(
    r"(?i)([?&](?:api[_-]?key|apikey|access[_-]?token|token|secret|key)"
    r"\s*=\s*)[^&#\s\"']+"
)
_JSON_SECRET_RE = re.compile(
    r"(?i)(\"(?:api[_-]?key|apikey|authorization|access[_-]?token|token|secret|client[_-]?id)\"\s*:\s*\")([^\"]*)(\")"
)
_API_KEY_ASSIGN_RE = re.compile(
    r"(?i)((?:api[_-]?key|apikey|authorization|access[_-]?token|token|secret|client[_-]?id)\s*[=:]\s*)[^\s,;\"'}&]+"
)
_KEY_TOKEN_RE = re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b")


def _redact_secrets(text: object, secret: str = "") -> str:
    """Mask API keys, bearer tokens and authorization values in text."""
    redacted = str(text or "")
    secret_value = str(secret or "").strip()
    if secret_value:
        redacted = redacted.replace(secret_value, _REDACTED)
    redacted = _BEARER_RE.sub(r"\1" + _REDACTED, redacted)
    redacted = _QUERY_SECRET_RE.sub(r"\1" + _REDACTED, redacted)
    redacted = _JSON_SECRET_RE.sub(r"\1" + _REDACTED + r"\3", redacted)
    redacted = _API_KEY_ASSIGN_RE.sub(r"\1" + _REDACTED, redacted)
    return _KEY_TOKEN_RE.sub(_REDACTED, redacted)


class LlmClientError(RuntimeError):
    """Structured fail-closed error raised by the LLM client."""

    def __init__(self, code: str, message: str = "") -> None:
        self.code = str(code)
        self.message = str(message or code)
        super().__init__(
            f"{self.code}: {self.message}"
            if self.message != self.code
            else self.code
        )


def _reject_json_constant(token: str) -> Any:
    raise LlmClientError(
        "invalid_llm_json",
        f"constante JSON não suportada: {token}",
    )


def extract_json_object(raw: str) -> dict[str, Any]:
    """Parse pure JSON or one complete fenced JSON block, fail-closed."""
    if not isinstance(raw, str):
        raise LlmClientError("invalid_llm_json", "resposta LLM não é texto")
    stripped = raw.strip()
    if not stripped:
        raise LlmClientError("invalid_llm_json", "resposta LLM vazia")
    candidate = stripped
    if stripped.startswith("```"):
        match = _FENCE_RE.fullmatch(stripped)
        if match is None:
            raise LlmClientError(
                "invalid_llm_json",
                "texto residual fora da cerca JSON",
            )
        candidate = match.group(1).strip()
    try:
        payload = json.loads(
            candidate,
            parse_constant=_reject_json_constant,
        )
    except json.JSONDecodeError as exc:
        raise LlmClientError(
            "invalid_llm_json",
            f"JSON inválido: {exc}",
        ) from exc
    if not isinstance(payload, dict):
        raise LlmClientError("invalid_llm_json", "raiz JSON deve ser objeto")
    return payload


def llm_env_configured() -> bool:
    return bool(
        str(os.environ.get("VF_LLM_BASE_URL", "")).strip()
        and str(os.environ.get("VF_LLM_MODEL", "")).strip()
    )


class LlmClient:
    """Minimal synchronous OpenAI-compatible ``/chat/completions`` client."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        timeout_sec: float | None = None,
        http_client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        post_fn: Callable[..., Any] | None = None,
        max_retries: int = 2,
        retry_delay_sec: float = 0.15,
    ) -> None:
        resolved_base = str(
            base_url
            if base_url is not None
            else os.environ.get("VF_LLM_BASE_URL", "")
        ).strip().rstrip("/")
        resolved_model = str(
            model if model is not None else os.environ.get("VF_LLM_MODEL", "")
        ).strip()
        if not resolved_base or not resolved_model:
            raise LlmClientError(
                "llm_not_configured",
                "defina VF_LLM_BASE_URL e VF_LLM_MODEL",
            )
        if not resolved_base.lower().startswith(("http://", "https://")):
            raise LlmClientError(
                "invalid_llm_base_url",
                "VF_LLM_BASE_URL deve iniciar com http:// ou https://",
            )
        if timeout_sec is None:
            raw_timeout = os.environ.get("VF_LLM_TIMEOUT_SEC", "").strip()
            parsed_timeout = DEFAULT_TIMEOUT_SEC
            if raw_timeout:
                try:
                    candidate_timeout = float(raw_timeout)
                except (OverflowError, ValueError):
                    candidate_timeout = DEFAULT_TIMEOUT_SEC
                if math.isfinite(candidate_timeout) and candidate_timeout > 0.0:
                    parsed_timeout = candidate_timeout
            timeout_sec = parsed_timeout
        else:
            try:
                parsed_timeout = float(timeout_sec)
            except (OverflowError, TypeError, ValueError) as exc:
                raise LlmClientError(
                    "invalid_llm_config",
                    "timeout_sec deve ser finito e > 0",
                ) from exc
            if not math.isfinite(parsed_timeout) or parsed_timeout <= 0.0:
                raise LlmClientError(
                    "invalid_llm_config",
                    "timeout_sec deve ser finito e > 0",
                )
            timeout_sec = parsed_timeout
        try:
            parsed_delay = float(retry_delay_sec)
        except (OverflowError, TypeError, ValueError) as exc:
            raise LlmClientError(
                "invalid_llm_config",
                "retry_delay_sec deve ser finito",
            ) from exc
        if not math.isfinite(parsed_delay):
            raise LlmClientError(
                "invalid_llm_config",
                "retry_delay_sec deve ser finito",
            )
        if resolved_base.endswith("/chat/completions"):
            self.endpoint = resolved_base
        else:
            self.endpoint = f"{resolved_base}/chat/completions"
        self.base_url = resolved_base
        self.model = resolved_model
        self.api_key = str(
            api_key if api_key is not None else os.environ.get("VF_LLM_API_KEY", "")
        ).strip()
        self.timeout_sec = float(timeout_sec)
        self.max_retries = max(0, int(max_retries))
        self.retry_delay_sec = max(0.0, parsed_delay)
        self._http_client = http_client
        self._transport = transport
        self._post_fn = post_fn

    @classmethod
    def from_env(cls, **kwargs: Any) -> LlmClient:
        load_workspace_env()
        return cls(**kwargs)

    def _redact(self, text: object) -> str:
        return _redact_secrets(text, self.api_key)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _post(
        self,
        payload: Mapping[str, Any],
        headers: Mapping[str, str],
        *,
        client: httpx.Client | None = None,
    ) -> Any:
        if self._post_fn is not None:
            post = self._post_fn
            try:
                signature = inspect.signature(post)
            except (TypeError, ValueError):
                signature = None
            if signature is not None:
                params = signature.parameters
                accepts_kwargs = any(
                    parameter.kind is inspect.Parameter.VAR_KEYWORD
                    for parameter in params.values()
                )
                if accepts_kwargs or "headers" in params or "json" in params:
                    kwargs: dict[str, Any] = {}
                    if accepts_kwargs or "headers" in params:
                        kwargs["headers"] = dict(headers)
                    if accepts_kwargs or "json" in params:
                        kwargs["json"] = dict(payload)
                    return post(self.endpoint, **kwargs)
                return post(self.endpoint, dict(payload))
            return post(
                self.endpoint,
                headers=dict(headers),
                json=dict(payload),
            )
        active_client = client or self._http_client
        if active_client is not None:
            return active_client.post(
                self.endpoint,
                headers=dict(headers),
                json=dict(payload),
            )
        with httpx.Client(
            timeout=self.timeout_sec,
            transport=self._transport,
        ) as local_client:
            return local_client.post(
                self.endpoint,
                headers=dict(headers),
                json=dict(payload),
            )

    @staticmethod
    def _status_code(response: Any) -> int:
        if isinstance(response, Mapping):
            return int(response.get("status_code", 200))
        return int(getattr(response, "status_code", 200))

    def _response_payload(self, response: Any) -> dict[str, Any]:
        if isinstance(response, Mapping):
            return dict(response)
        payload = getattr(response, "payload", None)
        if isinstance(payload, Mapping):
            return dict(payload)
        json_method = getattr(response, "json", None)
        if callable(json_method):
            try:
                parsed = json_method()
            except (ValueError, json.JSONDecodeError) as exc:
                raise LlmClientError(
                    "llm_request_failed",
                    self._redact(f"resposta HTTP sem JSON: {exc}"),
                ) from exc
            if isinstance(parsed, Mapping):
                return dict(parsed)
        raise LlmClientError(
            "llm_request_failed",
            "resposta HTTP inválida",
        )

    @staticmethod
    def _response_text(response: Any) -> str:
        text = getattr(response, "text", "")
        if isinstance(text, str):
            return text
        return str(text or "")

    def _content_from_payload(self, payload: Mapping[str, Any]) -> str:
        choices = payload.get("choices")
        if isinstance(choices, list) and choices:
            first = choices[0]
            if isinstance(first, Mapping):
                message = first.get("message")
                if isinstance(message, Mapping):
                    content = message.get("content")
                    if isinstance(content, str):
                        return content
                    if isinstance(content, list):
                        parts = [
                            str(item.get("text") or "")
                            for item in content
                            if isinstance(item, Mapping)
                        ]
                        joined = "".join(parts)
                        if joined.strip():
                            return joined
                text = first.get("text")
                if isinstance(text, str):
                    return text
        content = payload.get("content")
        if isinstance(content, str):
            return content
        raise LlmClientError(
            "llm_request_failed",
            self._redact("resposta sem choices[0].message.content"),
        )

    @staticmethod
    def _response_header(response: Any, name: str) -> str:
        headers = getattr(response, "headers", None)
        if headers is None and isinstance(response, Mapping):
            headers = response.get("headers")
        if headers is None:
            return ""
        if isinstance(headers, Mapping):
            target = name.lower()
            for key, value in headers.items():
                if str(key).lower() == target:
                    return str(value)
            return ""
        getter = getattr(headers, "get", None)
        if callable(getter):
            value = getter(name)
            if value is None:
                value = getter(name.lower())
            return str(value or "")
        return ""

    def _retry_delay(
        self,
        attempt: int,
        *,
        status: int = 0,
        response: Any = None,
    ) -> float:
        delay = min(
            30.0,
            self.retry_delay_sec * (2 ** attempt),
        )
        if status == 429 and self.retry_delay_sec > 0.0:
            raw_retry_after = self._response_header(
                response,
                "retry-after",
            ).strip()
            if raw_retry_after:
                try:
                    parsed = float(raw_retry_after)
                except (OverflowError, ValueError):
                    parsed = math.nan
                if math.isfinite(parsed):
                    delay = min(30.0, max(0.0, parsed))
        return max(0.0, delay)

    def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        response_schema: Mapping[str, Any] | None = None,
        schema_name: str = "edit_plan",
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> str:
        try:
            parsed_temperature = float(temperature)
        except (OverflowError, TypeError, ValueError) as exc:
            raise LlmClientError(
                "invalid_llm_config",
                "temperature deve ser finito",
            ) from exc
        if not math.isfinite(parsed_temperature):
            raise LlmClientError(
                "invalid_llm_config",
                "temperature deve ser finito",
            )
        parsed_max_tokens: int | None = None
        if max_tokens is not None:
            try:
                parsed_max_tokens = int(max_tokens)
            except (OverflowError, TypeError, ValueError) as exc:
                raise LlmClientError(
                    "invalid_llm_config",
                    "max_tokens deve ser > 0",
                ) from exc
            if parsed_max_tokens <= 0:
                raise LlmClientError(
                    "invalid_llm_config",
                    "max_tokens deve ser > 0",
                )
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(message) for message in messages],
            "temperature": parsed_temperature,
            "stream": False,
        }
        if parsed_max_tokens is not None:
            payload["max_tokens"] = parsed_max_tokens
        if response_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": dict(response_schema),
                },
            }
        else:
            payload["response_format"] = {"type": "json_object"}
        headers = self._headers()
        last_status = 0
        last_text = ""
        manage_client = self._post_fn is None and self._http_client is None
        client_context: Any = (
            httpx.Client(
                timeout=self.timeout_sec,
                transport=self._transport,
            )
            if manage_client
            else contextlib.nullcontext(None)
        )
        with client_context as http_client:
            for attempt in range(self.max_retries + 1):
                try:
                    response = self._post(
                        payload,
                        headers,
                        client=http_client,
                    )
                except httpx.TransportError as exc:
                    last_status = 0
                    last_text = str(exc)
                    if attempt < self.max_retries:
                        delay = self._retry_delay(attempt)
                        if delay > 0.0:
                            time.sleep(delay)
                        continue
                    raise LlmClientError(
                        "llm_request_failed",
                        self._redact(str(exc)),
                    ) from exc
                except httpx.HTTPError as exc:
                    raise LlmClientError(
                        "llm_request_failed",
                        self._redact(str(exc)),
                    ) from exc
                status = self._status_code(response)
                last_status = status
                last_text = self._response_text(response)
                retryable = status == 429 or 500 <= status < 600
                if retryable and attempt < self.max_retries:
                    delay = self._retry_delay(
                        attempt,
                        status=status,
                        response=response,
                    )
                    if delay > 0.0:
                        time.sleep(delay)
                    continue
                if status >= 400:
                    detail = self._redact(last_text[-500:]).strip()
                    message = f"HTTP {status}"
                    if detail:
                        message = f"{message}: {detail}"
                    raise LlmClientError("llm_request_failed", message)
                parsed = self._response_payload(response)
                return self._content_from_payload(parsed)
        detail = self._redact(last_text[-500:]).strip()
        message = f"HTTP {last_status}"
        if detail:
            message = f"{message}: {detail}"
        raise LlmClientError("llm_request_failed", message)

    def generate(
        self,
        messages: Sequence[Mapping[str, str]],
        **kwargs: Any,
    ) -> str:
        return self.complete(messages, **kwargs)


__all__ = [
    "DEFAULT_TIMEOUT_SEC",
    "LlmClient",
    "LlmClientError",
    "extract_json_object",
    "llm_env_configured",
]
