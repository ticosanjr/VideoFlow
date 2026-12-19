from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from vf_cut import asr, mcp_server, models, planner


def _words(text: str, start_sec: float = 0.0) -> list[models.Word]:
    words: list[models.Word] = []
    cursor = start_sec
    for index, token in enumerate(text.split()):
        words.append(
            models.Word(
                index=index,
                text=token,
                start_sample=models.seconds_to_samples(cursor),
                end_sample=models.seconds_to_samples(cursor + 0.18),
                probability=0.9,
            )
        )
        cursor += 0.2
    return words


def _clip(
    clip_id: int,
    start_sec: float,
    text: str,
    *,
    end_sec: float | None = None,
    flags: list[str] | None = None,
) -> models.AtomicClip:
    words = _words(text, start_sec)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start_sec),
        end_sample=models.seconds_to_samples(
            end_sec if end_sec is not None else start_sec + 2.5
        ),
        text=text,
        words=words,
        flags=flags or [],  # type: ignore[arg-type]
    )


def _media(duration_sec: float = 120.0) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=duration_sec,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=int(round(duration_sec * 30)),
        has_audio=True,
    )


def _write_work(
    root: Path,
    clips: list[models.AtomicClip],
    *,
    duration_sec: float = 120.0,
) -> Path:
    work = root / "work"
    work.mkdir(parents=True, exist_ok=True)
    media = _media(duration_sec)
    (work / "media.json").write_text(
        media.model_dump_json(indent=2),
        encoding="utf-8",
    )
    payload = {"clips": [clip.model_dump(mode="json") for clip in clips]}
    (work / "transcript.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    (work / "clips.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )
    np.save(
        work / "rms_10ms.npy",
        np.full(int(duration_sec * 100), -20.0, dtype=np.float64),
    )
    return work


@pytest.mark.parametrize(
    ("left_text", "right_text"),
    [
        ("Tudo bem, e numa", "E numa entrevista para o podcast"),
        ("Falamos dos horários, o", "O preço muda conforme a demanda"),
        ("Eu disse antes de publicar, antes", "de publicar o episódio"),
        ("Era isso esse aí...", "Esse é o ponto principal"),
        ("Se você automasse só isso", "Se você automatizasse só isso"),
    ],
)
def test_short_boundary_echo_catches_real_v32_cases(
    left_text: str,
    right_text: str,
) -> None:
    left = _clip(1, 0.0, left_text)
    right = _clip(2, 4.0, right_text)

    residuals, _warnings = planner._clip_gate(
        [left, right],
        {left.clip_id, right.clip_id},
        set(),
    )

    assert any(
        item.kind == "short_boundary_echo"
        and item.sentence_ids == [left.clip_id, right.clip_id]
        for item in residuals
    )


def test_destructive_drop_warning_blocks_until_confirmed(
    tmp_path: Path,
) -> None:
    unique = _clip(
        54,
        0.0,
        "vps da hostgator apoiadora desse video link na descricao "
        "com cupom de desconto",
    )
    kept = _clip(1, 30.0, "outro assunto diferente sem relação")
    work = _write_work(tmp_path, [unique, kept], duration_sec=60.0)
    mcp_server._transcript_impl(str(work), 0, 40)

    blocked = mcp_server._plan_impl(
        str(work),
        "balanced",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        False,
        discard_clip_ids=[54],
        require_full_read=False,
    )

    assert blocked["ok"] is True
    assert blocked["destructive_drop_warnings"]
    assert blocked["status"] == "needs_confirmation"

    export = mcp_server._export_impl(
        str(work),
        str(tmp_path / "exports"),
        ["preview"],
        dry_run=True,
    )
    assert export["ok"] is False
    assert export["error_code"] == "destructive_drop_unconfirmed"

    confirmed = mcp_server._plan_impl(
        str(work),
        "balanced",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        False,
        discard_clip_ids=[54],
        confirm_drop_clip_ids=[54],
        require_full_read=False,
    )

    assert confirmed["destructive_drop_warnings"] == []
    assert confirmed["confirm_drop_clip_ids"] == [54]
    assert confirmed["status"] == "ok"

    export_after = mcp_server._export_impl(
        str(work),
        str(tmp_path / "exports"),
        ["preview"],
        dry_run=True,
    )
    assert export_after["ok"] is True


def test_hallucination_and_filler_drops_do_not_warn() -> None:
    hallucination = _clip(
        70,
        0.0,
        "texto alucinado com muitas palavras completamente inventadas "
        "sem qualquer relação",
        flags=["HALLUCINATION"],
    )
    filler = _clip(
        71,
        4.0,
        "outro texto longo apenas com vícios de linguagem repetidos "
        "sem conteúdo real",
        flags=["FILLER"],
    )
    kept = _clip(1, 30.0, "conteúdo principal do episódio")
    plan = planner.build_plan(
        media=_media(),
        clips=[hallucination, filler, kept],
        rms_db_10ms=np.full(12000, -20.0),
        discard_clip_ids=[70, 71],
    )

    assert plan.destructive_drop_warnings == []


