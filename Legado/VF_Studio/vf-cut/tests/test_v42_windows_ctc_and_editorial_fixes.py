from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import numpy as np

from vf_cut import __version__, aligner, models, planner, setup_local, verify

ROOT = Path(__file__).resolve().parents[1]


def test_v42_version_and_cache_version() -> None:
    assert __version__ == "5.5.0"
    assert aligner.ALIGNER_CACHE_VERSION == "4.2"


def test_v42_aligner_source_has_no_autoprocessor_or_kenlm() -> None:
    source = Path(aligner.__file__).read_text(encoding="utf-8")

    assert "AutoProcessor" not in source
    assert "pyctcdecode" not in source.lower()
    assert "kenlm" not in source.lower()


def test_v42_pyproject_has_no_pyctcdecode_or_kenlm() -> None:
    raw = (ROOT / "pyproject.toml").read_text(encoding="utf-8").lower()

    assert "pyctcdecode" not in raw
    assert "kenlm" not in raw


def test_v42_load_ctc_model_uses_wav2vec2_components(
    monkeypatch,
) -> None:
    calls: dict[str, object] = {}

    class FakeFeatureExtractor:
        @classmethod
        def from_pretrained(cls, model_id: str) -> str:
            calls["feature_extractor"] = model_id
            return "feature-extractor"

    class FakeTokenizer:
        @classmethod
        def from_pretrained(cls, model_id: str) -> str:
            calls["tokenizer"] = model_id
            return "tokenizer"

    class FakeProcessor:
        def __init__(
            self,
            *,
            feature_extractor: object,
            tokenizer: object,
        ) -> None:
            self.feature_extractor = feature_extractor
            self.tokenizer = tokenizer
            calls["processor"] = (feature_extractor, tokenizer)

    class FakeModel:
        def __init__(self) -> None:
            self.device = "cpu"
            self.eval_called = False

        def to(self, device: str):
            calls["device"] = device
            self.device = device
            return self

        def eval(self):
            self.eval_called = True
            calls["eval"] = True
            return self

    class FakeAutoModel:
        @classmethod
        def from_pretrained(cls, model_id: str) -> FakeModel:
            calls["model"] = model_id
            return FakeModel()

    class FakeAutoProcessor:
        @classmethod
        def from_pretrained(cls, model_id: str) -> object:
            raise AssertionError("AutoProcessor must not be used")

    fake_transformers = types.ModuleType("transformers")
    fake_transformers.AutoModelForCTC = FakeAutoModel
    fake_transformers.AutoProcessor = FakeAutoProcessor
    fake_transformers.Wav2Vec2CTCTokenizer = FakeTokenizer
    fake_transformers.Wav2Vec2FeatureExtractor = FakeFeatureExtractor
    fake_transformers.Wav2Vec2Processor = FakeProcessor
    monkeypatch.setitem(sys.modules, "transformers", fake_transformers)

    aligner.unload_aligner_models()
    try:
        model, processor = aligner._load_ctc_model(
            "fake/model",
            "cpu",
        )
    finally:
        aligner.unload_aligner_models()

    assert isinstance(model, FakeModel)
    assert isinstance(processor, FakeProcessor)
    assert processor.feature_extractor == "feature-extractor"
    assert processor.tokenizer == "tokenizer"
    assert calls == {
        "feature_extractor": "fake/model",
        "tokenizer": "fake/model",
        "processor": ("feature-extractor", "tokenizer"),
        "model": "fake/model",
        "device": "cpu",
        "eval": True,
    }


