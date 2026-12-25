"""Áudio/SFX: probe, normalização EBU R128 e waveform PNG via FFmpeg."""

from __future__ import annotations

import contextlib
import json
import math
import os
import subprocess
import sys
import unicodedata
import wave
from pathlib import Path
from typing import cast
from uuid import uuid4

import numpy as np
from pydantic import BaseModel, ConfigDict
from vf_core import ffmpeg as core_ffmpeg

from vf_vault.media.ffmpeg import (
    MediaProcessingError,
    _tmp_output_path,
    remove_partial,
    require_binary,
    run_ffmpeg,
    stderr_tail,
)

SUPPORTED_AUDIO_EXTENSIONS = (".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac")

_SPEECH_BLOCKED_TERMS: tuple[str, ...] = (
    "lingua libre",
    "pronunciation",
    "spoken",
    "speech",
    "voice",
    "vocal",
    "saying",
    "narration",
    "narrator",
    "dialogue",
    "monologue",
    "audiobook",
)
_REJECTED_SFX_TERMS: tuple[str, ...] = (
    "pack",
    "collection",
    "compilation",
    "loop",
    "ambience",
    "music",
    "song",
    "melody",
    "horror",
    "scream",
    "siren",
    "bundle",
)
_VOCAL_TITLE_TERMS: tuple[str, ...] = (
    "vocal",
    "vocals",
    "lyrics",
    "singing",
    "singer",
    "choir",
    "rap",
    "acapella",
    "feat.",
    "ft.",
)


class AudioInfo(BaseModel):
    """Metadados de áudio obtidos via ffprobe/medição loudnorm."""

    model_config = ConfigDict(allow_inf_nan=False)

    duration_sec: float
    sample_rate: int
    channels: int
    lufs: float | None = None
    peak_db: float | None = None
    peak_offset_sec: float = 0.0


def _probe_duration(data: dict[str, object], stream: dict[str, object]) -> float:
    for candidate in (stream.get("duration"), _format_duration(data)):
        if isinstance(candidate, str):
            try:
                return float(candidate)
            except ValueError:
                continue
        if isinstance(candidate, (int, float)):
            return float(candidate)
    return 0.0


def _format_duration(data: dict[str, object]) -> object:
    format_obj = data.get("format")
    if isinstance(format_obj, dict):
        return cast("dict[str, object]", format_obj).get("duration")
    return None


def probe_audio(input_path: Path) -> AudioInfo:
    """Obtém duração/taxa/canais do primeiro stream de áudio via ffprobe."""
    source = Path(input_path)
    if not source.exists():
        raise FileNotFoundError(f"arquivo de áudio não encontrado: {source}")
    ffprobe = require_binary("ffprobe")
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=sample_rate,channels,duration:format=duration",
            "-of",
            "json",
            str(source),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=120,
    )
    if result.returncode != 0:
        raise MediaProcessingError(
            f"ffprobe falhou para {source}: {stderr_tail(result.stderr)}"
        )
    try:
        parsed: object = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaProcessingError(
            f"ffprobe retornou JSON inválido para {source}: {exc}"
        ) from exc
    if not isinstance(parsed, dict):
        raise MediaProcessingError(f"ffprobe retornou formato inesperado: {source}")
    data = cast("dict[str, object]", parsed)
    streams_obj = data.get("streams")
    if not isinstance(streams_obj, list) or not streams_obj:
        raise MediaProcessingError(f"nenhum stream de áudio em {source}")
    first = streams_obj[0]
    if not isinstance(first, dict):
        raise MediaProcessingError(f"stream de áudio inválido em {source}")
    stream = cast("dict[str, object]", first)
    duration = _probe_duration(data, stream)
    if duration <= 0:
        raise MediaProcessingError(f"áudio sem duração válida em {source}")
    sample_rate_obj = stream.get("sample_rate")
    channels_obj = stream.get("channels")
    parsed_sample_rate = 0
    if isinstance(sample_rate_obj, int):
        parsed_sample_rate = int(sample_rate_obj)
    elif isinstance(sample_rate_obj, str) and sample_rate_obj.strip().isdigit():
        parsed_sample_rate = int(sample_rate_obj.strip())
    return AudioInfo(
        duration_sec=float(duration),
        sample_rate=parsed_sample_rate,
        channels=int(channels_obj) if isinstance(channels_obj, int) else 0,
    )


