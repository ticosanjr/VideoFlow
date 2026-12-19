from __future__ import annotations

import pytest
from pydantic import ValidationError

from vf_cut import models


def test_atomic_clip_v31_protection_fields_default() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=48000,
    )

    assert clip.vad_speech_prob == 1.0
    assert clip.protected_left is False
    assert clip.protected_right is False


def test_atomic_clip_v31_vad_speech_prob_is_a_probability() -> None:
    with pytest.raises(ValidationError):
        models.AtomicClip(
            clip_id=1,
            start_sample=0,
            end_sample=48000,
            vad_speech_prob=1.01,
        )
    with pytest.raises(ValidationError):
        models.AtomicClip(
            clip_id=1,
            start_sample=0,
            end_sample=48000,
            vad_speech_prob=-0.01,
        )


def test_clip_and_review_flags_accept_v31_kinds() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=48000,
        flags=["EMPTY_ASR_CHECK", "INTERNAL_RESTART"],
    )
    assert clip.flags == ["EMPTY_ASR_CHECK", "INTERNAL_RESTART"]

    for kind in ("empty_asr_check", "internal_restart"):
        flag = models.ReviewFlag(
            kind=kind,
            clip_ids=[1],
            source_start_sec=0.0,
            source_end_sec=1.0,
        )
        assert flag.kind == kind
