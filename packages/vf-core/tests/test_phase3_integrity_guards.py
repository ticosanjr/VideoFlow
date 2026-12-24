from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from vf_core.envelope import _apply_v1_camera_fx
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveProjectSpec,
    KdenliveTrackSpec,
    clear_kdenlive_hash_cache,
    compile_kdenlive_project,
)
from vf_core.results_audit import audit_kdenlive_xml, audit_results


def _prop(name: str, value: object) -> str:
    return f'<property name="{name}">{value}</property>'


def _main_chain_xml(
    *,
    chain_id: str,
    resource: str,
    duration: str,
    file_size: int,
    folder_id: str = "",
    video_index: int = 0,
    clip_type: int = 0,
    tracks_extra: str = "",
    sequence_tracks: str = "",
    maxduration: int = 300,
) -> str:
    folder = (
        _prop("kdenlive:folderid", folder_id) if folder_id else ""
    )
    return f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="{chain_id}">
    {_prop("resource", resource)}
    {_prop("kdenlive:clip_type", clip_type)}
    {_prop("video_index", video_index)}
    {_prop("kdenlive:duration", duration)}
    {_prop("kdenlive:file_size", file_size)}
    {folder}
  </chain>
  <playlist id="main_bin">
    <entry producer="{chain_id}" in="00:00:00.000" out="00:00:04.000"/>
  </playlist>
  {tracks_extra}
  <tractor id="sequence_main">
    {_prop("kdenlive:producer_type", 17)}
    {_prop("kdenlive:maxduration", maxduration)}
    {sequence_tracks}
  </tractor>
