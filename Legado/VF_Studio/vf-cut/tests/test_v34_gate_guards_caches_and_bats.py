from __future__ import annotations

from pathlib import Path

import pytest

from vf_cut import asr, mcp_server, models


def _clip() -> models.AtomicClip:
    return models.AtomicClip(
        clip_id=0,
        start_sample=models.seconds_to_samples(0.2),
        end_sample=models.seconds_to_samples(1.8),
        text="Sam Altman e Anthropic",
    )


def _result(clip: models.AtomicClip) -> asr.ClipTranscriptionResult:
    return asr.ClipTranscriptionResult(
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
    )


def test_glossary_goes_to_hotwords_not_initial_prompt(
    make_mp4,
    tmp_path: Path,
    monkeypatch,
) -> None:
    video = make_mp4("glossary.mp4", seconds=2.0, size="320x180")
    work = tmp_path / "work"
    clip = _clip()
    captured: dict[str, object] = {}

    monkeypatch.setattr(
        mcp_server,
        "detect_atomic_clips",
        lambda *args, **kwargs: [clip],
    )

    def _transcribe(clips, audio, **kwargs):
        captured.update(kwargs)
        return _result(clip)

    monkeypatch.setattr(mcp_server, "transcribe_clips", _transcribe)

    result = mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3",
        True,
        glossary=["Anthropic", "Sam Altman"],
    )

    assert captured["initial_prompt"] == ""
    assert captured["glossary"] == ["Anthropic", "Sam Altman"]
    assert result["initial_prompt"] == ""
    assert result["hotwords_used"] == "Anthropic, Sam Altman"
    manifest = (work / "manifest.json").read_text(encoding="utf-8")
    assert '"hotwords_used": "Anthropic, Sam Altman"' in manifest


def test_raw_clips_cache_avoids_second_detection(
    make_mp4,
    tmp_path: Path,
    monkeypatch,
) -> None:
    video = make_mp4("raw-cache.mp4", seconds=2.0, size="320x180")
    work = tmp_path / "work"
    clip = _clip()
    calls = 0

    def _detect(*args, **kwargs):
        nonlocal calls
        calls += 1
        return [clip]

    monkeypatch.setattr(mcp_server, "detect_atomic_clips", _detect)
    monkeypatch.setattr(
        mcp_server,
        "sample_clips_for_glossary",
        lambda clips, audio, **kwargs: {
            "ok": True,
            "sample_only": True,
            "clip_count": len(clips),
            "sample_sec": 1.0,
            "sample_text": "Sam Altman e Anthropic",
            "cuda_fallback_reason": None,
            "next_step": "ok",
        },
    )
    monkeypatch.setattr(
        mcp_server,
        "transcribe_clips",
        lambda *args, **kwargs: _result(clip),
    )

    mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3",
        False,
        sample_only=True,
    )
    assert calls == 1
    assert (work / "raw_clips.json").is_file()

    result = mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3",
        False,
        glossary=["Anthropic"],
    )

    assert result["ok"] is True
    assert calls == 1
    assert (work / "transcript.json").is_file()


def test_raw_clips_cache_invalidates_on_gate_change(
    make_mp4,
    tmp_path: Path,
    monkeypatch,
) -> None:
    video = make_mp4("raw-cache-invalidate.mp4", seconds=2.0, size="320x180")
    work = tmp_path / "work"
    clip = _clip()
    calls = 0

    def _detect(*args, **kwargs):
        nonlocal calls
        calls += 1
        return [clip]

    monkeypatch.setattr(mcp_server, "detect_atomic_clips", _detect)
    monkeypatch.setattr(
        mcp_server,
        "sample_clips_for_glossary",
        lambda clips, audio, **kwargs: {
            "ok": True,
            "sample_only": True,
            "clip_count": 1,
            "sample_sec": 1.0,
            "sample_text": "x",
            "cuda_fallback_reason": None,
            "next_step": "ok",
        },
    )
    monkeypatch.setattr(
        mcp_server,
        "transcribe_clips",
        lambda *args, **kwargs: _result(clip),
    )

    mcp_server._analyze_impl(
        str(video), str(work), "pt", "large-v3", False, sample_only=True
    )
    mcp_server._analyze_impl(
        str(video),
        str(work),
        "pt",
        "large-v3",
        False,
        sample_only=True,
        min_silence_ms=500,
    )

    assert calls == 2


def test_plan_requires_trim_word_proofs(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="expected_end_before_word"):
        mcp_server._plan_impl(
            str(tmp_path),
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
            trim_clips=[
                {
                    "clip_id": 0,
                    "trim_end_before_word_index": 2,
                }
            ],
            require_trim_words=True,
        )


def test_installer_requires_both_ffmpeg_and_ffprobe() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root.parent / "instalar_vf_studio.bat").read_text(
        encoding="utf-8"
    )
    nested = (
        "where ffmpeg >nul 2>nul\n"
        "if not errorlevel 1 (\n"
        "    where ffprobe >nul 2>nul\n"
        "    if not errorlevel 1 goto :ffmpeg_ready\n"
        ")"
    )
    assert nested in text
    assert text.count("goto :ffmpeg_ready") == 1


def test_prepare_folder_strips_trailing_backslashes() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root.parent / "preparar_pasta_vf_studio.bat").read_text(
        encoding="utf-8"
    )
    assert ":strip_slash" in text
    assert 'if "%TARGET_DIR:~-1%"=="\\"' in text
    assert 'if not "%TARGET_DIR:~-2%"==":\\"' in text


def test_agents_documents_v34_trim_proof_and_retakes() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "AGENTS.md").read_text(encoding="utf-8")
    assert "v5.5.0" in text
    assert "expected_start_word" in text
    assert "expected_end_before_word" in text
    assert "Retakes: remover takes repetidos mantendo o último" in text
    assert "excise_ranges" in text
    assert "verify_passed" in text
    assert "confirm_verify_clip_ids" in text
    assert len(text.splitlines()) <= 75


def test_readme_documents_sample_cache_behavior() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "README.md").read_text(encoding="utf-8")
    assert "No modo amostra" in text
    assert "raw_clips.json" in text
