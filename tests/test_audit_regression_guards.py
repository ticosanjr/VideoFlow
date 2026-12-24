"""Preventive regression suite for RESULTADOS_AUDITORIA classes (Phases 1-5)."""

from __future__ import annotations

import json
import math
import struct
import sys
import wave
from collections import Counter
from pathlib import Path

from vf_core.contracts import AudioEnvelope
from vf_core.decup_guards import (
    guard_unique_word_recall,
    split_internal_silences,
)
from vf_core.envelope import _apply_v1_camera_fx
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.golden_benchmark import _detect_residual_silences
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    compile_kdenlive_project,
)
from vf_core.results_audit import audit_kdenlive_xml, audit_results
from vf_core.validator import _collect_attributions

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))


def _prop(name: str, value: object) -> str:
    return f'<property name="{name}">{value}</property>'


def _tc_ms(seconds: float) -> str:
    total_ms = int(round(max(0.0, float(seconds)) * 1000.0))
    minutes, rest = divmod(total_ms, 60_000)
    sec, ms = divmod(rest, 1000)
    return f"00:{minutes:02d}:{sec:02d}.{ms:03d}"


def _tc_frames(frames: int, fps: int = 60) -> str:
    total_ms = int(round(frames * 1000.0 / fps))
    sec, ms = divmod(total_ms, 1000)
    return f"00:00:{sec:02d}.{ms:03d}"


def test_guard_duplicate_bin_file_hash_is_structurally_deduped(
    tmp_path: Path,
) -> None:
    profile = KdenliveProfile(width=1280, height=720, fps_num=30, fps_den=1)
    motion_a = tmp_path / "mograph_a.webm"
    motion_b = tmp_path / "mograph_b.webm"
    payload = b"identical-motion-bytes" * 128
    motion_a.write_bytes(payload)
    motion_b.write_bytes(payload)
    audio = tmp_path / "source.wav"
    audio.write_bytes(b"audio-bytes" * 64)
    spec = KdenliveProjectSpec(
        profile=profile,
        assets=[
            KdenliveAsset(
                asset_id="audio",
                path=str(audio),
                kind="audio",
                duration_frames=90,
                video_index=-1,
                audio_index=0,
            ),
            KdenliveAsset(
                asset_id="mograph_01",
                path=str(motion_a),
                kind="video",
                duration_frames=90,
            ),
            KdenliveAsset(
                asset_id="mograph_05",
                path=str(motion_b),
                kind="video",
                duration_frames=90,
            ),
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="audio",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=90,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V3 Motion",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="mograph_01",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=30,
                    ),
                    KdenliveClipItem(
                        asset_id="mograph_05",
                        timeline_in_frame=30,
                        source_in_frame=0,
                        duration_frames=30,
                    ),
                ],
            ),
        ],
    )
    project = compile_kdenlive_project(spec, tmp_path / "dedup.kdenlive")
    codes = {item["code"] for item in audit_kdenlive_xml(project)}
    assert "duplicate_bin_file_hash" not in codes


