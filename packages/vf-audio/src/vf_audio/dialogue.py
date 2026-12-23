"""Dialogue loudness measurement for mode 2b without rendering video."""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import time
import wave
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np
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
    compute_video_fingerprint,
    is_shared_cache_disabled,
    link_or_copy_file,
)
from vf_core.workspace import write_text_atomic

_DIALOGUE_MICROFADE_SEC = 0.006
_DIALOGUE_MICROFADE_VERSION = "mf6"
_PCM48K_SAMPLE_RATE = 48000
_PCM48K_CHANNELS = 2
_PCM48K_BYTES_PER_FRAME = 4
_STITCH_CHUNK_FRAMES = _PCM48K_SAMPLE_RATE * 5


def _audio_cache_root(
    source: Path,
    *,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    explicit = (
        str(shared_cache_dir).strip()
        if shared_cache_dir is not None
        else ""
    )
    if explicit:
        return Path(explicit).expanduser() / "audio_cache"
    env_value = os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
    if env_value:
        return Path(env_value).expanduser() / "audio_cache"
    return source.resolve().parent / "_vf_cache" / "audio_cache"


def _source_audio_cache_path(
    source: Path,
    *,
    fingerprint: str,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    root = _audio_cache_root(source, shared_cache_dir=shared_cache_dir)
    return root / f"source_{fingerprint[:16]}" / "source_48k.wav"


def _dialogue_cache_path(
    source: Path,
    *,
    key: str,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    root = _audio_cache_root(source, shared_cache_dir=shared_cache_dir)
    return root / f"dialogue_{key[:24]}.wav"


def _microfade_filter(duration_sec: float) -> str:
    duration = max(0.0, float(duration_sec))
    if duration <= 0.0:
        return ""
    fade = min(_DIALOGUE_MICROFADE_SEC, duration * 0.25)
    if fade <= 0.0:
        return ""
    return (
        f"afade=t=in:st=0:d={fade:.6f},"
        f"afade=t=out:st={max(0.0, duration - fade):.6f}:d={fade:.6f}"
    )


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
    fade_filter = _microfade_filter(duration_sec)
    command = [
        ffmpeg,
        "-y",
        "-ss",
        f"{max(0.0, start_sec):.6f}",
        "-t",
        f"{max(0.0, duration_sec):.6f}",
        "-i",
        str(source),
        "-vn",
    ]
    if fade_filter:
        command.extend(["-af", fade_filter])
    command.extend(
        [
            "-ac",
            str(channels),
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest),
        ]
    )
    run_ffmpeg_safe(
        command,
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
    lines = ["file '" + part.name.replace("'", "'\\''") + "'" for part in parts]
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


def _is_valid_pcm48k_wav(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        if path.stat().st_size <= 44:
            return False
        with wave.open(str(path), "rb") as reader:
            return (
                reader.getnchannels() == _PCM48K_CHANNELS
                and reader.getsampwidth() == 2
                and reader.getframerate() == _PCM48K_SAMPLE_RATE
                and reader.getnframes() > 0
            )
    except (OSError, EOFError, wave.Error):
        return False


def _extract_source_pcm48k(
    source: Path,
    work_dir: Path,
    *,
    timeout: float,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    """Extract the full source audio to PCM16 48 kHz stereo in one pass."""
    cache_path: Path | None = None
    if not is_shared_cache_disabled():
        try:
            fingerprint = compute_video_fingerprint(source)
            cache_path = _source_audio_cache_path(
                source,
                fingerprint=fingerprint,
                shared_cache_dir=shared_cache_dir,
            )
        except Exception:  # noqa: BLE001 - cache path is best-effort
            cache_path = None
    if cache_path is not None and _is_valid_pcm48k_wav(cache_path):
        return cache_path
    target_dir = cache_path.parent if cache_path is not None else work_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    temporary = target_dir / f".source_48k.{uuid4().hex}.wav"
    try:
        run_ffmpeg_safe(
            [
                find_ffmpeg(),
                "-y",
                "-i",
                str(source),
                "-vn",
                "-ac",
                str(_PCM48K_CHANNELS),
                "-ar",
                str(_PCM48K_SAMPLE_RATE),
                "-c:a",
                "pcm_s16le",
                str(temporary),
            ],
            timeout=max(1.0, float(timeout)),
            stage="vf_audio_dialogue_source_extract",
        )
        if not _is_valid_pcm48k_wav(temporary):
            raise CoreMediaError(
                "invalid_dialogue_audio",
                code="invalid_audio_asset",
            )
        if cache_path is not None:
            temporary.replace(cache_path)
            return cache_path
        target = work_dir / "source_48k.wav"
        temporary.replace(target)
        return target
    finally:
        temporary.unlink(missing_ok=True)


def _write_silence_frames(writer: wave.Wave_write, frames: int) -> None:
    remaining = max(0, int(frames))
    chunk = b"\x00" * (_STITCH_CHUNK_FRAMES * _PCM48K_BYTES_PER_FRAME)
    while remaining > 0:
        take = min(remaining, _STITCH_CHUNK_FRAMES)
        writer.writeframes(chunk[: take * _PCM48K_BYTES_PER_FRAME])
        remaining -= take


def _apply_chunk_fades(
    samples: np.ndarray,
    *,
    chunk_start: int,
    clip_samples: int,
    fade_samples: int,
) -> None:
    if fade_samples <= 0 or samples.size == 0:
        return
    chunk_end = chunk_start + samples.shape[0]
    denominator = float(max(1, fade_samples - 1))
    if chunk_start < fade_samples:
        end = min(chunk_end, fade_samples)
        count = end - chunk_start
        if count > 0:
            indices = np.arange(chunk_start, end, dtype=np.float64)
            ramp = 0.5 * (1.0 - np.cos(np.pi * indices / denominator))
            samples[:count] *= ramp[:, None]
    tail_start = clip_samples - fade_samples
    if chunk_end > tail_start:
        start = max(chunk_start, tail_start)
        count = chunk_end - start
        if count > 0:
            indices = np.arange(start, chunk_end, dtype=np.float64)
            t = (float(clip_samples - 1) - indices) / denominator
            ramp = 0.5 * (1.0 - np.cos(np.pi * np.clip(t, 0.0, 1.0)))
            offset = start - chunk_start
            samples[offset : offset + count] *= ramp[:, None]


def _write_faded_clip(
    reader: wave.Wave_read,
    writer: wave.Wave_write,
    *,
    source_start_sample: int,
    clip_samples: int,
    source_frames: int,
) -> None:
    if clip_samples <= 0:
        return
    fade_samples = min(
        int(round(_DIALOGUE_MICROFADE_SEC * _PCM48K_SAMPLE_RATE)),
        int(round(clip_samples * 0.25)),
    )
    safe_start = max(0, min(int(source_start_sample), int(source_frames)))
    reader.setpos(safe_start)
    source_position = safe_start
    written = 0
    while written < clip_samples:
        want = min(_STITCH_CHUNK_FRAMES, clip_samples - written)
        raw = b""
        if source_position < source_frames:
            raw = reader.readframes(min(want, source_frames - source_position))
        available_frames = len(raw) // _PCM48K_BYTES_PER_FRAME
        if available_frames > 0:
            samples = np.frombuffer(
                raw[: available_frames * _PCM48K_BYTES_PER_FRAME],
                dtype="<i2",
            ).reshape(available_frames, _PCM48K_CHANNELS).astype(np.float64)
            _apply_chunk_fades(
                samples,
                chunk_start=written,
                clip_samples=clip_samples,
                fade_samples=fade_samples,
            )
            encoded = np.clip(
                np.rint(samples),
                -32768.0,
                32767.0,
            ).astype("<i2")
            writer.writeframes(encoded.tobytes())
            source_position += available_frames
        missing_frames = want - available_frames
        if missing_frames > 0:
            _write_silence_frames(writer, missing_frames)
        written += want


def _stitch_clips_wav(
    source_wav: Path,
    clips: list[KdenliveClipItem],
    dest_wav: Path,
    *,
    fps_num: int,
    fps_den: int,
) -> int:
    with wave.open(str(source_wav), "rb") as reader:
        source_frames = int(reader.getnframes())
        if (
            reader.getnchannels() != _PCM48K_CHANNELS
            or reader.getsampwidth() != 2
            or reader.getframerate() != _PCM48K_SAMPLE_RATE
        ):
            raise ValueError("invalid_dialogue_source_audio")
        expected_frames = max(
            clip.timeline_in_frame + clip.duration_frames for clip in clips
        )
        expected_samples = int(
            round(expected_frames * _PCM48K_SAMPLE_RATE * fps_den / fps_num)
        )
        with wave.open(str(dest_wav), "wb") as writer:
            writer.setnchannels(_PCM48K_CHANNELS)
            writer.setsampwidth(2)
            writer.setframerate(_PCM48K_SAMPLE_RATE)
            cursor = 0
            for clip in clips:
                timeline_start = int(
                    round(
                        clip.timeline_in_frame
                        * _PCM48K_SAMPLE_RATE
                        * fps_den
                        / fps_num
                    )
                )
                timeline_end = int(
                    round(
                        (clip.timeline_in_frame + clip.duration_frames)
                        * _PCM48K_SAMPLE_RATE
                        * fps_den
                        / fps_num
                    )
                )
                if timeline_start > cursor:
                    _write_silence_frames(writer, timeline_start - cursor)
                    cursor = timeline_start
                clip_samples = max(0, timeline_end - timeline_start)
                if timeline_start < cursor:
                    trim = cursor - timeline_start
                    clip_samples = max(0, clip_samples - trim)
                    source_trim = int(
                        round(trim * fps_num / (fps_den * _PCM48K_SAMPLE_RATE))
                    )
                else:
                    source_trim = 0
                source_start = (
                    int(
                        round(
                            clip.source_in_frame
                            * _PCM48K_SAMPLE_RATE
                            * fps_den
                            / fps_num
                        )
                    )
                    + source_trim
                )
                _write_faded_clip(
                    reader,
                    writer,
                    source_start_sample=source_start,
                    clip_samples=clip_samples,
                    source_frames=source_frames,
                )
                cursor += clip_samples
            if cursor < expected_samples:
                _write_silence_frames(writer, expected_samples - cursor)
                cursor = expected_samples
            return cursor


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
        "".join(f"[a{i}]" for i in range(len(segments))) + f"concat=n={len(segments)}:v=0:a=1[out]"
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
        start_sec = clip.source_in_frame * profile.fps_den / profile.fps_num
        segments.append((start_sec, take_sec))
        remaining -= take_sec
    if not segments:
        return _skipped_result()

    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="vf_audio_dialogue_") as raw_dir:
            work_dir = Path(raw_dir)
            parts: list[Path] = []
            for group_start in range(0, len(segments), 16):
                group = segments[group_start : group_start + 16]
                part = work_dir / f"group{group_start // 16}.wav"
                _extract_segments_batch(ffmpeg, source, group, part, work_dir)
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


def build_normalized_dialogue_wav(
    base_timeline: BaseTimeline,
    dest_wav_path: Path,
    *,
    target_lufs: float = -16.0,
    true_peak_dbtp: float = -1.5,
    timeout_sec: float | None = None,
    voice_polish: str = "clean",
    shared_cache_dir: str | Path | None = None,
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
    expected_frames = max(clip.timeline_in_frame + clip.duration_frames for clip in clips)
    expected_duration = expected_frames * profile.fps_den / profile.fps_num
    dest = Path(dest_wav_path).expanduser()
    if dest.suffix.lower() != ".wav":
        dest = dest.with_suffix(".wav")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _cache_path: Path | None = None
    if not is_shared_cache_disabled():
        try:
            _fingerprint = compute_video_fingerprint(source)
            _source_size = int(source.stat().st_size)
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
                        _source_size,
                        _DIALOGUE_MICROFADE_VERSION,
                    ],
                    ensure_ascii=False,
                ).encode("utf-8")
            ).hexdigest()
            _cache_path = _dialogue_cache_path(
                source,
                key=_timeline_key,
                shared_cache_dir=shared_cache_dir,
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
            link_or_copy_file(_cache_path, dest)
            _sidecar = _cache_path.with_suffix(".json")
            _measured: float | None = None
            _measured_tp: float | None = None
            if _sidecar.is_file():
                try:
                    _meta = json.loads(_sidecar.read_text(encoding="utf-8-sig"))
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

    temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}.wav")
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="vf_audio_dialogue_norm_") as raw_dir:
            work_dir = Path(raw_dir)
            progress.update(
                0,
                f"extracting source audio for {len(clips)} clips",
            )
            if len(clips) == 1:
                clip = clips[0]
                part = work_dir / "part0.wav"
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
                    channels=_PCM48K_CHANNELS,
                    timeout=_remaining(),
                )
                stitched = part
            else:
                source_wav = _extract_source_pcm48k(
                    source,
                    work_dir,
                    timeout=_remaining(),
                    shared_cache_dir=shared_cache_dir,
                )
                progress.update(
                    len(clips),
                    "stitching dialogue clips in memory",
                )
                _remaining()
                stitched = work_dir / "stitched.wav"
                _stitch_clips_wav(
                    source_wav,
                    clips,
                    stitched,
                    fps_num=profile.fps_num,
                    fps_den=profile.fps_den,
                )
            _remaining()
            progress.update(len(clips), "normalizing dialogue")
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
            link_or_copy_file(dest, _cache_path)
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
