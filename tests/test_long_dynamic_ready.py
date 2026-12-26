"""Phase 3 tests: long-form 4s..8s non-uniform dynamic format."""

from __future__ import annotations

import json
import statistics
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from vf_core import (
    DYNAMIC_A_ROLL_EFFECTS,
    DYNAMIC_BASE_MODALITIES,
    DYNAMIC_BROLL_PIPELINE_MOTION,
    DYNAMIC_FORMAT_ID,
    DYNAMIC_KEN_BURNS,
    DYNAMIC_MOGRAPH_MAX_DURATION_SEC,
    DYNAMIC_MOGRAPH_MAX_SPACING_SEC,
    DYNAMIC_MOGRAPH_MIN_DURATION_SEC,
    DYNAMIC_MOGRAPH_MIN_SPACING_SEC,
    DYNAMIC_MOGRAPH_TEMPLATES,
    DYNAMIC_PUBLISHED_NAME,
    DYNAMIC_TRANSITIONS,
    DynamicVisualBlock,
    VaultEnumCatalog,
    dynamic_visual_metrics,
    load_recipe_spec,
    plan_dynamic_visual_blocks,
    validate_dynamic_visual_blocks,
    validate_edit_plan,
)
from vf_core.dynamic_visual import _has_rigid_periodic_repetition
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    build_slot_ken_burns_keyframes,
    compile_kdenlive_project,
)

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
TOOLS_DIR = ROOT / "tools"
for extra_path in (ROOT, TESTS_DIR, TOOLS_DIR):
    if str(extra_path) not in sys.path:
        sys.path.insert(0, str(extra_path))

import generate_showcase_fixtures as showcase_fixtures  # noqa: E402
import run_full_showcase as showcase_runner  # noqa: E402
from test_mlt_invariants import assert_mlt_keyframe_invariants  # noqa: E402
from vf_mograph.camera_fx import build_camera_fx_keyframes  # noqa: E402

from vf_core.envelope import _apply_v1_camera_fx  # noqa: E402


def _dynamic_vault() -> tuple[VaultEnumCatalog, dict[str, Any]]:
    catalog = VaultEnumCatalog(
        schema_version=1,
        tags_by_type={
            "video": ["tema:tech", "tipo:video", "orient:landscape"],
            "image": ["tema:tech", "tipo:image", "orient:landscape"],
            "sfx": [
                "sfx:whoosh",
                "sfx:pop",
                "sfx:click",
                "sfx:impact",
                "tipo:sfx",
            ],
            "music": [
                "music:tech",
                "music:ambient",
                "tipo:music",
            ],
        },
        labels=[],
        audio_ids={
            "sfx": ["1:Whoosh", "2:Pop", "3:Click", "5:Impact"],
            "music": ["9:Tech Pulse", "10:Ambient"],
        },
        updated_at_utc="2026-01-01T00:00:00+00:00",
    )
    sfx_items = [
        {"id": 1, "title": "Whoosh", "tags": ["sfx:whoosh"], "category": "whoosh"},
        {"id": 2, "title": "Pop", "tags": ["sfx:pop"], "category": "pop"},
        {"id": 3, "title": "Click", "tags": ["sfx:click"], "category": "click"},
        {"id": 5, "title": "Impact", "tags": ["sfx:impact"], "category": "impact"},
    ]
    music_items = [
        {"id": 9, "title": "Tech Pulse", "tags": ["music:tech"]},
        {"id": 10, "title": "Ambient", "tags": ["music:ambient"]},
    ]
    video_records = [
        {
            "id": 13,
            "tags": ["tema:tech", "tipo:video", "orient:landscape"],
            "required_tag": "tema:tech",
        },
        {
            "id": 15,
            "tags": ["tema:tech", "tipo:video", "orient:landscape"],
            "required_tag": "tema:tech",
        },
    ]
    image_records = [
        {
            "id": 14,
            "tags": ["tema:tech", "tipo:image", "orient:landscape"],
            "required_tag": "tema:tech",
        },
        {
            "id": 16,
            "tags": ["tema:tech", "tipo:image", "orient:landscape"],
            "required_tag": "tema:tech",
        },
    ]
    vault_info: dict[str, Any] = {
        "data_dir": "/tmp/dynamic_vault",
        "catalog": catalog.model_dump(mode="json"),
        "video": video_records[0],
        "image": image_records[0],
        "videos": video_records,
        "images": image_records,
        "sfx_items": sfx_items,
        "music_items": music_items,
        "music": music_items[0],
    }
    return catalog, vault_info