def test_broken_continuity_after_dropped_clips() -> None:
    previous = _clip(7, 0.0, "Essa parte termina bem.")
    first_drop = _clip(8, 3.0, "curto")
    second_drop = _clip(9, 5.0, "curto")
    current = _clip(10, 8.0, "essa evolução mostra o resultado")

    plan = planner.build_plan(
        media=_media(),
        clips=[previous, first_drop, second_drop, current],
        rms_db_10ms=np.full(12000, -20.0),
        discard_clip_ids=[8, 9],
    )

    assert plan.broken_continuity_warnings
    warning = plan.broken_continuity_warnings[0]
    assert warning.clip_id == 10
    assert warning.previous_kept_clip_id == 7
    assert warning.dropped_between_ids == [8, 9]
    assert warning.starts_with.startswith("essa")


def test_dry_run_skips_visual_gap_probe(
    tmp_path: Path,
    monkeypatch,
) -> None:
    clips = [
        _clip(0, 1.0, "primeiro trecho"),
        _clip(1, 80.0, "segundo trecho"),
    ]
    work = _write_work(tmp_path, clips, duration_sec=100.0)

    def _boom(*args: object, **kwargs: object) -> object:
        raise AssertionError("visual probe must not run during dry_run")

    monkeypatch.setattr(planner, "probe_gap_visual_motion", _boom)

    payload = mcp_server._plan_impl(
        str(work),
        "balanced",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        True,
        require_full_read=False,
    )

    assert payload["long_silent_gaps"]
    assert payload["long_silent_gaps"][0]["visual_kind"] == "unchecked"


def test_visual_gap_kind_is_written_to_review(
    tmp_path: Path,
    monkeypatch,
) -> None:
    clips = [
        _clip(0, 1.0, "primeiro trecho"),
        _clip(1, 80.0, "segundo trecho"),
    ]
    work = _write_work(tmp_path, clips, duration_sec=100.0)
    monkeypatch.setattr(
        planner,
        "probe_gap_visual_motion",
        lambda *args, **kwargs: (8.5, "active_visual_broll"),
    )

    payload = mcp_server._plan_impl(
        str(work),
        "balanced",
        "hard",
        120,
        True,
        None,
        None,
        None,
        None,
        True,
        False,
        False,
        require_full_read=False,
    )

    assert payload["long_silent_gaps"][0]["visual_kind"] == "active_visual_broll"
    assert payload["long_silent_gaps"][0]["visual_motion_score"] == 8.5
    review = (work / "review_script.md").read_text(encoding="utf-8")
    assert "visual=active_visual_broll" in review


def test_legacy_transcript_without_clips_fails_closed(
    tmp_path: Path,
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (work / "media.json").write_text(
        _media(10.0).model_dump_json(indent=2),
        encoding="utf-8",
    )
    (work / "transcript.json").write_text(
        json.dumps(
            {
                "sentences": [
                    {
                        "id": 0,
                        "text": "legado",
                        "start_sample": 0,
                        "end_sample": 48000,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    np.save(
        work / "rms_10ms.npy",
        np.full(1000, -20.0, dtype=np.float64),
    )

    with pytest.raises(
        planner.PlannerError,
        match="transcript.json v3.3 requires clips",
    ):
        planner.build_cut_plan(work)


def test_sample_only_analyze_does_not_write_transcript(
    make_mp4,
    tmp_path: Path,
    monkeypatch,
) -> None:
    video = make_mp4("sample_only.mp4", seconds=2.0, size="320x180")
    work = tmp_path / "work"
    clip = _clip(0, 0.2, "Sam Altman e Anthropic", end_sec=1.8)
    captured: dict[str, object] = {}

    monkeypatch.setattr(
        mcp_server,
        "detect_atomic_clips",
        lambda *args, **kwargs: [clip],
    )
    monkeypatch.setattr(
        mcp_server,
        "sample_clips_for_glossary",
        lambda clips, audio, **kwargs: {
            "ok": True,
            "sample_only": True,
            "clip_count": len(clips),
            "sample_sec": 1.6,
            "sample_text": "Sam Altman e Anthropic",
            "next_step": "Passe o glossário extraído.",
        },
    )
    monkeypatch.setattr(
        mcp_server,
        "transcribe_clips",
        lambda *args, **kwargs: asr.ClipTranscriptionResult(
            clips=[clip],
            language="pt",
            language_probability=0.9,
            duration_sec=2.0,
            model_size="large-v3",
            device="cpu",
            compute_type="int8",
            device_used="cpu",
            device_requested="cpu",
            batch_count=1,
            editorial_counts={},
        ),
    )

    sampled = mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3",
        False,
        sample_only=True,
        progress_cb=lambda *args: captured.setdefault("called", True),
    )

    assert sampled["sample_only"] is True
    assert sampled["sample_text"] == "Sam Altman e Anthropic"
    assert not (work / "transcript.json").exists()
    assert not (work / "clips.json").exists()
    assert (work / "analysis_16k.wav").is_file()
    assert (work / "rms_10ms.npy").is_file()
    assert captured["called"] is True

    full = mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3",
        False,
        glossary=["Sam Altman", "Anthropic"],
    )

    assert full["ok"] is True
    assert (work / "transcript.json").is_file()
    assert (work / "clips.json").is_file()