</mlt>"""


def _write_xml(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def _minimal_project_spec(
    tmp_path: Path,
    *,
    duplicate_motion: bool = False,
) -> tuple[KdenliveProjectSpec, Path, Path]:
    profile = KdenliveProfile(
        width=1280, height=720, fps_num=30, fps_den=1
    )
    motion_a = tmp_path / "motion_a.webm"
    motion_b = tmp_path / "motion_b.webm"
    payload = b"identical-mograph-bytes" * 128
    motion_a.write_bytes(payload)
    if duplicate_motion:
        motion_b.write_bytes(payload)
    else:
        motion_b.write_bytes(payload + b"different")
    audio = tmp_path / "source.wav"
    audio.write_bytes(b"audio-bytes" * 64)
    assets = [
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
    ]
    tracks = [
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
    ]
    return KdenliveProjectSpec(
        profile=profile,
        assets=assets,
        tracks=tracks,
    ), motion_a, motion_b


def test_compile_kdenlive_dedupes_main_bin_by_file_hash_and_media_kind(
    tmp_path: Path,
) -> None:
    spec, _motion_a, _motion_b = _minimal_project_spec(
        tmp_path, duplicate_motion=True
    )
    project = compile_kdenlive_project(
        spec, tmp_path / "dedup.kdenlive"
    )
    root = ET.parse(project).getroot()
    main_bin = root.find("playlist[@id='main_bin']")
    assert main_bin is not None
    producers = {
        str(element.get("id") or ""): element
        for element in root
        if element.get("id")
    }
    hashes: list[str] = []
    for entry in main_bin.findall("entry"):
        producer = producers.get(str(entry.get("producer") or ""))
        if producer is None or producer.tag != "chain":
            continue
        hash_prop = producer.find(
            "property[@name='kdenlive:file_hash']"
        )
        if hash_prop is not None and hash_prop.text:
            hashes.append(hash_prop.text)
    assert len(hashes) == len(set(hashes))
    main_bin_ids = {
        str(entry.get("producer") or "")
        for entry in main_bin.findall("entry")
    }
    motion_hash = [
        producers[producer_id].findtext(
            "property[@name='kdenlive:file_hash']"
        )
        for producer_id in main_bin_ids
        if producer_id in producers
        and producers[producer_id].tag == "chain"
        and str(
            producers[producer_id].findtext(
                "property[@name='resource']"
            )
            or ""
        ).endswith("motion_a.webm")
    ]
    assert len(motion_hash) == 1
    playlists = {
        str(playlist.get("id") or ""): playlist
        for playlist in root.findall("playlist")
    }
    motion_tractor = next(
        tractor
        for tractor in root.findall("tractor")
        if tractor.findtext("property[@name='kdenlive:track_name']")
        == "V3 Motion"
    )
    motion_playlist_id = str(
        motion_tractor.find("track").get("producer") or ""
    )
    motion_entries = playlists[motion_playlist_id].findall("entry")
    assert len(motion_entries) == 2
    assert len({entry.get("producer") for entry in motion_entries}) == 1
    findings = audit_kdenlive_xml(project)
    assert "duplicate_bin_file_hash" not in {
        item["code"] for item in findings
    }


def test_compile_kdenlive_asset_metadata_cache_and_parallel_prefetch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.kdenlive as kdenlive_module

    spec, _motion_a, _motion_b = _minimal_project_spec(
        tmp_path, duplicate_motion=True
    )
    clear_kdenlive_hash_cache()
    calls: list[Path] = []
    probe_calls: list[Path] = []
    real_hash = kdenlive_module.compute_kdenlive_file_hash
    real_probe = kdenlive_module.probe_media

    def counting_hash(path: Path) -> str:
        calls.append(Path(path))
        return real_hash(path)

    def counting_probe(path: Path) -> object:
        probe_calls.append(Path(path))
        return real_probe(path)

    monkeypatch.setattr(
        kdenlive_module, "compute_kdenlive_file_hash", counting_hash
    )
    monkeypatch.setattr(
        kdenlive_module, "probe_media", counting_probe
    )
    output = tmp_path / "cached.kdenlive"
    compile_kdenlive_project(spec, output)
    first_calls = len(calls)
    first_probe_calls = len(probe_calls)
    assert first_calls == 3
    assert first_probe_calls == 3
    assert len(
        {str(path.resolve()) for path in calls}
    ) == 3
    compile_kdenlive_project(spec, output)
    assert len(calls) == first_calls
    assert len(probe_calls) == first_probe_calls


def test_apply_v1_camera_fx_never_attaches_to_clips_le_050s() -> None:
    profile = KdenliveProfile(
        width=1280, height=720, fps_num=60, fps_den=1
    )

    def clip(start: int, duration: int) -> KdenliveClipItem:
        return KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=start,
            source_in_frame=start,
            duration_frames=duration,
            av_group_key="cut",
        )

    # 27f=0.450s, 18f=0.300s, 30f=0.500s, 60f=1.000s
    track = KdenliveTrackSpec(
        name="V1 Principal",
        kind="video",
        clips=[
            clip(0, 27),
            clip(27, 18),
            clip(45, 30),
            clip(75, 60),
        ],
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
    assert sum(item.duration_frames for item in result.clips) == 135
    transformed = [
        item for item in result.clips if item.transform_keyframes
    ]
    assert transformed
    assert all(
        item.duration_frames > 30 for item in transformed
    )
    for micro in result.clips:
        if micro.timeline_in_frame in {0, 27, 45}:
            assert micro.transform_keyframes == []
    last = transformed[-1]
    last_keyframe = last.transform_keyframes[-1]
    assert (
        last_keyframe.x,
        last_keyframe.y,
        last_keyframe.width,
        last_keyframe.height,
    ) == (0, 0, 1280, 720)


@pytest.mark.parametrize(
    ("frames", "should_flag"),
    [(27, True), (21, True), (30, True), (31, False)],
)
def test_audit_camera_fx_micro_sliver_threshold_050s(
    tmp_path: Path,
    frames: int,
    should_flag: bool,
) -> None:
    fps = 60
    def tc(frame: int) -> str:
        total_ms = int(round(frame * 1000.0 / fps))
        sec, ms = divmod(total_ms, 1000)
        return f"00:00:{sec:02d}.{ms:03d}"

    rect_value = (
        "00:00:00.000=0 0 1920 1080 1.000000;"
        "00:00:00.200=-40 -20 2000 1120 1.000000"
    )
    path = _write_xml(
        tmp_path / f"sliver_{frames}.kdenlive",
        f"""<mlt LC_NUMERIC="en-US">
  <profile frame_rate_num="60" frame_rate_den="1" width="1920" height="1080"/>
  <chain id="chain_v1">
    {_prop("resource", "/tmp/source.mp4")}
  </chain>
  <playlist id="main_bin">
    <entry producer="chain_v1" in="00:00:00.000" out="00:00:02.000"/>
  </playlist>
  <playlist id="pl_v1">
    <entry producer="chain_v1" in="00:00:00.000" out="{tc(frames - 1)}">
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
    )
    codes = {item["code"] for item in audit_kdenlive_xml(path)}
    assert ("camera_fx_micro_sliver" in codes) is should_flag


