"""Fase 6: matriz consolidada de regressão (10 casos críticos) e XML MLT.

Cobre explicitamente:
1. cough flag compartilhado entre os dois motores;
2. invariante de lip-sync após normalização/coalescência;
3. enum fechado de SFX (`audio_ids`);
4. dock MoGraph e relocação face-safe;
5. crop PiP e ordem de filtros (crop/drawbox/fades);
6. fallback seguro sem Haar cascade em OpenCV 5;
7. `orientation_mismatch`;
8. `entry_exceeds_producer_out`;
9. Shorts 9:16 (XML + validação);
10. XML dos 3 estilos (`long_dark_full_broll`, `long_broll_narrator_overlay`,
    `long_dynamic_ready_16x9`) sem `v4_crop_missing`,
    `pip_fade_before_drawbox`, `orientation_mismatch`,
    `entry_exceeds_producer_out`, `camera_fx_flash_gap` ou
    `spatial_collision`.
"""

from __future__ import annotations

import json
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args

import numpy as np
import pytest
from pydantic import TypeAdapter
from vf_decup import models as decup_models
from vf_decup.planner import _normalize_split_segments
from vf_mograph import pipeline as mograph_pipeline
from vf_mograph.models import MotionPlacement

from vf_core import face_framing
from vf_core import scene_map as scene_map_module
from vf_core.contracts import (
    AssetEntry,
    JobState,
    StageManifest,
    VaultEnumCatalog,
    write_json_atomic,
)
from vf_core.edit_plan import (
    CaptionIntent,
    EditPlan,
    SfxIntent,
    validate_edit_plan,
)
from vf_core.envelope import BaseTimeline, compile_envelope_kdenlive
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)
from vf_core.recipe_spec import load_recipe_spec
from vf_core.results_audit import audit_kdenlive_xml
from vf_core.scene_map import SceneMap
from vf_core.validator import (
    check_spatial_collisions,
    validate_final_project,
    validate_pre_finalize,
)

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_XML_CODES = frozenset(
    {
        "v4_crop_missing",
        "pip_fade_before_drawbox",
        "orientation_mismatch",
        "entry_exceeds_producer_out",
        "camera_fx_flash_gap",
        "camera_fx_micro_gap",
        "spatial_collision",
    }
)

_ASS_TEXT = (
    "[Script Info]\n"
    "ScriptType: v4.00+\n"
    "[V4+ Styles]\n"
    "Format: Name, Fontname, Fontsize\n"
    "Style: editorial_gold,Arial,54\n"
    "[Events]\n"
    "Format: Layer, Start, End, Style, Text\n"
    "Dialogue: 0,0:00:00.00,0:00:02.00,editorial_gold,Olá\n"
)


def _prop(name: str, value: Any) -> str:
    return f'<property name="{name}">{value}</property>'


def _segment(
    clip_id: str,
    *,
    source_in_frame: int,
    source_out_frame: int,
    timeline_in_frame: int,
    timeline_out_frame: int,
    audio_source_in_sample: int,
    audio_source_out_sample: int,
    audio_timeline_in_sample: int,
    audio_timeline_out_sample: int,
) -> decup_models.CutSegment:
    return decup_models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_out_frame,
        audio_source_in_sample=audio_source_in_sample,
        audio_source_out_sample=audio_source_out_sample,
        audio_timeline_in_sample=audio_timeline_in_sample,
        audio_timeline_out_sample=audio_timeline_out_sample,
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=audio_source_in_sample,
        last_word_end_sample=audio_source_out_sample,
        applied_join_in="hard",
    )


def _base_timeline(
    root: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    duration_sec: float = 6.0,
    split_v1: bool = False,
) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    source = root / "source.mp4"
    source.write_bytes(b"source")
    profile = KdenliveProfile(
        width=width,
        height=height,
        fps_num=30,
        fps_den=1,
    )
    total_frames = int(round(duration_sec * 30))
    if split_v1:
        third = max(1, total_frames // 3)
        spans = [(0, third), (third, third), (third * 2, total_frames - third * 2)]
        clips = [
            KdenliveClipItem(
                asset_id="source",
                timeline_in_frame=start,
                source_in_frame=start,
                duration_frames=count,
                av_group_key=f"cut-{index}",
            )
            for index, (start, count) in enumerate(spans)
        ]
    else:
        clips = [
            KdenliveClipItem(
                asset_id="source",
                timeline_in_frame=0,
                source_in_frame=0,
                duration_frames=total_frames,
                av_group_key="cut-1",
            )
        ]
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=duration_sec,
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=total_frames,
                width=width,
                height=height,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )
    base_path = root / "_dados" / "state" / "base_timeline.json"
    write_json_atomic(base_path, base)
    return base_path, source