def _parse_loudnorm_metrics(
    stderr: str, *, use_input: bool = False
) -> tuple[float | None, float | None]:
    """Extrai i/tp (finitos) do bloco JSON do loudnorm (output_* ou input_*)."""
    start_brace = stderr.rfind("{")
    end_brace = stderr.rfind("}")
    if start_brace < 0 or end_brace <= start_brace:
        return None, None
    try:
        parsed: object = json.loads(stderr[start_brace : end_brace + 1])
    except json.JSONDecodeError:
        return None, None
    if not isinstance(parsed, dict):
        return None, None
    data = cast("dict[str, object]", parsed)

    def as_finite_float(value: object) -> float | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            number = float(value)
        elif isinstance(value, str):
            try:
                number = float(value.strip())
            except ValueError:
                return None
        else:
            return None
        return number if math.isfinite(number) else None

    if use_input:
        return as_finite_float(data.get("input_i")), as_finite_float(data.get("input_tp"))
    return as_finite_float(data.get("output_i")), as_finite_float(data.get("output_tp"))


def _fold_text(value: object) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value))
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii")
    return ascii_text.casefold()


def is_speech_blocked(*fields: str) -> bool:
    """True se algum campo indica fala/voz (filtro de higiene de SFX)."""
    haystack = " ".join(_fold_text(field) for field in fields)
    return any(term in haystack for term in _SPEECH_BLOCKED_TERMS)


def is_rejected_sfx(*fields: str) -> bool:
    """True se algum campo indica pack/loop/música longa (não é one-shot)."""
    haystack = " ".join(_fold_text(field) for field in fields)
    return any(term in haystack for term in _REJECTED_SFX_TERMS)


def is_vocal_title(title: str) -> bool:
    """True se o título indica vocais/letra (filtro de higiene de BGM)."""
    haystack = _fold_text(title)
    return any(term in haystack for term in _VOCAL_TITLE_TERMS)


def _decode_mono_f32(source: Path, sample_rate: int = 48000) -> tuple[np.ndarray, int]:
    ffmpeg = require_binary("ffmpeg")
    result = subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-i",
            str(source),
            "-ac",
            "1",
            "-ar",
            str(int(sample_rate)),
            "-f",
            "f32le",
            "-",
        ],
        capture_output=True,
        check=False,
        timeout=120,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()[-2000:]
        raise MediaProcessingError(
            f"ffmpeg falhou ao decodificar {source} para envelope: {detail}"
        )
    samples = np.frombuffer(result.stdout, dtype=np.float32).astype(np.float64)
    return samples, int(sample_rate)


