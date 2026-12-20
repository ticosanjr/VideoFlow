"""Empacota o bundle Windows de release do VideoFlow Studio."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
import uuid
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

Runner = Callable[..., subprocess.CompletedProcess[str]]

REQUIRED_FILES: tuple[str, ...] = (
    "instalar_videoflow.bat",
    "preparar_pasta_videoflow.bat",
    "videoflow.bat",
    "mcp_registry.json",
    "pyproject.toml",
    "README.md",
    "ARCHITECTURE.md",
    "AGENTS.md",
    "tools/vf_studio_setup.py",
    "scripts/pack_repomix.py",
    "scripts/build_release.py",
    "repomix.config.json",
    "repomix.src.config.json",
    "repomix.src-core-decup.config.json",
    "repomix.src-media-vault.config.json",
    "packages/vf-planner/pyproject.toml",
    "packages/vf-planner/AGENTS.md",
    "packages/vf-planner/README.md",
    "packages/vf-planner/src/vf_planner/__init__.py",
    "packages/vf-vault/AGENTS.md",
    "docs/MIDIA_APROVADA.md",
    "recipes/testar_vf_decup.md",
)

REQUIRED_DIRS: tuple[str, ...] = (
    "packages",
    "tools",
    "scripts",
    "recipes",
    "channels",
    "themes",
    "docs",
)

_SKIP_PARTS = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        ".pytest_cache",
        ".ruff_cache",
        ".mypy_cache",
        "Legado",
        "releases",
        "TesteRapido",
        "data",
        "_dados",
        "_vf_cache",
        "htmlcov",
        "build",
        "dist",
        ".idea",
        ".vscode",
    }
)

_SKIP_NAMES = frozenset(
    {
        "repomix-legado.md",
        ".env",
        "run_summary.json",
        "run_metrics.json",
        "studio_batch_report.json",
        "studio_short_report.json",
    }
)

_ZIP_DATE_TIME = (2024, 1, 1, 0, 0, 0)
_VERSION_BANNER_RE = re.compile(r"VideoFlow\s+([0-9]+\.[0-9]+\.[0-9]+)")


class ReleaseError(RuntimeError):
    """Erro fail-closed na validação ou empacotamento do release."""


def _write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_version(root: Path = ROOT) -> str:
    pyproject = Path(root) / "pyproject.toml"
    try:
        payload = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ReleaseError(f"pyproject_not_found: {pyproject}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ReleaseError(f"pyproject_invalid: {exc}") from exc
    version = str(payload.get("project", {}).get("version", "")).strip()
    if not version:
        raise ReleaseError("project_version_missing")
    return version


def _is_excluded(relative_path: Path) -> bool:
    parts = relative_path.parts
    if not parts:
        return True
    name = parts[-1]
    if name in _SKIP_NAMES:
        return True
    if name.startswith(".env.") and name != ".env.example":
        return True
    if name.startswith("PLANO_") and name.lower().endswith(".md"):
        return True
    if name.endswith((".pyc", ".pyo", ".tmp")):
        return True
    for part in parts:
        if part in _SKIP_PARTS:
            return True
        if part.endswith(".egg-info"):
            return True
    return False


def collect_release_files(root: Path = ROOT) -> list[Path]:
    base = Path(root).expanduser().resolve()
    selected: list[Path] = []
    for raw_dir, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(
            name
            for name in dirnames
            if name not in _SKIP_PARTS and not name.endswith(".egg-info")
        )
        directory = Path(raw_dir)
        for filename in sorted(filenames):
            path = directory / filename
            if path.is_symlink() or not path.is_file():
                continue
            relative = path.relative_to(base)
            if _is_excluded(relative):
                continue
            selected.append(relative)
    return sorted(selected)


def _normalize_crlf(data: bytes) -> bytes:
    normalized = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return normalized.replace(b"\n", b"\r\n")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _assert_required_entries(entries: set[str]) -> None:
    missing: list[str] = []
    for mandatory in REQUIRED_FILES:
        if mandatory not in entries:
            missing.append(mandatory)
    for directory in REQUIRED_DIRS:
        prefix = f"{directory}/"
        if not any(name.startswith(prefix) for name in entries):
            missing.append(f"{prefix}*")
    if missing:
        raise ReleaseError(
            "release_missing_required_entries: " + ", ".join(sorted(missing))
        )


def _validate_bat_entry(name: str, data: bytes) -> None:
    if b"\r\n" not in data:
        raise ReleaseError(f"release_bat_not_crlf: {name}")
    if b"\n" in data.replace(b"\r\n", b""):
        raise ReleaseError(f"release_bat_bare_lf: {name}")


def verify_bundle(zip_path: Path, root: Path = ROOT) -> dict[str, Any]:
    """Valida allowlist/denylist, CRLF dos .bat e presença mínima do ZIP."""
    base = Path(root).expanduser().resolve()
    target = Path(zip_path).expanduser().resolve()
    if not target.is_file():
        raise ReleaseError(f"zip_not_found: {target}")
    entries: list[str] = []
    try:
        with zipfile.ZipFile(target, "r") as archive:
            for info in archive.infolist():
                name = info.filename
                if info.is_dir():
                    continue
                entries.append(name)
                normalized = name.replace("\\", "/")
                parts = tuple(part for part in normalized.split("/") if part)
                if "Legado" in parts:
                    raise ReleaseError(f"release_included_legado: {name}")
                if any(part in _SKIP_PARTS - {"Legado"} for part in parts):
                    raise ReleaseError(f"release_included_forbidden_dir: {name}")
                if any(
                    part == ".env"
                    or (
                        part.startswith(".env.")
                        and part != ".env.example"
                    )
                    for part in parts
                ):
                    raise ReleaseError(f"release_included_env: {name}")
                if normalized.startswith(
                    "packages/vf-vault/src/vf_vault/render/templates/"
                ):
                    raise ReleaseError(
                        f"release_included_vault_templates: {name}"
                    )
                if normalized == (
                    "packages/vf-vault/src/vf_vault/pipeline/export.py"
                ) or normalized.lower().endswith(".fcpxml"):
                    raise ReleaseError(
                        f"release_included_fcpxml: {name}"
                    )
                if normalized.startswith("TesteRapido/output/"):
                    raise ReleaseError(f"release_included_test_output: {name}")
                if normalized.startswith("releases/"):
                    raise ReleaseError(f"release_included_release_artifact: {name}")
                if normalized.lower().endswith(".bat"):
                    _validate_bat_entry(normalized, archive.read(info))
    except zipfile.BadZipFile as exc:
        raise ReleaseError(f"invalid_zip: {exc}") from exc
    entry_set = set(entries)
    _assert_required_entries(entry_set)
    return {
        "ok": True,
        "zip_path": str(target),
        "root": str(base),
        "entries": len(entries),
        "sha256": _sha256_file(target),
        "size_bytes": target.stat().st_size,
    }


def _validate_repository_versions(root: Path) -> str:
    """Fail closed when pyproject, registry and launcher versions diverge."""
    base = Path(root)
    version = read_version(base)
    registry_path = base / "mcp_registry.json"
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ReleaseError(
            f"workspace_invalid_mcp_registry: {registry_path}: {exc}"
        ) from exc
    if not isinstance(registry, dict):
        raise ReleaseError("workspace_invalid_mcp_registry: root_not_object")
    registry_version = str(registry.get("workspace_version") or "").strip()
    if registry_version != version:
        raise ReleaseError(
            "workspace_version_mismatch: mcp_registry.json="
            f"{registry_version or '<missing>'} pyproject.toml={version}"
        )
    launcher_path = base / "videoflow.bat"
    try:
        launcher = launcher_path.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ReleaseError(
            f"workspace_version_mismatch: videoflow.bat unreadable: {exc}"
        ) from exc
    banners = set(_VERSION_BANNER_RE.findall(launcher))
    if version not in launcher or (banners and banners != {version}):
        raise ReleaseError(
            "workspace_version_mismatch: videoflow.bat="
            f"{sorted(banners) if banners else '<missing>'} "
            f"pyproject.toml={version}"
        )
    return version


def _repository_checks(root: Path) -> list[str]:
    missing = [
        item
        for item in REQUIRED_FILES
        if not (Path(root) / item).is_file()
    ]
    for directory in REQUIRED_DIRS:
        if not (Path(root) / directory).is_dir():
            missing.append(f"{directory}/")
    if missing:
        raise ReleaseError(
            "workspace_missing_required_entries: " + ", ".join(sorted(missing))
        )
    _validate_repository_versions(Path(root))
    forbidden_templates = (
        Path(root)
        / "packages"
        / "vf-vault"
        / "src"
        / "vf_vault"
        / "render"
        / "templates"
    )
    if forbidden_templates.exists() and any(
        path.is_file() for path in forbidden_templates.rglob("*")
    ):
        raise ReleaseError(
            "workspace_forbidden_vault_templates: "
            "packages/vf-vault/src/vf_vault/render/templates/"
        )
    forbidden_export = (
        Path(root)
        / "packages"
        / "vf-vault"
        / "src"
        / "vf_vault"
        / "pipeline"
        / "export.py"
    )
    if forbidden_export.exists():
        raise ReleaseError(
            "workspace_forbidden_fcpxml_export: "
            "packages/vf-vault/src/vf_vault/pipeline/export.py"
        )
    return missing


def _run_validation_command(
    command: Sequence[str],
    *,
    cwd: Path,
    runner: Runner | None,
) -> None:
    if runner is None:
        try:
            completed = subprocess.run(
                list(command),
                cwd=str(cwd),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as exc:
            raise ReleaseError(
                f"validation_launch_failed: {' '.join(command)}: {exc}"
            ) from exc
    else:
        completed = runner(list(command), cwd=cwd)
    if completed.returncode != 0:
        output = "\n".join(
            part
            for part in ((completed.stdout or "").strip(), (completed.stderr or "").strip())
            if part
        )
        raise ReleaseError(
            f"validation_failed: {' '.join(command)} (exit {completed.returncode}): "
            f"{output[-1000:]}"
        )


def validate_release(root: Path = ROOT, *, runner: Runner | None = None) -> list[list[str]]:
    base = Path(root).expanduser().resolve()
    commands = [
        [sys.executable, "-m", "ruff", "check", "packages", "tools", "scripts", "tests"],
        [sys.executable, "-m", "pytest", "tests/", "-q"],
    ]
    for command in commands:
        _run_validation_command(command, cwd=base, runner=runner)
    return commands


def write_checksums(releases_dir: Path, version: str, zip_path: Path) -> Path:
    targets = [zip_path]
    targets.extend(
        sorted(Path(releases_dir).glob(f"repomix-videoflow-v{version}*.md"))
    )
    lines = [f"{_sha256_file(path)}  {path.name}" for path in targets]
    checksum_path = Path(releases_dir) / "SHA256SUMS.txt"
    _write_text_atomic(checksum_path, "\n".join(lines) + "\n")
    return checksum_path


def verify_checksums(releases_dir: Path) -> dict[str, Any]:
    checksum_path = Path(releases_dir) / "SHA256SUMS.txt"
    if not checksum_path.is_file():
        raise ReleaseError(f"checksums_not_found: {checksum_path}")
    verified: list[str] = []
    for raw_line in checksum_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        digest, separator, name = line.partition("  ")
        if not separator or len(digest) != 64:
            raise ReleaseError(f"invalid_checksum_line: {raw_line}")
        target = Path(releases_dir) / name
        if not target.is_file():
            raise ReleaseError(f"checksum_target_missing: {name}")
        if _sha256_file(target) != digest:
            raise ReleaseError(f"checksum_mismatch: {name}")
        verified.append(name)
    if not verified:
        raise ReleaseError("checksums_empty")
    return {"ok": True, "checksum_path": str(checksum_path), "verified": verified}


def build_bundle(
    root: Path = ROOT,
    *,
    version: str | None = None,
    run_validation: bool = True,
    runner: Runner | None = None,
    verify: bool = True,
) -> dict[str, Any]:
    """Valida e gera ZIP + SHA256SUMS do release versionado."""
    base = Path(root).expanduser().resolve()
    resolved_version = str(version) if version else read_version(base)
    _repository_checks(base)
    validation_commands: list[list[str]] = []
    if run_validation:
        validation_commands = validate_release(base, runner=runner)
    files = collect_release_files(base)
    entry_names = {path.as_posix() for path in files}
    _assert_required_entries(entry_names)
    releases_dir = base / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)
    zip_name = f"videoflow-studio-v{resolved_version}-windows.zip"
    zip_path = releases_dir / zip_name
    temporary = zip_path.with_name(f".{zip_path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for relative in files:
                source = base / relative
                data = source.read_bytes()
                if source.suffix.lower() == ".bat":
                    data = _normalize_crlf(data)
                info = zipfile.ZipInfo(
                    filename=relative.as_posix(),
                    date_time=_ZIP_DATE_TIME,
                )
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o644 << 16
                archive.writestr(info, data)
        os.replace(temporary, zip_path)
    finally:
        temporary.unlink(missing_ok=True)
    checksum_path = write_checksums(releases_dir, resolved_version, zip_path)
    report: dict[str, Any] = {
        "ok": True,
        "version": resolved_version,
        "zip_path": str(zip_path),
        "checksum_path": str(checksum_path),
        "files": len(files),
        "validation_commands": len(validation_commands),
    }
    if verify:
        report["verification"] = verify_bundle(zip_path, base)
        report["checksum_verification"] = verify_checksums(releases_dir)
    return report


def _release_asset_paths(
    releases_dir: Path,
    version: str,
    zip_path: Path,
) -> list[Path]:
    paths: list[Path] = [Path(zip_path)]
    paths.extend(
        sorted(Path(releases_dir).glob(f"repomix-videoflow-v{version}*.md"))
    )
    checksum_path = Path(releases_dir) / "SHA256SUMS.txt"
    if checksum_path.is_file():
        paths.append(checksum_path)
    missing = [str(path) for path in paths if not path.is_file()]
    if missing:
        raise ReleaseError(
            "github_release_asset_missing: " + ", ".join(missing)
        )
    return paths


def default_release_notes(
    version: str,
    zip_path: Path,
    *,
    entry_count: int | None = None,
) -> str:
    """Build deterministic Markdown notes for the GitHub Release."""
    if entry_count is None:
        with zipfile.ZipFile(zip_path, "r") as archive:
            entry_count = sum(
                1 for info in archive.infolist() if not info.is_dir()
            )
    digest = _sha256_file(zip_path)
    return (
        f"## VideoFlow {version}\n\n"
        "- Monorepo completo com 11 pacotes (`vf-core`, `vf-cut`, `vf-decup`, "
        "`vf-vault`, `vf-planner`, `vf-mograph`, `vf-broll`, `vf-audio`, "
        "`vf-captions`, `vf-shorts`, `vf-orchestrator`).\n"
        "- B-roll Vault-first com fallback automático para APIs configuradas "
        "(`~/.vf-studio/.env`/`.env`), `--import-legacy`, shortlist "
        "`video`+`image` no `vf-planner` e planejamento fail-closed.\n"
        "- PiP automático em V3 por slot (`pip_narrator`), fatiamento real de "
        "`b_roll_source` multi-vídeo, roteamento completo dos 13 cards + "
        "`site_3d` e sync 1:1 de SFX via `peak_frame_ms`.\n"
        "- Showcase dual offline (`vf-cut` + `vf-decup`) com dois `.kdenlive` "
        "finais, `decup_comparison.html`, Shorts `9:16`, `showcase_report.json` "
        "e `melt_executed: false`.\n"
        "- `Legado/` permanece somente leitura e fora de Git, Repomix e ZIP.\n"
        f"- ZIP Windows: `{zip_path.name}` ({entry_count} entradas).\n"
        f"- SHA-256 do ZIP: `{digest}`.\n"
    )


def _run_gh(
    command: Sequence[str],
    *,
    cwd: Path,
    runner: Runner | None,
) -> subprocess.CompletedProcess[str]:
    if runner is None:
        try:
            return subprocess.run(
                list(command),
                cwd=str(cwd),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
        except OSError as exc:
            raise ReleaseError(
                f"github_cli_launch_failed: {exc}"
            ) from exc
    try:
        return runner(list(command), cwd=Path(cwd))
    except OSError as exc:
        raise ReleaseError(
            f"github_cli_launch_failed: {exc}"
        ) from exc


def _resolve_gh_executable(runner: Runner | None) -> str:
    if runner is not None:
        return "gh"
    found = shutil.which("gh")
    if found is None:
        raise ReleaseError(
            "github_cli_not_found: instale o GitHub CLI (`gh`) e autentique"
        )
    return found


def _gh_error(
    action: str,
    completed: subprocess.CompletedProcess[str],
) -> ReleaseError:
    detail = (
        (completed.stderr or "").strip()
        or (completed.stdout or "").strip()
        or f"exit {completed.returncode}"
    )
    return ReleaseError(
        f"github_release_failed: {action} (exit {completed.returncode}): "
        f"{detail[-1000:]}"
    )


def publish_github_release(
    *,
    version: str,
    releases_dir: Path | str,
    zip_path: Path | str,
    repo: str | None = None,
    notes: str | None = None,
    runner: Runner | None = None,
) -> dict[str, Any]:
    """Create or update the GitHub Release for ``version`` with all assets."""
    releases_root = Path(releases_dir).expanduser().resolve()
    target_zip = Path(zip_path).expanduser().resolve()
    if not target_zip.is_file():
        raise ReleaseError(f"github_release_zip_missing: {target_zip}")
    tag = f"v{version}"
    title = f"VideoFlow {version}"
    body = notes if notes is not None else default_release_notes(
        version,
        target_zip,
    )
    gh = _resolve_gh_executable(runner)
    repo_args = ["--repo", str(repo)] if repo else []
    asset_paths = _release_asset_paths(releases_root, version, target_zip)
    asset_args = [str(path) for path in asset_paths]

    view_command = [
        gh,
        "release",
        "view",
        tag,
        *repo_args,
        "--json",
        "tagName",
    ]
    view = _run_gh(view_command, cwd=releases_root, runner=runner)
    if view.returncode == 0:
        edit_command = [
            gh,
            "release",
            "edit",
            tag,
            *repo_args,
            "--title",
            title,
            "--notes",
            body,
            "--latest",
        ]
        edited = _run_gh(edit_command, cwd=releases_root, runner=runner)
        if edited.returncode != 0:
            raise _gh_error("edit", edited)
        upload_command = [
            gh,
            "release",
            "upload",
            tag,
            *asset_args,
            *repo_args,
            "--clobber",
        ]
        uploaded = _run_gh(
            upload_command,
            cwd=releases_root,
            runner=runner,
        )
        if uploaded.returncode != 0:
            raise _gh_error("upload", uploaded)
        action = "updated"
    else:
        create_command = [
            gh,
            "release",
            "create",
            tag,
            *asset_args,
            *repo_args,
            "--title",
            title,
            "--notes",
            body,
            "--latest",
            "--verify-tag",
        ]
        created = _run_gh(create_command, cwd=releases_root, runner=runner)
        if created.returncode != 0:
            raise _gh_error("create", created)
        action = "created"
    return {
        "ok": True,
        "action": action,
        "tag": tag,
        "title": title,
        "url": f"https://github.com/{repo}/releases/tag/{tag}"
        if repo
        else "",
        "assets": [path.name for path in asset_paths],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-zip",
        action="store_true",
        help="verifica o ZIP e o SHA256SUMS após gerar o release",
    )
    parser.add_argument(
        "--root",
        default=str(ROOT),
        help="raiz do workspace",
    )
    parser.add_argument(
        "--publish-github",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="publica/atualiza o GitHub Release com os artefatos (default: sim)",
    )
    parser.add_argument(
        "--github-repo",
        default="",
        help="repositório owner/name para o GitHub Release (default: origin)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    try:
        report = build_bundle(
            Path(args.root),
            verify=bool(args.verify_zip),
        )
        if args.publish_github:
            releases_dir = Path(report["zip_path"]).parent
            report["github_release"] = publish_github_release(
                version=str(report["version"]),
                releases_dir=releases_dir,
                zip_path=Path(report["zip_path"]),
                repo=str(args.github_repo or "").strip() or None,
            )
    except ReleaseError as exc:
        print(f"erro: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
