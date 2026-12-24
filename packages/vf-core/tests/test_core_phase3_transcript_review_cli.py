from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import vf_core
from vf_core.contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    ReviewItem,
    read_json_model,
    write_json_atomic,
)
from vf_core.ffmpeg import CoreMediaError, find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import compile_kdenlive_project
from vf_core.review import build_review_html, build_transcript_check_html
from vf_core.transcript import (
    discover_transcript_path,
    resolve_transcript,
)

ROOT = Path(__file__).resolve().parents[1]


def _make_mp4(
    tmp_path: Path,
    *,
    name: str = "source.mp4",
    audio: bool = True,
) -> Path:
    ffmpeg = find_ffmpeg()
    output = tmp_path / name
    command = [
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=size=320x180:rate=30:duration=1",
    ]
    if audio:
        command += [
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1",
        ]
    command += [
        "-t",
        "1",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
    ]
    if audio:
        command += [
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
        ]
    command.append(str(output))
    run_ffmpeg_safe(command, timeout=60.0, stage="test_mp4")
    return output


def _transcript(video: Path, *, text: str = "ola mundo") -> EditedTranscript:
    words = [
        EditedWord(
            word="ola",
            edited_start_sec=0.0,
            edited_end_sec=0.5,
            source_start_sec=0.0,
            source_end_sec=0.5,
            clip_id="1",
            prob=0.9,
        ),
        EditedWord(
            word="mundo",
            edited_start_sec=0.5,
            edited_end_sec=1.0,
            source_start_sec=0.5,
            source_end_sec=1.0,
            clip_id="1",
            prob=0.8,
        ),
    ]
    sentence = EditedSentence(
        id=0,
        clip_id="1",
        edited_start_sec=0.0,
        edited_end_sec=1.0,
        source_start_sec=0.0,
        source_end_sec=1.0,
        text=text,
        words=words,
    )
    return EditedTranscript(
        source_video=str(video.resolve()),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=1.0,
        sentences=[sentence],
    )


def test_discover_transcript_path_precedence(tmp_path: Path) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    specific = tmp_path / "clip_edited_transcript.json"
    generic = tmp_path / "edited_transcript.json"
    work = tmp_path / "work" / "edited_transcript.json"
    work.parent.mkdir()
    for path in (work, generic, specific):
        path.write_text("{}", encoding="utf-8")

    assert discover_transcript_path(video) == specific.resolve()
    specific.unlink()
    assert discover_transcript_path(video) == generic.resolve()
    generic.unlink()
    assert discover_transcript_path(video) == work.resolve()
    work.unlink()
    assert discover_transcript_path(video) is None

    explicit = tmp_path / "explicit.json"
    explicit.write_text("{}", encoding="utf-8")
    assert discover_transcript_path(video, explicit) == explicit.resolve()
    with pytest.raises(FileNotFoundError, match="transcript_not_found"):
        discover_transcript_path(video, tmp_path / "missing.json")


def test_resolve_transcript_uses_existing_json(
    tmp_path: Path,
) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    transcript = _transcript(video)
    path = tmp_path / "clip_edited_transcript.json"
    write_json_atomic(path, transcript)

    def unexpected_factory() -> object:
        raise AssertionError("ASR must not be called")

    resolved, found = resolve_transcript(
        video,
        model_factory=unexpected_factory,
    )
    assert resolved == transcript
    assert found == path.resolve()


def test_resolve_transcript_error_contracts(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="video_not_found"):
        resolve_transcript(tmp_path / "missing.mp4")

    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video")
    invalid = tmp_path / "clip_edited_transcript.json"
    invalid.write_text('{"source_video": "x"}', encoding="utf-8")
    with pytest.raises(ValueError, match="invalid_transcript_schema"):
        resolve_transcript(video)

    invalid.unlink()
    with pytest.raises(FileNotFoundError, match="transcript_not_found"):
        resolve_transcript(video, allow_fallback_asr=False)