def _load_mono_samples(wav_path: Path) -> tuple[np.ndarray, int]:
    try:
        with wave.open(str(wav_path), "rb") as handle:
            channels = int(handle.getnchannels())
            sampwidth = int(handle.getsampwidth())
            rate = int(handle.getframerate())
            if sampwidth != 2 or handle.getcomptype() != "NONE" or rate <= 0:
                raise wave.Error("WAV não é PCM16")
            raw = handle.readframes(int(handle.getnframes()))
    except (wave.Error, EOFError, OSError):
        return _decode_mono_f32(wav_path)
    samples = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    if channels > 1 and samples.size >= channels:
        usable = (samples.size // channels) * channels
        samples = samples[:usable].reshape(-1, channels).mean(axis=1)
    return samples, rate


def analyze_sfx_envelope(wav_path: Path) -> tuple[float, float]:
    """Retorna ``(leading_silence_sec, peak_offset_sec)`` por RMS em janelas de 10ms."""
    samples, sample_rate = _load_mono_samples(Path(wav_path))
    if samples.size == 0 or sample_rate <= 0:
        return (0.0, 0.0)
    window = max(1, int(round(sample_rate * 0.01)))
    bin_sec = window / float(sample_rate)
    usable = (int(samples.size) // window) * window
    frames = samples.reshape(1, -1) if usable <= 0 else samples[:usable].reshape(-1, window)
    rms = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
    db = np.full(rms.shape, -120.0, dtype=np.float64)
    positive = rms > 0
    db[positive] = 20.0 * np.log10(rms[positive])
    peak_db = float(np.max(db)) if db.size else -120.0
    if peak_db <= -70.0:
        return (0.0, 0.0)
    floor = float(np.percentile(db, 10)) + 8.0
    active = np.flatnonzero(db >= floor)
    if active.size == 0:
        return (0.0, 0.0)
    leading = float(int(active[0]) * bin_sec)
    trim_start = max(0.0, leading - 0.015)
    peak_bin = int(np.argmax(db))
    peak_offset = max(0.0, float(peak_bin) * bin_sec - trim_start)
    return (round(leading, 6), round(peak_offset, 6))


def _measure_loudnorm(
    source: Path, *, extra_filters: str | None = None
) -> tuple[float | None, float | None]:
    ffmpeg = require_binary("ffmpeg")
    filters: list[str] = []
    if extra_filters:
        filters.append(extra_filters)
    filters.append("loudnorm=print_format=json")
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-i",
        str(source),
        "-af",
        ",".join(filters),
        "-f",
        "null",
        "-",
    ]
    result = run_ffmpeg(cmd)
    return _parse_loudnorm_metrics(result.stderr, use_input=True)


def _segment_filters(
    start_sec: float, duration_sec: float, *, burst: bool
) -> list[str]:
    filters = [
        f"atrim=start={float(start_sec):.6f}:end={float(start_sec) + float(duration_sec):.6f}",
        "asetpts=PTS-STARTPTS",
    ]
    if burst:
        dur = float(duration_sec)
        fade_out_start = max(0.0, dur - 0.06)
        filters.append(f"afade=t=in:st=0:d={min(0.02, dur):.6f}")
        filters.append(
            f"afade=t=out:st={fade_out_start:.6f}:d={min(0.06, dur):.6f}"
        )
    return filters


def _validate_sfx_params(
    target_lufs: float,
    true_peak_db: float,
    sample_rate: int,
    max_duration_sec: float,
    burst_trim_sec: float | None,
) -> None:
    target_lufs_value = float(target_lufs)
    true_peak_value = float(true_peak_db)
    max_duration_value = float(max_duration_sec)
    if not math.isfinite(target_lufs_value) or not (-36.0 <= target_lufs_value <= -6.0):
        raise ValueError("target_lufs deve estar entre -36.0 e -6.0")
    if not math.isfinite(true_peak_value) or not (-6.0 <= true_peak_value <= 0.0):
        raise ValueError("true_peak_db deve estar entre -6.0 e 0.0")
    if int(sample_rate) <= 0:
        raise ValueError("sample_rate deve ser > 0")
    if not math.isfinite(max_duration_value) or max_duration_value <= 0:
        raise ValueError("max_duration_sec deve ser > 0")
    if burst_trim_sec is not None:
        burst_value = float(burst_trim_sec)
        if not math.isfinite(burst_value) or burst_value <= 0:
            raise ValueError("burst_trim_sec deve ser > 0 quando informado")


def _decode_raw_sfx(
    source: Path,
    raw_wav: Path,
    *,
    sample_rate: int,
    max_duration_sec: float,
) -> None:
    ffmpeg = require_binary("ffmpeg")
    decode_cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-i",
        str(source),
        "-t",
        f"{float(max_duration_sec):g}",
        "-ac",
        "2",
        "-ar",
        str(int(sample_rate)),
        "-c:a",
        "pcm_s16le",
        str(raw_wav),
    ]
    run_ffmpeg(decode_cmd, cleanup=raw_wav)


