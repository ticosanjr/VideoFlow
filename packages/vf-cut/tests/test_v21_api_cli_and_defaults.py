from __future__ import annotations

import importlib.util
import inspect
import json
import subprocess
import sys
from pathlib import Path

import pytest

from vf_cut import mcp_server, media, models, planner

ROOT = Path(__file__).resolve().parents[1]
_ALIGN_AVAILABLE = (
    importlib.util.find_spec("torch") is not None
    and importlib.util.find_spec("transformers") is not None
)




def test_public_mcp_analyze_exposes_clip_parameters() -> None:
    parameters = mcp_server.cut_analyze.parameters

    assert parameters["properties"]["min_silence_ms"]["default"] == 220
    assert parameters["properties"]["silence_threshold_db"]["default"] is None
    assert "valley_split_ms" not in parameters["properties"]


def test_cut_transcript_uses_seconds_not_samples(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (work / "transcript.json").write_text(
        json.dumps(
            {
                "clips": [
                    {
                        "clip_id": 7,
                        "kind": "speech",
                        "text": "texto",
                        "start_sample": 48000,
                        "end_sample": 96000,
                        "words": [],
                        "flags": [],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    payload = mcp_server._transcript_impl(str(work), 0, 40)
    clip = payload["clips"][0]

    assert payload["time_unit"] == "seconds"
    assert payload["sample_rate"] == 48000
    assert clip["start_sec"] == 1.0
    assert clip["end_sec"] == 2.0
    assert "s" not in clip
    assert "e" not in clip


def test_default_output_names_use_video_stem_and_do_not_collide() -> None:
    first = mcp_server._resolve_output_name(
        "preview", None, "", "ep01"
    )
    second = mcp_server._resolve_output_name(
        "preview", None, "", "ep02"
    )

    assert first == "ep01_preview.mp4"
    assert second == "ep02_preview.mp4"
    assert first != second
    assert mcp_server._resolve_output_name(
        "final", None, "", "ep01"
    ) == "ep01_final.mp4"
    assert mcp_server._resolve_output_name(
        "kdenlive", None, "", "ep01"
    ) == "ep01_kdenlive.kdenlive"


def test_output_names_and_prefix_keep_priority() -> None:
    assert mcp_server._resolve_output_name(
        "preview", None, "v2_", "ep01"
    ) == "v2_preview.mp4"
    assert mcp_server._resolve_output_name(
        "preview",
        {"preview": "custom.mp4"},
        "v2_",
        "ep01",
    ) == "v2_custom.mp4"


def test_defaults_disable_preview_normalization_and_cap_true_peak() -> None:
    export_params = inspect.signature(mcp_server._export_impl).parameters
    loudness_params = inspect.signature(
        media.normalize_loudness_2pass
    ).parameters

    assert export_params["normalize_preview_audio"].default is False
    assert loudness_params["true_peak"].default == -2.0


def test_review_script_has_summary_and_audit_lists_top_gaps(
    make_cut_plan,
    tmp_path: Path,
) -> None:
    plan = make_cut_plan(
        total_frames=2000,
        kept_ranges=((0, 100), (1500, 1600)),
    )
    clips = [
        models.AtomicClip(
            clip_id=index,
            text=f"trecho {index}",
            start_sample=segment.source_in_frame * 800,
            end_sample=segment.source_out_frame * 800,
        )
        for index, segment in enumerate(plan.segments, start=1)
    ]
    planner._write_clip_review_artifacts(tmp_path, plan, clips)
    review = (tmp_path / "review_script.md").read_text(encoding="utf-8")
    assert "## Sumário" in review
    assert "edited_duration:" in review
    assert "segment_count:" in review
    assert "risky_cuts:" in review

    audit = planner._render_audit(
        planner.PlanBuild(plan=plan, decisions=[])
    )
    assert "## Maiores Gaps Removidos (> 10 s)" in audit
    assert "23.333" in audit


@pytest.mark.skipif(
    not _ALIGN_AVAILABLE,
    reason="optional align extra (torch/transformers) is not installed",
)
def test_cli_health_returns_json_with_code_mtime() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "vf_cut.cli", "health"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["package_version"] == "5.5.0"
    assert payload["code_mtime"]


def test_unsupported_export_targets_are_rejected(tmp_path: Path) -> None:
    for target in ("recut", "resolve", "premiere", "bogus"):
        payload = mcp_server._export_impl(
            str(tmp_path / "work"),
            str(tmp_path / "out"),
            [target],  # type: ignore[list-item]
        )
        assert payload["ok"] is False
        assert payload["error_code"] == "unsupported_export_target"
        assert payload["unsupported_targets"] == [target]
        assert payload["supported_targets"] == [
            "kdenlive",
            "preview",
            "final",
        ]


def test_no_dead_recut_or_render_references() -> None:
    import importlib.util

    assert importlib.util.find_spec("vf_cut.recut") is None
    assert importlib.util.find_spec("vf_cut.render") is None
    for path in sorted((ROOT / "src").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for token in (
            "vf_cut.recut",
            "vf_cut.render",
            "render_mp4",
            "write_resolve",
            "write_premiere",
        ):
            assert token not in text, (path, token)


def test_version_is_5_0_0() -> None:
    import vf_cut

    assert vf_cut.__version__ == "5.5.0"