def test_v42_setup_local_writes_utf8_environment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    target = tmp_path / "projeto"
    monkeypatch.setattr(setup_local, "_project_root", lambda: None)
    monkeypatch.setattr(setup_local, "_uv_available", lambda: False)

    setup_local.run(target, create=True, self_check=False)

    config = json.loads(
        (target / "opencode.json").read_text(encoding="utf-8")
    )
    assert config["mcp"]["vf-cut"]["environment"] == {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def test_v42_setup_local_preserves_existing_environment(
    tmp_path: Path,
    monkeypatch,
) -> None:
    target = tmp_path / "projeto"
    target.mkdir()
    config_path = target / "opencode.json"
    config_path.write_text(
        json.dumps(
            {
                "mcp": {
                    "vf-cut": {
                        "timeout": 30,
                        "environment": {
                            "KEEP": "1",
                            "PYTHONUTF8": "0",
                        },
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(setup_local, "_project_root", lambda: None)
    monkeypatch.setattr(setup_local, "_uv_available", lambda: False)

    setup_local.run(target, self_check=False)

    config = json.loads(config_path.read_text(encoding="utf-8"))
    vf_cut = config["mcp"]["vf-cut"]
    assert vf_cut["timeout"] == 30
    assert vf_cut["environment"] == {
        "KEEP": "1",
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def test_v42_unified_installer_sets_utf8_and_kills_mcps() -> None:
    text = (
        ROOT.parent / "instalar_vf_studio.bat"
    ).read_text(encoding="utf-8")
    lowered = text.lower()

    assert 'set "pythonutf8=1"' in lowered
    assert 'set "pythonioencoding=utf-8"' in lowered
    assert "taskkill /f /im vf-cut-mcp.exe" in lowered
    assert "taskkill /f /im vf-captions-mcp.exe" in lowered
    assert "vf_studio_setup.py" in lowered


def test_v42_installers_show_version_441() -> None:
    for name in (
        "instalar_vf_cut.bat",
        "preparar_pasta_vf_cut.bat",
    ):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "v5.5.0" in text


def _drop_clip(
    clip_id: int,
    text: str,
    *,
    start: float = 0.0,
    flags: list[str] | None = None,
) -> models.AtomicClip:
    tokens = text.split()
    words = [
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
        for index, token in enumerate(tokens)
    ]
    return models.AtomicClip(
        clip_id=clip_id,
        start_sample=models.seconds_to_samples(start),
        end_sample=models.seconds_to_samples(
            start + max(1.0, len(words) * 0.2 + 0.6)
        ),
        text=text,
        words=words,
        flags=flags or [],
    )


def _gate(clips, rms_db_10ms=None):
    residuals, _warnings = planner._clip_gate(
        clips,
        {clip.clip_id for clip in clips},
        set(),
        rms_db_10ms=rms_db_10ms,
    )
    return residuals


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


def _aligned_tail_fixture() -> tuple[
    models.AtomicClip,
    np.ndarray,
    int,
    int,
    int,
]:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.5),
        text="palpiteiro novo",
        words=[
            models.Word(
                index=0,
                text="palpiteiro",
                start_sample=models.seconds_to_samples(0.4),
                end_sample=models.seconds_to_samples(0.8),
            ),
            models.Word(
                index=1,
                text="novo",
                start_sample=models.seconds_to_samples(1.0),
                end_sample=models.seconds_to_samples(1.2),
            ),
        ],
    )
    rms = np.full(200, -60.0, dtype=np.float64)
    rms[40:60] = -20.0
    rms[100:120] = -20.0
    return (
        clip,
        rms,
        models.seconds_to_samples(0.65),
        models.seconds_to_samples(0.8),
        models.seconds_to_samples(1.0),
    )


def test_v42_aligned_tail_never_recuts_inside_kept_word() -> None:
    clip, rms, candidate, lower, upper = _aligned_tail_fixture()

    legacy = planner._tail_protected_cut(
        clip,
        candidate,
        lower,
        upper,
        rms,
        None,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        dropped_end_sample=models.seconds_to_samples(1.2),
        previous_start_sample=models.seconds_to_samples(0.4),
        previous_end_sample=models.seconds_to_samples(0.6),
        dropped_start_sample=models.seconds_to_samples(1.0),
        aligned=False,
    )
    fixed = planner._tail_protected_cut(
        clip,
        candidate,
        lower,
        upper,
        rms,
        None,
        noise_floor_db=-60.0,
        hf_floor_db=-75.0,
        dropped_end_sample=models.seconds_to_samples(1.2),
        previous_start_sample=models.seconds_to_samples(0.4),
        previous_end_sample=models.seconds_to_samples(0.6),
        dropped_start_sample=models.seconds_to_samples(1.0),
        aligned=True,
    )

    assert legacy < lower
    assert fixed >= lower


def test_v42_aligned_tail_floor_without_audio() -> None:
    clip, _rms, candidate, lower, upper = _aligned_tail_fixture()

    legacy = planner._tail_protected_cut(
        clip,
        candidate,
        lower,
        upper,
        None,
        None,
        noise_floor_db=None,
        hf_floor_db=None,
        aligned=False,
    )
    fixed = planner._tail_protected_cut(
        clip,
        candidate,
        lower,
        upper,
        None,
        None,
        noise_floor_db=None,
        hf_floor_db=None,
        aligned=True,
    )

    assert legacy == candidate
    assert fixed >= lower


def test_v42_apply_clip_trims_respects_aligned_floor() -> None:
    clip, rms, _candidate, _lower, _upper = _aligned_tail_fixture()

    working, applied, reverted, _, _ = planner._apply_clip_trims_ex(
        [clip],
        [
            models.ClipTrim(
                clip_id=1,
                trim_end_before_word_index=1,
                force=True,
            )
        ],
        rms_db_10ms=rms,
        aligned_clip_ids={1},
    )

    assert reverted == []
    assert applied
    assert working[0].end_sample >= clip.words[0].end_sample


def test_v42_group_coverage_uses_kept_union_within_90s() -> None:
    group = [
        _drop_clip(36, "a empresa", start=433.0),
        _drop_clip(37, "nao sabia", start=440.0),
        _drop_clip(38, "do problema", start=447.0),
        _drop_clip(39, "e o advogado", start=454.0),
        _drop_clip(40, "respondeu", start=461.0),
        _drop_clip(41, "que o contrato", start=468.0),
        _drop_clip(42, "tinha sido assinado", start=475.0),
    ]
    kept = [
        _drop_clip(
            44,
            "a empresa nao sabia do problema",
            start=508.0,
        ),
        _drop_clip(
            45,
            "e o advogado respondeu que o contrato tinha sido assinado",
            start=520.0,
        ),
    ]
    dropped_ids = {clip.clip_id for clip in group}

    warnings = planner._destructive_drop_warnings(
        [*group, *kept],
        dropped_ids,
        {clip.clip_id for clip in kept},
        set(),
    )

    assert not any(
        warning.clip_id in dropped_ids for warning in warnings
    )


def test_v42_coverage_window_default_is_90s() -> None:
    near = _drop_clip(1, "palavra", start=80.0)
    far = _drop_clip(2, "palavra", start=100.0)

    assert planner._max_single_clip_coverage(
        ["palavra"],
        [near],
        0,
    ) == 1.0
    assert planner._max_single_clip_coverage(
        ["palavra"],
        [far],
        0,
    ) == 0.0
    assert planner._union_window_coverage(
        ["palavra"],
        [near],
        0,
        0,
    ) == 1.0
    assert planner._union_window_coverage(
        ["palavra"],
        [far],
        0,
        0,
    ) == 0.0


def test_v42_long_aborted_clip_is_inviolable() -> None:
    text = (
        "alfa bravo charlie delta echo foxtrot golf hotel india "
        "juliet kilo lima mike november oscar papa quebec romeo "
        "sierra tango"
    )
    clip = _drop_clip(76, text, flags=["ABORTED"])

    manual = planner._destructive_drop_warnings(
        [clip],
        {76},
        set(),
        set(),
        source_clips=[clip],
    )
    confirmed = planner._destructive_drop_warnings(
        [clip],
        {76},
        set(),
        {76},
        source_clips=[clip],
    )

    assert any(
        warning.clip_id == 76
        and "Descarte manual" in warning.note
        for warning in manual
    )
    assert any(
        warning.clip_id == 76
        and "Bloqueado" in warning.note
        for warning in confirmed
    )


def test_v42_anaphoric_subject_guard_blocks_c77() -> None:
    dropped = _drop_clip(77, "As empresas de IA,", start=0.0)
    kept = _drop_clip(78, "Elas chegaram no limite", start=2.0)

    warnings = planner._destructive_drop_warnings(
        [dropped, kept],
        {77},
        {78},
        {77},
        source_clips=[dropped, kept],
    )

    assert any(
        warning.clip_id == 77
        and "Sujeito apagado antes do pronome" in warning.note
        for warning in warnings
    )


def test_v42_anaphoric_subject_guard_ignores_known_subject() -> None:
    previous = _drop_clip(
        76,
        "As empresas de IA cresceram",
        start=0.0,
    )
    dropped = _drop_clip(77, "As empresas de IA,", start=2.0)
    kept = _drop_clip(78, "Elas chegaram no limite", start=4.0)

    warnings = planner._destructive_drop_warnings(
        [previous, dropped, kept],
        {77},
        {76, 78},
        {77},
        source_clips=[previous, dropped, kept],
    )

    assert not any(
        warning.clip_id == 77
        and "Sujeito apagado antes do pronome" in warning.note
        for warning in warnings
    )


def test_v42_anaphoric_subject_guard_ignores_non_anaphoric_start() -> None:
    dropped = _drop_clip(77, "As empresas de IA,", start=0.0)
    kept = _drop_clip(78, "O mercado chegou no limite", start=2.0)

    warnings = planner._destructive_drop_warnings(
        [dropped, kept],
        {77},
        {78},
        {77},
        source_clips=[dropped, kept],
    )

    assert not any(
        warning.clip_id == 77
        and "Sujeito apagado antes do pronome" in warning.note
        for warning in warnings
    )


def test_v42_anaphoric_subject_guard_ignores_repeated_content() -> None:
    dropped = _drop_clip(99, "ele entende o treino", start=0.0)
    kept = _drop_clip(
        101,
        "Ele entende que o treino ali",
        start=2.0,
    )

    warnings = planner._destructive_drop_warnings(
        [dropped, kept],
        {99},
        {101},
        {99},
        source_clips=[dropped, kept],
    )

    assert not any(
        warning.clip_id == 99
        and "Sujeito apagado antes do pronome" in warning.note
        for warning in warnings
    )


def test_v42_discourse_tag_echo_blocks_c40() -> None:
    left = _drop_clip(
        40,
        "Pode esquecer o nome técnico.",
        start=0.0,
    )
    right = _drop_clip(
        41,
        "Técnico, tá? Esses testes",
        start=2.0,
    )

    residuals = _gate([left, right])
    echo = next(
        residual
        for residual in residuals
        if residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [40, 41]
    )

    assert echo.suggested_action == {
        "clip_id": 41,
        "trim_start_at_word_index": 2,
        "expected_start_word": "Esses",
        "force": True,
    }


def test_v42_discourse_tag_echo_ignores_c72_c73() -> None:
    left = _drop_clip(
        72,
        "perda séria de controle.",
        start=0.0,
    )
    right = _drop_clip(
        73,
        "Controle da IA muda tudo",
        start=2.0,
    )

    residuals = _gate([left, right])

    assert not any(
        residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [72, 73]
        for residual in residuals
    )


def test_v42_single_word_c3_still_drops_left() -> None:
    left = _drop_clip(3, "Absurdo.", start=0.0)
    right = _drop_clip(4, "Absurdo, né gente?", start=2.0)

    residuals = _gate([left, right])
    echo = next(
        residual
        for residual in residuals
        if residual.kind == "short_boundary_echo"
        and residual.sentence_ids == [3, 4]
    )

    assert echo.suggested_action == {"drop_clip_ids": [3]}


def test_v42_short_exact_prefix_blocks_c56() -> None:
    left = _drop_clip(56, "O que faz?", start=0.0)
    right = _drop_clip(
        57,
        "O que faz tudo isso funcionar...",
        start=2.0,
    )

    residuals = _gate([left, right])

    assert any(
        residual.kind == "containment_retake"
        and residual.sentence_ids == [56, 57]
        and residual.suggested_action == {"drop_clip_ids": [56]}
        for residual in residuals
    )


def test_v42_short_exact_prefix_blocks_que_e() -> None:
    left = _drop_clip(41, "que é", start=0.0)
    right = _drop_clip(42, "que é isso", start=2.0)

    residuals = _gate([left, right])

    assert any(
        residual.kind == "containment_retake"
        and residual.sentence_ids == [41, 42]
        and residual.suggested_action == {"drop_clip_ids": [41]}
        for residual in residuals
    )


def test_v42_verify_short_prefix_blocks() -> None:
    left = _drop_clip(56, "O que faz?", start=0.0)
    right = _drop_clip(
        57,
        "O que faz tudo isso funcionar...",
        start=2.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_retake"
        and item.get("clip_ids") == [56, 57]
        for item in items
    )


def test_v42_verify_short_boundary_echo_blocks() -> None:
    left = _drop_clip(41, "vai que é", start=0.0)
    right = _drop_clip(42, "que é isso", start=2.0)

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_echo"
        and item.get("clip_ids") == [41, 42]
        for item in items
    )


def test_v42_content_overlap_14_24_blocks_c98_c101() -> None:
    left = _drop_clip(
        98,
        "ele entende o treino das 7 da manhã, tá ligado?",
        start=0.0,
    )
    right = _drop_clip(
        101,
        "Ele entende que o treino ali que você fez às 7 horas "
        "da manhã tá ligado ao cansaço",
        start=2.0,
    )

    residuals = _gate([left, right])

    assert any(
        residual.kind == "boundary_overlap"
        and residual.sentence_ids == [98, 101]
        for residual in residuals
    )


def test_v42_verify_content_overlap_14_24_blocks() -> None:
    left = _drop_clip(
        98,
        "ele entende o treino das 7 da manhã, tá ligado?",
        start=0.0,
    )
    right = _drop_clip(
        101,
        "Ele entende que o treino ali que você fez às 7 horas "
        "da manhã tá ligado ao cansaço",
        start=2.0,
    )

    items = verify._junction_text_repetitions(
        [left, right],
        _junction_mapping(left, right),
    )

    assert any(
        item.get("kind") == "junction_retake"
        and item.get("clip_ids") == [98, 101]
        for item in items
    )


def test_v42_trailing_preposition_trims_last_word() -> None:
    clip = _drop_clip(
        31,
        "copiar, colar, rodar e revisar no...",
        start=0.0,
    )
    following = _drop_clip(32, "próximo passo", start=2.2)
    rms = np.full(600, -20.0, dtype=np.float64)

    residuals = _gate([clip, following], rms_db_10ms=rms)
    item = next(
        residual
        for residual in residuals
        if residual.kind == "aborted_clip"
        and residual.sentence_ids[0] == 31
    )

    assert item.suggested_action == {
        "clip_id": 31,
        "trim_end_before_word_index": len(clip.words) - 1,
        "expected_end_before_word": "no...",
        "force": True,
    }


def test_v42_force_only_without_safe_valley() -> None:
    clip = models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=models.seconds_to_samples(1.0),
        text="um dois",
        words=[
            models.Word(
                index=0,
                text="um",
                start_sample=models.seconds_to_samples(0.0),
                end_sample=models.seconds_to_samples(0.2),
            ),
            models.Word(
                index=1,
                text="dois",
                start_sample=models.seconds_to_samples(0.4),
                end_sample=models.seconds_to_samples(0.6),
            ),
        ],
    )
    action = {
        "clip_id": 1,
        "trim_end_before_word_index": 1,
        "expected_end_before_word": "dois",
    }
    safe_rms = np.full(100, -20.0, dtype=np.float64)
    safe_rms[22:38] = -70.0
    flat_rms = np.full(100, -20.0, dtype=np.float64)

    safe = planner._ensure_trim_force(
        dict(action),
        clip,
        safe_rms,
    )
    flat = planner._ensure_trim_force(
        dict(action),
        clip,
        flat_rms,
    )

    assert "force" not in safe
    assert flat["force"] is True
