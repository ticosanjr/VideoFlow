"""Unified VideoFlow Studio setup, registry and local OpenCode preparer.

The script is intentionally stdlib-only so it can run directly with
``uv run --no-project python tools/vf_studio_setup.py ...`` before the
workspace has been synchronized. It resolves every package under
``packages/<name>``, supports ``--lite`` (drops heavy CUDA/SigLIP extras),
merges local ``opencode.json`` without touching global configs, installs
``.opencode/commands/*.md`` (com espelho ``.opencode/command/*.md``)
and creates ``TesteRapido/`` automatically.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from uuid import uuid4

Runner = Callable[..., subprocess.CompletedProcess[str]]

_HEAVY_EXTRAS = frozenset({"ai", "align", "asr", "matte", "vision"})
_ALLOWED_PROFILES = ("all", "youtube", "shorts", "vault", "minimal")
_RESULTADOS_COMMAND_FALLBACK = """---
description: Auditoria detalhada de resultados de execuções MCP com referências exatas
---

# /resultados — Auditoria detalhada de execuções

Execute `studio_resultados` (vf-orchestrator) ou
`uv run python tools/audit_results.py "<pasta>"` e apresente todos os erros,
problemas, avisos, inconsistências e melhorias priorizadas com referências
exatas (`arquivo:chave=valor`) e o `RESULTADOS_AUDITORIA.md` gerado.
"""


class SetupError(RuntimeError):
    """Raised when the workspace install/registration cannot proceed."""


def workspace_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_registry(root: Path | None = None) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    path = base / "mcp_registry.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise SetupError(f"invalid registry: {exc}") from exc
    if not isinstance(payload, dict):
        raise SetupError("mcp_registry.json must contain an object")
    if not isinstance(payload.get("packages"), list):
        raise SetupError("mcp_registry.json packages must be a list")
    if not isinstance(payload.get("mcps"), list):
        raise SetupError("mcp_registry.json mcps must be a list")
    return payload


def _pyproject_version(base: Path) -> str:
    path = base / "pyproject.toml"
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return ""
    in_project = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_project = stripped == "[project]"
            continue
        if not in_project:
            continue
        key, separator, value = stripped.partition("=")
        if not separator or key.strip() != "version":
            continue
        return value.strip().strip('"').strip("'")
    return ""


def workspace_version(root: Path | None = None) -> str:
    """Read the canonical workspace version from registry or pyproject."""
    base = Path(root) if root is not None else workspace_root()
    registry_path = base / "mcp_registry.json"
    try:
        payload = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        payload = None
    if isinstance(payload, Mapping):
        value = str(payload.get("workspace_version") or "").strip()
        if value:
            return value
    value = _pyproject_version(base)
    if value:
        return value
    return "0.0.0"


def _version_key(suffix: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in suffix.replace("-", ".").split("."):
        digits = "".join(character for character in chunk if character.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _resolve_package_dir(root: Path, declared_path: str) -> Path:
    """Resolve a registry package dir under ``packages/`` or versioned siblings."""
    base = Path(root)
    declared = str(declared_path).strip()
    if not declared:
        raise SetupError("package_dir_missing: <empty>")
    raw = Path(declared)
    exact = raw if raw.is_absolute() else base / raw
    if exact.is_dir():
        return exact

    name = raw.name
    fallback_candidates = [exact.parent, base / "packages", base]
    searched: set[Path] = set()
    for parent in fallback_candidates:
        parent_key = parent.resolve() if parent.exists() else parent
        if parent_key in searched:
            continue
        searched.add(parent_key)
        normalized = parent / name
        if normalized.is_dir():
            return normalized
        if not parent.is_dir():
            continue
        candidates: list[tuple[tuple[int, ...], Path]] = []
        for candidate in parent.glob(f"{name}-*"):
            if not candidate.is_dir():
                continue
            if not (candidate / "pyproject.toml").is_file():
                continue
            suffix = candidate.name[len(name) + 1 :]
            candidates.append((_version_key(suffix), candidate))
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            return candidates[0][1]
    raise SetupError(f"package_dir_missing: {declared}")


def _guide_source_path(
    root: Path,
    mcp: Mapping[str, Any],
    project_dir: Path,
) -> Path:
    guide = Path(str(mcp["guide"]))
    direct = guide if guide.is_absolute() else Path(root) / guide
    if direct.is_file():
        return direct
    project = str(mcp["project"])
    project_name = Path(project).name
    if guide.parts and guide.parts[0] == "packages" and len(guide.parts) > 2:
        candidate = project_dir.joinpath(*guide.parts[2:])
        if candidate.is_file():
            return candidate
    if guide.parts and guide.parts[0] in {project, project_name}:
        candidate = project_dir.joinpath(*guide.parts[1:])
        if candidate.is_file():
            return candidate
    candidate = project_dir / "AGENTS.md"
    if candidate.is_file():
        return candidate
    return direct


def _extras_args(extras: Sequence[str]) -> list[str]:
    result: list[str] = []
    for extra in extras:
        result.extend(["--extra", str(extra)])
    return result


def _effective_extras(extras: Sequence[str], *, lite: bool) -> list[str]:
    if not lite:
        return [str(item) for item in extras]
    return [str(item) for item in extras if str(item) not in _HEAVY_EXTRAS]


def _uv() -> str:
    found = shutil.which("uv")
    if found is None:
        raise SetupError("uv_not_found")
    return found


def _runner(runner: Runner | None) -> Runner:
    return runner or subprocess.run


def _accepts_keyword(fn: Callable[..., Any], keyword: str) -> bool:
    try:
        signature = inspect.signature(fn)
    except (TypeError, ValueError):
        return True
    parameters = signature.parameters
    if keyword in parameters:
        return True
    return any(
        parameter.kind == inspect.Parameter.VAR_KEYWORD
        for parameter in parameters.values()
    )


def _invoke_runner(
    runner: Runner | None,
    command: list[str],
    *,
    timeout: float | None = None,
    cwd: Path | None = None,
) -> Any:
    callable_obj = _runner(runner)
    kwargs: dict[str, Any] = {}
    if _accepts_keyword(callable_obj, "check"):
        kwargs["check"] = True
    if timeout is not None and _accepts_keyword(callable_obj, "timeout"):
        kwargs["timeout"] = timeout
    if cwd is not None and _accepts_keyword(callable_obj, "cwd"):
        kwargs["cwd"] = cwd
    result = callable_obj(command, **kwargs)
    returncode = getattr(result, "returncode", 0)
    if isinstance(returncode, int) and returncode != 0:
        raise subprocess.CalledProcessError(
            returncode,
            command,
            output=getattr(result, "stdout", None),
            stderr=getattr(result, "stderr", None),
        )
    return result


def _find_package(registry: Mapping[str, Any], name: str) -> dict[str, Any] | None:
    for package in registry.get("packages", []):
        if isinstance(package, Mapping) and package.get("name") == name:
            return dict(package)
    return None


def compute_install_stamp(root: Path, *, lite: bool) -> str:
    """Calcula o hash determinístico do estado de dependências do workspace."""
    base = Path(root)
    digest = hashlib.sha256()
    mode = "lite" if lite else "full"
    digest.update(f"vf_install_stamp:v2\nmode={mode}\n".encode())
    pyproject = base / "pyproject.toml"
    if pyproject.is_file():
        digest.update(b"pyproject.toml\n")
        digest.update(pyproject.read_bytes())
        digest.update(b"\n")
    for path in sorted((base / "packages").glob("*/pyproject.toml")):
        relative = path.relative_to(base).as_posix().encode("utf-8")
        digest.update(relative + b"\n")
        digest.update(path.read_bytes())
        digest.update(b"\n")
    lock = base / "uv.lock"
    if lock.is_file():
        digest.update(b"uv.lock\n")
        digest.update(lock.read_bytes())
        digest.update(b"\n")
    return digest.hexdigest()


def venv_python_path(root: Path) -> Path:
    base = Path(root)
    if os.name == "nt":
        return base / ".venv" / "Scripts" / "python.exe"
    return base / ".venv" / "bin" / "python"


def is_install_stamp_valid(root: Path, *, lite: bool) -> bool:
    base = Path(root)
    stamp_path = base / ".venv" / ".vf_install_stamp"
    if not venv_python_path(base).is_file() or not stamp_path.is_file():
        return False
    try:
        content = stamp_path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return False
    return content == compute_install_stamp(base, lite=lite)


def write_install_stamp(root: Path, *, lite: bool) -> Path:
    base = Path(root)
    stamp_path = base / ".venv" / ".vf_install_stamp"
    _write_text_atomic(stamp_path, compute_install_stamp(base, lite=lite) + "\n")
    return stamp_path


def sync_workspace(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    lite: bool = False,
    force: bool = False,
    dry_run: bool = False,
    timeout_sec: float = 1800.0,
) -> dict[str, Any]:
    """Sincroniza o workspace uma única vez com stamp SHA-256 idempotente."""
    base = Path(root) if root is not None else workspace_root()
    uv = _uv()
    if lite:
        command = [uv, "sync", "--all-packages", "--all-groups"]
    else:
        command = [
            uv,
            "sync",
            "--all-packages",
            "--all-extras",
            "--all-groups",
        ]
    expected_stamp = compute_install_stamp(base, lite=lite)
    if not force and is_install_stamp_valid(base, lite=lite):
        return {
            "skipped": True,
            "stamp_hit": True,
            "command": command,
            "stamp": expected_stamp,
        }
    if not dry_run:
        try:
            _invoke_runner(
                runner,
                command,
                timeout=timeout_sec,
                cwd=base,
            )
        except (
            subprocess.CalledProcessError,
            subprocess.TimeoutExpired,
            OSError,
        ) as exc:
            raise SetupError(f"sync_failed: {exc}") from exc
        write_install_stamp(base, lite=lite)
    return {
        "skipped": False,
        "stamp_hit": False,
        "command": command,
        "stamp": expected_stamp,
        "dry_run": dry_run,
    }


def sync_packages(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    lite: bool = False,
    force: bool = False,
    dry_run: bool = False,
) -> list[list[str]]:
    result = sync_workspace(
        root,
        runner=runner,
        lite=lite,
        force=force,
        dry_run=dry_run,
    )
    if result.get("stamp_hit") and not dry_run:
        return []
    return [list(result["command"])]


def health_packages(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    lite: bool = False,
    dry_run: bool = False,
    strict: bool = True,
    max_workers: int = 4,
) -> list[list[str]]:
    base = Path(root) if root is not None else workspace_root()
    registry = load_registry(base)
    uv = _uv()
    commands: list[list[str]] = []
    for package in registry.get("packages", []):
        if not isinstance(package, Mapping):
            continue
        entry = package.get("health_entry")
        if not entry:
            continue
        project = _resolve_package_dir(base, str(package["path"]))
        extras = _effective_extras(package.get("extras", []), lite=lite)
        health_args = package.get("health_args") or ["health"]
        command = [
            uv,
            "run",
            "--project",
            str(project),
            *_extras_args(extras),
            str(entry),
            *[str(item) for item in health_args],
        ]
        commands.append(command)
    if dry_run or len(commands) <= 1:
        if not dry_run:
            for command in commands:
                try:
                    _invoke_runner(runner, command, timeout=60.0)
                except Exception:  # noqa: BLE001 - strict/lite mode decide below
                    if strict:
                        raise
        return commands
    workers = min(max(1, int(max_workers)), len(commands))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [
            executor.submit(
                _invoke_runner,
                runner,
                command,
                timeout=60.0,
            )
            for command in commands
        ]
        errors: list[Exception] = []
        for future in futures:
            try:
                future.result()
            except Exception as exc:  # noqa: BLE001 - strict decides below
                errors.append(exc)
        if strict and errors:
            raise errors[0]
    return commands


def playwright_command(root: Path | None = None) -> list[str]:
    base = Path(root) if root is not None else workspace_root()
    python_path = venv_python_path(base)
    if python_path.is_file():
        return [
            str(python_path),
            "-m",
            "playwright",
            "install",
            "chromium",
        ]
    registry = load_registry(base)
    package = _find_package(registry, "vf-mograph")
    if package is None:
        package = {"path": "packages/vf-mograph"}
    project = _resolve_package_dir(base, str(package["path"]))
    return [
        _uv(),
        "run",
        "--project",
        str(project),
        "python",
        "-m",
        "playwright",
        "install",
        "chromium",
    ]


def find_cached_chromium() -> Path | None:
    """Procura um Chromium já instalado nos caches conhecidos do Playwright."""
    roots: list[Path] = []
    browsers_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if browsers_path:
        roots.append(Path(browsers_path).expanduser())
    local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
    if local_appdata:
        roots.append(Path(local_appdata).expanduser() / "ms-playwright")
    user_profile = os.environ.get("USERPROFILE", "").strip()
    if user_profile:
        roots.append(
            Path(user_profile).expanduser() / "AppData" / "Local" / "ms-playwright"
        )
    roots.append(Path.home() / ".cache" / "ms-playwright")
    patterns = (
        "chrome-win*/chrome.exe",
        "chrome-linux*/chrome",
        "chrome-mac*/**/Chromium",
        "chrome-mac*/**/Google Chrome for Testing",
        "chrome-mac*/**/chrome",
    )
    for root in roots:
        if not root.is_dir():
            continue
        for chromium in sorted(root.glob("chromium-*")):
            if not chromium.is_dir():
                continue
            for pattern in patterns:
                for candidate in sorted(chromium.glob(pattern)):
                    if candidate.is_file():
                        return candidate
    return None


def install_chromium(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    force: bool = False,
    dry_run: bool = False,
    timeout_sec: float = 600.0,
) -> list[str]:
    if not force and not dry_run and find_cached_chromium() is not None:
        return []
    command = playwright_command(root)
    if not dry_run:
        try:
            _invoke_runner(runner, command, timeout=timeout_sec)
        except (
            subprocess.CalledProcessError,
            subprocess.TimeoutExpired,
            OSError,
        ) as exc:
            raise SetupError(f"chromium_install_failed: {exc}") from exc
    return command


def _global_config_dirs() -> list[Path]:
    roots: list[Path] = [(Path.home() / ".config" / "opencode").resolve()]
    for env_name in (
        "XDG_CONFIG_HOME",
        "APPDATA",
        "LOCALAPPDATA",
    ):
        raw = os.environ.get(env_name, "").strip()
        if raw:
            roots.append((Path(raw).expanduser() / "opencode").resolve())
    deduped: list[Path] = []
    for root in roots:
        if root not in deduped:
            deduped.append(root)
    return deduped


def _is_global(target: Path) -> bool:
    resolved = Path(target).expanduser().resolve()
    resolved_key = os.path.normcase(str(resolved))
    for global_dir in _global_config_dirs():
        global_key = os.path.normcase(str(global_dir))
        if resolved_key == global_key or resolved_key.startswith(
            global_key + os.sep
        ):
            return True
    return False


def _read_config(path: Path) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SetupError(f"cannot read {path}: {exc}") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SetupError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SetupError(f"{path} must contain a JSON object")
    return payload


def _normalized_command_path(path: Path) -> str:
    return str(path).replace("\\", "/").casefold()


def _prune_stale_workspace_mcps(
    mcp_config: dict[str, Any],
    registry: Mapping[str, Any],
    base: Path,
) -> None:
    """Remove legacy workspace commands pointing to missing packages/Legado."""
    registered_names = {
        str(mcp.get("name") or "")
        for mcp in registry.get("mcps", [])
        if isinstance(mcp, Mapping)
    }
    valid_dirs: set[str] = set()
    for mcp in registry.get("mcps", []):
        if not isinstance(mcp, Mapping):
            continue
        try:
            project = _resolve_package_dir(base, str(mcp["project"]))
        except SetupError:
            continue
        valid_dirs.add(_normalized_command_path(project.resolve()))
    packages_root = _normalized_command_path((base / "packages").resolve())
    for name in list(mcp_config):
        if name in registered_names:
            continue
        entry = mcp_config.get(name)
        if not isinstance(entry, Mapping):
            continue
        command = entry.get("command")
        if not isinstance(command, list):
            continue
        tokens = [str(token).replace("\\", "/").casefold() for token in command]
        if any("legado/" in token or token.endswith("/legado") for token in tokens):
            mcp_config.pop(name, None)
            continue
        package_tokens = [
            token
            for token in tokens
            if packages_root in token or "/packages/vf-" in token
        ]
        if package_tokens and not any(
            any(valid in token for valid in valid_dirs)
            for token in package_tokens
        ):
            mcp_config.pop(name, None)


def _replace_with_retries(temporary: Path, target: Path) -> None:
    delays = (0.02, 0.05, 0.10, 0.20, 0.40)
    for attempt in range(len(delays) + 1):
        try:
            os.replace(temporary, target)
            return
        except PermissionError:
            if attempt >= len(delays):
                raise
            time.sleep(delays[attempt])


def _write_text_atomic(
    path: Path,
    text: str,
    *,
    encoding: str = "utf-8",
    skip_if_unchanged: bool = True,
) -> None:
    target = Path(path)
    if skip_if_unchanged and target.is_file():
        try:
            if target.read_bytes() == text.encode(encoding):
                return
        except OSError:
            pass
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(text, encoding=encoding)
        _replace_with_retries(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def _copy_if_changed(source: Path, destination: Path) -> bool:
    src = Path(source)
    dst = Path(destination)
    source_bytes = src.read_bytes()
    if dst.is_file():
        try:
            if dst.read_bytes() == source_bytes:
                return False
        except OSError:
            pass
    dst.parent.mkdir(parents=True, exist_ok=True)
    temporary = dst.with_name(f".{dst.name}.{uuid4().hex}.tmp")
    try:
        shutil.copy2(src, temporary)
        _replace_with_retries(temporary, dst)
    finally:
        temporary.unlink(missing_ok=True)
    return True


def _write_config(path: Path, payload: dict[str, Any]) -> None:
    target = Path(path)
    had_bom = False
    try:
        had_bom = target.is_file() and target.read_bytes()[:3] == b"\xef\xbb\xbf"
    except OSError:
        had_bom = False
    _write_text_atomic(
        target,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8-sig" if had_bom else "utf-8",
    )


def _mcp_command(
    root: Path,
    mcp: Mapping[str, Any],
    *,
    project_dir: Path | None = None,
    lite: bool = False,
) -> list[str]:
    project = project_dir or _resolve_package_dir(root, str(mcp["project"]))
    extras = _effective_extras(mcp.get("extras", []), lite=lite)
    return [
        "uv",
        "run",
        "--project",
        str(project),
        *_extras_args(extras),
        str(mcp["entry"]),
    ]


def _combined_agents(
    mcps: Sequence[Mapping[str, Any]],
    recipes: Sequence[Mapping[str, Any]] | None = None,
    *,
    version: str = "",
) -> str:
    resolved_version = str(version or workspace_version()).strip() or "0.0.0"
    lines = [
        f"# VideoFlow {resolved_version} — MCPs locais",
        "",
        f"Esta pasta reúne os MCPs do workspace VideoFlow {resolved_version}:",
        "",
    ]
    for mcp in mcps:
        lines.append(
            f"- `{mcp['name']}` — guia em `MCP_GUIDES/{mcp['name']}-AGENTS.md`"
        )
    for recipe in recipes or []:
        name = str(recipe.get("name") or "")
        if not name:
            continue
        lines.append(f"- `{name}` — receita em `MCP_GUIDES/{name}.md`")
    lines.extend(
        [
            "",
            "Para rodar o teste completo sobre o vídeo da pasta raiz, use",
            "`/teste-completo` ou siga `MCP_GUIDES/teste-completo.md`.",
            "Para auditoria detalhada de resultados, use `/resultados <pasta>`.",
            "O orquestrador unificado também está disponível via `vf-studio`.",
            "Nunca altere o `opencode.json` global do usuário.",
            "",
        ]
    )
    return "\n".join(lines)


def _install_resultados_command(
    base: Path,
    target: Path,
) -> tuple[Path, Path]:
    source = base / ".opencode" / "commands" / "resultados.md"
    body = (
        source.read_text(encoding="utf-8")
        if source.is_file()
        else _RESULTADOS_COMMAND_FALLBACK
    )
    commands_dir = target / ".opencode" / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    destination = commands_dir / "resultados.md"
    _write_text_atomic(destination, body)
    mirror_dir = target / ".opencode" / "command"
    mirror_dir.mkdir(parents=True, exist_ok=True)
    mirror = mirror_dir / "resultados.md"
    _write_text_atomic(mirror, body)
    return destination.resolve(), mirror.resolve()


def _select_and_validate_mcps(
    base: Path,
    registry: Mapping[str, Any],
    *,
    mcp_names: Sequence[str] | None = None,
    profile: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Path], list[str], str]:
    resolved_profile = profile or "all"
    mcps_raw = [
        dict(item)
        for item in registry.get("mcps", [])
        if isinstance(item, Mapping)
    ]
    names_in_registry = [str(mcp.get("name") or "") for mcp in mcps_raw]
    if mcp_names is not None:
        selected_names: list[str] | None = [str(name) for name in mcp_names]
    elif profile is not None:
        profiles = registry.get("profiles") or {}
        if profile not in profiles:
            raise SetupError("unknown_profile")
        selected_names = [str(name) for name in profiles[profile]]
    else:
        selected_names = None
    selected = [
        mcp
        for mcp in mcps_raw
        if selected_names is None or mcp.get("name") in selected_names
    ]
    if selected_names is not None and len(selected) != len(set(selected_names)):
        raise SetupError("missing_registered_mcp")
    if selected_names is not None and any(
        name not in names_in_registry for name in selected_names
    ):
        raise SetupError("missing_registered_mcp")

    project_dirs: dict[str, Path] = {}
    available: list[dict[str, Any]] = []
    for mcp in selected:
        name = str(mcp.get("name") or "")
        try:
            project_dir = _resolve_package_dir(base, str(mcp["project"]))
        except SetupError:
            raise SetupError("missing_registered_mcp") from None
        guide_source = _guide_source_path(base, mcp, project_dir)
        if not guide_source.is_file():
            raise SetupError("missing_registered_mcp")
        project_dirs[name] = project_dir
        available.append(mcp)
    expected_names = [str(mcp["name"]) for mcp in selected]
    if {str(mcp["name"]) for mcp in available} != set(expected_names):
        raise SetupError("missing_registered_mcp")
    return available, project_dirs, expected_names, resolved_profile


def _collect_recipe_entries(
    base: Path,
    registry: Mapping[str, Any],
) -> list[dict[str, str]]:
    recipe_entries: list[dict[str, str]] = []
    for recipe in registry.get("recipes") or []:
        if not isinstance(recipe, Mapping):
            continue
        name = str(recipe.get("name") or "").strip()
        source_rel = str(recipe.get("source") or "").strip()
        if not name or not source_rel:
            continue
        source = base / source_rel
        if not source.is_file():
            continue
        recipe_entries.append(
            {
                "name": name,
                "source": str(source),
                "description": str(recipe.get("description") or name),
            }
        )
    return recipe_entries


def _plan_mcp_entries(
    base: Path,
    available: Sequence[Mapping[str, Any]],
    project_dirs: Mapping[str, Path],
    *,
    lite: bool,
) -> dict[str, Any]:
    plan_entries: dict[str, Any] = {}
    for mcp in available:
        name = str(mcp["name"])
        plan_entries[name] = {
            "type": "local",
            "command": _mcp_command(
                base,
                mcp,
                project_dir=project_dirs[name],
                lite=lite,
            ),
            "enabled": True,
            "environment": {
                "PYTHONUTF8": "1",
                "PYTHONIOENCODING": "utf-8",
            },
        }
    return plan_entries


def _write_opencode_mcps(
    target: Path,
    base: Path,
    registry: Mapping[str, Any],
    available: Sequence[Mapping[str, Any]],
    project_dirs: Mapping[str, Path],
    *,
    lite: bool,
) -> str | None:
    config_path = target / "opencode.json"
    backup_path = target / "opencode.json.bak"
    previous_bytes: bytes | None = None
    if config_path.is_file():
        payload = _read_config(config_path)
        previous_bytes = config_path.read_bytes()
    else:
        payload = {
            "$schema": "https://opencode.ai/config.json",
            "mcp": {},
        }
    mcp_config = payload.get("mcp")
    if mcp_config is None:
        mcp_config = {}
        payload["mcp"] = mcp_config
    if not isinstance(mcp_config, dict):
        raise SetupError(f"mcp in {config_path} must be a JSON object")
    _prune_stale_workspace_mcps(mcp_config, registry, base)

    for mcp in available:
        name = str(mcp["name"])
        existing = mcp_config.get(name)
        entry: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
        environment = entry.get("environment")
        environment = dict(environment) if isinstance(environment, dict) else {}
        environment["PYTHONUTF8"] = "1"
        environment["PYTHONIOENCODING"] = "utf-8"
        entry.update(
            {
                "type": "local",
                "command": _mcp_command(
                    base,
                    mcp,
                    project_dir=project_dirs[name],
                    lite=lite,
                ),
                "enabled": True,
                "environment": environment,
            }
        )
        mcp_config[name] = entry
    had_bom = (
        previous_bytes is not None
        and previous_bytes[:3] == b"\xef\xbb\xbf"
    )
    new_bytes = (
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8-sig" if had_bom else "utf-8")
    if previous_bytes is not None and new_bytes != previous_bytes:
        _copy_if_changed(config_path, backup_path)
    backup = (
        str(backup_path.resolve())
        if previous_bytes is not None and backup_path.is_file()
        else None
    )
    _write_config(config_path, payload)
    written = _read_config(config_path)
    written_mcp = written.get("mcp")
    expected_names = [str(mcp["name"]) for mcp in available]
    if not isinstance(written_mcp, dict) or any(
        name not in written_mcp for name in expected_names
    ):
        raise SetupError("missing_registered_mcp")
    return backup


def _install_guides_and_recipes(
    target: Path,
    base: Path,
    available: Sequence[Mapping[str, Any]],
    project_dirs: Mapping[str, Path],
    recipe_entries: Sequence[Mapping[str, str]],
) -> tuple[
    list[str],
    list[dict[str, Any]],
    tuple[Path, Path],
]:
    guides_dir = target / "MCP_GUIDES"
    guides: list[str] = []
    for mcp in available:
        name = str(mcp["name"])
        guide = _guide_source_path(base, mcp, project_dirs[name])
        guides_dir.mkdir(parents=True, exist_ok=True)
        destination = guides_dir / f"{name}-AGENTS.md"
        _write_text_atomic(destination, guide.read_text(encoding="utf-8"))
        guides.append(str(destination.resolve()))

    installed_recipes: list[dict[str, Any]] = []
    for recipe in recipe_entries:
        name = recipe["name"]
        source = Path(recipe["source"])
        guides_dir.mkdir(parents=True, exist_ok=True)
        guide_dest = guides_dir / f"{name}.md"
        body = source.read_text(encoding="utf-8")
        _write_text_atomic(guide_dest, body)
        commands_dir = target / ".opencode" / "commands"
        commands_dir.mkdir(parents=True, exist_ok=True)
        command_dest = commands_dir / f"{name}.md"
        command_body = (
            f"---\ndescription: {recipe['description']}\n---\n\n{body}"
        )
        _write_text_atomic(command_dest, command_body)
        command_mirror_dir = target / ".opencode" / "command"
        command_mirror_dir.mkdir(parents=True, exist_ok=True)
        command_mirror = command_mirror_dir / f"{name}.md"
        _write_text_atomic(command_mirror, command_body)
        installed_recipes.append(
            {
                "name": name,
                "guide": str(guide_dest.resolve()),
                "command": str(command_dest.resolve()),
                "command_mirror": str(command_mirror.resolve()),
            }
        )
    resultado_command, resultado_mirror = _install_resultados_command(
        base,
        target,
    )
    return guides, installed_recipes, (resultado_command, resultado_mirror)


def _validate_register_target(
    target_dir: str | Path,
    *,
    root: Path | None,
    create: bool,
    dry_run: bool,
) -> tuple[Path, Path]:
    base = Path(root) if root is not None else workspace_root()
    if not str(target_dir or "").strip():
        raise SetupError("invalid_target_dir")
    target = Path(target_dir).expanduser().resolve()
    if _is_global(target):
        raise SetupError("global_config_forbidden")
    if target.exists() and not target.is_dir():
        raise SetupError(f"target is not a directory: {target}")
    if not target.exists() and not create and not dry_run:
        raise SetupError(f"target directory does not exist: {target}")
    return base, target


def _dry_run_mcp_summary(
    base: Path,
    target: Path,
    config_path: Path,
    *,
    available: Sequence[Mapping[str, Any]],
    project_dirs: Mapping[str, Path],
    expected_names: Sequence[str],
    resolved_profile: str,
    recipe_entries: Sequence[Mapping[str, str]],
    lite: bool,
) -> dict[str, Any]:
    return {
        "ok": True,
        "dry_run": True,
        "target_dir": str(target),
        "opencode_json": str(config_path.resolve()),
        "backup": None,
        "mcps": expected_names,
        "profile": resolved_profile,
        "command_entries": _plan_mcp_entries(
            base,
            available,
            project_dirs,
            lite=lite,
        ),
        "agents_md": None,
        "guides": [],
        "recipes": recipe_entries,
        "resultados_command": str(
            (target / ".opencode" / "commands" / "resultados.md").resolve()
        ),
        "resultados_command_mirror": str(
            (target / ".opencode" / "command" / "resultados.md").resolve()
        ),
        "warnings": [] if available else ["no_mcp_present"],
    }


def _ensure_agents_guide(
    target: Path,
    available: Sequence[Mapping[str, Any]],
    installed_recipes: Sequence[Mapping[str, Any]],
    *,
    version: str = "",
) -> str | None:
    agents_path = target / "AGENTS.md"
    agents_created: str | None = None
    if available and not agents_path.exists():
        _write_text_atomic(
            agents_path,
            _combined_agents(
                available,
                installed_recipes,
                version=version,
            ),
        )
        agents_created = str(agents_path.resolve())
    return agents_created


def _registered_mcp_summary(
    target: Path,
    config_path: Path,
    *,
    backup: str | None,
    expected_names: Sequence[str],
    resolved_profile: str,
    agents_created: str | None,
    guides: Sequence[str],
    installed_recipes: Sequence[Mapping[str, Any]],
    resultado_paths: tuple[Path, Path],
    available: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    return {
        "ok": True,
        "dry_run": False,
        "target_dir": str(target),
        "opencode_json": str(config_path.resolve()),
        "backup": backup,
        "mcps": expected_names,
        "profile": resolved_profile,
        "agents_md": agents_created,
        "guides": guides,
        "recipes": installed_recipes,
        "resultados_command": str(resultado_paths[0]),
        "resultados_command_mirror": str(resultado_paths[1]),
        "warnings": [] if available else ["no_mcp_present"],
    }


def register_mcps(
    target_dir: str | Path,
    *,
    root: Path | None = None,
    create: bool = False,
    mcp_names: Sequence[str] | None = None,
    profile: str | None = None,
    lite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    base, target = _validate_register_target(
        target_dir, root=root, create=create, dry_run=dry_run
    )
    version = workspace_version(base)
    registry = load_registry(base)
    available, project_dirs, expected_names, resolved_profile = (
        _select_and_validate_mcps(
            base, registry, mcp_names=mcp_names, profile=profile
        )
    )
    if not target.exists() and not dry_run:
        target.mkdir(parents=True, exist_ok=True)
    recipe_entries = _collect_recipe_entries(base, registry)
    config_path = target / "opencode.json"
    if dry_run:
        return _dry_run_mcp_summary(
            base,
            target,
            config_path,
            available=available,
            project_dirs=project_dirs,
            expected_names=expected_names,
            resolved_profile=resolved_profile,
            recipe_entries=recipe_entries,
            lite=lite,
        )
    backup = _write_opencode_mcps(
        target, base, registry, available, project_dirs, lite=lite
    )
    guides, installed_recipes, resultado_paths = _install_guides_and_recipes(
        target, base, available, project_dirs, recipe_entries
    )
    agents_created = _ensure_agents_guide(
        target,
        available,
        installed_recipes,
        version=version,
    )
    return _registered_mcp_summary(
        target,
        config_path,
        backup=backup,
        expected_names=expected_names,
        resolved_profile=resolved_profile,
        agents_created=agents_created,
        guides=guides,
        installed_recipes=installed_recipes,
        resultado_paths=resultado_paths,
        available=available,
    )


def create_quick_test(
    root: Path | None = None,
    *,
    lite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    version = workspace_version(base)
    target = base / "TesteRapido"
    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "quick_test_dir": str(target.resolve()),
            "readme": str((target / "LEIA-ME.txt").resolve()),
            "vault_seed_dir": str((target / "vault_seed").resolve()),
        }
    summary = register_mcps(
        target,
        root=base,
        create=True,
        profile="all",
        lite=lite,
    )
    vault_seed = target / "vault_seed"
    vault_seed.mkdir(parents=True, exist_ok=True)
    seed_readme = vault_seed / "LEIA-ME.txt"
    if not seed_readme.exists():
        _write_text_atomic(
            seed_readme,
            "\n".join(
                [
                    f"vault_seed do VideoFlow {version}",
                    "",
                    "Coloque aqui assets locais (vídeos, fotos, SFX, músicas)",
                    "para ingerir no vf-vault durante o teste/showcase.",
                    "",
                ]
            ),
        )
    readme = target / "LEIA-ME.txt"
    if not readme.exists():
        _write_text_atomic(
            readme,
            "\n".join(
                [
                    f"TesteRapido do VideoFlow {version}",
                    "",
                    "Abra o OpenCode nesta pasta para testar os MCPs.",
                    "Config local: opencode.json | Guias: MCP_GUIDES/",
                    "",
                    "Coloque um vídeo (.mp4/.mkv/.mov) na raiz desta pasta e",
                    "digite /teste-completo (ou rode `videoflow.bat "
                    "test-quick`).",
                    "Comando instalado: .opencode/commands/teste-completo.md",
                    "Também disponível: /testar-vf-decup "
                    "(.opencode/commands/testar-vf-decup.md)",
                    "Espelho compatível: .opencode/command/*.md",
                    "Seed local do Vault: vault_seed/",
                    "",
                    "Showcase dual (vf-cut + vf-decup):",
                    "  videoflow.bat test-showcase --synthetic",
                    "  saidas: showcase_out/vf_cut/<stem>_vf_cut_final.kdenlive,",
                    "          showcase_out/vf_decup/<stem>_vf_decup_final.kdenlive,",
                    "          showcase_out/decup_comparison.html",
                    "Planejamento editorial: vf-planner (edit_plan.json).",
                    "",
                    "Também disponível: `vf-studio` (orquestrador unificado).",
                    "Receitas: /decupar, /youtube, /shorts.",
                    "",
                ]
            ),
        )
    summary["quick_test_dir"] = str(target.resolve())
    summary["readme"] = str(readme.resolve())
    summary["vault_seed_dir"] = str(vault_seed.resolve())
    summary["vault_seed_readme"] = str(seed_readme.resolve())
    return summary


def install_all(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    quick_test: bool = True,
    lite: bool = False,
    dry_run: bool = False,
    force: bool = False,
    skip_health: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    synced = sync_packages(
        base, runner=runner, lite=lite, dry_run=dry_run, force=force
    )
    browser_command = install_chromium(
        base,
        runner=runner,
        force=force,
        dry_run=dry_run,
    )
    checked = (
        []
        if skip_health
        else health_packages(
            base,
            runner=runner,
            lite=lite,
            dry_run=dry_run,
            strict=not lite,
        )
    )
    summary: dict[str, Any] = {
        "ok": True,
        "dry_run": dry_run,
        "lite": lite,
        "root": str(base),
        "synced": synced,
        "browser_install": browser_command,
        "health": checked,
    }
    if skip_health:
        summary["health_skipped"] = True
    if quick_test:
        summary["quick_test"] = create_quick_test(
            base,
            lite=lite,
            dry_run=dry_run,
        )
    return summary


def prepare_folder(
    target_dir: str | Path,
    *,
    root: Path | None = None,
    create: bool = False,
    sync: bool = True,
    runner: Runner | None = None,
    mcp_names: Sequence[str] | None = None,
    profile: str | None = None,
    lite: bool = False,
    dry_run: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    if not str(target_dir or "").strip():
        raise SetupError("invalid_target_dir")
    target = Path(target_dir).expanduser().resolve()
    if _is_global(target):
        raise SetupError("global_config_forbidden")
    synced = (
        sync_packages(
            base,
            runner=runner,
            lite=lite,
            dry_run=dry_run,
            force=force,
        )
        if sync
        else []
    )
    summary = register_mcps(
        target,
        root=base,
        create=create,
        mcp_names=mcp_names,
        profile=profile,
        lite=lite,
        dry_run=dry_run,
    )
    summary["synced"] = synced
    return summary


def _health_dry_run_packages(
    base: Path,
    registry: Mapping[str, Any],
    missing: list[str],
) -> list[str]:
    package_names: list[str] = []
    for package in registry.get("packages", []):
        if not isinstance(package, Mapping):
            continue
        name = str(package.get("name") or "")
        package_names.append(name)
        try:
            project = _resolve_package_dir(base, str(package["path"]))
        except SetupError as exc:
            missing.append(str(exc))
            continue
        if not (project / "pyproject.toml").is_file():
            missing.append(f"missing_pyproject:{name}")
    return package_names


def _health_dry_run_mcps(
    base: Path,
    registry: Mapping[str, Any],
    missing: list[str],
) -> list[str]:
    mcp_names: list[str] = []
    for mcp in registry.get("mcps", []):
        if not isinstance(mcp, Mapping):
            continue
        name = str(mcp.get("name") or "")
        mcp_names.append(name)
        try:
            project = _resolve_package_dir(base, str(mcp["project"]))
        except SetupError as exc:
            missing.append(str(exc))
            continue
        guide = _guide_source_path(base, mcp, project)
        if not guide.is_file():
            missing.append(f"missing_guide:{name}")
    return mcp_names


def _health_dry_run_recipes_profiles(
    base: Path,
    registry: Mapping[str, Any],
    mcp_names: Sequence[str],
    missing: list[str],
) -> tuple[list[str], dict[str, Any]]:
    recipe_names: list[str] = []
    for recipe in registry.get("recipes") or []:
        if not isinstance(recipe, Mapping):
            continue
        source_rel = str(recipe.get("source") or "")
        recipe_names.append(str(recipe.get("name") or ""))
        if not source_rel or not (base / source_rel).is_file():
            missing.append(f"missing_recipe:{source_rel}")
    profiles = registry.get("profiles") or {}
    for profile_name in _ALLOWED_PROFILES:
        if profile_name not in profiles:
            missing.append(f"missing_profile:{profile_name}")
    for profile_name, names in profiles.items():
        if not isinstance(names, list):
            missing.append(f"invalid_profile:{profile_name}")
            continue
        for name in names:
            if str(name) not in mcp_names:
                missing.append(f"profile_unknown_mcp:{profile_name}:{name}")
    return recipe_names, profiles


def health_dry_run(
    root: Path | None = None,
    *,
    lite: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    registry = load_registry(base)
    missing: list[str] = []
    package_names = _health_dry_run_packages(base, registry, missing)
    mcp_names = _health_dry_run_mcps(base, registry, missing)
    recipe_names, profiles = _health_dry_run_recipes_profiles(
        base, registry, mcp_names, missing
    )
    try:
        commands = health_packages(
            base,
            runner=None,
            lite=lite,
            dry_run=True,
            strict=False,
        )
    except SetupError as exc:
        missing.append(str(exc))
        commands = []
    return {
        "ok": not missing,
        "dry_run": True,
        "root": str(base),
        "schema_version": registry.get("schema_version"),
        "packages": package_names,
        "mcps": mcp_names,
        "profiles": sorted(profiles.keys()),
        "recipes": recipe_names,
        "commands": commands,
        "missing": missing,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-studio-setup")
    subparsers = parser.add_subparsers(dest="command", required=True)

    install_parser = subparsers.add_parser("install")
    install_parser.add_argument("--no-quick-test", action="store_true")
    install_parser.add_argument("--dry-run", action="store_true")
    install_parser.add_argument("--lite", action="store_true")
    install_parser.add_argument("--force", action="store_true")
    install_parser.add_argument("--skip-health", action="store_true")

    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("target_dir")
    prepare_parser.add_argument("--create", action="store_true")
    prepare_parser.add_argument("--no-sync", action="store_true")
    prepare_parser.add_argument("--profile", default="all")
    prepare_parser.add_argument("--dry-run", action="store_true")
    prepare_parser.add_argument("--lite", action="store_true")
    prepare_parser.add_argument("--force", action="store_true")

    quick_parser = subparsers.add_parser("quick-test")
    quick_parser.add_argument("--dry-run", action="store_true")
    quick_parser.add_argument("--lite", action="store_true")

    sync_parser = subparsers.add_parser("sync")
    sync_parser.add_argument("--lite", action="store_true")
    sync_parser.add_argument("--force", action="store_true")
    sync_parser.add_argument("--dry-run", action="store_true")

    chromium_parser = subparsers.add_parser("ensure-chromium")
    chromium_parser.add_argument("--force", action="store_true")
    chromium_parser.add_argument("--dry-run", action="store_true")

    health_parser = subparsers.add_parser("health")
    health_parser.add_argument("--dry-run", action="store_true")
    health_parser.add_argument("--lite", action="store_true")
    health_parser.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "install":
            summary = install_all(
                quick_test=not args.no_quick_test,
                lite=bool(args.lite),
                dry_run=bool(args.dry_run),
                force=bool(args.force),
                skip_health=bool(args.skip_health),
            )
            rc = 0 if summary.get("ok") else 1
        elif args.command == "prepare":
            summary = prepare_folder(
                args.target_dir,
                create=bool(args.create),
                sync=not args.no_sync,
                profile=args.profile,
                lite=bool(args.lite),
                dry_run=bool(args.dry_run),
                force=bool(args.force),
            )
            rc = 0 if summary.get("ok") else 1
        elif args.command == "quick-test":
            summary = create_quick_test(
                lite=bool(args.lite),
                dry_run=bool(args.dry_run),
            )
            rc = 0 if summary.get("ok") else 1
        elif args.command == "sync":
            summary = {
                "ok": True,
                **sync_workspace(
                    lite=bool(args.lite),
                    force=bool(args.force),
                    dry_run=bool(args.dry_run),
                ),
            }
            rc = 0
        elif args.command == "ensure-chromium":
            command = install_chromium(
                force=bool(args.force),
                dry_run=bool(args.dry_run),
            )
            summary = {
                "ok": True,
                "dry_run": bool(args.dry_run),
                "command": command,
                "skipped": not command,
            }
            rc = 0
        else:
            if args.dry_run:
                summary = health_dry_run(lite=bool(args.lite))
            else:
                base = workspace_root()
                commands = health_packages(
                    base,
                    runner=None,
                    lite=bool(args.lite),
                    dry_run=False,
                    strict=True,
                )
                summary = {
                    "ok": True,
                    "dry_run": False,
                    "root": str(base),
                    "commands": commands,
                }
            rc = 0 if summary.get("ok") else 1
    except Exception as exc:  # noqa: BLE001 - CLI reports structured failure
        code = str(exc) if isinstance(exc, SetupError) else type(exc).__name__
        payload = {
            "ok": False,
            "error_code": code,
            "error": f"{type(exc).__name__}: {exc}",
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
