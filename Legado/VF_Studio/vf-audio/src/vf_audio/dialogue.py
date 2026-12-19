"""Dialogue loudness measurement for mode 2b without rendering video."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import tempfile
import time
import wave
from pathlib import Path
from typing import Any
from uuid import uuid4

from vf_core.audio import measure_loudness, normalize_loudness_2pass
from vf_core.envelope import BaseTimeline
from vf_core.ffmpeg import (
    CoreMediaError,
    build_filter_complex_args,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import KdenliveClipItem
from vf_core.progress import TaskProgress, compute_task_timeout
from vf_core.video_cache import (
    audio_cache_path,
    compute_video_fingerprint,
    is_shared_cache_disabled,
)
from vf_core.workspace import write_text_atomic


def _skipped_result() -> dict[str, Any]:
    return {
        "measured_lufs": None,
        "true_peak_dbtp": None,
        "dialogue_gain_db": 0.0,
        "skipped": True,
    }


def _extract_segment(
    ffmpeg: str,
    source: Path,
    dest: Path,
    *,
    start_sec: float,
    duration_sec: float,
    channels: int = 1,
    timeout: float = 120.0,
) -> None:
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{max(0.0, start_sec):.6f}",
            "-t",
            f"{max(0.0, duration_sec):.6f}",
            "-i",
            str(source),
            "-vn",
            "-ac",
            str(channels),
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout=float(timeout),
        stage="vf_audio_dialogue_extract",
    )


def _concat_segments(
    ffmpeg: str,
    parts: list[Path],
    dest: Path,
    work_dir: Path,
    *,
    timeout: float = 120.0,
) -> Path:
    if len(parts) == 1:
        return parts[0]
    list_path = work_dir / "concat.txt"
    lines = [
        "file '" + part.name.replace("'", "'\\''") + "'"
        for part in parts
    ]
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout=float(timeout),
        stage="vf_audio_dialogue_concat",
    )
    return dest


def _extract_batch(
    ffmpeg: str,
    source: Path,
    batch: list[KdenliveClipItem],
    dest: Path,
    *,
    fps_num: int,
    fps_den: int,
    work_dir: Path,
    timeout: float = 600.0,
) -> Path:
    """Extract up to 16 A1 clips (with internal silences) in one spawn."""
    inputs: list[str] = [ffmpeg, "-y", "-i", str(source)]
    segments: list[tuple[int, float | None, float]] = []
    cursor_frame = batch[0].timeline_in_frame
    gap_input = 1
    for gap_position, clip in enumerate(batch):
        gap_frames = clip.timeline_in_frame - cursor_frame
        if gap_frames > 0:
            gap_sec = gap_frames * fps_den / fps_num
            silence_path = work_dir / f"batchgap{gap_position}.wav"
            _write_silence(silence_path, duration_sec=gap_sec)
            inputs += ["-i", str(silence_path)]
            segments.append((gap_input, None, gap_sec))
            gap_input += 1
        start_sec = clip.source_in_frame * fps_den / fps_num
        end_sec = start_sec + clip.duration_frames * fps_den / fps_num
        segments.append((0, start_sec, end_sec))
        cursor_frame = clip.timeline_in_frame + clip.duration_frames
    graph_parts: list[str] = []
    for index, (input_index, start_sec, end_sec) in enumerate(segments):
        if start_sec is None:
            graph_parts.append(
                f"[{input_index}:a]asetpts=PTS-STARTPTS[a{index}]"
            )
        else:
            graph_parts.append(
                f"[0:a]atrim=start={start_sec:.6f}:end={end_sec:.6f},"
                f"asetpts=PTS-STARTPTS[a{index}]"
            )
    graph_parts.append(
        "".join(f"[a{index}]" for index in range(len(segments)))
        + f"concat=n={len(segments)}:v=0:a=1[out]"
    )
    command = [
        *inputs,
        *build_filter_complex_args(
            ";".join(graph_parts),
            work_dir,
            f"filter_{dest.stem}.txt",
        ),
        "-map",
        "[out]",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-c:a",
        "pcm_s16le",
        str(dest),
    ]
    run_ffmpeg_safe(
        command,
        timeout=float(timeout),
        stage="vf_audio_dialogue_batch_extract",
    )
    return dest


def _extract_segments_batch(
    ffmpeg: str,
    source: Path,
    segments: list[tuple[float, float]],
    dest: Path,
    work_dir: Path,
) -> Path:
    """Extract up to 16 (start, duration) slices in one ffmpeg spawn."""
    graph_parts: list[str] = []
    for index, (start_sec, duration_sec) in enumerate(segments):
        graph_parts.append(
            f"[0:a]atrim=start={max(0.0, start_sec):.6f}:"
            f"end={max(0.0, start_sec) + max(0.0, duration_sec):.6f},"
            f"asetpts=PTS-STARTPTS[a{index}]"
        )
    graph_parts.append(
        "".join(f"[a{i}]" for i in range(len(segments)))
        + f"concat=n={len(segments)}:v=0:a=1[out]"
    )
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            *build_filter_complex_args(
                ";".join(graph_parts),
                work_dir,
                f"filter_{dest.stem}.txt",
            ),
            "-map",
            "[out]",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout=600.0,
        stage="vf_audio_dialogue_batch_extract",
    )
    return dest

def measure_dialogue_gain_db(
    base_timeline: BaseTimeline,
    *,
    target_lufs: float = -16.0,
    true_peak_cap_dbtp: float = -1.5,
    max_sample_sec: float = 90.0,
) -> dict[str, Any]:
    """Measure A1 dialogue loudness and return a safe clamped gain."""
    audio_track = next(
        (track for track in base_timeline.tracks if track.kind == "audio"),
        None,
    )
    if audio_track is None or not audio_track.clips:
        return _skipped_result()
    if max_sample_sec <= 0:
        return _skipped_result()
    source = Path(base_timeline.source_video).expanduser()
    if not source.is_absolute():
        source = (Path.cwd() / source).resolve()
    if not source.is_file():
        return _skipped_result()
    try:
        probe = probe_media(source)
    except CoreMediaError:
        return _skipped_result()
    if not probe.has_audio:
        return _skipped_result()

    profile = base_timeline.profile
    segments: list[tuple[float, float]] = []
    remaining = float(max_sample_sec)
    for clip in audio_track.clips:
        if remaining <= 0:
            break
        take_frames = min(
            clip.duration_frames,
            max(
                1,
                int(round(remaining * profile.fps_num / profile.fps_den)),
            ),
        )
        take_sec = take_frames * profile.fps_den / profile.fps_num
        start_sec = (
            clip.source_in_frame * profile.fps_den / profile.fps_num
        )
        segments.append((start_sec, take_sec))
        remaining -= take_sec
    if not segments:
        return _skipped_result()

    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(
            prefix="vf_audio_dialogue_"
        ) as raw_dir:
            work_dir = Path(raw_dir)
            parts: list[Path] = []
            for group_start in range(0, len(segments), 16):
                group = segments[group_start : group_start + 16]
                part = work_dir / f"group{group_start // 16}.wav"
                _extract_segments_batch(
                    ffmpeg, source, group, part, work_dir
                )
                parts.append(part)
            combined = _concat_segments(
                ffmpeg,
                parts,
                work_dir / "combined.wav",
                work_dir,
            )
            measured_lufs, true_peak_dbtp = measure_loudness(combined)
    except (CoreMediaError, OSError):
        return _skipped_result()

    if not (math.isfinite(measured_lufs) and math.isfinite(true_peak_dbtp)):
        return _skipped_result()
    raw_gain = target_lufs - measured_lufs
    peak_headroom = true_peak_cap_dbtp - true_peak_dbtp
    applied_gain_db = round(
        max(-12.0, min(18.0, raw_gain, peak_headroom)),
        2,
    )
    return {
        "measured_lufs": round(measured_lufs, 2),
        "true_peak_dbtp": round(true_peak_dbtp, 2),
        "dialogue_gain_db": applied_gain_db,
        "skipped": False,
        "target_lufs": target_lufs,
        "sampled_sec": round(
            sum(duration for _start, duration in segments),
            3,
        ),
    }


def _write_silence(dest: Path, *, duration_sec: float) -> None:
    total_samples = max(0, int(round(duration_sec * 48000)))
    chunk_seconds = 1.0
    chunk = b"\x00\x00" * int(48000 * chunk_seconds * 2)
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(48000)
        remaining = total_samples
        while remaining > 0:
            take = min(remaining, 48000)
            frames_to_write = chunk if take == 48000 else b"\x00\x00" * take * 2
            handle.writeframes(frames_to_write)
            remaining -= take


def build_normalized_dialogue_wav(
    base_timeline: BaseTimeline,
    dest_wav_path: Path,
    *,
    target_lufs: float = -16.0,
    true_peak_dbtp: float = -1.5,
    timeout_sec: float | None = None,
    voice_polish: str = "clean",
) -> dict[str, Any]:
    """Stitch the full A1 audio in frame sync and normalize it.

    Every A1 clip is extracted (audio only, stereo 48 kHz) at its exact
    source position, gaps become exact silence, the parts are
    concatenated and normalized with the two-pass loudnorm to
    ``target_lufs`` / ``true_peak_dbtp`` written atomically to dest.
    """
    audio_track = next(
        (track for track in base_timeline.tracks if track.kind == "audio"),
        None,
    )
    if audio_track is None or not audio_track.clips:
        raise ValueError("dialogue_track_missing")
    source = Path(base_timeline.source_video).expanduser()
    if not source.is_absolute():
        source = (Path.cwd() / source).resolve()
    if not source.is_file():
        raise FileNotFoundError("audio_asset_missing")
    try:
        source_probe = probe_media(source)
    except CoreMediaError as exc:
        raise ValueError("invalid_dialogue_audio") from exc
    if not source_probe.has_audio:
        raise ValueError("dialogue_audio_missing")

    profile = base_timeline.profile
    clips = sorted(
        audio_track.clips,
        key=lambda clip: clip.timeline_in_frame,
    )
    expected_frames = max(
        clip.timeline_in_frame + clip.duration_frames for clip in clips
    )
    expected_duration = (
        expected_frames * profile.fps_den / profile.fps_num
    )
    dest = Path(dest_wav_path).expanduser()
    if dest.suffix.lower() != ".wav":
        dest = dest.with_suffix(".wav")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _cache_path: Path | None = None
    if not is_shared_cache_disabled():
        try:
            _fingerprint = compute_video_fingerprint(source)
            _timeline_key = hashlib.sha256(
                json.dumps(
                    [
                        [
                            [
                                clip.timeline_in_frame,
                                clip.source_in_frame,
                                clip.duration_frames,
                            ]
                            for clip in clips
                        ],
                        voice_polish,
                        float(target_lufs),
                        float(true_peak_dbtp),
                        _fingerprint,
                    ],
                    ensure_ascii=False,
                ).encode("utf-8")
            ).hexdigest()
            _cache_path = audio_cache_path(
                source, f"dialogue_{_timeline_key[:24]}"
            )
        except Exception:  # noqa: BLE001 - cache is best-effort
            _cache_path = None
    if _cache_path is not None and _cache_path.is_file():
        try:
            _cached_probe = probe_media(_cache_path)
        except CoreMediaError:
            _cached_probe = None
        if (
            _cached_probe is not None
            and _cached_probe.has_audio
            and abs(_cached_probe.duration_sec - expected_duration) <= 0.15
        ):
            shutil.copy2(_cache_path, dest)
            _sidecar = _cache_path.with_suffix(".json")
            _measured: float | None = None
            _measured_tp: float | None = None
            if _sidecar.is_file():
                try:
                    _meta = json.loads(
                        _sidecar.read_text(encoding="utf-8-sig")
                    )
                    _measured = _meta.get("measured_lufs")
                    _measured_tp = _meta.get("true_peak_dbtp")
                except (OSError, ValueError, json.JSONDecodeError):
                    _measured = None
            if _measured is None:
                try:
                    _measured, _measured_tp = measure_loudness(dest)
                except CoreMediaError:
                    _measured, _measured_tp = None, None
            _final_probe = probe_media(dest)
            return {
                "path": str(dest.resolve()),
                "duration_sec": _final_probe.duration_sec,
                "expected_duration_sec": round(expected_duration, 3),
                "sample_rate": _final_probe.sample_rate,
                "channels": _final_probe.channels,
                "measured_lufs": _measured,
                "true_peak_dbtp": _measured_tp,
                "target_lufs": target_lufs,
                "voice_polish": voice_polish,
            }
    total_timeout = (
        float(timeout_sec)
        if timeout_sec is not None
        else compute_task_timeout(
            expected_duration,
            base_sec=120.0,
            per_unit_sec=2.0,
            max_sec=1800.0,
        )
    )
    deadline = time.monotonic() + total_timeout
    progress = TaskProgress(
        dest.parent,
        "dialogue_normalize",
        len(clips),
    )
    progress.update(0, "dialogue_normalize_start")

    def _remaining() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("dialogue_normalize_timeout")
        return remaining

    temporary = dest.with_name(
        f"{dest.stem}.tmp.{uuid4().hex}.wav"
    )
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(
            prefix="vf_audio_dialogue_norm_"
        ) as raw_dir:
            work_dir = Path(raw_dir)
            parts: list[Path] = []
            cursor_frame = 0
            batch_start = 0
            while batch_start < len(clips):
                _remaining()
                progress.update(
                    batch_start,
                    f"extracting clips {batch_start + 1}-"
                    f"{min(len(clips), batch_start + 16)} of {len(clips)}",
                )
                batch = clips[batch_start : batch_start + 16]
                gap_frames = batch[0].timeline_in_frame - cursor_frame
                if gap_frames > 0:
                    silence = work_dir / f"silence{batch_start}.wav"
                    _write_silence(
                        silence,
                        duration_sec=(
                            gap_frames
                            * profile.fps_den
                            / profile.fps_num
                        ),
                    )
                    parts.append(silence)
                if len(batch) == 1:
                    clip = batch[0]
                    part = work_dir / f"part{batch_start}.wav"
                    _extract_segment(
                        ffmpeg,
                        source,
                        part,
                        start_sec=(
                            clip.source_in_frame
                            * profile.fps_den
                            / profile.fps_num
                        ),
                        duration_sec=(
                            clip.duration_frames
                            * profile.fps_den
                            / profile.fps_num
                        ),
                        channels=2,
                        timeout=_remaining(),
                    )
                else:
                    part = _extract_batch(
                        ffmpeg,
                        source,
                        batch,
                        work_dir / f"batch{batch_start}.wav",
                        fps_num=profile.fps_num,
                        fps_den=profile.fps_den,
                        work_dir=work_dir,
                        timeout=_remaining(),
                    )
                parts.append(part)
                cursor_frame = (
                    batch[-1].timeline_in_frame
                    + batch[-1].duration_frames
                )
                batch_start += len(batch)
            _remaining()
            progress.update(len(clips), "normalizing dialogue")
            stitched = _concat_segments(
                ffmpeg,
                parts,
                work_dir / "stitched.wav",
                work_dir,
                timeout=_remaining(),
            )
            _remaining()
            polish_graphs = {
                "clean": (
                    "highpass=f=80,"
                    "acompressor=threshold=-20dB:ratio=2.0:"
                    "attack=12:release=120:makeup=1"
                ),
                "broadcast": (
                    "highpass=f=85,afftdn=nf=-25,"
                    "acompressor=threshold=-18dB:ratio=2.5:"
                    "attack=10:release=110:makeup=2,"
                    "alimiter=limit=-1.5dB"
                ),
            }
            polish_graph = ""
            if voice_polish != "off":
                if voice_polish not in polish_graphs:
                    raise ValueError("invalid_voice_polish")
                polish_graph = polish_graphs[voice_polish]
            # Fused polish+loudnorm via the shared core implementation:
            # the polish graph runs inside both loudnorm passes as
            # pre_filter (no intermediate polished.wav round-trip and
            # no manual loudnorm stderr JSON parsing here).
            normalize_loudness_2pass(
                stitched,
                temporary,
                target_lufs=float(target_lufs),
                true_peak_dbtp=float(true_peak_dbtp),
                sample_rate=48000,
                pre_filter=polish_graph,
            )
        probe = probe_media(temporary)
        if not probe.has_audio or probe.duration_sec <= 0:
            raise ValueError("invalid_dialogue_audio")
        if abs(probe.duration_sec - expected_duration) > 0.25:
            raise ValueError("dialogue_wav_duration_mismatch")
        temporary.replace(dest)
        if _cache_path is not None:
            _cache_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, _cache_path)
            _measured_final, _tp_final = measure_loudness(dest)
            write_text_atomic(
                _cache_path.with_suffix(".json"),
                json.dumps(
                    {
                        "measured_lufs": round(float(_measured_final), 2),
                        "true_peak_dbtp": round(float(_tp_final), 2),
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n",
            )
        progress.done("dialogue_normalize_done")
    except CoreMediaError as exc:
        raise ValueError("invalid_dialogue_audio") from exc
    finally:
        temporary.unlink(missing_ok=True)
    final_probe = probe_media(dest)
    try:
        measured_lufs, measured_tp = measure_loudness(dest)
    except CoreMediaError:
        measured_lufs, measured_tp = None, None
    return {
        "path": str(dest.resolve()),
        "duration_sec": final_probe.duration_sec,
        "expected_duration_sec": round(expected_duration, 3),
        "sample_rate": final_probe.sample_rate,
        "channels": final_probe.channels,
        "measured_lufs": (
            round(measured_lufs, 2)
            if measured_lufs is not None and math.isfinite(measured_lufs)
            else None
        ),
        "true_peak_dbtp": (
            round(measured_tp, 2)
            if measured_tp is not None and math.isfinite(measured_tp)
            else None
        ),
        "target_lufs": target_lufs,
        "voice_polish": voice_polish,
    }