def _assert_cadence(blocks: list[DynamicVisualBlock], total: float) -> None:
    assert blocks
    assert blocks[0].start_sec == pytest.approx(0.0, abs=1e-6)
    assert blocks[-1].end_sec == pytest.approx(total, abs=1e-5)
    for previous, current in zip(blocks, blocks[1:], strict=False):
        assert current.start_sec == pytest.approx(previous.end_sec, abs=1e-5)
    for block in blocks:
        assert 4.0 - 1e-4 <= block.duration_sec <= 8.0 + 1e-4


def test_dynamic_planner_cadence_and_edge_durations() -> None:
    for duration in (8.0, 11.0, 60.0, 600.0):
        blocks = plan_dynamic_visual_blocks(duration, [], seed=42)
        _assert_cadence(blocks, duration)
        assert validate_dynamic_visual_blocks(blocks, duration) == []
    with pytest.raises(ValueError, match="4.0"):
        plan_dynamic_visual_blocks(3.9, [], seed=42)
    with pytest.raises(ValueError, match="4.0"):
        plan_dynamic_visual_blocks(0.0, [], seed=42)

    eleven = plan_dynamic_visual_blocks(11.0, [], seed=42)
    assert len(eleven) >= 2
    assert abs(
        eleven[0].duration_sec - eleven[1].duration_sec
    ) >= 0.6 - 1e-4


def test_dynamic_planner_long_ten_minutes_non_uniformity_and_layers() -> None:
    total = 600.0
    speech_segments = [
        {
            "edited_start_sec": index * 5.0,
            "edited_end_sec": index * 5.0 + 4.5,
            "text": f"fala dinâmica número {index}",
        }
        for index in range(120)
    ]
    blocks = plan_dynamic_visual_blocks(
        total,
        speech_segments,
        seed=42,
    )
    _assert_cadence(blocks, total)
    assert validate_dynamic_visual_blocks(blocks, total) == []
    metrics = dynamic_visual_metrics(blocks, total)
    assert metrics["block_count"] >= 75
    assert metrics["duration_min_sec"] >= 4.0 - 1e-4
    assert metrics["duration_max_sec"] <= 8.0 + 1e-4
    assert metrics["duration_stdev_sec"] >= 0.85
    durations = metrics["durations"]
    assert not _has_rigid_periodic_repetition(durations)
    for period in range(2, 7):
        matches = sum(
            1
            for index in range(period, len(durations))
            if abs(durations[index] - durations[index - period]) <= 1e-6
        )
        assert matches / max(1, len(durations) - period) <= 0.60

    assert set(DYNAMIC_BASE_MODALITIES) <= set(metrics["modalidades"])
    modality_counts = metrics["modality_counts"]
    assert modality_counts["a_roll_fx"] > 0
    assert modality_counts["broll_video"] > 0
    assert modality_counts["broll_image"] > 0
    assert metrics["has_mograph"] is True
    assert metrics["has_subtitles"] is True
    assert any(block.speech_text for block in blocks)

    fx_values = metrics["a_roll_fx_sequence"]
    assert fx_values
    assert set(fx_values) <= set(DYNAMIC_A_ROLL_EFFECTS)
    assert all(
        fx_values[index] != fx_values[index - 1]
        for index in range(1, len(fx_values))
    )
    assert len(set(fx_values)) >= 5

    broll_blocks = [
        block
        for block in blocks
        if block.modality in {"broll_video", "broll_image"}
    ]
    assert len({block.transition_in for block in broll_blocks}) >= 2
    assert len({block.transition_out for block in broll_blocks}) >= 2
    assert {block.transition_in for block in broll_blocks} <= set(
        DYNAMIC_TRANSITIONS
    )
    assert len({block.ken_burns for block in broll_blocks}) >= 4
    assert {block.ken_burns for block in broll_blocks} <= set(DYNAMIC_KEN_BURNS)
    assert all(
        broll_blocks[index].ken_burns != broll_blocks[index - 1].ken_burns
        for index in range(1, len(broll_blocks))
    )
    max_run = 0
    current_run = 0
    previous_modality = None
    for block in blocks:
        if block.modality == previous_modality:
            current_run += 1
        else:
            previous_modality = block.modality
            current_run = 1
        max_run = max(max_run, current_run)
        if block.modality == "broll_image":
            assert current_run == 1
    assert max_run <= 2

    pip_blocks = [block for block in broll_blocks if block.pip_narrator]
    assert pip_blocks
    fraction = len(pip_blocks) / len(broll_blocks)
    assert 0.25 - 1e-3 <= fraction <= 0.40 + 1e-3
    for block in pip_blocks:
        assert block.duration_sec >= 4.0 - 1e-4
        assert not block.has_mograph
        assert block.pip_corner in {"top_left", "top_right"}

    mograph_blocks = [block for block in blocks if block.has_mograph]
    assert len(mograph_blocks) >= 10
    starts = [float(block.mograph_start_sec) for block in mograph_blocks]
    spacings = [
        starts[index] - starts[index - 1]
        for index in range(1, len(starts))
    ]
    assert all(
        DYNAMIC_MOGRAPH_MIN_SPACING_SEC - 1e-3
        <= spacing
        <= DYNAMIC_MOGRAPH_MAX_SPACING_SEC + 1e-3
        for spacing in spacings
    )
    assert statistics.pstdev(spacings) >= 3.0
    assert len(set(spacings)) > 3
    for block in mograph_blocks:
        assert block.mograph_template in DYNAMIC_MOGRAPH_TEMPLATES
        assert (
            DYNAMIC_MOGRAPH_MIN_DURATION_SEC - 1e-4
            <= block.mograph_duration_sec
            <= DYNAMIC_MOGRAPH_MAX_DURATION_SEC + 1e-4
        )
        assert block.mograph_start_sec is not None
        assert block.mograph_end_sec is not None
        assert block.mograph_start_sec >= block.start_sec - 1e-4
        assert block.mograph_end_sec <= block.end_sec + 1e-4
        assert block.mograph_safe_area is True
        assert block.mograph_dock
    assert all(
        mograph_blocks[index].mograph_template
        != mograph_blocks[index - 1].mograph_template
        for index in range(1, len(mograph_blocks))
    )


