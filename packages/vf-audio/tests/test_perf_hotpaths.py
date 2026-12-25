from __future__ import annotations

import tracemalloc
import wave
from pathlib import Path

import numpy as np
import pytest
from vf_core.ffmpeg import MediaProbe
from vf_core.kdenlive import KdenliveClipItem

from vf_audio import dialogue as dialogue_module
from vf_audio import providers as providers_module
from vf_audio.ducking import build_audio_envelope_from_wav


def _write_wav(
    path: Path,
    samples: np.ndarray,
    *,
    sample_rate: int = 48000,
) -> Path:
    array = np.asarray(samples)
    if array.ndim == 1:
        array = array.reshape(-1, 1)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(int(array.shape[1]))
        writer.setsampwidth(int(array.dtype.itemsize))
        writer.setframerate(sample_rate)
        writer.writeframes(array.tobytes())
    return path


def _read_wav_frames(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as reader:
        raw = reader.readframes(reader.getnframes())
        channels = reader.getnchannels()
    return np.frombuffer(raw, dtype="<i2").reshape(-1, channels)


def _reference_stitch(
    source_samples: np.ndarray,
    clips: list[KdenliveClipItem],
    *,
    fps_num: int,
    fps_den: int,
) -> np.ndarray:
    source = source_samples.astype("<i2").reshape(-1, 2)
    source_frames = source.shape[0]
    expected_frames = max(
        clip.timeline_in_frame + clip.duration_frames for clip in clips
    )
    expected_samples = max(
        0,
        int(
            round(
                expected_frames
                * dialogue_module._PCM48K_SAMPLE_RATE
                * fps_den
                / fps_num
            )
        ),
    )
    output = np.zeros((expected_samples, 2), dtype="<i2")
    cursor = 0
    for clip in clips:
        timeline_start = int(
            round(
                clip.timeline_in_frame
                * dialogue_module._PCM48K_SAMPLE_RATE
                * fps_den
                / fps_num
            )
        )
        timeline_end = int(
            round(
                (clip.timeline_in_frame + clip.duration_frames)
                * dialogue_module._PCM48K_SAMPLE_RATE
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
                    * dialogue_module._PCM48K_SAMPLE_RATE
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
        if available > 0:
            output[dest_start : dest_start + available] = source[
                safe_start : safe_start + available
            ]
            _reference_fades(
                output,
                dest_start=dest_start,
                clip_samples=clip_samples,
                available=available,
            )
        cursor = dest_start + clip_samples
    return output


def _reference_fades(
    output: np.ndarray,
    *,
    dest_start: int,
    clip_samples: int,
    available: int,
) -> None:
    fade_samples = min(
        int(round(dialogue_module._STITCH_MICROFADE_SEC * 48000)),
        int(round(clip_samples * 0.25)),
    )
    if fade_samples <= 1:
        return
    denominator = float(fade_samples - 1)
    count_in = min(fade_samples, available)
    if count_in > 0:
        ramp = np.arange(count_in, dtype=np.float64) / denominator
        region = output[dest_start : dest_start + count_in].astype(np.float64)
        region *= ramp[:, None]
        output[dest_start : dest_start + count_in] = np.clip(
            np.rint(region),
            -32768.0,
            32767.0,
        ).astype("<i2")
    tail_start_pos = max(0, clip_samples - fade_samples)
    end_pos = min(clip_samples, available)
    if end_pos > tail_start_pos:
        positions = np.arange(tail_start_pos, end_pos, dtype=np.float64)
        ramp = np.clip(
            (float(clip_samples - 1) - positions) / denominator,
            0.0,
            1.0,
        )
        dest_from = dest_start + tail_start_pos
        dest_to = dest_start + end_pos
        region = output[dest_from:dest_to].astype(np.float64)
        region *= ramp[:, None]
        output[dest_from:dest_to] = np.clip(
            np.rint(region),
            -32768.0,
            32767.0,
        ).astype("<i2")


def _reference_envelope(path: Path, *, hop_ms: int = 10) -> tuple[list[float], float]:
    with wave.open(str(path), "rb") as reader:
        channels = int(reader.getnchannels())
        sample_width = int(reader.getsampwidth())
        frame_rate = int(reader.getframerate())
        total_frames = int(reader.getnframes())
        if channels <= 0 or frame_rate <= 0 or total_frames <= 0:
            raise ValueError("invalid_audio_asset")
        bin_frames = max(1, int(round(frame_rate * hop_ms / 1000.0)))
        bins: list[float] = []
        while True:
            raw = reader.readframes(bin_frames)
            if not raw:
                break
            if sample_width == 2:
                values = np.frombuffer(raw, dtype="<i2").astype(np.float64)
                values /= 32768.0
            elif sample_width == 1:
                values = (
                    np.frombuffer(raw, dtype=np.uint8).astype(np.float64)
                    - 128.0
                ) / 128.0
            elif sample_width == 4:
                values = np.frombuffer(raw, dtype="<i4").astype(np.float64)
                values /= 2147483648.0
            else:
                raise ValueError("unsupported_audio_sample_width")
            usable = (values.size // channels) * channels
            if usable <= 0:
                continue
            frames = values[:usable].reshape(-1, channels)
            rms = float(np.sqrt(np.mean(frames * frames)))
            db = max(-120.0, 20.0 * float(np.log10(max(rms, 1e-9))))
            bins.append(round(db, 3))
    values = np.asarray(bins, dtype=np.float64)
    valid = values[values > -75.0]
    if valid.size == 0:
        noise_floor = -65.0
    else:
        noise_floor = float(
            max(-65.0, min(float(np.percentile(valid, 8.0)), -45.0))
        )
    return bins, round(noise_floor, 3)


def test_stitch_streaming_handles_eof_and_gaps(tmp_path: Path) -> None:
    frames = np.arange(48000, dtype=np.int64)
    source_samples = np.column_stack(
        [
            ((frames * 7) % 60000 - 30000).astype("<i2"),
            ((frames * 13) % 60000 - 30000).astype("<i2"),
        ]
    )
    source = _write_wav(tmp_path / "source.wav", source_samples)
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=30,
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=45,
            source_in_frame=10,
            duration_frames=15,
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=65,
            source_in_frame=999,
            duration_frames=10,
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=75,
            source_in_frame=29,
            duration_frames=5,
        ),
    ]
    dest = tmp_path / "stitched.wav"
    expected_samples = dialogue_module._stitch_clips_wav(
        source,
        clips,
        dest,
        fps_num=30,
        fps_den=1,
    )
    assert expected_samples == 80 * 1600
    stitched = _read_wav_frames(dest)
    expected = _reference_stitch(
        source_samples,
        clips,
        fps_num=30,
        fps_den=1,
    )
    assert stitched.shape == (expected_samples, 2)
    assert np.array_equal(stitched, expected)
    assert np.all(stitched[30 * 1600 : 45 * 1600] == 0)
    assert np.all(stitched[65 * 1600 : 75 * 1600] == 0)
    assert np.all(stitched[76 * 1600 : 80 * 1600] == 0)


def test_stitch_streaming_fade_across_chunk_boundary(tmp_path: Path) -> None:
    source_frames = 90000
    source_samples = np.column_stack(
        [
            np.full(source_frames, 20000, dtype="<i2"),
            np.full(source_frames, -20000, dtype="<i2"),
        ]
    )
    source = _write_wav(tmp_path / "source.wav", source_samples)
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=50,
        )
    ]
    dest = tmp_path / "stitched.wav"
    expected_samples = dialogue_module._stitch_clips_wav(
        source,
        clips,
        dest,
        fps_num=30,
        fps_den=1,
    )
    assert expected_samples == 80000
    assert expected_samples > dialogue_module._STITCH_CHUNK_FRAMES
    stitched = _read_wav_frames(dest)
    expected = _reference_stitch(
        source_samples,
        clips,
        fps_num=30,
        fps_den=1,
    )
    assert np.array_equal(stitched, expected)
    tail_start = expected_samples - 240
    assert int(stitched[tail_start, 0]) == 20000
    assert int(stitched[tail_start + 1, 0]) < 20000
    assert int(stitched[-1, 0]) == 0
    assert int(stitched[-1, 1]) == 0