class _FakeModel:
    def __init__(self) -> None:
        self.kwargs: dict[str, object] = {}

    def transcribe(
        self,
        audio_path: str,
        **kwargs: object,
    ) -> tuple[list[object], object]:
        assert Path(audio_path).is_file()
        self.kwargs = kwargs
        words = [
            SimpleNamespace(
                word="ola",
                start=0.0,
                end=0.6,
                probability=0.9,
            ),
            SimpleNamespace(
                word="mundo",
                start=0.4,
                end=0.9,
                probability=None,
            ),
        ]
        segment = SimpleNamespace(
            start=0.0,
            end=1.0,
            text="ola mundo",
            words=words,
        )
        return [segment], SimpleNamespace(language="pt")


def test_resolve_transcript_fallback_is_monotonic(
    tmp_path: Path,
) -> None:
    video = _make_mp4(tmp_path)
    model = _FakeModel()
    work = tmp_path / "work"
    transcript, path = resolve_transcript(
        video,
        work_dir=work,
        glossary=["OpenCode", "Kdenlive"],
        model_factory=lambda: model,
    )
    assert transcript.origin == "fallback_asr"
    assert path == (work / "source_edited_transcript.json").resolve()
    assert read_json_model(path, EditedTranscript) == transcript
    assert model.kwargs["language"] == "pt"
    assert model.kwargs["initial_prompt"] == "OpenCode, Kdenlive"

    words = transcript.sentences[0].words
    assert [word.word for word in words] == ["ola", "mundo"]
    assert words[0].edited_end_sec <= words[1].edited_start_sec
    assert words[-1].edited_end_sec <= transcript.edited_duration_sec
    assert words[1].prob == 1.0


def test_resolve_transcript_asr_and_audio_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with_audio = _make_mp4(tmp_path, name="with_audio.mp4")
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    with pytest.raises(RuntimeError, match="asr_dependency_missing"):
        resolve_transcript(
            with_audio,
            work_dir=tmp_path / "work_a",
            allow_fallback_asr=True,
        )

    silent = _make_mp4(tmp_path, name="silent.mp4", audio=False)
    with pytest.raises(CoreMediaError) as error:
        resolve_transcript(
            silent,
            work_dir=tmp_path / "work_b",
            model_factory=lambda: _FakeModel(),
        )
    assert error.value.code == "no_audio_stream"


