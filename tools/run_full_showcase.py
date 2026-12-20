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
    """Build non-overlapping Camera FX windows covering the required catalog."""
    allowed = {str(effect) for effect in allowed_effects}
    effects = [effect for effect in _REQUIRED_CAMERA_FX if effect in allowed]
    if not effects:
        return []
    margin = 0.10
    gap = 0.05
    usable = float(duration) - (margin * 2.0) - (gap * (len(effects) - 1))
    if usable <= 0.0:
        return []
    span = usable / len(effects)
    if span < 0.05:
        return []
    slots: list[dict[str, Any]] = []
    cursor = margin
    for index, effect in enumerate(effects, start=1):
        start = round(cursor, 3)
        end = round(min(float(duration), cursor + span), 3)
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
        cursor = end + gap
    return slots


def _ensure_full_showcase_plan(
    plan: Any,
    *,
    duration: float,
    recipe: Any,
    vault_enum: Any,
) -> Any:
    """Validate/replace Camera FX slots so every required effect is present."""
    from vf_core import validate_edit_plan
    from vf_core.edit_plan import CameraFxIntent

    slots = _camera_fx_catalog_slots(duration, recipe.allowed_camera_fx)
    if not slots:
        return plan
    candidate = plan.model_copy(
        update={
            "camera_fx": [
                CameraFxIntent.model_validate(item) for item in slots
            ]
        }
    )
    violations = validate_edit_plan(
        candidate,
        recipe,
        vault_enum,
        float(duration),
    )
    if violations:
        detail = "; ".join(
            f"{item.code}@{item.field_path}: {item.message}"
            for item in violations[:8]
        )
        raise ShowcaseError("showcase_camera_fx_plan_invalid", detail)
    return candidate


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
    }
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
) -> tuple[dict[str, str], list[str]]:
    from vf_core.envelope import compile_envelope_kdenlive

    shorts_dir = showcase_out / "shorts"
    projects_dir = shorts_dir / "_projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    outputs: dict[str, str] = {}
    derived_end = round(min(3.0, max(1.0, vf_cut_duration - 0.05)), 3)
    derived = _run_worker_json(
        workspace,
        "vf-shorts",
        "vf-shorts",
        [
            "create",
            "--output-dir",
            str(projects_dir),
            "--start",
            "0",
            "--end",
            str(derived_end),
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
        ],
        timeout=300.0,
    )
    if derived.get("ok") is not True:
        errors.append(
            "short_derived_failed:"
            + str(derived.get("error_code") or derived.get("error") or "unknown")
        )
    else:
        nested_job = Path(str(derived.get("job_state_path") or ""))
        target = shorts_dir / "short_derived_9x16.kdenlive"
        try:
            compile_envelope_kdenlive(nested_job, target)
            outputs["derived"] = str(target.resolve())
        except Exception as exc:  # noqa: BLE001 - fail-closed report
            errors.append(f"short_derived_compile_failed:{type(exc).__name__}")
    standalone = _run_worker_json(
        workspace,
        "vf-shorts",
        "vf-shorts",
        [
            "create",
            "--output-dir",
            str(projects_dir),
            "--start",
            "0",
            "--end",
            "3.0",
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
        ],
        timeout=300.0,
    )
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
        try:
            compile_envelope_kdenlive(nested_job, target)
            outputs["standalone"] = str(target.resolve())
        except Exception as exc:  # noqa: BLE001 - fail-closed report
            errors.append(
                f"short_standalone_compile_failed:{type(exc).__name__}"
            )
    return outputs, errors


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
        "<title>VideoFlow 0.4.0 — Showcase Dual</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:24px;"
        "background:#0f172a;color:#f8fafc;}a{color:#38bdf8;}"
        "ul{line-height:1.9;}</style></head><body>"
        "<h1>VideoFlow 0.4.0 — Showcase Dual</h1>"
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
    if showcase_out.exists():
        shutil.rmtree(showcase_out)
    showcase_out.mkdir(parents=True, exist_ok=True)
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
        if engines.get("vf_cut", {}).get("ok") is True and engines["vf_cut"].get("job_state_path"):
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
                )
                errors.extend(short_errors)
            except Exception as exc:  # noqa: BLE001 - shorts fail-closed
                errors.append(
                    f"shorts:{type(exc).__name__}: {exc}"
                )
        else:
            errors.append("shorts:vf_cut_job_missing")
        engines_validated = [
            engine
            for engine in ("vf_cut", "vf_decup")
            if engines.get(engine, {}).get("ok") is True
            and engines.get(engine, {}).get("kdenlive_valid") is True
        ]
        missing_effects: list[str] = []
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
        shorts_state = {
            "derived": str(shorts_outputs.get("derived") or ""),
            "standalone": str(shorts_outputs.get("standalone") or ""),
        }
        if not shorts_state["derived"]:
            missing_effects.append("short_derived_9x16")
        if not shorts_state["standalone"]:
            missing_effects.append("short_standalone_9x16")
        if not html_path.is_file():
            missing_effects.append("comparison_html")
        if not json_path.is_file():
            missing_effects.append("comparison_json")
        outputs = {
            "vf_cut_final": str(engines.get("vf_cut", {}).get("kdenlive_path") or ""),
            "vf_decup_final": str(
                engines.get("vf_decup", {}).get("kdenlive_path") or ""
            ),
            "comparison_html": str(html_path.resolve()),
            "comparison_json": str(json_path.resolve()),
            "golden_reference": golden_source,
            "edit_plan_seed": str(fixture_result.get("seed_plan", {}).get("path") or ""),
            "short_derived": shorts_state["derived"],
            "short_standalone": shorts_state["standalone"],
            "showcase_report": str((showcase_out / "showcase_report.json").resolve()),
        }
        ok = bool(
            not missing_effects
            and not errors
            and engines_validated == ["vf_cut", "vf_decup"]
        )
        report: dict[str, Any] = {
            "schema_version": 1,
            "ok": ok,
            "melt_executed": False,
            "melt_available": find_melt() is not None,
            "missing_effects": missing_effects,
            "camera_fx_catalog": list(_REQUIRED_CAMERA_FX),
            "engines_validated": engines_validated,
            "comparison_html_path": str(html_path.resolve()),
            "comparison_json_path": str(json_path.resolve()),
            "planner_mode_used": planner_mode_used,
            "golden_mode": golden_mode,
            "golden_reference_path": golden_source,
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
            "outputs": outputs,
            "engines": engines,
            "warnings": warnings,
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
            },
            "validation": {
                engine: engines.get(engine, {}).get("validation", {})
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
    parser.add_argument("--workspace-root", default=str(ROOT))
    args = parser.parse_args(list(argv) if argv is not None else None)
    _ = args.skip_melt
    try:
        report = run_showcase(
            args.dir,
            synthetic=bool(args.synthetic),
            workspace_root=args.workspace_root,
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
