"""Testes da Fase 3 v0.3: exportação determinística FCPXML 1.9."""

from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from broll_factory.pipeline.export import (
    export_match_plan_fcpxml,
    path_to_file_uri,
    to_fcpxml_time,
)
from broll_factory.pipeline.matcher import (
    GapSlot,
    MatchedSlot,
    MatchPlan,
    SfxSuggestion,
)


def _slot(
    cue_index: int,
    start: float,
    end: float,
    file_path: str,
    duration: float,
) -> MatchedSlot:
    return MatchedSlot(
        cue_index=cue_index,
        start_sec=start,
        end_sec=end,
        query="cena",
        asset_id=100 + cue_index,
        file_path=file_path,
        duration_sec=duration,
        has_alpha=False,
        tags=["tipo:tweet"],
        score=0.9,
        base_similarity=0.9,
    )


def _sample_plan(video_a: str, video_b: str, sfx: str) -> MatchPlan:
    return MatchPlan(
        total_cues=3,
        matched_count=2,
        gap_count=1,
        coverage_ratio=2 / 3,
        matched=[
            _slot(1, 0.0, 3.0, video_a, duration=2.0),
            _slot(3, 4.0, 6.0, video_b, duration=5.0),
        ],
        gaps=[
            GapSlot(
                cue_index=2,
                start_sec=3.0,
                end_sec=4.0,
                query="cena sem B-roll",
                reason="no_match_above_threshold",
                best_similarity=0.1,
            )
        ],
        sfx_suggestions=[
            SfxSuggestion(
                cue_index=1,
                start_sec=0.0,
                trigger_reason="sfx:pop para tipo:tweet",
                asset_id=900,
                file_path=sfx,
                duration_sec=0.5,
                tags=["sfx:pop", "tipo:sfx"],
                score=1.0,
            ),
            SfxSuggestion(
                cue_index=3,
                start_sec=4.0,
                trigger_reason="sfx:pop para tipo:tweet",
                asset_id=900,
                file_path=sfx,
                duration_sec=0.5,
                tags=["sfx:pop", "tipo:sfx"],
                score=0.9,
            ),
        ],
    )


# -- conversão de tempo ----------------------------------------------------------


@pytest.mark.parametrize(
    ("seconds", "fps", "expected"),
    [
        (0.0, 30, "0s"),
        (1.5, 30, "45/30s"),
        (0.1, 30, "3/30s"),
        (2.0, 24, "48/24s"),
    ],
)
def test_to_fcpxml_time(seconds: float, fps: int, expected: str) -> None:
    assert to_fcpxml_time(seconds, fps) == expected


def test_to_fcpxml_time_validation() -> None:
    with pytest.raises(ValueError):
        to_fcpxml_time(-1.0)
    with pytest.raises(ValueError):
        to_fcpxml_time(1.0, fps=0)


def test_path_to_file_uri_spaces_and_unicode(tmp_path: Path) -> None:
    folder = tmp_path / "meu projeto ação"
    folder.mkdir()
    target = folder / "vídeo final.mp4"
    uri = path_to_file_uri(target)
    assert uri.startswith("file:///")
    assert "%20" in uri
    assert " " not in uri


# -- exportação ---------------------------------------------------------------------


