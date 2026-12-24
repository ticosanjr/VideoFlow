from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import warnings
import wave
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image
from pydantic import ValidationError

import vf_core
from vf_core.contracts import (
    AssetEntry,
    JobState,
    MediaInputSpec,
    ReviewItem,
    StageManifest,
    write_json_atomic,
)
from vf_core.envelope import (
    BaseTimeline,
    canonical_final_kdenlive_path,
    compile_envelope_kdenlive,
    map_edited_window_to_source,
    stage_kdenlive_path,
)
from vf_core.ffmpeg import (
    find_ffmpeg,
    probe_webm_has_alpha,
    run_ffmpeg_safe,
)
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
)
from vf_core.melt import find_melt
from vf_core.qa_sheet import (
    _build_contact_sheet,
    _qa_time_budget,
    generate_qa_contact_sheet,
)
from vf_core.review import build_review_html
from vf_core.validator import (
    _catalog_lookup,
    _check_subtitle_ass,
    _collect_attributions,
    _credits_markdown,
    _load_catalogs,
    validate_final_project,
)

ROOT = Path(__file__).resolve().parents[1]


def _profile() -> KdenliveProfile:
    return KdenliveProfile(
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )


def _multi_cut_base(tmp_path: Path) -> BaseTimeline:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source video")
    asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=240,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=15,
            duration_frames=60,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=60,
            source_in_frame=105,
            duration_frames=60,
            av_group_key="cut-2",
        ),
    ]
    return BaseTimeline(
        source_video=str(source),
        edited_duration_sec=4.0,
        profile=_profile(),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


class _FakeStream:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def reconfigure(self, **kwargs: str) -> None:
        self.calls.append(kwargs)


def test_configure_clean_cli_reconfigures_and_filters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stdout = _FakeStream()
    stderr = _FakeStream()
    monkeypatch.setattr(sys, "stdout", stdout)
    monkeypatch.setattr(sys, "stderr", stderr)

    vf_core.configure_clean_cli()

    expected = {"encoding": "utf-8", "errors": "replace"}
    assert stdout.calls == [expected]
    assert stderr.calls == [expected]
    filters = [
        item for item in warnings.filters if item[0] == "ignore" and item[2] is DeprecationWarning
    ]
    assert filters
    pattern = filters[0][3]
    assert pattern is not None
    match = pattern.match if hasattr(pattern, "match") else None
    assert match is not None
    assert match("some_third_party.mod")
    assert not match("vf_core.env")


def test_attribution_fields_and_source_url_validation() -> None:
    entry = AssetEntry(
        asset_id="photo1",
        stage="broll",
        kind="image",
        path="/tmp/photo.jpg",
        start_sec=0.0,
        end_sec=1.0,
        duration_sec=1.0,
        creator="Ada Lovelace",
        license="CC-BY",
        license_version="4.0",
        source_url="https://example.org/photos/ada-1",
    )
    assert entry.creator == "Ada Lovelace"
    assert entry.license_version == "4.0"
    payload = entry.model_dump()
    assert payload["creator"] == "Ada Lovelace"
    assert payload["license_version"] == "4.0"

    defaults = AssetEntry(
        asset_id="local1",
        stage="broll",
        kind="image",
        path="/tmp/local.jpg",
        start_sec=0.0,
        end_sec=1.0,
        duration_sec=1.0,
    )
    assert defaults.creator == ""
    assert defaults.license_version == ""
    assert defaults.source_url == ""

    for bad_url in (
        "https://flickr.com/photos/123...",
        "https://example.org/a b",
        "ftp://example.org/file",
        "example.org/no-scheme",
    ):
        with pytest.raises(ValidationError):
            AssetEntry(
                asset_id="bad1",
                stage="broll",
                kind="image",
                path="/tmp/bad.jpg",
                start_sec=0.0,
                end_sec=1.0,
                duration_sec=1.0,
                source_url=bad_url,
            )
        with pytest.raises(ValidationError):
            ReviewItem(
                asset_id="bad1",
                kind="image",
                local_path="/tmp/bad.jpg",
                start_sec=0.0,
                end_sec=1.0,
                source_url=bad_url,
            )

    review = ReviewItem(
        asset_id="photo1",
        kind="image",
        local_path="/tmp/photo.jpg",
        start_sec=0.0,
        end_sec=1.0,
        creator="Ada Lovelace",
        license="CC-BY",
        license_version="4.0",
        source_url="https://example.org/photos/ada-1",
    )
    assert review.creator == "Ada Lovelace"
    assert review.license_version == "4.0"


def test_map_edited_window_to_source_multi_cut(tmp_path: Path) -> None:
    base = _multi_cut_base(tmp_path)

    segments = map_edited_window_to_source(base, 1.0, 3.0)
    assert len(segments) == 2
    assert segments[0]["edited_start_sec"] == pytest.approx(1.0)
    assert segments[0]["edited_end_sec"] == pytest.approx(2.0)
    assert segments[0]["source_start_sec"] == pytest.approx(1.5)
    assert segments[0]["source_end_sec"] == pytest.approx(2.5)
    assert segments[1]["edited_start_sec"] == pytest.approx(2.0)
    assert segments[1]["edited_end_sec"] == pytest.approx(3.0)
    assert segments[1]["source_start_sec"] == pytest.approx(3.5)
    assert segments[1]["source_end_sec"] == pytest.approx(4.5)
    assert sum(s["duration_sec"] for s in segments) == pytest.approx(2.0)

    tail = map_edited_window_to_source(base, 3.0, 10.0)
    assert len(tail) == 1
    assert tail[0]["source_start_sec"] == pytest.approx(4.5)
    assert tail[0]["source_end_sec"] == pytest.approx(5.5)
    assert tail[0]["duration_sec"] == pytest.approx(1.0)

    head = map_edited_window_to_source(base, 0.0, 0.5)
    assert head[0]["source_start_sec"] == pytest.approx(0.5)
    assert head[0]["source_end_sec"] == pytest.approx(1.0)

    assert map_edited_window_to_source(base, 10.0, 11.0) == []
    with pytest.raises(ValueError):
        map_edited_window_to_source(base, 2.0, 2.0)
    with pytest.raises(ValueError):
        map_edited_window_to_source(base, -1.0, 1.0)


def test_stage_and_final_path_helpers(tmp_path: Path) -> None:
    assert canonical_final_kdenlive_path(tmp_path, "video") == (tmp_path / "video_final.kdenlive")
    assert stage_kdenlive_path(tmp_path, "video", "cut") == (
        tmp_path / "stages" / "video_cut.kdenlive"
    )
    assert stage_kdenlive_path(tmp_path, "video", "motion") == (
        tmp_path / "stages" / "video_motion.kdenlive"
    )


def _ass_file(tmp_path: Path) -> Path:
    path = tmp_path / "captions.ass"
    path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "",
                "[Kdenlive Extradata]",
                "MaxLayer: 0",
                "DefaultStyles: Default",
                "",
                "[Events]",
                ("Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"),
                "Dialogue: 0,0:00:01.00,0:00:03.00,Default,,0,0,0,,Oi",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return path


def _project(
    tmp_path: Path,
    *,
    with_audio: bool = True,
) -> tuple[Path, Path, Path]:
    base = _multi_cut_base(tmp_path)
    source = Path(base.source_video)
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)

    broll_file = tmp_path / "broll.mp4"
    broll_file.write_bytes(b"broll video")
    music_file = tmp_path / "music.wav"
    music_file.write_bytes(b"music wav")
    ass = _ass_file(tmp_path)

    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir(parents=True, exist_ok=True)

    broll = StageManifest(
        stage="broll",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="broll_clip",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.0,
                end_sec=2.0,
                duration_sec=2.0,
                z_hint=20,
                creator="Ada Lovelace",
                license="CC-BY",
                license_version="4.0",
                provider="openverse",
                source_url="https://example.org/photos/ada-1",
                meta={
                    "width": 1280,
                    "height": 720,
                    "fps_num": 30,
                    "fps_den": 1,
                    "transform_keyframes": [
                        {
                            "frame_offset": 0,
                            "x": 0,
                            "y": 0,
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "frame_offset": 30,
                            "x": -100,
                            "y": 0,
                            "width": 1380,
                            "height": 720,
                        },
                    ],
                },
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    broll_path = manifests_dir / "broll.json"
    write_json_atomic(broll_path, broll)

    captions = StageManifest(
        stage="captions",
        base_video=str(source),
        assets=[
            AssetEntry(
                asset_id="captions_ass",
                stage="captions",
                kind="subtitle",
                path=str(ass),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=40,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    captions_path = manifests_dir / "captions.json"
    write_json_atomic(captions_path, captions)

    manifests: dict[str, str] = {
        "broll": str(broll_path),
        "captions": str(captions_path),
    }
    if with_audio:
        audio = StageManifest(
            stage="audio",
            base_video=str(source),
            assets=[
                AssetEntry(
                    asset_id="music",
                    stage="audio",
                    kind="music",
                    path=str(music_file),
                    start_sec=0.0,
                    end_sec=2.0,
                    duration_sec=2.0,
                    meta={"asset_duration_frames": 60},
                )
            ],
            created_at_utc="2026-12-10T00:00:00Z",
            meta={
                "measured_lufs": -16.2,
                "true_peak_dbtp": -1.8,
                "effective_lufs": -16.1,
                "target_reached": True,
            },
        )
        audio_path = manifests_dir / "audio.json"
        write_json_atomic(audio_path, audio)
        manifests["audio"] = str(audio_path)

    job = JobState(
        job_id="job-phase5",
        project_dir=str(tmp_path),
        source_video=str(source),
        base_timeline_path=str(base_path),
        completed_stages=["cut", "broll", "captions"],
        manifests=manifests,
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)

    out_dir = tmp_path / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    kdenlive = canonical_final_kdenlive_path(out_dir, "video")
    compile_envelope_kdenlive(job_path, kdenlive)
    return kdenlive, job_path, out_dir


def test_validate_final_project_pass_and_credits(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert result["kdenlive_ok"] is True
    assert result["internal_added_user_filters"] == 0
    assert result["internal_added_ok"] is True
    assert result["files_ok"] is True
    assert result["missing_files"] == []
    assert result["mp4_count"] == 0
    assert result["audio_check"] == "present"
    assert result["audio"]["measured_lufs"] == pytest.approx(-16.2)
    assert result["audio"]["true_peak_dbtp"] == pytest.approx(-1.8)
    assert result["audio"]["effective_lufs"] == pytest.approx(-16.1)
    assert result["audio"]["target_reached"] is True
    assert result["attributions_complete"] is True
    assert result["v3_v4_graphic_overlaps"] == []
    assert result["cross_stage_duplicate_sources"] == []

    credits = out_dir / "CREDITS.md"
    assert credits.is_file()
    credits_text = credits.read_text(encoding="utf-8")
    assert "Ada Lovelace" in credits_text
    assert "CC-BY" in credits_text
    assert "4.0" in credits_text
    assert "https://example.org/photos/ada-1" in credits_text
    assert result["credits_path"] == str(credits)

    report = out_dir / "final_validation_report.json"
    assert report.is_file()
    report_payload = json.loads(report.read_text(encoding="utf-8"))
    assert report_payload["ok"] is True
    assert report_payload["kdenlive_path"] == str(kdenlive.resolve())
    assert report_payload["v3_v4_graphic_overlaps"] == []
    assert report_payload["cross_stage_duplicate_sources"] == []
    assert report_payload["subtitle_checks"]["ok"] is True
    assert report_payload["subtitle_checks"]["overlapping_dialogues_count"] == 0


def _write_ass(
    path: Path,
    dialogues: list[tuple[int, str, str]],
) -> Path:
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for layer, start, end in dialogues:
        lines.append(f"Dialogue: {layer},{start},{end},Default,,0,0,0,,Texto")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_subtitle_ass_overlap_by_layer_and_contiguous(tmp_path: Path) -> None:
    overlapping = _write_ass(
        tmp_path / "overlap.ass",
        [
            (0, "0:00:01.20", "0:00:02.50"),
            (0, "0:00:02.00", "0:00:03.00"),
        ],
    )
    overlap_result = _check_subtitle_ass(overlapping, 10.0, True)
    assert overlap_result["ok"] is False
    assert overlap_result["overlapping_dialogues_count"] == 1
    assert "subtitle_overlap_detected" in overlap_result["errors"]

    different_layers = _write_ass(
        tmp_path / "layers.ass",
        [
            (0, "0:00:01.20", "0:00:02.50"),
            (1, "0:00:02.00", "0:00:03.00"),
        ],
    )
    layered = _check_subtitle_ass(different_layers, 10.0, True)
    assert layered["overlapping_dialogues_count"] == 0
    assert layered["ok"] is True

    contiguous = _write_ass(
        tmp_path / "contiguous.ass",
        [
            (0, "0:00:01.20", "0:00:01.50"),
            (0, "0:00:01.50", "0:00:01.90"),
        ],
    )
    adjacent = _check_subtitle_ass(contiguous, 10.0, True)
    assert adjacent["overlapping_dialogues_count"] == 0
    assert "subtitle_overlap_detected" not in adjacent["errors"]


def test_subtitle_empty_with_speech_warning(tmp_path: Path) -> None:
    empty = _write_ass(tmp_path / "empty.ass", [])
    with_speech = _check_subtitle_ass(empty, 10.0, True)
    assert with_speech["dialogue_count"] == 0
    assert "subtitle_empty_with_speech" in with_speech["warnings"]
    without_speech = _check_subtitle_ass(empty, 10.0, False)
    assert "subtitle_empty_with_speech" not in without_speech["warnings"]


def test_validate_final_project_flags_subtitle_overlap(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    sidecar = kdenlive.with_name(f"{kdenlive.name}.ass")
    _write_ass(
        sidecar,
        [
            (0, "0:00:01.00", "0:00:03.00"),
            (0, "0:00:02.00", "0:00:03.50"),
        ],
    )

    result = validate_final_project(kdenlive, job_path, write_reports=False)

    assert result["ok"] is False
    assert "subtitle_overlap_detected" in result["errors"]
    checks = result["subtitle_checks"]
    assert checks["dialogue_count"] == 2
    assert checks["overlapping_dialogues_count"] == 1


def test_validate_final_project_subtitle_out_of_bounds_warning(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    sidecar = kdenlive.with_name(f"{kdenlive.name}.ass")
    _write_ass(sidecar, [(0, "0:00:01.00", "0:00:10.00")])

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert "subtitle_exceeds_timeline" in result["warnings"]
    checks = result["subtitle_checks"]
    assert checks["out_of_bounds_dialogues_count"] == 1
    report = json.loads(
        (out_dir / "final_validation_report.json").read_text(encoding="utf-8")
    )
    assert report["subtitle_checks"]["out_of_bounds_dialogues_count"] == 1


def test_validate_final_project_without_audio_manifest(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path, with_audio=False)

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert result["audio_check"] == "not_applicable"
    assert result["audio"]["measured_lufs"] is None
    assert result["audio"]["target_reached"] is None


def test_validate_final_project_fails_on_stray_mp4(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    stray = out_dir / "rendered.mp4"
    stray.write_bytes(b"stray render")

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is False
    assert result["mp4_ok"] is False
    assert result["mp4_count"] >= 1
    assert "rendered.mp4" in result["mp4_files"]


def test_validate_final_project_fails_on_internal_added(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    tree = ET.parse(kdenlive)
    root = tree.getroot()
    injected = False
    for element in root.iter("filter"):
        service_prop = element.find("property[@name='mlt_service']")
        service = service_prop.text if service_prop is not None and service_prop.text else ""
        disable_prop = element.find("property[@name='disable']")
        disabled = disable_prop is not None and disable_prop.text == "1"
        if service in {"qtblend", "volume", "crop", "fadein", "fadeout"} and not disabled:
            prop = ET.SubElement(element, "property")
            prop.set("name", "internal_added")
            prop.text = "237"
            injected = True
            break
    assert injected
    tree.write(kdenlive, encoding="utf-8", xml_declaration=True)

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is False
    assert result["kdenlive_ok"] is True
    assert result["internal_added_user_filters"] >= 1
    assert result["internal_added_ok"] is False


def test_validate_final_project_fails_on_missing_file(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    (tmp_path / "broll.mp4").unlink()

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is False
    assert result["files_ok"] is False
    assert any("broll.mp4" in missing for missing in result["missing_files"])


def test_cli_validate_project_exit_codes(tmp_path: Path) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)

    ok_run = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "validate-project",
            str(kdenlive),
            "--job-state",
            str(job_path),
            "--output-dir",
            str(out_dir),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert ok_run.returncode == 0, ok_run.stderr
    assert "DeprecationWarning" not in ok_run.stderr
    payload = json.loads(ok_run.stdout)
    assert payload["ok"] is True
    assert (out_dir / "CREDITS.md").is_file()

    (out_dir / "stray.mp4").write_bytes(b"stray")
    fail_run = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "validate-project",
            str(kdenlive),
            "--job-state",
            str(job_path),
            "--output-dir",
            str(out_dir),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert fail_run.returncode == 1
    fail_payload = json.loads(fail_run.stdout)
    assert fail_payload["ok"] is False
    assert fail_payload["mp4_count"] >= 1


def test_public_phase5_api() -> None:
    assert vf_core.__version__ == "1.20.0"
    assert callable(vf_core.configure_clean_cli)
    assert callable(vf_core.map_edited_window_to_source)
    assert callable(vf_core.canonical_final_kdenlive_path)
    assert callable(vf_core.stage_kdenlive_path)
    assert callable(vf_core.validate_final_project)
    assert callable(vf_core.probe_webm_has_alpha)


def test_task_progress_and_timeout(tmp_path: Path) -> None:
    assert vf_core.compute_task_timeout(0) == 30.0
    assert vf_core.compute_task_timeout(100) == 130.0
    assert vf_core.compute_task_timeout(9999) == 300.0
    assert vf_core.compute_task_timeout(-5) == 30.0

    progress = vf_core.TaskProgress(tmp_path, "render", 10)
    progress.update(4, "metade")
    payload = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert payload["stage"] == "render"
    assert payload["current"] == 4
    assert payload["total"] == 10
    assert payload["percent"] == 40.0
    assert payload["message"] == "metade"
    assert "updated_at_utc" in payload
    assert payload["elapsed_sec"] >= 0

    progress.done()
    done_payload = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    assert done_payload["current"] == 10
    assert done_payload["percent"] == 100.0


def test_validator_exempts_pool_mp4s(tmp_path: Path) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    pool_dir = out_dir / "broll_pool"
    pool_dir.mkdir(parents=True)
    (pool_dir / "pool.mp4").write_bytes(b"pool")
    motion_assets = out_dir / "assets" / "motion"
    motion_assets.mkdir(parents=True)
    (motion_assets / "clip.mp4").write_bytes(b"motion")

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert result["mp4_count"] == 0


def test_attribution_required_only_for_by_licenses() -> None:
    def manifest_with(asset: dict[str, object]) -> list:
        return [
            (
                "broll",
                Path("/tmp/manifests/broll.json"),
                {"assets": [asset]},
            )
        ]

    _entries, incomplete = _collect_attributions(
        manifest_with(
            {
                "asset_id": "by_missing",
                "path": "/tmp/a.mp4",
                "creator": "",
                "license": "CC-BY",
                "provider": "openverse",
            }
        )
    )
    assert incomplete == ["by_missing"]

    _entries, incomplete_local = _collect_attributions(
        manifest_with(
            {
                "asset_id": "local_by",
                "path": "/tmp/a.mp4",
                "creator": "",
                "license": "CC-BY",
                "provider": "local",
            }
        )
    )
    assert incomplete_local == []

    _entries, incomplete_cc0 = _collect_attributions(
        manifest_with(
            {
                "asset_id": "cc0_asset",
                "path": "/tmp/a.mp4",
                "creator": "",
                "license": "CC0",
                "provider": "openverse",
            }
        )
    )
    assert incomplete_cc0 == []


def test_credits_dedupes_identical_lines() -> None:
    entry = {
        "asset_id": "one",
        "stage": "broll",
        "path": "/tmp/shared.mp4",
        "creator": "Ada Lovelace",
        "license": "CC-BY",
        "license_version": "4.0",
        "provider": "openverse",
        "source_url": "https://example.test/shared",
    }
    markdown = _credits_markdown(
        [entry, {**entry, "asset_id": "two"}],
        "video_final.kdenlive",
    )

    data_lines = [line for line in markdown.splitlines() if line.startswith("| `")]
    assert len(data_lines) == 1


def test_review_html_drag_drop_and_overrides(tmp_path: Path) -> None:
    media_a = tmp_path / "a.png"
    media_a.write_bytes(b"png-a")
    media_b = tmp_path / "b.png"
    media_b.write_bytes(b"png-b")
    items = [
        ReviewItem(
            asset_id="asset_a",
            kind="image",
            local_path=str(media_a),
            start_sec=1.0,
            end_sec=3.0,
            spoken_context="frase falada do slot A",
            title="Asset A",
            creator="Ada Lovelace",
            license="CC-BY",
            license_version="4.0",
            provider="openverse",
            source_url="https://example.test/a",
            motion="zoom_in",
            slot_index=3,
        ),
        ReviewItem(
            asset_id="asset_b",
            kind="image",
            local_path=str(media_b),
            start_sec=5.0,
            end_sec=7.0,
            spoken_context="frase falada do slot B",
            title="Asset B",
            motion="pan_left",
        ),
    ]

    output = build_review_html(tmp_path, items)
    text = output.read_text(encoding="utf-8")

    assert 'draggable="true"' in text
    assert 'data-slot-index="3"' in text
    assert 'data-start-sec="1.0"' in text
    assert "frase falada do slot A" in text
    assert "Baixar review_overrides.json" in text
    assert "Copiar JSON" in text
    assert "dragstart" in text and "dragover" in text and "drop" in text
    assert "review_overrides.json" in text
    assert "motion-select" in text
    assert "00:01" in text and "00:03" in text


def test_validator_exempts_audio_pool_and_cache_mp4s(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    audio_pool = out_dir / "audio_pool"
    audio_pool.mkdir(parents=True)
    (audio_pool / "song.mp4").write_bytes(b"pool audio")
    cache_dir = out_dir / "cache"
    cache_dir.mkdir(parents=True)
    (cache_dir / "preview.mp4").write_bytes(b"cache preview")

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    assert result["mp4_count"] == 0
    assert result["video_track_roles"]["V1"] == "source"
    assert result["video_track_roles"]["V3"] == "graphics"


def test_validator_catalog_fallback_fills_creator(
    tmp_path: Path,
) -> None:
    (tmp_path / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": "/tmp/shared.mp4",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                    "license_version": "4.0",
                    "provider": "openverse",
                    "source_url": "https://example.test/shared",
                }
            }
        ),
        encoding="utf-8",
    )
    catalogs = _load_catalogs([tmp_path])
    entries, incomplete = _collect_attributions(
        [
            (
                "broll",
                tmp_path / "manifests" / "broll.json",
                {
                    "assets": [
                        {
                            "asset_id": "no_creator",
                            "path": "/tmp/shared.mp4",
                            "creator": "",
                            "license": "CC-BY",
                            "provider": "openverse",
                        }
                    ]
                },
            )
        ],
        catalogs,
        [tmp_path],
    )
    assert entries[0]["creator"] == "Ada Lovelace"
    assert entries[0]["license_version"] == "4.0"
    assert incomplete == []


def test_probe_webm_has_alpha_real_opaque_and_missing(
    tmp_path: Path,
) -> None:
    ffmpeg = find_ffmpeg()
    alpha_webm = tmp_path / "alpha.webm"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=64x64:d=1:r=10",
            "-vf",
            "format=yuva420p,geq=r='255':g='0':b='0':a='128'",
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuva420p",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(alpha_webm),
        ],
        timeout=120.0,
        stage="core_alpha_probe",
    )
    assert probe_webm_has_alpha(alpha_webm) is True

    opaque_webm = tmp_path / "opaque.webm"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=64x64:d=1:r=10",
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuv420p",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(opaque_webm),
        ],
        timeout=120.0,
        stage="core_opaque_probe",
    )
    assert probe_webm_has_alpha(opaque_webm) is False
    assert probe_webm_has_alpha(tmp_path / "missing.webm") is False
    corrupt = tmp_path / "corrupt.webm"
    corrupt.write_bytes(b"not a webm")
    assert probe_webm_has_alpha(corrupt) is False


def test_qa_time_budget_adaptive() -> None:
    budget, per_frame = _qa_time_budget(8, 600.0, 0.0)
    assert budget == 190.0
    assert per_frame == 25.0
    budget_one, per_one = _qa_time_budget(1, 10.0, 0.0)
    assert budget_one == 120.0
    assert per_one == 120.0
    budget_explicit, per_explicit = _qa_time_budget(2, 2.0, 60.0)
    assert budget_explicit == 60.0
    assert per_explicit == 30.0


def test_qa_contact_sheet_portrait_cell_ratio(tmp_path: Path) -> None:
    frames: list[tuple[int, Path, str]] = []
    for index in range(2):
        path = tmp_path / f"portrait{index}.png"
        Image.new("RGB", (180, 320), (20, 40, 200)).save(path)
        frames.append((index * 15, path, "uniform"))
    sheet_path = _build_contact_sheet(frames, fps=30.0, output_dir=tmp_path)
    with Image.open(sheet_path) as sheet:
        width, height = sheet.size
    # 2 columns x 1 row of 480x853 cells + 28px label strip.
    assert (width, height) == (960, 881)


def test_qa_sheet_directed_samples_from_job(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip("melt not found")
    ffmpeg = find_ffmpeg()
    video = tmp_path / "directed.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=2:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(video),
        ],
        timeout=120.0,
        stage="core_qa_directed_video",
    )
    asset = KdenliveAsset(
        asset_id="base",
        path=str(video),
        kind="video",
        duration_frames=60,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="base",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
    )
    spec = KdenliveProjectSpec(
        profile=_profile(),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
        ],
    )
    project = tmp_path / "directed.kdenlive"
    from vf_core.kdenlive import compile_kdenlive_project

    compile_kdenlive_project(spec, project)
    broll_file = tmp_path / "broll.mp4"
    broll_file.write_bytes(b"broll")
    broll = StageManifest(
        stage="broll",
        base_video=str(video),
        assets=[
            AssetEntry(
                asset_id="directed_broll",
                stage="broll",
                kind="video",
                path=str(broll_file),
                start_sec=0.5,
                end_sec=1.5,
                duration_sec=1.0,
                z_hint=10,
            )
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    broll_path = manifests_dir / "broll.json"
    write_json_atomic(broll_path, broll)
    motion = StageManifest(
        stage="motion",
        base_video=str(video),
        assets=[],
        created_at_utc="2026-12-10T00:00:00Z",
        meta={
            "v1_camera_fx": [
                {
                    "start_sec": 0.0,
                    "end_sec": 1.0,
                    "effect": "zoom_in",
                    "keyframes": [],
                }
            ]
        },
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion)
    base = BaseTimeline(
        source_video=str(video),
        edited_duration_sec=2.0,
        profile=_profile(),
        assets=[asset.model_copy(deep=True)],
        tracks=[
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    job = JobState(
        job_id="qa-directed",
        project_dir=str(tmp_path),
        source_video=str(video),
        base_timeline_path=str(base_path),
        completed_stages=["cut", "broll", "motion"],
        manifests={
            "broll": str(broll_path),
            "motion": str(motion_path),
        },
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)

    result = generate_qa_contact_sheet(
        project,
        tmp_path / "qa directed out",
        max_frames=6,
        timeout_sec=0.0,
        job_state_path=job_path,
    )
    assert result["ok"] is True, result
    assert result["per_frame_timeout_sec"] >= 25.0
    labels = result["labels"]
    assert any(str(label).startswith("broll:") for label in labels)
    assert any(str(label).startswith("camera_fx:") for label in labels)
    report_html = Path(result["qa_report_path"]).read_text(encoding="utf-8")
    assert "broll:directed_broll" in report_html


def test_validator_catalog_lookup_normcase(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(os.path, "normcase", lambda value: str(value).lower())
    (tmp_path / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": "/tmp/Shared.MP4",
                    "creator": "Ada Lovelace",
                    "license": "CC-BY",
                }
            }
        ),
        encoding="utf-8",
    )
    catalogs = _load_catalogs([tmp_path])
    hit = _catalog_lookup("/tmp/shared.mp4", catalogs, [tmp_path])
    assert hit is not None
    assert hit["creator"] == "Ada Lovelace"


def test_validator_single_xml_parse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import xml.etree.ElementTree as ET

    kdenlive, job_path, _out_dir = _project(tmp_path)
    original_parse = ET.parse
    calls = {"count": 0}

    def counting_parse(*args, **kwargs):
        calls["count"] += 1
        return original_parse(*args, **kwargs)

    monkeypatch.setattr(ET, "parse", counting_parse)
    result = validate_final_project(kdenlive, job_path)
    assert result["ok"] is True, result["errors"]
    assert calls["count"] == 1


def test_probe_webm_has_alpha_single_ffprobe_pass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.ffmpeg as ffmpeg_module

    ffmpeg = find_ffmpeg()
    alpha_webm = tmp_path / "alpha1pass.webm"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=64x64:d=1:r=10",
            "-vf",
            "format=yuva420p,geq=r='255':g='0':b='0':a='128'",
            "-c:v",
            "libvpx-vp9",
            "-pix_fmt",
            "yuva420p",
            "-auto-alt-ref",
            "0",
            "-b:v",
            "0",
            "-crf",
            "30",
            str(alpha_webm),
        ],
        timeout=120.0,
        stage="core_alpha_onepass",
    )
    original = ffmpeg_module.run_ffmpeg_safe
    calls = {"ffprobe": 0}

    def counting_run(argv, **kwargs):
        if "ffprobe" in Path(str(argv[0])).name:
            calls["ffprobe"] += 1
        return original(argv, **kwargs)

    monkeypatch.setattr(ffmpeg_module, "run_ffmpeg_safe", counting_run)
    assert probe_webm_has_alpha(alpha_webm) is True
    assert calls["ffprobe"] == 1


def test_qa_sheet_parallel_order_and_timeout(tmp_path: Path) -> None:
    if find_melt() is None:
        pytest.skip("melt not found")
    ffmpeg = find_ffmpeg()
    video = tmp_path / "parallel.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=2:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(video),
        ],
        timeout=120.0,
        stage="core_qa_parallel_video",
    )
    asset = KdenliveAsset(
        asset_id="base",
        path=str(video),
        kind="video",
        duration_frames=60,
        width=320,
        height=180,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="base",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=60,
    )
    spec = KdenliveProjectSpec(
        profile=_profile(),
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
        ],
    )
    project = tmp_path / "parallel.kdenlive"
    from vf_core.kdenlive import compile_kdenlive_project

    compile_kdenlive_project(spec, project)

    result = generate_qa_contact_sheet(
        project,
        tmp_path / "parallel out",
        timestamps_sec=[0.2, 0.8, 1.4, 1.9],
        timeout_sec=0.0,
    )
    assert result["ok"] is True, result
    assert result["frames"] == sorted(result["frames"])
    assert result["frame_count"] == 4

    capped = generate_qa_contact_sheet(
        project,
        tmp_path / "parallel capped out",
        timestamps_sec=[0.2, 0.8, 1.4, 1.9],
        timeout_sec=0.0,
        max_workers=2,
    )
    assert capped["ok"] is True, capped
    assert capped["frames"] == sorted(capped["frames"])
    assert capped["frame_count"] == 4
    assert capped["max_workers"] == 2

    timed_out = generate_qa_contact_sheet(
        project,
        tmp_path / "timeout out",
        timestamps_sec=[0.2, 0.8, 1.4, 1.9],
        timeout_sec=0.001,
    )
    assert timed_out["ok"] is False
    assert timed_out["error_code"] == "qa_sheet_timeout"


