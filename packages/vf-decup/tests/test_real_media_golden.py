"""Opt-in golden smoke against real speech media and real ASR/MMS models."""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import wave
from pathlib import Path
from typing import Any

import pytest
from vf_core.contracts import (
    AudioEnvelope,
    EditedTranscript,
    JobState,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import validate_kdenlive_file
from vf_core.melt import find_melt

from vf_decup import __version__, mcp_server, models
from vf_decup.media import probe_media

VRAM_LIMIT_BYTES = int(10.5 * 1024**3)
_MEDIA_SUFFIXES = {
    ".mp4",
    ".mkv",
    ".mov",
    ".webm",
    ".m4v",
    ".wav",
    ".mp3",
    ".m4a",
}
_SYNTHETIC_PAUSES_SEC = (0.8, 1.5)


def _invoke(tool: Any, **kwargs: Any) -> dict[str, Any]:
    fn = getattr(tool, "fn", tool)
    result = fn(**kwargs)
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    assert isinstance(result, dict)
    return result


def _find_teste_rapido_media() -> Path | None:
    candidates: list[Path] = []
    repo_root = Path(__file__).resolve().parents[1]
    for base in (Path.cwd() / "TesteRapido", repo_root / "TesteRapido"):
        if not base.is_dir():
            continue
        candidates.extend(
            sorted(
                path
                for path in base.rglob("*")
                if path.is_file() and path.suffix.casefold() in _MEDIA_SUFFIXES
            )
        )
        if candidates:
            return candidates[0].resolve()
    return None


def _ffmpeg_has_flite() -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return False
    try:
        completed = subprocess.run(
            [ffmpeg, "-hide_banner", "-filters"],
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return False
    return re.search(r"(?m)^\s*[A-Z.]+\s+flite\s+", completed.stdout) is not None


def _run_ffmpeg(args: list[str]) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.fail(
            "FFmpeg nao encontrado para gerar a midia golden sintetica. "
            "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4> ou instale o FFmpeg."
        )
    try:
        subprocess.run(
            [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args],
            check=True,
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError as exc:
        pytest.fail(
            "Falha ao gerar a midia golden sintetica via FFmpeg/flite: "
            f"{exc.stderr.strip() or exc}. "
            "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4> para usar uma midia real."
        )


def _write_silence_wav(path: Path, seconds: float, *, rate: int = 48000) -> None:
    frames = int(round(seconds * rate))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x00" * frames)


def _read_wav_pcm(path: Path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    if channels != 1 or width != 2 or rate != 48000:
        pytest.fail(
            "WAV sintetico do golden precisa ser mono 16-bit 48 kHz "
            f"(got channels={channels}, width={width}, rate={rate})."
        )
    return frames, rate


def _generate_synthetic_video(output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None or not _ffmpeg_has_flite():
        pytest.fail(
            "FFmpeg sem o filtro flite para gerar fala sintetica e "
            "VF_DECUP_GOLDEN_VIDEO nao definido. "
            "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4> ou use um FFmpeg "
            "compilado com libflite."
        )
    with tempfile.TemporaryDirectory(
        prefix="vf_decup-golden-",
        dir=str(output_path.parent),
    ) as temp_dir:
        temp = Path(temp_dir)
        speech_one = temp / "speech1.wav"
        speech_two = temp / "speech2.wav"
        _run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                "flite=text='Golden media validation begins now.':voice=slt",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(speech_one),
            ]
        )
        _run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                "flite=text='Second phrase confirms alignment end.':voice=slt",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-c:a",
                "pcm_s16le",
                str(speech_two),
            ]
        )
        silence_short = temp / "silence_short.wav"
        silence_long = temp / "silence_long.wav"
        _write_silence_wav(silence_short, _SYNTHETIC_PAUSES_SEC[0])
        _write_silence_wav(silence_long, _SYNTHETIC_PAUSES_SEC[1])
        one, rate = _read_wav_pcm(speech_one)
        two, _rate_two = _read_wav_pcm(speech_two)
        short, _short_rate = _read_wav_pcm(silence_short)
        long, _long_rate = _read_wav_pcm(silence_long)
        combined = temp / "combined.wav"
        with wave.open(str(combined), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(rate)
            handle.writeframes(one + short + two + long)
        duration_sec = (len(one) + len(short) + len(two) + len(long)) / (
            2 * rate
        )
        _run_ffmpeg(
            [
                "-f",
                "lavfi",
                "-i",
                f"color=c=black:s=320x180:r=30:d={duration_sec:.3f}",
                "-i",
                str(combined),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "96k",
                "-shortest",
                str(output_path),
            ]
        )
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        pytest.fail(
            "Midia golden sintetica nao foi gerada. "
            "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>."
        )
    return output_path.resolve()


def _resolve_golden_media(
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> tuple[Path, str]:
    env_value = os.environ.get("VF_DECUP_GOLDEN_VIDEO", "").strip()
    markexpr = str(getattr(request.config.option, "markexpr", "") or "")
    normalized = markexpr.replace(" ", "")
    explicitly_selected = (
        "real_media" in normalized and "notreal_media" not in normalized
    )
    if env_value:
        candidate = Path(env_value).expanduser()
        if not candidate.is_file():
            message = (
                f"VF_DECUP_GOLDEN_VIDEO aponta para arquivo inexistente: "
                f"{candidate}. Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>."
            )
            if explicitly_selected:
                pytest.fail(message)
            pytest.skip(message)
        return candidate.resolve(), "env"

    if not explicitly_selected:
        pytest.skip(
            "Golden real_media e opt-in: rode `uv run pytest -m real_media -s` "
            "ou defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4>."
        )

    if _ffmpeg_has_flite():
        return (
            _generate_synthetic_video(tmp_path / "golden_synthetic.mp4"),
            "flite",
        )
    sample = _find_teste_rapido_media()
    if sample is not None:
        return sample, "TesteRapido"
    pytest.fail(
        "FFmpeg sem filtro flite e nenhuma amostra em TesteRapido/. "
        "Defina VF_DECUP_GOLDEN_VIDEO=<caminho.mp4> ou use um FFmpeg com "
        "libflite para gerar a fala sintetica do golden smoke."
    )


def _validate_state_artifacts(state_dir: Path) -> int:
    assert state_dir.is_dir(), f"_dados/state ausente: {state_dir}"
    validators: dict[str, Any] = {
        "_job_state.json": JobState,
        "_base_timeline.json": BaseTimeline,
        "_edited_transcript.json": EditedTranscript,
        "_source_transcript.json": EditedTranscript,
        "_audio_envelope.json": AudioEnvelope,
    }
    validated = 0
    for suffix, model_type in validators.items():
        matches = sorted(state_dir.glob(f"*{suffix}"))
        assert len(matches) == 1, (
            f"artefato vf_core esperado {suffix} em {state_dir}: {matches}"
        )
        model_type.model_validate_json(
            matches[0].read_text(encoding="utf-8-sig")
        )
        validated += 1
    return validated


@pytest.mark.real_media
def test_real_media_golden_smoke(
    tmp_path: Path,
    request: pytest.FixtureRequest,
) -> None:
    media_path, source_kind = _resolve_golden_media(tmp_path, request)
    work = tmp_path / "golden_work"
    output = tmp_path / "golden_output"
    assert __version__ == "0.5.0"
    print(
        f"\n[real_media] version={__version__} fonte={source_kind} "
        f"midia={media_path}"
    )

    health_started = time.perf_counter()
    health = _invoke(mcp_server.cut_health, work_dir=str(work))
    health_elapsed = time.perf_counter() - health_started
    assert health.get("ok") is True, health
    assert health.get("package_version") == "0.5.0", health
    assert health.get("vad_ok") is True, health
    aligner_info = health.get("aligner")
    assert isinstance(aligner_info, dict), health
    assert aligner_info.get("forward_ok") is True, aligner_info
    print(f"[real_media] health={health_elapsed:.3f}s")

    try:
        import torch
    except ImportError:
        torch = None
    if torch is not None and torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()

    language = os.environ.get("VF_DECUP_GOLDEN_LANGUAGE") or (
        "en" if source_kind == "flite" else "pt"
    )
    model_size = os.environ.get("VF_DECUP_GOLDEN_MODEL") or "large-v3"
    run_started = time.perf_counter()
    run_payload = _invoke(
        mcp_server.decup_run,
        video_path=str(media_path),
        work_dir=str(work),
        output_dir=str(output),
        language=language,
        model_size=model_size,
        word_gap_ms=40,
        sentence_gap_ms=110,
        min_cut_silence_ms=180,
        targets=["kdenlive"],
        verify=True,
        full_verify=False,
    )
    run_elapsed = time.perf_counter() - run_started
    assert run_payload.get("ok") is True, run_payload
    assert run_payload.get("protocol_version") == "2.0", run_payload
    assert run_payload.get("status") == "ok", run_payload
    assert run_payload.get("stage_stopped") is None, run_payload
    analyzed = run_payload.get("analyze")
    assert isinstance(analyzed, dict), run_payload
    assert analyzed.get("ok") is True, analyzed
    device_used = str(analyzed.get("device_used") or "").strip()
    assert device_used, analyzed
    peak_vram_gib: float | None = None
    if torch is not None and torch.cuda.is_available():
        peak_bytes = int(torch.cuda.max_memory_allocated())
        peak_vram_gib = peak_bytes / (1024**3)
        assert peak_bytes < VRAM_LIMIT_BYTES, (
            f"Pico de VRAM {peak_vram_gib:.2f} GiB >= limite 10.5 GiB"
        )
    print(
        f"[real_media] run={run_elapsed:.3f}s device={device_used} "
        f"peak_vram={peak_vram_gib if peak_vram_gib is not None else 'n/a'}"
    )

    graph = models.WordGraph.model_validate_json(
        (work / "word_graph.json").read_text(encoding="utf-8-sig")
    )
    assert graph.version == "0.5"
    analysis_cache = json.loads(
        (work / "analysis_cache.json").read_text(encoding="utf-8-sig")
    )
    assert analysis_cache.get("version") == "0.5.0", analysis_cache
    aligned_payload = json.loads(
        (work / "aligned_words.json").read_text(encoding="utf-8-sig")
    )
    assert aligned_payload.get("version") == mcp_server.aligner.ALIGNER_CACHE_VERSION
    entries = aligned_payload.get("entries")
    assert isinstance(entries, dict), aligned_payload
    speech_clip_ids = {
        clip.clip_id for clip in graph.clips if clip.kind == "speech"
    }
    speech_ids_with_words = {
        word.clip_id for word in graph.words if word.clip_id in speech_clip_ids
    }
    assert speech_ids_with_words, (graph.clips, graph.words)
    assert set(entries) == {
        str(clip_id) for clip_id in speech_ids_with_words
    }, entries
    for clip_id_text, items in entries.items():
        clip_id = int(clip_id_text)
        clip_words = [word for word in graph.words if word.clip_id == clip_id]
        assert isinstance(items, list) and items, entries
        assert [item["index"] for item in items] == [
            word.word_id for word in clip_words
        ]
        for item, word in zip(items, clip_words, strict=True):
            assert item["text"] == word.text
            assert item["start_sample"] == word.acoustic_start_sample
            assert item["end_sample"] == word.acoustic_end_sample
    print(
        f"[real_media] aligned_words={len(entries)} clip(s) "
        f"words={len(graph.words)}"
    )

    compact = _invoke(
        mcp_server.cut_transcript,
        work_dir=str(work),
        compact=True,
    )
    assert compact.get("ok") is True, compact
    assert compact.get("read_progress", {}).get("complete") is True, compact
    assert compact.get("clips"), compact
    for item in compact["clips"]:
        assert "w0" in item and "w1" in item, item

    reviewed = _invoke(
        mcp_server.decup_review,
        work_dir=str(work),
        include_clean_words=True,
    )
    assert reviewed.get("ok") is True, reviewed
    assert reviewed.get("protocol_version") == "2.0", reviewed
    assert reviewed.get("total_clips") == len(graph.clips), reviewed
    assert reviewed.get("total_words") == len(graph.words), reviewed
    assert reviewed.get("read_progress", {}).get("complete") is True, reviewed
    review_clips = reviewed.get("clips")
    assert isinstance(review_clips, list) and review_clips, reviewed
    for clip in review_clips:
        assert {
            "id",
            "kind",
            "t0",
            "t1",
            "w0",
            "w1",
            "text",
            "flags",
            "rg",
        } <= set(clip), clip
        if clip["kind"] == "speech":
            words = clip.get("words")
            assert isinstance(words, list) and words, clip
            assert all(
                isinstance(word.get("word_id"), int) and word.get("word")
                for word in words
            ), clip
    print(
        f"[real_media] review clips={reviewed.get('total_clips')} "
        f"candidates={len(reviewed.get('editorial_candidates') or [])}"
    )

    planned = run_payload.get("plan")
    assert isinstance(planned, dict), run_payload
    assert planned.get("ok") is True, planned
    assert planned.get("protocol_version") == "2.0", planned
    assert planned.get("verify_passed") is True, planned
    verify_summary = planned.get("verify_summary")
    assert isinstance(verify_summary, dict), planned
    dead_count = int(verify_summary.get("dead_silences_count", -1))
    assert dead_count == 0, verify_summary
    plan = models.CutPlan.model_validate_json(
        (work / "cut_plan.json").read_text(encoding="utf-8-sig")
    )
    assert plan.version == "0.5"
    assert plan.spacing.word_gap_ms == 40
    assert plan.spacing.sentence_gap_ms == 110
    print(
        f"[real_media] plan edited={plan.edited_duration_sec:.3f}s "
        f"segments={len(plan.segments)} dead_silences={dead_count}"
    )

    exported = run_payload.get("export")
    assert isinstance(exported, dict), run_payload
    assert exported.get("ok") is True, exported
    kdenlive_path = Path(str(exported.get("kdenlive_final_path") or ""))
    assert kdenlive_path.is_file(), exported
    kdenlive_report = validate_kdenlive_file(kdenlive_path)
    assert int(kdenlive_report.get("video_clips", 0)) >= 1
    state_dir = output / "_dados" / "state"
    validated_artifacts = _validate_state_artifacts(state_dir)
    assert validated_artifacts == 5
    print(
        f"[real_media] export kdenlive={kdenlive_path.name} "
        f"vf_core_artifacts={validated_artifacts}"
    )

    if find_melt() is not None:
        melt_started = time.perf_counter()
        preview = _invoke(
            mcp_server.cut_export,
            work_dir=str(work),
            output_dir=str(output),
            targets=["preview"],
        )
        melt_elapsed = time.perf_counter() - melt_started
        assert preview.get("ok") is True, preview
        preview_item = next(
            (
                item
                for item in preview.get("outputs", [])
                if isinstance(item, dict) and item.get("target") == "preview"
            ),
            None,
        )
        assert isinstance(preview_item, dict), preview
        assert preview_item.get("valid") is True, preview_item
        preview_path = Path(str(preview_item.get("path") or ""))
        assert preview_path.is_file(), preview_item
        preview_info = probe_media(preview_path)
        assert preview_info.has_audio is True, preview_info
        assert preview_info.width > 0 and preview_info.height > 0
        source_fps = plan.media.fps_num / plan.media.fps_den
        tolerance_sec = max(0.25, 2.0 / source_fps)
        assert abs(preview_info.duration_sec - plan.edited_duration_sec) <= (
            tolerance_sec
        )
        expected_frames = int(preview_item.get("expected_frames") or 0)
        if expected_frames > 0:
            assert abs(preview_info.total_frames - expected_frames) <= 2
        print(f"[real_media] preview_melt={melt_elapsed:.3f}s")
    else:
        print("[real_media] melt ausente; render preview opt-in nao executado")