def test_envelope_vectorized_matches_reference_with_tail(
    tmp_path: Path,
) -> None:
    rate = 8000
    bin_frames = 80
    total_frames = bin_frames * 1003 + 37
    for sample_width in (1, 2, 4):
        path = tmp_path / f"pcm_{sample_width}.wav"
        count = total_frames * 2
        indices = np.arange(count, dtype=np.int64)
        if sample_width == 1:
            samples = ((indices * 7) % 200 + 20).astype(np.uint8)
            samples = samples.reshape(-1, 2)
        elif sample_width == 2:
            samples = ((indices * 37) % 40000 - 20000).astype("<i2")
            samples = samples.reshape(-1, 2)
        else:
            samples = (
                (indices * 1234567) % 1_000_000_000 - 500_000_000
            ).astype("<i4").reshape(-1, 2)
        _write_wav(path, samples, sample_rate=rate)
        reference_bins, reference_floor = _reference_envelope(path)
        envelope = build_audio_envelope_from_wav(path)
        assert envelope.sample_rate == rate
        assert envelope.hop_ms == 10
        assert len(reference_bins) == 1004
        assert len(envelope.rms_db_10ms) == len(reference_bins)
        assert envelope.noise_floor_db == pytest.approx(reference_floor, abs=0.001)
        max_diff = max(
            abs(float(actual) - float(expected))
            for actual, expected in zip(
                envelope.rms_db_10ms,
                reference_bins,
                strict=True,
            )
        )
        assert max_diff <= 0.001


