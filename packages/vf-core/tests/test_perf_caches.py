"""Fase 2 tests: stat-keyed caches for probe_media and video fingerprints."""

from __future__ import annotations

import hashlib
import json
import os
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import vf_core.ffmpeg as ffmpeg_module
from vf_core.ffmpeg import (
    clear_probe_cache,
    find_ffmpeg,
    probe_media,
    probe_webm_has_alpha,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import (
    clear_kdenlive_hash_cache,
    compute_kdenlive_file_hash,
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


def test_probe_media_disk_cache_persists_invalidates_and_recovers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_dir = tmp_path / "probe_cache"
    monkeypatch.setenv("VF_PROBE_CACHE_DIR", str(cache_dir))
    video = _make_video(tmp_path / "disk_probe.mp4")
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
    cache_files = sorted(cache_dir.glob("probe_*.json"))
    assert len(cache_files) == 1
    cache_file = cache_files[0]
    stored = json.loads(cache_file.read_text(encoding="utf-8"))
    stat = video.stat()
    assert stored["st_size"] == stat.st_size
    assert stored["st_mtime_ns"] == stat.st_mtime_ns
    assert stored["resolved_path"] == str(video.resolve())

    clear_probe_cache()

    def forbid_ffprobe(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("disk cache hit must not spawn ffprobe")

    monkeypatch.setattr(ffmpeg_module, "run_ffmpeg_safe", forbid_ffprobe)
    second = probe_media(video)
    assert second.width == first.width
    assert len(spawns) == 1

    monkeypatch.setattr(ffmpeg_module, "run_ffmpeg_safe", counting_run)
    _make_video(video)
    changed_stat = video.stat()
    os.utime(
        video,
        ns=(
            changed_stat.st_atime_ns,
            changed_stat.st_mtime_ns + 1_000_000,
        ),
    )
    clear_probe_cache()
    third = probe_media(video)
    assert len(spawns) == 2
    assert third.duration_sec > 0

    cache_file.write_text("{corrupted-json", encoding="utf-8")
    clear_probe_cache()
    recovered = probe_media(video)
    assert len(spawns) == 3
    assert recovered.width == first.width
    rewritten = json.loads(cache_file.read_text(encoding="utf-8"))
    assert rewritten["resolved_path"] == str(video.resolve())


def _make_video_with_audio(path: Path) -> Path:
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x90:rate=10:duration=0.5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=0.5",
            "-shortest",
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
            str(path),
        ],
        timeout=60.0,
        stage="perf_cache_test_video_audio",
    )
    return path


def test_probe_media_fills_stream_extras_in_single_spawn(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_video_with_audio(tmp_path / "probe_audio.mp4")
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
    assert first.has_audio is True
    assert first.video_start_time_sec == pytest.approx(0.0, abs=0.1)
    assert first.audio_start_time_sec == pytest.approx(0.0, abs=0.1)
    assert first.audio_duration_samples > 0
    assert first.audio_nb_frames > 0
    second = probe_media(video)
    assert len(spawns) == 1
    assert second.audio_duration_samples == first.audio_duration_samples
    assert second.audio_nb_frames == first.audio_nb_frames


def test_ctc_utils_normalization_and_viterbi() -> None:
    from vf_core.ctc_utils import (
        ctc_char_id,
        normalize_word_for_ctc,
        number_to_pt,
        release_cuda_cache,
        viterbi_align_tokens,
    )

    assert number_to_pt(0) == "zero"
    assert number_to_pt(21) == "vinte e um"
    assert number_to_pt(2026) == "dois zero dois seis"
    assert normalize_word_for_ctc("2026") == "dois zero dois seis"
    assert normalize_word_for_ctc("30%") == "trinta"
    assert normalize_word_for_ctc("ação público,") == "açãopúblico"
    assert normalize_word_for_ctc("...") == ""
    vocab = {"a": 1, "b": 2, "[pad]": 0}
    assert ctc_char_id("A", vocab, 0) == 1
    assert ctc_char_id("á", {"a": 1, "[pad]": 0}, 0) == 1
    assert ctc_char_id("?", vocab, 0) is None
    log_probs = np.full((12, 4), -20.0)
    log_probs[0:3, 0] = 5.0
    log_probs[3:6, 1] = 5.0
    log_probs[6, 0] = 5.0
    log_probs[7:11, 2] = 5.0
    log_probs[11, 0] = 5.0
    assert viterbi_align_tokens(log_probs, [1, 2], 0) == [
        (3, 6),
        (7, 11),
    ]
    release_cuda_cache()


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


def test_compute_kdenlive_file_hash_cache_and_invalidation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = tmp_path / "asset.bin"
    original_payload = b"kdenlive-hash-payload-" * 64
    media.write_bytes(original_payload)
    expected = hashlib.md5(original_payload).hexdigest()
    resolved_media = media.resolve()
    clear_kdenlive_hash_cache()
    reads = {"open": 0}
    original_open = Path.open

    def counting_open(self: Path, *args: object, **kwargs: object) -> object:
        mode = str(kwargs.get("mode", args[0] if args else "r"))
        if self.resolve() == resolved_media and "r" in mode:
            reads["open"] += 1
        return original_open(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "open", counting_open)
    first = compute_kdenlive_file_hash(media)
    assert first == expected
    assert reads["open"] == 1
    second = compute_kdenlive_file_hash(media)
    assert second == expected
    assert reads["open"] == 1

    mutated_payload = b"replaced-media-same-path!" * 64
    media.write_bytes(mutated_payload)
    stat = media.stat()
    os.utime(
        media,
        ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
    )
    changed = compute_kdenlive_file_hash(media)
    assert changed == hashlib.md5(mutated_payload).hexdigest()
    assert changed != first
    assert reads["open"] == 2

    clear_kdenlive_hash_cache()
    recomputed = compute_kdenlive_file_hash(media)
    assert recomputed == changed
    assert reads["open"] == 3


def _make_webm(path: Path, *, alpha: bool) -> Path:
    ffmpeg = find_ffmpeg()
    command = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=64x64:d=1:r=10",
    ]
    if alpha:
        command.extend(
            [
                "-vf",
                "format=yuva420p,geq=r='255':g='0':b='0':a='128'",
                "-pix_fmt",
                "yuva420p",
            ]
        )
    else:
        command.extend(["-pix_fmt", "yuv420p"])
    command.extend(
        [
            "-c:v",
            "libvpx-vp9",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(path),
        ]
    )
    run_ffmpeg_safe(command, timeout=120.0, stage="perf_alpha_webm")
    return path


def test_probe_webm_has_alpha_cache_hit_and_invalidation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    alpha_webm = _make_webm(tmp_path / "alpha.webm", alpha=True)
    opaque_webm = _make_webm(tmp_path / "opaque.webm", alpha=False)
    clear_probe_cache()
    spawns: list[str] = []
    original_ffprobe = ffmpeg_module.run_ffmpeg_safe
    original_subprocess_run = ffmpeg_module.subprocess.run

    def counting_ffprobe(argv: list[str], **kwargs: object) -> object:
        spawns.append("ffprobe")
        return original_ffprobe(argv, **kwargs)  # type: ignore[arg-type]

    def counting_decode(argv: object, **kwargs: object) -> object:
        spawns.append("decode")
        return original_subprocess_run(argv, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(ffmpeg_module, "run_ffmpeg_safe", counting_ffprobe)
    monkeypatch.setattr(ffmpeg_module.subprocess, "run", counting_decode)
    assert probe_webm_has_alpha(alpha_webm) is True
    first_spawn_count = len(spawns)
    assert first_spawn_count >= 2

    assert probe_webm_has_alpha(alpha_webm) is True
    assert len(spawns) == first_spawn_count

    os.replace(opaque_webm, alpha_webm)
    stat = alpha_webm.stat()
    os.utime(
        alpha_webm,
        ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000),
    )
    assert probe_webm_has_alpha(alpha_webm) is False
    after_opaque = len(spawns)
    assert after_opaque > first_spawn_count

    assert probe_webm_has_alpha(alpha_webm) is False
    assert len(spawns) == after_opaque

    clear_probe_cache()
    assert probe_webm_has_alpha(alpha_webm) is False
    assert len(spawns) > after_opaque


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


def test_qa_sheet_parallel_extraction_is_deterministic_and_ordered(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import qa_sheet as qa_module

    project = tmp_path / "parallel_sheet.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")

    def fake_timing(_project: Path):
        root = ET.Element("mlt")
        profile = ET.SubElement(root, "profile")
        profile.set("width", "1920")
        profile.set("height", "1080")
        profile.set("frame_rate_num", "30")
        profile.set("frame_rate_den", "1")
        return root, 30, 1, 60

    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    monkeypatch.setattr(
        qa_module,
        "_parse_project_timing",
        fake_timing,
    )

    def fake_extract(_melt, _project, frame, dest_png, **_kwargs):
        time.sleep(0.03 if frame % 2 else 0.01)
        Image.new(
            "RGB",
            (64, 36),
            (frame * 4 % 255, 80, 160),
        ).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract)
    first = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "sheet_out_1",
        timestamps_sec=[0.2, 0.8, 1.4, 1.9],
        timeout_sec=0.0,
    )
    second = qa_module.generate_qa_contact_sheet(
        project,
        tmp_path / "sheet_out_2",
        timestamps_sec=[0.2, 0.8, 1.4, 1.9],
        timeout_sec=0.0,
    )
    assert first["ok"] is True, first
    assert second["ok"] is True, second
    assert first["frames"] == [6, 24, 42, 57]
    assert first["labels"] == [f"frame {frame}" for frame in first["frames"]]
    assert first["max_workers"] == 4
    assert Path(first["qa_sheet_path"]).read_bytes() == Path(
        second["qa_sheet_path"]
    ).read_bytes()
