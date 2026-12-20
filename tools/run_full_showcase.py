"""Executa o Teste Completo Dual do VideoFlow Studio (vf-cut + vf-decup).

Fluxo fail-closed, 100% Kdenlive-first (zero ``melt``):
1. gera/reutiliza fixtures sintéticas + seed do Vault + golden reference;
2. executa decupagem + planejamento + mídia completa para ``vf_cut`` e
   ``vf_decup`` em pastas independentes;
3. constrói o comparativo Golden Set (JSON + HTML offline);
4. cria os Shorts derivado e standalone ``9:16``;
5. audita todos os efeitos no ``JobState``/manifests/XML e grava
   ``showcase_report.json`` + ``dashboard.html``.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import generate_showcase_fixtures as fixtures  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RECIPE_SLUG = "teste_completo"
_MEDIA_EXTENSIONS = {".mp4", ".mkv", ".mov"}
_SKIP_USER_DIRS = {"showcase_out", "showcase_fixtures", "showcase_vault", "_vf_cache"}
_REQUIRED_CAMERA_FX: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "drop_in",
    "drop_out",
    "pan_left",
    "pan_right",
)


class ShowcaseError(RuntimeError):
    """Structured fail-closed showcase error."""

    def __init__(self, code: str, message: str = "") -> None:
        self.code = str(code)
        self.message = str(message or code)
        super().__init__(f"{self.code}: {self.message}")


def _write_json_atomic(path: Path, payload: Any) -> Path:
    return fixtures._write_json_atomic(path, payload)


def _write_text_atomic(path: Path, content: str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def _structured_worker_runner(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout_sec: float = 600.0,
    env_extra: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Preserve structured JSON error codes from ``vf-decupp protocol-run``.

    The CLI exits with code 1 for a failed ``DecupResult`` while still printing
    the structured JSON on stdout. Reading that JSON is required so the
    showcase can distinguish ``aligner_unavailable`` from real failures.
    """
    command_list = [str(part) for part in command]
    if (
        not any(
            token in {"vf-decup", "vf-decupp"}
            for token in command_list
        )
        or "protocol-run" not in command_list
    ):
        from vf_core.cli_bridge import run_worker_json

        return run_worker_json(
            command_list,
            cwd=Path(cwd) if cwd is not None else None,
            timeout_sec=float(timeout_sec),
            env_extra=dict(env_extra) if env_extra else None,
        )
    from vf_core.cli_bridge import WorkerBridgeError

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    if env_extra:
        env.update({str(key): str(value) for key, value in env_extra.items()})
    try:
        completed = subprocess.run(
            command_list,
            cwd=str(cwd) if cwd is not None else None,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=float(timeout_sec),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raw_stderr = exc.stderr
        stderr_tail = (
            raw_stderr.decode("utf-8", errors="replace")
            if isinstance(raw_stderr, bytes)
            else str(raw_stderr or "")
        )[-2000:]
        raise WorkerBridgeError(
            "worker_timeout",
            returncode=None,
            stderr_tail=stderr_tail,
        ) from exc
    except OSError as exc:
        raise WorkerBridgeError(
            "worker_launch_failed",
            returncode=None,
            stderr_tail=str(exc),
        ) from exc
    stderr_tail = (completed.stderr or "")[-2000:]
    try:
        payload = json.loads(completed.stdout or "")
    except (json.JSONDecodeError, TypeError):
        payload = None
    if isinstance(payload, dict):
        if completed.returncode == 0:
            return payload
        if payload.get("ok") is False and str(
            payload.get("error_code") or ""
        ).strip():
            return payload
    if completed.returncode != 0:
        raise WorkerBridgeError(
            "worker_failed",
            returncode=completed.returncode,
            stderr_tail=stderr_tail,
        )
    raise WorkerBridgeError(
        "invalid_worker_json",
        returncode=completed.returncode,
        stderr_tail=stderr_tail,
    )


def _decup_failure(report: Any) -> tuple[str, str]:
    errors = list(getattr(report, "errors", []) or [])
    first = (
        errors[0]
        if errors and isinstance(errors[0], Mapping)
        else {}
    )
    code = str(first.get("code") or "decup_failed")
    message = str(first.get("message") or "decup stage failed")
    if code != "aligner_unavailable":
        details = " ".join(
            str(first.get(key) or "")
            for key in ("message", "stderr_tail")
        )
        if "aligner_unavailable" in details:
            code = "aligner_unavailable"
    return code, message


def _run_decup_with_fallback(
    *,
    studio: Any,
    decup_spec: Any,
    engine: str,
    allow_seed_fallback: bool,
    seed_fn: Callable[[], bool],
) -> tuple[Any, str]:
    """Run vf-decup natively first; seed only on aligner_unavailable."""
    report = studio.run(decup_spec)
    if getattr(report, "ok", False):
        return report, "native"
    code, message = _decup_failure(report)
    if (
        engine == "vf_decup"
        and allow_seed_fallback
        and code == "aligner_unavailable"
    ):
        if seed_fn():
            retry = studio.run(decup_spec)
            if getattr(retry, "ok", False):
                return retry, "seeded_fallback_aligner_unavailable"
            retry_code, retry_message = _decup_failure(retry)
            raise ShowcaseError(retry_code, retry_message)
    raise ShowcaseError(code, message)


def _escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _run_worker_json(
    workspace: Path,
    package: str,
    binary: str,
    args: Sequence[str],
    *,
    timeout: float = 600.0,
) -> dict[str, Any]:
    command = [
        "uv",
        "run",
        "--project",
        str(workspace / "packages" / package),
        binary,
        *args,
    ]
    completed = fixtures._run(command, cwd=workspace, timeout=timeout)
    payload = fixtures._extract_json(completed.stdout)
    if not isinstance(payload, dict):
        raise ShowcaseError("invalid_worker_response", f"{binary}: não é objeto")
    return payload


def _hardlink_or_copy(source: Path, destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.unlink()
    try:
        os.link(source.resolve(), destination)
    except OSError:
        shutil.copyfile(source.resolve(), destination)
    return destination.resolve()


def _probe_duration(video: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return 0.0
    completed = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(video),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    try:
        return max(0.0, float(completed.stdout.strip()))
    except ValueError:
        return 0.0


def _read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _find_user_video(target: Path) -> Path | None:
    if not target.is_dir():
        return None
    candidates: list[Path] = []
    for child in sorted(target.iterdir()):
        if child.name in _SKIP_USER_DIRS or child.name.startswith("_"):
            continue
        if child.is_file() and child.suffix.lower() in _MEDIA_EXTENSIONS:
            candidates.append(child)
    return candidates[0] if candidates else None


def _seed_vf_decup_work(
    *,
    vf_cut_work: Path,
    vf_decup_work: Path,
    vf_decup_video: Path,
) -> bool:
    """Create a valid vf_decup cached-analysis workdir from vf-cut output.

    This lets the real ``vf-decup`` planner/export run offline even when the
    optional MMS aligner extra is not installed in the showcase machine.
    """
    src = Path(vf_cut_work)
    required = (
        src / "media.json",
        src / "analysis.json",
        src / "analysis_16k.wav",
        src / "rms_10ms.npy",
        src / "transcript.json",
        src / "clips.json",
    )
    if not all(path.is_file() for path in required):
        return False
    dst = Path(vf_decup_work)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for name in (
        "media.json",
        "analysis.json",
        "analysis_16k.wav",
        "rms_10ms.npy",
    ):
        shutil.copyfile(src / name, dst / name)
    shutil.copyfile(src / "rms_10ms.npy", dst / "hf_rms_10ms.npy")
    video = Path(vf_decup_video).resolve()
    stat = video.stat()
    transcript = _read_json(src / "transcript.json")
    media = _read_json(src / "media.json")
    media["path"] = str(video)
    media.setdefault("is_vfr", False)
    media.setdefault("r_frame_rate", "")
    media.setdefault("avg_frame_rate", "")
    _write_json_atomic(dst / "media.json", media)
    source_manifest = _read_json(src / "manifest.json")
    analysis = _read_json(src / "analysis.json")
    analysis.update(
        {
            "source_path": str(video),
            "source_size": stat.st_size,
            "source_mtime_ns": stat.st_mtime_ns,
            "wav_path": str((dst / "analysis_16k.wav").resolve()),
            "rms_path": str((dst / "rms_10ms.npy").resolve()),
            "hf_rms_path": str((dst / "hf_rms_10ms.npy").resolve()),
            "norm_version": "v6_mem_kweighted_16lufs",
            "version": "0.5.0",
        }
    )
    _write_json_atomic(dst / "analysis.json", analysis)

    def _fold(text: str) -> str:
        normalized = unicodedata.normalize("NFKD", str(text).casefold())
        return "".join(
            character
            for character in normalized
            if not unicodedata.combining(character)
        )

    import re

    clips_out: list[dict[str, Any]] = []
    word_nodes: list[dict[str, Any]] = []
    word_id = 0
    for clip in transcript.get("clips", []):
        if not isinstance(clip, dict):
            continue
        new_words: list[dict[str, Any]] = []
        for index, raw_word in enumerate(clip.get("words") or []):
            if not isinstance(raw_word, dict):
                continue
            raw_text = str(raw_word.get("text") or "")
            norm_text = "".join(re.findall(r"[a-z0-9]+", _fold(raw_text))) or "x"
            start = int(
                raw_word.get("start_sample") or clip.get("start_sample") or 0
            )
            end = max(
                start + 1,
                int(raw_word.get("end_sample") or start + 1),
            )
            probability = raw_word.get("probability", 1.0)
            new_words.append(
                {
                    "index": index,
                    "text": raw_text,
                    "start_sample": start,
                    "end_sample": end,
                    "probability": probability,
                    "low_confidence": bool(raw_word.get("low_confidence", False)),
                }
            )
            word_nodes.append(
                {
                    "word_id": word_id,
                    "clip_id": int(clip.get("clip_id") or 0),
                    "index_in_clip": index,
                    "text": raw_text,
                    "norm_text": norm_text,
                    "phonetic_start_sample": start,
                    "phonetic_end_sample": end,
                    "acoustic_start_sample": start,
                    "acoustic_end_sample": end,
                    "asr_prob": probability,
                    "align_score": 0.95,
                    "align_source": "whisper_fallback",
                    "is_sentence_end": bool(
                        re.search(r"[.!?][\"')\]]*$", raw_text.strip())
                    ),
                    "flags": [],
                    "dropped": False,
                    "drop_reason": None,
                }
            )
            word_id += 1
        clips_out.append(
            {
                "clip_id": int(clip.get("clip_id") or 0),
                "kind": str(clip.get("kind") or "speech"),
                "start_sample": int(clip.get("start_sample") or 0),
                "end_sample": int(clip.get("end_sample") or 1),
                "peak_db": float(clip.get("peak_db", -20.0) or -20.0),
                "text": str(clip.get("text") or ""),
                "flags": list(clip.get("flags") or []),
                "words": new_words,
                "retake_group": clip.get("retake_group"),
                "no_speech_prob": float(clip.get("no_speech_prob", 0.0) or 0.0),
                "vad_speech_prob": float(clip.get("vad_speech_prob", 1.0) or 1.0),
                "protected_left": False,
                "protected_right": False,
                "trimmed_left": False,
                "trimmed_right": False,
            }
        )
    graph = {
        "version": "0.5",
        "sample_rate": 48000,
        "duration_samples": int(
            round(float(transcript.get("duration_sec") or 0.0) * 48000)
        ),
        "noise_floor_db": -60.0,
        "hf_noise_floor_db": -70.0,
        "words": word_nodes,
        "clips": clips_out,
    }
    _write_json_atomic(dst / "word_graph.json", graph)
    transcript["norm_version"] = "v6_mem_kweighted_16lufs"
    transcript["aligner_error"] = None
    transcript["word_graph_path"] = str((dst / "word_graph.json").resolve())
    transcript["hotwords_used"] = source_manifest.get("hotwords_used")
    transcript["prompt_sha256"] = source_manifest.get(
        "prompt_sha256",
        hashlib.sha256(b"\0").hexdigest(),
    )
    _write_json_atomic(dst / "transcript.json", transcript)
    _write_json_atomic(dst / "clips.json", {"version": "3.3", "clips": clips_out})
    manifest = {
        "version": "0.5.0",
        "source_path": str(video),
        "source_mtime_ns": stat.st_mtime_ns,
        "source_size": stat.st_size,
        "language": "pt",
        "model_size": "large-v3",
        "model_used": "large-v3",
        "device": "cpu",
        "device_used": "cpu",
        "device_requested": "cpu",
        "cuda_fallback_reason": None,
        "compute_type": "int8",
        "analysis_json": str((dst / "analysis.json").resolve()),
        "min_silence_ms": 220,
        "silence_threshold_db": None,
        "non_speech_min_sec": 1.2,
        "non_speech_min_db": -24.0,
        "vad_threshold": 0.3,
        "asr_backend": "faster_whisper",
        "hotwords_used": source_manifest.get("hotwords_used"),
        "initial_prompt": source_manifest.get("initial_prompt", ""),
        "prompt_sha256": source_manifest.get(
            "prompt_sha256",
            hashlib.sha256(b"\0").hexdigest(),
        ),
        "norm_version": "v6_mem_kweighted_16lufs",
        "input_lufs": float(analysis.get("input_lufs", -16.0) or -16.0),
        "applied_gain_db": float(analysis.get("applied_gain_db", 0.0) or 0.0),
        "output_lufs": float(analysis.get("output_lufs", -16.0) or -16.0),
    }
    _write_json_atomic(dst / "manifest.json", manifest)
    return True


def _engine_output_dir(showcase_out: Path, engine: str) -> Path:
    return showcase_out / ("vf_cut" if engine == "vf_cut" else "vf_decup")


def _engine_inputs(
    workspace: Path,
    *,
    engine: str,
    a_roll: Path,
    b_roll_source: Path,
    stem: str,
) -> list[Any]:
    from vf_core.contracts import MediaInputSpec

    input_dir = workspace / "showcase_out" / "inputs" / engine
    engine_input = _hardlink_or_copy(
        a_roll,
        input_dir / f"{stem}_{engine}{a_roll.suffix or '.mp4'}",
    )
    return [
        MediaInputSpec(
            path=str(engine_input),
            role="a_roll",
            label="a_roll",
        ),
        MediaInputSpec(
            path=str(b_roll_source.resolve()),
            role="b_roll_source",
            label="broll_pool",
            start_sec=0.0,
            end_sec=3.0,
        ),
    ]


def _camera_fx_catalog_slots(
    duration: float,
    allowed_effects: Sequence[str],
) -> list[dict[str, Any]]:
    """Build bounded, spread Camera FX windows covering the required catalog."""
    allowed = {str(effect) for effect in allowed_effects}
    effects = [effect for effect in _REQUIRED_CAMERA_FX if effect in allowed]
    if not effects:
        return []
    duration = float(duration)
    if duration <= 0.0:
        return []
    cap = min(10.0, max(2.5, duration * 0.04))
    margin = min(0.10, duration * 0.02)
    usable = max(0.1, duration - 2.0 * margin)
    gap = 0.05
    per = min(cap, max(0.05, (usable - gap * (len(effects) - 1)) / len(effects)))
    leftover = max(0.0, usable - (per * len(effects) + gap * (len(effects) - 1)))
    step_gap = gap + leftover / max(1, len(effects) + 1)
    cursor = margin + step_gap * 0.5
    slots: list[dict[str, Any]] = []
    for index, effect in enumerate(effects, start=1):
        start = round(cursor, 3)
        end = round(min(duration, cursor + per), 3)
        if end <= start:
            return []
        slots.append(
            {
                "slot_id": f"fx_full_{index:02d}",
                "start_sec": start,
                "end_sec": end,
                "effect": effect,
                "intensity": 1.06,
                "reason": f"catalogo showcase {effect}",
            }
        )
        cursor = end + step_gap
    return slots


def _ensure_full_showcase_plan(
    plan: Any,
    *,
    duration: float,
    recipe: Any,
    vault_enum: Any,
) -> Any:
    """Validate/replace Camera FX slots so every required effect is present."""
    try:
        return fixtures.ensure_full_showcase_plan(
            plan,
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
        )
    except fixtures.FixtureError as exc:
        if str(exc).startswith("showcase_camera_fx_plan_invalid"):
            raise ShowcaseError("showcase_camera_fx_plan_invalid", str(exc)) from exc
        raise ShowcaseError("showcase_camera_fx_plan_invalid", str(exc)) from exc


def _install_pre_revised_job_state(
    *,
    source_path: Path,
    engine_out: Path,
    engine: str,
    stem: str,
    inputs: Sequence[Any],
) -> Path:
    """Copy a pre-reviewed decup JobState into engine output using the official layout."""
    from vf_core.contracts import (
        JobState,
        read_json_model,
        safe_area_for,
        write_json_atomic,
    )
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import KdenliveProfile
    from vf_core.multi_source import build_multi_source_timeline
    from vf_core.workspace import ensure_project_layout, resolve_or_copy_job_state

    layout = ensure_project_layout(engine_out)
    resolved = resolve_or_copy_job_state(Path(source_path).resolve(), engine_out)
    try:
        job = read_json_model(resolved, JobState)
    except Exception as exc:  # noqa: BLE001 - fail-closed job state
        raise ShowcaseError(
            "invalid_job_state",
            f"JobState inválido em {source_path}: {type(exc).__name__}: {exc}",
        ) from exc
    transcript_path = (
        Path(job.edited_transcript_path).expanduser()
        if job.edited_transcript_path
        else None
    )
    if transcript_path is None or not transcript_path.is_file():
        raise ShowcaseError(
            "invalid_job_state",
            f"JobState sem edited_transcript_path válido: {source_path}",
        )
    profile: KdenliveProfile | None = None
    if job.base_timeline_path:
        base_path = Path(job.base_timeline_path).expanduser()
        if base_path.is_file():
            try:
                profile = read_json_model(base_path, BaseTimeline).profile
            except Exception:  # noqa: BLE001 - rebuild from scratch below
                profile = None
    if profile is None:
        profile = KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1)
    try:
        timeline = build_multi_source_timeline(list(inputs), profile)
    except Exception as exc:  # noqa: BLE001 - fail-closed multi-source
        raise ShowcaseError("multi_source_timeline_failed", str(exc)) from exc
    timeline_path = layout.state_dir / f"{stem}_base_timeline.json"
    write_json_atomic(timeline_path, timeline)
    completed = ["cut", "decup"]
    updated = job.model_copy(
        update={
            "project_dir": str(engine_out.resolve()),
            "layout_version": 2,
            "decup_engine": engine,
            "aspect_preset": "landscape_16_9",
            "safe_area": safe_area_for("landscape_16_9"),
            "inputs": list(inputs),
            "source_video": timeline.source_video,
            "base_video": timeline.source_video,
            "base_timeline_path": str(timeline_path.resolve()),
            "completed_stages": completed,
            "skipped_stages": [],
            "stale_stages": [],
            "manifests": {},
            "kdenlive_path": "",
        }
    )
    canonical = layout.state_dir / f"{stem}_job_state.json"
    write_json_atomic(canonical, updated)
    (layout.state_dir / "studio_state.json").unlink(missing_ok=True)
    if resolved.resolve() != canonical.resolve():
        resolved.unlink(missing_ok=True)
    return canonical.resolve()


def _run_engine(
    *,
    workspace: Path,
    showcase_out: Path,
    engine: str,
    a_roll: Path,
    b_roll_source: Path,
    stem: str,
    vault_data_dir: Path,
    vault_info: dict[str, Any],
    recipe_path: Path,
    recipe: Any,
    vault_enum: Any,
    llm_configured: bool,
    screenshot_path: str,
    seed_decup_from_cut: bool = False,
    auto_approve_clean: bool = False,
    pre_revised_job_state: Path | None = None,
) -> dict[str, Any]:
    from vf_core.contracts import JobState, read_json_model
    from vf_core.validator import validate_final_project

    fixture_root = showcase_out.parent
    engine_out = _engine_output_dir(showcase_out, engine)
    engine_out.mkdir(parents=True, exist_ok=True)
    inputs = _engine_inputs(
        fixture_root,
        engine=engine,
        a_roll=a_roll,
        b_roll_source=b_roll_source,
        stem=stem,
    )
    engine_input = Path(inputs[0].path)
    if llm_configured:
        from vf_core.env import load_workspace_env

        load_workspace_env()

    from vf_orchestrator import runner as runner_module
    from vf_orchestrator.models import StudioRunSpec

    StudioRunner = runner_module.StudioRunner
    studio = StudioRunner(workspace_root=workspace, timeout_sec=600.0)
    _default_worker = getattr(
        runner_module,
        "_default_worker_runner",
        None,
    )
    _original_bridge = getattr(
        runner_module,
        "_ORIGINAL_RUN_WORKER_JSON",
        None,
    )
    if (
        _default_worker is not None
        and getattr(studio, "worker_runner", None) is _default_worker
        and getattr(runner_module, "run_worker_json", None) is _original_bridge
    ):
        studio.worker_runner = _structured_worker_runner
    base_kwargs: dict[str, Any] = {
        "mode": "multi_source",
        "inputs": inputs,
        "output_dir": str(engine_out),
        "channel_profile": "bernardes_ai",
        "recipe_slug": str(recipe_path),
        "decup_engine": engine,
        "decup_profile": "balanced",
        "aspect_preset": "landscape_16_9",
        "vault_data_dir": str(vault_data_dir),
        "use_cache": True,
        "auto_approve_clean": bool(auto_approve_clean),
    }
    installed_pre_revised: Path | None = None
    if pre_revised_job_state is not None:
        installed_pre_revised = _install_pre_revised_job_state(
            source_path=pre_revised_job_state,
            engine_out=engine_out,
            engine=engine,
            stem=stem,
            inputs=inputs,
        )
    decup_spec = StudioRunSpec(
        **base_kwargs,
        stages=["decup"],
        planner_mode="off",
    )

    def _seed_fallback() -> bool:
        vf_cut_work = (
            _engine_output_dir(showcase_out, "vf_cut")
            / "_dados"
            / "intermediarios"
            / "decup_work"
        )
        vf_decup_work = (
            engine_out / "_dados" / "intermediarios" / "decup_work"
        )
        return _seed_vf_decup_work(
            vf_cut_work=vf_cut_work,
            vf_decup_work=vf_decup_work,
            vf_decup_video=engine_input,
        )

    decup_report, execution_mode = _run_decup_with_fallback(
        studio=studio,
        decup_spec=decup_spec,
        engine=engine,
        allow_seed_fallback=bool(seed_decup_from_cut),
        seed_fn=_seed_fallback,
    )
    if installed_pre_revised is not None:
        execution_mode = "pre_revised"
    job_path = Path(decup_report.job_state_path)
    job = read_json_model(job_path, JobState)
    transcript_path = Path(job.edited_transcript_path)
    transcript = _read_json(transcript_path)
    duration = float(transcript.get("edited_duration_sec") or 0.0)
    if duration <= 0.0:
        raise ShowcaseError("invalid_edited_duration", f"{duration}")
    plan_path: Path | None = None
    planner_mode = "llm_api" if llm_configured else "explicit_plan"
    if not llm_configured:
        plan = fixtures.build_showcase_edit_plan(
            edited_duration_sec=duration,
            recipe=recipe,
            vault_enum=vault_enum,
            vault_info=vault_info,
            recipe_slug=RECIPE_SLUG,
            screenshot_path=screenshot_path,
        )
        plan = _ensure_full_showcase_plan(
            plan,
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
        )
        plan_path = showcase_out / f"{engine}_edit_plan.json"
        _write_json_atomic(plan_path, plan.model_dump(mode="json"))
    rest_spec = StudioRunSpec(
        **base_kwargs,
        stages=["plan", "broll", "mograph", "audio", "captions", "finalize"],
        planner_mode=planner_mode,
        edit_plan_path=str(plan_path) if plan_path is not None else "",
        reuse_plan=False,
    )
    rest_report = studio.run(rest_spec)
    if not rest_report.ok:
        errors = list(rest_report.errors)
        first = errors[0] if errors else {}
        raise ShowcaseError(
            str(first.get("code") or "pipeline_failed"),
            str(first.get("message") or "media stages failed"),
        )
    job_path = Path(rest_report.job_state_path or job_path)
    job = read_json_model(job_path, JobState)
    final_path = (
        Path(rest_report.final_kdenlive_path)
        if rest_report.final_kdenlive_path
        else engine_out / f"{stem}_{engine}_final.kdenlive"
    )
    validation = validate_final_project(
        final_path,
        job_path,
        output_dir=engine_out,
        require_zero_mp4=True,
        write_reports=False,
        strict_editorial=False,
    )
    if validation.get("ok") is not True:
        raise ShowcaseError(
            "final_validation_failed",
            "; ".join(str(item) for item in validation.get("errors") or []),
        )
    transcript_doc = _read_json(Path(job.edited_transcript_path))
    words_kept = 0
    for sentence in transcript_doc.get("sentences") or []:
        if isinstance(sentence, dict):
            words_kept += len(sentence.get("words") or [])
    return {
        "ok": True,
        "engine": engine,
        "status": "completed",
        "execution_mode": execution_mode,
        "decup_execution_mode": execution_mode,
        "pre_revised_job_state": (
            str(installed_pre_revised) if installed_pre_revised is not None else ""
        ),
        "output_dir": str(engine_out.resolve()),
        "job_state_path": str(job_path.resolve()),
        "base_timeline_path": str(job.base_timeline_path or ""),
        "edited_transcript_path": str(job.edited_transcript_path or ""),
        "aligned_words_path": str(job.cut_aligned_words_path or ""),
        "audio_envelope_path": str(job.audio_envelope_path or ""),
        "kdenlive_path": str(final_path.resolve()),
        "edited_duration_sec": round(duration, 6),
        "clip_count": len(transcript_doc.get("sentences") or []),
        "words_kept": words_kept,
        "elapsed_sec": round(
            float(decup_report.elapsed_sec) + float(rest_report.elapsed_sec),
            3,
        ),
        "kdenlive_valid": True,
        "metrics": {
            "edited_duration_sec": round(duration, 6),
            "segment_count": len(transcript_doc.get("sentences") or []),
            "kept_word_count": words_kept,
            "kdenlive_valid": 1,
            "elapsed_sec": round(
                float(decup_report.elapsed_sec) + float(rest_report.elapsed_sec),
                3,
            ),
        },
        "validation": validation,
        "planner_mode_used": planner_mode,
        "plan_path": str(
            plan_path.resolve()
            if plan_path is not None
            else (job_path.parent / "edit_plan.json")
        ),
        "decup_report": decup_report.model_dump(mode="json"),
        "pipeline_report": rest_report.model_dump(mode="json"),
    }


def _resolve_relative(path_raw: str, base: Path) -> Path:
    path = Path(str(path_raw)).expanduser()
    return path if path.is_absolute() else base / path


def _count_v3_pip_entries(xml_text: str) -> int:
    """Count final Kdenlive entries carrying PiP crop+qtblend filters."""
    if not str(xml_text or "").strip():
        return 0
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return 0
    count = 0
    for entry in root.iter("entry"):
        services = {
            str(prop.text or "").strip()
            for flt in entry.findall("filter")
            for prop in flt.findall("property")
            if prop.attrib.get("name") == "mlt_service"
        }
        if "avfilter.crop" in services and "qtblend" in services:
            count += 1
    return count


def _audit_engine_effects(
    *,
    engine: str,
    summary: dict[str, Any],
    plan_path: Path,
    b_roll_source: Path,
) -> dict[str, Any]:
    from vf_core.contracts import JobState, StageManifest, read_json_model
    from vf_core.envelope import BaseTimeline

    if summary.get("ok") is not True:
        return {"engine": engine, "ok": False, "error_code": summary.get("error_code", "")}
    job_path = Path(summary["job_state_path"])
    job = read_json_model(job_path, JobState)
    base: BaseTimeline | None = None
    if job.base_timeline_path:
        base_path = _resolve_relative(job.base_timeline_path, job_path.parent)
        if base_path.is_file():
            try:
                base = read_json_model(base_path, BaseTimeline)
            except (OSError, ValueError):
                base = None
    manifests: dict[str, StageManifest] = {}
    for key, raw in job.manifests.items():
        manifest_path = _resolve_relative(str(raw), job_path.parent)
        if not manifest_path.is_file():
            continue
        try:
            manifests[key] = read_json_model(manifest_path, StageManifest)
        except (OSError, ValueError):
            continue
    broll = manifests.get("broll")
    motion = manifests.get("motion")
    audio = manifests.get("audio")
    captions = manifests.get("captions")
    broll_assets = [a for a in (broll.assets if broll else []) if a.approved]
    motion_assets = [a for a in (motion.assets if motion else []) if a.approved]
    audio_assets = [a for a in (audio.assets if audio else []) if a.approved]
    caption_assets = [a for a in (captions.assets if captions else []) if a.approved]
    plan: dict[str, Any] = {}
    if plan_path.is_file():
        try:
            plan = _read_json(plan_path)
        except (OSError, ValueError):
            plan = {}
    plan_templates = {
        str(item.get("template") or "")
        for item in plan.get("mographs") or []
        if isinstance(item, dict)
    }
    plan_camera_effects = {
        str(item.get("effect") or "").strip()
        for item in plan.get("camera_fx") or []
        if isinstance(item, Mapping) and str(item.get("effect") or "").strip()
    }
    motion_meta = motion.meta if motion and isinstance(motion.meta, dict) else {}
    audio_meta = audio.meta if audio and isinstance(audio.meta, dict) else {}
    xml_text = ""
    final_path = Path(str(summary.get("kdenlive_path") or ""))
    if final_path.is_file():
        try:
            xml_text = final_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            xml_text = ""
    has_alpha_motion = [
        asset
        for asset in motion_assets
        if asset.kind == "video"
        and (
            bool((asset.meta or {}).get("has_alpha"))
            or str(asset.path).lower().endswith(".webm")
        )
    ]
    broll_videos = [a for a in broll_assets if a.kind == "video"]
    broll_images = [a for a in broll_assets if a.kind == "image"]
    broll_ken_burns = [
        asset
        for asset in broll_images
        if bool((asset.meta or {}).get("transform_keyframes"))
        or str((asset.meta or {}).get("motion") or "").strip()
        not in {"", "static"}
    ]
    pip_assets = [
        asset
        for asset in broll_assets
        if bool((asset.meta or {}).get("narrator_pip"))
        or bool((asset.meta or {}).get("pip_narrator"))
    ]
    input_roles = [str(item.role) for item in job.inputs]
    base_has_pool = False
    if base is not None:
        for asset in base.assets:
            try:
                if Path(asset.path).resolve() == b_roll_source.resolve():
                    base_has_pool = True
                    break
            except OSError:
                continue
    audio_sfx = [a for a in audio_assets if a.kind == "sfx"]
    audio_music = [a for a in audio_assets if a.kind == "music"]
    sfx_aligned = [
        item
        for item in audio_sfx
        if any(
            key in (item.meta or {})
            for key in (
                "visual_event_asset_id",
                "peak_frame_ms",
                "aligned_start_sec",
                "timing",
            )
        )
    ]
    captions_ok = any(
        item.kind == "subtitle"
        and str(item.path).lower().endswith(".ass")
        and Path(item.path).is_file()
        for item in caption_assets
    )
    dialogue_meta = any(
        key in audio_meta
        for key in (
            "dialogue_mode_used",
            "measured_lufs",
            "target_reached",
            "dialogue_gain_db",
        )
    )
    camera_meta = motion_meta.get("v1_camera_fx")
    camera_meta_effects: set[str] = set()
    if isinstance(camera_meta, list):
        for entry in camera_meta:
            if isinstance(entry, Mapping):
                effect = str(entry.get("effect") or "").strip()
            else:
                effect = str(entry or "").strip()
            if effect:
                camera_meta_effects.add(effect)
    v3_pip_entries = _count_v3_pip_entries(xml_text)
    checks: dict[str, bool] = {
        "camera_fx_v1": bool(camera_meta_effects),
        **{
            f"camera_fx_{effect}": (
                effect in camera_meta_effects
                and effect in plan_camera_effects
            )
            for effect in _REQUIRED_CAMERA_FX
        },
        "broll_video": bool(broll_videos),
        "broll_image_ken_burns": bool(broll_images) and bool(broll_ken_burns),
        "narrator_pip_v3": bool(pip_assets),
        "pip_v3_synthesized": v3_pip_entries >= 1,
        "multi_source_b_roll_source": (
            "b_roll_source" in input_roles
            and ((base is not None and base.multi_source) or base_has_pool)
        ),
        "mograph_webm_alpha": len(has_alpha_motion) >= 1,
        "mograph_cards": bool(
            plan_templates.intersection({"lower_third", "kpi_counter"})
        )
        and len(has_alpha_motion) >= 1,
        "mograph_site_3d": bool(
            "site_3d" in plan_templates and has_alpha_motion
        ),
        "audio_dialogue_normalized": dialogue_meta,
        "audio_music_ducked": bool(audio_music),
        "audio_sfx_peak_synced": len(audio_sfx) >= 2 and bool(sfx_aligned),
        "captions_ass_safe_area": captions_ok and "avfilter.subtitles" in xml_text,
    }
    return {
        "engine": engine,
        "ok": all(bool(value) for value in checks.values()),
        "checks": {key: bool(value) for key, value in checks.items()},
        "camera_fx_effects": sorted(camera_meta_effects),
        "plan_camera_fx_effects": sorted(plan_camera_effects),
        "counts": {
            "broll_video": len(broll_videos),
            "broll_image": len(broll_images),
            "broll_image_ken_burns": len(broll_ken_burns),
            "motion_alpha": len(has_alpha_motion),
            "pip_v3_synthesized": v3_pip_entries,
            "audio_music": len(audio_music),
            "audio_sfx": len(audio_sfx),
            "audio_sfx_aligned": len(sfx_aligned),
            "captions": len(caption_assets),
        },
    }


def _build_comparison(
    *,
    showcase_out: Path,
    engines: dict[str, dict[str, Any]],
    golden_model: Any,
    golden_mode: str,
    video_name: str,
    source_duration: float,
) -> tuple[dict[str, Any], Path, Path]:
    from vf_core.golden_benchmark import (
        build_decup_comparison,
        render_decup_comparison_html,
    )

    report = build_decup_comparison(
        engines=engines,
        profile="balanced",
        golden=golden_model,
        golden_mode=golden_mode,
        video_name=video_name,
        source_duration_sec=source_duration or None,
        output_dir=showcase_out,
    )
    execution_modes: dict[str, str] = {}
    execution_notes: dict[str, str] = {}
    for engine_name in ("vf_cut", "vf_decup"):
        raw_summary = engines.get(engine_name)
        summary = raw_summary if isinstance(raw_summary, Mapping) else {}
        mode = str(
            summary.get("execution_mode")
            or summary.get("decup_execution_mode")
            or "native"
        )
        execution_modes[engine_name] = mode
        execution_notes[engine_name] = mode
    report = report.model_copy(
        update={"execution_notes": execution_notes}
    )
    html_path = render_decup_comparison_html(
        report,
        showcase_out / "decup_comparison.html",
        video_stem=Path(video_name).stem or "showcase",
    )
    json_path = showcase_out / "decup_comparison.json"
    payload: dict[str, Any] = {
        "schema_version": 1,
        "ok": bool(
            engines.get("vf_cut", {}).get("ok")
            and engines.get("vf_decup", {}).get("ok")
        ),
        "video": video_name,
        "output_dir": str(showcase_out.resolve()),
        "decup_profile": "balanced",
        "channel_profile": "bernardes_ai",
        "aspect_preset": "landscape_16_9",
        "engines": engines,
        "cut": engines.get("vf_cut"),
        "decup": engines.get("vf_decup"),
        "comparison": report.comparison,
        "results": [engines.get("vf_cut"), engines.get("vf_decup")],
        "outputs": {"vf_cut": "vf_cut", "vf_decup": "vf_decup"},
        "comparison_path": str(json_path.resolve()),
        "comparison_html_path": str(html_path.resolve()),
        "execution_notes": dict(report.execution_notes),
        "decup_execution_modes": dict(execution_modes),
        "decup_execution_mode": execution_modes.get("vf_decup", "native"),
        "golden_mode": report.golden_mode,
        "reference_mode": report.reference_mode,
        "golden_reference_path": report.golden_reference_path,
        "golden_reference": (
            report.golden.model_dump(mode="json")
            if report.golden is not None
            else None
        ),
        "golden_metrics": {
            key: value.model_dump(mode="json")
            for key, value in report.engines.items()
        },
        "winner": report.winner,
        "winner_suggested": report.winner,
        "word_diff": report.word_diff,
        "word_diff_total": report.word_diff_total,
        "warnings": report.warnings,
        "benchmark": report.model_dump(mode="json"),
    }
    _write_json_atomic(json_path, payload)
    return report.model_dump(mode="json"), html_path, json_path


def _create_shorts(
    *,
    workspace: Path,
    showcase_out: Path,
    shorts_media: dict[str, Any],
    vf_cut_job_path: Path,
    vf_cut_duration: float,
    b_roll_source: Path,
    vf_cut_kdenlive_path: str = "",
) -> tuple[dict[str, str], list[str]]:
    from vf_core.envelope import compile_envelope_kdenlive

    _ = vf_cut_duration, vf_cut_kdenlive_path
    shorts_dir = showcase_out / "shorts"
    projects_dir = shorts_dir / "_projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    outputs: dict[str, str] = {}
    meta: dict[str, Any] = {"jobs": {}, "warnings": []}

    def _payload_warnings(payload: Mapping[str, Any]) -> list[str]:
        raw = payload.get("warnings")
        if not isinstance(raw, list):
            return []
        return [str(item) for item in raw if isinstance(item, (str, int, float))]

    derived_command = [
        "create",
        "--output-dir",
        str(projects_dir),
        "--job-state",
        str(vf_cut_job_path),
        "--source-mode",
        "from_long_job",
        "--layout",
        "broll_with_face_pip",
        "--bottom-media",
        str(b_roll_source),
        "--short-name",
        "short_derived_9x16",
        "--no-track-face",
    ]
    derived = _run_worker_json(
        workspace,
        "vf-shorts",
        "vf-shorts",
        derived_command,
        timeout=300.0,
    )
    meta["warnings"].extend(_payload_warnings(derived))
    if derived.get("ok") is not True:
        errors.append(
            "short_derived_failed:"
            + str(derived.get("error_code") or derived.get("error") or "unknown")
        )
    else:
        nested_job = Path(str(derived.get("job_state_path") or ""))
        target = shorts_dir / "short_derived_9x16.kdenlive"
        if not nested_job.is_file():
            errors.append("short_derived_job_state_missing")
        else:
            meta["jobs"]["derived"] = str(nested_job.resolve())
            try:
                compile_envelope_kdenlive(nested_job, target)
                outputs["derived"] = str(target.resolve())
            except Exception as exc:  # noqa: BLE001 - fail-closed report
                errors.append(f"short_derived_compile_failed:{type(exc).__name__}")
    standalone_command = [
        "create",
        "--output-dir",
        str(projects_dir),
        "--video",
        str(shorts_media["short_vertical"]),
        "--transcript",
        str(shorts_media["short_transcript"]),
        "--source-mode",
        "standalone_vertical",
        "--layout",
        "full_face",
        "--short-name",
        "short_standalone_9x16",
        "--no-track-face",
    ]
    standalone = _run_worker_json(
        workspace,
        "vf-shorts",
        "vf-shorts",
        standalone_command,
        timeout=300.0,
    )
    meta["warnings"].extend(_payload_warnings(standalone))
    if standalone.get("ok") is not True:
        errors.append(
            "short_standalone_failed:"
            + str(
                standalone.get("error_code")
                or standalone.get("error")
                or "unknown"
            )
        )
    else:
        nested_job = Path(str(standalone.get("job_state_path") or ""))
        target = shorts_dir / "short_standalone_9x16.kdenlive"
        if not nested_job.is_file():
            errors.append("short_standalone_job_state_missing")
        else:
            meta["jobs"]["standalone"] = str(nested_job.resolve())
            try:
                compile_envelope_kdenlive(nested_job, target)
                outputs["standalone"] = str(target.resolve())
            except Exception as exc:  # noqa: BLE001 - fail-closed report
                errors.append(
                    f"short_standalone_compile_failed:{type(exc).__name__}"
                )
    _write_json_atomic(shorts_dir / "shorts_meta.json", meta)
    return outputs, errors


_PUBLISHED_KENLIVE_NAMES: tuple[tuple[str, str], ...] = (
    ("01_longo_vf_cut_completo_16x9", "vf_cut"),
    ("02_longo_vf_decup_completo_16x9", "vf_decup"),
    ("03_short_derivado_longo_9x16", "derived"),
    ("04_short_standalone_9x16", "standalone"),
)
_TRANSIENT_OUTPUT_DIRS: tuple[str, ...] = (
    "vf_cut",
    "vf_decup",
    "inputs",
    "shorts",
    "kdenlive",
)
_TRANSIENT_OUTPUT_FILES: tuple[str, ...] = (
    "decup_comparison.html",
    "decup_comparison.json",
    "dashboard.html",
    "showcase_report.json",
    "golden_reference.json",
    "showcase_edit_plan_seed.json",
    "vf_cut_edit_plan.json",
    "vf_decup_edit_plan.json",
)


def _prepare_showcase_out(
    showcase_out: Path,
    *,
    keep_out: bool,
    decup_cache_dir: Path | None,
    preserve_dirs: Sequence[str] = (),
) -> None:
    """Clean output preserving user artifacts when keep_out/cache dir is active."""
    preserved = {str(name) for name in preserve_dirs}
    preserve = bool(keep_out or decup_cache_dir is not None or preserved)
    if not preserve:
        if showcase_out.exists():
            shutil.rmtree(showcase_out)
        showcase_out.mkdir(parents=True, exist_ok=True)
        return
    showcase_out.mkdir(parents=True, exist_ok=True)
    for name in _TRANSIENT_OUTPUT_DIRS:
        if name in preserved:
            continue
        target = showcase_out / name
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    for name in _TRANSIENT_OUTPUT_FILES:
        (showcase_out / name).unlink(missing_ok=True)


def _retarget_kdenlive_subtitles(kdenlive_path: Path, sidecar_path: Path) -> None:
    """Point subtitle metadata of a published copy to its copied `.ass` sidecar."""
    try:
        root = ET.parse(kdenlive_path).getroot()
    except (ET.ParseError, OSError):
        return
    sidecar_abs = sidecar_path.resolve().as_posix()
    changed = False
    for prop in root.iter("property"):
        name = prop.attrib.get("name")
        if name == "kdenlive:sequenceproperties.subtitlesList" and prop.text:
            try:
                items = json.loads(prop.text)
            except (TypeError, ValueError):
                continue
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("file"):
                        if str(item["file"]) != sidecar_abs:
                            item["file"] = sidecar_abs
                            changed = True
                if changed:
                    prop.text = json.dumps(items, ensure_ascii=False)
        elif (
            name == "av.filename"
            and prop.text
            and str(prop.text).strip().lower().endswith(".ass")
            and str(prop.text).strip() != sidecar_abs
        ):
            prop.text = sidecar_abs
            changed = True
    if changed:
        content = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            + ET.tostring(root, encoding="unicode")
        )
        _write_text_atomic(kdenlive_path, content)


def _publish_kdenlive_dir(
    showcase_out: Path,
    *,
    engines: Mapping[str, Mapping[str, Any]],
    shorts: Mapping[str, Any],
) -> tuple[Path, dict[str, str], list[str]]:
    """Copy the four final `.kdenlive` projects (+ `.ass` sidecars) centrally."""
    from vf_core.workspace import copy_kdenlive_with_sidecar

    dest_dir = showcase_out / "kdenlive"
    dest_dir.mkdir(parents=True, exist_ok=True)
    sources: dict[str, str] = {
        "vf_cut": str((engines.get("vf_cut") or {}).get("kdenlive_path") or ""),
        "vf_decup": str((engines.get("vf_decup") or {}).get("kdenlive_path") or ""),
        "derived": str(shorts.get("derived") or ""),
        "standalone": str(shorts.get("standalone") or ""),
    }
    copies: dict[str, str] = {}
    missing: list[str] = []
    for name, key in _PUBLISHED_KENLIVE_NAMES:
        raw_source = sources.get(key, "")
        target = dest_dir / f"{name}.kdenlive"
        source = Path(raw_source).expanduser() if raw_source else None
        if source is None or not source.is_file():
            missing.append(name)
            continue
        source = source.resolve()
        if source == target.resolve():
            copies[name] = str(target.resolve())
            continue
        copy_kdenlive_with_sidecar(source, target)
        sidecar = target.with_name(f"{target.name}.ass")
        if sidecar.is_file():
            _retarget_kdenlive_subtitles(target, sidecar)
        copies[name] = str(target.resolve())
    return dest_dir.resolve(), copies, missing


_WARNING_PREFIXES: tuple[str, ...] = (
    "decup",
    "broll",
    "mograph",
    "audio",
    "captions",
    "shorts",
    "validation",
    "finalize",
    "pipeline",
)


def _warning_stage_from_path(path: Sequence[str]) -> str:
    for raw_part in reversed(path):
        part = str(raw_part).casefold()
        if (
            part in {"decup", "decup_report"}
            or part.startswith("decup_")
            or part.startswith("decup:")
        ):
            return "decup"
        if part in {"broll", "b_roll", "b-roll"} or part.startswith("broll_"):
            return "broll"
        if part in {"mograph", "motion", "motion_report"} or part.startswith(
            ("mograph_", "motion_")
        ):
            return "mograph"
        if part in {"audio"} or part.startswith("audio_"):
            return "audio"
        if part in {"captions", "caption"} or part.startswith("caption"):
            return "captions"
        if part in {"shorts", "short_warnings", "short_worker_warnings"} or part.startswith(
            "short_"
        ):
            return "shorts"
        if part in {"validation", "shorts_validation", "long_validation", "engine_validation"}:
            return "validation"
    return ""


def _warning_stage_from_text(text: str) -> str:
    lower = str(text or "").casefold()
    if any(
        token in lower
        for token in (
            "broll",
            "b_roll",
            "b-roll",
            "vault_record_use_failed",
            "vault_unavailable",
            "gap_unfilled",
            "approved_broll_dir",
            "broll_image_upscaled",
        )
    ):
        return "broll"
    if any(
        token in lower
        for token in (
            "mograph",
            "motion",
            "camera_fx",
            "webm",
            "matte",
            "graphic",
        )
    ):
        return "mograph"
    if any(
        token in lower
        for token in (
            "audio",
            "dialogue",
            "music",
            "sfx",
            "ducking",
            "lufs",
            "voice",
        )
    ):
        return "audio"
    if any(
        token in lower
        for token in (
            "caption",
            "subtitle",
            "ass_sidecar",
            "karaoke",
            "tail_linger",
        )
    ):
        return "captions"
    if any(
        token in lower
        for token in (
            "short_",
            "shorts",
            "face_track",
            "face_not_detected",
            "letterbox",
            "double_crop",
            "screen_speaker",
        )
    ):
        return "shorts"
    if any(
        token in lower
        for token in (
            "decup",
            "aligner",
            "transcript",
            "retake",
            "silence",
            "vad_",
            "asr_",
            "whisper",
        )
    ):
        return "decup"
    if any(
        token in lower
        for token in (
            "validation",
            "kdenlive",
            "manifest",
            "attribution",
        )
    ):
        return "validation"
    return "pipeline"


def _prefix_warning(text: str, stage_hint: str = "") -> str:
    cleaned = str(text or "").strip()
    if not cleaned:
        return ""
    lowered = cleaned.casefold()
    for prefix in _WARNING_PREFIXES:
        if lowered.startswith(f"{prefix}:"):
            return cleaned
    if lowered.startswith("motion:"):
        return f"mograph:{cleaned.split(':', 1)[1].strip()}"
    stage = str(stage_hint or "").strip().casefold()
    if stage in {"motion", "motion_report"}:
        stage = "mograph"
    elif stage == "cut":
        stage = "decup"
    if stage not in _WARNING_PREFIXES:
        stage = _warning_stage_from_text(cleaned)
    return f"{stage}:{cleaned}"


def _collect_nested_warnings(report: Mapping[str, Any]) -> list[str]:
    """Collect ordered, deduplicated top-level + nested stage-prefixed warnings."""
    collected: list[str] = []

    def _walk(node: Any, path: tuple[str, ...]) -> None:
        if isinstance(node, Mapping):
            for raw_key, value in node.items():
                key = str(raw_key)
                if key == "warnings" and isinstance(value, (list, tuple)):
                    is_root = not path
                    stage_hint = _warning_stage_from_path(path)
                    for item in value:
                        if not isinstance(item, str):
                            continue
                        text = item.strip()
                        if not text:
                            continue
                        collected.append(
                            text if is_root else _prefix_warning(text, stage_hint)
                        )
                    continue
                if isinstance(value, (Mapping, list, tuple)):
                    _walk(value, (*path, key))
        elif isinstance(node, (list, tuple)):
            for item in node:
                if isinstance(item, (Mapping, list, tuple)):
                    _walk(item, path)

    _walk(report, ())
    return sorted(dict.fromkeys(collected))


def _validate_published_project(
    kdenlive_path: Path | str,
    job_state_path: Path | str,
    output_dir: Path,
) -> dict[str, Any]:
    from vf_core.validator import validate_final_project

    project = Path(str(kdenlive_path or "")).expanduser()
    job = Path(str(job_state_path or "")).expanduser()
    if not str(kdenlive_path or "").strip() or not project.is_file():
        return {
            "ok": False,
            "errors": ["kdenlive_missing"],
            "warnings": [],
            "editorial_checks": {},
        }
    if not str(job_state_path or "").strip() or not job.is_file():
        return {
            "ok": False,
            "errors": ["job_state_missing"],
            "warnings": [],
            "editorial_checks": {},
        }
    try:
        return validate_final_project(
            project,
            job,
            output_dir=output_dir,
            require_zero_mp4=True,
            write_reports=False,
            strict_editorial=False,
        )
    except Exception as exc:  # noqa: BLE001 - fail-closed validation
        return {
            "ok": False,
            "errors": [f"validation_exception:{type(exc).__name__}:{exc}"],
            "warnings": [],
            "editorial_checks": {},
        }


def _write_dashboard(
    showcase_out: Path,
    report: dict[str, Any],
) -> Path:
    target = showcase_out / "dashboard.html"
    links: list[tuple[str, str]] = [
        ("Relatório do showcase", "showcase_report.json"),
        ("Comparativo Golden Set", "decup_comparison.html"),
    ]
    for key, label in (
        ("vf_cut_final", "Edição vf-cut"),
        ("vf_decup_final", "Edição vf_decup"),
    ):
        path_value = str((report.get("outputs") or {}).get(key) or "")
        if path_value:
            try:
                href = os.path.relpath(path_value, showcase_out)
            except ValueError:
                href = Path(path_value).as_uri()
            links.append((label, href))
    for key, label in (
        ("short_derived", "Short derivado 9:16"),
        ("short_standalone", "Short standalone 9:16"),
    ):
        path_value = str((report.get("shorts") or {}).get(key) or "")
        if path_value:
            try:
                href = os.path.relpath(path_value, showcase_out)
            except ValueError:
                href = Path(path_value).as_uri()
            links.append((label, href))
    items = "".join(
        f'<li><a href="{_escape(href)}">{_escape(label)}</a></li>'
        for label, href in links
    )
    content = (
        "<!doctype html>\n<html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
        "<title>VideoFlow 1.0.2 — Showcase Dual</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:24px;"
        "background:#0f172a;color:#f8fafc;}a{color:#38bdf8;}"
        "ul{line-height:1.9;}</style></head><body>"
        "<h1>VideoFlow 1.0.2 — Showcase Dual</h1>"
        f"<p>Status: <strong>{'PASS' if report.get('ok') else 'FAIL'}</strong>"
        f" · melt_executed: {_escape(report.get('melt_executed'))}"
        f" · missing_effects: {_escape(report.get('missing_effects'))}</p>"
        f"<ul>{items}</ul></body></html>\n"
    )
    return _write_text_atomic(target, content)


def run_showcase(
    target_dir: Path | str,
    *,
    synthetic: bool = False,
    workspace_root: Path | str | None = None,
    auto_approve_clean: bool = False,
    decup_cache_dir: Path | str | None = None,
    keep_out: bool = False,
    cut_job_state: Path | str | None = None,
    decup_job_state: Path | str | None = None,
) -> dict[str, Any]:
    """Run the full dual showcase and write ``showcase_out/showcase_report.json``."""
    from vf_core.env import load_workspace_env
    from vf_core.golden_benchmark import golden_from_value
    from vf_core.melt import find_melt
    from vf_core.recipe_spec import load_recipe_spec

    workspace = (
        Path(workspace_root).expanduser().resolve()
        if workspace_root is not None
        else ROOT
    )
    load_workspace_env()
    target = Path(target_dir).expanduser()
    if not target.is_absolute():
        target = (Path.cwd() / target).resolve()
    target.mkdir(parents=True, exist_ok=True)

    def _validated_job_state(
        raw: Path | str | None,
        label: str,
    ) -> Path | None:
        if raw is None or not str(raw).strip():
            return None
        path = Path(str(raw)).expanduser()
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        else:
            path = path.resolve()
        if not path.is_file():
            raise ShowcaseError(
                "file_not_found",
                f"{label} não encontrado: {path}",
            )
        return path

    cut_job_path = _validated_job_state(cut_job_state, "cut_job_state")
    decup_job_path = _validated_job_state(decup_job_state, "decup_job_state")
    cache_dir: Path | None = None
    if decup_cache_dir is not None and str(decup_cache_dir).strip():
        cache_dir = Path(str(decup_cache_dir)).expanduser()
        if not cache_dir.is_absolute():
            cache_dir = (Path.cwd() / cache_dir).resolve()
        else:
            cache_dir = cache_dir.resolve()
        cache_dir.mkdir(parents=True, exist_ok=True)

    user_video = None if synthetic else _find_user_video(target)
    use_synthetic = synthetic or user_video is None
    fixture_result = fixtures.generate_fixtures(
        target,
        synthetic=use_synthetic,
        force=False,
        seed_vault=True,
        workspace_root=workspace,
    )
    media = fixture_result["media"]
    vault_info = fixture_result["vault"]
    vault_data_dir = Path(fixture_result["vault_data_dir"])
    a_roll = (
        Path(media["a_roll"])
        if use_synthetic
        else Path(user_video)  # type: ignore[arg-type]
    ).resolve()
    b_roll_source = Path(media["b_roll_source"]).resolve()
    stem = a_roll.stem or "showcase_video"
    showcase_out = target / "showcase_out"
    preserved_dirs: set[str] = set()
    if cut_job_path is not None or decup_job_path is not None:
        try:
            from vf_core.workspace import resolve_project_root

            for engine_name, job_ref in (
                ("vf_cut", cut_job_path),
                ("vf_decup", decup_job_path),
            ):
                if job_ref is None:
                    continue
                project_root = resolve_project_root(job_ref).resolve()
                engine_dir = _engine_output_dir(showcase_out, engine_name).resolve()
                if project_root == engine_dir or engine_dir in project_root.parents:
                    preserved_dirs.add(engine_name)
        except Exception:  # noqa: BLE001 - best-effort cleanup guard
            preserved_dirs.clear()
    _prepare_showcase_out(
        showcase_out,
        keep_out=bool(keep_out),
        decup_cache_dir=cache_dir,
        preserve_dirs=sorted(preserved_dirs),
    )
    recipe_path = workspace / "recipes" / f"{RECIPE_SLUG}.md"
    recipe = load_recipe_spec(recipe_path)
    from vf_core.contracts import VaultEnumCatalog

    vault_enum = VaultEnumCatalog.model_validate(vault_info["catalog"])
    golden_path = target / "golden_reference.json"
    golden_model = None
    golden_mode = "auto_baseline"
    golden_source = ""
    if golden_path.is_file():
        try:
            loaded = golden_from_value(golden_path)
        except Exception as exc:  # noqa: BLE001 - fail-closed golden
            raise ShowcaseError("invalid_golden_reference", str(exc)) from exc
        golden_model = loaded
        golden_mode = "explicit_golden"
        golden_source = str(golden_path.resolve())
    elif use_synthetic:
        generated_golden = fixtures.build_golden_reference(a_roll.name)
        _write_json_atomic(
            golden_path,
            generated_golden.model_dump(mode="json"),
        )
        golden_model = generated_golden
        golden_mode = "explicit_golden"
        golden_source = str(golden_path.resolve())
    llm_configured = bool(
        str(os.environ.get("VF_LLM_BASE_URL", "")).strip()
        and str(os.environ.get("VF_LLM_MODEL", "")).strip()
    )
    planner_mode_used = "llm_api" if llm_configured else "explicit_plan"
    screenshot_path = (
        Path(tempfile.gettempdir()) / f"vf_showcase_site_{os.getpid()}.png"
    )
    shutil.copyfile(media["site_screenshot"], screenshot_path)
    engines: dict[str, dict[str, Any]] = {}
    engine_effects: dict[str, Any] = {}
    errors: list[str] = []
    warnings: list[str] = []
    previous_cache_env = os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR")
    if cache_dir is not None:
        os.environ["VF_STUDIO_VIDEO_CACHE_DIR"] = str(cache_dir)
    try:
        for engine in ("vf_cut", "vf_decup"):
            try:
                summary = _run_engine(
                    workspace=workspace,
                    showcase_out=showcase_out,
                    engine=engine,
                    a_roll=a_roll,
                    b_roll_source=b_roll_source,
                    stem=stem,
                    vault_data_dir=vault_data_dir,
                    vault_info=vault_info,
                    recipe_path=recipe_path,
                    recipe=recipe,
                    vault_enum=vault_enum,
                    llm_configured=llm_configured,
                    screenshot_path=str(screenshot_path),
                    seed_decup_from_cut=True,
                    auto_approve_clean=bool(auto_approve_clean),
                    pre_revised_job_state=(
                        cut_job_path if engine == "vf_cut" else decup_job_path
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - per-engine isolation
                code = str(getattr(exc, "code", "") or type(exc).__name__)
                message = str(exc)
                engine_out = _engine_output_dir(showcase_out, engine)
                summary = {
                    "ok": False,
                    "engine": engine,
                    "status": "failed",
                    "error_code": code,
                    "message": message,
                    "output_dir": str(engine_out.resolve()),
                    "job_state_path": "",
                    "edited_transcript_path": "",
                    "audio_envelope_path": "",
                    "kdenlive_path": "",
                    "edited_duration_sec": 0.0,
                    "clip_count": 0,
                    "words_kept": 0,
                    "elapsed_sec": 0.0,
                    "kdenlive_valid": False,
                    "metrics": {},
                }
                errors.append(f"{engine}:{code}: {message}")
            engines[engine] = summary
            plan_path = Path(str(summary.get("plan_path") or ""))
            if not plan_path.is_file():
                plan_path = (
                    _engine_output_dir(showcase_out, engine)
                    / "_dados"
                    / "state"
                    / "edit_plan.json"
                )
            engine_effects[engine] = _audit_engine_effects(
                engine=engine,
                summary=summary,
                plan_path=plan_path,
                b_roll_source=b_roll_source,
            )
        execution_modes = {
            engine_name: str(
                (engines.get(engine_name) or {}).get("execution_mode")
                or (engines.get(engine_name) or {}).get(
                    "decup_execution_mode"
                )
                or "native"
            )
            for engine_name in ("vf_cut", "vf_decup")
        }
        for engine_name, mode in execution_modes.items():
            if mode != "native":
                warnings.append(f"{engine_name}:{mode}")
        comparison_report: dict[str, Any] = {}
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        try:
            comparison_report, html_path, json_path = _build_comparison(
                showcase_out=showcase_out,
                engines=engines,
                golden_model=golden_model,
                golden_mode=golden_mode,
                video_name=a_roll.name,
                source_duration=_probe_duration(a_roll),
            )
        except Exception as exc:  # noqa: BLE001 - still render fail-closed
            code = str(getattr(exc, "code", "") or type(exc).__name__)
            errors.append(f"comparison:{code}: {exc}")
            html_path.write_text(
                "<!doctype html><html><body><h1>Showcase FAILED</h1>"
                f"<p>{_escape(code)}</p></body></html>\n",
                encoding="utf-8",
            )
            _write_json_atomic(
                json_path,
                {"schema_version": 1, "ok": False, "error_code": code},
            )
        shorts_outputs: dict[str, str] = {}
        if (
            engines.get("vf_cut", {}).get("ok") is True
            and engines["vf_cut"].get("job_state_path")
        ):
            try:
                shorts_outputs, short_errors = _create_shorts(
                    workspace=workspace,
                    showcase_out=showcase_out,
                    shorts_media=media,
                    vf_cut_job_path=Path(engines["vf_cut"]["job_state_path"]),
                    vf_cut_duration=float(
                        engines["vf_cut"].get("edited_duration_sec") or 0.0
                    ),
                    b_roll_source=b_roll_source,
                    vf_cut_kdenlive_path=str(
                        engines["vf_cut"].get("kdenlive_path") or ""
                    ),
                )
                errors.extend(short_errors)
            except Exception as exc:  # noqa: BLE001 - shorts fail-closed
                errors.append(f"shorts:{type(exc).__name__}: {exc}")
        else:
            errors.append("shorts:vf_cut_job_missing")
        shorts_state = {
            "derived": str(shorts_outputs.get("derived") or ""),
            "standalone": str(shorts_outputs.get("standalone") or ""),
        }
        shorts_meta: dict[str, Any] = {}
        shorts_meta_path = showcase_out / "shorts" / "shorts_meta.json"
        if shorts_meta_path.is_file():
            try:
                loaded_meta = _read_json(shorts_meta_path)
                if isinstance(loaded_meta, dict):
                    shorts_meta = loaded_meta
            except (OSError, ValueError):
                shorts_meta = {}
        short_jobs = (
            dict(shorts_meta.get("jobs") or {})
            if isinstance(shorts_meta.get("jobs"), Mapping)
            else {}
        )
        short_worker_warnings = [
            str(item)
            for item in (shorts_meta.get("warnings") or [])
            if str(item).strip()
        ] if isinstance(shorts_meta.get("warnings"), list) else []

        missing_effects: list[str] = []
        if not shorts_state["derived"]:
            missing_effects.append("short_derived_9x16")
        if not shorts_state["standalone"]:
            missing_effects.append("short_standalone_9x16")
        if not html_path.is_file():
            missing_effects.append("comparison_html")
        if not json_path.is_file():
            missing_effects.append("comparison_json")
        kdenlive_dir, kdenlive_copies, kdenlive_missing = _publish_kdenlive_dir(
            showcase_out,
            engines=engines,
            shorts=shorts_state,
        )
        for name in kdenlive_missing:
            missing_effects.append(f"kdenlive_{name}")

        # Validate the files published directly under <showcase_out>/kdenlive/.
        published_validation: dict[str, Any] = {}
        for engine in ("vf_cut", "vf_decup"):
            published_name = next(
                (name for name, key in _PUBLISHED_KENLIVE_NAMES if key == engine),
                "",
            )
            result = _validate_published_project(
                kdenlive_copies.get(published_name, ""),
                str((engines.get(engine) or {}).get("job_state_path") or ""),
                kdenlive_dir,
            )
            published_validation[engine] = result
            engine_summary = engines.get(engine)
            if isinstance(engine_summary, dict):
                engine_summary["published_validation"] = result
                engine_summary["validation"] = result
            if result.get("ok") is not True:
                errors.append(
                    f"long_validation_failed:{engine}:"
                    + "; ".join(str(item) for item in result.get("errors") or [])
                )

        def _short_job_state_path(key: str) -> Path | None:
            raw_job = str(short_jobs.get(key) or "").strip()
            candidates: list[Path] = []
            if raw_job:
                candidates.append(Path(raw_job))
            nested_name = (
                "short_derived_9x16"
                if key == "derived"
                else "short_standalone_9x16"
            )
            candidates.extend(
                [
                    showcase_out
                    / "shorts"
                    / "_projects"
                    / nested_name
                    / "_dados"
                    / "state"
                    / f"{nested_name}_job_state.json",
                    showcase_out
                    / "shorts"
                    / nested_name
                    / "_dados"
                    / "state"
                    / f"{nested_name}_job_state.json",
                ]
            )
            for candidate in candidates:
                if candidate.is_file():
                    return candidate.resolve()
            return None

        shorts_validation: dict[str, Any] = {}
        for key, published_name in (
            ("derived", "03_short_derivado_longo_9x16"),
            ("standalone", "04_short_standalone_9x16"),
        ):
            job_candidate = _short_job_state_path(key)
            result = _validate_published_project(
                kdenlive_copies.get(published_name, ""),
                str(job_candidate) if job_candidate is not None else "",
                kdenlive_dir,
            )
            editorial = (
                result.get("editorial_checks")
                if isinstance(result.get("editorial_checks"), Mapping)
                else {}
            )
            result["letterbox_detected"] = bool(
                editorial.get("short_letterbox_crop_detected", False)
            )
            result["double_crop_detected"] = bool(
                editorial.get("short_double_crop_detected", False)
            )
            shorts_validation[key] = result
            if result.get("ok") is not True:
                errors.append(
                    f"shorts_validation_failed:{key}:"
                    + "; ".join(str(item) for item in result.get("errors") or [])
                )
                missing_effects.append(f"short_{key}_validation")

        engines_validated = [
            engine
            for engine in ("vf_cut", "vf_decup")
            if engines.get(engine, {}).get("ok") is True
            and engines.get(engine, {}).get("kdenlive_valid") is True
            and published_validation.get(engine, {}).get("ok") is True
        ]
        if engines_validated != ["vf_cut", "vf_decup"]:
            missing_effects.append("dual_decup")
        for engine in ("vf_cut", "vf_decup"):
            detail = engine_effects.get(engine, {})
            checks = detail.get("checks") if isinstance(detail, dict) else None
            base_expected_checks = (
                "camera_fx_v1",
                "broll_video",
                "broll_image_ken_burns",
                "narrator_pip_v3",
                "pip_v3_synthesized",
                "multi_source_b_roll_source",
                "mograph_webm_alpha",
                "mograph_cards",
                "mograph_site_3d",
                "audio_dialogue_normalized",
                "audio_music_ducked",
                "audio_sfx_peak_synced",
                "captions_ass_safe_area",
            )
            expected_checks = (
                *base_expected_checks,
                *(f"camera_fx_{effect}" for effect in _REQUIRED_CAMERA_FX),
            )
            if not isinstance(checks, dict):
                for item in expected_checks:
                    missing_effects.append(f"{engine}:{item}")
                continue
            for item in expected_checks:
                if not bool(checks.get(item)):
                    missing_effects.append(f"{engine}:{item}")

        # Persist golden_reference.json and showcase_edit_plan_seed.json in showcase_out.
        showcase_golden_path = showcase_out / "golden_reference.json"
        golden_doc = (
            comparison_report.get("golden")
            if isinstance(comparison_report, Mapping)
            else None
        )
        if isinstance(golden_doc, Mapping) and golden_doc:
            _write_json_atomic(showcase_golden_path, dict(golden_doc))
        elif golden_source and Path(golden_source).is_file():
            shutil.copyfile(golden_source, showcase_golden_path)
        elif golden_model is not None:
            _write_json_atomic(
                showcase_golden_path,
                golden_model.model_dump(mode="json"),
            )
        elif golden_path.is_file():
            shutil.copyfile(golden_path, showcase_golden_path)
        else:
            _write_json_atomic(
                showcase_golden_path,
                {
                    "schema_version": 1,
                    "video_name": a_roll.name,
                    "expected_words": [],
                },
            )
        golden_reference_path = str(showcase_golden_path.resolve())

        seed_dest = showcase_out / "showcase_edit_plan_seed.json"
        seed_info = fixture_result.get("seed_plan")
        seed_source_raw = (
            str(seed_info.get("path") or "")
            if isinstance(seed_info, Mapping)
            else ""
        )
        seed_source = (
            Path(seed_source_raw).expanduser() if seed_source_raw else None
        )
        if seed_source is not None and seed_source.is_file():
            if seed_source.resolve() != seed_dest.resolve():
                shutil.copyfile(seed_source, seed_dest)
        else:
            seed_duration = float(
                (engines.get("vf_cut") or {}).get("edited_duration_sec")
                or (engines.get("vf_decup") or {}).get("edited_duration_sec")
                or 12.0
            )
            try:
                seed_plan = fixtures.build_showcase_edit_plan(
                    edited_duration_sec=seed_duration,
                    recipe=recipe,
                    vault_enum=vault_enum,
                    vault_info=vault_info,
                    recipe_slug=RECIPE_SLUG,
                    screenshot_path=str(screenshot_path),
                )
                _write_json_atomic(
                    seed_dest,
                    seed_plan.model_dump(mode="json"),
                )
            except Exception:  # noqa: BLE001 - diagnostic seed fallback
                _write_json_atomic(
                    seed_dest,
                    {
                        "schema_version": 1,
                        "recipe_slug": RECIPE_SLUG,
                        "edited_duration_sec": round(seed_duration, 6),
                    },
                )
        edit_plan_seed_path = str(seed_dest.resolve())

        # Golden gate status is reported explicitly without hiding failures.
        comparison_engines = (
            comparison_report.get("engines")
            if isinstance(comparison_report, Mapping)
            else None
        )
        if not isinstance(comparison_engines, Mapping):
            comparison_engines = {}
        golden_passed: dict[str, bool] = {}
        golden_failure_reasons: dict[str, list[str]] = {}
        for engine in ("vf_cut", "vf_decup"):
            metrics = comparison_engines.get(engine)
            if isinstance(metrics, Mapping):
                if "passed" in metrics:
                    passed = bool(metrics.get("passed"))
                else:
                    passed = bool(
                        comparison_report.get("ok") is not False
                        and (engines.get(engine) or {}).get("ok") is True
                    )
                raw_reasons = metrics.get("failure_reasons")
                reasons = (
                    [str(item) for item in raw_reasons]
                    if isinstance(raw_reasons, list)
                    else []
                )
                if not passed and not reasons:
                    reasons = ["golden_failed"]
                golden_passed[engine] = passed
                golden_failure_reasons[engine] = [] if passed else reasons
            else:
                golden_passed[engine] = False
                golden_failure_reasons[engine] = ["comparison_metrics_missing"]

        outputs = {
            "vf_cut_final": str(engines.get("vf_cut", {}).get("kdenlive_path") or ""),
            "vf_decup_final": str(
                engines.get("vf_decup", {}).get("kdenlive_path") or ""
            ),
            "comparison_html": str(html_path.resolve()),
            "comparison_json": str(json_path.resolve()),
            "benchmark_html": str(html_path.resolve()),
            "golden_reference": golden_reference_path,
            "edit_plan_seed": edit_plan_seed_path,
            "short_derived": shorts_state["derived"],
            "short_standalone": shorts_state["standalone"],
            "kdenlive_dir": str(kdenlive_dir),
            "kdenlive_files": dict(kdenlive_copies),
            "showcase_report": str(
                (showcase_out / "showcase_report.json").resolve()
            ),
        }
        for name, _key in _PUBLISHED_KENLIVE_NAMES:
            outputs[f"kdenlive_{name}"] = str(kdenlive_copies.get(name) or "")

        pipeline_ok = bool(
            not missing_effects
            and not errors
            and engines_validated == ["vf_cut", "vf_decup"]
            and all(
                published_validation.get(engine, {}).get("ok") is True
                for engine in ("vf_cut", "vf_decup")
            )
            and all(
                shorts_validation.get(key, {}).get("ok") is True
                for key in ("derived", "standalone")
            )
            and bool(shorts_state["derived"])
            and bool(shorts_state["standalone"])
        )
        all_gates_passed = bool(pipeline_ok and all(golden_passed.values()))
        nested_warning_sources = {
            "engines": engines,
            "shorts_validation": shorts_validation,
            "validation": published_validation,
            "shorts": {"warnings": short_worker_warnings},
        }
        final_warnings = sorted(
            dict.fromkeys(
                [
                    *warnings,
                    *_collect_nested_warnings(nested_warning_sources),
                ]
            )
        )
        reference_mode = str(
            comparison_report.get("reference_mode")
            or ("golden_file" if golden_source else "auto_baseline")
        )
        report: dict[str, Any] = {
            "schema_version": 1,
            "ok": pipeline_ok,
            "pipeline_ok": pipeline_ok,
            "golden_passed": golden_passed,
            "golden_failure_reasons": golden_failure_reasons,
            "all_gates_passed": all_gates_passed,
            "melt_executed": False,
            "melt_available": find_melt() is not None,
            "missing_effects": missing_effects,
            "camera_fx_catalog": list(_REQUIRED_CAMERA_FX),
            "engines_validated": engines_validated,
            "comparison_html_path": str(html_path.resolve()),
            "comparison_json_path": str(json_path.resolve()),
            "benchmark_html_path": str(html_path.resolve()),
            "planner_mode_used": planner_mode_used,
            "golden_mode": golden_mode,
            "reference_mode": reference_mode,
            "golden_reference_path": golden_reference_path,
            "golden_winner": comparison_report.get("winner", ""),
            "golden_metrics": comparison_report.get("engines", {}),
            "execution_notes": {
                engine_name: mode
                for engine_name, mode in execution_modes.items()
            },
            "decup_execution_modes": execution_modes,
            "decup_execution_mode": execution_modes.get(
                "vf_decup",
                "native",
            ),
            "effects": engine_effects,
            "shorts": shorts_state,
            "shorts_validation": shorts_validation,
            "long_validation": published_validation,
            "kdenlive": {
                "dir": str(kdenlive_dir),
                "files": kdenlive_copies,
            },
            "outputs": outputs,
            "engines": engines,
            "warnings": final_warnings,
            "errors": errors,
            "scenario": {
                "dir": str(target),
                "video": str(a_roll),
                "stem": stem,
                "synthetic": bool(use_synthetic),
                "vault_data_dir": str(vault_data_dir),
                "recipe_slug": RECIPE_SLUG,
                "profile": "balanced",
                "llm_configured": llm_configured,
                "auto_approve_clean": bool(auto_approve_clean),
                "decup_cache_dir": str(cache_dir) if cache_dir is not None else "",
                "keep_out": bool(keep_out),
            },
            "validation": {
                engine: published_validation.get(engine, {})
                for engine in ("vf_cut", "vf_decup")
            },
        }
        dashboard_path = _write_dashboard(showcase_out, report)
        report["dashboard_path"] = str(dashboard_path.resolve())
        report["outputs"]["dashboard"] = str(dashboard_path.resolve())
        _write_json_atomic(showcase_out / "showcase_report.json", report)
        return report
    finally:
        screenshot_path.unlink(missing_ok=True)
        if cache_dir is not None:
            if previous_cache_env is None:
                os.environ.pop("VF_STUDIO_VIDEO_CACHE_DIR", None)
            else:
                os.environ["VF_STUDIO_VIDEO_CACHE_DIR"] = previous_cache_env


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default="TesteRapido", help="pasta do teste")
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="força mídia sintética mesmo se houver vídeo real na pasta",
    )
    parser.add_argument(
        "--skip-melt",
        action="store_true",
        help="compatibilidade: o showcase nunca executa melt",
    )
    parser.add_argument(
        "--auto-approve-clean",
        action="store_true",
        help="promove decupagem limpa para ok sem revisão manual",
    )
    parser.add_argument(
        "--decup-cache-dir",
        default="",
        help="diretório oficial de cache de decupagem por fingerprint",
    )
    parser.add_argument(
        "--keep-out",
        action="store_true",
        help="preserva artefatos existentes fora dos alvos desta rodada",
    )
    parser.add_argument(
        "--cut-job-state",
        default="",
        help="JobState pré-revisado do vf-cut para pular decupagem",
    )
    parser.add_argument(
        "--decup-job-state",
        default="",
        help="JobState pré-revisado do vf-decoup para pular decupagem",
    )
    parser.add_argument("--workspace-root", default=str(ROOT))
    args = parser.parse_args(list(argv) if argv is not None else None)
    _ = args.skip_melt
    try:
        report = run_showcase(
            args.dir,
            synthetic=bool(args.synthetic),
            workspace_root=args.workspace_root,
            auto_approve_clean=bool(args.auto_approve_clean),
            decup_cache_dir=args.decup_cache_dir or None,
            keep_out=bool(args.keep_out),
            cut_job_state=args.cut_job_state or None,
            decup_job_state=args.decup_job_state or None,
        )
    except Exception as exc:  # noqa: BLE001 - CLI fail-closed
        code = str(getattr(exc, "code", "") or type(exc).__name__)
        payload = {
            "ok": False,
            "error_code": code,
            "error": str(exc),
            "melt_executed": False,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") is True else 1


if __name__ == "__main__":
    raise SystemExit(main())