def _manifest_path(root: Path, name: str, manifest: StageManifest) -> Path:
    path = root / "_dados" / "manifests" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(path, manifest)
    return path


def _write_dummy(root: Path, relative: str, content: bytes = b"x") -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def _build_style_fixture(
    tmp_path: Path,
    style: str,
) -> dict[str, Any]:
    root = tmp_path / style
    base_path, source = _base_timeline(
        root,
        duration_sec=6.0,
        split_v1=style == "long_dynamic_ready_16x9",
    )
    broll_1 = _write_dummy(root, "assets/broll/broll_1.mp4")
    broll_2 = _write_dummy(root, "assets/broll/broll_2.mp4")
    pip_file = _write_dummy(root, "assets/broll/facepip_1.mp4")
    card_file = _write_dummy(root, "assets/motion/card_1.webm")
    ass_file = root / "legendas" / "captions.ass"
    ass_file.parent.mkdir(parents=True, exist_ok=True)
    ass_file.write_text(_ASS_TEXT, encoding="utf-8")

    if style == "long_dark_full_broll":
        broll_windows = [(0.0, 3.0), (3.0, 6.0)]
        pip_window: tuple[float, float] | None = None
        camera_window: tuple[float, float] | None = None
        hide_v1 = True
    elif style == "long_broll_narrator_overlay":
        broll_windows = [(0.0, 3.0), (3.0, 6.0)]
        pip_window = (0.0, 6.0)
        camera_window = None
        hide_v1 = False
    elif style == "long_dynamic_ready_16x9":
        broll_windows = [(0.0, 1.0), (5.0, 6.0)]
        pip_window = (2.0, 4.0)
        camera_window = (1.0, 5.0)
        hide_v1 = False
    else:  # pragma: no cover - guard for typos
        raise AssertionError(style)

    broll_assets: list[AssetEntry] = []
    for index, (start, end) in enumerate(broll_windows):
        path = broll_1 if index == 0 else broll_2
        broll_assets.append(
            AssetEntry(
                asset_id=f"broll_{index + 1}",
                stage="broll",
                kind="video",
                path=str(path),
                start_sec=start,
                end_sec=end,
                duration_sec=end - start,
                z_hint=10,
                approved=True,
                provider="vf_vault",
                meta={"screen_zone": "fullscreen"},
            )
        )
    if pip_window is not None:
        pip_start, pip_end = pip_window
        fade_frames = 8 if style == "long_broll_narrator_overlay" else 0
        broll_assets.append(
            AssetEntry(
                asset_id="face_pip",
                stage="broll",
                kind="video",
                path=str(pip_file),
                start_sec=pip_start,
                end_sec=pip_end,
                duration_sec=pip_end - pip_start,
                z_hint=35,
                approved=True,
                meta={
                    "role": "face_pip",
                    "pip_corner": "top_right",
                    "width": 1920,
                    "height": 1080,
                    "video_fade_in_frames": fade_frames,
                    "video_fade_out_frames": fade_frames,
                },
            )
        )
    broll_path = _manifest_path(
        root,
        "broll.json",
        StageManifest(
            stage="broll",
            base_video=str(source),
            assets=broll_assets,
            created_at_utc="2026-12-20T00:00:00+00:00",
        ),
    )

    motion_meta: dict[str, Any] = {}
    if camera_window is not None:
        start, end = camera_window
        window_frames = int(round((end - start) * 30))
        motion_meta["v1_camera_fx"] = [
            {
                "start_sec": start,
                "end_sec": end,
                "effect": "zoom_in",
                "keyframes": [
                    {
                        "frame_offset": 0,
                        "x": 0,
                        "y": 0,
                        "width": 1920,
                        "height": 1080,
                    },
                    {
                        "frame_offset": window_frames - 1,
                        "x": -96,
                        "y": -54,
                        "width": 2112,
                        "height": 1188,
                    },
                ],
            }
        ]
    motion_asset = AssetEntry(
        asset_id="card_1",
        stage="motion",
        kind="video",
        path=str(card_file),
        start_sec=2.0,
        end_sec=4.0,
        duration_sec=2.0,
        z_hint=20,
        approved=True,
        screen_zone="",
        meta={
            "template": "headline_card",
            "dock": "top_left",
            "allow_broll_overlap": True,
            "has_alpha": True,
            "timing": {
                "duration_ms": 2000,
                "peak_frame_ms": 320,
                "aspect": "landscape_16_9",
                "has_alpha": True,
                "content_hash": "matrix",
            },
        },
    )
    motion_path = _manifest_path(
        root,
        "motion.json",
        StageManifest(
            stage="motion",
            base_video=str(source),
            assets=[motion_asset],
            created_at_utc="2026-12-20T00:00:00+00:00",
            meta=motion_meta,
        ),
    )
    captions_path = _manifest_path(
        root,
        "captions.json",
        StageManifest(
            stage="captions",
            base_video=str(source),
            assets=[
                AssetEntry(
                    asset_id="captions_ass",
                    stage="captions",
                    kind="subtitle",
                    path=str(ass_file),
                    start_sec=0.0,
                    end_sec=6.0,
                    duration_sec=6.0,
                    approved=True,
                )
            ],
            created_at_utc="2026-12-20T00:00:00+00:00",
        ),
    )
    job = JobState(
        job_id=f"matrix-{style}",
        project_dir=str(root),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        hide_v1=hide_v1,
        channel_profile="bernardes_ai",
        completed_stages=["cut", "broll", "motion", "captions"],
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
            "captions": str(captions_path),
        },
    )
    job_path = root / "job_state.json"
    write_json_atomic(job_path, job)
    output = root / f"showcase_video_{style}_final.kdenlive"
    compile_envelope_kdenlive(job_path, output)
    return {
        "root": root,
        "job_path": job_path,
        "output": output,
        "motion_path": motion_path,
        "captions_path": captions_path,
    }


