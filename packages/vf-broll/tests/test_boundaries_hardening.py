from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastmcp import Client
from pydantic import ValidationError
from vf_core.contracts import EditedTranscript

from vf_broll import cli, mcp_server, slot_selector
from vf_broll.models import (
    BrollCandidate,
    BrollPlacement,
    BrollSlotSuggestion,
)
from vf_broll.motion import build_ken_burns_keyframes
from vf_broll.slot_selector import suggest_broll_slots


def _transcript(duration: float = 30.0) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[],
    )


def test_suggest_slots_full_cover_zero_max_duration_fails_fast() -> None:
    with pytest.raises(ValueError, match="invalid_slot_duration_bounds"):
        suggest_broll_slots(
            _transcript(),
            coverage_mode="full_cover",
            min_slot_duration_sec=0.0,
            max_slot_duration_sec=0.0,
        )


def test_suggest_slots_rejects_nonfinite_and_negative_inputs() -> None:
    transcript = _transcript()
    cases = (
        ({"min_gap_sec": float("nan")}, "invalid_min_gap"),
        ({"min_gap_sec": float("inf")}, "invalid_min_gap"),
        ({"slot_duration_sec": float("inf")}, "invalid_slot_duration"),
        ({"slot_duration_sec": 0.0}, "invalid_slot_duration"),
        ({"skip_initial_sec": -1.0}, "invalid_skip_initial"),
        ({"skip_initial_sec": float("nan")}, "invalid_skip_initial"),
        ({"density_sec": float("nan")}, "invalid_density"),
        ({"density_sec": 0.0}, "invalid_density"),
        ({"pre_roll_sec": float("nan")}, "invalid_pre_roll"),
        ({"pre_roll_sec": float("inf")}, "invalid_pre_roll"),
        ({"min_slot_duration_sec": float("nan")}, "invalid_slot_duration_bounds"),
        ({"max_slot_duration_sec": float("inf")}, "invalid_slot_duration_bounds"),
        (
            {"min_slot_duration_sec": 6.0, "max_slot_duration_sec": 2.0},
            "invalid_slot_duration_bounds",
        ),
        (
            {"min_slot_duration_sec": 0.0, "max_slot_duration_sec": 0.0},
            "invalid_slot_duration_bounds",
        ),
    )
    for kwargs, code in cases:
        with pytest.raises(ValueError, match=code):
            suggest_broll_slots(transcript, **kwargs)


def test_suggest_slots_rejects_unknown_coverage_mode() -> None:
    with pytest.raises(ValueError, match="invalid_coverage_mode"):
        suggest_broll_slots(_transcript(), coverage_mode="turbo")
    slots = suggest_broll_slots(
        _transcript(30.0),
        coverage_mode="full_coverage",
        min_slot_duration_sec=4.0,
        max_slot_duration_sec=8.0,
    )
    assert slots


def test_models_reject_nan_and_infinity() -> None:
    with pytest.raises(ValidationError):
        BrollCandidate(
            candidate_id="nan-score",
            kind="image",
            provider="local",
            relevance_score=float("nan"),
        )
    with pytest.raises(ValidationError):
        BrollCandidate(
            candidate_id="inf-score",
            kind="image",
            provider="local",
            relevance_score=float("inf"),
        )
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="nan-zoom",
            local_path="/tmp/a.png",
            start_sec=0.0,
            end_sec=1.0,
            zoom_factor=float("nan"),
        )
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="nan-pip",
            local_path="/tmp/a.png",
            start_sec=0.0,
            end_sec=1.0,
            pip_face_box=[0.1, float("nan"), 0.2, 0.3],
        )
    with pytest.raises(ValidationError):
        BrollSlotSuggestion(
            start_sec=0.0,
            end_sec=1.0,
            suggested_queries=["cidade carro"],
            score=float("inf"),
        )


