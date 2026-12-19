"""NVENC capability probing and encoder argument builders."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from .ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe


@dataclass(frozen=True)
class NvencProbe:
    available: bool
    encoder: str
    aq: bool
    reason: str


def _short_reason(error: BaseException, limit: int = 300) -> str:
    text = " ".join(str(error).split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


@lru_cache(maxsize=1)
def probe_nvenc() -> NvencProbe:
    ffmpeg = find_ffmpeg()
    base = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=256x144:d=0.2",
        "-frames:v",
        "2",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "h264_nvenc",
    ]
    try:
        run_ffmpeg_safe(
            base + ["-spatial-aq", "1", "-f", "null", "-"],
            timeout=30.0,
            stage="nvenc_probe",
        )
        return NvencProbe(
            available=True,
            encoder="h264_nvenc",
            aq=True,
            reason="NVENC available with spatial AQ",
        )
    except CoreMediaError as spatial_error:
        try:
            run_ffmpeg_safe(
                base + ["-f", "null", "-"],
                timeout=30.0,
                stage="nvenc_probe",
            )
            return NvencProbe(
                available=True,
                encoder="h264_nvenc",
                aq=False,
                reason="NVENC available without spatial AQ",
            )
        except CoreMediaError as plain_error:
            return NvencProbe(
                available=False,
                encoder="libx264",
                aq=False,
                reason=_short_reason(plain_error or spatial_error),
            )


def nvenc_args(
    probe: NvencProbe,
    *,
    quality: Literal["preview", "final"] = "final",
    preset: str = "",
    cq: int | None = None,
) -> list[str]:
    if probe.available:
        effective_cq = (
            cq
            if cq is not None
            else (23 if quality == "preview" else 16)
        )
        args = [
            "-c:v",
            "h264_nvenc",
            "-preset",
            preset or ("p5" if quality == "preview" else "p7"),
            "-cq",
            str(effective_cq),
            "-b:v",
            "0",
            "-pix_fmt",
            "yuv420p",
        ]
        if probe.aq:
            args.extend(["-spatial-aq", "1"])
        return args
    crf = (
        cq
        if cq is not None
        else (20 if quality == "preview" else 14)
    )
    return [
        "-c:v",
        "libx264",
        "-preset",
        "medium" if quality == "preview" else "slow",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
    ]