def test_review_html_escapes_and_validates(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (project / "clip.mp4").write_bytes(b"video")
    (project / "audio.wav").write_bytes(b"audio")
    (project / "image.png").write_bytes(b"image")
    items = [
        ReviewItem(
            asset_id="clip_1",
            kind="video",
            local_path="clip.mp4",
            start_sec=0.0,
            end_sec=5.0,
            title="<script>alert(1)</script>",
            spoken_context="<img onerror=alert(1)>",
            license="CC-BY",
            provider="local",
        ),
        ReviewItem(
            asset_id="audio_1",
            kind="audio",
            local_path="audio.wav",
            start_sec=5.0,
            end_sec=8.0,
            title="Trilha",
        ),
        ReviewItem(
            asset_id="image_1",
            kind="image",
            local_path="image.png",
            start_sec=8.0,
            end_sec=10.0,
            title="Imagem",
        ),
    ]
    output = build_review_html(project, items)
    text = output.read_text(encoding="utf-8")
    assert output == project / "review.html"
    assert "<video" in text
    assert "<audio" in text
    assert "<img" in text
    assert "00:00–00:05" in text
    assert "Copiar Decisões (JSON)" in text
    assert "decision-fallback" in text
    assert "Aprovar" in text
    assert "Rejeitar" in text
    assert "http://" not in text
    assert "https://" not in text
    assert "<script>alert(1)</script>" not in text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text
    assert "&lt;img onerror" in text

    with pytest.raises(FileNotFoundError, match="asset_missing"):
        build_review_html(
            project,
            [
                ReviewItem(
                    asset_id="missing",
                    kind="video",
                    local_path="missing.mp4",
                    start_sec=0.0,
                    end_sec=1.0,
                )
            ],
        )


def test_review_html_uses_file_uri_on_cross_drive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    clip = project / "clip.mp4"
    clip.write_bytes(b"video")

    import vf_core.review as review_module

    def _raise_relpath(*args: object, **kwargs: object) -> str:
        raise ValueError("different drives")

    monkeypatch.setattr(review_module.os.path, "relpath", _raise_relpath)
    output = build_review_html(
        project,
        [
            ReviewItem(
                asset_id="clip",
                kind="video",
                local_path="clip.mp4",
                start_sec=0.0,
                end_sec=1.0,
            )
        ],
    )
    text = output.read_text(encoding="utf-8")
    assert clip.resolve().as_uri() in text


def test_transcript_check_html_is_clickable_and_escaped(
    tmp_path: Path,
) -> None:
    video = _make_mp4(tmp_path)
    transcript = _transcript(
        video,
        text="ola </script><img onerror=alert(1)>",
    )
    transcript_path = tmp_path / "source_edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    output = tmp_path / "checks" / "transcript_check.html"
    result = build_transcript_check_html(
        video,
        transcript_path,
        output,
    )
    text = result.read_text(encoding="utf-8")
    assert result == output
    assert 'id="player"' in text
    assert 'data-start="0.0"' in text
    assert 'data-end="1.0"' in text
    assert "player.currentTime" in text
    assert "timeupdate" in text
    assert "</script><img" not in text
    assert "&lt;/script&gt;" in text


def test_public_api_reexports() -> None:
    assert callable(vf_core.resolve_transcript)
    assert callable(vf_core.build_review_html)
    assert callable(vf_core.build_transcript_check_html)
    assert callable(vf_core.compile_kdenlive_project)
    assert callable(vf_core.validate_kdenlive_file)
    assert callable(vf_core.render_kdenlive_mp4)


def test_cli_health_and_check_transcript(
    tmp_path: Path,
) -> None:
    health = subprocess.run(
        ["uv", "run", "vf-core", "health"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert health.returncode == 0, health.stderr
    health_payload = json.loads(health.stdout)
    assert health_payload["ok"] is True
    assert health_payload["version"] == "1.20.0"
    assert health_payload["ffmpeg"]
    assert "melt_path" in health_payload
    assert "melt_ok" in health_payload
    assert isinstance(health_payload["asr_available"], bool)

    video = _make_mp4(tmp_path)
    transcript = _transcript(video)
    transcript_path = tmp_path / "source_edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    output = tmp_path / "transcript_check.html"
    check = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "check-transcript",
            str(video),
            "--transcript",
            str(transcript_path),
            "--out",
            str(output),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert check.returncode == 0, check.stderr
    payload = json.loads(check.stdout)
    assert payload["ok"] is True
    assert payload["sentence_count"] == 1
    assert payload["word_count"] == 2
    assert Path(payload["html_path"]).is_file()


def test_cli_check_transcript_error_code(tmp_path: Path) -> None:
    video = _make_mp4(tmp_path)
    result = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "check-transcript",
            str(video),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode != 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error_code"] == "transcript_not_found"


def test_cli_render_kdenlive_invalid_project(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            "uv",
            "run",
            "vf-core",
            "render-kdenlive",
            str(tmp_path / "missing.kdenlive"),
            str(tmp_path / "output.mp4"),
            "--cpu",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode != 0
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error_code"] == "invalid_kdenlive_file"


def test_compile_helper_is_importable_and_callable(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveProjectSpec,
        KdenliveTrackSpec,
    )

    spec = KdenliveProjectSpec(
        profile=KdenliveProfile(
            width=320,
            height=180,
            fps_num=30,
            fps_den=1,
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source),
                kind="video",
                duration_frames=30,
            )
        ],
        tracks=[
            KdenliveTrackSpec(
                name="A1",
                kind="audio",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=30,
                    )
                ],
            ),
            KdenliveTrackSpec(
                name="V1",
                kind="video",
                clips=[
                    KdenliveClipItem(
                        asset_id="source",
                        timeline_in_frame=0,
                        source_in_frame=0,
                        duration_frames=30,
                    )
                ],
            ),
        ],
    )
    output = compile_kdenlive_project(
        spec,
        tmp_path / "project.kdenlive",
    )
    assert output.is_file()