def test_attribution_unknown_license_incomplete() -> None:
    def manifest_with(asset: dict[str, object]) -> list:
        return [
            (
                "broll",
                Path("/tmp/manifests/broll.json"),
                {"assets": [asset]},
            )
        ]

    for license_value in ("unknown", "", "UNKNOWN"):
        _entries, incomplete = _collect_attributions(
            manifest_with(
                {
                    "asset_id": "mystery",
                    "path": "/tmp/mystery.mp4",
                    "creator": "Someone",
                    "license": license_value,
                    "provider": "openverse",
                }
            )
        )
        assert incomplete == ["mystery"], license_value

    _entries, exempt = _collect_attributions(
        manifest_with(
            {
                "asset_id": "owned",
                "path": "/tmp/owned.mp4",
                "creator": "",
                "license": "unknown",
                "provider": "local",
            }
        )
    )
    assert exempt == []


def test_task_progress_dual_write_per_stage(tmp_path: Path) -> None:
    from vf_core.progress import TaskProgress

    progress = TaskProgress(tmp_path, "motion apply!", 4)
    progress.update(2, "halfway")
    default_payload = json.loads((tmp_path / "progress.json").read_text(encoding="utf-8"))
    stage_payload = json.loads(
        (tmp_path / "progress_motion_apply.json").read_text(encoding="utf-8")
    )
    assert default_payload == stage_payload
    assert stage_payload["current"] == 2
    assert stage_payload["stage"] == "motion apply!"
    other = TaskProgress(tmp_path, "broll_apply", 4)
    other.update(1, "first")
    assert (
        json.loads((tmp_path / "progress_motion_apply.json").read_text(encoding="utf-8"))["current"]
        == 2
    )
    assert (
        json.loads((tmp_path / "progress_broll_apply.json").read_text(encoding="utf-8"))["current"]
        == 1
    )


