"""Fase 2 tests: stat-keyed caches for probe_media and video fingerprints."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

import vf_core.ffmpeg as ffmpeg_module
from vf_core.ffmpeg import (
    clear_probe_cache,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.video_cache import (
    clear_fingerprint_cache,
    compute_video_fingerprint,
)


def _make_video(path: Path) -> Path:
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x90:rate=10:duration=0.4",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=60.0,
        stage="perf_cache_test_video",
    )
    return path


def test_probe_media_cache_avoids_spawn_and_invalidates_on_mtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video(tmp_path / "probe.mp4")
    clear_probe_cache()
    spawns: list[list[str]] = []
    original_run = ffmpeg_module.run_ffmpeg_safe

    def counting_run(argv: list[str], **kwargs: object) -> object:
        if argv and "ffprobe" in Path(str(argv[0])).name:
            spawns.append(list(argv))
        return original_run(argv, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(ffmpeg_module, "run_ffmpeg_safe", counting_run)
    first = probe_media(video)
    assert len(spawns) == 1
    assert first.has_video is True
    assert first.duration_sec > 0
    original_width = first.width
    first.width = 1
    second = probe_media(video)
    assert len(spawns) == 1
    assert second.width == original_width
    assert second is not first

    stat = video.stat()
    os.utime(
        video,
        ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
    )
    third = probe_media(video)
    assert len(spawns) == 2
    assert third.width == original_width


def test_compute_video_fingerprint_memory_persistent_and_invalidation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(cache_dir))
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    video = tmp_path / "video.bin"
    original_payload = bytes(range(256)) * 16
    video.write_bytes(original_payload)
    expected = hashlib.sha256(original_payload).hexdigest()
    clear_fingerprint_cache()
    opens = {"count": 0}
    original_open = Path.open
    resolved_video = video.resolve()

    def counting_open(
        self: Path,
        mode: str = "r",
        *args: object,
        **kwargs: object,
    ) -> object:
        if self.resolve() == resolved_video and "rb" in str(mode):
            opens["count"] += 1
        return original_open(self, mode, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "open", counting_open)
    first = compute_video_fingerprint(video)
    assert first == expected
    assert opens["count"] == 1
    cache_file = cache_dir / "_fingerprints.json"
    assert cache_file.is_file()
    second = compute_video_fingerprint(video)
    assert second == expected
    assert opens["count"] == 1

    clear_fingerprint_cache()
    persistent = compute_video_fingerprint(video)
    assert persistent == expected
    assert opens["count"] == 1

    mutated = bytearray(original_payload)
    mutated[len(mutated) // 2] ^= 0x01
    mutated_bytes = bytes(mutated)
    video.write_bytes(mutated_bytes)
    stat = video.stat()
    os.utime(
        video,
        ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
    )
    changed = compute_video_fingerprint(video)
    assert changed == hashlib.sha256(mutated_bytes).hexdigest()
    assert changed != first
    assert opens["count"] == 2

    cache_file.write_text("{corrupted-json", encoding="utf-8")
    clear_fingerprint_cache()
    stat = video.stat()
    os.utime(
        video,
        ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
    )
    recovered = compute_video_fingerprint(video)
    assert recovered == hashlib.sha256(mutated_bytes).hexdigest()
    assert opens["count"] == 3
    payload = json.loads(cache_file.read_text(encoding="utf-8"))
    assert recovered in payload.values()


def test_compute_video_fingerprint_ignores_sidecar_when_cache_disabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("VF_STUDIO_VIDEO_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("VF_STUDIO_DISABLE_SHARED_CACHE", "1")
    video = tmp_path / "video.bin"
    video.write_bytes(b"disabled-cache-payload")
    clear_fingerprint_cache()
    assert compute_video_fingerprint(video) == hashlib.sha256(
        b"disabled-cache-payload"
    ).hexdigest()
    assert not (cache_dir / "_fingerprints.json").exists()
