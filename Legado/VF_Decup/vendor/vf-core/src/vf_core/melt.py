"""Locate and run the Kdenlive ``melt`` renderer."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .ffmpeg import (
    CoreMediaError,
    _command_preview,
    _stderr_tail,
    atomic_replace_with_lock_fallback,
    probe_media,
)
from .ffmpeg import (
    kill_process_tree as _kill_process_tree,
)
from .kdenlive import validate_kdenlive_file
from .nvenc import probe_nvenc


class MeltRenderResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project_path: str = Field(min_length=1)
    output_path: str = Field(min_length=1)
    mode: Literal["preview", "final"]
    codec: str = Field(min_length=1)
    duration_sec: float = Field(ge=0.0)
    total_frames: int = Field(ge=0)
    nvenc: bool = False
    warning: str | None = None


def find_melt() -> Path | None:
    """Find melt in the override, PATH or usual Kdenlive locations."""
    override = os.environ.get("VF_MELT_PATH")
    if override:
        candidate = Path(override).expanduser()
        if candidate.is_file():
            return candidate
    for name in ("melt", "melt-7"):
        found = shutil.which(name)
        if found:
            return Path(found)
    roots = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
        / "kdenlive"
        / "bin",
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Programs"
        / "kdenlive"
        / "bin",
    ]
    for root in roots:
        if root.is_dir():
            for candidate in sorted(root.glob("melt*.exe")):
                if candidate.is_file():
                    return candidate
    return None


def _run_melt(
    argv: list[str],
    *,
    cwd: Path,
    timeout: float,
    env: dict[str, str] | None = None,
) -> None:
    preview = _command_preview(argv)
    stderr_file = tempfile.NamedTemporaryFile(
        mode="wb", delete=False, suffix=".stderr.log"
    )
    stderr_path = Path(stderr_file.name)
    popen_kwargs: dict[str, object] = {
        "cwd": str(cwd),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": stderr_file,
    }
    if env is not None:
        popen_kwargs["env"] = env
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        popen_kwargs["start_new_session"] = True
    process: subprocess.Popen[bytes] | None = None
    timed_out = False
    try:
        try:
            process = subprocess.Popen(
                argv,
                **popen_kwargs,  # type: ignore[arg-type]
            )
        except OSError as exc:
            raise CoreMediaError(
                f"could not start melt: {exc}",
                code="melt_start_failed",
                command=preview,
            ) from exc
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                _kill_process_tree(process)
                break
            try:
                process.wait(timeout=min(0.25, remaining))
                break
            except subprocess.TimeoutExpired:
                continue
    finally:
        if process is not None and process.poll() is None:
            _kill_process_tree(process)
        try:
            stderr_file.close()
        except Exception:
            pass
    # stderr_file was closed in the finally above (Windows-safe
    # unlink/read); close again defensively before touching the path.
    try:
        stderr_file.close()
    except Exception:  # noqa: BLE001 - already closed in finally
        pass
    stderr_text = ""
    try:
        if stderr_path.is_file():
            stderr_text = stderr_path.read_text(
                encoding="utf-8", errors="replace"
            )
    finally:
        stderr_path.unlink(missing_ok=True)
    if timed_out:
        raise CoreMediaError(
            f"melt timed out after {timeout:.1f}s",
            code="melt_timeout",
            command=preview,
            stderr_tail=_stderr_tail(stderr_text),
        )
    assert process is not None
    if process.returncode != 0:
        raise CoreMediaError(
            f"melt failed (exit {process.returncode}): {preview}"
            + (f"\n{_stderr_tail(stderr_text)}" if stderr_text else ""),
            code="melt_failed",
            command=preview,
            stderr_tail=_stderr_tail(stderr_text),
        )


def _fps_from_root(root: Any) -> tuple[int, int]:
    profile = root.find("profile")
    if profile is None:
        raise CoreMediaError(
            "Kdenlive profile missing",
            code="invalid_kdenlive_file",
        )
    try:
        fps_num = int(profile.get("frame_rate_num", "25"))
        fps_den = int(profile.get("frame_rate_den", "1"))
    except ValueError as exc:
        raise CoreMediaError(
            "invalid Kdenlive frame rate",
            code="invalid_kdenlive_file",
        ) from exc
    if fps_num <= 0 or fps_den <= 0:
        raise CoreMediaError(
            "invalid Kdenlive frame rate",
            code="invalid_kdenlive_file",
        )
    return fps_num, fps_den


def _profile_fps(project_path: Path) -> tuple[int, int]:
    try:
        root = ET.parse(project_path).getroot()
    except (ET.ParseError, OSError) as exc:
        raise CoreMediaError(
            f"could not read Kdenlive profile: {exc}",
            code="invalid_kdenlive_file",
        ) from exc
    return _fps_from_root(root)


def _codec_properties(
    mode: Literal["preview", "final"],
    *,
    use_nvenc: bool,
) -> tuple[str, dict[str, str]]:
    if use_nvenc:
        probe = probe_nvenc()
        if probe.available:
            return "h264_nvenc", {
                "preset": "p1" if mode == "preview" else "p4",
                "cq": "28" if mode == "preview" else "19",
            }
    return "libx264", {
        "preset": "medium" if mode == "preview" else "slow",
        "crf": "20" if mode == "preview" else "14",
    }


def render_kdenlive_mp4(
    project_path: Path,
    output_path: Path,
    *,
    mode: Literal["preview", "final"] = "final",
    use_nvenc: bool = True,
    timeout: float = 900.0,
    auto_suffix_if_locked: bool = True,
) -> MeltRenderResult:
    """Render a validated Kdenlive project to MP4 through melt."""
    project = Path(project_path).resolve()
    try:
        parsed_root = ET.parse(project).getroot()
    except (ET.ParseError, OSError) as exc:
        raise CoreMediaError(
            f"could not read Kdenlive project: {exc}",
            code="invalid_kdenlive_file",
        ) from exc
    validation = validate_kdenlive_file(
        project, parsed_root=parsed_root
    )
    if not validation["ok"]:
        raise CoreMediaError(
            "invalid Kdenlive project",
            code="invalid_kdenlive_file",
        )
    melt = find_melt()
    if melt is None:
        raise CoreMediaError(
            "melt executable not found; set VF_MELT_PATH or install Kdenlive",
            code="melt_not_found",
        )
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    fps_num, fps_den = _fps_from_root(parsed_root)
    total_frames = int(validation["total_frames"])
    expected_duration = (
        total_frames * fps_den / fps_num if total_frames > 0 else 0.0
    )
    codec, codec_props = _codec_properties(mode, use_nvenc=use_nvenc)
    temporary = output.parent / f".tmp.{uuid4().hex}.mp4"
    command = [
        str(melt),
        str(project),
        "-consumer",
        f"avformat:{temporary}",
        "f=mp4",
        f"vcodec={codec}",
        "pix_fmt=yuv420p",
        "acodec=aac",
        f"ab={'128k' if mode == 'preview' else '192k'}",
        "terminate_on_pause=1",
        *[
            f"{key}={value}"
            for key, value in codec_props.items()
        ],
    ]
    environment = os.environ.copy()
    environment["PATH"] = (
        str(melt.parent)
        + os.pathsep
        + environment.get("PATH", "")
    )
    try:
        _run_melt(
            command,
            cwd=project.parent,
            timeout=timeout,
            env=environment,
        )
        probe = probe_media(temporary)
        tolerance = max(2.0 * fps_den / fps_num, 0.20)
        if total_frames > 0 and (
            abs(probe.duration_sec - expected_duration) > tolerance
        ):
            raise CoreMediaError(
                (
                    "rendered duration mismatch: "
                    f"{probe.duration_sec:.3f}s != "
                    f"{expected_duration:.3f}s"
                ),
                code="melt_duration_mismatch",
            )
        actual_path, warning = atomic_replace_with_lock_fallback(
            temporary,
            output,
            auto_suffix_if_locked=auto_suffix_if_locked,
        )
        return MeltRenderResult(
            project_path=str(project),
            output_path=str(actual_path),
            mode=mode,
            codec=codec,
            duration_sec=probe.duration_sec,
            total_frames=total_frames,
            nvenc=codec == "h264_nvenc",
            warning=warning,
        )
    finally:
        temporary.unlink(missing_ok=True)