def test_local_candidates_invalid_wav_falls_back_to_ffprobe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = tmp_path / "media"
    broken = media / "sfx" / "broken.wav"
    broken.parent.mkdir(parents=True)
    broken.write_bytes(b"not a real wav file")
    calls: list[Path] = []

    def fake_probe(path: Path) -> MediaProbe:
        calls.append(Path(path))
        return MediaProbe(
            path=str(Path(path).resolve()),
            duration_sec=1.0,
            has_audio=True,
            sample_rate=48000,
            channels=2,
        )

    monkeypatch.setattr(providers_module, "probe_media", fake_probe)
    candidates = providers_module._local_candidates(
        "broken",
        "sfx",
        1,
        media,
    )
    assert calls == [broken]
    assert len(candidates) == 1
    assert Path(candidates[0].local_path) == broken.resolve()
    assert candidates[0].duration_sec == pytest.approx(1.0)
    assert candidates[0].sample_rate == 48000
    assert candidates[0].channels == 2


def test_local_candidates_ranks_wav_without_ffprobe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    media = tmp_path / "media"
    wav_samples = np.zeros((4800, 2), dtype="<i2")
    for index in range(38):
        _write_wav(media / f"bed_{index:02d}.wav", wav_samples)
    for index in range(2):
        _write_wav(media / f"whoosh_{index:02d}.wav", wav_samples)

    def forbidden_probe(path: Path) -> MediaProbe:
        raise AssertionError(f"probe_media should not be called for {path}")

    monkeypatch.setattr(providers_module, "probe_media", forbidden_probe)
    candidates = providers_module._local_candidates(
        "whoosh",
        "sfx",
        1,
        media,
    )
    assert len(candidates) == 1
    assert candidates[0].title == "whoosh_00"

    mp3_media = tmp_path / "mp3"
    _write_wav(mp3_media / "whoosh_00.mp3", wav_samples)
    _write_wav(mp3_media / "whoosh_01.mp3", wav_samples)
    probe_calls: list[Path] = []

    def fake_probe(path: Path) -> MediaProbe:
        probe_calls.append(Path(path))
        return MediaProbe(
            path=str(Path(path).resolve()),
            duration_sec=0.3,
            has_audio=True,
            sample_rate=48000,
            channels=2,
        )

    monkeypatch.setattr(providers_module, "probe_media", fake_probe)
    mp3_candidates = providers_module._local_candidates(
        "whoosh",
        "sfx",
        1,
        mp3_media,
    )
    assert len(mp3_candidates) == 1
    assert probe_calls == [mp3_media / "whoosh_00.mp3"]


def test_stitch_streaming_memory_bounded_for_300s_source(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source_300s.wav"
    rate = 48000
    total_frames = rate * 300
    chunk = np.zeros((65536, 2), dtype="<i2")
    with wave.open(str(source), "wb") as writer:
        writer.setnchannels(2)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        remaining = total_frames
        while remaining > 0:
            count = min(65536, remaining)
            writer.writeframes(chunk[:count].tobytes())
            remaining -= count
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=index * 150,
            source_in_frame=index * 300,
            duration_frames=150,
        )
        for index in range(12)
    ]
    dest = tmp_path / "stitched_60s.wav"
    tracemalloc.start()
    try:
        expected = dialogue_module._stitch_clips_wav(
            source,
            clips,
            dest,
            fps_num=30,
            fps_den=1,
        )
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert expected == 60 * rate
    assert peak < 32 * 1024 * 1024
