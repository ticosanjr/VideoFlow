from __future__ import annotations

import math
import struct
import wave
from collections import Counter
from pathlib import Path

from vf_audio.models import SfxPlacement
from vf_audio.pipeline import (
    MAX_SFX_REUSES,
    _ensure_sfx_pitch_variant,
    _rotate_sfx_placements,
    _sfx_repeated_file_warnings,
)


def _tone_wav(path: Path, *, seconds: float = 0.4, freq: float = 880.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = 48000
    frames = int(round(seconds * rate))
    pcm = bytearray()
    for index in range(frames):
        value = int(
            9000 * math.sin(2.0 * math.pi * freq * index / rate)
        )
        pcm.extend(struct.pack("<hh", value, value))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(pcm))
    return path


def test_rotate_sfx_24_cues_6_files_max_three_uses_with_pitch_variants(
    tmp_path: Path,
) -> None:
    output = tmp_path / "out"
    source_dir = tmp_path / "pool"
    files = [
        _tone_wav(
            source_dir / f"whoosh_{index}.wav",
            freq=620.0 + index * 90.0,
        )
        for index in range(6)
    ]
    placements = [
        (
            SfxPlacement(
                asset_id=f"whoosh_{index:02d}",
                local_path=str(files[index % len(files)]),
                at_sec=0.5 + index * 1.0,
                max_duration_sec=0.35,
                category="whoosh",
            ),
            files[index % len(files)],
        )
        for index in range(24)
    ]
    shared_cache = tmp_path / "shared_cache"
    rotated = _rotate_sfx_placements(
        placements,
        catalog={},
        output=output,
        shared_cache_dir=shared_cache,
    )
    assert len(rotated) == 24
    selected = [Path(local).resolve() for _placement, local in rotated]
    counts = Counter(selected)
    assert max(counts.values()) <= MAX_SFX_REUSES
    assert len(counts) >= math.ceil(24 / MAX_SFX_REUSES)
    original_keys = {path.resolve() for path in files}
    variants = [path for path in counts if path not in original_keys]
    assert variants
    for variant in variants:
        assert variant.is_file()
        assert "__vf_" in variant.name
        with wave.open(str(variant), "rb") as reader:
            assert reader.getnchannels() == 2
            assert reader.getsampwidth() == 2
            assert reader.getframerate() == 48000
    warnings = _sfx_repeated_file_warnings(
        rotated,
        catalog={},
        output=output,
        bases=(),
        edited_duration=120.0,
    )
    assert warnings == []
    # Deterministic second run reuses the same cached variant paths.
    rotated_again = _rotate_sfx_placements(
        placements,
        catalog={},
        output=output,
        shared_cache_dir=shared_cache,
    )
    assert [Path(local).resolve() for _p, local in rotated_again] == selected


def test_rotate_sfx_expands_compatible_categories_when_pool_is_small(
    tmp_path: Path,
) -> None:
    output = tmp_path / "out"
    whoosh = _tone_wav(tmp_path / "pool" / "whoosh.wav", freq=700)
    pop = _tone_wav(tmp_path / "pool" / "pop.wav", freq=1100)
    catalog = {
        "whoosh": {
            "candidate_id": "whoosh",
            "kind": "sfx",
            "provider": "local",
            "title": "Whoosh",
            "license": "local_curated",
            "local_path": str(whoosh.resolve()),
            "tags": ["sfx:whoosh"],
        },
        "pop": {
            "candidate_id": "pop",
            "kind": "sfx",
            "provider": "local",
            "title": "Pop",
            "license": "local_curated",
            "local_path": str(pop.resolve()),
            "tags": ["sfx:pop"],
        },
    }
    placements = [
        (
            SfxPlacement(
                asset_id=f"s{index}",
                candidate_id="whoosh",
                local_path=str(whoosh.resolve()),
                at_sec=0.5 + index,
                max_duration_sec=0.3,
                category="whoosh",
            ),
            whoosh.resolve(),
        )
        for index in range(6)
    ]
    rotated = _rotate_sfx_placements(
        placements,
        catalog=catalog,
        output=output,
        shared_cache_dir=tmp_path / "shared_cache",
    )
    selected = Counter(
        Path(local).resolve() for _placement, local in rotated
    )
    assert set(selected) == {whoosh.resolve(), pop.resolve()}
    assert max(selected.values()) <= MAX_SFX_REUSES


def test_sfx_repeated_file_warning_requires_more_than_three_uses() -> None:
    tone = Path("/tmp/vf_audio_phase3_guard_tone.wav")
    three = [
        (
            SfxPlacement(
                asset_id=f"s{index}",
                local_path=str(tone),
                at_sec=float(index),
                category="whoosh",
            ),
            tone,
        )
        for index in range(3)
    ]
    four = [
        *three,
        (
            SfxPlacement(
                asset_id="s3",
                local_path=str(tone),
                at_sec=3.0,
                category="whoosh",
            ),
            tone,
        ),
    ]
    assert _sfx_repeated_file_warnings(
        three,
        catalog={},
        output=Path("/tmp"),
        bases=(),
        edited_duration=30.0,
    ) == []
    warnings = _sfx_repeated_file_warnings(
        four,
        catalog={},
        output=Path("/tmp"),
        bases=(),
        edited_duration=30.0,
    )
    assert any(
        warning.startswith("audio_sfx_repeated_same_file:")
        and warning.endswith(":4x")
        for warning in warnings
    )