def _compute_sfx_trim_window(
    raw_wav: Path,
    *,
    trim_silence: bool,
    burst_trim_sec: float | None,
) -> tuple[float, float, bool]:
    leading, raw_peak_offset = analyze_sfx_envelope(raw_wav)
    raw_duration = float(probe_audio(raw_wav).duration_sec)
    envelope_trim = max(0.0, leading - 0.015)
    peak_abs = envelope_trim + float(raw_peak_offset)
    start_sec = envelope_trim if (trim_silence and leading > 0.02) else 0.0
    effective_duration = max(0.0, raw_duration - start_sec)
    segment_start = start_sec
    segment_duration = effective_duration
    burst_applied = False
    if burst_trim_sec is not None and effective_duration > float(burst_trim_sec):
        segment_start = max(0.0, peak_abs - 0.35)
        segment_duration = min(
            float(burst_trim_sec),
            max(0.0, raw_duration - segment_start),
        )
        burst_applied = True
    return segment_start, segment_duration, burst_applied


def _final_cmd(
    ffmpeg: str,
    raw_wav: Path,
    final_tmp: Path,
    *,
    sample_rate: int,
    filters: list[str],
) -> list[str]:
    return [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-i",
        str(raw_wav),
        "-af",
        ",".join(filters),
        "-ac",
        "2",
        "-ar",
        str(int(sample_rate)),
        "-c:a",
        "pcm_s16le",
        str(final_tmp),
    ]


def _normalize_short_sfx(
    raw_wav: Path,
    final_tmp: Path,
    *,
    ffmpeg: str,
    sample_rate: int,
    target_lufs: float,
    true_peak_db: float,
    segment_filters: list[str],
) -> tuple[float | None, float | None]:
    seg_filter_str = ",".join(segment_filters)
    input_i, input_tp = _measure_loudnorm(raw_wav, extra_filters=seg_filter_str)
    if (
        input_i is None
        or input_tp is None
        or not math.isfinite(float(input_i))
        or not math.isfinite(float(input_tp))
    ):
        gain_db = 0.0
    else:
        gain_db = max(
            -18.0,
            min(
                18.0,
                float(target_lufs) - float(input_i),
                float(true_peak_db) - float(input_tp),
            ),
        )
    true_peak_linear = 10.0 ** (float(true_peak_db) / 20.0)
    filters = [
        *segment_filters,
        f"volume={gain_db:.2f}dB",
        f"alimiter=limit={true_peak_linear:.4f}:attack=1:release=20",
    ]
    final_cmd = _final_cmd(
        ffmpeg,
        raw_wav,
        final_tmp,
        sample_rate=sample_rate,
        filters=filters,
    )
    run_ffmpeg(final_cmd, cleanup=final_tmp)
    if input_i is None or input_tp is None:
        return None, None
    lufs = round(float(input_i) + float(gain_db), 2)
    final_samples, _final_rate = _load_mono_samples(final_tmp)
    if final_samples.size:
        peak_sample = float(np.max(np.abs(final_samples)))
        peak = (
            round(20.0 * math.log10(peak_sample), 2)
            if peak_sample > 0
            else None
        )
    else:
        peak = round(
            min(float(true_peak_db), float(input_tp) + float(gain_db)), 2
        )
    return lufs, peak


