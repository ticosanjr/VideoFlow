from __future__ import annotations

import json
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from vf_cut import asr, mcp_server, models, planner, verify


def _words(text: str, start: float = 0.0) -> list[models.Word]:
    return [
        models.Word(
            index=index,
            text=token,
            start_sample=models.seconds_to_samples(
                start + index * 0.2
            ),
            end_sample=models.seconds_to_samples(
                start + index * 0.2 + 0.18
            ),
        )
        for index, token in enumerate(text.split())
    ]


def _clip(
    clip_id: int,
    text: str,
    start: float = 0.0,
) -> models.AtomicClip:
    words = _words(text, start)
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(
            start + max(1.0, len(words) * 0.2 + 0.6)
        ),
        text=text,
        words=words,
    )


def _media(duration: float = 4.0) -> models.MediaInfo:
    return models.MediaInfo(
        path="/tmp/source.mp4",
        duration_sec=duration,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=int(round(duration * 30)),
        has_audio=True,
    )


def _gate(
    clips: list[models.AtomicClip],
    *,
    rms_db_10ms: np.ndarray | None = None,
) -> list[models.ResidualRepetition]:
    residuals, _ = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
        rms_db_10ms=rms_db_10ms,
    )
    return residuals


def test_internal_restart_ignores_stopword_only_and_contrast() -> None:
    stopword_only = (
        "no que você vai pedir, no que você vai escrever"
    )
    contrast = "Um agente não, um agente ele trabalha"

    assert not asr._detect_internal_restart(stopword_only)
    assert not asr._detect_internal_restart(contrast)
    assert not planner._has_internal_restart(stopword_only)
    assert not planner._has_internal_restart(contrast)


def test_terminal_single_word_echo_blocks() -> None:
    residuals = _gate(
        [
            _clip(73, "entendeu?"),
            _clip(74, "Entendeu a diferença?", start=3.0),
        ]
    )

    assert any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [73, 74]
        and residual.suggested_action == {"drop_clip_ids": [73]}
        for residual in residuals
    )


def test_terminal_two_token_phrase_echo_is_allowed() -> None:
    residuals = _gate(
        [
            _clip(72, "de controle."),
            _clip(73, "Controle da IA", start=3.0),
        ]
    )

    assert not any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [72, 73]
        for residual in residuals
    )


def test_terminal_two_word_echo_still_blocks() -> None:
    left = _clip(
        4,
        "Até o dia 8 de dezembro, a Cognition.",
    )
    right = _clip(
        5,
        "A Cognition liberou o novo Devin",
        start=3.0,
    )

    residuals = _gate([left, right])

    assert any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [4, 5]
        for residual in residuals
    )


def test_phonetic_stumble_still_trims_left_not_right() -> None:
    left = _clip(40, "Pode esquecer o nome tecto.")
    right = _clip(41, "Técnico, tá? Esses testes", start=3.0)
    rms = np.full(400, -60.0, dtype=np.float64)
    rms[300:320] = -20.0
    rms[318:320] = -60.0
    rms[320:325] = -20.0

    residuals = _gate([left, right], rms_db_10ms=rms)
    echo = next(
        residual
        for residual in residuals
        if residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [40, 41]
    )

    assert echo.suggested_action == {
        "clip_id": 40,
        "trim_end_before_word_index": 4,
        "expected_end_before_word": "tecto.",
        "force": True,
    }


def test_start_protected_boundary_keeps_attack_cushion() -> None:
    dropped = models.Word(
        index=0,
        text="deu",
        start_sample=models.seconds_to_samples(0.4),
        end_sample=models.seconds_to_samples(0.6),
    )
    kept = models.Word(
        index=1,
        text="teste",
        start_sample=models.seconds_to_samples(0.8),
        end_sample=models.seconds_to_samples(1.0),
    )
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.2),
        text="deu teste",
        words=[dropped, kept],
    )
    rms = np.full(120, -20.0, dtype=np.float64)
    hf = np.full(120, -75.0, dtype=np.float64)

    candidate = planner._start_protected_boundary(
        clip,
        0,
        1,
        models.seconds_to_samples(0.8),
        rms,
        hf,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
    )

    assert candidate >= (
        dropped.end_sample
        + models.seconds_to_samples(
            planner.START_ATTACK_CUSHION_MS / 1000.0
        )
    )
    assert candidate <= kept.start_sample