def _combined_xml_codes(
    output: Path,
    job_path: Path,
) -> tuple[set[str], dict[str, Any], set[str]]:
    findings = audit_kdenlive_xml(output)
    audit_codes = {
        str(item.get("code") or "")
        for item in findings
        if str(item.get("code") or "")
    }
    pre = validate_pre_finalize(output, job_path)
    pre_codes = {
        str(item).split(":", 1)[0]
        for item in pre.get("errors") or []
    }
    return audit_codes, pre, pre_codes


def test_matrix_cough_flag_lipsync_and_enum_audio_ids() -> None:
    # (1) Cough/vocal-noise flag accepted by both engines.
    from vf_cut.models import ClipFlag as CutClipFlag
    from vf_decup.models import ClipFlag as DecupClipFlag

    assert "COUGH_OR_VOCAL_NOISE" in get_args(CutClipFlag)
    assert "COUGH_OR_VOCAL_NOISE" in get_args(DecupClipFlag)
    assert (
        TypeAdapter(CutClipFlag).validate_python("COUGH_OR_VOCAL_NOISE")
        == "COUGH_OR_VOCAL_NOISE"
    )
    assert (
        TypeAdapter(DecupClipFlag).validate_python("COUGH_OR_VOCAL_NOISE")
        == "COUGH_OR_VOCAL_NOISE"
    )
    clip = decup_models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=1600,
        flags=["COUGH_OR_VOCAL_NOISE"],
    )
    assert clip.flags == ["COUGH_OR_VOCAL_NOISE"]

    # (2) Lip-sync invariant after normalize/coalesce (within one frame).
    frame_samples = 1600
    media = decup_models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=20.0,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        total_frames=600,
        has_audio=True,
    )
    drifted = [
        _segment(
            "s1",
            source_in_frame=0,
            source_out_frame=30,
            timeline_in_frame=0,
            timeline_out_frame=30,
            audio_source_in_sample=0,
            audio_source_out_sample=30 * frame_samples + 900,
            audio_timeline_in_sample=0,
            audio_timeline_out_sample=30 * frame_samples + 900,
        ),
        _segment(
            "s2",
            source_in_frame=50,
            source_out_frame=80,
            timeline_in_frame=30,
            timeline_out_frame=60,
            audio_source_in_sample=50 * frame_samples + 900,
            audio_source_out_sample=80 * frame_samples + 2200,
            audio_timeline_in_sample=30 * frame_samples + 900,
            audio_timeline_out_sample=60 * frame_samples + 2200,
        ),
    ]
    normalized = _normalize_split_segments(
        drifted,
        fps_num=30,
        fps_den=1,
        media_samples=media.duration_samples,
    )
    assert len(normalized) == 2
    for segment in normalized:
        assert abs(
            segment.audio_timeline_in_sample
            - decup_models.frame_to_sample(segment.timeline_in_frame, 30, 1)
        ) <= frame_samples
        assert abs(
            segment.audio_timeline_out_sample
            - decup_models.frame_to_sample(segment.timeline_out_frame, 30, 1)
        ) <= frame_samples

    # (3) Closed Vault enum for audio IDs: 30 is absent, 1 is allowed.
    recipe = load_recipe_spec(ROOT / "recipes" / "teste_completo.md")
    catalog = VaultEnumCatalog(
        schema_version=1,
        tags_by_type={
            "video": ["tema:tech", "tipo:video"],
            "image": ["tema:tech", "tipo:image"],
            "sfx": ["sfx:whoosh", "tipo:sfx"],
            "music": ["music:tech", "tipo:music"],
        },
        labels=[],
        audio_ids={"sfx": ["1:Whoosh", "2:Pop"], "music": ["9:Tech Pulse"]},
        updated_at_utc="2026-12-20T00:00:00+00:00",
    )
    bad_plan = EditPlan(
        recipe_slug=recipe.slug,
        aspect_preset="landscape_16_9",
        edited_duration_sec=30.0,
        sfx=[
            SfxIntent(
                slot_id="sfx_bad",
                at_sec=5.0,
                vault_asset_id=30,
                required_tags=["sfx:whoosh"],
                reason="id fora do enum",
            )
        ],
        captions=CaptionIntent(enabled=True, mode="smart"),
    )
    bad_codes = {
        violation.code
        for violation in validate_edit_plan(
            bad_plan,
            recipe,
            catalog,
            30.0,
        )
    }
    assert "asset_not_in_vault_enum" in bad_codes

    good_plan = bad_plan.model_copy(
        update={
            "sfx": [
                SfxIntent(
                    slot_id="sfx_ok",
                    at_sec=5.0,
                    vault_asset_id=1,
                    required_tags=["sfx:whoosh"],
                    reason="id no enum",
                )
            ]
        }
    )
    good_codes = {
        violation.code
        for violation in validate_edit_plan(
            good_plan,
            recipe,
            catalog,
            30.0,
        )
    }
    assert "asset_not_in_vault_enum" not in good_codes