def _word_at(text: str, start: float, end: float) -> EditedWord:
    return EditedWord(
        word=text,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start + 10.0,
        source_end_sec=end + 10.0,
    )


def _bus_transcript(video: Path) -> EditedTranscript:
    s0 = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=3.0,
        source_start_sec=10.0,
        source_end_sec=13.0,
        text="a inteligência artificial transforma o trabalho",
        words=[
            _word_at("a", 0.0, 0.3),
            _word_at("inteligência", 0.3, 1.2),
            _word_at("artificial", 1.2, 2.0),
            _word_at("transforma", 2.0, 2.6),
            _word_at("o", 2.6, 2.8),
            _word_at("trabalho", 2.8, 3.0),
        ],
    )
    s1 = EditedSentence(
        id=1,
        edited_start_sec=3.0,
        edited_end_sec=5.0,
        source_start_sec=13.0,
        source_end_sec=15.0,
        text="de novo a inteligência artificial aparece aqui",
        words=[
            _word_at("de", 3.0, 3.3),
            _word_at("novo", 3.3, 3.7),
            _word_at("a", 3.7, 3.9),
            _word_at("inteligência", 3.9, 4.6),
            _word_at("artificial", 4.6, 5.0),
        ],
    )
    return EditedTranscript(
        source_video=str(video.resolve()),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=5.0,
        sentences=[s0, s1],
    )


def test_locate_phrase_single_and_phrase(tmp_path: Path) -> None:
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    transcript = _bus_transcript(video)
    single = locate_phrase(transcript, "transforma")
    assert len(single) == 1
    assert single[0].start_sec == 2.0
    assert single[0].end_sec == 2.6
    phrase = locate_phrase(transcript, "inteligência artificial transforma o")
    assert len(phrase) == 1
    assert phrase[0].word_start_index == 1
    assert phrase[0].word_end_index == 4
    assert phrase[0].matched_text == ("inteligência artificial transforma o")
    assert phrase[0].source_start_sec == 10.3


def test_locate_phrase_cross_sentence_and_near(tmp_path: Path) -> None:
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    transcript = _bus_transcript(video)
    cross = locate_phrase(transcript, "trabalho de novo")
    assert len(cross) == 1
    assert cross[0].start_sec == 2.8
    assert cross[0].end_sec == 3.7
    both = locate_phrase(transcript, "inteligência artificial")
    assert len(both) == 2
    near = locate_phrase(transcript, "inteligência artificial", near_sec=4.5)
    assert near[0].start_sec == 3.9
    folded = locate_phrase(transcript, "INTELIGENCIA artificial")
    assert folded
    assert folded[0].score == 1.0


def test_locate_phrase_empty_and_missing(tmp_path: Path) -> None:
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    transcript = _bus_transcript(video)
    assert locate_phrase(transcript, "") == []
    assert locate_phrase(transcript, "...") == []
    assert locate_phrase(transcript, "xyzzy inexistente") == []


