"""FFmpeg/ffprobe helpers, RMS analysis and loudness normalization."""

from __future__ import annotations

import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import threading
import wave
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from functools import lru_cache
from pathlib import Path
from typing import Literal
from uuid import uuid4

import numpy as np
from vf_core.audio import _extract_last_json as _core_extract_last_json
from vf_core.audio import _measure_payload as _core_measure_payload
from vf_core.audio import measure_loudness as _core_measure_loudness
from vf_core.audio import read_wav_mono_float32 as _core_read_wav_mono_float32
from vf_core.ffmpeg import CoreMediaError
from vf_core.ffmpeg import _with_stdin_guards as _core_with_stdin_guards
from vf_core.ffmpeg import find_ffmpeg as _core_find_ffmpeg
from vf_core.ffmpeg import find_ffprobe as _core_find_ffprobe
from vf_core.ffmpeg import kill_process_tree as _core_kill_process_tree
from vf_core.ffmpeg import probe_media as _core_probe_media
from vf_core.ffmpeg import run_ffmpeg_safe as _core_run_ffmpeg_safe
from vf_core.nvenc import NvencProbe as _CoreNvencProbe
from vf_core.nvenc import nvenc_args as _core_nvenc_args
from vf_core.nvenc import probe_nvenc as _core_probe_nvenc
from vf_core.workspace import write_text_atomic

from .acoustic import compute_rms_and_hf_10ms
from .models import ANALYSIS_SAMPLE_RATE, MediaInfo

FFMPEG_INSTALL_HINT = (
    "ffmpeg not found. Install it and make sure it is on PATH "
    "(Windows: winget install Gyan.FFmpeg; Linux: apt install ffmpeg)."
)
NORM_VERSION = "v6_mem_kweighted_16lufs"
TARGET_LUFS = -16.0
MIN_LINEAR_GAIN_DB = -12.0
MAX_LINEAR_GAIN_DB = 20.0
SOFT_CLIP_THRESHOLD = 0.85
SOFT_CLIP_HEADROOM = 1.0 - SOFT_CLIP_THRESHOLD
SILENCE_LUFS = -70.0
SILENCE_GAIN_THRESHOLD_LUFS = -69.5
K_WEIGHTING_FFT_SIZE = 16384
K_WEIGHTING_WINDOW_SAMPLES = 6400
K_WEIGHTING_HOP_SAMPLES = 1600
K_WEIGHTING_ABSOLUTE_GATE_LUFS = -70.0
K_WEIGHTING_RELATIVE_GATE_LU = -10.0
K_WEIGHTING_OFFSET_DB = -0.691
K_WEIGHTING_SHELF_F0_HZ = 1681.974450955533
K_WEIGHTING_SHELF_GAIN_DB = 3.999843853973347
K_WEIGHTING_SHELF_Q = 0.7071752369554196
K_WEIGHTING_SHELF_VB_EXPONENT = 0.4996667741545416
K_WEIGHTING_HP_F0_HZ = 38.13547087602444
K_WEIGHTING_HP_Q = 0.5003270373238773