def test_review_html_anchor_covered_and_alternatives(
    tmp_path: Path,
) -> None:
    from vf_core.contracts import ReviewItem
    from vf_core.review import build_review_html

    video = tmp_path / "clip.mp4"
    video.write_bytes(b"clip")
    alternative = tmp_path / "alt.mp4"
    alternative.write_bytes(b"alt")
    item = ReviewItem(
        asset_id="one",
        kind="video",
        local_path=str(video),
        start_sec=9.25,
        end_sec=13.25,
        spoken_context="hoje eu joguei xadrez com meu irmao",
        covered_text="joguei xadrez com",
        anchor_word="xadrez",
        anchor_word_sec=10.0,
        candidate_id="cand-1",
        motion="zoom_in",
        alternatives=[
            {
                "candidate_id": "cand-2",
                "local_path": str(alternative),
                "title": "Alternativa",
            }
        ],
    )
    document = build_review_html(tmp_path, [item]).read_text(encoding="utf-8")
    assert '<mark class="anchor-word">xadrez</mark>' in document
    assert 'class="covered-text"' in document
    assert "alternative-picker" in document
    assert 'data-candidate-id="cand-1"' in document
    assert 'data-local-path="' in document
    assert "candidate_id: card.dataset.candidateId" in document
    assert "local_path: card.dataset.localPath" in document
    assert "[00:10]" in document

    unsafe = item.model_copy(
        update={
            "asset_id": "two",
            "spoken_context": "texto qualquer",
            "covered_text": "",
            "anchor_word": "<script>x</script>",
            "alternatives": [],
        }
    )
    unsafe_doc = build_review_html(tmp_path, [unsafe], output_name="unsafe.html").read_text(
        encoding="utf-8"
    )
    assert "anchor-badge" in unsafe_doc
    assert "&lt;script&gt;x&lt;/script&gt;" in unsafe_doc
    assert "<script>x</script>" not in unsafe_doc
    assert 'class="alternative-picker"' not in unsafe_doc


