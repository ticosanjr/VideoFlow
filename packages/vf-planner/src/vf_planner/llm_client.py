"""OpenAI-compatible LLM client with strict JSON extraction."""

from __future__ import annotations

import json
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
        payload = json.loads(candidate)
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
        if timeout_sec is None:
            raw_timeout = os.environ.get("VF_LLM_TIMEOUT_SEC", "").strip()
            try:
                timeout_sec = (
                    float(raw_timeout) if raw_timeout else DEFAULT_TIMEOUT_SEC
                )
            except ValueError:
                timeout_sec = DEFAULT_TIMEOUT_SEC
        if timeout_sec <= 0:
            timeout_sec = DEFAULT_TIMEOUT_SEC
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
        self.retry_delay_sec = max(0.0, float(retry_delay_sec))
        self._http_client = http_client
        self._transport = transport
        self._post_fn = post_fn

    @classmethod
    def from_env(cls, **kwargs: Any) -> LlmClient:
        load_workspace_env()
        return cls(**kwargs)

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _post(
        self,
        payload: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Any:
        if self._post_fn is not None:
            post = self._post_fn
            try:
                return post(
                    self.endpoint,
                    headers=dict(headers),
                    json=dict(payload),
                )
            except TypeError:
                try:
                    return post(self.endpoint, json=dict(payload))
                except TypeError:
                    return post(self.endpoint, dict(payload))
        if self._http_client is not None:
            return self._http_client.post(
                self.endpoint,
                headers=dict(headers),
                json=dict(payload),
            )
        with httpx.Client(
            timeout=self.timeout_sec,
            transport=self._transport,
        ) as client:
            return client.post(
                self.endpoint,
                headers=dict(headers),
                json=dict(payload),
            )

    @staticmethod
    def _status_code(response: Any) -> int:
        if isinstance(response, Mapping):
            return int(response.get("status_code", 200))
        return int(getattr(response, "status_code", 200))

    @staticmethod
    def _response_payload(response: Any) -> dict[str, Any]:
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
                    "invalid_llm_response",
                    f"resposta HTTP sem JSON: {exc}",
                ) from exc
            if isinstance(parsed, Mapping):
                return dict(parsed)
        raise LlmClientError("invalid_llm_response", "resposta HTTP inválida")

    @staticmethod
    def _response_text(response: Any) -> str:
        text = getattr(response, "text", "")
        if isinstance(text, str):
            return text
        return str(text or "")

    @staticmethod
    def _content_from_payload(payload: Mapping[str, Any]) -> str:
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
            "invalid_llm_response",
            "resposta sem choices[0].message.content",
        )

    def complete(
        self,
        messages: Sequence[Mapping[str, str]],
        *,
        response_schema: Mapping[str, Any] | None = None,
        schema_name: str = "edit_plan",
        temperature: float = 0.0,
        max_tokens: int | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [dict(message) for message in messages],
            "temperature": float(temperature),
            "stream": False,
        }
        if max_tokens is not None:
            payload["max_tokens"] = int(max_tokens)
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
        for attempt in range(self.max_retries + 1):
            try:
                response = self._post(payload, headers)
            except httpx.HTTPError as exc:
                raise LlmClientError(
                    "llm_request_failed",
                    str(exc),
                ) from exc
            status = self._status_code(response)
            last_status = status
            last_text = self._response_text(response)
            retryable = status == 429 or 500 <= status < 600
            if retryable and attempt < self.max_retries:
                time.sleep(self.retry_delay_sec * (attempt + 1))
                continue
            if status >= 400:
                raise LlmClientError(
                    f"llm_http_{status}",
                    last_text[-500:],
                )
            parsed = self._response_payload(response)
            return self._content_from_payload(parsed)
        raise LlmClientError(
            f"llm_http_{last_status}",
            last_text[-500:],
        )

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