def test_rotate_sfx_12_explicit_local_path_single_file_max_three_uses(
    tmp_path: Path,
) -> None:
    output = tmp_path / "out"
    click = _tone_wav(tmp_path / "pool" / "sfx_click.wav", freq=700.0)
    placements = [
        (
            SfxPlacement(
                asset_id=f"click_{index}",
                local_path=str(click),
                at_sec=0.5 + index * 0.75,
                max_duration_sec=0.25,
                category="click",
            ),
            click,
        )
        for index in range(12)
    ]
    rotated = _rotate_sfx_placements(
        placements,
        catalog={},
        output=output,
        shared_cache_dir=tmp_path / "shared_cache",
    )
    selected = Counter(
        Path(local).resolve() for _placement, local in rotated
    )
    max_uses_per_sfx_file = max(selected.values())
    assert max_uses_per_sfx_file <= MAX_SFX_REUSES
    assert len(selected) >= math.ceil(12 / MAX_SFX_REUSES)
    variants = [path for path in selected if path != click.resolve()]
    assert variants
    for variant in variants:
        assert "__vf_" in variant.name
        with wave.open(str(variant), "rb") as reader:
            assert reader.getnchannels() == 2
            assert reader.getsampwidth() == 2
            assert reader.getframerate() == 48000
            assert reader.getnframes() > 0
    assert (
        _sfx_repeated_file_warnings(
            rotated,
            catalog={},
            output=output,
            bases=(),
            edited_duration=60.0,
        )
        == []
    )


def test_rotate_sfx_cross_category_shared_pool_global_cap_three(
    tmp_path: Path,
) -> None:
    output = tmp_path / "out"
    click = _tone_wav(tmp_path / "pool" / "sfx_click.wav", freq=700.0)
    pop = _tone_wav(tmp_path / "pool" / "sfx_pop_2.wav", freq=1100.0)
    catalog = {
        "click": {
            "candidate_id": "click",
            "kind": "sfx",
            "provider": "local",
            "title": "Click",
            "license": "local_curated",
            "local_path": str(click.resolve()),
            "tags": ["sfx:click"],
        },
        "pop": {
            "candidate_id": "pop",
            "kind": "sfx",
            "provider": "local",
            "title": "Pop",
            "license": "local_curated",
            "local_path": str(pop.resolve()),
            "tags": ["sfx:pop"],
        },
    }
    placements = [
        *[
            (
                SfxPlacement(
                    asset_id=f"click_{index}",
                    candidate_id="click",
                    local_path=str(click.resolve()),
                    at_sec=0.5 + index * 0.5,
                    max_duration_sec=0.25,
                    category="click",
                ),
                click.resolve(),
            )
            for index in range(10)
        ],
        *[
            (
                SfxPlacement(
                    asset_id=f"pop_{index}",
                    candidate_id="pop",
                    local_path=str(pop.resolve()),
                    at_sec=7.0 + index * 0.5,
                    max_duration_sec=0.25,
                    category="pop",
                ),
                pop.resolve(),
            )
            for index in range(10)
        ],
    ]
    rotated = _rotate_sfx_placements(
        placements,
        catalog=catalog,
        output=output,
        shared_cache_dir=tmp_path / "shared_cache",
    )
    selected = Counter(
        Path(local).resolve() for _placement, local in rotated
    )
    assert max(selected.values()) <= MAX_SFX_REUSES
    assert len(selected) >= math.ceil(20 / MAX_SFX_REUSES)
    assert (
        _sfx_repeated_file_warnings(
            rotated,
            catalog=catalog,
            output=output,
            bases=(),
            edited_duration=120.0,
        )
        == []
    )


def test_sfx_variant_corrupted_or_empty_cache_is_regenerated_atomically(
    tmp_path: Path,
) -> None:
    output = tmp_path / "out"
    source = _tone_wav(tmp_path / "pool" / "sfx_click.wav", freq=700.0)
    shared_cache = tmp_path / "shared_cache"
    first = _ensure_sfx_pitch_variant(
        source,
        1,
        output=output,
        shared_cache_dir=shared_cache,
    )
    assert first is not None
    assert first.is_file()
    first.write_bytes(b"")
    regenerated_zero = _ensure_sfx_pitch_variant(
        source,
        1,
        output=output,
        shared_cache_dir=shared_cache,
    )
    assert regenerated_zero == first.resolve()
    assert first.stat().st_size > 44
    with wave.open(str(first), "rb") as reader:
        assert reader.getnchannels() == 2
        assert reader.getframerate() == 48000
        assert reader.getnframes() > 0
    first.write_bytes(b"corrupted-cache-payload-not-a-wav" * 4)
    regenerated_corrupt = _ensure_sfx_pitch_variant(
        source,
        1,
        output=output,
        shared_cache_dir=shared_cache,
    )
    assert regenerated_corrupt == first.resolve()
    assert first.stat().st_size > 44
    with wave.open(str(first), "rb") as reader:
        assert reader.getnchannels() == 2
        assert reader.getsampwidth() == 2
        assert reader.getframerate() == 48000
        assert reader.getnframes() > 0
