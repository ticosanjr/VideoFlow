"""Configure and test free API keys for the VF Studio providers.

Interactive menu (default) and CLI modes (``--status``, ``--set``,
``--unset``, ``--test``, ``--open``). Keys are read/written through
``vf_core.env`` helpers and are **never** printed in full — only
masked forms (``abcd...wxyz``) ever reach stdout/stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections.abc import Callable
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
            return _Response(int(getattr(response, "status", 200)))
    except urllib.error.HTTPError as exc:
        http_error = exc
        return _Response(int(exc.code))
    finally:
        if http_error is not None:
            close_fn = getattr(http_error, "close", None)
            if callable(close_fn):
                close_fn()


def test_provider_key(
    provider_id: str,
    key: str,
    *,
    http_get_fn: HttpGetFn | None = None,
    timeout_sec: float = 10.0,
) -> dict[str, Any]:
    """Test one API key; never echoes the key back."""
    spec = _spec_by_id(provider_id)
    provider = str(spec["id"])
    secret = _normalise_key(str(key or ""))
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
        result = fetch(url, headers=headers, timeout=float(timeout_sec))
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
    legacy_values = _parse_env_file(legacy)
    existing_values = (
        _parse_env_file(target) if target.is_file() else {}
    )
    imported: list[str] = []
    skipped: list[str] = []
    for key, value in legacy_values.items():
        if not str(value or "").strip():
            continue
        if str(existing_values.get(key) or "").strip():
            skipped.append(key)
            continue
        upsert_env_key(target, key, value)
        existing_values[key] = value
        imported.append(key)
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
            upsert_env_key(target, key, value)
            existing[key] = value
            if key not in imported_keys:
                imported_keys.append(key)
    return {
        "ok": True,
        "imported_keys": imported_keys,
        "skipped_existing_keys": skipped_existing_keys,
        "sources_checked": sources_checked,
        "legacy_env_detected": bool(sources_checked),
        "env_path": str(target),
    }


def interactive_menu(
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
            tested = 0
            for spec in API_SPECS:
                value = str(values.get(str(spec["env_key"])) or "")
                if not value:
                    continue
                tested += 1
                result = test_provider_key(
                    str(spec["id"]), value, http_get_fn=http_get_fn
                )
                print_fn(
                    f"{spec['id']}: {result['message']} "
                    f"(HTTP {result['status_code']})"
                )
            if not tested:
                print_fn("Nenhuma chave configurada para testar.")
            continue
        if choice == "g":
            guide = (
                Path(__file__).resolve().parents[1]
                / "docs"
                / "APIS_E_CHAVES.md"
            )
            print_fn(f"Guia: {guide}")
            opener(str(guide))
            continue
        if not choice.isdigit() or not (
            1 <= int(choice) <= len(API_SPECS)
        ):
            print_fn("Opção inválida.")
            continue
        spec = API_SPECS[int(choice) - 1]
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
            return 0
        if answer in {"s", "sim", "y", "yes"}:
            opener(str(spec["url"]))
        current = str(values.get(str(spec["env_key"])) or "")
        print_fn(
            f"Atual ({spec['env_key']}): "
            f"{mask_secret(current) if current else '[VAZIA]'}"
        )
        try:
            raw = str(
                input_fn(
                    "Cole a chave (Enter mantém, LIMPAR apaga): "
                )
                or ""
            )
        except EOFError:
            return 0
        normalised = _normalise_key(raw)
        if not raw.strip():
            print_fn("Valor mantido.")
            continue
        if normalised.casefold() == "limpar":
            _clear_key(env_path, mirror_path, str(spec["env_key"]))
            print_fn(f"{spec['env_key']} removida.")
            continue
        _upsert_both(env_path, mirror_path, str(spec["env_key"]), normalised)
        print_fn(
            f"{spec['env_key']} salva: {mask_secret(normalised)}"
        )
        try:
            answer = str(
                input_fn("Testar a chave agora? (s/N): ") or ""
            ).strip().casefold()
        except EOFError:
            return 0
        if answer in {"s", "sim", "y", "yes"}:
            result = test_provider_key(
                str(spec["id"]),
                normalised,
                http_get_fn=http_get_fn,
            )
            print_fn(
                f"{spec['id']}: {result['message']} "
                f"(HTTP {result['status_code']})"
            )


def main(
    argv: list[str] | None = None,
    *,
    http_get_fn: HttpGetFn | None = None,
) -> int:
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
    args = parser.parse_args(argv)
    load_workspace_env()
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

    if args.import_legacy_auto:
        payload = import_legacy_auto(env_path=env_path)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.import_legacy is not None:
        if args.import_legacy == "__default__":
            legacy_candidate = (
                Path(__file__).resolve().parents[1]
                / "Legado"
                / "VF_Studio"
                / ".env"
            )
        else:
            legacy_candidate = Path(str(args.import_legacy)).expanduser()
        payload = import_legacy_env(legacy_candidate, env_path=env_path)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    if args.set_value:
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

    if args.unset_key:
        spec = _SPEC_BY_ENV_KEY.get(str(args.unset_key).strip())
        if spec is None:
            print("Erro: chave não suportada para --unset.")
            return 1
        _clear_key(env_path, mirror_path, str(spec["env_key"]))
        print(f"{spec['env_key']} removida de {env_path}.")
        return 0

    if args.open_provider:
        try:
            spec = _spec_by_id(str(args.open_provider))
        except ValueError:
            print(f"Erro: provedor desconhecido: {args.open_provider}")
            return 1
        webbrowser.open(str(spec["url"]))
        print(f"Abrindo {spec['url']}")
        return 0

    if args.test is not None:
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
            result = test_provider_key(
                str(spec["id"]), value, http_get_fn=http_get_fn
            )
            print(
                f"{spec['id']}: {result['message']} "
                f"(HTTP {result['status_code']})"
            )
            if not result["ok"]:
                tested_ok = False
        return 0 if tested_ok and tested_any else 1

    if args.status:
        _print_status_table(env_path, fallback_path)
        return 0

    return interactive_menu(
        env_path, http_get_fn=http_get_fn, mirror_path=mirror_path
    )


if __name__ == "__main__":
    raise SystemExit(main())
