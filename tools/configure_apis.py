"""Configure and test free API keys for the VF Studio providers.

Interactive menu (default) and CLI modes (``--status``, ``--set``,
``--unset``, ``--test``, ``--open``). Keys are read/written through
``vf_core.env`` helpers and are **never** printed in full — only
masked forms (``abcd...wxyz``) ever reach stdout/stderr.
"""

from __future__ import annotations

import argparse
import inspect
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from vf_core.env import (
    _parse_env_file,
    load_workspace_env,
    mask_secret,
    resolve_workspace_env_path,
    upsert_env_key,
    user_env_path,
)
from vf_core.workspace import write_text_atomic

HttpGetFn = Callable[..., Any]

API_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "pixabay",
        "env_key": "PIXABAY_API_KEY",
        "name": "Pixabay",
        "usage": "Fotos e vídeos B-roll",
        "license": "Pixabay Content License (sem atribuição)",
        "free_limit": "100 req/min",
        "url": "https://pixabay.com/api/docs/",
        "steps": (
            "Crie a conta em pixabay.com",
            "Abra a documentação da API e copie sua chave",
            "Cole a chave aqui ou no .env como PIXABAY_API_KEY",
        ),
        "test_url": "https://pixabay.com/api/?key={key}&q=test&per_page=1",
        "header_kind": "query",
    },
    {
        "id": "coverr",
        "env_key": "COVERR_API_KEY",
        "name": "Coverr",
        "usage": "Vídeos B-roll e música instrumental",
        "license": "Coverr (atribuição recomendada)",
        "free_limit": "50 req/h",
        "url": "https://coverr.co/developers",
        "steps": (
            "Crie a conta em coverr.co",
            "Abra a área de desenvolvedores e gere a chave",
            "Cole a chave aqui ou no .env como COVERR_API_KEY",
        ),
        "test_url": "https://coverr.co/api/videos?query=test",
        "header_kind": "bearer",
    },
    {
        "id": "unsplash",
        "env_key": "UNSPLASH_ACCESS_KEY",
        "name": "Unsplash",
        "usage": "Fotos B-roll (com download_location tracking)",
        "license": "Unsplash (atribuição ao fotógrafo)",
        "free_limit": "50 req/h Demo (1.000/h Prod)",
        "url": "https://unsplash.com/developers",
        "steps": (
            "Crie o app em unsplash.com/developers",
            "Copie a Access Key na seção Keys do app",
            "Cole a chave aqui ou no .env como UNSPLASH_ACCESS_KEY",
        ),
        "test_url": "https://api.unsplash.com/search/photos?query=test",
        "header_kind": "client-id",
    },
    {
        "id": "pexels",
        "env_key": "PEXELS_API_KEY",
        "name": "Pexels",
        "usage": "Fotos e vídeos B-roll (emissão de novas chaves "
        "pode estar pausada; útil se já possuir uma)",
        "license": "Pexels License (sem atribuição)",
        "free_limit": "200 req/h",
        "url": "https://www.pexels.com/api/",
        "steps": (
            "Peça a chave em pexels.com/api (se disponível)",
            "Copie a chave gerada no painel",
            "Cole a chave aqui ou no .env como PEXELS_API_KEY",
        ),
        "test_url": "https://api.pexels.com/v1/search?query=test",
        "header_kind": "pexels",
    },
    {
        "id": "freesound",
        "env_key": "FREESOUND_API_KEY",
        "name": "Freesound",
        "usage": "SFX e música CC0/CC-BY",
        "license": "CC0/CC-BY conforme a faixa (veja a fonte)",
        "free_limit": "Tier gratuito com chave",
        "url": "https://freesound.org/apiv2/apply/",
        "steps": (
            "Crie a conta em freesound.org",
            "Solicite a chave da API v2 no formulário",
            "Cole a chave aqui ou no .env como FREESOUND_API_KEY",
        ),
        "test_url": (
            "https://freesound.org/apiv2/search/text/"
            "?query=test&token={key}"
        ),
        "header_kind": "query",
    },
    {
        "id": "jamendo",
        "env_key": "JAMENDO_CLIENT_ID",
        "name": "Jamendo",
        "usage": "Música instrumental de fundo",
        "license": "Jamendo (atribuição quando CC-BY)",
        "free_limit": "Tier gratuito com client_id",
        "url": "https://devportal.jamendo.com/",
        "steps": (
            "Crie a conta em devportal.jamendo.com",
            "Registre um app e copie o Client Id",
            "Cole o id aqui ou no .env como JAMENDO_CLIENT_ID",
        ),
        "test_url": (
            "https://api.jamendo.com/v3.0/tracks/"
            "?client_id={key}&search=test&limit=1"
        ),
        "header_kind": "query",
    },
)