def test_matrix_opencv5_falls_back_without_haar_cascade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_shorts import face_tracker

    assert face_framing.has_haar_cascade_support(None) is False
    assert face_framing.has_haar_cascade_support(SimpleNamespace()) is False
    assert (
        face_framing.has_haar_cascade_support(
            SimpleNamespace(
                CascadeClassifier=lambda _path: object(),
                data=SimpleNamespace(),
            )
        )
        is False
    )

    class _BrokenData:
        @property
        def haarcascades(self) -> str:
            raise AttributeError("removed in OpenCV 5")

    assert (
        face_framing.has_haar_cascade_support(
            SimpleNamespace(
                CascadeClassifier=lambda _path: object(),
                data=_BrokenData(),
            )
        )
        is False
    )

    face_framing._load_cascade_cached.cache_clear()
    monkeypatch.setattr(face_framing, "cv2", SimpleNamespace())
    try:
        with pytest.warns(
            RuntimeWarning,
            match="opencv_cascade_unavailable_fallback",
        ):
            anchor = face_framing.detect_face_anchor("fake.mp4")
        assert anchor.used_fallback is True
        assert anchor.cx_norm == pytest.approx(0.50)
        assert anchor.cy_norm == pytest.approx(0.40)
    finally:
        face_framing._load_cascade_cached.cache_clear()

    monkeypatch.setattr(face_tracker, "cv2", SimpleNamespace())
    face_tracker._load_cascade_cached.cache_clear()
    try:
        with pytest.warns(
            RuntimeWarning,
            match="opencv_cascade_unavailable_fallback",
        ):
            loaded = face_tracker._load_detectors()
        assert loaded is not None
        detectors, ffmpeg = loaded
        assert ffmpeg
        assert all(value is None for value in detectors.values())
    finally:
        face_tracker._load_cascade_cached.cache_clear()

    # build_scene_map also falls back safely when OpenCV has no cascade API.
    root = Path(tempfile.mkdtemp(prefix="vf_matrix_cv5_"))
    base_path, source = _base_timeline(root, width=320, height=180, duration_sec=1.0)
    base = json.loads(base_path.read_text(encoding="utf-8"))
    base_model = BaseTimeline.model_validate(base)
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    frame[30:100, 130:190] = 255
    monkeypatch.setattr(scene_map_module, "_import_cv2", lambda: SimpleNamespace())
    monkeypatch.setattr(
        scene_map_module,
        "decode_video_frame_rgb",
        lambda *_args, **_kwargs: frame,
    )
    scene_path = root / "scene_map.json"
    with pytest.warns(
        RuntimeWarning,
        match="opencv_cascade_unavailable_fallback",
    ):
        scene_map = scene_map_module.build_scene_map(base_model, scene_path)
    assert scene_path.is_file()
    assert isinstance(scene_map, SceneMap)
    assert scene_map.segments
    assert scene_map.segments[0].has_face is True
    _ = source


