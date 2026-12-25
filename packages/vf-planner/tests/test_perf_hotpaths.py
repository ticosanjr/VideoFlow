"""Equivalence and determinism tests for vf-planner performance hot paths."""

from __future__ import annotations

import json
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from test_planner_and_repair import _catalog, _recipe, _transcript
from vf_core.cli_bridge import WorkerBridgeError
from vf_core.contracts import EditedSentence, EditedTranscript
from vf_planner import context_builder, planner
from vf_planner.context_builder import PlannerError


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(context_builder, "load_workspace_env", lambda: [])


def _reference_windows(
    transcript: EditedTranscript,
    recipe: Any,
    edited_duration_sec: float,
    *,
    win_start: float | None = None,
    win_end: float | None = None,
) -> list[tuple[str, float, float, str]]:
    duration = float(edited_duration_sec)
    if not transcript.sentences:
        duration_end = round(duration, 6)
        return [("w01", 0.0, duration_end, "")]
    if duration <= 0.0:
        duration = max(
            float(sentence.edited_end_sec)
            for sentence in transcript.sentences
        )
    if win_start is not None or win_end is not None:
        start = max(0.0, float(win_start or 0.0))
        end = duration if win_end is None else min(duration, float(win_end))
        if end <= start + 1e-9:
            return []
        lines = context_builder._sentence_lines(
            transcript,
            start=start,
            end=end,
        )
        return [
            (
                "w01",
                round(start, 6),
                round(end, 6),
                context_builder._summarize_text(
                    lines,
                    max_chars=context_builder._MAX_SLICE_WINDOW_TEXT_CHARS,
                ),
            )
        ]
    target = context_builder._window_length_seconds(recipe)
    bounds: list[tuple[float, float]] = []
    cursor = 0.0
    while cursor < duration - 1e-9:
        end = min(duration, cursor + target)
        bounds.append((round(cursor, 6), round(end, 6)))
        cursor = end
    if not bounds:
        bounds.append((0.0, round(duration, 6)))
    windows: list[tuple[str, float, float, str]] = []
    for index, (start, end) in enumerate(bounds, start=1):
        lines = context_builder._sentence_lines(
            transcript,
            start=start,
            end=end,
        )
        windows.append(
            (
                f"w{index:02d}",
                float(start),
                float(end),
                context_builder._summarize_text(lines),
            )
        )
    return windows


def _long_transcript_with_unsorted_sentences() -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/video.mp4",
        fps_num=30,
        fps_den=1,
        width=1920,
        height=1080,
        edited_duration_sec=60.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=20.0,
                edited_end_sec=28.0,
                source_start_sec=20.0,
                source_end_sec=28.0,
                text="Sentença vinte a vinte e oito.",
            ),
            EditedSentence(
                id=1,
                edited_start_sec=5.0,
                edited_end_sec=11.0,
                source_start_sec=5.0,
                source_end_sec=11.0,
                text="Sentença cinco a onze.",
            ),
            EditedSentence(
                id=2,
                edited_start_sec=0.0,
                edited_end_sec=50.0,
                source_start_sec=0.0,
                source_end_sec=50.0,
                text="Sentença longa cobrindo várias janelas.",
            ),
            EditedSentence(
                id=3,
                edited_start_sec=12.0,
                edited_end_sec=24.0,
                source_start_sec=12.0,
                source_end_sec=24.0,
                text="Sentença doze a vinte e quatro.",
            ),
            EditedSentence(
                id=4,
                edited_start_sec=48.0,
                edited_end_sec=60.0,
                source_start_sec=48.0,
                source_end_sec=60.0,
                text="Sentença quarenta e oito a sessenta.",
            ),
        ],
    )


def _twelve_window_transcript(*, empty_text: bool = False) -> EditedTranscript:
    sentences = [
        EditedSentence(
            id=index,
            edited_start_sec=float(index * 12),
            edited_end_sec=float((index + 1) * 12),
            source_start_sec=float(index * 12),
            source_end_sec=float((index + 1) * 12),
            text=(
                ""
                if empty_text
                else f"Janela {index:02d} com tema único {index:02d}."
            ),
        )
        for index in range(12)
    ]
    return EditedTranscript(
        source_video="/tmp/video.mp4",
        fps_num=30,
        fps_den=1,
        width=1920,
        height=1080,
        edited_duration_sec=144.0,
        sentences=sentences,
    )


def _read_request(command: list[str]) -> dict[str, Any]:
    request_path = Path(command[command.index("--request-json") + 1])
    return json.loads(request_path.read_text(encoding="utf-8"))


def test_build_windows_indexed_matches_reference_spanning_and_unsorted() -> None:
    transcript = _long_transcript_with_unsorted_sentences()
    recipe = _recipe()
    expected = _reference_windows(transcript, recipe, 60.0)
    actual = context_builder._build_windows(transcript, recipe, 60.0)
    assert actual == expected
    assert len(actual) == 5
    for window in actual:
        assert "Sentença longa cobrindo várias janelas." in window[3]
    ranged = context_builder._build_windows(
        transcript,
        recipe,
        60.0,
        win_start=10.0,
        win_end=50.0,
    )
    assert ranged == _reference_windows(
        transcript,
        recipe,
        60.0,
        win_start=10.0,
        win_end=50.0,
    )
    assert "Sentença longa cobrindo várias janelas." in ranged[0][3]
    assert context_builder._build_windows(
        _transcript(),
        recipe,
        60.0,
    ) == _reference_windows(_transcript(), recipe, 60.0)


