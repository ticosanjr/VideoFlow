from __future__ import annotations

from typing import Any

import pytest

from vf_mograph.camera_fx import build_camera_fx_keyframes

_ALL_CAMERA_FX_STYLES: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "punch_in",
    "punch_out",
    "drop_in",
    "drop_out",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out",
    "snap_zoom_in",
    "snap_zoom_out",
    "jump_punch_in",
    "drift_pan",
    "micro_drift",
    "pan_left",
    "pan_right",
)


def _normalized_rect_sequence(
    keyframes: list[dict[str, Any]],
    *,
    width: int,
    height: int,
) -> tuple[tuple[float, float, float, float], ...]:
    return tuple(
        (
            round(float(item["x"]) / float(width), 5),
            round(float(item["y"]) / float(height), 5),
            round(float(item["width"]) / float(width), 5),
            round(float(item["height"]) / float(height), 5),
        )
        for item in keyframes
    )


def test_fifteen_camera_fx_styles_have_distinct_curves_and_identity_edges() -> None:
    width = 1920
    height = 1080
    signatures: dict[str, tuple[tuple[float, float, float, float], ...]] = {}
    for style in _ALL_CAMERA_FX_STYLES:
        keyframes = build_camera_fx_keyframes(
            style,  # type: ignore[arg-type]
            duration_frames=90,
            width=width,
            height=height,
            fps=30,
        )
        assert len(keyframes) >= 3
        first = keyframes[0]
        last = keyframes[-1]
        for edge in (first, last):
            assert (
                int(edge["x"]),
                int(edge["y"]),
                int(edge["width"]),
                int(edge["height"]),
                float(edge["rotation"]),
            ) == (0, 0, width, height, 0.0)
        signatures[style] = _normalized_rect_sequence(
            keyframes,
            width=width,
            height=height,
        )
    assert len(set(signatures.values())) == len(_ALL_CAMERA_FX_STYLES), {
        left: [
            right
            for right in _ALL_CAMERA_FX_STYLES
            if right != left and signatures[right] == signatures[left]
        ]
        for left in _ALL_CAMERA_FX_STYLES
    }


@pytest.mark.parametrize(
    "style",
    [
        "zoom_in",
        "zoom_out",
        "punch_in",
        "punch_out",
        "drop_in",
        "drop_out",
        "drop_in_slow_zoom_out",
        "slow_zoom_in_drop_out",
        "snap_zoom_in",
        "snap_zoom_out",
        "jump_punch_in",
    ],
)
def test_camera_fx_styles_start_and_end_at_identity(style: str) -> None:
    keyframes = build_camera_fx_keyframes(
        style,  # type: ignore[arg-type]
        duration_frames=60,
        width=1280,
        height=720,
        fps=30,
    )
    for edge in (keyframes[0], keyframes[-1]):
        assert int(edge["width"]) == 1280
        assert int(edge["height"]) == 720
        assert int(edge["x"]) == 0
        assert int(edge["y"]) == 0
        assert float(edge["rotation"]) == 0.0
