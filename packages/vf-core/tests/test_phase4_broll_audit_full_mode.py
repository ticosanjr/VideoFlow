"""Phase 4 full-cover B-roll repeated-resource audit thresholds."""

from __future__ import annotations

import json
from pathlib import Path

from vf_core.results_audit import audit_kdenlive_xml


def _props(**values: object) -> str:
    return "".join(
        f'<property name="{key}">{value}</property>'
        for key, value in values.items()
    )


def _xml(
    *,
    duration_sec: float,
    clip_secs: float,
    sequence: list[str],
    hashes: dict[str, str] | None = None,
) -> str:
    hashes = hashes or {}
    producers = "".join(
        f'<chain id="{name}">'
        f'<property name="resource">/tmp/assets/broll/{name}.mp4</property>'
        f'<property name="kdenlive:file_hash">{hashes.get(name, name)}</property>'
        f"</chain>"
        for name in sorted(set(sequence))
    )
    out_time = f"00:00:{clip_secs:06.3f}"
    entries = "".join(
        f'<entry producer="{name}" in="00:00:00.000" out="{out_time}"/>'
        for name in sequence
    )
    chain_names = sorted(set(sequence))
    main_entries = "".join(
        f'<entry producer="{name}" in="00:00:00.000" out="{out_time}"/>'
        for name in chain_names
    )
    maxduration = int(round(duration_sec * 30))
    return f"""<mlt LC_NUMERIC="en_US.UTF-8">
  <profile frame_rate_num="30" frame_rate_den="1" width="1920" height="1080"/>
  {producers}
  <playlist id="main_bin">{main_entries}</playlist>
  <playlist id="pl_v2">{entries}</playlist>
  <tractor id="tractor_v2">
    <property name="kdenlive:track_name">V2 B-Roll</property>
    <track producer="pl_v2"/>
  </tractor>
  <tractor id="sequence_main">
    <property name="kdenlive:producer_type">17</property>
    <property name="kdenlive:maxduration">{maxduration}</property>
    <track producer="tractor_v2"/>
  </tractor>
</mlt>
"""


def _codes(path: Path) -> set[str]:
    return {str(item["code"]) for item in audit_kdenlive_xml(path)}


def test_full_broll_balanced_repeats_are_allowed(tmp_path: Path) -> None:
    path = tmp_path / "08_longo_dark_100_broll_16x9.kdenlive"
    path.write_text(
        _xml(
            duration_sec=180.0,
            clip_secs=30.0,
            sequence=["chain_a", "chain_b", "chain_c", "chain_a", "chain_b", "chain_c"],
        ),
        encoding="utf-8",
    )
    assert "v2_broll_repeated_resource" not in _codes(path)


def test_full_broll_consecutive_repeat_is_flagged(tmp_path: Path) -> None:
    path = tmp_path / "full_broll_consecutive.kdenlive"
    path.write_text(
        _xml(
            duration_sec=120.0,
            clip_secs=30.0,
            sequence=["chain_a", "chain_a", "chain_b", "chain_c"],
        ),
        encoding="utf-8",
    )
    assert "v2_broll_repeated_resource" in _codes(path)


def test_full_broll_imbalanced_usage_is_flagged(tmp_path: Path) -> None:
    path = tmp_path / "full_broll_imbalanced.kdenlive"
    path.write_text(
        _xml(
            duration_sec=270.0,
            clip_secs=30.0,
            sequence=[
                "chain_a",
                "chain_b",
                "chain_a",
                "chain_c",
                "chain_a",
                "chain_b",
                "chain_a",
                "chain_c",
                "chain_a",
            ],
        ),
        encoding="utf-8",
    )
    codes = _codes(path)
    assert "v2_broll_repeated_resource" in codes


def test_standard_long_video_keeps_strict_repeat_rule(tmp_path: Path) -> None:
    path = tmp_path / "long_broll_standard.kdenlive"
    path.write_text(
        _xml(
            duration_sec=180.0,
            clip_secs=4.0,
            sequence=["chain_a", "chain_b", "chain_a"],
        ),
        encoding="utf-8",
    )
    assert "v2_broll_repeated_resource" in _codes(path)


def test_full_broll_mode_declared_in_project_metadata(tmp_path: Path) -> None:
    project = tmp_path / "project_long"
    project.mkdir()
    kdenlive = project / "long_repeat.kdenlive"
    kdenlive.write_text(
        _xml(
            duration_sec=180.0,
            clip_secs=4.0,
            sequence=["chain_a", "chain_b", "chain_a"],
        ),
        encoding="utf-8",
    )
    assert "v2_broll_repeated_resource" in _codes(kdenlive)
    (project / "job_state.json").write_text(
        json.dumps({"coverage_mode": "full"}),
        encoding="utf-8",
    )
    assert "v2_broll_repeated_resource" not in _codes(kdenlive)
