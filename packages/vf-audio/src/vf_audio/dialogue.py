"""Dialogue loudness measurement for mode 2b without rendering video."""

from __future__ import annotations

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
from vf_core.artifact_cache import compute_artifact_key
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
_STITCH_MICROFADE_SEC = 0.005
_STITCH_CHUNK_FRAMES = 65536
_DIALOGUE_MICROFADE_VERSION = "lin5"
_PCM48K_SAMPLE_RATE = 48000
_PCM48K_CHANNELS = 2
_FAST_DIALOGUE_THRESHOLD_SEC = 120.0
_FAST_LUFS_NFFT = 16384
_FAST_LUFS_OVERLAP = 1024
_FAST_LUFS_BLOCK_SEC = 0.4
_FAST_LUFS_STEP_SEC = 0.1


def _prepared_audio_cache_root(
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
        return Path(explicit).expanduser() / "prepared_audio"
    env_value = (
        os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
        or os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
    )
    if env_value:
        return Path(env_value).expanduser() / "prepared_audio"
    return source.resolve().parent / "_vf_cache" / "prepared_audio"


def _audio_cache_root(
    source: Path,
    *,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    """Legacy alias root kept for backwards-compatible cache discovery."""
    explicit = (
        str(shared_cache_dir).strip()
        if shared_cache_dir is not None
        else ""
    )
    if explicit:
        return Path(explicit).expanduser() / "audio_cache"
    env_value = (
        os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        or os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
        or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
    )
    if env_value:
        return Path(env_value).expanduser() / "audio_cache"
    return source.resolve().parent / "_vf_cache" / "audio_cache"


def _source_audio_root(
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
        return Path(explicit).expanduser() / "source_audio"
    env_value = (
        os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        or os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
    )
    if env_value:
        return Path(env_value).expanduser() / "source_audio"
    return source.resolve().parent / "_vf_cache" / "source_audio"


def _source_audio_cache_path(
    source: Path,
    *,
    fingerprint: str,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    root = _source_audio_root(source, shared_cache_dir=shared_cache_dir)
    return root / f"{fingerprint}_48k.wav"


def _dialogue_cache_path(
    source: Path,
    *,
    key: str,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    root = _prepared_audio_cache_root(
        source,
        shared_cache_dir=shared_cache_dir,
    )
    return root / f"dialogue_{key[:24]}.wav"


def _legacy_dialogue_cache_path(
    source: Path,
    *,
    key: str,
    shared_cache_dir: str | Path | None = None,
) -> Path:
    root = _audio_cache_root(source, shared_cache_dir=shared_cache_dir)
    return root / f"dialogue_{key[:24]}.wav"


def _link_legacy_dialogue_cache(
    cache_path: Path,
    legacy_path: Path | None,
) -> None:
    if legacy_path is None or legacy_path == cache_path:
        return
    try:
        if legacy_path.is_file() and legacy_path.stat().st_size > 44:
            return
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        link_or_copy_file(cache_path, legacy_path)
    except OSError:
        return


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


def _read_wav_samples(path: Path) -> tuple[np.ndarray, int]:
    """Read a PCM16/24/32 WAV into float32 channels ``(frames, channels)``."""
    with wave.open(str(path), "rb") as reader:
        channels = int(reader.getnchannels())
        sample_width = int(reader.getsampwidth())
        sample_rate = int(reader.getframerate())
        raw = reader.readframes(reader.getnframes())
    if channels <= 0 or sample_rate <= 0:
        raise ValueError("invalid_dialogue_audio")
    if sample_width == 2:
        values = np.frombuffer(raw, dtype="<i2").astype(np.float32)
        values /= 32768.0
    elif sample_width == 3:
        usable = len(raw) - (len(raw) % 3)
        octets = (
            np.frombuffer(raw[:usable], dtype=np.uint8)
            .reshape(-1, 3)
            .astype(np.int32)
        )
        values = (
            octets[:, 0]
            | (octets[:, 1] << 8)
            | (octets[:, 2] << 16)
        )
        values = np.where(
            values & 0x800000,
            values - 0x1000000,
            values,
        ).astype(np.float32)
        values /= 8388608.0
    elif sample_width == 4:
        values = np.frombuffer(raw, dtype="<i4").astype(np.float32)
        values /= 2147483648.0
    else:
        raise ValueError("unsupported_dialogue_wav_width")
    if values.size == 0:
        return np.zeros((0, channels), dtype=np.float32), sample_rate
    return values.reshape(-1, channels), sample_rate


def _k_weighting_response(
    nfft: int,
    *,
    sample_rate: int = _PCM48K_SAMPLE_RATE,
) -> np.ndarray:
    frequencies = np.fft.rfftfreq(nfft, d=1.0 / float(sample_rate))
    z = np.exp(-2j * np.pi * frequencies / float(sample_rate))
    shelf = (
        (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z * z)
        / (1.0 - 1.69065929318241 * z + 0.73248077421585 * z * z)
    )
    highpass = (
        (1.0 - 2.0 * z + z * z)
        / (1.0 - 1.99004745483398 * z + 0.99007225036621 * z * z)
    )
    return shelf * highpass


def _k_weight_filter(
    samples: np.ndarray,
    *,
    sample_rate: int = _PCM48K_SAMPLE_RATE,
) -> np.ndarray:
    frames = int(samples.shape[0])
    if frames <= 0:
        return samples.astype(np.float32, copy=True)
    if sample_rate != _PCM48K_SAMPLE_RATE:
        raise ValueError("unsupported_dialogue_sample_rate")
    nfft = _FAST_LUFS_NFFT
    overlap = _FAST_LUFS_OVERLAP
    hop = nfft - overlap
    response = _k_weighting_response(nfft, sample_rate=sample_rate)
    filtered = np.empty(
        (frames, samples.shape[1]),
        dtype=np.float32,
    )
    zeros = np.zeros(overlap, dtype=np.float32)
    tail = np.zeros(hop, dtype=np.float32)
    for channel in range(samples.shape[1]):
        source = samples[:, channel].astype(np.float32, copy=False)
        padded = np.concatenate([zeros, source, tail])
        position = 0
        output_position = 0
        while output_position < frames:
            block = padded[position : position + nfft]
            if block.size < nfft:
                block = np.pad(block, (0, nfft - block.size))
            transformed = np.fft.irfft(
                np.fft.rfft(block) * response,
                n=nfft,
            )
            valid = transformed[overlap : overlap + hop]
            take = min(hop, frames - output_position)
            filtered[output_position : output_position + take, channel] = (
                valid[:take]
            )
            output_position += take
            position += hop
    return filtered


def _integrated_loudness_samples(
    samples: np.ndarray,
    *,
    sample_rate: int = _PCM48K_SAMPLE_RATE,
) -> float:
    filtered = _k_weight_filter(samples, sample_rate=sample_rate)
    frames = int(filtered.shape[0])
    if frames <= 0:
        return -math.inf
    block = max(1, int(round(_FAST_LUFS_BLOCK_SEC * sample_rate)))
    step = max(1, int(round(_FAST_LUFS_STEP_SEC * sample_rate)))
    squared = np.sum(
        filtered.astype(np.float64) ** 2,
        axis=1,
    )
    chunk_count = frames // step
    if chunk_count <= 0 or frames < block:
        mean_square = float(np.mean(squared)) if squared.size else 0.0
    else:
        chunk_energy = squared[: chunk_count * step].reshape(
            chunk_count,
            step,
        ).sum(axis=1)
        window_chunks = max(1, block // step)
        if window_chunks > chunk_count:
            mean_square = float(np.mean(squared))
        else:
            cumulative = np.concatenate(
                [[0.0], np.cumsum(chunk_energy)]
            )
            block_energies = (
                cumulative[window_chunks:]
                - cumulative[:-window_chunks]
            ) / float(block)
            positive = block_energies[block_energies > 0.0]
            if positive.size == 0:
                return -math.inf
            block_loudness = -0.691 + 10.0 * np.log10(positive)
            absolute = block_loudness > -70.0
            if not np.any(absolute):
                return -math.inf
            absolute_energy = positive[absolute]
            absolute_loudness = block_loudness[absolute]
            ungated = -0.691 + 10.0 * math.log10(
                float(np.mean(absolute_energy))
            )
            relative = absolute_loudness > (ungated - 10.0)
            gated_energy = (
                absolute_energy[relative]
                if np.any(relative)
                else absolute_energy
            )
            mean_square = float(np.mean(gated_energy))
    if mean_square <= 0.0:
        return -math.inf
    return -0.691 + 10.0 * math.log10(mean_square)


def _loudness_and_peak_fast(path: Path) -> tuple[float, float]:
    samples, sample_rate = _read_wav_samples(path)
    loudness = _integrated_loudness_samples(
        samples,
        sample_rate=sample_rate,
    )
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    true_peak = 20.0 * math.log10(peak) if peak > 0.0 else -math.inf
    return loudness, true_peak


def _write_pcm16_wav(
    path: Path,
    samples: np.ndarray,
    *,
    sample_rate: int = _PCM48K_SAMPLE_RATE,
) -> None:
    channels = int(samples.shape[1]) if samples.ndim == 2 else 1
    pcm = np.clip(
        np.rint(samples.reshape(-1) * 32768.0),
        -32768.0,
        32767.0,
    ).astype("<i2")
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(sample_rate)
        writer.writeframes(pcm.tobytes())


def _polish_loudness_delta(
    samples: np.ndarray,
    *,
    sample_rate: int,
    polish_graph: str,
    work_dir: Path,
    ffmpeg: str,
    timeout: float,
) -> float:
    if not polish_graph or samples.size == 0:
        return 0.0
    frames = int(samples.shape[0])
    chunk_frames = min(
        frames,
        max(1, int(round(2.0 * sample_rate))),
    )
    if frames <= chunk_frames * 4:
        selected = samples
    else:
        chunk_count = min(8, max(4, frames // chunk_frames))
        max_start = max(0, frames - chunk_frames)
        if chunk_count <= 1 or max_start <= 0:
            starts = [0]
        else:
            starts = sorted(
                {
                    int(round(index * max_start / (chunk_count - 1)))
                    for index in range(chunk_count)
                }
            )
        selected = np.concatenate(
            [samples[start : start + chunk_frames] for start in starts],
            axis=0,
        )
    raw_probe = work_dir / "polish_probe_raw.wav"
    polished_probe = work_dir / "polish_probe_out.wav"
    _write_pcm16_wav(raw_probe, selected, sample_rate=sample_rate)
    raw_loudness = _integrated_loudness_samples(
        selected,
        sample_rate=sample_rate,
    )
    if not math.isfinite(raw_loudness):
        return 0.0
    try:
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-i",
                str(raw_probe),
                "-af",
                polish_graph,
                "-c:a",
                "pcm_s16le",
                "-ar",
                str(sample_rate),
                str(polished_probe),
            ],
            timeout=max(1.0, min(30.0, float(timeout))),
            stage="vf_audio_dialogue_polish_probe",
        )
        polished_samples, polished_rate = _read_wav_samples(polished_probe)
    except (CoreMediaError, OSError, ValueError, wave.Error):
        return 0.0
    polished_loudness = _integrated_loudness_samples(
        polished_samples,
        sample_rate=polished_rate,
    )
    if not (math.isfinite(raw_loudness) and math.isfinite(polished_loudness)):
        return 0.0
    return polished_loudness - raw_loudness


def _normalize_dialogue_fast(
    stitched: Path,
    temporary: Path,
    *,
    ffmpeg: str,
    polish_graph: str,
    target_lufs: float,
    true_peak_dbtp: float,
    work_dir: Path,
    deadline: float,
) -> tuple[float, float]:
    """One-pass linear gain + limiter normalization for long dialogue."""
    def _remaining() -> float:
        remaining = deadline - time.monotonic()
        if remaining <= 0.0:
            raise TimeoutError("dialogue_normalize_timeout")
        return remaining

    samples, sample_rate = _read_wav_samples(stitched)
    raw_loudness = _integrated_loudness_samples(
        samples,
        sample_rate=sample_rate,
    )
    if math.isfinite(raw_loudness):
        delta = _polish_loudness_delta(
            samples,
            sample_rate=sample_rate,
            polish_graph=polish_graph,
            work_dir=work_dir,
            ffmpeg=ffmpeg,
            timeout=_remaining(),
        )
        estimated = raw_loudness + delta
        gain_db = max(
            -24.0,
            min(24.0, float(target_lufs) - float(estimated)),
        )
    else:
        gain_db = 0.0
    limiter_db = min(float(true_peak_dbtp) - 0.2, -1.4)
    filter_parts: list[str] = []
    if polish_graph:
        filter_parts.append(polish_graph)
    filter_parts.extend(
        [
            f"volume={gain_db:.3f}dB",
            (
                f"alimiter=limit={limiter_db:.3f}dB:"
                "level=false:latency=true"
            ),
            f"aresample={sample_rate}",
        ]
    )
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-i",
            str(stitched),
            "-af",
            ",".join(filter_parts),
            "-c:a",
            "pcm_s16le",
            "-ar",
            str(sample_rate),
            str(temporary),
        ],
        timeout=_remaining(),
        stage="vf_audio_dialogue_fast_normalize",
    )
    measured, true_peak = _loudness_and_peak_fast(temporary)
    if math.isfinite(measured):
        correction = float(target_lufs) - measured
        if abs(correction) > 0.35 and abs(correction) <= 6.0:
            corrected = work_dir / f"corrected_{uuid4().hex}.wav"
            try:
                run_ffmpeg_safe(
                    [
                        ffmpeg,
                        "-y",
                        "-i",
                        str(temporary),
                        "-af",
                        (
                            f"volume={correction:.3f}dB,"
                            f"alimiter=limit={limiter_db:.3f}dB:"
                            "level=false:latency=true,"
                            f"aresample={sample_rate}"
                        ),
                        "-c:a",
                        "pcm_s16le",
                        "-ar",
                        str(sample_rate),
                        str(corrected),
                    ],
                    timeout=_remaining(),
                    stage="vf_audio_dialogue_fast_correction",
                )
                corrected.replace(temporary)
                measured, true_peak = _loudness_and_peak_fast(temporary)
            finally:
                corrected.unlink(missing_ok=True)
    return measured, true_peak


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
    while remaining > 0:
        count = min(_STITCH_CHUNK_FRAMES, remaining)
        block = np.zeros((count, _PCM48K_CHANNELS), dtype="<i2")
        writer.writeframes(block.tobytes())
        remaining -= count


def _apply_linear_fades_to_chunk(
    chunk: np.ndarray,
    *,
    offset: int,
    clip_samples: int,
    available: int,
    fade_samples: int,
) -> np.ndarray:
    if fade_samples <= 1 or chunk.shape[0] == 0:
        return chunk
    denominator = float(fade_samples - 1)
    positions = np.arange(offset, offset + chunk.shape[0], dtype=np.float64)
    ramp = np.ones(chunk.shape[0], dtype=np.float64)
    count_in = min(fade_samples, available)
    fade_in = positions < count_in
    if fade_in.any():
        ramp[fade_in] = positions[fade_in] / denominator
    tail_start_pos = max(0, clip_samples - fade_samples)
    end_pos = min(clip_samples, available)
    fade_out = (positions >= tail_start_pos) & (positions < end_pos)
    if fade_out.any():
        ramp[fade_out] = np.clip(
            (float(clip_samples - 1) - positions[fade_out]) / denominator,
            0.0,
            1.0,
        )
    if not fade_in.any() and not fade_out.any():
        return chunk
    region = chunk.astype(np.float64)
    region *= ramp[:, None]
    return np.clip(np.rint(region), -32768.0, 32767.0).astype("<i2")


def _stitch_clips_wav(
    source_wav: Path,
    clips: list[KdenliveClipItem],
    dest_wav: Path,
    *,
    fps_num: int,
    fps_den: int,
) -> int:
    """Cut/concatenate timeline clips streaming cached 48 kHz PCM16 chunks."""
    expected_frames = max(
        clip.timeline_in_frame + clip.duration_frames for clip in clips
    )
    expected_samples = max(
        0,
        int(
            round(
                expected_frames
                * _PCM48K_SAMPLE_RATE
                * fps_den
                / fps_num
            )
        ),
    )
    with wave.open(str(source_wav), "rb") as reader:
        source_frames = int(reader.getnframes())
        if (
            reader.getnchannels() != _PCM48K_CHANNELS
            or reader.getsampwidth() != 2
            or reader.getframerate() != _PCM48K_SAMPLE_RATE
        ):
            raise ValueError("invalid_dialogue_source_audio")
        with wave.open(str(dest_wav), "wb") as writer:
            writer.setnchannels(_PCM48K_CHANNELS)
            writer.setsampwidth(2)
            writer.setframerate(_PCM48K_SAMPLE_RATE)
            cursor = 0
            written_frames = 0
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
                    cursor = timeline_start
                clip_samples = max(0, timeline_end - timeline_start)
                if timeline_start < cursor:
                    trim = cursor - timeline_start
                    clip_samples = max(0, clip_samples - trim)
                    source_trim = trim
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
                if cursor >= expected_samples or clip_samples <= 0:
                    cursor += clip_samples
                    continue
                safe_start = max(0, min(int(source_start), source_frames))
                dest_start = cursor
                available = min(
                    clip_samples,
                    max(0, source_frames - safe_start),
                    max(0, expected_samples - dest_start),
                )
                if dest_start > written_frames:
                    gap = min(dest_start, expected_samples) - written_frames
                    if gap > 0:
                        _write_silence_frames(writer, gap)
                    written_frames = dest_start
                if available > 0:
                    fade_samples = min(
                        int(
                            round(
                                _STITCH_MICROFADE_SEC
                                * _PCM48K_SAMPLE_RATE
                            )
                        ),
                        int(round(clip_samples * 0.25)),
                    )
                    reader.setpos(safe_start)
                    remaining = available
                    offset = 0
                    while remaining > 0:
                        count = min(_STITCH_CHUNK_FRAMES, remaining)
                        raw = reader.readframes(count)
                        values = np.frombuffer(raw, dtype="<i2")
                        expected_values = count * _PCM48K_CHANNELS
                        if values.size < expected_values:
                            padded = np.zeros(expected_values, dtype="<i2")
                            padded[: values.size] = values
                            values = padded
                        elif values.size > expected_values:
                            values = values[:expected_values]
                        chunk = values.reshape(-1, _PCM48K_CHANNELS)
                        chunk = _apply_linear_fades_to_chunk(
                            chunk,
                            offset=offset,
                            clip_samples=clip_samples,
                            available=available,
                            fade_samples=fade_samples,
                        )
                        writer.writeframes(chunk.tobytes())
                        offset += count
                        remaining -= count
                    written_frames = dest_start + available
                cursor = dest_start + clip_samples
            if written_frames < expected_samples:
                _write_silence_frames(writer, expected_samples - written_frames)
    return expected_samples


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
    _compat_cache_path: Path | None = None
    if not is_shared_cache_disabled():
        try:
            _fingerprint = compute_video_fingerprint(source)
            _source_size = int(source.stat().st_size)
            _timeline_key = compute_artifact_key(
                _fingerprint,
                {
                    "clips": [
                        [
                            clip.timeline_in_frame,
                            clip.source_in_frame,
                            clip.duration_frames,
                        ]
                        for clip in clips
                    ],
                    "voice_polish": voice_polish,
                    "target_lufs": float(target_lufs),
                    "true_peak_dbtp": float(true_peak_dbtp),
                    "source_size": _source_size,
                    "microfade_version": _DIALOGUE_MICROFADE_VERSION,
                    "fps_num": profile.fps_num,
                    "fps_den": profile.fps_den,
                },
                version="dialogue_normalized_v1",
            )
            _cache_path = _dialogue_cache_path(
                source,
                key=_timeline_key,
                shared_cache_dir=shared_cache_dir,
            )
            _compat_cache_path = _legacy_dialogue_cache_path(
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
            _link_legacy_dialogue_cache(_cache_path, _compat_cache_path)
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
                    if expected_duration > _FAST_DIALOGUE_THRESHOLD_SEC:
                        _measured, _measured_tp = _loudness_and_peak_fast(
                            dest
                        )
                        if not math.isfinite(float(_measured)):
                            _measured = None
                        if not math.isfinite(float(_measured_tp)):
                            _measured_tp = None
                    else:
                        _measured, _measured_tp = measure_loudness(dest)
                except (CoreMediaError, OSError, ValueError, wave.Error):
                    _measured, _measured_tp = None, None
            _final_probe = _cached_probe.model_copy(
                update={"path": str(dest.resolve())}
            )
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
    _used_fast_path = False
    _fast_measured_lufs: float | None = None
    _fast_measured_tp: float | None = None
    _measured_final: float | None = None
    _tp_final: float | None = None
    final_probe: Any = None
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="vf_audio_dialogue_norm_") as raw_dir:
            work_dir = Path(raw_dir)
            progress.update(
                0,
                f"extracting source audio for {len(clips)} clips",
            )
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
            stitched = work_dir / "dialogue_raw.wav"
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
            if expected_duration > _FAST_DIALOGUE_THRESHOLD_SEC:
                _fast_measured_lufs, _fast_measured_tp = (
                    _normalize_dialogue_fast(
                        stitched,
                        temporary,
                        ffmpeg=ffmpeg,
                        polish_graph=polish_graph,
                        target_lufs=float(target_lufs),
                        true_peak_dbtp=float(true_peak_dbtp),
                        work_dir=work_dir,
                        deadline=deadline,
                    )
                )
                _used_fast_path = True
            else:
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
        final_probe = probe.model_copy(update={"path": str(dest.resolve())})
        if _used_fast_path:
            _measured_final = _fast_measured_lufs
            _tp_final = _fast_measured_tp
        else:
            try:
                _measured_final, _tp_final = measure_loudness(dest)
            except CoreMediaError:
                _measured_final, _tp_final = None, None
        if _cache_path is not None:
            link_or_copy_file(dest, _cache_path)
            _link_legacy_dialogue_cache(_cache_path, _compat_cache_path)
            write_text_atomic(
                _cache_path.with_suffix(".json"),
                json.dumps(
                    {
                        "measured_lufs": (
                            round(float(_measured_final), 2)
                            if _measured_final is not None
                            and math.isfinite(float(_measured_final))
                            else None
                        ),
                        "true_peak_dbtp": (
                            round(float(_tp_final), 2)
                            if _tp_final is not None
                            and math.isfinite(float(_tp_final))
                            else None
                        ),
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
    measured_lufs = _measured_final
    measured_tp = _tp_final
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