_SPEC_BY_ID = {str(spec["id"]): spec for spec in API_SPECS}
_SPEC_BY_ENV_KEY = {str(spec["env_key"]): spec for spec in API_SPECS}


def _spec_by_id(provider_id: str) -> dict[str, Any]:
    spec = _SPEC_BY_ID.get(str(provider_id or "").strip().casefold())
    if spec is None:
        raise ValueError("unknown_api_provider")
    return spec


def _normalise_key(value: str) -> str:
    text = str(value or "").strip()
    if (
        len(text) >= 2
        and text[0] == text[-1]
        and text[0] in {"'", '"'}
    ):
        text = text[1:-1].strip()
    return text


def _configured_values(
    env_path: Path,
    fallback_path: Path | None = None,
) -> dict[str, str]:
    # Runtime precedence: workspace .env > ~/.vf-studio/.env.
    # Here env_path is the persistent/explicit file and
    # fallback_path is the local workspace .env, so the local
    # values merge last (empty values never shadow real ones).
    values: dict[str, str] = {}

    def _merge(path: Path) -> None:
        if path.is_file():
            for key, value in _parse_env_file(path).items():
                if value:
                    values[key] = value

    _merge(env_path)
    if fallback_path is not None:
        _merge(fallback_path)
    for spec in API_SPECS:
        env_key = str(spec["env_key"])
        if not values.get(env_key) and os.environ.get(env_key):
            values[env_key] = os.environ[env_key]
    return values


def _status_label(spec: dict[str, Any], values: dict[str, str]) -> str:
    value = str(values.get(str(spec["env_key"])) or "")
    if value:
        return f"[OK {mask_secret(value)}]"
    return "[VAZIA]"