class MediaError(RuntimeError):
    """Raised when a media tool or media file cannot be used."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "media_error",
        stage: str = "",
        command_preview: str = "",
        stderr_tail: str = "",
        exit_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.stage = stage
        self.command_preview = command_preview
        self.stderr_tail = stderr_tail
        self.exit_code = exit_code


@dataclass(frozen=True)
class NvencProbe:
    available: bool
    encoder: str
    aq: bool
    reason: str


@dataclass(frozen=True)
class AnalysisAssets:
    media: MediaInfo
    wav_path: Path
    rms_path: Path
    analysis_json: Path
    cached: bool
    hf_rms_path: Path
    input_lufs: float = 0.0
    applied_gain_db: float = 0.0
    output_lufs: float = 0.0
    norm_version: str = NORM_VERSION


_DLL_DIRECTORY_HANDLES: list[object] = []
_REGISTERED_DLL_DIRS: set[str] = set()
_DLL_LOCK = threading.Lock()


def _translate_core_error(
    exc: CoreMediaError, *, stage: str = ""
) -> MediaError:
    """Map a ``vf_core`` media error onto the vf_decup public type."""
    code = getattr(exc, "code", "media_error")
    if code in {"ffmpeg_failed", "ffmpeg_start_failed"}:
        code = "media_error"
    exit_match = re.search(r"\(exit (\d+)\)", str(exc))
    return MediaError(
        str(exc),
        code=code,
        stage=stage,
        command_preview=getattr(exc, "command", ""),
        stderr_tail=getattr(exc, "stderr_tail", ""),
        exit_code=int(exit_match.group(1)) if exit_match else None,
    )


def find_ffmpeg() -> str:
    try:
        return _core_find_ffmpeg()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def find_ffprobe() -> str:
    try:
        return _core_find_ffprobe()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _with_stdin_guards(argv: list[str]) -> list[str]:
    try:
        return _core_with_stdin_guards(argv)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _kill_process_tree(process: subprocess.Popen[str]) -> None:
    _core_kill_process_tree(process)


def run_ffmpeg_safe(
    argv: list[str],
    *,
    timeout: float,
    cancel_event: threading.Event | None = None,
    stage: str = "ffmpeg",
) -> subprocess.CompletedProcess[str]:
    """Run FFmpeg/ffprobe via ``vf_core`` without inheriting MCP stdin."""
    try:
        return _core_run_ffmpeg_safe(
            argv,
            timeout=timeout,
            cancel_event=cancel_event,
            stage=stage,
        )
    except CoreMediaError as exc:
        raise _translate_core_error(exc, stage=stage) from exc


def _run(
    command: list[str],
    *,
    timeout: int = 300,
    stage: str = "ffmpeg",
    cancel_event: threading.Event | None = None,
) -> subprocess.CompletedProcess[str]:
    return run_ffmpeg_safe(
        command,
        timeout=timeout,
        cancel_event=cancel_event,
        stage=stage,
    )


def _ffmpeg_timeout(duration_sec: float | None) -> int:
    raw = os.environ.get("VF_DECUP_FFMPEG_TIMEOUT") or os.environ.get(
        "VF_CUT_FFMPEG_TIMEOUT",
        "",
    )
    if raw:
        try:
            configured = int(raw)
        except ValueError:
            configured = 0
        if configured > 0:
            return configured
    if duration_sec is None:
        safe_duration = 0.0
    else:
        try:
            parsed = float(duration_sec)
        except (TypeError, ValueError):
            parsed = 0.0
        safe_duration = parsed if math.isfinite(parsed) and parsed >= 0.0 else 0.0
    return max(600, int(safe_duration * 1.5))


def _write_json_atomic(path: Path, payload: object) -> None:
    write_text_atomic(
        path,
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
    )


@lru_cache(maxsize=8)
def _k_weighting_frequency_response(
    size: int,
    *,
    sample_rate: int = ANALYSIS_SAMPLE_RATE,
) -> np.ndarray:
    """Exact bilinear K-weighting response H(f) = H_shelf(f) * H_hp(f)."""
    frequencies = np.fft.rfftfreq(size, d=1.0 / sample_rate)
    z = np.exp(-2j * np.pi * frequencies / sample_rate)
    z2 = z * z

    k_shelf = math.tan(math.pi * K_WEIGHTING_SHELF_F0_HZ / sample_rate)
    vh = 10.0 ** (K_WEIGHTING_SHELF_GAIN_DB / 20.0)
    vb = vh ** K_WEIGHTING_SHELF_VB_EXPONENT
    q_shelf = K_WEIGHTING_SHELF_Q
    a0_shelf = 1.0 + k_shelf / q_shelf + k_shelf * k_shelf
    b0_shelf = (
        vh + vb * k_shelf / q_shelf + k_shelf * k_shelf
    ) / a0_shelf
    b1_shelf = 2.0 * (k_shelf * k_shelf - vh) / a0_shelf
    b2_shelf = (
        vh - vb * k_shelf / q_shelf + k_shelf * k_shelf
    ) / a0_shelf
    a1_shelf = 2.0 * (k_shelf * k_shelf - 1.0) / a0_shelf
    a2_shelf = (
        1.0 - k_shelf / q_shelf + k_shelf * k_shelf
    ) / a0_shelf
    shelf = (b0_shelf + b1_shelf * z + b2_shelf * z2) / (
        1.0 + a1_shelf * z + a2_shelf * z2
    )

    k_hp = math.tan(math.pi * K_WEIGHTING_HP_F0_HZ / sample_rate)
    q_hp = K_WEIGHTING_HP_Q
    a0_hp = 1.0 + k_hp / q_hp + k_hp * k_hp
    a1_hp = 2.0 * (k_hp * k_hp - 1.0) / a0_hp
    a2_hp = (1.0 - k_hp / q_hp + k_hp * k_hp) / a0_hp
    high_pass = (1.0 - 2.0 * z + z2) / (
        1.0 + a1_hp * z + a2_hp * z2
    )
    response = shelf * high_pass
    response.setflags(write=False)
    return response


def _apply_k_weighting_fft(
    audio: np.ndarray,
    *,
    sample_rate: int = ANALYSIS_SAMPLE_RATE,
) -> np.ndarray:
    """Apply K-weighting by overlap-save FFT blocks of 16384 samples."""
    data = np.asarray(audio, dtype=np.float64)
    if data.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    size = data.size
    if size == 0:
        return np.empty(0, dtype=np.float64)
    block_size = K_WEIGHTING_FFT_SIZE
    response = _k_weighting_frequency_response(block_size, sample_rate=sample_rate)
    overlap = block_size // 2
    hop = block_size - overlap
    pad_right = ((size + hop - 1) // hop) * hop - size
    padded = np.pad(data, (overlap, pad_right))
    windows = np.lib.stride_tricks.sliding_window_view(
        padded,
        block_size,
    )[::hop]
    chunks: list[np.ndarray] = []
    for start in range(0, windows.shape[0], 64):
        batch = windows[start : start + 64]
        spectrum = np.fft.rfft(batch, axis=1) * response
        convolved = np.fft.irfft(spectrum, n=block_size, axis=1)
        chunks.append(convolved[:, overlap:])
    return np.concatenate(chunks, axis=0).reshape(-1)[:size]


def _integrated_lufs_from_block_powers(block_power: np.ndarray) -> float:
    positive = np.maximum(block_power, 1e-20)
    block_loudness = K_WEIGHTING_OFFSET_DB + 10.0 * np.log10(positive)
    absolute_mask = block_loudness > K_WEIGHTING_ABSOLUTE_GATE_LUFS
    if not bool(np.any(absolute_mask)):
        return SILENCE_LUFS
    absolute_mean = float(np.mean(block_power[absolute_mask]))
    relative_threshold = (
        K_WEIGHTING_OFFSET_DB
        + 10.0 * math.log10(max(absolute_mean, 1e-20))
        + K_WEIGHTING_RELATIVE_GATE_LU
    )
    relative_mask = absolute_mask & (block_loudness > relative_threshold)
    if not bool(np.any(relative_mask)):
        return SILENCE_LUFS
    gated_mean = float(np.mean(block_power[relative_mask]))
    integrated = K_WEIGHTING_OFFSET_DB + 10.0 * math.log10(
        max(gated_mean, 1e-20)
    )
    return max(SILENCE_LUFS, float(integrated))


def _measure_k_weighted_blocks(
    audio: np.ndarray,
) -> tuple[float, np.ndarray | None]:
    weighted = _apply_k_weighting_fft(audio)
    if audio.size < K_WEIGHTING_WINDOW_SAMPLES:
        mean_square = float(np.mean(weighted * weighted))
        if not math.isfinite(mean_square) or mean_square <= 0.0:
            return SILENCE_LUFS, None
        loudness = K_WEIGHTING_OFFSET_DB + 10.0 * math.log10(mean_square)
        return max(SILENCE_LUFS, float(loudness)), None
    energy = np.concatenate(([0.0], np.cumsum(weighted * weighted)))
    starts = np.arange(
        0,
        audio.size - K_WEIGHTING_WINDOW_SAMPLES + 1,
        K_WEIGHTING_HOP_SAMPLES,
    )
    block_power = (
        energy[starts + K_WEIGHTING_WINDOW_SAMPLES] - energy[starts]
    ) / float(K_WEIGHTING_WINDOW_SAMPLES)
    return _integrated_lufs_from_block_powers(block_power), block_power


def measure_k_weighted_lufs_16k(audio_16k: np.ndarray) -> float:
    """Measure ITU-R BS.1770-4 integrated K-weighted loudness in LUFS."""
    audio = np.asarray(audio_16k, dtype=np.float64)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    if audio.size == 0:
        return SILENCE_LUFS
    if not bool(np.all(np.isfinite(audio))):
        audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    if float(np.max(np.abs(audio))) <= 1e-12:
        return SILENCE_LUFS
    loudness, _block_power = _measure_k_weighted_blocks(audio)
    return loudness


def _soft_clip(samples: np.ndarray) -> np.ndarray:
    output = np.array(samples, dtype=np.float64, copy=True)
    magnitude = np.abs(output)
    mask = magnitude > SOFT_CLIP_THRESHOLD
    if bool(np.any(mask)):
        excess = magnitude[mask] - SOFT_CLIP_THRESHOLD
        compressed = SOFT_CLIP_THRESHOLD + SOFT_CLIP_HEADROOM * np.tanh(
            excess / SOFT_CLIP_HEADROOM
        )
        output[mask] = np.sign(samples[mask]) * compressed
    return output


def normalize_audio_linear_mem(
    audio_16k: np.ndarray,
    *,
    target_lufs: float = TARGET_LUFS,
) -> tuple[np.ndarray, float, float, float]:
    """Apply constant K-weighted linear gain and a tanh soft limiter in memory."""
    audio = np.asarray(audio_16k, dtype=np.float64)
    if audio.ndim != 1:
        raise ValueError("audio_16k must be a 1-D array")
    if audio.size == 0:
        return (
            np.empty(0, dtype=np.float32),
            SILENCE_LUFS,
            0.0,
            SILENCE_LUFS,
        )
    if not bool(np.all(np.isfinite(audio))):
        audio = np.nan_to_num(audio, nan=0.0, posinf=0.0, neginf=0.0)
    peak = float(np.max(np.abs(audio)))
    if peak <= 1e-12:
        return (
            np.zeros(audio.shape, dtype=np.float32),
            SILENCE_LUFS,
            0.0,
            SILENCE_LUFS,
        )
    input_lufs, input_block_power = _measure_k_weighted_blocks(audio)
    if input_lufs <= SILENCE_GAIN_THRESHOLD_LUFS:
        gain_db = 0.0
    else:
        gain_db = max(
            MIN_LINEAR_GAIN_DB,
            min(MAX_LINEAR_GAIN_DB, float(target_lufs) - input_lufs),
        )
    linear_gain = 10.0 ** (gain_db / 20.0)
    boosted = audio * linear_gain
    boosted_peak = max(
        abs(float(np.max(boosted))),
        abs(float(np.min(boosted))),
    )
    if boosted_peak > SOFT_CLIP_THRESHOLD:
        output = _soft_clip(boosted)
        output_lufs = measure_k_weighted_lufs_16k(output)
    else:
        output = boosted
        if input_block_power is not None:
            scaled_power = input_block_power * (linear_gain * linear_gain)
            output_lufs = _integrated_lufs_from_block_powers(scaled_power)
        else:
            output_lufs = max(SILENCE_LUFS, input_lufs + gain_db)
    return (
        np.ascontiguousarray(output, dtype=np.float32),
        float(input_lufs),
        float(gain_db),
        float(output_lufs),
    )


def _write_pcm16_wav_atomic(path: Path, pcm: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.asarray(pcm, dtype="<i2")
    temporary = path.with_name(f".{path.stem}.{uuid4().hex}.tmp{path.suffix}")
    try:
        with wave.open(str(temporary), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(ANALYSIS_SAMPLE_RATE)
            handle.writeframes(data.tobytes())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _save_npy_atomic(path: Path, array: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("wb") as handle:
            np.save(handle, np.asarray(array, dtype=np.float64), allow_pickle=False)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _analysis_cache_payload(
    source: Path,
    media_info: MediaInfo,
    wav_path: Path,
    rms_path: Path,
    hf_rms_path: Path,
    *,
    input_db: float,
    applied_gain_db: float,
    output_db: float,
) -> dict[str, object]:
    stat = source.stat()
    return {
        "source_path": str(source),
        "source_size": stat.st_size,
        "source_mtime_ns": stat.st_mtime_ns,
        "duration_sec": media_info.duration_sec,
        "wav_path": str(wav_path),
        "rms_path": str(rms_path),
        "hf_rms_path": str(hf_rms_path),
        "norm_version": NORM_VERSION,
        "input_db": input_db,
        "output_db": output_db,
        "applied_gain_db": applied_gain_db,
        "input_lufs": input_db,
        "output_lufs": output_db,
        "created_at": datetime.now(UTC).isoformat(),
    }


def _analysis_cache_valid(
    source: Path,
    wav_path: Path,
    rms_path: Path,
    hf_rms_path: Path,
    media_path: Path,
    analysis_path: Path,
) -> bool:
    required = (wav_path, rms_path, hf_rms_path, media_path, analysis_path)
    if not all(path.is_file() and path.stat().st_size > 0 for path in required):
        return False
    try:
        payload = json.loads(analysis_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    if not isinstance(payload, dict):
        return False
    stat = source.stat()
    return (
        payload.get("source_path") == str(source)
        and payload.get("source_size") == stat.st_size
        and payload.get("source_mtime_ns") == stat.st_mtime_ns
        and payload.get("norm_version") == NORM_VERSION
    )


def _cached_analysis_values(
    payload: dict[str, object],
) -> tuple[float, float, float] | None:
    def checked(value: object) -> float | None:
        if value is None or value == "":
            return 0.0
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        return parsed if math.isfinite(parsed) else None

    input_db = checked(payload.get("input_db"))
    input_lufs = checked(payload.get("input_lufs"))
    applied = checked(payload.get("applied_gain_db"))
    output_db = checked(payload.get("output_db"))
    output_lufs = checked(payload.get("output_lufs"))
    if any(
        value is None
        for value in (input_db, input_lufs, applied, output_db, output_lufs)
    ):
        return None
    chosen_input = (
        input_db
        if payload.get("input_db") not in (None, "")
        else input_lufs
    )
    chosen_output = (
        output_db
        if payload.get("output_db") not in (None, "")
        else output_lufs
    )
    return (
        float(chosen_input or 0.0),
        float(applied or 0.0),
        float(chosen_output or 0.0),
    )


def ensure_analysis_assets(
    video_path: str | Path,
    work_dir: str | Path,
    *,
    force: bool = False,
) -> AnalysisAssets:
    source = Path(video_path).resolve()
    work = Path(work_dir).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")

    wav_path = work / "analysis_16k.wav"
    rms_path = work / "rms_10ms.npy"
    hf_rms_path = work / "hf_rms_10ms.npy"
    media_path = work / "media.json"
    analysis_path = work / "analysis.json"

    if not force and _analysis_cache_valid(
        source,
        wav_path,
        rms_path,
        hf_rms_path,
        media_path,
        analysis_path,
    ):
        try:
            media_info = MediaInfo.model_validate_json(
                media_path.read_text(encoding="utf-8-sig")
            )
            cached_payload = json.loads(analysis_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            cached_payload = None
        else:
            cached_values = (
                _cached_analysis_values(cached_payload)
                if isinstance(cached_payload, dict)
                else None
            )
            if cached_values is not None:
                input_lufs, applied_gain_db, output_lufs = cached_values
                return AnalysisAssets(
                    media=media_info,
                    wav_path=wav_path,
                    rms_path=rms_path,
                    analysis_json=analysis_path,
                    cached=True,
                    input_lufs=input_lufs,
                    applied_gain_db=applied_gain_db,
                    output_lufs=output_lufs,
                    norm_version=str(cached_payload.get("norm_version", NORM_VERSION)),
                    hf_rms_path=hf_rms_path,
                )

    media_info = probe_media(source)
    work.mkdir(parents=True, exist_ok=True)
    raw_wav = work / f".analysis_16k.{uuid4().hex}.raw.wav"
    try:
        extract_analysis_wav(
            source,
            raw_wav,
            duration_sec=media_info.duration_sec,
        )
        extracted = load_wav_16k_float32(raw_wav)
    finally:
        raw_wav.unlink(missing_ok=True)

    normalized, input_db, gain_db, output_db = normalize_audio_linear_mem(extracted)
    pcm = np.clip(
        np.round(normalized * 32767.0),
        -32768.0,
        32767.0,
    ).astype("<i2")
    _write_pcm16_wav_atomic(wav_path, pcm)
    rms, hf_rms = compute_rms_and_hf_10ms(
        (pcm / 32768.0).astype(np.float64)
    )
    _save_npy_atomic(rms_path, rms)
    _save_npy_atomic(hf_rms_path, hf_rms)

    media_info = media_info.model_copy(update={"applied_gain_db": gain_db})
    _write_json_atomic(media_path, media_info.model_dump(mode="json"))
    payload = _analysis_cache_payload(
        source,
        media_info,
        wav_path,
        rms_path,
        hf_rms_path,
        input_db=input_db,
        applied_gain_db=gain_db,
        output_db=output_db,
    )
    _write_json_atomic(analysis_path, payload)
    return AnalysisAssets(
        media=media_info,
        wav_path=wav_path,
        rms_path=rms_path,
        analysis_json=analysis_path,
        cached=False,
        input_lufs=input_db,
        applied_gain_db=gain_db,
        output_lufs=output_db,
        norm_version=NORM_VERSION,
        hf_rms_path=hf_rms_path,
    )


def load_wav_16k_float32(wav_path: str | Path) -> np.ndarray:
    source = Path(wav_path)
    if not source.is_file():
        raise MediaError(f"wav file not found: {source}")
    try:
        with wave.open(str(source), "rb") as handle:
            channels = handle.getnchannels()
            sample_width = handle.getsampwidth()
            rate = handle.getframerate()
    except (wave.Error, EOFError, OSError) as exc:
        raise MediaError(f"invalid wav file: {source}", code="invalid_wav") from exc
    if channels != 1 or sample_width != 2 or rate != 16000:
        raise MediaError(
            "analysis wav must be mono 16-bit PCM at 16000 Hz "
            f"(got channels={channels}, width={sample_width}, rate={rate})"
        )
    try:
        samples, _rate = _core_read_wav_mono_float32(source)
    except CoreMediaError as exc:
        raise MediaError(str(exc)) from exc
    except (wave.Error, EOFError, ValueError, OSError) as exc:
        raise MediaError(f"invalid wav file: {source}", code="invalid_wav") from exc
    return np.ascontiguousarray(samples.astype(np.float32))


def register_windows_cuda_dlls() -> list[str]:
    if sys.platform != "win32":
        return []

    directories: list[str] = []
    for package_name in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            spec = importlib.util.find_spec(package_name)
        except (ImportError, ModuleNotFoundError):
            continue
        if spec is None or not spec.submodule_search_locations:
            continue
        for location in spec.submodule_search_locations:
            bin_dir = Path(location) / "bin"
            if not bin_dir.is_dir():
                continue
            resolved = str(bin_dir.resolve())
            if resolved in directories:
                continue
            directories.append(resolved)
    with _DLL_LOCK:
        for resolved in directories:
            if resolved in _REGISTERED_DLL_DIRS:
                continue
            _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(resolved))
            os.environ["PATH"] = resolved + os.pathsep + os.environ.get("PATH", "")
            _REGISTERED_DLL_DIRS.add(resolved)
    return directories


def _as_float(value: object, default: float = 0.0) -> float:
    if not isinstance(value, (int, float, str)):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: object, default: int = 0) -> int:
    if not isinstance(value, (int, float, str)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _frame_rate_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _parse_frame_rate(raw: str) -> float | None:
    text = raw.strip()
    if not text:
        return None
    try:
        rate = Fraction(text)
    except (ValueError, ZeroDivisionError):
        return None
    if rate <= 0:
        return None
    value = float(rate)
    return value if math.isfinite(value) else None


def _detect_vfr(r_frame_rate: str, avg_frame_rate: str) -> bool:
    nominal = _parse_frame_rate(r_frame_rate)
    average = _parse_frame_rate(avg_frame_rate)
    if nominal is None or average is None:
        return False
    return abs(nominal - average) / max(nominal, average) > 0.01


def _audio_duration_samples(
    audio: dict[str, object] | None,
    sample_rate: int,
) -> int:
    if audio is None:
        return 0
    duration_ts = _as_int(audio.get("duration_ts"))
    if (
        str(audio.get("time_base", "")) == f"1/{sample_rate}"
        and duration_ts > 0
    ):
        return duration_ts
    duration = _as_float(audio.get("duration"))
    if duration > 0:
        return int(round(duration * sample_rate))
    return 0


def _audio_nb_frames(
    audio: dict[str, object] | None,
    audio_duration_samples: int,
) -> int:
    if audio is None:
        return 0
    nb_frames = _as_int(audio.get("nb_frames"))
    if nb_frames > 0:
        return nb_frames
    if audio_duration_samples > 0:
        return max(1, audio_duration_samples // 1024)
    return 0


def probe_gap_visual_motion(
    video_path: str | Path,
    start_sec: float,
    end_sec: float,
    *,
    samples: int = 5,
) -> tuple[float | None, Literal["static_pause", "active_visual_broll", "unchecked"]]:
    """Classify a long gap as static pause or active visual B-roll.

    Five 160x90 gray frames are extracted at 15%..85% of the gap. The mean
    absolute difference between consecutive frames is measured on 0..255.
    """
    source = Path(video_path)
    if not source.is_file() or end_sec <= start_sec:
        return None, "unchecked"

    sample_count = max(2, int(samples))
    frames: list[np.ndarray] = []
    try:
        ffmpeg = find_ffmpeg()
        with tempfile.TemporaryDirectory(prefix="vf_decup-gap-") as temp:
            for index, fraction in enumerate(
                np.linspace(0.15, 0.85, sample_count)
            ):
                sample_sec = start_sec + (end_sec - start_sec) * float(
                    fraction
                )
                frame_path = Path(temp) / f"frame_{index:02d}.gray"
                try:
                    run_ffmpeg_safe(
                        [
                            ffmpeg,
                            "-hide_banner",
                            "-loglevel",
                            "error",
                            "-ss",
                            f"{sample_sec:.3f}",
                            "-i",
                            str(source),
                            "-frames:v",
                            "1",
                            "-an",
                            "-vf",
                            "scale=160:90,format=gray",
                            "-f",
                            "rawvideo",
                            "-y",
                            str(frame_path),
                        ],
                        timeout=10,
                        stage="gap_visual",
                    )
                except MediaError:
                    continue
                data = frame_path.read_bytes()
                if len(data) != 160 * 90:
                    continue
                frames.append(
                    np.frombuffer(data, dtype=np.uint8).reshape(90, 160)
                )
    except Exception:
        return None, "unchecked"

    if len(frames) < 2:
        return None, "unchecked"
    stacked = np.stack(frames).astype(np.float64)
    score = float(np.mean(np.abs(np.diff(stacked, axis=0))))
    kind: Literal["static_pause", "active_visual_broll"]
    if score < 2.0:
        kind = "static_pause"
    else:
        kind = "active_visual_broll"
    return round(score, 3), kind


def _probe_stream_extras(
    source: Path,
    core_probe: object,
) -> tuple[dict[str, object], dict[str, object] | None]:
    """Re-read ffprobe streams for fields ``MediaProbe`` does not carry.

    Preserves ``video_start_time_sec``/``audio_start_time_sec`` and the
    audio duration/nb_frames metadata that ``MediaInfo`` requires,
    while the main probe itself is delegated to ``vf_core``.
    """
    ffprobe = find_ffprobe()
    completed = _run(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_streams",
            "-show_format",
            str(source),
        ],
        timeout=60,
        stage="ffprobe",
    )
    try:
        payload = json.loads(completed.stdout)
    except (json.JSONDecodeError, ValueError) as exc:
        raise MediaError(
            "invalid ffprobe json output",
            code="ffprobe_invalid_json",
            stage="ffprobe",
        ) from exc
    streams = payload.get("streams", []) if isinstance(payload, dict) else []
    if not isinstance(streams, list):
        streams = []

    def _pick(kind: str, index: int) -> dict[str, object] | None:
        by_index = {
            _as_int(stream.get("index"), -1): stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == kind
        }
        if index in by_index:
            return by_index[index]
        for stream in streams:
            if not isinstance(stream, dict) or stream.get("codec_type") != kind:
                continue
            if kind == "video" and stream.get("disposition", {}).get(
                "attached_pic", 0
            ):
                continue
            return stream
        return None

    video = _pick(
        "video", int(getattr(core_probe, "video_stream_index", -1))
    )
    audio = _pick(
        "audio", int(getattr(core_probe, "audio_stream_index", -1))
    )
    return (video or {}), audio


def probe_media(path: str | Path) -> MediaInfo:
    source = Path(path).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")
    try:
        core_probe = _core_probe_media(source)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    if not core_probe.has_video or core_probe.width <= 0 or core_probe.height <= 0:
        raise MediaError(f"no video stream found in {source}")
    video, audio = _probe_stream_extras(source, core_probe)
    r_frame_rate = _frame_rate_text(video.get("r_frame_rate"))
    avg_frame_rate = _frame_rate_text(video.get("avg_frame_rate"))
    sample_rate = core_probe.sample_rate or 48000
    audio_samples = _audio_duration_samples(audio, sample_rate)
    return MediaInfo(
        path=core_probe.path,
        duration_sec=core_probe.duration_sec,
        width=core_probe.width,
        height=core_probe.height,
        fps_num=core_probe.fps_num,
        fps_den=core_probe.fps_den,
        sample_rate=sample_rate,
        channels=core_probe.channels,
        total_frames=core_probe.total_frames,
        has_audio=core_probe.has_audio,
        bit_rate=core_probe.bit_rate,
        audio_duration_samples=audio_samples,
        audio_nb_frames=_audio_nb_frames(audio, audio_samples),
        video_stream_index=(
            core_probe.video_stream_index
            if core_probe.video_stream_index >= 0
            else 0
        ),
        audio_stream_index=(
            core_probe.audio_stream_index
            if core_probe.audio_stream_index >= 0
            else 1
        ),
        video_start_time_sec=_as_float(video.get("start_time"), 0.0),
        audio_start_time_sec=(
            _as_float(audio.get("start_time"), 0.0)
            if audio is not None
            else 0.0
        ),
        is_vfr=_detect_vfr(r_frame_rate, avg_frame_rate),
        r_frame_rate=r_frame_rate,
        avg_frame_rate=avg_frame_rate,
    )


def extract_analysis_wav(
    video_path: str | Path,
    output_path: str | Path,
    *,
    duration_sec: float | None = None,
) -> Path:
    source = Path(video_path).resolve()
    output = Path(output_path).resolve()
    if not source.is_file():
        raise MediaError(f"media file not found: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)

    if duration_sec is None:
        duration_sec = probe_media(source).duration_sec
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}.tmp{output.suffix}")
    ffmpeg = find_ffmpeg()
    try:
        _run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-threads",
                "0",
                "-i",
                str(source),
                "-map",
                "0:a:0",
                "-vn",
                "-sn",
                "-dn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(temporary),
            ],
            timeout=_ffmpeg_timeout(duration_sec),
        )
        if not temporary.is_file():
            raise MediaError(f"analysis wav was not created: {temporary}")
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return output


def probe_nvenc() -> NvencProbe:
    try:
        core_probe = _core_probe_nvenc()
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    return NvencProbe(
        available=core_probe.available,
        encoder=core_probe.encoder,
        aq=core_probe.aq,
        reason=core_probe.reason,
    )


def nvenc_args(
    probe: NvencProbe,
    *,
    quality: Literal["preview", "final"] = "preview",
    preset: str | None = None,
    cq: int | None = None,
) -> list[str]:
    core_probe = _CoreNvencProbe(
        available=probe.available,
        encoder=probe.encoder,
        aq=probe.aq,
        reason=probe.reason,
    )
    return _core_nvenc_args(
        core_probe,
        quality=quality,
        preset=preset or "",
        cq=cq if quality == "preview" else None,
    )


def _extract_last_json(text: str) -> dict[str, object]:
    try:
        return _core_extract_last_json(text)
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def _measure_loudness_payload(
    path: Path,
    *,
    target_lufs: float,
    true_peak: float,
    lra: float,
) -> dict[str, object]:
    try:
        return _core_measure_payload(
            Path(path),
            target_lufs=target_lufs,
            true_peak=true_peak,
            lra=lra,
        )
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc


def measure_loudness_details(
    path: str | Path,
    *,
    target_lufs: float = -16.0,
    true_peak: float = -1.5,
    lra: float = 9.0,
) -> tuple[float, float]:
    payload = _measure_loudness_payload(
        Path(path),
        target_lufs=target_lufs,
        true_peak=true_peak,
        lra=lra,
    )
    if not isinstance(payload, dict):
        raise MediaError(
            "invalid loudnorm measurement",
            code="loudnorm_failed",
        )
    try:
        integrated = float(payload.get("input_i"))
        true_peak_value = float(payload.get("input_tp"))
    except (TypeError, ValueError) as exc:
        raise MediaError(
            "invalid loudnorm measurement",
            code="loudnorm_failed",
        ) from exc
    if not math.isfinite(integrated) or not math.isfinite(true_peak_value):
        raise MediaError(
            "invalid loudnorm measurement",
            code="loudnorm_failed",
        )
    return integrated, true_peak_value


def measure_loudness(
    path: str | Path,
    *,
    target_lufs: float = -16.0,
    true_peak: float = -1.5,
    lra: float = 9.0,
) -> float:
    try:
        integrated, _tp = _core_measure_loudness(Path(path))
    except CoreMediaError as exc:
        raise _translate_core_error(exc) from exc
    return float(integrated)