def test_attribution_captions_ass_exempt_unknown() -> None:
    _entries, incomplete = _collect_attributions(
        [
            (
                "captions",
                Path("/tmp/manifests/captions.json"),
                {
                    "assets": [
                        {
                            "asset_id": "captions_ass",
                            "kind": "subtitle",
                            "path": "/tmp/captions.ass",
                            "creator": "",
                            "license": "unknown",
                            "provider": "vf-captions",
                        }
                    ]
                },
            )
        ]
    )
    assert incomplete == []
    # External unknown media still incomplete.
    _entries2, incomplete2 = _collect_attributions(
        [
            (
                "broll",
                Path("/tmp/manifests/broll.json"),
                {
                    "assets": [
                        {
                            "asset_id": "ext",
                            "kind": "video",
                            "path": "/tmp/ext.mp4",
                            "creator": "",
                            "license": "unknown",
                            "provider": "openverse",
                        }
                    ]
                },
            )
        ]
    )
    assert incomplete2 == ["ext"]


def test_validator_v4_only_at_z30(tmp_path: Path) -> None:
    import json as _json

    kdenlive, job_path, out_dir = _project(tmp_path)
    manifest_dir = Path(job_path).parent / "manifests"
    broll_manifest = manifest_dir / "broll.json"
    payload = _json.loads(broll_manifest.read_text(encoding="utf-8"))
    asset = dict(payload["assets"][0])
    asset["asset_id"] = "z28_clip"
    asset["z_hint"] = 28
    payload["assets"].append(asset)
    broll_manifest.write_text(_json.dumps(payload), encoding="utf-8")
    result28 = validate_final_project(kdenlive, job_path)
    assert result28["video_track_roles"]["V4"] == "unused"
    asset["z_hint"] = 30
    payload["assets"][-1] = asset
    broll_manifest.write_text(_json.dumps(payload), encoding="utf-8")
    result30 = validate_final_project(kdenlive, job_path)
    assert result30["video_track_roles"].get("V4") == ("presenter_matte")


def test_validate_editorial_checks_detects_problems(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    manifests_dir = Path(job_path).parent / "manifests"
    # Opaque dummy webm (not a real VP9a file) as a motion graphic.
    opaque = tmp_path / "opaque.webm"
    opaque.write_bytes(b"not a real webm")
    presenter = tmp_path / "presenter.mp4"
    presenter.write_bytes(b"presenter")
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="gfx_opaque",
                stage="motion",
                kind="video",
                path=str(opaque),
                start_sec=0.5,
                end_sec=2.5,
                duration_sec=2.0,
                z_hint=20,
            ),
            AssetEntry(
                asset_id="presenter_fg",
                stage="motion",
                kind="video",
                path=str(presenter),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=30,
            ),
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion)
    # Duplicate the broll source path under a second asset id.
    broll_payload = json.loads((manifests_dir / "broll.json").read_text(encoding="utf-8"))
    duplicate = dict(broll_payload["assets"][0])
    duplicate["asset_id"] = "broll_clip_copy"
    broll_payload["assets"].append(duplicate)
    (manifests_dir / "broll.json").write_text(json.dumps(broll_payload), encoding="utf-8")
    job_payload = json.loads(Path(job_path).read_text(encoding="utf-8-sig"))
    job_payload["manifests"]["motion"] = str(motion_path)
    Path(job_path).write_text(json.dumps(job_payload), encoding="utf-8")

    result = validate_final_project(kdenlive, job_path)
    checks = result["editorial_checks"]
    assert checks["motion_alpha_ok"] is False
    assert "gfx_opaque" in checks["motion_missing_alpha"]
    assert "motion_webm_missing_alpha" in result["warnings"]
    assert checks["broll_duplicate_sources"]
    assert checks["broll_windows_total"] >= 1
    assert checks["broll_windows_with_video"] >= 1
    overlaps = checks["v3_v4_graphic_overlaps"]
    assert overlaps
    assert overlaps[0]["v3_asset_id"] == "gfx_opaque"
    assert overlaps[0]["v4_asset_id"] == "presenter_fg"
    assert result["v3_v4_graphic_overlaps"] == overlaps
    assert result["cross_stage_duplicate_sources"] == checks[
        "cross_stage_duplicate_sources"
    ]

    strict = validate_final_project(kdenlive, job_path, strict_editorial=True)
    assert strict["ok"] is False