def test_audit_low_bitrate_classifies_motion_overlay_and_full_frame(
    tmp_path: Path,
) -> None:
    motion_ok = _write_xml(
        tmp_path / "motion_ok.kdenlive",
        _main_chain_xml(
            chain_id="chain_motion",
            resource="/tmp/mograph_12.webm",
            duration="00:00:04.550",
            file_size=63185,
            folder_id="13",
        ),
    )
    assert "suspicious_low_bitrate_asset" not in {
        item["code"] for item in audit_kdenlive_xml(motion_ok)
    }
    motion_bad = _write_xml(
        tmp_path / "motion_bad.kdenlive",
        _main_chain_xml(
            chain_id="chain_motion",
            resource="/tmp/mograph_bad.webm",
            duration="00:00:04.550",
            file_size=5000,
            folder_id="13",
        ),
    )
    bad_findings = [
        item
        for item in audit_kdenlive_xml(motion_bad)
        if item["code"] == "suspicious_low_bitrate_asset"
    ]
    assert len(bad_findings) == 1
    assert bad_findings[0]["mcp"] == "vf-mograph"
    assert bad_findings[0]["severity"] == "error"
    assert "2500 B/s" in bad_findings[0]["detail"]

    # V3 Motion track resource .webm without folderid still uses 2500 B/s.
    motion_track = _write_xml(
        tmp_path / "motion_track.kdenlive",
        _main_chain_xml(
            chain_id="chain_motion",
            resource="/tmp/overlay_premium.webm",
            duration="00:00:04.550",
            file_size=63185,
            tracks_extra=(
                '<playlist id="pl_motion">'
                '<entry producer="clone_motion" in="00:00:00.000" out="00:00:04.000"/>'
                "</playlist>"
                '<chain id="clone_motion">'
                f'{_prop("resource", "/tmp/overlay_premium.webm")}'
                "</chain>"
                '<tractor id="tractor_motion">'
                f'{_prop("kdenlive:track_name", "V3 Motion")}'
                '<track producer="pl_motion"/>'
                "</tractor>"
            ),
            sequence_tracks='<track producer="tractor_motion"/>',
            maxduration=136,
        ),
    )
    assert "suspicious_low_bitrate_asset" not in {
        item["code"] for item in audit_kdenlive_xml(motion_track)
    }

    broll_bad = _write_xml(
        tmp_path / "broll_bad.kdenlive",
        _main_chain_xml(
            chain_id="chain_broll",
            resource="/tmp/broll_01.mp4",
            duration="00:00:10.000",
            file_size=79000,
            folder_id="12",
        ),
    )
    broll_findings = [
        item
        for item in audit_kdenlive_xml(broll_bad)
        if item["code"] == "suspicious_low_bitrate_asset"
    ]
    assert len(broll_findings) == 1
    assert broll_findings[0]["mcp"] == "vf-broll"
    assert broll_findings[0]["severity"] == "error"
    assert "15000 B/s" in broll_findings[0]["detail"]


def test_validation_status_mismatch_pairs_same_subproject_report_only(
    tmp_path: Path,
) -> None:
    target = tmp_path / "showcase_out"
    root_report = target / "final_validation_report.json"
    root_report.parent.mkdir(parents=True, exist_ok=True)
    root_report.write_text(
        '{"ok": false, "errors": ["root failed"], "warnings": []}',
        encoding="utf-8",
    )
    subproject = target / "long_dark_full_broll"
    sub_summary = subproject / "run_summary.json"
    sub_summary.parent.mkdir(parents=True, exist_ok=True)
    sub_summary.write_text(
        '{"ok": true, "validation_ok": true, "validation_errors": [], "warnings": []}',
        encoding="utf-8",
    )
    sub_report = (
        subproject
        / "_dados"
        / "relatorios"
        / "final_validation_report.json"
    )
    sub_report.parent.mkdir(parents=True, exist_ok=True)
    sub_report.write_text(
        '{"ok": true, "errors": [], "warnings": []}',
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
        '{"ok": false, "errors": ["sub failed"], "warnings": []}',
        encoding="utf-8",
    )
    payload_bad = audit_results(target, write_markdown=False)
    mismatches_bad = [
        item
        for item in payload_bad["inconsistencies_and_frictions"]
        if item["category"] == "validation_status_mismatch"
    ]
    assert len(mismatches_bad) == 1
    refs = mismatches_bad[0]["references"]
    assert "long_dark_full_broll/run_summary.json:validation_ok=True" in refs
    assert (
        "long_dark_full_broll/_dados/relatorios/final_validation_report.json:ok=False"
        in refs
    )
