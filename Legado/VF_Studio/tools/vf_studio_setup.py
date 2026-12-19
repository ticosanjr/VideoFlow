"""Shared package/MCP installer for the vf-studio Windows workspace."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

Runner = Callable[..., subprocess.CompletedProcess[str]]


class SetupError(RuntimeError):
    """Raised when the workspace install/registration cannot proceed."""


def workspace_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_registry(root: Path | None = None) -> dict[str, Any]:
    base = root or workspace_root()
    path = base / "mcp_registry.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SetupError(f"invalid registry: {exc}") from exc
    if not isinstance(payload, dict):
        raise SetupError("mcp_registry.json must contain an object")
    return payload


def _version_key(suffix: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in suffix.replace("-", ".").split("."):
        digits = "".join(character for character in chunk if character.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _resolve_package_dir(root: Path, declared_path: str) -> Path:
    """Resolve a registry package dir, accepting versioned folder names.

    Prefers the exact declared path (``vf-cut``); otherwise accepts the
    highest-version sibling ``vf-cut-*`` containing a ``pyproject.toml``
    (release bundles ship ``vf-cut-4.4.1``). Raises fail-closed.
    """
    base = Path(root)
    declared = str(declared_path)
    exact = base / declared
    if exact.is_dir():
        return exact
    candidates: list[tuple[tuple[int, ...], Path]] = []
    for candidate in base.glob(f"{declared}-*"):
        if not candidate.is_dir():
            continue
        if not (candidate / "pyproject.toml").is_file():
            continue
        suffix = candidate.name[len(declared) + 1 :]
        candidates.append((_version_key(suffix), candidate))
    if not candidates:
        raise SetupError(f"package_dir_missing: {declared}")
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _guide_source_path(
    root: Path,
    mcp: dict[str, Any],
    project_dir: Path,
) -> Path:
    declared = str(mcp["project"])
    guide = Path(str(mcp["guide"]))
    if guide.parts and guide.parts[0] == declared:
        return project_dir.joinpath(*guide.parts[1:])
    return Path(root) / guide


def _extras_args(extras: Sequence[str]) -> list[str]:
    result: list[str] = []
    for extra in extras:
        result.extend(["--extra", extra])
    return result


def _uv() -> str:
    found = shutil.which("uv")
    if found is None:
        raise SetupError("uv_not_found")
    return found


def _runner(
    runner: Runner | None,
) -> Runner:
    return runner or subprocess.run


def sync_packages(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
) -> list[list[str]]:
    base = root or workspace_root()
    registry = load_registry(base)
    uv = _uv()
    commands: list[list[str]] = []
    for package in registry.get("packages", []):
        project = _resolve_package_dir(base, str(package["path"]))
        command = [
            uv,
            "sync",
            "--project",
            str(project),
            *_extras_args(package.get("extras", [])),
        ]
        commands.append(command)
        _runner(runner)(command, check=True)
    return commands


def health_packages(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
) -> list[list[str]]:
    base = root or workspace_root()
    registry = load_registry(base)
    uv = _uv()
    commands: list[list[str]] = []
    for package in registry.get("packages", []):
        project = _resolve_package_dir(base, str(package["path"]))
        entry = package.get("health_entry")
        if not entry:
            continue
        command = [
            uv,
            "run",
            "--project",
            str(project),
            *_extras_args(package.get("extras", [])),
            str(entry),
            "health",
        ]
        commands.append(command)
        _runner(runner)(command, check=True)
    return commands


def _global_config_dirs() -> list[Path]:
    roots = [(Path.home() / ".config" / "opencode").resolve()]
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots.append((Path(appdata) / "opencode").resolve())
    return roots


def _is_global(target: Path) -> bool:
    return any(
        target == global_dir or global_dir in target.parents
        for global_dir in _global_config_dirs()
    )


def _read_config(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise SetupError(f"cannot read {path}: {exc}") from exc
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SetupError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SetupError(f"{path} must contain a JSON object")
    return payload


def _write_config(path: Path, payload: dict[str, Any]) -> None:
    had_bom = False
    try:
        had_bom = (
            path.is_file()
            and path.read_bytes()[:3] == b"\xef\xbb\xbf"
        )
    except OSError:
        had_bom = False
    temporary = path.with_name(
        f".{path.name}.{uuid4().hex}.tmp"
    )
    try:
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8-sig" if had_bom else "utf-8",
        )
        delays = (0.02, 0.05, 0.10, 0.20)
        for attempt in range(len(delays) + 1):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt >= len(delays):
                    raise
                time.sleep(delays[attempt])
    finally:
        temporary.unlink(missing_ok=True)


def _mcp_command(
    root: Path,
    mcp: dict[str, Any],
    *,
    project_dir: Path | None = None,
) -> list[str]:
    project = project_dir or _resolve_package_dir(
        root,
        str(mcp["project"]),
    )
    return [
        "uv",
        "run",
        "--project",
        str(project),
        *_extras_args(mcp.get("extras", [])),
        str(mcp["entry"]),
    ]


def _combined_agents(
    mcps: Sequence[dict[str, Any]],
    recipes: Sequence[dict[str, Any]] | None = None,
) -> str:
    lines = [
        "# VF Studio — MCPs locais",
        "",
        "Esta pasta reúne os MCPs do workspace vf-studio:",
        "",
    ]
    for mcp in mcps:
        lines.append(
            f"- `{mcp['name']}` — guia em "
            f"`MCP_GUIDES/{mcp['name']}-AGENTS.md`"
        )
    for recipe in recipes or []:
        name = str(recipe.get("name") or "")
        if not name:
            continue
        lines.append(
            f"- `{name}` — receita em `MCP_GUIDES/{name}.md`"
        )
        lines.append(
            "Para rodar o teste completo de todos os MCPs instalados "
            "sobre o vídeo da pasta raiz, execute "
            f"`/{name}` ou siga `MCP_GUIDES/{name}.md`."
        )
    lines.extend(
        [
            "",
            "Use os guias acima conforme a tarefa. O fluxo padrão do",
            "`vf-captions` é `2b` sem MP4; `vf-cut` exporta NLE/MP4",
            "conforme o guia. Nunca altere o opencode.json global.",
            "",
        ]
    )
    return "\n".join(lines)


def register_mcps(
    target_dir: str | Path,
    *,
    root: Path | None = None,
    create: bool = False,
    mcp_names: Sequence[str] | None = None,
    profile: str | None = None,
) -> dict[str, Any]:
    base = root or workspace_root()
    target = Path(target_dir).expanduser().resolve()
    if _is_global(target):
        raise SetupError("global_config_forbidden")
    if target.exists() and not target.is_dir():
        raise SetupError(f"target is not a directory: {target}")
    if not target.exists():
        if not create:
            raise SetupError(f"target directory does not exist: {target}")
        target.mkdir(parents=True, exist_ok=True)

    registry = load_registry(base)
    resolved_profile = profile or "all"
    if mcp_names is not None:
        selected_names: list[str] | None = list(mcp_names)
    elif profile is not None:
        profiles = registry.get("profiles") or {}
        if profile not in profiles:
            raise SetupError("unknown_profile")
        selected_names = [str(name) for name in profiles[profile]]
        if "vf-cut" in {
            str(mcp["name"]) for mcp in registry.get("mcps", [])
        } and "vf-cut" not in selected_names:
            raise SetupError("missing_registered_mcp")
    else:
        selected_names = None
    selected = [
        mcp
        for mcp in registry.get("mcps", [])
        if selected_names is None or mcp["name"] in selected_names
    ]
    if selected_names is not None and {
        str(mcp["name"]) for mcp in selected
    } != set(selected_names):
        raise SetupError("missing_registered_mcp")
    available: list[dict[str, Any]] = []
    project_dirs: dict[str, Path] = {}
    for mcp in selected:
        try:
            project_dir = _resolve_package_dir(
                base,
                str(mcp["project"]),
            )
        except SetupError:
            continue
        project_dirs[str(mcp["name"])] = project_dir
        available.append(mcp)
    expected_names = [str(mcp["name"]) for mcp in selected]
    if {mcp["name"] for mcp in available} != set(expected_names):
        raise SetupError("missing_registered_mcp")
    for mcp in available:
        guide_source = _guide_source_path(
            base,
            mcp,
            project_dirs[str(mcp["name"])],
        )
        if not guide_source.is_file():
            raise SetupError("missing_registered_mcp")
    config_path = target / "opencode.json"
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

    for mcp in available:
        existing = mcp_config.get(mcp["name"])
        entry: dict[str, Any] = (
            dict(existing) if isinstance(existing, dict) else {}
        )
        environment = entry.get("environment")
        if isinstance(environment, dict):
            environment = dict(environment)
        else:
            environment = {}
        environment["PYTHONUTF8"] = "1"
        environment["PYTHONIOENCODING"] = "utf-8"
        entry.update(
            {
                "type": "local",
                "command": _mcp_command(
                    base,
                    mcp,
                    project_dir=project_dirs[str(mcp["name"])],
                ),
                "enabled": True,
                "environment": environment,
            }
        )
        mcp_config[mcp["name"]] = entry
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
        guide = _guide_source_path(
            base,
            mcp,
            project_dirs[str(mcp["name"])],
        )
        guides_dir.mkdir(parents=True, exist_ok=True)
        destination = guides_dir / f"{mcp['name']}-AGENTS.md"
        shutil.copyfile(guide, destination)
        guides.append(str(destination.resolve()))
    for mcp in available:
        destination = guides_dir / f"{mcp['name']}-AGENTS.md"
        if not destination.is_file():
            raise SetupError("missing_registered_mcp")

    installed_recipes: list[dict[str, Any]] = []
    raw_recipes = registry.get("recipes") or []
    if isinstance(raw_recipes, list):
        for recipe in raw_recipes:
            if not isinstance(recipe, dict):
                continue
            name = str(recipe.get("name") or "").strip()
            source_rel = str(recipe.get("source") or "").strip()
            description = str(recipe.get("description") or "")
            if not name or not source_rel:
                continue
            source = base / source_rel
            if not source.is_file():
                continue
            guides_dir.mkdir(parents=True, exist_ok=True)
            guide_dest = guides_dir / f"{name}.md"
            shutil.copyfile(source, guide_dest)
            commands_dir = target / ".opencode" / "commands"
            commands_dir.mkdir(parents=True, exist_ok=True)
            command_dest = commands_dir / f"{name}.md"
            body = source.read_text(encoding="utf-8")
            command_dest.write_text(
                f"---\ndescription: {description}\n---\n\n{body}",
                encoding="utf-8",
            )
            installed_recipes.append(
                {
                    "name": name,
                    "guide": str(guide_dest.resolve()),
                    "command": str(command_dest.resolve()),
                }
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
        "target_dir": str(target),
        "opencode_json": str(config_path.resolve()),
        "backup": backup,
        "mcps": [mcp["name"] for mcp in available],
        "profile": resolved_profile,
        "agents_md": agents_created,
        "guides": guides,
        "recipes": installed_recipes,
        "warnings": (
            []
            if available
            else ["no_mcp_present"]
        ),
    }


def create_quick_test(
    root: Path | None = None,
) -> dict[str, Any]:
    base = root or workspace_root()
    target = base / "TesteRapido"
    summary = register_mcps(target, root=base, create=True)
    readme = target / "LEIA-ME.txt"
    if not readme.exists():
        readme.write_text(
            "\n".join(
                [
                    "TesteRapido do vf-studio",
                    "",
                    "Abra o OpenCode nesta pasta para testar todos os MCPs.",
                    "Guias: MCP_GUIDES/",
                    "Config: opencode.json",
                    "",
                    "Teste completo de todos os MCPs: coloque um vídeo",
                    "(.mp4/.mkv/.mov) na raiz desta pasta e digite",
                    "/teste-completo (ou peça \"faça um teste completo",
                    "usando o vídeo na pasta raiz\").",
                    "Guia: MCP_GUIDES/teste-completo.md",
                    "Comando: .opencode/commands/teste-completo.md",
                    "",
                    "Receitas: /decupar, /youtube, /shorts (guias em",
                    "MCP_GUIDES/ e comandos em .opencode/commands/).",
                    "Perfis de MCP: all (padrao), youtube, shorts, minimal",
                    "(preparar_pasta_vf_studio.bat --profile <nome>).",
                    "",
                ]
            ),
            encoding="utf-8",
        )
    summary["quick_test_dir"] = str(target.resolve())
    summary["readme"] = str(readme.resolve())
    return summary


def install_all(
    root: Path | None = None,
    *,
    runner: Runner | None = None,
    quick_test: bool = True,
) -> dict[str, Any]:
    base = root or workspace_root()
    synced = sync_packages(base, runner=runner)
    checked = health_packages(base, runner=runner)
    summary: dict[str, Any] = {
        "ok": True,
        "root": str(base),
        "synced": synced,
        "health": checked,
    }
    if quick_test:
        summary["quick_test"] = create_quick_test(base)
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
) -> dict[str, Any]:
    base = root or workspace_root()
    synced = sync_packages(base, runner=runner) if sync else []
    summary = register_mcps(
        target_dir,
        root=base,
        create=create,
        mcp_names=mcp_names,
        profile=profile,
    )
    summary["synced"] = synced
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vf-studio-setup")
    subparsers = parser.add_subparsers(dest="command", required=True)

    install_parser = subparsers.add_parser("install")
    install_parser.add_argument(
        "--no-quick-test",
        action="store_true",
    )

    prepare_parser = subparsers.add_parser("prepare")
    prepare_parser.add_argument("target_dir")
    prepare_parser.add_argument("--create", action="store_true")
    prepare_parser.add_argument("--no-sync", action="store_true")
    prepare_parser.add_argument("--profile", default="all")

    subparsers.add_parser("quick-test")

    args = parser.parse_args(argv)
    try:
        if args.command == "install":
            summary = install_all(
                quick_test=not args.no_quick_test,
            )
        elif args.command == "prepare":
            summary = prepare_folder(
                args.target_dir,
                create=args.create,
                sync=not args.no_sync,
                profile=args.profile,
            )
        else:
            summary = create_quick_test()
    except Exception as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": f"{type(exc).__name__}: {exc}",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
