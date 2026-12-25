"""Unified VideoFlow 1.0.13 setup, registry and local OpenCode preparer.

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
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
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


def _find_package(registry: Mapping[str, Any], name: str) -> dict[str, Any] | None:
    for package in registry.get("packages", []):
        if isinstance(package, Mapping) and package.get("name") == name:
            return dict(package)
    return None


def sync_packages(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    lite: bool = False,
    dry_run: bool = False,
) -> list[list[str]]:
    base = Path(root) if root is not None else workspace_root()
    registry = load_registry(base)
    uv = _uv()
    commands: list[list[str]] = []
    for package in registry.get("packages", []):
        if not isinstance(package, Mapping):
            continue
        project = _resolve_package_dir(base, str(package["path"]))
        extras = _effective_extras(package.get("extras", []), lite=lite)
        command = [
            uv,
            "sync",
            "--project",
            str(project),
            *_extras_args(extras),
        ]
        commands.append(command)
        if not dry_run:
            _runner(runner)(command, check=True)
    return commands


def health_packages(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    lite: bool = False,
    dry_run: bool = False,
    strict: bool = True,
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
        if dry_run:
            continue
        try:
            _runner(runner)(command, check=True)
        except Exception:  # noqa: BLE001 - strict/lite mode decide below
            if strict:
                raise
    return commands


def playwright_command(root: Path | None = None) -> list[str]:
    base = Path(root) if root is not None else workspace_root()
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


def install_chromium(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    dry_run: bool = False,
) -> list[str]:
    command = playwright_command(root)
    if not dry_run:
        _runner(runner)(command, check=True)
    return command


def _global_config_dirs() -> list[Path]:
    roots: list[Path] = [(Path.home() / ".config" / "opencode").resolve()]
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    if xdg:
        roots.append((Path(xdg).expanduser() / "opencode").resolve())
    appdata = os.environ.get("APPDATA", "").strip()
    if appdata:
        roots.append((Path(appdata).expanduser() / "opencode").resolve())
    deduped: list[Path] = []
    for root in roots:
        if root not in deduped:
            deduped.append(root)
    return deduped


def _is_global(target: Path) -> bool:
    resolved = Path(target).expanduser().resolve()
    for global_dir in _global_config_dirs():
        if resolved == global_dir or global_dir in resolved.parents:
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


def _write_config(path: Path, payload: dict[str, Any]) -> None:
    target = Path(path)
    had_bom = False
    try:
        had_bom = target.is_file() and target.read_bytes()[:3] == b"\xef\xbb\xbf"
    except OSError:
        had_bom = False
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8-sig" if had_bom else "utf-8",
        )
        delays = (0.02, 0.05, 0.10, 0.20, 0.40)
        for attempt in range(len(delays) + 1):
            try:
                os.replace(temporary, target)
                break
            except PermissionError:
                if attempt >= len(delays):
                    raise
                time.sleep(delays[attempt])
    finally:
        temporary.unlink(missing_ok=True)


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
) -> str:
    lines = [
        "# VideoFlow 1.0.13 — MCPs locais",
        "",
        "Esta pasta reúne os MCPs do workspace VideoFlow 1.0.13:",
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
    destination.write_text(body, encoding="utf-8")
    mirror_dir = target / ".opencode" / "command"
    mirror_dir.mkdir(parents=True, exist_ok=True)
    mirror = mirror_dir / "resultados.md"
    mirror.write_text(body, encoding="utf-8")
    return destination.resolve(), mirror.resolve()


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
    base = Path(root) if root is not None else workspace_root()
    target = Path(target_dir).expanduser().resolve()
    if _is_global(target):
        raise SetupError("global_config_forbidden")
    if target.exists() and not target.is_dir():
        raise SetupError(f"target is not a directory: {target}")
    if not target.exists() and not create and not dry_run:
        raise SetupError(f"target directory does not exist: {target}")

    registry = load_registry(base)
    resolved_profile = profile or "all"
    mcps_raw = [dict(item) for item in registry.get("mcps", []) if isinstance(item, Mapping)]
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

    if not target.exists() and not dry_run:
        target.mkdir(parents=True, exist_ok=True)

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

    config_path = target / "opencode.json"
    plan_entries: dict[str, Any] = {}
    if dry_run:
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
        return {
            "ok": True,
            "dry_run": True,
            "target_dir": str(target),
            "opencode_json": str(config_path.resolve()),
            "backup": None,
            "mcps": expected_names,
            "profile": resolved_profile,
            "command_entries": plan_entries,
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

    backup_path = target / "opencode.json.bak"
    backup: str | None = None
    if config_path.is_file():
        payload = _read_config(config_path)
        shutil.copy2(config_path, backup_path)
        backup = str(backup_path.resolve())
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
    _write_config(config_path, payload)
    written = _read_config(config_path)
    written_mcp = written.get("mcp")
    if not isinstance(written_mcp, dict) or any(
        name not in written_mcp for name in expected_names
    ):
        raise SetupError("missing_registered_mcp")

    guides_dir = target / "MCP_GUIDES"
    guides: list[str] = []
    for mcp in available:
        name = str(mcp["name"])
        guide = _guide_source_path(base, mcp, project_dirs[name])
        guides_dir.mkdir(parents=True, exist_ok=True)
        destination = guides_dir / f"{name}-AGENTS.md"
        shutil.copyfile(guide, destination)
        guides.append(str(destination.resolve()))

    installed_recipes: list[dict[str, Any]] = []
    for recipe in recipe_entries:
        name = recipe["name"]
        source = Path(recipe["source"])
        guides_dir.mkdir(parents=True, exist_ok=True)
        guide_dest = guides_dir / f"{name}.md"
        shutil.copyfile(source, guide_dest)
        commands_dir = target / ".opencode" / "commands"
        commands_dir.mkdir(parents=True, exist_ok=True)
        command_dest = commands_dir / f"{name}.md"
        body = source.read_text(encoding="utf-8")
        command_body = (
            f"---\ndescription: {recipe['description']}\n---\n\n{body}"
        )
        command_dest.write_text(command_body, encoding="utf-8")
        command_mirror_dir = target / ".opencode" / "command"
        command_mirror_dir.mkdir(parents=True, exist_ok=True)
        command_mirror = command_mirror_dir / f"{name}.md"
        command_mirror.write_text(command_body, encoding="utf-8")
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

    agents_path = target / "AGENTS.md"
    agents_created: str | None = None
    if available and not agents_path.exists():
        agents_path.write_text(
            _combined_agents(available, installed_recipes),
            encoding="utf-8",
        )
        agents_created = str(agents_path.resolve())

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
        "resultados_command": str(resultado_command),
        "resultados_command_mirror": str(resultado_mirror),
        "warnings": [] if available else ["no_mcp_present"],
    }


def create_quick_test(
    root: Path | None = None,
    *,
    lite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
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
        seed_readme.write_text(
            "\n".join(
                [
                    "vault_seed do VideoFlow 1.0.13",
                    "",
                    "Coloque aqui assets locais (vídeos, fotos, SFX, músicas)",
                    "para ingerir no vf-vault durante o teste/showcase.",
                    "",
                ]
            ),
            encoding="utf-8",
        )
    readme = target / "LEIA-ME.txt"
    if not readme.exists():
        readme.write_text(
            "\n".join(
                [
                    "TesteRapido do VideoFlow 1.0.13",
                    "",
                    "Abra o OpenCode nesta pasta para testar os MCPs.",
                    "Config local: opencode.json | Guias: MCP_GUIDES/",
                    "",
                    "Coloque um vídeo (.mp4/.mkv/.mov) na raiz desta pasta e",
                    "digite /teste-completo (ou rode `videoflow.bat "
                    "test-quick`).",
                    "Comando instalado: .opencode/commands/teste-completo.md",
                    "Também disponível: /testar-vf-decupp "
                    "(.opencode/commands/testar-vf-decupp.md)",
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
            encoding="utf-8",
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
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    synced = sync_packages(base, runner=runner, lite=lite, dry_run=dry_run)
    browser_command = playwright_command(base)
    if not dry_run:
        install_chromium(base, runner=runner, dry_run=False)
    checked = health_packages(
        base,
        runner=runner,
        lite=lite,
        dry_run=dry_run,
        strict=not lite,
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
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    target = Path(target_dir).expanduser().resolve()
    if _is_global(target):
        raise SetupError("global_config_forbidden")
    synced = (
        sync_packages(base, runner=runner, lite=lite, dry_run=dry_run)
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


def health_dry_run(
    root: Path | None = None,
    *,
    lite: bool = False,
) -> dict[str, Any]:
    base = Path(root) if root is not None else workspace_root()
    registry = load_registry(base)
    missing: list[str] = []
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

    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("target_dir")
    prepare_parser.add_argument("--create", action="store_true")
    prepare_parser.add_argument("--no-sync", action="store_true")
    prepare_parser.add_argument("--profile", default="all")
    prepare_parser.add_argument("--dry-run", action="store_true")
    prepare_parser.add_argument("--lite", action="store_true")

    quick_parser = subparsers.add_parser("quick-test")
    quick_parser.add_argument("--dry-run", action="store_true")
    quick_parser.add_argument("--lite", action="store_true")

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
            )
            rc = 0 if summary.get("ok") else 1
        elif args.command == "quick-test":
            summary = create_quick_test(
                lite=bool(args.lite),
                dry_run=bool(args.dry_run),
            )
            rc = 0 if summary.get("ok") else 1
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