def test_build_planner_brief_parallel_propagates_vault_error() -> None:
    calls = 0

    def failing_worker(
        command: list[str],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        request = _read_request(command)
        if request["media_type"] == "image":
            raise WorkerBridgeError("image_query_down")
        return {
            "ok": True,
            "results": [
                {
                    "asset_id": 1,
                    "title": "Video",
                    "media_type": "video",
                    "score": 0.9,
                    "tags": ["tema:tech"],
                }
            ],
        }

    before = {
        path.name
        for path in Path(tempfile.gettempdir()).glob("vf_planner_query_*")
    }
    with pytest.raises(PlannerError) as exc_info:
        context_builder.build_planner_brief(
            _twelve_window_transcript(),
            _recipe(),
            vault_enum=_catalog(),
            worker_runner=failing_worker,
        )
    error = exc_info.value
    assert error.code == "vault_worker_failed"
    assert error.details["vault_error_code"] == "image_query_down"
    assert isinstance(error.__cause__, WorkerBridgeError)
    assert calls >= 1
    after = {
        path.name
        for path in Path(tempfile.gettempdir()).glob("vf_planner_query_*")
    }
    assert after == before


def test_build_planner_brief_parallel_is_deterministic() -> None:
    transcript = _twelve_window_transcript()
    recipe = _recipe()
    catalog = _catalog()
    lock = threading.Lock()
    active = 0
    max_active = 0
    requests: list[dict[str, Any]] = []

    def jitter_worker(
        command: list[str],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        nonlocal active, max_active
        request = _read_request(command)
        with lock:
            requests.append(request)
            active += 1
            max_active = max(max_active, active)
        try:
            media_type = str(request["media_type"])
            query = str(request["query"])
            time.sleep(0.012 if media_type == "image" else 0.004)
            offset = sum(ord(character) for character in query) % 97
            if media_type == "video":
                items = [
                    {
                        "asset_id": 1000 + offset,
                        "title": "Vídeo A",
                        "media_type": "video",
                        "score": 0.9,
                        "tags": ["tema:tech"],
                    },
                    {
                        "asset_id": 2000 + offset,
                        "title": "Vídeo B",
                        "media_type": "video",
                        "score": 0.5,
                        "tags": ["tema:tech"],
                    },
                ]
            else:
                items = [
                    {
                        "asset_id": 3000 + offset,
                        "title": "Imagem A",
                        "media_type": "image",
                        "score": 0.8,
                        "tags": ["tema:tech"],
                    },
                    {
                        "asset_id": 4000 + offset,
                        "title": "Imagem B",
                        "media_type": "image",
                        "score": 0.4,
                        "tags": ["tema:tech"],
                    },
                ]
            return {"ok": True, "results": items}
        finally:
            with lock:
                active -= 1

    first = context_builder.build_planner_brief(
        transcript,
        recipe,
        vault_enum=catalog,
        worker_runner=jitter_worker,
    )
    first_requests = list(requests)
    requests.clear()
    second = context_builder.build_planner_brief(
        transcript,
        recipe,
        vault_enum=catalog,
        worker_runner=jitter_worker,
    )
    assert first.compact_dict() == second.compact_dict()
    assert len(first.windows) == 12
    assert len(first_requests) == 24
    assert len(
        {
            (request["media_type"], request["query"])
            for request in first_requests
        }
    ) == 24
    assert max_active >= 2
    for window in first.windows:
        assert [candidate.media_type for candidate in window.candidates] == [
            "video",
            "image",
            "video",
        ]
        offsets = (
            window.candidates[0].asset_id - 1000,
            window.candidates[1].asset_id - 3000,
            window.candidates[2].asset_id - 2000,
        )
        assert len(set(offsets)) == 1
        assert all(0 <= offset < 97 for offset in offsets)

def test_build_planner_brief_dedupes_identical_queries() -> None:
    requests: list[dict[str, Any]] = []
    lock = threading.Lock()

    def collecting_worker(
        command: list[str],
        **_kwargs: Any,
    ) -> dict[str, Any]:
        request = _read_request(command)
        with lock:
            requests.append(request)
        if request["media_type"] == "video":
            items = [
                {
                    "asset_id": 1,
                    "title": "Vídeo",
                    "media_type": "video",
                    "score": 0.9,
                    "tags": ["tema:tech"],
                }
            ]
        else:
            items = [
                {
                    "asset_id": 2,
                    "title": "Imagem",
                    "media_type": "image",
                    "score": 0.8,
                    "tags": ["tema:tech"],
                }
            ]
        return {"ok": True, "results": items}

    brief = context_builder.build_planner_brief(
        _twelve_window_transcript(empty_text=True),
        _recipe(),
        vault_enum=_catalog(),
        worker_runner=collecting_worker,
    )
    assert len(brief.windows) == 12
    assert len(requests) == 2
    assert {
        (request["media_type"], request["query"])
        for request in requests
    } == {
        ("video", "Teste Completo"),
        ("image", "Teste Completo"),
    }
    for window in brief.windows:
        assert [candidate.asset_id for candidate in window.candidates] == [1, 2]


def test_edit_plan_schema_cache_returns_safe_copy() -> None:
    first = planner.edit_plan_schema()
    first["properties"].clear()
    second = planner.edit_plan_schema()
    assert "recipe_slug" in second["properties"]
    assert second == planner.edit_plan_schema()