def _normalize_long_sfx(
    raw_wav: Path,
    final_tmp: Path,
    *,
    ffmpeg: str,
    sample_rate: int,
    target_lufs: float,
    true_peak_db: float,
    segment_filters: list[str],
) -> tuple[float | None, float | None]:
    filters = [
        *segment_filters,
        f"loudnorm=I={float(target_lufs):g}:TP={float(true_peak_db):g}"
        ":LRA=11:print_format=json",
    ]
    final_cmd = _final_cmd(
        ffmpeg,
        raw_wav,
        final_tmp,
        sample_rate=sample_rate,
        filters=filters,
    )
    result = run_ffmpeg(final_cmd, cleanup=final_tmp)
    return _parse_loudnorm_metrics(result.stderr)


def normalize_sfx(
    input_path: Path,
    output_path: Path,
    target_lufs: float = -16.0,
    true_peak_db: float = -1.5,
    sample_rate: int = 48000,
    trim_silence: bool = True,
    max_duration_sec: float = 15.0,
    burst_trim_sec: float | None = None,
) -> AudioInfo:
    """Normaliza SFX para WAV estéreo com envelope adaptativo e saída atômica.

    Trechos curtos (< 2,5s) usam ganho linear medido + limiter (sem o
    bombeamento do loudnorm); longos usam loudnorm em passada única.
    ``burst_trim_sec`` recorta a janela centrada no pico do envelope.
    """
    source = Path(input_path)
    destination = Path(output_path)
    _validate_sfx_params(target_lufs, true_peak_db, sample_rate, max_duration_sec, burst_trim_sec)
    if not source.exists():
        raise FileNotFoundError(f"áudio de entrada não encontrado: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    suffix = uuid4().hex
    raw_wav = destination.parent / f".{destination.stem}.raw-{suffix}.wav"
    final_tmp = destination.parent / f".{destination.stem}.final-{suffix}.wav"
    try:
        ffmpeg = require_binary("ffmpeg")
        _decode_raw_sfx(source, raw_wav, sample_rate=sample_rate, max_duration_sec=max_duration_sec)
        segment_start, segment_duration, burst_applied = _compute_sfx_trim_window(
            raw_wav, trim_silence=trim_silence, burst_trim_sec=burst_trim_sec
        )
        if segment_duration <= 0:
            raise MediaProcessingError(
                f"áudio sem conteúdo útil após trim/envelope: {source}"
            )
        segment_filters = _segment_filters(segment_start, segment_duration, burst=burst_applied)
        if segment_duration < 2.5:
            lufs, peak = _normalize_short_sfx(
                raw_wav, final_tmp, ffmpeg=ffmpeg, sample_rate=sample_rate,
                target_lufs=target_lufs, true_peak_db=true_peak_db,
                segment_filters=segment_filters,
            )
        else:
            lufs, peak = _normalize_long_sfx(
                raw_wav, final_tmp, ffmpeg=ffmpeg, sample_rate=sample_rate,
                target_lufs=target_lufs, true_peak_db=true_peak_db,
                segment_filters=segment_filters,
            )
        _, final_peak_offset = analyze_sfx_envelope(final_tmp)
        info = probe_audio(final_tmp)
        if float(info.duration_sec) < 0.05:
            raise MediaProcessingError(
                f"áudio normalizado com duração menor que 0.05s: {source}"
            )
        os.replace(final_tmp, destination)
        return AudioInfo(
            duration_sec=float(info.duration_sec),
            sample_rate=int(info.sample_rate),
            channels=int(info.channels),
            lufs=lufs,
            peak_db=peak,
            peak_offset_sec=float(final_peak_offset),
        )
    finally:
        remove_partial(raw_wav)
        remove_partial(final_tmp)


def normalize_music(
    input_path: Path,
    output_path: Path,
    target_lufs: float = -24.0,
    true_peak_db: float = -2.0,
    sample_rate: int = 48000,
    max_duration_sec: float = 600.0,
) -> AudioInfo:
    """Normaliza música para FLAC estéreo 48kHz em passada única de loudnorm."""
    source = Path(input_path)
    destination = Path(output_path)
    target_lufs_value = float(target_lufs)
    true_peak_value = float(true_peak_db)
    max_duration_value = float(max_duration_sec)
    if not math.isfinite(target_lufs_value) or not (-36.0 <= target_lufs_value <= -12.0):
        raise ValueError("target_lufs de música deve estar entre -36.0 e -12.0")
    if not math.isfinite(true_peak_value) or not (-6.0 <= true_peak_value <= 0.0):
        raise ValueError("true_peak_db de música deve estar entre -6.0 e 0.0")
    if int(sample_rate) <= 0:
        raise ValueError("sample_rate deve ser > 0")
    if not math.isfinite(max_duration_value) or max_duration_value <= 0:
        raise ValueError("max_duration_sec deve ser > 0")
    if not source.exists():
        raise FileNotFoundError(f"áudio de entrada não encontrado: {source}")
    ffmpeg = require_binary("ffmpeg")
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = (
        destination.parent
        / f"{destination.stem}.tmp.{uuid4().hex}{destination.suffix}"
    )
    loudnorm = (
        f"loudnorm=I={float(target_lufs):g}:TP={float(true_peak_db):g}"
        ":LRA=11:print_format=json"
    )
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-i",
        str(source),
        "-t",
        f"{float(max_duration_sec):g}",
        "-af",
        loudnorm,
        "-ac",
        "2",
        "-ar",
        str(int(sample_rate)),
        "-c:a",
        "flac",
        str(tmp_path),
    ]
    try:
        result = run_ffmpeg(cmd, cleanup=tmp_path)
        lufs, peak = _parse_loudnorm_metrics(result.stderr)
        info = probe_audio(tmp_path)
        os.replace(tmp_path, destination)
        return AudioInfo(
            duration_sec=float(info.duration_sec),
            sample_rate=int(info.sample_rate),
            channels=int(info.channels),
            lufs=lufs,
            peak_db=peak,
        )
    finally:
        remove_partial(tmp_path)