def test_locate_phrase_from_job_state_path(tmp_path: Path) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    transcript = _bus_transcript(video)
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    job = _JobState(
        job_id="job-bus",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        edited_transcript_path="edited_transcript.json",
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    matches = locate_phrase(job_path, "transforma")
    assert len(matches) == 1
    assert matches[0].start_sec == 2.0
    direct = locate_phrase(transcript_path, "transforma")
    assert len(direct) == 1


def test_render_compact_script_is_compact(tmp_path: Path) -> None:
    from vf_core.transcript import render_compact_script

    catchall = _bus_transcript(tmp_path / "source.mp4")
    script = render_compact_script(catchall)
    lines = script.splitlines()
    assert len(lines) == 2
    assert lines[0].startswith("[00:00]")
    assert "inteligência artificial" in lines[0]
    assert "0.3" not in script
    plain = render_compact_script(catchall, include_sentence_times=False)
    assert "[" not in plain


def test_sanitize_transcript_text_fixes_decimals_and_glossary(
    tmp_path: Path,
) -> None:
    from vf_core.transcript import sanitize_transcript_text

    words = [
        _word_at("o", 0.0, 0.2),
        _word_at("preço", 0.2, 0.5),
        _word_at("5", 0.5, 0.7),
        _word_at(".5", 0.7, 0.9),
        _word_at("e", 0.9, 1.0),
        _word_at("2", 1.0, 1.2),
        _word_at(",2%", 1.2, 1.5),
        _word_at(",", 1.5, 1.6),
        _word_at("disse", 1.6, 2.0),
        _word_at("antropic", 2.0, 2.6),
    ]
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=2.6,
        source_start_sec=10.0,
        source_end_sec=12.6,
        text="o preço 5 .5 e 2 ,2% , disse antropic",
        words=words,
    )
    original = EditedTranscript(
        source_video=str(tmp_path / "source.mp4"),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=2.6,
        sentences=[sentence],
    )
    cleaned = sanitize_transcript_text(original, glossary=["Anthropic"])
    texts = [word.word for word in cleaned.sentences[0].words]
    assert "5.5" in texts
    assert "2,2%," in texts
    assert "Anthropic" in texts
    assert "," not in texts
    assert cleaned.sentences[0].text == " ".join(texts)
    assert len(cleaned.sentences) == 1
    merged = cleaned.sentences[0].words[texts.index("5.5")]
    assert merged.edited_start_sec == 0.5
    assert merged.edited_end_sec == 0.9


def test_sanitize_transcript_text_multi_word_replacements(
    tmp_path: Path,
) -> None:
    from vf_core.transcript import sanitize_transcript_text

    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=1.2,
        source_start_sec=10.0,
        source_end_sec=11.2,
        text="Muse dá meta Agent Tab fim",
        words=[
            _word_at("Muse", 0.0, 0.2),
            _word_at("dá", 0.2, 0.4),
            _word_at("meta", 0.4, 0.6),
            _word_at("Agent", 0.6, 0.8),
            _word_at("Tab", 0.8, 1.0),
            _word_at("fim", 1.0, 1.2),
        ],
    )
    text_only = EditedSentence(
        id=1,
        edited_start_sec=1.2,
        edited_end_sec=2.0,
        source_start_sec=11.2,
        source_end_sec=12.0,
        text="Muse dá meta Agent Tab",
        words=[],
    )
    original = EditedTranscript(
        source_video=str(tmp_path / "source.mp4"),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=2.0,
        sentences=[sentence, text_only],
    )
    cleaned = sanitize_transcript_text(
        original,
        replacements={
            "Muse dá meta": "Muse da Meta",
            "Agent Tab": "AgentTab",
        },
    )
    first = cleaned.sentences[0]
    assert first.text == "Muse da Meta AgentTab fim"
    assert [word.word for word in first.words] == [
        "Muse",
        "da",
        "Meta",
        "AgentTab",
        "fim",
    ]
    assert first.words[0].edited_start_sec == pytest.approx(0.0)
    assert first.words[2].edited_end_sec == pytest.approx(0.6)
    agent = first.words[3]
    assert agent.edited_start_sec == pytest.approx(0.6)
    assert agent.edited_end_sec == pytest.approx(1.0)
    assert agent.source_start_sec == pytest.approx(10.6)
    assert agent.source_end_sec == pytest.approx(11.0)
    span = [(word.edited_start_sec, word.edited_end_sec) for word in first.words]
    assert all(start <= end for start, end in span)
    assert all(left[1] <= right[0] + 1e-6 for left, right in zip(span, span[1:], strict=False))
    assert cleaned.sentences[1].text == "Muse da Meta AgentTab"