def test_dynamic_edit_plan_contains_all_layers_and_audio_captions() -> None:
    recipe = load_recipe_spec(
        ROOT / "recipes" / "long_dynamic_ready_16x9.md"
    )
    assert recipe.slug == DYNAMIC_FORMAT_ID
    assert recipe.aspect_preset == "landscape_16_9"
    assert recipe.pip_mode == "auto"
    assert recipe.caption_preset == "editorial_gold"
    assert recipe.hide_v1 is False
    assert recipe.broll_coverage_target[0] < 0.99
    assert set(recipe.allowed_camera_fx) == set(DYNAMIC_A_ROLL_EFFECTS)
    assert set(recipe.allowed_mograph_templates) == set(
        DYNAMIC_MOGRAPH_TEMPLATES
    )
    assert recipe.sfx_min_gap_sec >= 10.0
    assert recipe.captions_mode == "smart"

    catalog, vault_info = _dynamic_vault()
    duration = 600.0
    plan = showcase_fixtures.build_showcase_edit_plan(
        edited_duration_sec=duration,
        recipe=recipe,
        vault_enum=catalog,
        vault_info=vault_info,
        recipe_slug=recipe.slug,
        screenshot_path="/tmp/vf_dynamic_site.png",
    )
    assert validate_edit_plan(plan, recipe, catalog, duration) == []
    assert plan.recipe_slug == recipe.slug
    assert {item.kind for item in plan.brolls} == {"video", "image"}
    assert plan.camera_fx
    assert {item.effect for item in plan.camera_fx} <= set(
        DYNAMIC_A_ROLL_EFFECTS
    )
    assert plan.mographs
    assert {item.template for item in plan.mographs} <= set(
        DYNAMIC_MOGRAPH_TEMPLATES
    )
    assert plan.music
    assert plan.sfx
    assert all(
        plan.sfx[index].at_sec - plan.sfx[index - 1].at_sec
        >= recipe.sfx_min_gap_sec - 1e-6
        for index in range(1, len(plan.sfx))
    )
    assert len(plan.sfx) < len(plan.brolls) + len(plan.mographs)
    assert plan.captions.enabled is True
    assert plan.captions.mode == "smart"
    assert plan.captions.safe_area_enforced is True
    assert all(item.pip_narrator is not None for item in plan.brolls)
    pip_count = sum(1 for item in plan.brolls if item.pip_narrator)
    assert 0.25 - 1e-3 <= pip_count / len(plan.brolls) <= 0.40 + 1e-3
    assert {item.transition_in for item in plan.brolls} <= set(
        DYNAMIC_TRANSITIONS
    )
    assert {item.transition_out for item in plan.brolls} <= set(
        DYNAMIC_TRANSITIONS
    )
    assert len({item.transition_in for item in plan.brolls}) >= 2
    assert len({item.transition_out for item in plan.brolls}) >= 2
    assert len({item.motion for item in plan.brolls}) >= 4

    with pytest.raises(showcase_fixtures.FixtureError, match="4s"):
        showcase_fixtures.build_showcase_edit_plan(
            edited_duration_sec=3.5,
            recipe=recipe,
            vault_enum=catalog,
            vault_info=vault_info,
            recipe_slug=recipe.slug,
            screenshot_path="/tmp/vf_dynamic_site.png",
        )
    empty_info = {
        "videos": [],
        "images": [],
        "video": {},
        "image": {},
        "sfx_items": vault_info["sfx_items"],
        "music_items": vault_info["music_items"],
    }
    with pytest.raises(
        showcase_fixtures.FixtureError,
        match="missing_broll_pools",
    ):
        showcase_fixtures.build_showcase_edit_plan(
            edited_duration_sec=60.0,
            recipe=recipe,
            vault_enum=catalog,
            vault_info=empty_info,
            recipe_slug=recipe.slug,
            screenshot_path="/tmp/vf_dynamic_site.png",
        )