def test_forced_fade_is_six_ms_on_tight() -> None:
    clip = _clip(1, "um dois tres", start=1.0)
    plan = planner.build_plan(
        media=_media(4.0),
        clips=[clip],
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
        aggressiveness="tight",
        trim_clips=[
            models.ClipTrim(
                clip_id=1,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
    )

    assert plan.profile.crossfade_ms == 5
    assert plan.segments
    assert any(
        segment.fade_in_samples == 5 * 48
        for segment in plan.segments
    )
    assert any(
        segment.fade_out_samples == 6 * 48
        for segment in plan.segments
    )


def test_containment_catches_c85_c86() -> None:
    left = _clip(
        85,
        "Foi por isso que o agente do Zuckerberg",
    )
    right = _clip(
        86,
        "Foi por isso que o agente do Zuckerberg disse que",
        start=3.0,
    )

    residuals = _gate([left, right])

    assert any(
        residual.kind == "containment_retake"
        and residual.sentence_ids == [85, 86]
        and residual.suggested_action == {
            "drop_clip_ids": [85],
        }
        for residual in residuals
    )


def test_confirm_drop_threshold_is_five_words() -> None:
    cta = _clip(
        88,
        "inscreva no canal deixa o like compartilha com seus "
        "amigos novo",
    )
    warnings = planner._destructive_drop_warnings(
        [cta],
        {88},
        set(),
        {88},
        source_clips=[cta],
    )

    assert any(
        warning.clip_id == 88
        and ">= 5 palavras" in warning.note
        for warning in warnings
    )


def test_confirm_drop_sponsor_is_released() -> None:
    sponsor = _clip(
        89,
        "vps da hostgator apoiadora desse video link na descricao "
        "com cupom de desconto e hospedagem barata",
    )
    warnings = planner._destructive_drop_warnings(
        [sponsor],
        {89},
        set(),
        {89},
        source_clips=[sponsor],
    )

    assert not any(
        "Bloqueado" in warning.note
        for warning in warnings
    )


def _write_work(
    root: Path,
    clips: list[models.AtomicClip],
    *,
    duration_sec: float = 2.0,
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
    with wave.open(str(work / "analysis_16k.wav"), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(
            b"\x00\x00" * int(duration_sec * 16000)
        )
    return work


def test_build_cut_plan_uses_aligned_clip_ids(
    tmp_path: Path,
    monkeypatch,
) -> None:
    clip = _clip(1, "um dois tres", start=0.2)
    work = _write_work(tmp_path, [clip])

    def fake_align(
        clips,
        trim_clip_ids,
        audio_16k,
        work_dir=None,
        *,
        language="pt",
        device="auto",
        model_loader=None,
        write_cache=True,
    ):
        return [item.model_copy(deep=True) for item in clips], [1], None

    monkeypatch.setattr(
        planner.aligner,
        "align_clips_for_trims",
        fake_align,
    )

    plan = planner.build_cut_plan(
        work,
        clips=[clip],
        trim_clips=[
            models.ClipTrim(
                clip_id=1,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
        inspect_long_gaps=False,
    )

    assert plan.version == "4.0"
    assert plan.aligned_clip_ids == [1]
    assert plan.aligner_error is None
    assert "aligned_clip_ids" in (
        work / "cut_audit.md"
    ).read_text(encoding="utf-8")


def test_build_cut_plan_propagates_aligner_error(
    tmp_path: Path,
    monkeypatch,
) -> None:
    clip = _clip(1, "um dois tres", start=0.2)
    work = _write_work(tmp_path, [clip])

    def fake_align(
        clips,
        trim_clip_ids,
        audio_16k,
        work_dir=None,
        *,
        language="pt",
        device="auto",
        model_loader=None,
        write_cache=True,
    ):
        return (
            [item.model_copy(deep=True) for item in clips],
            [],
            "AlignerError: cuda boom",
        )

    monkeypatch.setattr(
        planner.aligner,
        "align_clips_for_trims",
        fake_align,
    )

    plan = planner.build_cut_plan(
        work,
        clips=[clip],
        trim_clips=[
            models.ClipTrim(
                clip_id=1,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
        inspect_long_gaps=False,
    )

    assert plan.aligned_clip_ids == []
    assert plan.aligner_error == "AlignerError: cuda boom"
    assert "AlignerError: cuda boom" in (
        work / "cut_audit.md"
    ).read_text(encoding="utf-8")
    assert "AlignerError: cuda boom" in (
        work / "review_script.md"
    ).read_text(encoding="utf-8")

    response = mcp_server._plan_impl(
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
        trim_clips=[
            {
                "clip_id": 1,
                "trim_end_before_word_index": 1,
                "force": True,
            }
        ],
        require_full_read=False,
    )

    assert response["aligner_error"] == "AlignerError: cuda boom"


def _heard(text: str, start: float = 0.0) -> list[dict[str, object]]:
    return [
        {
            "word": word,
            "start_sec": start + index * 0.2,
            "end_sec": start + index * 0.2 + 0.18,
        }
        for index, word in enumerate(text.split())
    ]


def _mapping(clip_id: int, duration: float) -> list[dict[str, object]]:
    return [
        {
            "edit_start_sample": 0,
            "edit_end_sample": int(duration * 16000),
            "source_start_sample": 0,
            "source_end_sample": int(duration * 16000),
            "clip_ids": [clip_id],
        }
    ]


def test_heard_repetitions_accepts_four_words_with_one_content() -> None:
    heard = [
        *_heard("ele tem permissão para ler", 0.0),
        *_heard("ele tem permissão para ler", 2.0),
    ]

    repetitions = verify._heard_repetitions(
        heard,
        _mapping(1, 6.0),
        [],
    )

    assert any(
        item.get("kind") == "ngram_repeat"
        and "permissão para ler" in str(item.get("words"))
        for item in repetitions
    )


def test_heard_repetitions_ignores_generic_three_gram() -> None:
    heard = [
        *_heard("os seus próprios dados", 0.0),
        *_heard("os seus próprios agentes", 2.0),
    ]

    repetitions = verify._heard_repetitions(
        heard,
        _mapping(1, 6.0),
        [],
    )

    assert not repetitions


def test_heard_repetitions_flags_autocorrection_c63() -> None:
    heard = _heard(
        "como se você estivesse trabalhando "
        "como se você estivesse olhando",
        0.0,
    )

    repetitions = verify._heard_repetitions(
        heard,
        _mapping(63, 6.0),
        [],
    )

    item = next(
        item
        for item in repetitions
        if item.get("kind") == "ngram_repeat"
        and "como se você estivesse" in str(item.get("words"))
    )

    assert item.get("autocorrection") is True
    assert item.get("discard_range_suggestion")


def test_heard_repetitions_ignores_ia_acronym_verb_pair() -> None:
    acronym_verb = verify._heard_repetitions(
        _heard("a IA ia resolver", 0.0),
        _mapping(1, 3.0),
        [],
    )
    assert not any(
        item.get("kind") == "consecutive_word"
        and str(item.get("words")) == "IA ia"
        for item in acronym_verb
    )

    repeated_verb = verify._heard_repetitions(
        _heard("ia ia resolver", 0.0),
        _mapping(1, 3.0),
        [],
    )
    assert any(
        item.get("kind") == "consecutive_word"
        and "ia ia" in str(item.get("words"))
        for item in repeated_verb
    )


def test_heard_repetitions_ignores_grammatical_autocorrection_c107() -> None:
    heard = _heard(
        "estão perdendo o controle dos cliques, eles estão "
        "perdendo o controle dos cliques",
        0.0,
    )
    repetitions = verify._heard_repetitions(
        heard,
        _mapping(1, 10.0),
        [],
    )
    assert not any(
        item.get("autocorrection") is True for item in repetitions
    )
    assert not verify._is_content_word("estão")
    assert not verify._is_content_word("eles")
    assert not verify._is_content_word("fazer")
    assert verify._is_content_word("estivesse")


def test_heard_repetitions_keeps_real_content_word_autocorrection() -> None:
    heard = _heard(
        "muito bom resultado muito bom resultado pessimo",
        0.0,
    )
    repetitions = verify._heard_repetitions(
        heard,
        _mapping(1, 6.0),
        [],
    )
    item = next(
        item
        for item in repetitions
        if item.get("kind") == "ngram_repeat"
        and "muito bom resultado" in str(item.get("words"))
    )
    assert item.get("autocorrection") is True


def test_autocorrection_cannot_be_confirmed() -> None:
    item = {
        "kind": "ngram_repeat",
        "clip_ids": [63],
        "autocorrection": True,
        "discard_range_suggestion": {
            "start_sec": 1.0,
            "end_sec": 2.0,
            "reason": "verify_heard_repetition",
        },
    }
    plan = SimpleNamespace(
        verify_summary=SimpleNamespace(heard_repetitions=[item]),
        confirm_verify_clip_ids=[63],
    )

    pending = mcp_server._unconfirmed_verify_repetitions(plan)

    assert pending == [item]


def test_genuine_anaphora_can_be_confirmed() -> None:
    item = {
        "kind": "ngram_repeat",
        "clip_ids": [63],
        "autocorrection": False,
        "discard_range_suggestion": {
            "start_sec": 1.0,
            "end_sec": 2.0,
            "reason": "verify_heard_repetition",
        },
    }
    plan = SimpleNamespace(
        verify_summary=SimpleNamespace(heard_repetitions=[item]),
        confirm_verify_clip_ids=[63],
    )

    pending = mcp_server._unconfirmed_verify_repetitions(plan)

    assert pending == []


def _junction_mapping(
    left: models.AtomicClip,
    right: models.AtomicClip,
) -> list[dict[str, object]]:
    return [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 16000,
            "source_start_sample": int(
                left.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                left.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [left.clip_id],
        },
        {
            "edit_start_sample": 16000,
            "edit_end_sample": 32000,
            "source_start_sample": int(
                right.start_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "source_end_sample": int(
                right.end_sample
                * verify.VERIFY_SAMPLE_RATE
                / models.SAMPLE_RATE
            ),
            "clip_ids": [right.clip_id],
        },
    ]


def test_junction_text_detects_c4_c5_echo() -> None:
    left = _clip(
        4,
        "Até o dia 8 de dezembro, a Cognition",
    )
    right = _clip(
        5,
        "A Cognition liberou o novo Devin",
        start=3.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_echo"
        and item.get("clip_ids") == [4, 5]
        for item in items
    )


def test_junction_text_detects_c85_c86_retake() -> None:
    left = _clip(
        85,
        "Foi por isso que o agente do Zuckerberg",
    )
    right = _clip(
        86,
        "Foi por isso que o agente do Zuckerberg disse que",
        start=3.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_retake"
        and item.get("clip_ids") == [85, 86]
        for item in items
    )


def test_health_impl_exposes_aligner() -> None:
    payload = mcp_server._health_impl()

    assert "aligner" in payload
    assert "probe" in payload["aligner"]


def test_heard_repetitions_ignores_broken_decimal_versions() -> None:
    heard = _heard("DeepSWE 1 .1", 0.0)

    repetitions = verify._heard_repetitions(
        heard,
        _mapping(47, 6.0),
        [],
    )

    assert not any(
        item.get("kind") == "consecutive_word"
        for item in repetitions
    )
    repeated = verify._heard_repetitions(
        _heard("1 1", 0.0),
        _mapping(47, 6.0),
        [],
    )
    assert any(
        item.get("kind") == "consecutive_word"
        for item in repeated
    )


def test_short_boundary_echo_ignores_question_phonetic_false_positive() -> None:
    left = _clip(117, "Começo?")
    right = _clip(118, "Como funciona isso", start=2.0)

    residuals = _gate([left, right])

    assert not any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [117, 118]
        for residual in residuals
    )