def _autocorrelate_onset(centered: np.ndarray) -> np.ndarray:
    """Autocorrelação linear O(N log N) via FFT zero-padded."""
    values = np.asarray(centered, dtype=np.float64).reshape(-1)
    n = values.size
    if n == 0:
        return np.empty(0, dtype=np.float64)
    n_fft = 1 << (2 * n - 1).bit_length()
    spec = np.fft.rfft(values, n=n_fft)
    power = spec.real * spec.real + spec.imag * spec.imag
    corr = np.fft.irfft(power, n=n_fft)[:n]
    return corr


def estimate_bpm(
    audio_path: Path, min_bpm: float = 60.0, max_bpm: float = 180.0
) -> float | None:
    """Estima BPM por autocorrelação do envelope de energia (janelas de 20ms)."""
    source = Path(audio_path)
    min_bpm_value = float(min_bpm)
    max_bpm_value = float(max_bpm)
    if not (
        math.isfinite(min_bpm_value)
        and math.isfinite(max_bpm_value)
        and 0 < min_bpm_value <= max_bpm_value
    ):
        raise ValueError("intervalo de BPM inválido: esperado 0 < min_bpm <= max_bpm")
    if not source.exists():
        raise FileNotFoundError(f"arquivo de áudio não encontrado: {source}")
    ffmpeg = require_binary("ffmpeg")
    sample_rate = 8000
    popen_kwargs: dict[str, object] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
    }
    if sys.platform == "win32":
        popen_kwargs["creationflags"] = (
            getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        )
    else:
        popen_kwargs["start_new_session"] = True
    proc: subprocess.Popen[bytes] | None = None
    stdout = b""
    stderr = b""
    try:
        proc = subprocess.Popen(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(source),
                "-t",
                "45",
                "-ac",
                "1",
                "-ar",
                str(sample_rate),
                "-f",
                "f32le",
                "-",
            ],
            **popen_kwargs,
        )
        stdout, stderr = proc.communicate(timeout=120)
    except subprocess.TimeoutExpired as exc:
        if proc is not None:
            core_ffmpeg.kill_process_tree(proc)
            with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                proc.wait(timeout=5)
            proc = None
        raise MediaProcessingError(
            f"falha ao decodificar áudio para BPM: {exc}"
        ) from exc
    except OSError as exc:
        if proc is not None:
            core_ffmpeg.kill_process_tree(proc)
            with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                proc.wait(timeout=5)
            proc = None
        raise MediaProcessingError(
            f"falha ao decodificar áudio para BPM: {exc}"
        ) from exc
    finally:
        if proc is not None and proc.poll() is None:
            core_ffmpeg.kill_process_tree(proc)
            with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                proc.wait(timeout=5)
    if proc is None:
        raise MediaProcessingError(
            "falha ao decodificar áudio para BPM: processo não iniciado"
        )
    if proc.returncode != 0:
        detail = stderr.decode("utf-8", errors="replace").strip()[-2000:]
        raise MediaProcessingError(
            f"ffmpeg falhou ao decodificar {source} para BPM: {detail}"
        )
    samples = np.frombuffer(stdout, dtype=np.float32)
    if samples.size < sample_rate * 2:
        return None
    window = 160  # 20ms a 8000Hz
    usable = (samples.size // window) * window
    if usable <= 0:
        return None
    frames = samples[:usable].reshape(-1, window)
    envelope = np.sqrt(np.mean(frames.astype(np.float64) ** 2, axis=1))
    if envelope.size < 4:
        return None
    onset = np.maximum(0.0, np.diff(envelope))
    if onset.size == 0 or float(np.max(onset)) <= 0.0:
        return None
    centered = onset - float(np.mean(onset))
    corr = _autocorrelate_onset(centered)
    if corr.size == 0 or float(corr[0]) <= 0.0:
        return None
    corr = corr / float(corr[0])
    envelope_fps = sample_rate / float(window)
    min_lag = max(1, int(round(envelope_fps * 60.0 / float(max_bpm))))
    max_lag = int(round(envelope_fps * 60.0 / float(min_bpm)))
    upper = min(max_lag, corr.size - 1)
    if upper < min_lag:
        return None
    segment = corr[min_lag : upper + 1]
    peak = float(np.max(segment))
    if peak < 0.15:
        return None
    # Correção de oitava: prefere o menor lag (BPM mais rápido) quase tão forte
    # quanto o pico global, evitando estimar metade do tempo real (120 -> 60).
    threshold = max(0.15, 0.9 * peak)
    best_lag = min_lag + int(np.argmax(segment >= threshold))
    return round(float(envelope_fps * 60.0 / best_lag), 1)


def generate_waveform_png(
    audio_path: Path,
    output_png: Path,
    width: int = 640,
    height: int = 160,
) -> Path:
    """Gera PNG de waveform via ``showwavespic`` do FFmpeg."""
    source = Path(audio_path)
    destination = Path(output_png)
    if not source.exists():
        raise FileNotFoundError(f"arquivo de áudio não encontrado: {source}")
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError("width e height devem ser > 0")
    ffmpeg = require_binary("ffmpeg")
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = _tmp_output_path(destination)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-y",
        "-i",
        str(source),
        "-filter_complex",
        f"showwavespic=s={int(width)}x{int(height)}:colors=0x38bdf8",
        "-frames:v",
        "1",
        str(tmp_path),
    ]
    try:
        run_ffmpeg(cmd, cleanup=tmp_path)
        os.replace(tmp_path, destination)
    finally:
        remove_partial(tmp_path)
    return destination


__all__ = [
    "SUPPORTED_AUDIO_EXTENSIONS",
    "AudioInfo",
    "analyze_sfx_envelope",
    "estimate_bpm",
    "generate_waveform_png",
    "is_rejected_sfx",
    "is_speech_blocked",
    "is_vocal_title",
    "normalize_music",
    "normalize_sfx",
    "probe_audio",
]