def _block_records(
    blocks: list[DynamicVisualBlock],
) -> list[dict[str, Any]]:
    return [
        {
            "index": block.index,
            "block_id": block.block_id,
            "start_sec": block.start_sec,
            "end_sec": block.end_sec,
            "modality": block.modality,
            "camera_fx": block.camera_fx,
            "transition_in": block.transition_in,
            "transition_out": block.transition_out,
            "ken_burns": block.ken_burns,
            "pip_narrator": block.pip_narrator,
            "pip_corner": block.pip_corner,
            "mograph_template": block.mograph_template,
            "mograph_start_sec": block.mograph_start_sec,
            "mograph_end_sec": block.mograph_end_sec,
            "mograph_dock": block.mograph_dock,
            "mograph_safe_area": block.mograph_safe_area,
            "speech_text": block.speech_text,
        }
        for block in blocks
    ]


def test_dynamic_mlt_integrity_and_style_audit(tmp_path: Path) -> None:
    duration = 60.0
    fps = 30
    total_frames = int(round(duration * fps))
    profile = KdenliveProfile(
        width=1920,
        height=1080,
        fps_num=fps,
        fps_den=1,
    )
    blocks = plan_dynamic_visual_blocks(duration, [], seed=42)
    assert validate_dynamic_visual_blocks(blocks, duration) == []
    metrics = dynamic_visual_metrics(blocks, duration)

    source = tmp_path / "source.mp4"
    broll_video = tmp_path / "broll.mp4"
    broll_image = tmp_path / "broll.png"
    motion_webm = tmp_path / "motion.webm"
    audio = tmp_path / "audio.wav"
    for path in (source, broll_video, broll_image, motion_webm, audio):
        path.write_bytes(f"asset:{path.name}".encode())
    asset_frames = total_frames * 2

    def _video_clip(
        asset_id: str,
        *,
        start_frame: int,
        duration_frames: int,
        source_in_frame: int = 0,
        transform: list[KdenliveTransformKeyframe] | None = None,
        fade_in: int = 0,
        fade_out: int = 0,
    ) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id=asset_id,
            timeline_in_frame=start_frame,
            source_in_frame=source_in_frame,
            duration_frames=duration_frames,
            av_group_key=f"{asset_id}-{start_frame}",
            transform_keyframes=list(transform or []),
            video_fade_in_frames=fade_in,
            video_fade_out_frames=fade_out,
        )

    def _transform_keyframes(
        motion: str,
        duration_frames: int,
    ) -> list[KdenliveTransformKeyframe]:
        raw = build_slot_ken_burns_keyframes(
            motion,
            slot_x=0,
            slot_y=0,
            slot_w=1920,
            slot_h=1080,
            duration_frames=duration_frames,
            fps=fps,
        )
        return [
            KdenliveTransformKeyframe(
                frame_offset=int(item["frame_offset"]),
                x=int(item["x"]),
                y=int(item["y"]),
                width=int(item["width"]),
                height=int(item["height"]),
                opacity=float(item["opacity"]),
                rotation=float(item["rotation"]),
            )
            for item in raw
        ]

    v1_base = KdenliveTrackSpec(
        name="V1 Principal",
        kind="video",
        clips=[
            _video_clip(
                "source",
                start_frame=0,
                duration_frames=total_frames,
            )
        ],
    )
    camera_items: list[dict[str, Any]] = []
    for block in blocks:
        if block.modality != "a_roll_fx" or not block.camera_fx:
            continue
        block_frames = max(1, int(round(block.duration_sec * fps)))
        camera_items.append(
            {
                "start_sec": block.start_sec,
                "end_sec": block.end_sec,
                "effect": block.camera_fx,
                "keyframes": build_camera_fx_keyframes(
                    block.camera_fx,  # type: ignore[arg-type]
                    duration_frames=block_frames,
                    width=1920,
                    height=1080,
                    fps=fps,
                ),
            }
        )
    v1_track = _apply_v1_camera_fx(v1_base, camera_items, profile)

    broll_clips: list[KdenliveClipItem] = []
    motion_clips: list[KdenliveClipItem] = []
    pip_clips: list[KdenliveClipItem] = []
    for block in blocks:
        start_frame = int(round(block.start_sec * fps))
        end_frame = int(round(block.end_sec * fps))
        duration_frames = max(1, end_frame - start_frame)
        if block.modality in {"broll_video", "broll_image"}:
            asset_id = (
                "broll_video"
                if block.modality == "broll_video"
                else "broll_image"
            )
            motion = DYNAMIC_BROLL_PIPELINE_MOTION.get(
                str(block.ken_burns or ""),
                "zoom_in",
            )
            broll_clips.append(
                _video_clip(
                    asset_id,
                    start_frame=start_frame,
                    duration_frames=duration_frames,
                    transform=_transform_keyframes(motion, duration_frames),
                    fade_in=(
                        0
                        if block.transition_in in {"cut", "slide_right", "slide_up"}
                        else 4
                    ),
                    fade_out=(
                        0
                        if block.transition_out in {"cut", "slide_right", "slide_up"}
                        else 4
                    ),
                )
            )
        if block.has_mograph:
            assert block.mograph_start_sec is not None
            assert block.mograph_end_sec is not None
            mg_start = int(round(block.mograph_start_sec * fps))
            mg_end = int(round(block.mograph_end_sec * fps))
            motion_clips.append(
                _video_clip(
                    "motion_webm",
                    start_frame=mg_start,
                    duration_frames=max(1, mg_end - mg_start),
                )
            )
        if block.pip_narrator:
            pip_clips.append(
                _video_clip(
                    "source",
                    start_frame=start_frame,
                    duration_frames=duration_frames,
                    source_in_frame=start_frame % max(1, total_frames - duration_frames),
                )
            )

    audio_clips = [
        KdenliveClipItem(
            asset_id="audio",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=total_frames,
        )
    ]
    sfx_clips: list[KdenliveClipItem] = []
    for block in blocks:
        if block.index % 6 == 0:
            start_frame = int(round(block.start_sec * fps))
            sfx_clips.append(
                KdenliveClipItem(
                    asset_id="audio",
                    timeline_in_frame=start_frame,
                    source_in_frame=0,
                    duration_frames=min(12, max(1, total_frames - start_frame)),
                )
            )
    tracks = [
        KdenliveTrackSpec(name="A1 Voz", kind="audio", clips=audio_clips),
        KdenliveTrackSpec(name="A2 SFX", kind="audio", clips=sfx_clips),
        KdenliveTrackSpec(name="A3 Música", kind="audio", clips=audio_clips),
        v1_track,
        KdenliveTrackSpec(name="V2 B-Roll", kind="video", clips=broll_clips),
        KdenliveTrackSpec(name="V3 PiP", kind="video", clips=pip_clips),
        KdenliveTrackSpec(
            name="V4 Motion",
            kind="video",
            clips=motion_clips,
        ),
    ]
    ass_path = tmp_path / "dynamic.kdenlive.ass"
    ass_path.write_text(
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize\n"
        "Style: editorial_gold,Arial,54\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Text\n"
        "Dialogue: 0,0:00:00.00,0:00:02.00,editorial_gold,Olá\n",
        encoding="utf-8",
    )
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=asset_frames,
                width=1920,
                height=1080,
                fps_num=fps,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="broll_video",
                path=str(broll_video),
                kind="video",
                duration_frames=asset_frames,
                width=1920,
                height=1080,
                fps_num=fps,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="broll_image",
                path=str(broll_image),
                kind="image",
                duration_frames=asset_frames,
                width=1920,
                height=1080,
            ),
            KdenliveAsset(
                asset_id="motion_webm",
                path=str(motion_webm),
                kind="video",
                duration_frames=asset_frames,
                width=1920,
                height=1080,
                fps_num=fps,
                fps_den=1,
            ),
            KdenliveAsset(
                asset_id="audio",
                path=str(audio),
                kind="audio",
                duration_frames=asset_frames,
                sample_rate=48000,
                channels=2,
                audio_index=0,
            ),
        ],
        tracks=tracks,
        subtitle_ass_path=str(ass_path),
    )
    output = tmp_path / "dynamic.kdenlive"
    compile_kdenlive_project(spec, output)
    root_xml = ET.parse(output).getroot()
    assert_mlt_keyframe_invariants(root_xml)

    dynamic_plan_path = tmp_path / "dynamic_blocks.json"
    dynamic_plan_path.write_text(
        json.dumps(
            {
                "format_id": DYNAMIC_FORMAT_ID,
                "published_name": DYNAMIC_PUBLISHED_NAME,
                "total_duration_sec": duration,
                "blocks": _block_records(blocks),
                "metrics": metrics,
                "issues": [],
            }
        ),
        encoding="utf-8",
    )
    audit = showcase_runner._audit_style_long_project(
        output,
        key=DYNAMIC_FORMAT_ID,
        caption_preset="editorial_gold",
        pip_mode="auto",
        dynamic_plan_path=dynamic_plan_path,
    )
    assert audit["ok"] is True, audit["issues"]
    assert audit["metrics"]["captions_preset_ok"] is True
    assert audit["metrics"]["dynamic_plan"]["block_count"] == len(blocks)
    assert audit["metrics"]["ken_burns_entries"] >= len(broll_clips) - 1

    assert any(
        entry.get("key") == DYNAMIC_FORMAT_ID
        and entry.get("published_name") == DYNAMIC_PUBLISHED_NAME
        and entry.get("recipe_slug") == DYNAMIC_FORMAT_ID
        for entry in showcase_runner._STYLE_LONG_PROJECTS
    )


