from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from vf_core.kdenlive import (
    build_slot_ken_burns_keyframes,
    validate_no_black_bars_and_motion,
)


def _xml(rect: str, *extra_rects: str) -> ET.Element:
    all_rects = ";".join((rect, *extra_rects))
    return ET.fromstring(
        f"""
        <mlt>
          <profile width="1080" height="1920"/>
          <tractor id="tractor1">
            <property name="kdenlive:track_name">V2 B-Roll</property>
            <track producer="playlist0" hide="audio"/>
          </tractor>
          <playlist id="playlist0">
            <entry producer="chain0" in="00:00:00.000" out="00:00:02.000">
              <filter id="filter0">
                <property name="mlt_service">qtblend</property>
                <property name="rect">{all_rects}</property>
              </filter>
            </entry>
          </playlist>
        </mlt>
        """
    )


def test_validate_no_black_bars_flags_uncovered_full_canvas_keyframe() -> None:
    root = _xml(
        "00:00:00.000=0 0 3413 1920 1.000000",
        "00:00:01.000=100 0 3413 1920 1.000000",
    )
    issues = validate_no_black_bars_and_motion(root)
    assert issues
    assert "qtblend_black_bars" in issues[0]

    valid = _xml(
        "00:00:00.000=0 0 3413 1920 1.000000",
        "00:00:01.000=-100 -20 3413 1960 1.000000",
    )
    assert validate_no_black_bars_and_motion(valid) == []


def test_validate_no_black_bars_skips_partial_split_slot() -> None:
    root = _xml("00:00:00.000=0 960 1080 960 1.000000")
    assert validate_no_black_bars_and_motion(root) == []


def test_build_slot_ken_burns_keyframes_cover_and_preserve_origin() -> None:
    keyframes = build_slot_ken_burns_keyframes(
        "zoom_in",
        slot_x=0,
        slot_y=960,
        slot_w=1080,
        slot_h=960,
        duration_frames=90,
        fps=30,
    )
    assert len(keyframes) == 2
    for item in keyframes:
        x = int(item["x"])
        y = int(item["y"])
        w = int(item["width"])
        h = int(item["height"])
        assert y >= 960
        assert x <= 0
        assert x + w >= 1080
        assert y + h >= 1920
    with pytest.raises(ValueError, match="unknown_ken_burns_motion"):
        build_slot_ken_burns_keyframes(
            "spin",
            slot_x=0,
            slot_y=0,
            slot_w=100,
            slot_h=100,
            duration_frames=10,
            fps=30,
        )