def test_guard_camera_fx_has_zero_micro_sliver(tmp_path: Path) -> None:
    profile = KdenliveProfile(width=1280, height=720, fps_num=60, fps_den=1)

    def _clip(start: int, duration: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=start,
            duration_frames=duration,
            av_group_key="cut",
        )

    track = KdenliveTrackSpec(
        name="V1 Principal",
        kind="video",
        clips=[_clip(0, 27), _clip(27, 18), _clip(45, 30), _clip(75, 60)],
    )
    keyframes = [
        {
            "frame_offset": 0,
            "x": 0,
            "y": 0,
            "width": 1280,
            "height": 720,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 120,
            "x": -64,
            "y": -36,
            "width": 1408,
            "height": 792,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]
    result = _apply_v1_camera_fx(
        track,
        [
            {
                "start_sec": 0.0,
                "end_sec": 2.25,
                "effect": "zoom_in",
                "keyframes": keyframes,
            }
        ],
        profile,
    )
    transformed = [item for item in result.clips if item.transform_keyframes]
    assert transformed
    assert all(item.duration_frames > 30 for item in transformed)
    for micro in result.clips:
        if micro.timeline_in_frame in {0, 27, 45}:
            assert micro.transform_keyframes == []

    rect_value = (
        "00:00:00.000=0 0 1920 1080 1.000000;"
        "00:00:00.200=-40 -20 2000 1120 1.000000"
    )
    valid = tmp_path / "camera_fx_valid.kdenlive"
    valid.write_text(
        f"""<mlt LC_NUMERIC="en-US">
  <profile frame_rate_num="60" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_v1">{_prop("resource", "/tmp/source.mp4")}</chain>
  <playlist id="main_bin">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_v1">
    <entry producer="chain_v1" in="00:00:00.000" out="{_tc_frames(31)}">
      <filter id="fx">
        {_prop("mlt_service", "qtblend")}
        {_prop("kdenlive_id", "qtblend")}
        {_prop("rect", rect_value)}
      </filter>
    </entry>
  </playlist>
  <tractor id="tractor_v1">
    {_prop("kdenlive:track_name", "V1 Principal")}
    <track producer="pl_v1"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 180)}
    <track producer="tractor_v1"/>
  </tractor>
</mlt>""",
        encoding="utf-8",
    )
    codes = {item["code"] for item in audit_kdenlive_xml(valid)}
    assert "camera_fx_micro_sliver" not in codes


def _v2_broll_xml(
    path: Path,
    *,
    duration_sec: float,
    windows: list[tuple[float, float, str]],
) -> Path:
    producers = "".join(
        f'<chain id="{pid}">'
        f'{_prop("resource", f"/tmp/{pid}.mp4")}'
        f'{_prop("kdenlive:file_hash", f"hash-{pid}")}'
        "</chain>"
        for pid in sorted({item[2] for item in windows})
    )
    entries_xml: list[str] = []
    cursor = 0.0
    for start, end, pid in windows:
        gap = start - cursor
        if gap > 1e-6:
            entries_xml.append(f'<blank length="{_tc_ms(gap)}"/>')
        entries_xml.append(
            f'<entry producer="{pid}" in="00:00:00.000" '
            f'out="{_tc_ms(max(0.0, end - start))}"/>'
        )
        cursor = end
    main_entries = "".join(
        f'<entry producer="{pid}" in="00:00:00.000" out="{_tc_ms(4.0)}"/>'
        for pid in sorted({item[2] for item in windows})
    )
    maxduration = int(round(duration_sec * 30))
    path.write_text(
        f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  {producers}
  <playlist id="main_bin">{main_entries}</playlist>
  <playlist id="pl_v2">{"".join(entries_xml)}</playlist>
  <tractor id="tractor_v2">
    {_prop("kdenlive:track_name", "V2 B-Roll")}
    <track producer="pl_v2"/>
  </tractor>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", maxduration)}
    <track producer="tractor_v2"/>
  </tractor>
</mlt>""",
        encoding="utf-8",
    )
    return path


def test_guard_v2_broll_has_zero_micro_flash_and_desert(tmp_path: Path) -> None:
    from vf_broll.slot_selector import BrollSlotSuggestion, enforce_broll_spacing

    def _slot(start: float, end: float) -> BrollSlotSuggestion:
        return BrollSlotSuggestion(
            start_sec=start,
            end_sec=end,
            suggested_queries=["cidade carro"],
        )

    spaced = enforce_broll_spacing(
        [_slot(5.0, 10.0), _slot(100.0, 105.0)],
        180.0,
        max_gap_sec=35.0,
        min_gap_sec=3.0,
        coverage_mode="standard",
    )
    gaps = [
        following.start_sec - previous.end_sec
        for previous, following in zip(spaced, spaced[1:], strict=False)
    ]
    assert all(gap == 0.0 or 3.0 - 1e-6 <= gap <= 35.0 + 1e-6 for gap in gaps)

    valid = _v2_broll_xml(
        tmp_path / "v2_valid.kdenlive",
        duration_sec=180.0,
        windows=[
            (5.0, 9.0, "chain_a"),
            (25.0, 29.0, "chain_b"),
            (60.0, 64.0, "chain_a"),
        ],
    )
    valid_codes = {item["code"] for item in audit_kdenlive_xml(valid)}
    assert "v2_broll_micro_flash_gap" not in valid_codes
    assert "v2_broll_desert_or_late_start" not in valid_codes

    invalid = _v2_broll_xml(
        tmp_path / "v2_invalid.kdenlive",
        duration_sec=180.0,
        windows=[
            (40.0, 44.0, "chain_a"),
            (45.0, 49.0, "chain_b"),
            (120.0, 124.0, "chain_c"),
        ],
    )
    invalid_codes = {item["code"] for item in audit_kdenlive_xml(invalid)}
    assert "v2_broll_micro_flash_gap" in invalid_codes
    assert "v2_broll_desert_or_late_start" in invalid_codes


def _tone_wav(path: Path, *, seconds: float = 0.2, freq: float = 880.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    rate = 48000
    frames = int(round(seconds * rate))
    pcm = bytearray()
    for index in range(frames):
        value = int(9000 * math.sin(2.0 * math.pi * freq * index / rate))
        pcm.extend(struct.pack("<hh", value, value))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(pcm))
    return path


def test_guard_sfx_rotation_keeps_reuses_at_most_three(tmp_path: Path) -> None:
    from vf_audio.models import SfxPlacement
    from vf_audio.pipeline import (
        MAX_SFX_REUSES,
        _rotate_sfx_placements,
        _sfx_repeated_file_warnings,
    )

    files = [
        _tone_wav(tmp_path / "pool" / f"whoosh_{index}.wav", freq=620.0 + index * 90.0)
        for index in range(3)
    ]
    placements = [
        (
            SfxPlacement(
                asset_id=f"whoosh_{index:02d}",
                local_path=str(files[index % len(files)]),
                at_sec=0.5 + index * 1.0,
                max_duration_sec=0.2,
                category="whoosh",
            ),
            files[index % len(files)],
        )
        for index in range(12)
    ]
    rotated = _rotate_sfx_placements(
        placements,
        catalog={},
        output=tmp_path / "out",
        shared_cache_dir=tmp_path / "shared_cache",
    )
    counts = Counter(Path(local).resolve() for _placement, local in rotated)
    assert max(counts.values()) <= MAX_SFX_REUSES
    warnings = _sfx_repeated_file_warnings(
        rotated,
        catalog={},
        output=tmp_path / "out",
        bases=(),
        edited_duration=60.0,
    )
    assert warnings == []


def test_guard_face_tracker_decodes_frames_on_valid_video(tmp_path: Path) -> None:
    from vf_shorts.face_tracker import track_speaker_from_segments_detailed

    video = tmp_path / "tiny.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x240:d=1.2:r=15",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        timeout=120.0,
        stage="audit_regression_tiny_video",
    )
    _points, _method, tracking = track_speaker_from_segments_detailed(
        video,
        [
            {
                "source_start_sec": 0.0,
                "source_end_sec": 1.2,
                "edited_start_sec": 0.0,
                "duration_sec": 1.2,
            }
        ],
        sample_fps=4.0,
    )
    assert tracking
    assert all(int(item.get("frames_decoded") or 0) >= 1 for item in tracking)


def test_guard_attributions_complete_for_shorts_and_broll() -> None:
    assets = [
        {
            "asset_id": "short_facepip_1",
            "kind": "video",
            "path": "/tmp/short_facepip_1.mp4",
            "provider": "self_aroll",
            "creator": "Original Recording",
            "license": "original_creator",
        },
        {
            "asset_id": "short_bottom_1",
            "kind": "image",
            "path": "/tmp/short_bottom_1.png",
            "provider": "local_vault",
            "creator": "Vault",
            "license": "royalty_free",
        },
        {
            "asset_id": "external_cc_by",
            "kind": "video",
            "path": "/tmp/external.mp4",
            "provider": "pexels",
            "creator": "Ada Lovelace",
            "license": "CC-BY",
        },
    ]
    attributions, incomplete = _collect_attributions(
        [
            (
                "broll",
                Path("/tmp/broll.json"),
                {"assets": assets},
            )
        ]
    )
    assert incomplete == []
    assert len(attributions) == 3
    assert all(
        item["provider"].strip() and item["license"].strip()
        for item in attributions
    )


def _main_chain_xml(
    *,
    resource: str,
    duration: str,
    file_size: int,
    folder_id: str = "",
) -> str:
    folder = _prop("kdenlive:folderid", folder_id) if folder_id else ""
    return f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_asset">
    {_prop("resource", resource)}
    {_prop("kdenlive:clip_type", 0)}
    {_prop("video_index", 0)}
    {_prop("kdenlive:duration", duration)}
    {_prop("kdenlive:file_size", file_size)}
    {folder}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_asset" in="00:00:00.000" out="00:00:04.000"/>
  </playlist>
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", 300)}
  </tractor>
</mlt>"""


def test_guard_motion_overlay_low_bitrate_is_not_false_positive(
    tmp_path: Path,
) -> None:
    valid = tmp_path / "motion_valid.kdenlive"
    valid.write_text(
        _main_chain_xml(
            resource="/tmp/mograph_12.webm",
            duration="00:00:04.550",
            file_size=63185,
            folder_id="13",
        ),
        encoding="utf-8",
    )
    assert "suspicious_low_bitrate_asset" not in {
        item["code"] for item in audit_kdenlive_xml(valid)
    }
    corrupt = tmp_path / "motion_corrupt.kdenlive"
    corrupt.write_text(
        _main_chain_xml(
            resource="/tmp/mograph_bad.webm",
            duration="00:00:04.550",
            file_size=5000,
            folder_id="13",
        ),
        encoding="utf-8",
    )
    corrupt_findings = [
        item
        for item in audit_kdenlive_xml(corrupt)
        if item["code"] == "suspicious_low_bitrate_asset"
    ]
    assert len(corrupt_findings) == 1
    assert corrupt_findings[0]["mcp"] == "vf-mograph"
    broll = tmp_path / "broll_low.kdenlive"
    broll.write_text(
        _main_chain_xml(
            resource="/tmp/broll_01.mp4",
            duration="00:00:10.000",
            file_size=79000,
            folder_id="12",
        ),
        encoding="utf-8",
    )
    broll_findings = [
        item
        for item in audit_kdenlive_xml(broll)
        if item["code"] == "suspicious_low_bitrate_asset"
    ]
    assert len(broll_findings) == 1
    assert broll_findings[0]["mcp"] == "vf-broll"


def test_guard_validation_status_mismatch_pairs_same_subproject(
    tmp_path: Path,
) -> None:
    target = tmp_path / "showcase_out"
    (target / "_dados" / "relatorios").mkdir(parents=True)
    (target / "_dados" / "relatorios" / "final_validation_report.json").write_text(
        json.dumps({"ok": False, "errors": ["root_error"], "warnings": []}),
        encoding="utf-8",
    )
    subproject = target / "long_dark_full_broll"
    subproject.mkdir(parents=True)
    (subproject / "run_summary.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "ok": True,
                "validation_ok": True,
                "validation_errors": [],
                "warnings": [],
            }
        ),
        encoding="utf-8",
    )
    sub_report = subproject / "_dados" / "relatorios" / "final_validation_report.json"
    sub_report.parent.mkdir(parents=True)
    sub_report.write_text(
        json.dumps({"ok": True, "errors": [], "warnings": []}),
        encoding="utf-8",
    )
    payload = audit_results(target, write_markdown=False)
    mismatches = [
        item
        for item in payload["inconsistencies_and_frictions"]
        if item["category"] == "validation_status_mismatch"
    ]
    assert mismatches == []
    sub_report.write_text(
        json.dumps({"ok": False, "errors": ["sub_error"], "warnings": []}),
        encoding="utf-8",
    )
    payload_bad = audit_results(target, write_markdown=False)
    mismatches_bad = [
        item
        for item in payload_bad["inconsistencies_and_frictions"]
        if item["category"] == "validation_status_mismatch"
    ]
    assert any(
        any("long_dark_full_broll" in ref for ref in item.get("references", []))
        for item in mismatches_bad
    )