def test_sanitize_transcript_text_decimal_safe_replacements(
    tmp_path: Path,
) -> None:
    from vf_core.transcript import _match_tokens, sanitize_transcript_text

    assert _match_tokens("BENT 4 .1") == ["bent", "4.1"]
    assert _match_tokens("BENT 4.1") == ["bent", "4.1"]

    def make_transcript(
        *,
        suffix: str,
        text: str,
        words: list[EditedWord],
        extra_sentence: EditedSentence | None = None,
    ) -> EditedTranscript:
        sentences = [
            EditedSentence(
                id=0,
                edited_start_sec=0.0,
                edited_end_sec=1.0,
                source_start_sec=10.0,
                source_end_sec=11.0,
                text=text,
                words=words,
            )
        ]
        if extra_sentence is not None:
            sentences.append(extra_sentence)
        return EditedTranscript(
            source_video=str(tmp_path / f"source_{suffix}.mp4"),
            fps_num=30,
            fps_den=1,
            width=320,
            height=180,
            edited_duration_sec=2.0,
            sentences=sentences,
        )

    split_words = [
        _word_at("BENT", 0.0, 0.3),
        _word_at("4", 0.3, 0.5),
        _word_at(".1", 0.5, 0.8),
    ]
    split_original = make_transcript(
        suffix="split",
        text="BENT 4 .1",
        words=split_words,
        extra_sentence=EditedSentence(
            id=1,
            edited_start_sec=1.0,
            edited_end_sec=2.0,
            source_start_sec=11.0,
            source_end_sec=12.0,
            text="BENT 4 .1",
            words=[],
        ),
    )
    split_cleaned = sanitize_transcript_text(
        split_original,
        replacements={"BENT 4 .1": "Bento 4.1"},
    )
    first = split_cleaned.sentences[0]
    assert first.text == "Bento 4.1"
    assert [word.word for word in first.words] == ["Bento", "4.1"]
    assert first.words[0].edited_start_sec == pytest.approx(0.0)
    assert first.words[1].edited_end_sec == pytest.approx(0.8)
    assert split_cleaned.sentences[1].text == "Bento 4.1"

    glued_words = [
        _word_at("BENT", 0.0, 0.3),
        _word_at("4.1", 0.3, 0.8),
    ]
    glued_original = make_transcript(
        suffix="glued",
        text="BENT 4.1",
        words=glued_words,
    )
    glued_cleaned = sanitize_transcript_text(
        glued_original,
        replacements={"BENT 4.1": "Bento 4.1"},
    )
    assert glued_cleaned.sentences[0].text == "Bento 4.1"
    assert [word.word for word in glued_cleaned.sentences[0].words] == ["Bento", "4.1"]


def test_cli_locate_phrase(tmp_path: Path) -> None:
    from vf_core.cli import main as cli_main

    video = tmp_path / "source.mp4"
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, _bus_transcript(video))
    assert (
        cli_main(
            [
                "locate-phrase",
                str(transcript_path),
                "transforma",
            ]
        )
        == 0
    )