def test_matrix_mograph_dock_key_and_face_safe_relocation() -> None:
    profile = KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1)
    bottom = MotionPlacement(
        kind="graphic",
        asset_id="dock_bottom",
        template="kinetic_title",
        start_sec=1.0,
        end_sec=3.0,
        params={"title": "Dock"},
        dock="bottom",
    )
    top_left = bottom.model_copy(update={"dock": "top_left"})
    assert bottom.dock == "bottom"
    assert top_left.dock == "top_left"
    bottom_digest = mograph_pipeline._webm_cache_digest(
        bottom,
        duration_sec=2.0,
        bottom_safe_px=72,
        profile=profile,
        dock="bottom",
    )
    top_left_digest = mograph_pipeline._webm_cache_digest(
        top_left,
        duration_sec=2.0,
        bottom_safe_px=72,
        profile=profile,
        dock="top_left",
    )
    assert bottom_digest != top_left_digest
    assert bottom_digest == mograph_pipeline._webm_cache_digest(
        bottom,
        duration_sec=2.0,
        bottom_safe_px=72,
        profile=profile,
        dock="bottom",
    )

    from vf_core.scene_map import SceneSegment

    left_face = SceneMap(
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=10.0,
                cx=0.28,
                cy=0.40,
                bw=0.20,
                bh=0.30,
                has_face=True,
            )
        ]
    )
    centered = bottom.model_copy(
        update={"dock": "center", "template": "quote_card"}
    )
    relocated = mograph_pipeline._resolve_face_safe_dock(
        centered,
        left_face,
        0,
        relocate_centered=True,
    )
    assert relocated != "center"
    assert relocated == "right"