def test_guard_split_silences_and_unique_words_protect_golden_gates() -> None:
    sample_rate = 48000
    bin_samples = 480

    def _samples(seconds: float) -> int:
        return int(round(seconds * sample_rate))

    def _word(text: str, start: float, end: float) -> dict[str, object]:
        return {
            "text": text,
            "start_sample": _samples(start),
            "end_sample": _samples(end),
        }

    first = _word("alfa", 0.40, 0.60)
    second_start = 0.60 + 0.72
    second = _word("beta", second_start, second_start + 0.20)
    clip = {
        "clip_id": 0,
        "kind": "speech",
        "start_sample": _samples(0.20),
        "end_sample": _samples(second_start + 0.40),
        "text": "alfa beta",
        "words": [first, second],
    }
    total_bins = 400
    rms = [-20.0] * total_bins
    for index in range(int(round(0.60 * 100)), int(round(second_start * 100))):
        rms[index] = -70.0
    envelope = AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=-60.0,
        rms_db_10ms=rms,
    )
    pieces = split_internal_silences([clip], envelope, [first, second])
    assert len(pieces) == 2
    for piece in pieces:
        assert int(piece["end_sample"]) - int(piece["start_sample"]) >= int(
            0.25 * sample_rate
        )
        assert int(piece["end_sample"]) >= int(first["end_sample"]) + _samples(0.045)
    edited_rms: list[float] = []
    for piece in pieces:
        start_bin = int(piece["start_sample"]) // bin_samples
        end_bin = -(-int(piece["end_sample"]) // bin_samples)
        edited_rms.extend(rms[start_bin:end_bin])
    count, max_ms, _missing = _detect_residual_silences(
        edited_rms,
        hop_ms=10,
        threshold_db=-42.0,
        max_residual_silence_ms=600,
        inclusive_limit=False,
    )
    assert count == 0
    assert max_ms <= 550

    kept = [
        {
            "clip_id": 1,
            "kind": "speech",
            "start_sample": 0,
            "end_sample": _samples(2.0),
            "text": "resumo completo do assunto principal",
            "words": [],
        }
    ]
    dropped = [
        {
            "clip_id": 2,
            "kind": "speech",
            "start_sample": _samples(4.0),
            "end_sample": _samples(6.0),
            "text": (
                "palavras exclusivas sem nenhuma cobertura "
                "em outro trecho falado"
            ),
            "words": [],
        }
    ]
    recall = guard_unique_word_recall(kept, dropped)
    assert recall.dropped_clips == []
    assert recall.reverted_clip_ids == [2]
    assert recall.review_flags
    assert recall.review_flags[0]["kind"] == "unique_word_recall_guard"


def test_guard_run_summary_warnings_dedupe_priority_and_cap(
    tmp_path: Path,
) -> None:
    from vf_orchestrator.models import RunSummary, StudioRunReport
    from vf_orchestrator.runner import (
        _prepare_summary_warnings,
        refresh_run_summary,
    )

    from vf_core.contracts import read_json_model

    out = tmp_path / "summary_out"
    out.mkdir()
    report = StudioRunReport(
        ok=False,
        mode="single",
        output_dir=str(out),
        elapsed_sec=1.0,
        warnings=(
            ["broll:image_upscaled: local.png"] * 120
            + ["P1:secondary_issue"]
        ),
        errors=[
            {
                "stage": "finalize",
                "code": "P0",
                "message": "critical failure",
            }
        ],
        stages_failed=["finalize"],
    )
    path = refresh_run_summary(report)
    summary = read_json_model(Path(path), RunSummary)
    assert summary.warnings[0].startswith("error_detail:P0")
    assert len(summary.warnings) == len(set(summary.warnings))
    assert "warnings_truncated_count" not in summary.warnings
    assert "broll:image_upscaled: local.png" in summary.warnings

    many = _prepare_summary_warnings(
        [f"pipeline:warning_{index}" for index in range(130)]
    )
    assert len(many) == 100
    assert many[-1] == "warnings_truncated_count"
    assert len(many) == len(set(many))


def test_guard_showcase_subproject_run_summaries_stay_synced(
    tmp_path: Path,
) -> None:
    import run_full_showcase as showcase_runner

    showcase_out = tmp_path / "showcase_out"
    keys = (
        "vf_cut",
        "vf_decup",
        "long_dark_full_broll",
        "long_broll_narrator_overlay",
    )
    for key in keys:
        project = showcase_out / key
        project.mkdir(parents=True)
        (project / "run_summary.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "ok": True,
                    "mode": "multi_source",
                    "validation_ok": True,
                    "validation_errors": [],
                    "warnings": ["broll:image_upscaled: x", "broll:image_upscaled: x"],
                    "artifacts": {
                        "kdenlive_path": str(project / f"{key}.kdenlive"),
                    },
                }
            ),
            encoding="utf-8",
        )
        report_path = (
            project / "_dados" / "relatorios" / "final_validation_report.json"
        )
        report_path.parent.mkdir(parents=True)
        report_path.write_text(
            json.dumps(
                {
                    "ok": False,
                    "errors": ["forced_failure"],
                    "warnings": [],
                }
            ),
            encoding="utf-8",
        )
    updated = showcase_runner._sync_showcase_run_summaries(
        showcase_out,
        {"ok": True, "errors": [], "warnings": []},
    )
    assert len(updated) == 4
    for key in keys:
        summary = json.loads(
            (showcase_out / key / "run_summary.json").read_text(
                encoding="utf-8"
            )
        )
        assert summary["validation_ok"] is False
        assert summary["validation_errors"] == ["forced_failure"]
        assert summary["warnings"] == ["broll:image_upscaled: x"]
