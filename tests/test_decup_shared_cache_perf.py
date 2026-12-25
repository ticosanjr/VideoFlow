"""Fase 5: cache compartilhado de ASR e caches incrementais de decupagem."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from vf_cut import aligner as cut_aligner
from vf_cut import asr as cut_asr
from vf_cut import models as cut_models
from vf_cut import planner as cut_planner
from vf_cut import verify as cut_verify
from vf_decup import asr as decup_asr
from vf_decup import models as decup_models
from vf_decup import verify as decup_verify
from vf_orchestrator.models import StudioRunSpec
from vf_orchestrator.runner import StudioRunner

from vf_core.cli_bridge import WorkerBridgeError
from vf_core.video_cache import (
    load_shared_asr_cache,
    shared_asr_cache_path,
)

ROOT = Path(__file__).resolve().parents[1]


def _video_bytes(tmp_path: Path, name: str = "video.mp4") -> Path:
    path = tmp_path / name
    path.write_bytes(f"video bytes {name}".encode())
    return path


class _CutFakeModel:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        del kwargs
        self.calls += 1
        words = [
            SimpleNamespace(
                word="ola",
                start=0.30,
                end=0.60,
                probability=0.9,
            ),
            SimpleNamespace(
                word="mundo",
                start=0.70,
                end=1.00,
                probability=0.9,
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=1.2,
            text="ola mundo",
            words=words,
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )
        return [segment], info


class _DecupFakeModel:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        del kwargs
        self.calls += 1
        words = [
            SimpleNamespace(
                word="alpha",
                start=0.10,
                end=0.50,
                probability=0.9,
            ),
            SimpleNamespace(
                word="beta",
                start=0.60,
                end=1.00,
                probability=0.9,
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=1.2,
            text="alpha beta",
            words=words,
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(
            language="pt",
            language_probability=0.95,
            duration=audio.size / 16000.0,
        )
        return [segment], info


def test_shared_asr_cache_cross_engine_single_asr_call_and_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_STUDIO_VIDEO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    shared_root = tmp_path / "shared_cache"
    monkeypatch.setenv("VF_SHARED_CACHE_DIR", str(shared_root))
    video = _video_bytes(tmp_path)
    audio = np.zeros(cut_asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)

    cut_model = _CutFakeModel()
    cut_factory_calls: list[object] = []

    def cut_factory(*args: object, **kwargs: object) -> _CutFakeModel:
        cut_factory_calls.append((args, kwargs))
        return cut_model

    clip = cut_models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=2 * cut_models.SAMPLE_RATE,
        text="",
        words=[],
        vad_speech_prob=1.0,
        peak_db=-20.0,
    )
    cut_result = cut_asr.transcribe_clips(
        [clip],
        audio,
        language="pt",
        model_size="tiny",
        glossary=["OpenCode"],
        topic="",
        video_path=str(video),
        model_factory=cut_factory,
    )
    assert len(cut_factory_calls) == 1
    assert cut_model.calls == 1
    assert [word.text for word in cut_result.clips[0].words] == [
        "ola",
        "mundo",
    ]
    cache_path = shared_asr_cache_path(video, "tiny", "pt")
    assert cache_path.is_file()
    assert shared_root.resolve() in cache_path.resolve().parents
    renamed = tmp_path / "same_bytes_different_name.mp4"
    renamed.write_bytes(video.read_bytes())
    assert shared_asr_cache_path(renamed, "tiny", "pt") == cache_path
    assert (
        load_shared_asr_cache(
            renamed,
            "tiny",
            "pt",
            glossary=["OpenCode"],
        )
        is not None
    )

    def fail_factory(*args: object, **kwargs: object) -> object:
        raise AssertionError("Whisper must not be loaded on cache hit")

    def fail_vad(*args: object, **kwargs: object) -> object:
        raise AssertionError("VAD must not run on cache hit")

    decup_result = decup_asr.transcribe_audio_batched(
        audio,
        rms,
        language="pt",
        model_size="tiny",
        glossary=["OpenCode"],
        topic="",
        vad_probs_fn=fail_vad,
        model_factory=fail_factory,
        video_path=str(video),
    )
    assert [word.text for word in decup_result.words] == ["ola", "mundo"]

    cache_path.write_text("{corrompido", encoding="utf-8")
    decup_model = _DecupFakeModel()
    decup_factory_calls: list[object] = []

    def decup_factory(*args: object, **kwargs: object) -> _DecupFakeModel:
        decup_factory_calls.append((args, kwargs))
        return decup_model

    repaired = decup_asr.transcribe_audio_batched(
        audio,
        rms,
        language="pt",
        model_size="tiny",
        glossary=["OpenCode"],
        topic="",
        vad_probs_fn=lambda _audio: np.ones(200),
        model_factory=decup_factory,
        video_path=str(video),
    )
    assert len(decup_factory_calls) == 1
    assert decup_model.calls >= 1
    assert [word.text for word in repaired.words] == ["alpha", "beta"]
    assert json.loads(cache_path.read_text(encoding="utf-8"))["words"]

    cut_from_decup = cut_asr.transcribe_clips(
        [clip],
        audio,
        language="pt",
        model_size="tiny",
        glossary=["OpenCode"],
        topic="",
        video_path=str(video),
        model_factory=fail_factory,
    )
    assert [word.text for word in cut_from_decup.clips[0].words] == [
        "alpha",
        "beta",
    ]

    assert (
        load_shared_asr_cache(
            video,
            "tiny",
            "pt",
            glossary=["OpenCode"],
        )
        is not None
    )
    assert (
        load_shared_asr_cache(
            video,
            "tiny",
            "pt",
            glossary=["Outro"],
        )
        is None
    )
    assert load_shared_asr_cache(video, "base", "pt") is None
    assert load_shared_asr_cache(video, "tiny", "en") is None
    changed = video.read_bytes() + b"x"
    video.write_bytes(changed)
    assert (
        load_shared_asr_cache(
            video,
            "tiny",
            "pt",
            glossary=["Outro"],
        )
        is None
    )


def test_shared_asr_cache_prompt_change_invalidates_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_STUDIO_VIDEO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    shared_root = tmp_path / "shared_prompt"
    monkeypatch.setenv("VF_SHARED_CACHE_DIR", str(shared_root))
    video = _video_bytes(tmp_path, "prompt_video.mp4")
    audio = np.zeros(cut_asr.ASR_SAMPLE_RATE * 2, dtype=np.float32)
    rms = np.full(200, -20.0, dtype=np.float64)
    clip = cut_models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=2 * cut_models.SAMPLE_RATE,
        text="",
        words=[],
        vad_speech_prob=1.0,
        peak_db=-20.0,
    )
    cut_asr.transcribe_clips(
        [clip],
        audio,
        language="pt",
        model_size="tiny",
        glossary=[],
        topic="",
        video_path=str(video),
        model_factory=lambda *_args, **_kwargs: _CutFakeModel(),
    )
    assert (
        load_shared_asr_cache(video, "tiny", "pt")
        is not None
    )
    decup_model = _DecupFakeModel()
    factory_calls: list[object] = []

    def factory(*args: object, **kwargs: object) -> _DecupFakeModel:
        factory_calls.append((args, kwargs))
        return decup_model

    result = decup_asr.transcribe_audio_batched(
        audio,
        rms,
        language="pt",
        model_size="tiny",
        glossary=[],
        topic="",
        initial_prompt="prompt diferente",
        vad_probs_fn=lambda _audio: np.ones(200),
        model_factory=factory,
        video_path=str(video),
    )
    assert len(factory_calls) == 1
    assert [word.text for word in result.words] == ["alpha", "beta"]


def test_orchestrator_propagates_shared_cache_dir_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_STUDIO_VIDEO_CACHE_DIR", raising=False)
    monkeypatch.delenv("VF_SHARED_CACHE_DIR", raising=False)
    video = _video_bytes(tmp_path)
    shared = tmp_path / "shared_orchestrator"
    studio = StudioRunner(workspace_root=ROOT)
    spec = StudioRunSpec(
        inputs=[str(video)],
        shared_cache_dir=str(shared),
        stages=["decup"],
    )
    with studio._vault_env_scope(spec):
        env = studio._vault_env_extra
        assert env is not None
        assert env["VF_STUDIO_VIDEO_CACHE_DIR"] == str(shared.resolve())
        assert env["VF_SHARED_CACHE_DIR"] == str(shared.resolve())
    assert studio._vault_env_extra is None

    with studio._decup_cache_env_scope(None, video=video) as resolved:
        assert resolved == str(video.resolve().parent / "_vf_cache")
        env = studio._vault_env_extra
        assert env is not None
        assert env["VF_STUDIO_VIDEO_CACHE_DIR"] == resolved
    with studio._decup_cache_env_scope(shared, video=video) as resolved:
        assert resolved == str(shared.resolve())
        env = studio._vault_env_extra
        assert env is not None
        assert env["VF_SHARED_CACHE_DIR"] == str(shared.resolve())

    captured_envs: list[dict[str, str]] = []

    class _FailingWorker:
        def __call__(self, command, **kwargs):
            del command
            captured_envs.append(dict(kwargs.get("env_extra") or {}))
            raise WorkerBridgeError("simulated", returncode=1, stderr_tail="x")

    compare_studio = StudioRunner(
        workspace_root=ROOT,
        worker_runner=_FailingWorker(),
        timeout_sec=5.0,
    )
    payload = compare_studio.compare_decup(
        video,
        tmp_path / "compare_out",
        shared_cache_dir=shared,
    )
    assert payload["shared_cache_dir"] == str(shared.resolve())
    assert len(captured_envs) == 2
    assert all(
        env.get("VF_STUDIO_VIDEO_CACHE_DIR") == str(shared.resolve())
        and env.get("VF_SHARED_CACHE_DIR") == str(shared.resolve())
        for env in captured_envs
    )


def test_vf_cut_alignment_cache_reuses_unchanged_and_invalidates_changed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []

    def fake_align(clip: cut_models.AtomicClip, audio: np.ndarray, **kwargs: object):
        del audio, kwargs
        calls.append(clip.clip_id)
        return [word.model_copy() for word in clip.words]

    monkeypatch.setattr(cut_aligner, "align_clip_words", fake_align)

    def clip(clip_id: int, start: float, end: float, text: str):
        words = [
            cut_models.Word(
                index=index,
                text=token,
                start_sample=cut_models.seconds_to_samples(
                    start + index * ((end - start) / len(text.split()))
                ),
                end_sample=cut_models.seconds_to_samples(
                    start + (index + 1) * ((end - start) / len(text.split()))
                ),
            )
            for index, token in enumerate(text.split())
        ]
        return cut_models.AtomicClip(
            clip_id=clip_id,
            start_sample=cut_models.seconds_to_samples(start),
            end_sample=cut_models.seconds_to_samples(end),
            text=text,
            words=words,
        )

    first = clip(1, 0.0, 1.0, "alfa beta")
    second = clip(2, 1.0, 2.0, "gama delta")
    audio = np.zeros(3 * cut_models.SAMPLE_RATE, dtype=np.float32)
    loader_calls: list[str] = []

    def loader(model_id: str, device: str):
        loader_calls.append(f"{model_id}:{device}")
        return object(), object()

    result, aligned_ids, error = cut_aligner.align_clips_for_trims(
        [first, second],
        {1, 2},
        audio,
        tmp_path,
        language="pt",
        model_loader=loader,
        write_cache=True,
    )
    assert error is None
    assert aligned_ids == [1, 2]
    assert calls == [1, 2]
    assert len(loader_calls) == 1
    assert (tmp_path / "aligned_words.json").is_file()

    cached, cached_ids, cached_error = cut_aligner.align_clips_for_trims(
        [first, second],
        {1, 2},
        audio,
        tmp_path,
        language="pt",
        model_loader=loader,
        write_cache=True,
    )
    assert cached_error is None
    assert cached_ids == [1, 2]
    assert calls == [1, 2]
    assert len(loader_calls) == 1
    assert [item.words for item in cached] == [item.words for item in result]

    changed_second = second.model_copy(
        update={"end_sample": second.end_sample - 1000}
    )
    _, changed_ids, changed_error = cut_aligner.align_clips_for_trims(
        [first, changed_second],
        {1, 2},
        audio,
        tmp_path,
        language="pt",
        model_loader=loader,
        write_cache=True,
    )
    assert changed_error is None
    assert changed_ids == [1, 2]
    assert calls == [1, 2, 2]

    (tmp_path / "aligned_words.json").write_text(
        "{corrompido",
        encoding="utf-8",
    )
    rebuilt, rebuilt_ids, rebuilt_error = cut_aligner.align_clips_for_trims(
        [first, second],
        {1, 2},
        audio,
        tmp_path,
        language="pt",
        model_loader=loader,
        write_cache=True,
    )
    assert rebuilt_error is None
    assert rebuilt_ids == [1, 2]
    assert calls == [1, 2, 2, 1, 2]
    assert rebuilt
    assert json.loads(
        (tmp_path / "aligned_words.json").read_text(encoding="utf-8")
    )["entries"]


class _CountingCutVerifyModel:
    def __init__(self) -> None:
        self.calls = 0

    def transcribe(self, audio: np.ndarray, **kwargs: object):
        del kwargs
        self.calls += 1
        segment = SimpleNamespace(
            start=0.0,
            end=0.2,
            text="ola ola",
            words=[
                SimpleNamespace(
                    word="ola",
                    start=0.0,
                    end=0.1,
                    probability=0.9,
                ),
                SimpleNamespace(
                    word="ola",
                    start=0.11,
                    end=0.2,
                    probability=0.9,
                ),
            ],
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(
            language="pt",
            language_probability=0.9,
            duration=audio.size / 16000.0,
        )
        return iter([segment]), info


def _cut_verify_plan(tmp_path: Path, *, altered: bool) -> cut_models.CutPlan:
    source = tmp_path / "cut_source.mp4"
    source.write_bytes(b"cut verify fixture")
    media = cut_models.MediaInfo(
        path=str(source),
        duration_sec=75.0,
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        sample_rate=48000,
        channels=2,
        total_frames=2250,
        has_audio=True,
    )
    clip = cut_models.AtomicClip(
        clip_id=1,
        start_sample=0,
        end_sample=cut_models.seconds_to_samples(4.0),
        text="fala inicial aqui",
        words=[
            cut_models.Word(
                index=0,
                text="fala",
                start_sample=0,
                end_sample=cut_models.seconds_to_samples(1.0),
            )
        ],
    )
    base = cut_planner.build_plan(
        media=media,
        clips=[clip],
        rms_db_10ms=np.full(400, -20.0, dtype=np.float64),
    )

    def segment(start: float, end: float, timeline: float) -> cut_models.CutSegment:
        duration = end - start
        return cut_models.CutSegment(
            clip_id="1",
            source_in_frame=int(round(start * 30)),
            source_out_frame=int(round(end * 30)),
            timeline_in_frame=int(round(timeline * 30)),
            timeline_out_frame=int(round((timeline + duration) * 30)),
            audio_source_in_sample=cut_models.seconds_to_samples(start),
            audio_source_out_sample=cut_models.seconds_to_samples(end),
            audio_timeline_in_sample=cut_models.seconds_to_samples(timeline),
            audio_timeline_out_sample=cut_models.seconds_to_samples(
                timeline + duration
            ),
            fade_in_samples=0,
            fade_out_samples=0,
            first_word_start_sample=cut_models.seconds_to_samples(start),
            last_word_end_sample=cut_models.seconds_to_samples(end) - 1,
        )

    segments = [
        segment(0.0, 25.0, 0.0),
        segment(25.0, 50.0, 25.0),
        segment(52.0 if altered else 50.0, 75.0, 50.0),
    ]
    return base.model_copy(update={"segments": segments})


def test_vf_cut_verify_reuses_unchanged_windows_on_plan_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cut_verify, "detect_cuda_available", lambda: False)
    model = _CountingCutVerifyModel()
    factory = lambda *_args, **_kwargs: model  # noqa: E731
    audio = np.full(75 * 16000, 0.05, dtype=np.float32)
    work = tmp_path / "cut_verify_work"

    first = cut_verify.run_read_only_verify(
        _cut_verify_plan(tmp_path, altered=False),
        [],
        audio,
        work,
        model_factory=factory,
    )
    assert first.incremental_chunks_transcribed == 3
    assert first.incremental_chunks_reused == 0
    assert model.calls == 3
    assert (work / "verify_window_cache.json").is_file()
    assert (work / "verify_chunk_cache.json").is_file()

    second = cut_verify.run_read_only_verify(
        _cut_verify_plan(tmp_path, altered=True),
        [],
        audio,
        work,
        model_factory=factory,
    )
    assert second.incremental_chunks_reused == 1
    assert second.incremental_chunks_transcribed == 2
    assert model.calls == 5


def _decup_media(tmp_path: Path) -> decup_models.MediaInfo:
    source = tmp_path / "decup_source.mp4"
    source.write_bytes(b"decup verify fixture")
    return decup_models.MediaInfo(
        path=str(source),
        duration_sec=60.0,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        sample_rate=decup_models.SAMPLE_RATE,
        channels=2,
        total_frames=1800,
        has_audio=True,
        audio_duration_samples=decup_models.seconds_to_samples(60.0),
    )


def _decup_segment(
    media: decup_models.MediaInfo,
    clip_id: str,
    source_in_frame: int,
    source_out_frame: int,
    timeline_in_frame: int,
    timeline_out_frame: int,
) -> decup_models.CutSegment:
    def sample(frame: int) -> int:
        return decup_models.frame_to_sample(
            frame,
            media.fps_num,
            media.fps_den,
        )

    return decup_models.CutSegment(
        clip_id=clip_id,
        source_in_frame=source_in_frame,
        source_out_frame=source_out_frame,
        timeline_in_frame=timeline_in_frame,
        timeline_out_frame=timeline_out_frame,
        audio_source_in_sample=sample(source_in_frame),
        audio_source_out_sample=sample(source_out_frame),
        audio_timeline_in_sample=sample(timeline_in_frame),
        audio_timeline_out_sample=sample(timeline_out_frame),
        fade_in_samples=0,
        fade_out_samples=0,
        first_word_start_sample=sample(source_in_frame),
        last_word_end_sample=sample(source_out_frame) - 1,
        applied_join_in="hard",
    )


def _decup_verify_plan(
    tmp_path: Path,
    *,
    altered_third: bool = False,
) -> decup_models.CutPlan:
    media = _decup_media(tmp_path)
    segments = [
        _decup_segment(media, "s1", 0, 300, 0, 300),
        _decup_segment(media, "s2", 600, 900, 300, 600),
        _decup_segment(
            media,
            "s3",
            330 if altered_third else 300,
            630 if altered_third else 600,
            600,
            900,
        ),
    ]
    total_samples = decup_models.frame_to_sample(
        900,
        media.fps_num,
        media.fps_den,
    )
    risky_cuts = [
        decup_models.RiskyCut(
            clip_id=clip_id,
            edge="start",
            edit_sec=edit_sec,
            source_sec=edit_sec + 10.0,
            edge_db=-10.0,
            margin_above_floor_db=25.0,
            nearby_word="teste",
        )
        for clip_id, edit_sec in (("s2", 10.0), ("s3", 20.0))
    ]
    return decup_models.CutPlan(
        source_path=media.path,
        media=media,
        aggressiveness="tight",
        spacing=decup_models.resolve_spacing("tight"),
        cut_mode="hard",
        segments=segments,
        removed_segments=[],
        total_timeline_samples=total_samples,
        edited_duration_sec=total_samples / decup_models.SAMPLE_RATE,
        risky_cuts=risky_cuts,
    )


class _CountingDecupVerifyModel:
    def __init__(self) -> None:
        self.calls: list[np.ndarray] = []

    def transcribe(self, audio: np.ndarray, **_kwargs: object):
        self.calls.append(np.asarray(audio))
        words = [
            SimpleNamespace(
                word="casa",
                start=0.05,
                end=0.15,
                probability=0.9,
            ),
            SimpleNamespace(
                word="casa",
                start=0.20,
                end=0.30,
                probability=0.9,
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=0.4,
            text="casa casa",
            words=words,
            compression_ratio=1.0,
            no_speech_prob=0.0,
        )
        info = SimpleNamespace(language="pt", language_probability=0.9)
        return [segment], info


def test_vf_decup_verify_reuses_unchanged_windows_and_recovers_corruption(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(decup_verify, "detect_cuda_available", lambda: False)
    model = _CountingDecupVerifyModel()
    factory = lambda *_args, **_kwargs: model  # noqa: E731
    rng = np.random.default_rng(42)
    audio = rng.normal(0.0, 0.05, size=60 * 16000).astype(np.float32)
    work = tmp_path / "decup_verify_work"

    first_plan = _decup_verify_plan(tmp_path, altered_third=False)
    graph = decup_models.WordGraph(
        duration_samples=first_plan.media.duration_samples,
        words=[],
        clips=[],
    )
    first = decup_verify.run_read_only_verify(
        first_plan,
        graph,
        audio,
        work,
        model_factory=factory,
    )
    assert first.incremental_chunks_transcribed == 2
    assert first.incremental_chunks_reused == 0
    assert len(model.calls) == 2
    assert (work / "verify_window_cache.json").is_file()
    assert (work / "verify_chunks_cache.json").is_file()
    assert (work / "verify_chunk_cache.json").is_file()

    second_plan = _decup_verify_plan(tmp_path, altered_third=True)
    second = decup_verify.run_read_only_verify(
        second_plan,
        graph,
        audio,
        work,
        force_verify=True,
        model_factory=factory,
    )
    assert second.incremental_chunks_reused == 1
    assert second.incremental_chunks_transcribed == 1
    assert len(model.calls) == 3

    (work / "verify_window_cache.json").write_text(
        "{corrompido",
        encoding="utf-8",
    )
    recovered = decup_verify.run_read_only_verify(
        second_plan,
        graph,
        audio,
        work,
        force_verify=True,
        model_factory=factory,
    )
    assert recovered.incremental_chunks_transcribed == 2
    assert recovered.incremental_chunks_reused == 0
    assert len(model.calls) == 5
    repaired = json.loads(
        (work / "verify_window_cache.json").read_text(encoding="utf-8")
    )
    assert repaired["windows"]
    for entry in repaired["windows"].values():
        assert entry["model_name"] == "large-v3"
        assert len(entry["audio_sha_prefix"]) == 16
        assert entry["end_sample"] > entry["start_sample"]

    (work / "verify_chunk_cache.json").write_text(
        "{corrompido",
        encoding="utf-8",
    )
    rebuilt = decup_verify.run_read_only_verify(
        second_plan,
        graph,
        audio,
        work,
        force_verify=True,
        model_factory=factory,
    )
    assert rebuilt.incremental_chunks_transcribed == 2
    assert rebuilt.incremental_chunks_reused == 0
    assert len(model.calls) == 7
    assert json.loads(
        (work / "verify_chunk_cache.json").read_text(encoding="utf-8")
    )["chunks"]