def test_matrix_three_styles_xml_and_shorts_are_clean(tmp_path: Path) -> None:
    contracts = {
        "long_dark_full_broll": {
            "hide_v1": True,
            "pip_mode": "none",
            "mograph": True,
            "camera_fx": False,
        },
        "long_broll_narrator_overlay": {
            "hide_v1": False,
            "pip_mode": "always",
            "mograph": True,
            "camera_fx": False,
        },
        "long_dynamic_ready_16x9": {
            "hide_v1": False,
            "pip_mode": "auto",
            "mograph": True,
            "camera_fx": True,
        },
    }
    for style, expected in contracts.items():
        recipe = load_recipe_spec(ROOT / "recipes" / f"{style}.md")
        assert recipe.hide_v1 is expected["hide_v1"]
        assert recipe.pip_mode == expected["pip_mode"]
        assert recipe.mograph_enabled is expected["mograph"]
        assert recipe.camera_fx_enabled is expected["camera_fx"]

        fixture = _build_style_fixture(tmp_path, style)
        output = fixture["output"]
        job_path = fixture["job_path"]
        audit_codes, pre, pre_codes = _combined_xml_codes(output, job_path)
        assert pre["ok"] is True, pre["errors"]
        found_forbidden = (
            audit_codes | pre_codes
        ) & FORBIDDEN_XML_CODES
        assert not found_forbidden, (style, sorted(found_forbidden))
        assert pre["checks"]["orientation_mismatch"] == []
        assert pre["checks"]["entry_exceeds_producer_out"] == []
        assert pre["checks"]["pip_fade_before_drawbox"] == []
        assert pre["checks"]["v4_crop_missing"] == []
        assert pre["checks"]["spatial_collisions"] == []

        root = ET.parse(output).getroot()
        track_names: dict[str, ET.Element] = {}
        for tractor in root.findall("tractor"):
            props = {
                str(prop.get("name") or ""): str(prop.text or "")
                for prop in tractor.findall("property")
            }
            name = props.get("kdenlive:track_name") or ""
            if name:
                track_names[name] = tractor
            if name == "V1 Principal":
                hidden = props.get("kdenlive:hide") == "1"
                assert hidden is expected["hide_v1"]
        if style == "long_dark_full_broll":
            assert "V4 PiP" not in track_names
            assert "V2 B-Roll" in track_names
        else:
            assert "V4 PiP" in track_names
        if style == "long_broll_narrator_overlay":
            pip_entries = []
            for playlist in root.findall("playlist"):
                for entry in playlist.findall("entry"):
                    services = [
                        str(
                            next(
                                (
                                    prop.text
                                    for prop in flt.findall("property")
                                    if prop.get("name") == "mlt_service"
                                ),
                                "",
                            )
                            or ""
                        )
                        for flt in entry.findall("filter")
                    ]
                    if "avfilter.crop" in services and "avfilter.drawbox" in services:
                        pip_entries.append(services)
            assert pip_entries
            for services in pip_entries:
                crop_i = services.index("avfilter.crop")
                draw_i = services.index("avfilter.drawbox")
                fade_i = [
                    index
                    for index, service in enumerate(services)
                    if service in {"fade_from_black", "fade_to_black"}
                ]
                assert crop_i < draw_i
                if fade_i:
                    assert draw_i < min(fade_i)
        if style == "long_dynamic_ready_16x9":
            qtblend_entries = [
                entry
                for entry in root.iter("entry")
                if any(
                    prop.get("name") == "mlt_service" and prop.text == "qtblend"
                    for flt in entry.findall("filter")
                    for prop in flt.findall("property")
                )
            ]
            assert qtblend_entries
            assert "camera_fx_flash_gap" not in audit_codes
            assert "camera_fx_micro_gap" not in audit_codes

    # Shorts 9:16: profile, safe area and anti-crop validation are clean.
    shorts_root = tmp_path / "short_01"
    shorts_base, shorts_source = _base_timeline(
        shorts_root,
        width=1080,
        height=1920,
        duration_sec=4.0,
    )
    shorts_job = JobState(
        job_id="matrix-short",
        project_dir=str(shorts_root),
        source_video=str(shorts_source),
        base_video=str(shorts_source),
        base_timeline_path=str(shorts_base),
        aspect_preset="portrait_9_16",
        completed_stages=["cut", "shorts"],
        manifests={},
    )
    shorts_job_path = shorts_root / "job_state.json"
    write_json_atomic(shorts_job_path, shorts_job)
    shorts_output = shorts_root / "short_01_9x16.kdenlive"
    compile_envelope_kdenlive(shorts_job_path, shorts_output)
    shorts_audit, shorts_pre, shorts_pre_codes = _combined_xml_codes(
        shorts_output,
        shorts_job_path,
    )
    assert shorts_pre["ok"] is True, shorts_pre["errors"]
    assert not ((shorts_audit | shorts_pre_codes) & FORBIDDEN_XML_CODES)
    shorts_root_el = ET.parse(shorts_output).getroot()
    profile_el = shorts_root_el.find("profile")
    assert profile_el is not None
    assert int(profile_el.get("width") or 0) == 1080
    assert int(profile_el.get("height") or 0) == 1920
    shorts_validation = validate_final_project(
        shorts_output,
        shorts_job_path,
        output_dir=shorts_root,
        write_reports=False,
    )
    assert shorts_validation["ok"] is True, shorts_validation["errors"]
    assert shorts_validation["editorial_checks"][
        "short_letterbox_crop_detected"
    ] is False
    assert shorts_validation["editorial_checks"][
        "short_double_crop_detected"
    ] is False