def test_export_fcpxml_structure_and_timeline(tmp_path: Path) -> None:
    folder = tmp_path / "com espaços"
    folder.mkdir()
    video_a = str(folder / "a.mp4")
    video_b = str(tmp_path / "b.mp4")
    sfx = str(tmp_path / "pop.wav")
    plan = _sample_plan(video_a, video_b, sfx)
    output = tmp_path / "timeline.fcpxml"

    result = export_match_plan_fcpxml(plan, output, project_name="Meu Projeto", fps=30)
    assert result == output
    content = output.read_text(encoding="utf-8")
    assert content.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert "<!DOCTYPE fcpxml>" in content
    assert 'version="1.9"' in content

    root = ET.fromstring(content)
    assert root.tag == "fcpxml"
    assert root.attrib["version"] == "1.9"

    resources = root.find("resources")
    assert resources is not None
    assets = [el for el in resources.findall("asset")]
    # r1 é o format; assets: 2 vídeos + 1 SFX deduplicado.
    video_assets = [el for el in assets if el.attrib.get("hasVideo") == "1"]
    sfx_assets = [el for el in assets if el.attrib.get("hasAudio") == "1"]
    assert len(video_assets) == 2
    assert len(sfx_assets) == 1
    # FCPXML 1.9 estrito: src vive no <media-rep>, nunca no <asset>.
    for asset_el in assets:
        assert "src" not in asset_el.attrib
        media_rep = asset_el.find("media-rep")
        assert media_rep is not None
        assert media_rep.attrib["kind"] == "original-media"
        assert media_rep.attrib["src"].startswith("file:///")
    first_rep = video_assets[0].find("media-rep")
    assert first_rep is not None
    assert "%20" in first_rep.attrib["src"]
    assert video_assets[0].attrib["format"] == "r1"
    assert "format" not in sfx_assets[0].attrib
    assert sfx_assets[0].attrib["audioChannels"] == "2"
    assert sfx_assets[0].attrib["audioRate"] == "48000"

    sequence = root.find("./library/event/project/sequence")
    assert sequence is not None
    assert sequence.attrib["duration"] == "180/30s"
    spine = sequence.find("spine")
    assert spine is not None
    children = list(spine)
    tags = [child.tag for child in children]
    # clip A truncado (2s) + gap de preenchimento (1s) + gap com marker (1s) + clip B
    assert tags == ["asset-clip", "gap", "gap", "asset-clip"]
    assert children[0].attrib["offset"] == "0s"
    assert children[0].attrib["duration"] == "60/30s"
    assert children[1].attrib["duration"] == "30/30s"
    assert children[2].attrib["offset"] == "90/30s"
    assert children[2].attrib["duration"] == "30/30s"
    assert children[3].attrib["offset"] == "120/30s"
    assert children[3].attrib["duration"] == "60/30s"

    marker = children[2].find("marker")
    assert marker is not None
    assert marker.attrib["value"] == "GAP: cena sem B-roll"
    assert marker.attrib["duration"] == "1/30s"

    sfx_clips = [
        clip for clip in spine.iter("asset-clip") if clip.attrib.get("lane") == "-1"
    ]
    assert len(sfx_clips) == 2
    assert all(clip.attrib["role"] == "effects" for clip in sfx_clips)
    assert all(clip.attrib["ref"] == sfx_assets[0].attrib["id"] for clip in sfx_clips)


def test_export_fcpxml_orphan_sfx_attaches_to_initial_gap(tmp_path: Path) -> None:
    plan = MatchPlan(
        total_cues=2,
        matched_count=1,
        gap_count=0,
        coverage_ratio=0.5,
        matched=[_slot(1, 2.0, 5.0, str(tmp_path / "late.mp4"), duration=3.0)],
        sfx_suggestions=[
            SfxSuggestion(
                cue_index=99,
                start_sec=1.0,
                trigger_reason="sfx:pop para tipo:tweet",
                asset_id=900,
                file_path=str(tmp_path / "pop.wav"),
                duration_sec=0.5,
                tags=["sfx:pop", "tipo:sfx"],
                score=1.0,
            )
        ],
    )
    output = tmp_path / "orphan.fcpxml"
    export_match_plan_fcpxml(plan, output, fps=30)
    root = ET.fromstring(output.read_text(encoding="utf-8"))
    spine = root.find("./library/event/project/sequence/spine")
    assert spine is not None
    children = list(spine)
    assert children[0].tag == "gap"
    assert children[0].attrib["offset"] == "0s"
    assert children[0].attrib["duration"] == "60/30s"
    orphan_clip = children[0].find("asset-clip")
    assert orphan_clip is not None
    assert orphan_clip.attrib["lane"] == "-1"
    assert orphan_clip.attrib["role"] == "effects"
    assert orphan_clip.attrib["offset"] == "30/30s"
    main_clip = children[1]
    assert main_clip.tag == "asset-clip"
    assert list(main_clip) == []


def test_export_fcpxml_validation_errors(tmp_path: Path) -> None:
    plan = _sample_plan(str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4"), str(tmp_path / "p.wav"))
    with pytest.raises(ValueError):
        export_match_plan_fcpxml(plan, tmp_path / "x.fcpxml", fps=45)
    with pytest.raises(ValueError):
        export_match_plan_fcpxml(plan, tmp_path / "x.fcpxml", project_name="  ")
    empty = MatchPlan(
        total_cues=0, matched_count=0, gap_count=0, coverage_ratio=0.0
    )
    with pytest.raises(ValueError):
        export_match_plan_fcpxml(empty, tmp_path / "x.fcpxml")