def test_locate_phrase_which_source(tmp_path: Path) -> None:
    from vf_core.contracts import JobState as _JobState
    from vf_core.transcript import locate_phrase

    video = tmp_path / "source.mp4"
    edited = _bus_transcript(video)
    edited_path = tmp_path / "edited_transcript.json"
    write_json_atomic(edited_path, edited)
    source = _bus_transcript(video)
    source = source.model_copy(
        update={
            "sentences": [
                sentence.model_copy(
                    update={
                        "text": "fonte original aqui",
                        "words": [
                            word.model_copy(
                                update={
                                    "word": ("mudou" if word.word == "transforma" else word.word)
                                }
                            )
                            for word in sentence.words
                        ],
                    }
                )
                for sentence in source.sentences
            ]
        }
    )
    source_path = tmp_path / "source_transcript.json"
    write_json_atomic(source_path, source)
    job = _JobState(
        job_id="job-which",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        edited_transcript_path="edited_transcript.json",
        source_transcript_path="source_transcript.json",
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    assert locate_phrase(job_path, "transforma")
    assert locate_phrase(job_path, "transforma", which="source") == []
    assert locate_phrase(job, "inteligência", which="source")
    bare = _JobState(
        job_id="job-bare",
        project_dir=str(tmp_path),
        source_video=str(video.resolve()),
        edited_transcript_path="edited_transcript.json",
    )
    assert locate_phrase(bare, "transforma", which="source") == []
    assert locate_phrase(edited, "transforma", which="source")


def test_cli_script_subcommand(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_core.cli import main as cli_main

    video = tmp_path / "source.mp4"
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, _bus_transcript(video))
    assert cli_main(["script", str(transcript_path)]) == 0
    out = capsys.readouterr().out
    assert "[00:00]" in out
    assert "inteligência artificial" in out
    assert cli_main(["script", str(transcript_path), "--no-times"]) == 0
    out2 = capsys.readouterr().out
    assert "[" not in out2


def test_review_html_in_dados_revisao_relative_uris(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    asset_dir = project / "_dados" / "assets" / "broll"
    asset_dir.mkdir(parents=True)
    clip = asset_dir / "clip.mp4"
    clip.write_bytes(b"video")
    item = ReviewItem(
        asset_id="broll_1",
        kind="video",
        local_path="_dados/assets/broll/clip.mp4",
        start_sec=0.0,
        end_sec=2.0,
        title="B-roll",
    )

    output = build_review_html(
        project,
        [item],
        output_name="_dados/revisao/review_broll.html",
    )

    assert output == (project / "_dados" / "revisao" / "review_broll.html")
    text = output.read_text(encoding="utf-8")
    assert "../assets/broll/clip.mp4" in text
    assert clip.resolve().as_uri() not in text
    assert (output.parent / "../assets/broll/clip.mp4").resolve() == clip.resolve()


def test_sanitize_transcript_text_glues_broken_hyphens(tmp_path: Path) -> None:
    from vf_core.transcript import sanitize_transcript_text

    words = [
        _word_at("bate", 0.0, 0.3),
        _word_at("-papo", 0.3, 0.8),
        _word_at("IA", 0.8, 1.0),
        _word_at("-", 1.0, 1.1),
        _word_at("modelo", 1.1, 1.4),
        _word_at("pré-", 1.4, 1.6),
        _word_at("pago", 1.6, 2.0),
    ]
    words_sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=2.0,
        source_start_sec=10.0,
        source_end_sec=12.0,
        text="bate -papo IA - modelo pré- pago",
        words=words,
    )
    text_only = EditedSentence(
        id=1,
        edited_start_sec=2.0,
        edited_end_sec=4.0,
        source_start_sec=12.0,
        source_end_sec=14.0,
        text="bate -papo e IA - modelo e pré- pago",
        words=[],
    )
    original = EditedTranscript(
        source_video=str(tmp_path / "source.mp4"),
        fps_num=30,
        fps_den=1,
        width=320,
        height=180,
        edited_duration_sec=4.0,
        sentences=[words_sentence, text_only],
    )
    cleaned = sanitize_transcript_text(original)
    first = cleaned.sentences[0]
    assert [word.word for word in first.words] == [
        "bate-papo",
        "IA",
        "-",
        "modelo",
        "pré-pago",
    ]
    assert first.text == "bate-papo IA - modelo pré-pago"
    merged = first.words[0]
    assert merged.edited_start_sec == 0.0
    assert merged.edited_end_sec == 0.8
    assert merged.source_start_sec == 10.0
    assert merged.source_end_sec == 10.8
    spans = [
        (word.edited_start_sec, word.edited_end_sec)
        for word in first.words
    ]
    assert all(
        left[1] <= right[0] + 1e-6
        for left, right in zip(spans, spans[1:], strict=False)
    )
    assert (
        cleaned.sentences[1].text
        == "bate-papo e IA - modelo e pré-pago"
    )



def test_review_html_motion_presets_custom_and_atomic_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_core.review as review_module

    project = tmp_path / "project"
    project.mkdir()
    (project / "clip.mp4").write_bytes(b"video")
    calls: list[Path] = []
    original_write = review_module.write_text_atomic

    def _recording_write(path: Path, content: str, **kwargs: object) -> Path:
        calls.append(Path(path))
        return original_write(path, content, **kwargs)

    monkeypatch.setattr(review_module, "write_text_atomic", _recording_write)
    output = build_review_html(
        project,
        [
            ReviewItem(
                asset_id="clip_tilt",
                kind="video",
                local_path="clip.mp4",
                start_sec=0.0,
                end_sec=1.0,
                motion="tilt_up",
            ),
            ReviewItem(
                asset_id="clip_custom",
                kind="video",
                local_path="clip.mp4",
                start_sec=1.0,
                end_sec=2.0,
                motion="custom_orbit",
            ),
        ],
    )
    assert calls == [project / "review.html"]
    text = output.read_text(encoding="utf-8")
    for preset in (
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "tilt_up",
        "tilt_down",
        "diagonal_kb",
        "slide_in_right",
        "slide_in_bottom",
        "static",
    ):
        assert f'<option value="{preset}"' in text
    assert '<option value="tilt_up" selected>tilt_up</option>' in text
    assert '<option value="custom_orbit" selected>custom_orbit</option>' in text

    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")
    transcript_path = tmp_path / "transcript.json"
    write_json_atomic(transcript_path, _transcript(video, text="ola"))
    transcript_output = tmp_path / "checks" / "transcript.html"
    build_transcript_check_html(video, transcript_path, transcript_output)
    assert calls[-1] == transcript_output


def test_locate_phrase_exact_and_fuzzy_short_circuit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from difflib import SequenceMatcher

    from vf_core.transcript import locate_phrase

    transcript = _bus_transcript(tmp_path / "source.mp4")
    exact = locate_phrase(transcript, "transforma")
    assert len(exact) == 1
    assert exact[0].score == 1.0

    events: list[str] = []
    original_real_quick = SequenceMatcher.real_quick_ratio
    original_quick = SequenceMatcher.quick_ratio
    original_ratio = SequenceMatcher.ratio

    def _real_quick(self: SequenceMatcher) -> float:
        events.append("real_quick")
        return original_real_quick(self)

    def _quick(self: SequenceMatcher) -> float:
        events.append("quick")
        return original_quick(self)

    def _ratio(self: SequenceMatcher) -> float:
        events.append("ratio")
        return original_ratio(self)

    monkeypatch.setattr(SequenceMatcher, "real_quick_ratio", _real_quick)
    monkeypatch.setattr(SequenceMatcher, "quick_ratio", _quick)
    monkeypatch.setattr(SequenceMatcher, "ratio", _ratio)

    fuzzy = locate_phrase(transcript, "inteligencia artifical")
    assert fuzzy
    assert all(0.72 <= match.score < 1.0 for match in fuzzy)
    assert events
    assert events[0] == "real_quick"
    if "ratio" in events:
        assert events.index("quick") < events.index("ratio")



def test_cli_scene_map_rebuilds_corrupt_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import vf_core.cli as cli_module
    import vf_core.envelope as envelope_module
    from vf_core.contracts import JobState
    from vf_core.scene_map import SceneMap

    video = tmp_path / "source.mp4"
    video.write_bytes(b"video")
    job_path = tmp_path / "job_state.json"
    job = JobState(
        job_id="scene-cache-job",
        project_dir=str(tmp_path),
        source_video=str(video),
    )
    write_json_atomic(job_path, job)
    cache_root = tmp_path / "cache"
    cache_map = cache_root / "base_export" / "scene_map.json"
    cache_map.parent.mkdir(parents=True)
    cache_map.write_text("{broken", encoding="utf-8")

    monkeypatch.setattr(
        envelope_module,
        "_load_base_timeline",
        lambda _job, _job_path: SimpleNamespace(source_video=str(video)),
    )
    monkeypatch.setattr(
        cli_module,
        "resolve_video_cache_dir",
        lambda _video: cache_root,
    )
    monkeypatch.setattr(
        cli_module,
        "save_scene_map_to_cache",
        lambda _video, _output: None,
    )
    built: list[Path] = []

    def _fake_build(_base: object, output: Path) -> SceneMap:
        built.append(output)
        scene_map = SceneMap(source_video=str(video))
        write_json_atomic(output, scene_map)
        return scene_map

    monkeypatch.setattr(cli_module, "build_scene_map", _fake_build)
    result = cli_module._scene_map(
        SimpleNamespace(
            job_state=str(job_path),
            output=str(cache_map),
            force=False,
        )
    )
    payload = json.loads(capsys.readouterr().out)

    assert result == 0
    assert payload["ok"] is True
    assert payload["reused_from_cache"] is False
    assert built == [cache_map.resolve()]
    assert payload["scene_map_path"] == str(cache_map.resolve())