def test_dynamic_blocks_start_with_a_roll_fx_and_avoid_v2_at_zero() -> None:
    for duration in (8.0, 11.0, 60.0, 600.0):
        blocks = plan_dynamic_visual_blocks(duration, [], seed=42)
        _assert_cadence(blocks, duration)
        assert validate_dynamic_visual_blocks(blocks, duration) == []
        assert blocks[0].modality == "a_roll_fx"
        assert blocks[0].camera_fx
        assert blocks[0].start_sec == pytest.approx(0.0, abs=1e-6)
    eleven = plan_dynamic_visual_blocks(11.0, [], seed=42)
    assert len(eleven) == 2
    assert eleven[1].modality in {"broll_video", "broll_image"}

    recipe = load_recipe_spec(
        ROOT / "recipes" / "long_dynamic_ready_16x9.md"
    )
    catalog, vault_info = _dynamic_vault()
    plan = showcase_fixtures.build_showcase_edit_plan(
        edited_duration_sec=600.0,
        recipe=recipe,
        vault_enum=catalog,
        vault_info=vault_info,
        recipe_slug=recipe.slug,
        screenshot_path="/tmp/vf_dynamic_site.png",
    )
    assert plan.brolls
    assert min(item.start_sec for item in plan.brolls) > 0.0
    assert all(item.start_sec > 0.0 for item in plan.brolls)
