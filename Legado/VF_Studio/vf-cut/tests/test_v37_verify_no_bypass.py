from __future__ import annotations

from vf_cut import cli, mcp_server, models, verify


def _clip(text: str) -> models.AtomicClip:
    words = [
        models.Word(
            index=index,
            text=token,
            start_sample=models.seconds_to_samples(index * 0.2),
            end_sample=models.seconds_to_samples(index * 0.2 + 0.15),
        )
        for index, token in enumerate(text.split())
    ]
    return models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(20.0),
        text=text,
        words=words,
    )


def _mapping() -> list[dict[str, object]]:
    return [
        {
            "edit_start_sample": 0,
            "edit_end_sample": 20 * 16000,
            "clip_ids": [1],
        }
    ]


def _heard(text: str, start: float = 0.0) -> list[dict[str, object]]:
    return [
        {"word": token, "start_sec": start + index * 0.2}
        for index, token in enumerate(text.split())
    ]


def test_verify_ignores_stopword_only_repetition() -> None:
    heard = _heard("se você acha que se você acha que")

    repetitions = verify._heard_repetitions(
        heard,
        _mapping(),
        [_clip("se você acha que")],
    )

    assert not any(
        item["kind"] == "ngram_repeat" for item in repetitions
    )


def test_verify_detects_real_repetition_with_numbered_words() -> None:
    clip = _clip("Vamos debater aqui nos comentários")
    heard = _heard(
        "Vamos debater aqui nos comentários vamos debater aqui"
    )

    repetitions = verify._heard_repetitions(
        heard,
        _mapping(),
        [clip],
    )

    ngram = [
        item
        for item in repetitions
        if item["kind"] == "ngram_repeat"
    ]
    assert ngram
    assert ngram[0]["clip_ids"] == [1]
    numbered = ngram[0]["numbered_words"]
    assert numbered[1].startswith("0:Vamos 1:debater 2:aqui")


def test_cut_plan_and_cli_expose_verify_confirmation() -> None:
    properties = mcp_server.cut_plan.parameters["properties"]
    assert "confirm_verify_clip_ids" in properties
    assert "add_confirm_verify_clip_ids" in properties

    args = cli._build_parser().parse_args(
        [
            "plan",
            "work",
            "--confirm-verify-clip-id",
            "12",
            "--add-confirm-verify-clip-id",
            "13",
        ]
    )
    assert args.confirm_verify_clip_id == [12]
    assert args.add_confirm_verify_clip_id == [13]


def test_verify_detects_soltou_real_repetition() -> None:
    heard = _heard(
        "soltou a real sobre a tecnologia soltou a real sobre"
    )

    repetitions = verify._heard_repetitions(
        heard,
        _mapping(),
        [_clip("soltou a real sobre a tecnologia")],
    )

    assert any(
        item["kind"] == "ngram_repeat"
        and "soltou a real sobre" in item["words"]
        for item in repetitions
    )