def test_placement_whitespace_anchor_phrase_does_not_bypass_bounds() -> None:
    with pytest.raises(ValidationError, match="placement_invalid_bounds"):
        BrollPlacement(
            asset_id="x",
            local_path="/tmp/a.png",
            anchor_phrase="   ",
            start_sec=0.0,
            end_sec=0.0,
        )
    valid = BrollPlacement(
        asset_id="x",
        local_path="/tmp/a.png",
        anchor_phrase="   ",
        start_sec=0.0,
        end_sec=1.0,
    )
    assert valid.end_sec == 1.0


def test_ken_burns_rejects_nonfinite_zoom_and_nonpositive_fps() -> None:
    for bad_zoom in (float("nan"), float("inf"), float("-inf"), 0.95):
        with pytest.raises(ValueError, match="invalid_zoom_factor"):
            build_ken_burns_keyframes(
                "zoom_in",
                canvas_width=1920,
                canvas_height=1080,
                duration_frames=90,
                zoom_factor=bad_zoom,
            )
    for bad_fps in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="invalid_fps"):
            build_ken_burns_keyframes(
                "zoom_in",
                canvas_width=1920,
                canvas_height=1080,
                duration_frames=90,
                fps=bad_fps,
            )


def test_mcp_tools_reject_out_of_range_and_invalid_fit_mode(
    tmp_path: Path,
) -> None:
    output = str(tmp_path / "out")
    search_cases = (
        {"min_score": 1.5},
        {"min_score": -0.1},
        {"min_score": float("nan")},
        {"cooldown_window": -2},
        {"limit": -1},
    )
    for overrides in search_cases:
        payload = mcp_server.broll_search_impl(
            "cidade",
            output,
            source_mode="online_only",
            providers=["local"],
            **overrides,
        )
        assert payload["ok"] is False
        assert payload["error_code"] == "validation_error"
        batch_payload = mcp_server.broll_search_batch_impl(
            ["cidade"],
            output,
            source_mode="online_only",
            providers=["local"],
            **overrides,
        )
        assert batch_payload["ok"] is False
        assert batch_payload["error_code"] == "validation_error"

    for overrides in (
        {"max_matches": 0},
        {"max_matches": -1},
        {"near_sec": -1.0},
        {"near_sec": float("nan")},
    ):
        payload = mcp_server.broll_locate_phrase_impl(
            str(tmp_path / "missing-job.json"),
            "cidade",
            **overrides,
        )
        assert payload["ok"] is False
        assert payload["error_code"] == "validation_error"

    apply_payload = mcp_server.broll_apply_impl(
        output_dir=output,
        items=[],
        default_fit_mode="stretch",
    )
    assert apply_payload["ok"] is False
    assert apply_payload["error_code"] == "validation_error"

    async def _call_invalid_fit_mode():
        async with Client(mcp_server.mcp) as client:
            return await client.call_tool(
                "broll_apply",
                {
                    "output_dir": output,
                    "items": [],
                    "default_fit_mode": "stretch",
                },
                raise_on_error=False,
            )

    result = asyncio.run(_call_invalid_fit_mode())
    assert result.is_error is True


def test_cli_rejects_invalid_coverage_mode_and_adds_search_batch_hint(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        cli.main(["suggest-slots", "--coverage-mode", "turbo"])
    assert exc_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err

    bad_queries = tmp_path / "queries.json"
    bad_queries.write_text("{not json", encoding="utf-8")
    exit_code = cli.main(
        [
            "search-batch",
            "--queries-file",
            str(bad_queries),
            "--output-dir",
            str(tmp_path / "out"),
        ]
    )
    assert exit_code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error_code"] == "validation_error"
    assert payload["fix_hint"]


def test_unique_query_variant_guards_nonfinite_start_index() -> None:
    for start in (float("nan"), float("inf"), float("-inf")):
        variant = slot_selector._unique_query_variant(
            "city car",
            used=set(),
            start_index=start,
        )
        assert variant == "city car scene 1"
