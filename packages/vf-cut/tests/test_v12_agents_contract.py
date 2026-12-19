from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_agents_playbook_is_short_and_complete() -> None:
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert len(text.splitlines()) <= 70

    required = (
        "cut_health",
        "cut_analyze",
        "cut_transcript",
        "include_words=False",
        "large-v3",
        "asr_backend",
        "min_silence_ms",
        "silence_threshold_db",
        "limit=40",
        "overlap=5",
        "read_progress.complete",
        "cut_plan",
        "glossary",
        "discard_clip_ids",
        "confirm_keep_clip_ids",
        "update_mode=\"merge\"",
        "dropped_clips_diff.md",
        "review_flags",
        "NON_SPEECH_AUDIO",
        "EMPTY_ASR_CHECK",
        "INTERNAL_RESTART",
        "INTERNAL_STUTTER",
        "FILLER",
        "repetition_gate_passed",
        "residual_repetitions",
        "review_script",
        "[EDIT",
        "cut_export",
        "output_names",
        "preview_fps=30",
        "cleanup_temp=False",
        "start_sec",
        "end_sec",
        "code_mtime",
        "<video_stem>",
        "risky_cuts_count",
        "trim_clips",
        "long_silent_gaps",
        "retake_issues_count",
        "preview_height=720",
        "## Cortes Arriscados",
        "verify_audio=True",
        "verify_script.md",
        "numbered_words",
        "profile_used",
        "excise_ranges",
        "internal_restart",
        "verify_passed",
        "require_verify",
        "isolate_clips",
        "confirm_verify_clip_ids",
        "discard_range_suggestion",
        "aligner_error",
        "aligner.probe.ok",
        "autocorrection",
        "dry_run=True",
        "force=True",
    )
    for token in required:
        assert token in text

    assert "Nunca exporte com `repetition_gate_passed == false`" in text
    assert "B-roll/demo mudo: manter ou cortar?" not in text
    assert "Fillers (`né`, `gente`)" not in text
    assert "Proibido `confirm_drop_clip_ids`" not in text
    assert "Não faça perguntas depois do início" in text
    assert "v5.5.0" in text
    assert text.index("cut_health") < text.index("cut_export")