def test_validate_overlap_ignores_text_behind_presenter_pair(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    manifests_dir = job_path.parent / "manifests"
    sign = tmp_path / "tb01_sign.png"
    sign.write_bytes(b"sign")
    presenter = tmp_path / "tb01_presenter.mp4"
    presenter.write_bytes(b"presenter")
    graphic = tmp_path / "g01.png"
    graphic.write_bytes(b"graphic")
    other_presenter = tmp_path / "g02.mp4"
    other_presenter.write_bytes(b"other")
    motion = StageManifest(
        stage="motion",
        base_video=str(tmp_path / "source.mp4"),
        assets=[
            AssetEntry(
                asset_id="tb01",
                stage="motion",
                kind="video",
                path=str(sign),
                start_sec=0.2,
                end_sec=1.2,
                duration_sec=1.0,
                z_hint=20,
                meta={"kind": "text_behind", "text_behind": True},
            ),
            AssetEntry(
                asset_id="tb01_fg",
                stage="motion",
                kind="video",
                path=str(presenter),
                start_sec=0.2,
                end_sec=1.2,
                duration_sec=1.0,
                z_hint=30,
                meta={"text_behind_presenter": True},
            ),
            AssetEntry(
                asset_id="g01",
                stage="motion",
                kind="image",
                path=str(graphic),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=20,
            ),
            AssetEntry(
                asset_id="g02",
                stage="motion",
                kind="video",
                path=str(other_presenter),
                start_sec=2.0,
                end_sec=3.0,
                duration_sec=1.0,
                z_hint=30,
            ),
        ],
        created_at_utc="2026-12-16T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion)
    job_payload = json.loads(job_path.read_text(encoding="utf-8"))
    job_payload["manifests"]["motion"] = str(motion_path)
    job_path.write_text(json.dumps(job_payload), encoding="utf-8")

    result = validate_final_project(kdenlive, job_path, write_reports=False)
    overlaps = result["editorial_checks"]["v3_v4_graphic_overlaps"]
    assert overlaps
    pairs = {(item["v3_asset_id"], item["v4_asset_id"]) for item in overlaps}
    assert ("tb01", "tb01_fg") not in pairs
    assert ("g01", "g02") in pairs
    assert pairs == {("g01", "g02")}


def test_validate_summary_missing_count_and_audio_loudness(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main
    from vf_core.validator import build_validation_summary

    kdenlive, job_path, out_dir = _project(tmp_path)
    audio_path = job_path.parent / "manifests" / "audio.json"
    audio_payload = json.loads(audio_path.read_text(encoding="utf-8"))
    audio_payload.setdefault("meta", {})["dialogue_mode_used"] = "track_gain"
    audio_path.write_text(json.dumps(audio_payload), encoding="utf-8")

    result = validate_final_project(kdenlive, job_path)
    assert result["missing_files_count"] == 0
    assert result["missing_files_count"] == len(result["missing_files"])
    assert result["audio_loudness"] == result["audio"]
    assert result["audio_loudness"]["dialogue_mode_used"] == "track_gain"
    assert set(result["audio_loudness"]) == {
        "measured_lufs",
        "effective_lufs",
        "true_peak_dbtp",
        "target_reached",
        "dialogue_mode_used",
    }
    report = json.loads((out_dir / "final_validation_report.json").read_text(encoding="utf-8"))
    assert report["missing_files_count"] == 0
    assert report["audio_loudness"] == result["audio_loudness"]
    summary = build_validation_summary(result)
    assert summary["missing_files_count"] == 0
    assert summary["audio_loudness"] == report["audio_loudness"]

    assert (
        cli_main(
            [
                "validate-project",
                str(kdenlive),
                "--job-state",
                str(job_path),
                "--output-dir",
                str(out_dir),
                "--summary",
            ]
        )
        == 0
    )
    cli_summary = json.loads(capsys.readouterr().out)
    assert cli_summary["missing_files_count"] == 0
    assert cli_summary["audio_loudness"] == result["audio_loudness"]


def test_validate_v360_editorial_screen_windows_and_anchor_lead(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    manifests_dir = job_path.parent / "manifests"
    broll_path = manifests_dir / "broll.json"
    payload = json.loads(broll_path.read_text(encoding="utf-8"))
    payload["assets"][0].setdefault("meta", {})["anchor_lead_sec"] = 1.25
    broll_path.write_text(json.dumps(payload), encoding="utf-8")
    scene_path = job_path.parent / "scene_map.json"
    scene_path.write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 100.0,
                        "is_screen_recording": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    result = validate_final_project(kdenlive, job_path, write_reports=False)
    checks = result["editorial_checks"]
    assert "V4" in result["video_track_roles"]
    assert result["video_track_roles"]["V4"] in {
        "presenter_matte",
        "unused",
    }
    assert checks["broll_windows_total"] >= 1
    assert checks["broll_windows_screen_skipped"] == checks["broll_windows_total"]
    assert checks["broll_windows_eligible"] == 0
    assert "broll_clip" in checks["broll_anchor_lead_warnings"]

    scene_path.write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 0.2,
                        "is_screen_recording": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    partial = validate_final_project(kdenlive, job_path, write_reports=False)
    partial_checks = partial["editorial_checks"]
    assert partial_checks["broll_windows_screen_skipped"] == 0
    assert partial_checks["broll_windows_eligible"] == partial_checks["broll_windows_total"]


def test_directed_samples_include_all_motion_assets(
    tmp_path: Path,
) -> None:
    from vf_core.qa_sheet import _directed_samples

    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    motion_assets = []
    for index in range(7):
        asset = AssetEntry(
            asset_id=f"gfx_{index}",
            stage="motion",
            kind="video",
            path=f"/tmp/gfx{index}.webm",
            start_sec=float(index * 10),
            end_sec=float(index * 10 + 4),
            duration_sec=4.0,
            z_hint=20,
            meta={"template": "kpi_counter"},
        )
        motion_assets.append(asset.model_dump(mode="json"))
    motion_path = manifests_dir / "motion.json"
    motion_path.write_text(
        json.dumps(
            {
                "stage": "motion",
                "base_video": "/tmp/source.mp4",
                "assets": motion_assets,
                "kdenlive_path": "",
                "created_at_utc": "2026-12-10T00:00:00Z",
                "meta": {},
            }
        ),
        encoding="utf-8",
    )
    broll_path = manifests_dir / "broll.json"
    broll_path.write_text(
        json.dumps(
            {
                "stage": "broll",
                "base_video": "/tmp/source.mp4",
                "assets": [
                    AssetEntry(
                        asset_id="b1",
                        stage="broll",
                        kind="video",
                        path="/tmp/b.mp4",
                        start_sec=5.0,
                        end_sec=8.0,
                        duration_sec=3.0,
                        z_hint=10,
                    ).model_dump(mode="json")
                ],
                "kdenlive_path": "",
                "created_at_utc": "2026-12-10T00:00:00Z",
                "meta": {},
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "qa-motion",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "manifests": {
                    "motion": str(motion_path),
                    "broll": str(broll_path),
                },
            }
        ),
        encoding="utf-8",
    )
    samples = _directed_samples(job_path, total_frames=30 * 90, fps=30.0, max_frames=8)
    labels = [label for _frame, label in samples]
    for index in range(7):
        assert any(label.startswith(f"gfx_{index} @") for label in labels), labels
    assert any(label.startswith("broll:") for label in labels)


def test_directed_samples_include_caption_styles(
    tmp_path: Path,
) -> None:
    from vf_core.qa_sheet import _directed_samples

    ass_path = tmp_path / "captions.ass"
    ass_path.write_text(
        "\n".join(
            [
                "[Script Info]",
                "ScriptType: v4.00+",
                "",
                "[Events]",
                "Dialogue: 0,0:00:01.00,0:00:03.00,editorial_gold_pequena,,0,0,0,,pequena",
                "Dialogue: 0,0:00:10.00,0:00:12.00,editorial_gold_media,,0,0,0,,media",
                "Dialogue: 0,0:00:20.00,0:00:22.00,editorial_gold_grande,,0,0,0,,grande",
                "",
            ]
        ),
        encoding="utf-8",
    )
    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    captions_path = manifests_dir / "captions.json"
    captions_path.write_text(
        json.dumps(
            {
                "stage": "captions",
                "base_video": "/tmp/source.mp4",
                "assets": [
                    {
                        "asset_id": "captions_ass",
                        "stage": "captions",
                        "kind": "subtitle",
                        "path": str(ass_path),
                        "start_sec": 0.0,
                        "end_sec": 30.0,
                        "duration_sec": 30.0,
                    }
                ],
                "kdenlive_path": "",
                "created_at_utc": "2026-12-10T00:00:00Z",
                "meta": {},
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "qa-captions",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "manifests": {"captions": str(captions_path)},
            }
        ),
        encoding="utf-8",
    )
    samples = _directed_samples(job_path, total_frames=30 * 90, fps=30.0, max_frames=8)
    labels = [label for _frame, label in samples]
    for suffix in ("pequena", "media", "grande"):
        assert any(label.startswith("caption ") and suffix in label for label in labels), labels
    assert len(samples) <= 24


def test_validate_cross_stage_duplicate_sources(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    manifests_dir = Path(job_path).parent / "manifests"
    broll_payload = json.loads((manifests_dir / "broll.json").read_text(encoding="utf-8"))
    shared_path = broll_payload["assets"][0]["path"]
    motion = StageManifest(
        stage="motion",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="shared_gfx",
                stage="motion",
                kind="image",
                path=shared_path,
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=20,
            )
        ],
        created_at_utc="2026-12-12T00:00:00Z",
    )
    motion_path = manifests_dir / "motion.json"
    write_json_atomic(motion_path, motion)
    job_payload = json.loads(Path(job_path).read_text(encoding="utf-8-sig"))
    job_payload["manifests"]["motion"] = str(motion_path)
    Path(job_path).write_text(json.dumps(job_payload), encoding="utf-8")
    result = validate_final_project(kdenlive, job_path)
    checks = result["editorial_checks"]
    assert checks["cross_stage_duplicate_sources"]
    assert result["cross_stage_duplicate_sources"] == checks[
        "cross_stage_duplicate_sources"
    ]
    assert result["v3_v4_graphic_overlaps"] == checks[
        "v3_v4_graphic_overlaps"
    ]
    assert "cross_stage_duplicate_source" in result["warnings"]


def test_validator_dark_channel_black_gaps(tmp_path: Path) -> None:
    kdenlive, job_path, _out_dir = _project(tmp_path)
    job_payload = json.loads(job_path.read_text(encoding="utf-8"))
    job_payload["hide_v1"] = True
    job_path.write_text(json.dumps(job_payload), encoding="utf-8")
    result = validate_final_project(kdenlive, job_path)
    checks = result["editorial_checks"]
    assert checks["dark_channel_coverage_pct"] < 99.0
    assert checks["dark_channel_black_gaps"] >= 1
    assert "dark_channel_black_gaps" in result["warnings"]


def test_validator_detects_short_double_crop(tmp_path: Path) -> None:
    kdenlive = tmp_path / "double.kdenlive"
    kdenlive.write_text(
        "\n".join(
            [
                '<mlt><profile width="1080" height="1920"/>',
                '<playlist id="playlist0">',
                '<entry producer="chain0">',
                '<filter id="filter0">'
                '<property name="mlt_service">qtblend</property>'
                '<property name="rect">'
                "00:00:00.000=-1571 0 3413 1920 1.000000"
                "</property></filter>",
                '<filter id="filter1">'
                '<property name="mlt_service">qtblend</property>'
                '<property name="rect">'
                "00:00:00.000=0 0 1080 1920 1.000000"
                "</property></filter>",
                "</entry></playlist></mlt>",
            ]
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "double-crop",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )
    result = validate_final_project(kdenlive, job_path, write_reports=False)
    assert result["editorial_checks"]["short_double_crop_detected"] is True
    assert result["ok"] is False


def test_timeline_occupancy_loads_v1_camera_fx(
    tmp_path: Path,
) -> None:
    from vf_core.timeline_occupancy import load_timeline_occupancy

    manifests_dir = tmp_path / "manifests"
    manifests_dir.mkdir()
    motion_path = manifests_dir / "motion.json"
    motion_path.write_text(
        json.dumps(
            {
                "stage": "motion",
                "base_video": "/tmp/source.mp4",
                "assets": [],
                "kdenlive_path": "",
                "created_at_utc": "2026-12-10T00:00:00Z",
                "meta": {"v1_camera_fx": [{"start_sec": 5.0, "end_sec": 9.0}]},
            }
        ),
        encoding="utf-8",
    )
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "occ-fx",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "manifests": {"motion": str(motion_path)},
            }
        ),
        encoding="utf-8",
    )
    occupancy = load_timeline_occupancy(job_path)
    assert occupancy.intervals(tracks=["v1_camera_fx"]) == [(5.0, 9.0)]


def test_validate_final_project_writes_reports_in_dados(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, out_dir = _project(tmp_path)
    payload = json.loads(job_path.read_text(encoding="utf-8"))
    payload["layout_version"] = 2
    job_path.write_text(json.dumps(payload), encoding="utf-8")
    (out_dir / "_dados").mkdir(exist_ok=True)

    result = validate_final_project(kdenlive, job_path)

    assert result["ok"] is True, result["errors"]
    reports_dir = out_dir / "_dados" / "relatorios"
    assert (reports_dir / "CREDITS.md").is_file()
    assert (reports_dir / "final_validation_report.json").is_file()
    assert result["credits_path"] == str(reports_dir / "CREDITS.md")
    assert result["report_path"] == str(reports_dir / "final_validation_report.json")
    assert not (out_dir / "CREDITS.md").exists()
    assert not (out_dir / "final_validation_report.json").exists()


@pytest.mark.skipif(shutil.which("melt") is None, reason="melt binary is not installed")
def test_qa_contact_sheet_writes_in_dados_relatórios(
    tmp_path: Path,
) -> None:
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    kdenlive, job_path, out_dir = _project(project_dir)
    (out_dir / "_dados").mkdir(exist_ok=True)

    result = generate_qa_contact_sheet(
        kdenlive,
        out_dir,
        max_frames=2,
        job_state_path=job_path,
    )

    assert result["ok"] is True, result
    reports_dir = (out_dir / "_dados" / "relatorios").resolve()
    assert Path(result["qa_sheet_path"]) == (reports_dir / "qa_contact_sheet.png")
    assert Path(result["qa_report_path"]) == (reports_dir / "qa_report.html")
    assert (reports_dir / "qa_contact_sheet.png").is_file()
    assert (reports_dir / "qa_report.html").is_file()
    assert not (out_dir / "qa_contact_sheet.png").exists()


def test_timeline_occupancy_layout2_relative_paths(
    tmp_path: Path,
) -> None:
    from vf_core.timeline_occupancy import load_timeline_occupancy

    root = tmp_path / "proj"
    state_dir = root / "_dados" / "state"
    manifests_dir = root / "_dados" / "manifests"
    state_dir.mkdir(parents=True)
    manifests_dir.mkdir(parents=True)
    clip = root / "_dados" / "assets" / "broll" / "clip.mp4"
    clip.parent.mkdir(parents=True)
    clip.write_bytes(b"clip")
    manifest = StageManifest(
        stage="broll",
        base_video=str(root / "source.mp4"),
        assets=[
            AssetEntry(
                asset_id="broll_clip",
                stage="broll",
                kind="video",
                path=str(clip),
                start_sec=1.0,
                end_sec=3.0,
                duration_sec=2.0,
                z_hint=10,
            )
        ],
        created_at_utc="2026-12-13T00:00:00Z",
    )
    write_json_atomic(manifests_dir / "broll.json", manifest)
    (state_dir / "scene_map.json").write_text(
        json.dumps(
            {
                "segments": [
                    {
                        "start_sec": 5.0,
                        "end_sec": 7.0,
                        "is_screen_recording": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    job = JobState(
        job_id="layout2-job",
        project_dir=str(root),
        source_video=str(root / "source.mp4"),
        layout_version=2,
        manifests={"broll": "_dados/manifests/broll.json"},
        scene_map_path="_dados/state/scene_map.json",
    )
    write_json_atomic(state_dir / "layout2_job_state.json", job)

    occupancy = load_timeline_occupancy(job)

    assert occupancy.is_blocked(1.5, 2.5, tracks=["V2"])
    assert occupancy.is_blocked(5.5, 6.5, tracks=["screen_recording"])
    assert not occupancy.is_blocked(3.5, 4.5, tracks=["V2"])


def _framing_job(tmp_path: Path) -> Path:
    job_path = tmp_path / "job_state.json"
    job_path.write_text(
        json.dumps(
            {
                "job_id": "framing-job",
                "project_dir": str(tmp_path),
                "source_video": "/tmp/source.mp4",
                "base_timeline_path": str(tmp_path / "base.json"),
                "manifests": {},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "base.json").write_text(
        json.dumps(
            {
                "assets": [
                    {
                        "path": "/tmp/source.mp4",
                        "width": 1920,
                        "height": 1080,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    return job_path


def test_validator_detects_short_letterbox_crop(tmp_path: Path) -> None:
    kdenlive = tmp_path / "letterbox.kdenlive"
    kdenlive.write_text(
        "\n".join(
            [
                '<mlt><profile width="1080" height="1920"/>',
                '<chain id="chain0"><property name="resource">/tmp/source.mp4</property></chain>',
                '<playlist id="playlist0">',
                '<entry producer="chain0">',
                '<filter id="filter0">'
                '<property name="mlt_service">avfilter.crop</property>'
                "</filter>",
                "</entry></playlist></mlt>",
            ]
        ),
        encoding="utf-8",
    )
    result = validate_final_project(kdenlive, _framing_job(tmp_path), write_reports=False)
    assert result["editorial_checks"]["short_letterbox_crop_detected"] is True
    assert "short_letterbox_crop_detected" in result["errors"]


def test_validator_split_screen_presenter_not_flagged(
    tmp_path: Path,
) -> None:
    kdenlive = tmp_path / "split.kdenlive"
    kdenlive.write_text(
        "\n".join(
            [
                '<mlt><profile width="1080" height="1920"/>',
                '<chain id="chain0"><property name="resource">/tmp/source.mp4</property></chain>',
                '<playlist id="playlist0">',
                '<entry producer="chain0">',
                '<filter id="filter0">'
                '<property name="mlt_service">avfilter.crop</property>'
                "</filter>",
                '<filter id="filter1">'
                '<property name="mlt_service">qtblend</property>'
                '<property name="rect">'
                "00:00:00.000=0 0 1080 960 1.000000"
                "</property></filter>",
                "</entry></playlist></mlt>",
            ]
        ),
        encoding="utf-8",
    )
    result = validate_final_project(kdenlive, _framing_job(tmp_path), write_reports=False)
    assert result["editorial_checks"]["short_letterbox_crop_detected"] is False
    assert result["editorial_checks"]["short_double_crop_detected"] is False


def test_validate_dark_channel_gate_is_blocking(tmp_path: Path) -> None:
    _kdenlive, job_path, _out_dir = _project(tmp_path)
    payload = json.loads(job_path.read_text(encoding="utf-8"))
    payload["hide_v1"] = True
    job_path.write_text(json.dumps(payload), encoding="utf-8")

    result = validate_final_project(_kdenlive, job_path, write_reports=False)

    assert result["editorial_checks"]["dark_channel_black_gaps"] > 0
    assert "dark_channel_incomplete_coverage" in result["errors"]
    assert result["ok"] is False


def test_qa_sheet_min_frames_complements_directed_samples(
    tmp_path: Path,
) -> None:
    if find_melt() is None:
        pytest.skip("melt is required for the QA sheet test")
    kdenlive, job_path, out_dir = _project(tmp_path)
    payload = json.loads(job_path.read_text(encoding="utf-8"))
    payload["manifests"] = {"captions": payload["manifests"]["captions"]}
    job_path.write_text(json.dumps(payload), encoding="utf-8")

    result = generate_qa_contact_sheet(
        kdenlive,
        out_dir / "qa-min",
        max_frames=8,
        job_state_path=job_path,
    )

    assert result["ok"] is True, result
    assert result["frame_count"] >= 6


def _write_sync_wav(path: Path, seconds: float) -> Path:
    frames = max(1, int(round(seconds * 16000)))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x01\x00" * frames)
    return path


def _sync_project(
    project_dir: Path,
    *,
    video_seconds: float,
    transcript_seconds: float | None = None,
    music_seconds: float | None = None,
    dialogue_seconds: float | None = None,
    v2_overlay: Path | None = None,
    screen_input: Path | None = None,
) -> tuple[Path, Path, BaseTimeline]:
    project_dir.mkdir(parents=True, exist_ok=True)
    prof = _profile()
    source = project_dir / "source.mp4"
    source.write_bytes(b"source video")
    frames = max(1, int(round(video_seconds * prof.fps_num / prof.fps_den)))
    source_asset = KdenliveAsset(
        asset_id="source",
        path=str(source),
        kind="video",
        duration_frames=frames,
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
    )
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=frames,
        av_group_key="cut-1",
    )
    tracks = [
        KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
        KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
    ]
    assets = [source_asset]
    if v2_overlay is not None:
        overlay_asset = KdenliveAsset(
            asset_id="v2_overlay",
            path=str(v2_overlay.resolve()),
            kind="video",
            duration_frames=max(1, min(frames, 30)),
            width=1280,
            height=720,
            fps_num=30,
            fps_den=1,
        )
        overlay_clip = KdenliveClipItem(
            asset_id="v2_overlay",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=overlay_asset.duration_frames,
        )
        assets.append(overlay_asset)
        tracks.append(
            KdenliveTrackSpec(name="V2", kind="video", clips=[overlay_clip])
        )
    base = BaseTimeline(
        source_video=str(source),
        edited_duration_sec=video_seconds,
        profile=prof,
        assets=assets,
        tracks=tracks,
    )
    base_path = project_dir / "base_timeline.json"
    write_json_atomic(base_path, base)

    manifests_dir = project_dir / "manifests"
    manifests_dir.mkdir(exist_ok=True)
    manifests: dict[str, str] = {}
    transcript_path: Path | None = None
    if transcript_seconds is not None:
        transcript_path = project_dir / "edited_transcript.json"
        write_json_atomic(
            transcript_path,
            {"edited_duration_sec": transcript_seconds},
        )
    audio_assets: list[AssetEntry] = []
    audio_meta: dict[str, object] = {}
    if music_seconds is not None:
        music_file = project_dir / "music.wav"
        music_file.write_bytes(b"music wav")
        audio_assets.append(
            AssetEntry(
                asset_id="music",
                stage="audio",
                kind="music",
                path=str(music_file),
                start_sec=0.0,
                end_sec=music_seconds,
                duration_sec=music_seconds,
            )
        )
    if dialogue_seconds is not None:
        dialogue_file = _write_sync_wav(
            project_dir / "dialogue_a1_norm.wav",
            dialogue_seconds,
        )
        audio_meta["dialogue_wav_path"] = str(dialogue_file)
    if audio_assets or audio_meta:
        audio_manifest = StageManifest(
            stage="audio",
            base_video=str(source),
            assets=audio_assets,
            created_at_utc="2026-12-20T00:00:00Z",
            meta=audio_meta,
        )
        audio_path = manifests_dir / "audio.json"
        write_json_atomic(audio_path, audio_manifest)
        manifests["audio"] = str(audio_path)
    inputs = (
        [MediaInputSpec(path=str(screen_input), role="screen", label="screen")]
        if screen_input is not None
        else []
    )
    job = JobState(
        job_id="timeline-sync-job",
        project_dir=str(project_dir),
        source_video=str(source),
        base_video=str(source),
        base_timeline_path=str(base_path),
        edited_transcript_path=(
            str(transcript_path) if transcript_path is not None else ""
        ),
        completed_stages=["cut"],
        manifests=manifests,
        inputs=inputs,
    )
    job_path = project_dir / "job_state.json"
    write_json_atomic(job_path, job)
    out_dir = project_dir / "out"
    out_dir.mkdir(exist_ok=True)
    kdenlive = canonical_final_kdenlive_path(out_dir, "video")
    compile_envelope_kdenlive(job_path, kdenlive)
    return kdenlive, job_path, base


def test_validator_timeline_sync_detects_v1_transcript_mismatch(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _base = _sync_project(
        tmp_path,
        video_seconds=1064.65,
        transcript_seconds=575.2,
    )
    result = validate_final_project(kdenlive, job_path, write_reports=False)
    assert result["ok"] is False
    assert "v1_transcript_duration_mismatch" in result["errors"]
    sync = result["timeline_sync"]
    assert sync["kdenlive_duration_sec"] == pytest.approx(1064.65, abs=0.05)
    assert sync["transcript_duration_sec"] == pytest.approx(575.2)
    assert sync["timeline_transcript_sync_ok"] is False
    assert sync["sync_errors"] == ["v1_transcript_duration_mismatch"]
    from vf_core.validator import build_validation_summary

    summary = build_validation_summary(result)
    assert summary["timeline_sync"]["transcript_duration_sec"] == pytest.approx(
        575.2
    )
    assert summary["timeline_sync"]["timeline_transcript_sync_ok"] is False


def test_validator_timeline_sync_without_transcript_has_no_false_positive(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _base = _sync_project(
        tmp_path,
        video_seconds=60.0,
    )
    result = validate_final_project(kdenlive, job_path, write_reports=False)
    assert result["ok"] is True, result["errors"]
    sync = result["timeline_sync"]
    assert sync["transcript_duration_sec"] is None
    assert sync["timeline_transcript_sync_ok"] is True
    assert "v1_transcript_duration_mismatch" not in result["errors"]


def test_validator_timeline_sync_music_966_percent_passes_without_warning(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _base = _sync_project(
        tmp_path,
        video_seconds=60.0,
        music_seconds=58.0,
    )
    result = validate_final_project(kdenlive, job_path, write_reports=False)
    assert result["ok"] is True, result["errors"]
    sync = result["timeline_sync"]
    assert sync["music_coverage_ratio"] == pytest.approx(58.0 / 60.0)
    assert sync["music_coverage_ok"] is True
    assert sync["kdenlive_duration_sec"] == pytest.approx(60.0)
    assert not any(
        warning.startswith("music_coverage_incomplete:")
        for warning in result["warnings"]
    )


def test_validator_timeline_sync_music_54_percent_warns(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _base = _sync_project(
        tmp_path,
        video_seconds=1064.0,
        music_seconds=575.0,
    )
    result = validate_final_project(kdenlive, job_path, write_reports=False)
    assert result["ok"] is True, result["errors"]
    sync = result["timeline_sync"]
    assert sync["music_coverage_ratio"] == pytest.approx(575.0 / 1064.0)
    assert sync["music_coverage_ok"] is False
    assert "music_coverage_incomplete:54.0%" in result["warnings"]
    assert "music_coverage_incomplete:54.0%" in sync["sync_warnings"]


def test_validator_timeline_sync_detects_dialogue_duration_mismatch(
    tmp_path: Path,
) -> None:
    kdenlive, job_path, _base = _sync_project(
        tmp_path,
        video_seconds=60.0,
        dialogue_seconds=30.0,
    )
    result = validate_final_project(kdenlive, job_path, write_reports=False)
    assert result["ok"] is False
    assert "dialogue_duration_mismatch" in result["errors"]
    sync = result["timeline_sync"]
    assert sync["dialogue_duration_sec"] == pytest.approx(30.0, abs=0.05)
    assert sync["dialogue_duration_sync_ok"] is False
    assert sync["sync_errors"] == ["dialogue_duration_mismatch"]


def test_validator_timeline_sync_flags_unplanned_v2_overlay_at_zero(
    tmp_path: Path,
) -> None:
    raw_overlay = tmp_path / "b_roll_source.mp4"
    raw_overlay.write_bytes(b"raw overlay")
    kdenlive, job_path, _base = _sync_project(
        tmp_path / "overlay",
        video_seconds=10.0,
        v2_overlay=raw_overlay,
    )
    result = validate_final_project(kdenlive, job_path, write_reports=False)
    assert result["ok"] is True, result["errors"]
    sync = result["timeline_sync"]
    assert sync["unplanned_v2_overlay_at_zero"] is True
    assert sync["unplanned_v2_at_zero"] is True
    assert "unplanned_v2_overlay_at_zero" in result["warnings"]
    assert "unplanned_v2_overlay_at_zero" in sync["sync_warnings"]

    screen = tmp_path / "screen.mp4"
    screen.write_bytes(b"screen")
    allowed_kdenlive, allowed_job, _allowed_base = _sync_project(
        tmp_path / "screen_allowed",
        video_seconds=10.0,
        v2_overlay=screen,
        screen_input=screen,
    )
    allowed = validate_final_project(
        allowed_kdenlive,
        allowed_job,
        write_reports=False,
    )
    assert allowed["ok"] is True, allowed["errors"]
    assert allowed["timeline_sync"]["unplanned_v2_overlay_at_zero"] is False
    assert "unplanned_v2_overlay_at_zero" not in allowed["warnings"]


def test_cli_qa_sheet_output_dir_defaults_to_project_parent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core import cli as cli_module

    project_dir = tmp_path / "short_01"
    project_dir.mkdir()
    project = project_dir / "short_01.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")
    calls: list[tuple[Path, Path]] = []

    def fake_generate(kdenlive: Path, output_dir: Path, **kwargs):
        calls.append((Path(kdenlive), Path(output_dir)))
        return {"ok": True, "qa_sheet_path": str(output_dir)}

    monkeypatch.setattr(cli_module, "generate_qa_contact_sheet", fake_generate)
    assert cli_module.main(["qa-sheet", str(project)]) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["ok"] is True
    assert calls == [(project, project_dir.resolve())]

    calls.clear()
    assert (
        cli_module.main(
            [
                "qa-sheet",
                str(project),
                "--output-dir",
                str(tmp_path / "custom-qa"),
            ]
        )
        == 0
    )
    assert calls[-1][1] == tmp_path / "custom-qa"


def _fake_qa_timing(total_frames: int = 60):
    root = ET.Element("mlt")
    profile = ET.SubElement(root, "profile")
    profile.set("width", "1920")
    profile.set("height", "1080")
    profile.set("frame_rate_num", "30")
    profile.set("frame_rate_den", "1")
    return root, 30, 1, total_frames


def test_qa_sheet_visual_qa_detects_black_frame(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import numpy as _np

    from vf_core import qa_sheet as qa_module

    project = tmp_path / "visual.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")
    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    monkeypatch.setattr(
        qa_module,
        "_parse_project_timing",
        lambda _project: _fake_qa_timing(60),
    )

    def fake_extract(_melt, _project, frame, dest_png, **_kwargs):
        if frame == 6:
            Image.new("RGB", (64, 36), (0, 0, 0)).save(dest_png)
        else:
            arr = _np.zeros((36, 64, 3), dtype=_np.uint8)
            arr[:, :, 0] = _np.linspace(0, 255, 64, dtype=_np.uint8)
            arr[:, :, 1] = 120
            arr[:, :, 2] = 200
            Image.fromarray(arr).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract)
    result = generate_qa_contact_sheet(
        project,
        tmp_path / "visual-out",
        timestamps_sec=[0.2, 1.2],
        timeout_sec=0.0,
        max_workers=2,
    )
    assert result["ok"] is True, result
    visual_qa = result["visual_qa"]
    assert visual_qa["black_frames_count"] == 1
    assert visual_qa["low_contrast_frames_count"] == 1
    assert len(visual_qa["frames"]) == 2
    black = next(
        item for item in visual_qa["frames"] if item["frame"] == 6
    )
    colored = next(
        item for item in visual_qa["frames"] if item["frame"] == 36
    )
    assert black["is_black"] is True
    assert black["is_low_contrast"] is True
    assert black["mean_luma"] < 8.0
    assert colored["is_black"] is False
    assert colored["is_low_contrast"] is False
    assert colored["std_luma"] > 10.0
    report_html = Path(result["qa_report_path"]).read_text(encoding="utf-8")
    assert "Alerta visual" in report_html
    assert "frame preto" in report_html
    assert "black_frames_count=1" in report_html
    assert "qa-visual-alert" in report_html


def test_qa_sheet_reuses_single_fallback_mkv(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_core import qa_sheet as qa_module

    project = tmp_path / "fallback.kdenlive"
    project.write_text("<mlt/>", encoding="utf-8")
    monkeypatch.setattr(qa_module, "find_melt", lambda: Path("/fake/melt"))
    monkeypatch.setattr(
        qa_module,
        "_parse_project_timing",
        lambda _project: _fake_qa_timing(60),
    )
    render_calls: list[Path] = []

    def fake_extract_melt(*_args, **_kwargs) -> bool:
        return False

    def fake_render(_melt, _project, mkv_path, **_kwargs) -> bool:
        render_calls.append(Path(mkv_path))
        Path(mkv_path).write_bytes(b"fake-fallback-mkv")
        return True

    fallback_extracts: list[int] = []

    def fake_extract_from_mkv(
        mkv_path,
        dest_png,
        *,
        frame,
        fps,
        timeout_sec,
        cancel_event=None,
    ) -> bool:
        _ = mkv_path, fps, timeout_sec, cancel_event
        fallback_extracts.append(int(frame))
        Image.new("RGB", (64, 36), (80, 160, 220)).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "_extract_frame_png", fake_extract_melt)
    monkeypatch.setattr(qa_module, "_render_project_mkv", fake_render)
    monkeypatch.setattr(
        qa_module,
        "_extract_frame_from_mkv",
        fake_extract_from_mkv,
    )
    result = generate_qa_contact_sheet(
        project,
        tmp_path / "fallback-out",
        timestamps_sec=[0.1, 0.5, 0.9, 1.3],
        timeout_sec=0.0,
        max_workers=3,
    )
    assert result["ok"] is True, result
    assert result["frame_count"] == 4
    assert len(render_calls) == 1
    assert sorted(fallback_extracts) == [3, 15, 27, 39]
    assert result["visual_qa"]["black_frames_count"] == 0


def test_extract_thumbnail_candidates_opencv_fast_path_and_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import types

    import numpy as _np

    from vf_core import qa_sheet as qa_module
    from vf_core.qa_sheet import extract_thumbnail_candidates

    source = tmp_path / "video.mp4"
    source.write_bytes(b"fake-video")
    monkeypatch.setattr(
        qa_module,
        "probe_media",
        lambda _path: types.SimpleNamespace(duration_sec=4.0),
    )
    frame = _np.zeros((36, 64, 3), dtype=_np.uint8)
    frame[:, :, 0] = _np.linspace(0, 255, 64, dtype=_np.uint8)
    frame[:, :, 1] = 100
    frame[:, :, 2] = 180

    class OpenCapture:
        instances: list[OpenCapture] = []

        def __init__(self, path: str) -> None:
            self.path = path
            self.released = False
            self.sets: list[tuple[int, float]] = []
            OpenCapture.instances.append(self)

        def isOpened(self) -> bool:
            return True

        def get(self, _prop: int) -> float:
            return 30.0

        def set(self, prop: int, value: float) -> bool:
            self.sets.append((prop, value))
            return True

        def read(self):
            return True, frame.copy()

        def release(self) -> None:
            self.released = True

    import sys as _sys

    fake_cv2 = types.SimpleNamespace(
        VideoCapture=OpenCapture,
        CAP_PROP_FPS=1,
        CAP_PROP_POS_FRAMES=2,
        CAP_PROP_POS_MSEC=3,
        COLOR_BGR2RGB=4,
        cvtColor=lambda image, _code: image,
    )
    monkeypatch.setitem(_sys.modules, "cv2", fake_cv2)

    def fail_ffmpeg(*_args, **_kwargs):
        raise AssertionError("FFmpeg frame grab must not run with OpenCV")

    monkeypatch.setattr(qa_module, "_grab_frame_png", fail_ffmpeg)
    fast_result = extract_thumbnail_candidates(
        source,
        tmp_path / "fast-out",
        count=2,
    )
    assert fast_result["ok"] is True, fast_result
    assert fast_result["thumbnails"]
    assert len(OpenCapture.instances) == 1
    assert OpenCapture.instances[0].released is True
    assert OpenCapture.instances[0].sets

    class ClosedCapture:
        instances: list[ClosedCapture] = []

        def __init__(self, path: str) -> None:
            self.path = path
            self.released = False
            ClosedCapture.instances.append(self)

        def isOpened(self) -> bool:
            return False

        def release(self) -> None:
            self.released = True

    fake_closed_cv2 = types.SimpleNamespace(
        VideoCapture=ClosedCapture,
        CAP_PROP_FPS=1,
        CAP_PROP_POS_FRAMES=2,
        CAP_PROP_POS_MSEC=3,
        COLOR_BGR2RGB=4,
        cvtColor=lambda image, _code: image,
    )
    monkeypatch.setitem(_sys.modules, "cv2", fake_closed_cv2)
    fallback_calls: list[float] = []

    def fake_grab(_source, at_sec, dest_png, **_kwargs):
        fallback_calls.append(float(at_sec))
        Image.fromarray(frame).save(dest_png)
        return True

    monkeypatch.setattr(qa_module, "_grab_frame_png", fake_grab)
    fallback_result = extract_thumbnail_candidates(
        source,
        tmp_path / "fallback-out",
        count=2,
    )
    assert fallback_result["ok"] is True, fallback_result
    assert fallback_result["thumbnails"]
    assert len(ClosedCapture.instances) == 1
    assert ClosedCapture.instances[0].released is True
    assert len(fallback_calls) == 4


def test_validator_suppresses_unplanned_v2_overlay_at_zero_for_full_broll(
    tmp_path: Path,
) -> None:
    raw_overlay = tmp_path / "b_roll_source.mp4"
    raw_overlay.write_bytes(b"raw overlay")

    def _run_case(
        name: str,
        *,
        job_update: dict[str, object] | None = None,
        recipe_payload: dict[str, object] | None = None,
        manifest_meta: dict[str, object] | None = None,
    ) -> dict[str, object]:
        kdenlive, job_path, _base = _sync_project(
            tmp_path / name,
            video_seconds=10.0,
            v2_overlay=raw_overlay,
        )
        job_payload = json.loads(job_path.read_text(encoding="utf-8"))
        if manifest_meta is not None:
            manifest_path = job_path.parent / "manifests" / "broll.json"
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "stage": "broll",
                        "base_video": job_payload["base_video"],
                        "assets": [],
                        "created_at_utc": "2026-12-20T00:00:00Z",
                        "meta": manifest_meta,
                    }
                ),
                encoding="utf-8",
            )
            job_payload.setdefault("manifests", {})["broll"] = str(
                manifest_path
            )
        if job_update:
            job_payload.update(job_update)
        job_path.write_text(
            json.dumps(job_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        if recipe_payload is not None:
            (job_path.parent / "recipe.json").write_text(
                json.dumps(recipe_payload) + "\n",
                encoding="utf-8",
            )
        return validate_final_project(
            kdenlive,
            job_path,
            write_reports=False,
        )

    coverage = _run_case(
        "coverage_full",
        job_update={"coverage_mode": "full"},
    )
    assert coverage["ok"] is True, coverage["errors"]
    assert coverage["timeline_sync"]["unplanned_v2_overlay_at_zero"] is False
    assert "unplanned_v2_overlay_at_zero" not in coverage["warnings"]

    allow_zero = _run_case(
        "allow_zero",
        job_update={"allow_v2_at_zero": True},
    )
    assert allow_zero["ok"] is True, allow_zero["errors"]
    assert allow_zero["timeline_sync"]["unplanned_v2_overlay_at_zero"] is False
    assert "unplanned_v2_overlay_at_zero" not in allow_zero["warnings"]

    recipe = _run_case(
        "recipe_full",
        recipe_payload={"coverage_mode": "full"},
    )
    assert recipe["ok"] is True, recipe["errors"]
    assert recipe["timeline_sync"]["unplanned_v2_overlay_at_zero"] is False
    assert "unplanned_v2_overlay_at_zero" not in recipe["warnings"]

    manifest = _run_case(
        "manifest_full",
        manifest_meta={"coverage_mode": "full"},
    )
    assert manifest["ok"] is True, manifest["errors"]
    assert manifest["timeline_sync"]["unplanned_v2_overlay_at_zero"] is False
    assert "unplanned_v2_overlay_at_zero" not in manifest["warnings"]