def test_matrix_negative_xml_gates_detect_each_forbidden_code(
    tmp_path: Path,
) -> None:
    # orientation_mismatch: filename says 16x9 but profile is portrait.
    wrong_orientation = tmp_path / "long_16x9.kdenlive"
    wrong_orientation.write_text(
        '<mlt LC_NUMERIC="en_US.UTF-8">'
        '<profile frame_rate_num="30" frame_rate_den="1" '
        'width="1080" height="1920"/>'
        '<playlist id="main_bin"/>'
        '<tractor id="sequence_main">'
        + _prop("kdenlive:producer_type", 17)
        + _prop("kdenlive:maxduration", 2700)
        + "</tractor></mlt>",
        encoding="utf-8",
    )
    orientation_audit = {
        item["code"] for item in audit_kdenlive_xml(wrong_orientation)
    }
    orientation_pre = validate_pre_finalize(wrong_orientation, {})
    assert "orientation_mismatch" in orientation_audit
    assert any(
        item.startswith("orientation_mismatch")
        for item in orientation_pre["errors"]
    )

    # entry_exceeds_producer_out.
    exceeds = tmp_path / "exceeds.kdenlive"
    exceeds.write_text(
        '<mlt LC_NUMERIC="en_US.UTF-8">'
        '<profile frame_rate_num="30" frame_rate_den="1" '
        'width="1920" height="1080"/>'
        '<producer id="qimage1" mlt_service="qimage" out="00:00:03.633">'
        '<property name="resource">/tmp/photo.png</property></producer>'
        '<playlist id="main_bin">'
        '<entry producer="qimage1" in="00:00:00.000" out="00:00:05.083"/>'
        "</playlist>"
        '<tractor id="sequence_main">'
        + _prop("kdenlive:producer_type", 17)
        + _prop("kdenlive:maxduration", 180)
        + "</tractor></mlt>",
        encoding="utf-8",
    )
    exceeds_audit = {item["code"] for item in audit_kdenlive_xml(exceeds)}
    exceeds_pre = validate_pre_finalize(exceeds, {})
    assert "entry_exceeds_producer_out" in exceeds_audit
    assert any(
        item.startswith("entry_exceeds_producer_out")
        for item in exceeds_pre["errors"]
    )

    # pip_fade_before_drawbox + v4_crop_missing.
    pip_bad = tmp_path / "pip_bad.kdenlive"
    pip_bad.write_text(
        '<mlt LC_NUMERIC="en_US.UTF-8">'
        '<profile frame_rate_num="30" frame_rate_den="1" '
        'width="1920" height="1080"/>'
        '<chain id="chain_pip">'
        + _prop("resource", "/tmp/facepip_1.mp4")
        + "</chain>"
        '<playlist id="pl_pip">'
        '<entry producer="chain_pip" in="00:00:00.000" out="00:00:02.000">'
        '<filter id="fade1">'
        + _prop("mlt_service", "brightness")
        + _prop("kdenlive_id", "fade_from_black")
        + "</filter>"
        '<filter id="box1">'
        + _prop("mlt_service", "avfilter.drawbox")
        + _prop("kdenlive_id", "avfilter.drawbox")
        + "</filter>"
        '<filter id="blend1">'
        + _prop("mlt_service", "qtblend")
        + _prop("kdenlive_id", "qtblend")
        + _prop("rect", "00:00:00.000=596 200 324 576 1.000000")
        + "</filter></entry></playlist>"
        '<tractor id="tractor_pip">'
        + _prop("kdenlive:track_name", "V4 PiP")
        + '<track producer="pl_pip"/></tractor>'
        '<tractor id="sequence_main">'
        + _prop("kdenlive:producer_type", 17)
        + _prop("kdenlive:maxduration", 90)
        + '<track producer="tractor_pip"/></tractor></mlt>',
        encoding="utf-8",
    )
    pip_codes = {
        item["code"] for item in audit_kdenlive_xml(pip_bad)
    }
    pip_pre = validate_pre_finalize(pip_bad, {})
    pip_pre_codes = {
        str(item).split(":", 1)[0] for item in pip_pre["errors"]
    }
    assert "pip_fade_before_drawbox" in pip_codes
    assert "split_screen_missing_crop" in pip_codes
    assert "pip_fade_before_drawbox" in pip_pre_codes
    assert "v4_crop_missing" in pip_pre_codes

    # camera_fx_flash_gap / camera_fx_micro_gap.
    flash_gap = tmp_path / "long_broll_camera_gap.kdenlive"
    flash_gap.write_text(
        '<mlt LC_NUMERIC="en_US.UTF-8">'
        '<profile frame_rate_num="30" frame_rate_den="1" '
        'width="1920" height="1080"/>'
        '<chain id="chain_v1">'
        + _prop("resource", "/tmp/source.mp4")
        + _prop("kdenlive:file_hash", "hash-v1")
        + "</chain>"
        '<playlist id="pl_v1">'
        '<entry producer="chain_v1" in="00:00:00.000" out="00:00:02.900">'
        '<filter id="filter1">'
        + _prop("mlt_service", "qtblend")
        + _prop("rect", "00:00:00.000=-40 0 2000 1080 1.000000")
        + "</filter></entry>"
        '<entry producer="chain_v1" in="00:00:03.000" out="00:00:03.200"/>'
        '<entry producer="chain_v1" in="00:00:03.300" out="00:00:06.000">'
        '<filter id="filter2">'
        + _prop("mlt_service", "qtblend")
        + _prop("rect", "00:00:03.300=-40 0 2000 1080 1.000000")
        + "</filter></entry></playlist>"
        '<tractor id="tractor_v1">'
        + _prop("kdenlive:track_name", "V1 Principal")
        + '<track producer="pl_v1"/></tractor>'
        '<tractor id="sequence_main">'
        + _prop("kdenlive:producer_type", 17)
        + _prop("kdenlive:maxduration", 180)
        + '<track producer="tractor_v1"/></tractor></mlt>',
        encoding="utf-8",
    )
    gap_codes = {
        item["code"] for item in audit_kdenlive_xml(flash_gap)
    }
    assert "camera_fx_flash_gap" in gap_codes
    assert "camera_fx_micro_gap" in gap_codes

    # spatial_collision: move MoGraph to bottom while captions are bottom.
    fixture = _build_style_fixture(tmp_path, "long_dark_full_broll")
    motion_payload = json.loads(
        fixture["motion_path"].read_text(encoding="utf-8")
    )
    motion_payload["assets"][0]["screen_zone"] = "bottom"
    motion_payload["assets"][0]["meta"]["dock"] = "bottom"
    fixture["motion_path"].write_text(
        json.dumps(motion_payload),
        encoding="utf-8",
    )
    # Recompile root? The collision check reads manifests + XML root; XML
    # already has the motion entry in 2..4s, so validate_pre_finalize sees it.
    collision_pre = validate_pre_finalize(
        fixture["output"],
        fixture["job_path"],
    )
    assert collision_pre["checks"]["spatial_collisions"], collision_pre
    assert all(
        item.startswith("spatial_collision:")
        for item in collision_pre["checks"]["spatial_collisions"]
    )
    root_element = ET.parse(fixture["output"]).getroot()
    direct_collisions = check_spatial_collisions(
        fixture["job_path"],
        root_element,
    )
    assert direct_collisions
