"""Loudness measurement, two-pass normalization and WAV reading."""

from __future__ import annotations

import json
import math
import os
import wave
from pathlib import Path
from uuid import uuid4

import numpy as np

from .ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe


def _extract_last_json(text: str) -> dict[str, object]:
    start = text.rfind("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise CoreMediaError(
            "could not find loudnorm JSON in ffmpeg output",
            code="loudnorm_failed",
            stderr_tail=text[-1000:],
        )
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise CoreMediaError(
            "invalid loudnorm JSON in ffmpeg output",
            code="loudnorm_failed",
            stderr_tail=text[-1000:],
        ) from exc
    if not isinstance(payload, dict):
        raise CoreMediaError(
            "invalid loudnorm JSON in ffmpeg output",
            code="loudnorm_failed",
        )
    return payload


def _pre_filter_prefix(pre_filter: str) -> str:
    cleaned = str(pre_filter or "").strip()
    return f"{cleaned}," if cleaned else ""


def _measure_payload(
    path: Path,
    *,
    target_lufs: float,
    true_peak: float,
    lra: float,
    pre_filter: str = "",
) -> dict[str, object]:
    ffmpeg = find_ffmpeg()
    completed = run_ffmpeg_safe(
        [
            ffmpeg,
            "-i",
            str(path),
            "-af",
            (
                f"{_pre_filter_prefix(pre_filter)}"
                f"loudnorm=I={target_lufs}:TP={true_peak}:LRA={lra}"
                ":print_format=json"
            ),
            "-f",
            "null",
            "-",
        ],
        timeout=120.0,
        stage="loudness_measure",
    )
    return _extract_last_json(completed.stderr)


def measure_loudness(path: Path) -> tuple[float, float]:
    payload = _measure_payload(
        Path(path),
        target_lufs=-16.0,
        true_peak=-1.5,
        lra=9.0,
    )
    return float(payload["input_i"]), float(payload["input_tp"])


def normalize_loudness_2pass(
    source_path: Path,
    output_path: Path,
    *,
    target_lufs: float = -16.0,
    true_peak_dbtp: float = -1.5,
    sample_rate: int = 48000,
    pre_filter: str = "",
) -> dict[str, float]:
    try:
        normalized_sample_rate = int(sample_rate)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_loudness_params") from exc
    if (
        not math.isfinite(target_lufs)
        or not math.isfinite(true_peak_dbtp)
        or normalized_sample_rate <= 0
    ):
        raise ValueError("invalid_loudness_params")
    source = Path(source_path)
    output = Path(output_path)
    if not source.is_file():
        raise CoreMediaError(
            f"source audio not found: {source}",
            code="media_not_found",
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    first = _measure_payload(
        source,
        target_lufs=target_lufs,
        true_peak=true_peak_dbtp,
        lra=9.0,
        pre_filter=pre_filter,
    )
    required = {
        "input_i",
        "input_tp",
        "input_lra",
        "input_thresh",
        "target_offset",
    }
    missing = required.difference(first)
    if missing:
        raise CoreMediaError(
            f"loudnorm payload missing keys: {sorted(missing)}",
            code="loudnorm_failed",
        )
    temporary = output.with_name(f".{output.stem}.{uuid4().hex}.tmp{output.suffix}")
    cleaned: list[Path] = [temporary]
    try:
        ffmpeg = find_ffmpeg()
        measurement_values: list[float] = []
        for key in required:
            try:
                measurement_values.append(float(first[key]))
            except (TypeError, ValueError):
                measurement_values.append(float("nan"))
        if all(math.isfinite(value) for value in measurement_values):
            graph = (
                f"{_pre_filter_prefix(pre_filter)}"
                f"loudnorm=I={target_lufs}:TP={true_peak_dbtp}:LRA=9:"
                f"measured_I={first['input_i']}:"
                f"measured_TP={first['input_tp']}:"
                f"measured_LRA={first['input_lra']}:"
                f"measured_thresh={first['input_thresh']}:"
                f"offset={first['target_offset']}:linear=true,"
                f"aresample={normalized_sample_rate}"
            )
        else:
            graph = f"{_pre_filter_prefix(pre_filter)}aresample={normalized_sample_rate}"
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-i",
                str(source),
                "-af",
                graph,
                "-c:a",
                "pcm_s24le",
                "-ar",
                str(normalized_sample_rate),
                str(temporary),
            ],
            timeout=180.0,
            stage="loudness_pass1",
        )
        measured, measured_tp = measure_loudness(temporary)
        applied_gain = 0.0
        if math.isfinite(measured):
            correction = target_lufs - measured
            if abs(correction) > 0.6:
                corrected = output.with_name(
                    f".{output.stem}.{uuid4().hex}.corrected{output.suffix}"
                )
                cleaned.append(corrected)
                correction_filter = f"volume={correction:.3f}dB"
                if (
                    correction > 0
                    and math.isfinite(measured_tp)
                    and measured_tp + correction > true_peak_dbtp
                ):
                    correction_filter += (
                        f",alimiter=limit={true_peak_dbtp:.3f}dB:level=false"
                    )
                correction_filter += f",aresample={normalized_sample_rate}"
                run_ffmpeg_safe(
                    [
                        ffmpeg,
                        "-y",
                        "-i",
                        str(temporary),
                        "-af",
                        correction_filter,
                        "-c:a",
                        "pcm_s24le",
                        "-ar",
                        str(normalized_sample_rate),
                        str(corrected),
                    ],
                    timeout=180.0,
                    stage="loudness_correction",
                )
                temporary.unlink(missing_ok=True)
                temporary = corrected
                applied_gain = correction
                measured, _ = measure_loudness(temporary)
        os.replace(temporary, output)
        return {
            "input_lufs": float(first["input_i"]),
            "output_lufs": measured,
            "applied_gain_db": applied_gain,
        }
    finally:
        for item in cleaned:
            item.unlink(missing_ok=True)


def read_wav_mono_float32(
    path: Path,
) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as handle:
        channels = handle.getnchannels()
        sample_width = handle.getsampwidth()
        frame_rate = handle.getframerate()
        nframes = handle.getnframes()
        if nframes == 0 or channels <= 0:
            return np.empty(0, dtype=np.float32), frame_rate
        raw = handle.readframes(nframes)
    frame_bytes = sample_width * channels
    if frame_bytes > 0:
        usable = len(raw) - (len(raw) % frame_bytes)
        raw = raw[:usable]
    if not raw:
        return np.empty(0, dtype=np.float32), frame_rate
    if sample_width == 2:
        values = np.frombuffer(raw, dtype="<i2").astype(np.float32)
        values /= 32768.0
    elif sample_width == 3:
        usable = len(raw) - (len(raw) % 3)
        octets = (
            np.frombuffer(
                raw[:usable],
                dtype=np.uint8,
            )
            .reshape(-1, 3)
            .astype(np.int32)
        )
        values = octets[:, 0] | (octets[:, 1] << 8) | (octets[:, 2] << 16)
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
        raise ValueError(f"unsupported WAV sample width: {sample_width} bytes")
    if channels > 1:
        values = values.reshape(-1, channels).mean(axis=1)
    return values.astype(np.float32), frame_rate