def _default_http_get(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> Any:
    request = urllib.request.Request(
        url, headers=dict(headers or {}), method="GET"
    )

    class _Response:
        def __init__(self, status_code: int) -> None:
            self.status_code = status_code

    http_error: urllib.error.HTTPError | None = None
    try:
        with urllib.request.urlopen(
            request, timeout=float(timeout)
        ) as response:
            geturl = getattr(response, "geturl", None)
            if callable(geturl):
                final_url = str(geturl() or "").strip().lower()
                if final_url and not final_url.startswith(
                    ("http://", "https://")
                ):
                    raise ValueError("non_http_redirect")
            status_value = getattr(response, "status", None)
            if status_value is None:
                status_value = getattr(response, "code", 200)
            return _Response(int(status_value))
    except urllib.error.HTTPError as exc:
        http_error = exc
        return _Response(int(exc.code))
    finally:
        if http_error is not None:
            close_fn = getattr(http_error, "close", None)
            if callable(close_fn):
                close_fn()


def _safe_open_target(
    target: str,
    opener: Callable[[str], Any],
) -> bool:
    """Only opens http(s) URLs or existing local files inside docs/."""
    candidate = str(target or "").strip()
    if not candidate:
        return False
    if candidate.lower().startswith(("http://", "https://")):
        opener(candidate)
        return True
    try:
        resolved = Path(candidate).expanduser().resolve()
    except OSError:
        return False
    docs_root = (Path(__file__).resolve().parents[1] / "docs").resolve()
    if not resolved.is_file() or docs_root not in resolved.parents:
        return False
    opener(str(resolved))
    return True


def test_provider_key(
    provider_id: str,
    key: str,
    *,
    http_get_fn: HttpGetFn | None = None,
    timeout_sec: float = 10.0,
) -> dict[str, Any]:
    """Test one API key; never echoes the key back."""
    try:
        timeout_value = float(timeout_sec)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_timeout_sec") from exc
    if not math.isfinite(timeout_value) or timeout_value <= 0.0:
        raise ValueError("invalid_timeout_sec")
    spec = _spec_by_id(provider_id)
    provider = str(spec["id"])
    secret = _normalise_key(str(key or ""))
    if not secret:
        return {
            "ok": False,
            "provider": provider,
            "status_code": 0,
            "message": "chave_vazia",
        }
    quoted = urllib.parse.quote(secret, safe="")
    url = str(spec["test_url"]).format(key=quoted)
    headers: dict[str, str] = {}
    kind = str(spec["header_kind"])
    if kind == "bearer":
        headers["Authorization"] = f"Bearer {secret}"
    elif kind == "client-id":
        headers["Authorization"] = f"Client-ID {secret}"
        headers["Accept-Version"] = "v1"
    elif kind == "pexels":
        headers["Authorization"] = secret
    fetch = http_get_fn or _default_http_get
    try:
        result = fetch(url, headers=headers, timeout=timeout_value)
    except Exception as exc:  # noqa: BLE001 - mapped to erro_rede
        code = getattr(exc, "code", None)
        if isinstance(code, int) and code > 0:
            return _verdict(provider, code)
        return {
            "ok": False,
            "provider": provider,
            "status_code": 0,
            "message": "erro_rede",
        }
    if isinstance(result, tuple):
        status = int(result[0]) if result else 0
    else:
        status = int(getattr(result, "status_code", 0) or 0)
    return _verdict(provider, status)


def _verdict(provider: str, status_code: int) -> dict[str, Any]:
    if 200 <= status_code < 300:
        return {
            "ok": True,
            "provider": provider,
            "status_code": status_code,
            "message": "ok",
        }
    if status_code in {401, 403}:
        message = "chave_invalida"
    elif status_code == 429:
        message = "rate_limit"
    elif status_code == 0:
        message = "erro_rede"
    else:
        message = f"http_{status_code}"
    return {
        "ok": False,
        "provider": provider,
        "status_code": status_code,
        "message": message,
    }


def _print_status_table(
    env_path: Path,
    fallback_path: Path | None = None,
    *,
    print_fn: Callable[[str], Any] = print,
) -> dict[str, str]:
    values = _configured_values(env_path, fallback_path)
    print_fn(f"Arquivo .env: {env_path}")
    for spec in API_SPECS:
        print_fn(
            f"{spec['id']:<10} {spec['env_key']:<24} "
            f"{_status_label(spec, values)}"
        )
    return values


def _upsert_both(
    env_path: Path,
    mirror_path: Path | None,
    key: str,
    value: str,
) -> None:
    upsert_env_key(env_path, key, value)
    if mirror_path is not None and mirror_path != env_path:
        upsert_env_key(mirror_path, key, value)

def _clear_key(
    env_path: Path,
    mirror_path: Path | None,
    key: str,
) -> None:
    """Clear a key in the primary file and mirrored local .env.

    The mirror is only written when it actually contains the key,
    so an unset never creates stray ``KEY=`` lines locally.
    """
    upsert_env_key(env_path, key, "")
    if mirror_path is None or mirror_path == env_path:
        return
    if mirror_path.is_file() and _parse_env_file(mirror_path).get(key):
        upsert_env_key(mirror_path, key, "")

_ENV_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _upsert_many_env_keys(
    env_path: Path | str,
    updates: Iterable[tuple[str, str]],
) -> Path:
    """Apply all ``(key, value)`` updates with one atomic env write."""
    target = Path(env_path).expanduser()
    pairs = list(updates.items()) if isinstance(updates, Mapping) else list(updates)
    normalised: list[tuple[str, str]] = []
    for key, value in pairs:
        name = str(key or "").strip()
        if not _ENV_KEY_RE.match(name):
            raise ValueError("invalid_env_key")
        text_value = str(value or "")
        if "\n" in text_value or "\r" in text_value:
            raise ValueError("invalid_env_value")
        normalised.append((name, text_value))
    if not normalised:
        return target
    lines = (
        target.read_text(encoding="utf-8-sig").splitlines()
        if target.is_file()
        else []
    )
    for name, text_value in normalised:
        key_line_re = re.compile(
            r"^\s*(?:export\s+)?" + re.escape(name) + r"\s*="
        )
        replaced = False
        next_lines: list[str] = []
        for line in lines:
            if key_line_re.match(line):
                if not replaced:
                    next_lines.append(f"{name}={text_value}")
                    replaced = True
                continue
            next_lines.append(line)
        if not replaced:
            next_lines.append(f"{name}={text_value}")
        lines = next_lines
    content = "\n".join(lines) + "\n"
    return write_text_atomic(target, content)


def import_legacy_env(
    legacy_path: Path | str,
    *,
    env_path: Path | None = None,
) -> dict[str, Any]:
    """Import non-empty legacy env keys without overwriting existing values."""
    legacy = Path(legacy_path).expanduser()
    target = Path(env_path).expanduser() if env_path is not None else user_env_path()
    if not legacy.is_file():
        return {
            "ok": True,
            "imported": [],
            "skipped_reason": "legacy_env_not_found",
        }
    try:
        legacy_values = _parse_env_file(legacy)
    except OSError:
        return {
            "ok": False,
            "error_code": "legacy_env_read_failed",
            "imported": [],
            "legacy_path": str(legacy),
        }
    existing_values = (
        _parse_env_file(target) if target.is_file() else {}
    )
    imported: list[str] = []
    skipped: list[str] = []
    updates: list[tuple[str, str]] = []
    for key, value in legacy_values.items():
        if not str(value or "").strip():
            continue
        if str(existing_values.get(key) or "").strip():
            skipped.append(key)
            continue
        updates.append((key, value))
        existing_values[key] = value
        imported.append(key)
    if updates:
        _upsert_many_env_keys(target, updates)
    return {
        "ok": True,
        "imported": imported,
        "skipped": skipped,
        "legacy_path": str(legacy),
        "env_path": str(target),
    }


LEGACY_AUTO_KEYS: tuple[str, ...] = (
    "PEXELS_API_KEY",
    "PIXABAY_API_KEY",
    "UNSPLASH_ACCESS_KEY",
    "COVERR_API_KEY",
    "FREESOUND_API_KEY",
    "JAMENDO_CLIENT_ID",
    "VF_LLM_BASE_URL",
    "VF_LLM_MODEL",
    "VF_LLM_API_KEY",
)
_LEGACY_ENV_RELATIVE_PATHS: tuple[tuple[str, ...], ...] = (
    ("Legado", "VF_Studio", ".env"),
    ("Legado", "BRolling", ".env"),
)


def legacy_env_candidates(root: Path | str | None = None) -> list[Path]:
    """Locate known legacy ``.env`` files under the workspace/cwd root."""
    if root is not None:
        roots = [Path(root).expanduser().resolve()]
    else:
        roots = [
            Path.cwd().resolve(),
            Path(__file__).resolve().parents[1],
        ]
    ordered: list[Path] = []
    seen: set[str] = set()
    for base in roots:
        for parts in _LEGACY_ENV_RELATIVE_PATHS:
            candidate = base.joinpath(*parts)
            key = str(candidate)
            if key in seen:
                continue
            seen.add(key)
            ordered.append(candidate)
    return ordered


def import_legacy_auto(
    env_path: Path | str | None = None,
    *,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Import allowlisted legacy keys without overwriting existing values."""
    target = (
        Path(env_path).expanduser()
        if env_path is not None
        else user_env_path()
    )
    existing = _parse_env_file(target) if target.is_file() else {}
    imported_keys: list[str] = []
    skipped_existing_keys: list[str] = []
    sources_checked: list[str] = []
    updates: list[tuple[str, str]] = []
    for candidate in legacy_env_candidates(root):
        if not candidate.is_file():
            continue
        resolved_source = str(candidate.expanduser().resolve())
        sources_checked.append(resolved_source)
        try:
            values = _parse_env_file(candidate)
        except OSError:
            continue
        for key in LEGACY_AUTO_KEYS:
            value = str(values.get(key) or "").strip()
            if not value:
                continue
            if str(existing.get(key) or "").strip():
                if key not in skipped_existing_keys:
                    skipped_existing_keys.append(key)
                continue
            updates.append((key, value))
            existing[key] = value
            if key not in imported_keys:
                imported_keys.append(key)
    if updates:
        _upsert_many_env_keys(target, updates)
    return {
        "ok": True,
        "imported_keys": imported_keys,
        "skipped_existing_keys": skipped_existing_keys,
        "sources_checked": sources_checked,
        "legacy_env_detected": bool(sources_checked),
        "env_path": str(target),
    }


def _invoke_test_provider_key(
    provider_id: str,
    value: str,
    *,
    http_get_fn: HttpGetFn | None,
    timeout_sec: float,
) -> dict[str, Any]:
    try:
        parameters = inspect.signature(test_provider_key).parameters
    except (TypeError, ValueError):
        parameters = {}
    supports_timeout = "timeout_sec" in parameters or any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )
    if supports_timeout:
        return test_provider_key(
            provider_id,
            value,
            http_get_fn=http_get_fn,
            timeout_sec=timeout_sec,
        )
    return test_provider_key(
        provider_id,
        value,
        http_get_fn=http_get_fn,
    )


def _test_providers_ordered(
    providers: Sequence[Mapping[str, Any] | str],
    values: Mapping[str, str],
    *,
    http_get_fn: HttpGetFn | None = None,
    timeout_sec: float = 10.0,
) -> list[tuple[Mapping[str, Any], dict[str, Any]]]:
    configured: list[tuple[Mapping[str, Any], str]] = []
    for provider in providers:
        spec: Mapping[str, Any] = (
            _spec_by_id(provider) if isinstance(provider, str) else provider
        )
        value = str(values.get(str(spec["env_key"])) or "")
        if value:
            configured.append((spec, value))
    if not configured:
        return []
    if len(configured) == 1:
        spec, value = configured[0]
        result = _invoke_test_provider_key(
            str(spec["id"]),
            value,
            http_get_fn=http_get_fn,
            timeout_sec=timeout_sec,
        )
        return [(spec, result)]
    workers = min(6, len(configured))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(
                _invoke_test_provider_key,
                str(spec["id"]),
                value,
                http_get_fn=http_get_fn,
                timeout_sec=timeout_sec,
            )
            for spec, value in configured
        ]
        return [
            (spec, future.result())
            for (spec, _value), future in zip(
                configured, futures, strict=True
            )
        ]


def _test_configured_providers(
    values: Mapping[str, str],
    *,
    print_fn: Callable[[str], Any] = print,
    http_get_fn: HttpGetFn | None = None,
) -> None:
    results = _test_providers_ordered(
        API_SPECS,
        values,
        http_get_fn=http_get_fn,
        timeout_sec=10.0,
    )
    for spec, result in results:
        print_fn(
            f"{spec['id']}: {result['message']} "
            f"(HTTP {result['status_code']})"
        )
    if not results:
        print_fn("Nenhuma chave configurada para testar.")


def _configure_single_provider(
    env_path: Path,
    mirror_path: Path | None,
    spec: Mapping[str, Any],
    values: Mapping[str, str],
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], Any] = print,
    opener: Callable[[str], Any] | None = None,
    http_get_fn: HttpGetFn | None = None,
) -> bool:
    """Configure one provider; returns False when interactive input hits EOF."""
    open_target = opener or webbrowser.open
    print_fn("")
    print_fn(f"{spec['name']} — {spec['usage']}")
    print_fn(f"Licença: {spec['license']}")
    print_fn(f"Limite grátis: {spec['free_limit']}")
    print_fn(f"Obter chave: {spec['url']}")
    for step in spec["steps"]:
        print_fn(f"  - {step}")
    try:
        answer = str(
            input_fn("Abrir a página da API? (s/N): ") or ""
        ).strip().casefold()
    except EOFError:
        return False
    if answer in {"s", "sim", "y", "yes"}:
        _safe_open_target(str(spec["url"]), open_target)
    current = str(values.get(str(spec["env_key"])) or "")
    print_fn(
        f"Atual ({spec['env_key']}): "
        f"{mask_secret(current) if current else '[VAZIA]'}"
    )
    try:
        raw = str(
            input_fn("Cole a chave (Enter mantém, LIMPAR apaga): ") or ""
        )
    except EOFError:
        return False
    normalised = _normalise_key(raw)
    if not raw.strip():
        print_fn("Valor mantido.")
        return True
    if normalised.casefold() == "limpar":
        _clear_key(env_path, mirror_path, str(spec["env_key"]))
        print_fn(f"{spec['env_key']} removida.")
        return True
    _upsert_both(env_path, mirror_path, str(spec["env_key"]), normalised)
    print_fn(
        f"{spec['env_key']} salva: {mask_secret(normalised)}"
    )
    try:
        test_answer = str(
            input_fn("Testar a chave agora? (s/N): ") or ""
        ).strip().casefold()
    except EOFError:
        return False
    if test_answer in {"s", "sim", "y", "yes"}:
        result = test_provider_key(
            str(spec["id"]),
            normalised,
            http_get_fn=http_get_fn,
        )
        print_fn(
            f"{spec['id']}: {result['message']} "
            f"(HTTP {result['status_code']})"
        )
    return True


def _interactive_menu_impl(
    env_path: Path,
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], Any] = print,
    open_fn: Callable[[str], Any] | None = None,
    http_get_fn: HttpGetFn | None = None,
    mirror_path: Path | None = None,
) -> int:
    """Numbered interactive menu; returns 0 on exit."""
    opener = open_fn or webbrowser.open
    while True:
        values = _configured_values(env_path, mirror_path)
        print_fn("")
        print_fn("VF Studio — Configurar chaves de API")
        print_fn(f".env: {env_path}")
        for position, spec in enumerate(API_SPECS, start=1):
            print_fn(
                f"[{position}] {spec['name']} "
                f"({spec['env_key']}) {_status_label(spec, values)}"
            )
        print_fn("[T] Testar configuradas")
        print_fn("[G] Abrir guia docs/APIS_E_CHAVES.md")
        print_fn("[0] Sair")
        try:
            choice = str(input_fn("Escolha: ") or "").strip().casefold()
        except EOFError:
            return 0
        if choice in {"", "0"}:
            return 0
        if choice == "t":
            _test_configured_providers(
                values,
                print_fn=print_fn,
                http_get_fn=http_get_fn,
            )
            continue
        if choice == "g":
            guide = (
                Path(__file__).resolve().parents[1]
                / "docs"
                / "APIS_E_CHAVES.md"
            )
            print_fn(f"Guia: {guide}")
            _safe_open_target(str(guide), opener)
            continue
        if not choice.isdigit() or not (
            1 <= int(choice) <= len(API_SPECS)
        ):
            print_fn("Opção inválida.")
            continue
        if not _configure_single_provider(
            env_path,
            mirror_path,
            API_SPECS[int(choice) - 1],
            values,
            input_fn=input_fn,
            print_fn=print_fn,
            opener=opener,
            http_get_fn=http_get_fn,
        ):
            return 0


def interactive_menu(
    env_path: Path,
    *,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], Any] = print,
    open_fn: Callable[[str], Any] | None = None,
    http_get_fn: HttpGetFn | None = None,
    mirror_path: Path | None = None,
) -> int:
    try:
        return _interactive_menu_impl(
            env_path,
            input_fn=input_fn,
            print_fn=print_fn,
            open_fn=open_fn,
            http_get_fn=http_get_fn,
            mirror_path=mirror_path,
        )
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="configure_apis",
        description="Configura e testa as chaves de API do VF Studio",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="mostra o status mascarado das 6 APIs",
    )
    parser.add_argument(
        "--set",
        dest="set_value",
        metavar="KEY=VALOR",
        help="grava KEY=VALOR no .env (valor nunca é impresso)",
    )
    parser.add_argument(
        "--unset",
        dest="unset_key",
        metavar="KEY",
        help="remove o valor da chave KEY (grava KEY=)",
    )
    parser.add_argument(
        "--test",
        nargs="?",
        const="__all__",
        default=None,
        metavar="PROVIDER",
        help="testa uma API (ou todas as configuradas, sem valor)",
    )
    parser.add_argument(
        "--open",
        dest="open_provider",
        metavar="PROVIDER",
        help="abre a página da API no navegador",
    )
    parser.add_argument(
        "--env-file",
        dest="env_file",
        default=None,
        help="caminho explícito do .env (default: resolvido)",
    )
    parser.add_argument(
        "--import-legacy",
        nargs="?",
        const="__default__",
        default=None,
        metavar="CAMINHO",
        help="importa chaves não vazias de Legado/VF_Studio/.env sem sobrescrever",
    )
    parser.add_argument(
        "--import-legacy-auto",
        action="store_true",
        help=(
            "detecta Legado/VF_Studio/.env e Legado/BRolling/.env e importa "
            "apenas chaves conhecidas ausentes/vazias"
        ),
    )
    return parser


def _resolve_env_paths(
    args: argparse.Namespace,
) -> tuple[Path, Path | None, Path | None]:
    mirror_path: Path | None = None
    fallback_path: Path | None = None
    if args.env_file:
        env_path = Path(args.env_file).expanduser()
    else:
        env_path = user_env_path()
        local_env = resolve_workspace_env_path()
        if local_env.is_file() and local_env != env_path:
            mirror_path = local_env
            fallback_path = local_env
    return env_path, mirror_path, fallback_path


def _import_legacy_payload(
    args: argparse.Namespace,
    env_path: Path,
) -> dict[str, Any]:
    if args.import_legacy == "__default__":
        legacy_candidate = (
            Path(__file__).resolve().parents[1]
            / "Legado"
            / "VF_Studio"
            / ".env"
        )
    else:
        legacy_candidate = Path(str(args.import_legacy)).expanduser()
    return import_legacy_env(legacy_candidate, env_path=env_path)


def _run_set_mode(
    env_path: Path,
    mirror_path: Path | None,
    args: argparse.Namespace,
) -> int:
    key, separator, value = str(args.set_value).partition("=")
    spec = _SPEC_BY_ENV_KEY.get(key.strip())
    if not separator or spec is None:
        print(
            "Erro: use --set CHAVE=valor com uma das 6 chaves "
            "suportadas."
        )
        return 1
    normalised = _normalise_key(value)
    _upsert_both(env_path, mirror_path, key.strip(), normalised)
    print(
        f"{key.strip()} salva em {env_path}: "
        f"{mask_secret(normalised)}"
    )
    return 0


def _run_unset_mode(
    env_path: Path,
    mirror_path: Path | None,
    args: argparse.Namespace,
) -> int:
    spec = _SPEC_BY_ENV_KEY.get(str(args.unset_key).strip())
    if spec is None:
        print("Erro: chave não suportada para --unset.")
        return 1
    _clear_key(env_path, mirror_path, str(spec["env_key"]))
    print(f"{spec['env_key']} removida de {env_path}.")
    return 0


def _run_open_mode(args: argparse.Namespace) -> int:
    try:
        spec = _spec_by_id(str(args.open_provider))
    except ValueError:
        print(f"Erro: provedor desconhecido: {args.open_provider}")
        return 1
    if not _safe_open_target(str(spec["url"]), webbrowser.open):
        print(
            f"Erro: URL insegura para abertura: {spec['url']}"
        )
        return 1
    print(f"Abrindo {spec['url']}")
    return 0


def _run_test_mode(
    env_path: Path,
    mirror_path: Path | None,
    args: argparse.Namespace,
    http_get_fn: HttpGetFn | None,
) -> int:
    if args.test == "__all__":
        selected = list(API_SPECS)
        explicit = False
    else:
        try:
            selected = [_spec_by_id(str(args.test))]
        except ValueError:
            print(f"Erro: provedor desconhecido: {args.test}")
            return 1
        explicit = True
    values = _configured_values(env_path, mirror_path)
    results = _test_providers_ordered(
        selected,
        values,
        http_get_fn=http_get_fn,
        timeout_sec=10.0,
    )
    result_by_id = {
        str(spec["id"]): result for spec, result in results
    }
    tested_ok = True
    tested_any = False
    for spec in selected:
        value = str(values.get(str(spec["env_key"])) or "")
        if not value:
            print(
                f"{spec['id']}: chave_nao_configurada "
                f"({spec['env_key']} vazia)"
            )
            if explicit:
                return 1
            continue
        tested_any = True
        result = result_by_id[str(spec["id"])]
        print(
            f"{spec['id']}: {result['message']} "
            f"(HTTP {result['status_code']})"
        )
        if not result["ok"]:
            tested_ok = False
    return 0 if tested_ok and tested_any else 1


def _main_impl(
    argv: list[str] | None = None,
    *,
    http_get_fn: HttpGetFn | None = None,
) -> int:
    args = _build_parser().parse_args(argv)
    load_workspace_env()
    env_path, mirror_path, fallback_path = _resolve_env_paths(args)

    if args.import_legacy_auto:
        payload = import_legacy_auto(env_path=env_path)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.import_legacy is not None:
        payload = _import_legacy_payload(args, env_path)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.set_value:
        return _run_set_mode(env_path, mirror_path, args)
    if args.unset_key:
        return _run_unset_mode(env_path, mirror_path, args)
    if args.open_provider:
        return _run_open_mode(args)
    if args.test is not None:
        return _run_test_mode(env_path, mirror_path, args, http_get_fn)
    if args.status:
        _print_status_table(env_path, fallback_path)
        return 0
    return interactive_menu(
        env_path, http_get_fn=http_get_fn, mirror_path=mirror_path
    )


def main(
    argv: list[str] | None = None,
    *,
    http_get_fn: HttpGetFn | None = None,
) -> int:
    try:
        return _main_impl(argv, http_get_fn=http_get_fn)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
