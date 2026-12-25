"""Equivalence tests for the Phase 5 hot-path optimizations."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import pytest
from vf_core.contracts import EditedSentence, EditedTranscript
from vf_core.scene_map import SceneMap, SceneSegment

from vf_shorts import face_tracker
from vf_shorts.hook_selector import (
    _candidate,
    _ends_with_dangling_token,
    _fits,
    _is_prepositional_fragment,
    _normalize_exclude_windows,
    _scene_ratios,
    _SceneIndex,
    _score_window,
    _select_hooks_with_exclusions,
    _sentence_text,
    _starts_with_continuation,
    suggest_short_hooks,
)
from vf_shorts.models import ShortHookCandidate


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
) -> EditedSentence:
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
    )


def _transcript(
    sentences: list[EditedSentence],
    *,
    duration: float,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def _linear_scene_ratios(
    scene_map: SceneMap,
    start_sec: float,
    end_sec: float,
) -> tuple[float, float, float]:
    total = max(0.0, end_sec - start_sec)
    if total <= 0:
        return 0.0, 0.0, 0.0
    face = pip = screen = 0.0
    for segment in scene_map.segments:
        overlap = max(
            0.0,
            min(end_sec, float(segment.end_sec))
            - max(start_sec, float(segment.start_sec)),
        )
        if overlap <= 0:
            continue
        if segment.has_face:
            face += overlap
        if segment.in_corner:
            pip += overlap
        if segment.is_screen_recording:
            screen += overlap
    return (
        min(1.0, max(0.0, round(face / total, 6))),
        min(1.0, max(0.0, round(pip / total, 6))),
        min(1.0, max(0.0, round(screen / total, 6))),
    )


def _linear_opens_with_face(
    scene_map: SceneMap,
    start_sec: float,
    end_sec: float,
) -> bool:
    return any(
        segment.has_face
        and min(end_sec, float(segment.end_sec))
        > max(start_sec, float(segment.start_sec))
        for segment in scene_map.segments
    )


def _reference_candidate(
    *,
    start_sec: float,
    end_sec: float,
    text: str,
    scene_map: SceneMap | None = None,
) -> ShortHookCandidate:
    score, signals, screen = _score_window(text, start_sec=start_sec)
    layout = "screen_speaker_split" if screen else "full_face"
    ratios: tuple[float, float, float] | None = None
    framing_warning = ""
    if scene_map is not None:
        ratios = _linear_scene_ratios(scene_map, start_sec, end_sec)
        _face_ratio, pip_ratio, screen_ratio = ratios
        if pip_ratio > 0.0:
            score -= 1.0 + 3.0 * pip_ratio
            signals.append("pip_corner_penalty")
            framing_warning = "pip_corner_risk_avoid_full_face_or_split"
        if screen_ratio >= 0.5:
            layout = "screen_speaker_split"
        if layout == "screen_speaker_split":
            open_end = min(end_sec, start_sec + 2.5)
            if _linear_opens_with_face(scene_map, start_sec, open_end):
                score += 0.35
                signals.append("screen_open_face_bonus")
    return ShortHookCandidate(
        start_sec=start_sec,
        end_sec=end_sec,
        duration_sec=end_sec - start_sec,
        score=score,
        text=text,
        recommended_layout=layout,
        signals=signals,
        has_face_ratio=ratios[0] if ratios else None,
        pip_corner_ratio=ratios[1] if ratios else None,
        screen_recording_ratio=ratios[2] if ratios else None,
        framing_warning=framing_warning,
    )


def _reference_suggest_short_hooks(
    transcript: EditedTranscript,
    *,
    max_hooks: int = 5,
    min_duration_sec: float = 25.0,
    max_duration_sec: float = 55.0,
    min_separation_sec: float = 15.0,
    scene_map: SceneMap | None = None,
    exclude_windows: Sequence[tuple[float, float]] = (),
) -> list[ShortHookCandidate]:
    duration = float(transcript.edited_duration_sec)
    effective_min = float(min_duration_sec)
    if duration < 90.0 and max_hooks >= 3 and duration >= 8.0:
        effective_min = min(
            float(min_duration_sec),
            max(12.0, duration / 3.0),
            float(max_duration_sec),
        )
    sentences = sorted(
        transcript.sentences,
        key=lambda item: item.edited_start_sec,
    )
    if duration < effective_min:
        if duration < 8.0:
            return []
        kept = list(sentences)
        while len(kept) > 1 and (
            _ends_with_dangling_token(" ".join(_sentence_text(item) for item in kept))
            or _is_prepositional_fragment(_sentence_text(kept[-1]))
        ):
            kept.pop()
        while len(kept) > 1 and _starts_with_continuation(_sentence_text(kept[0])):
            kept.pop(0)
        if not kept:
            return []
        if float(kept[-1].edited_end_sec) <= 0.0:
            return []
        text = " ".join(_sentence_text(item) for item in kept)
        return [
            _reference_candidate(
                start_sec=0.0,
                end_sec=float(kept[-1].edited_end_sec),
                text=text,
                scene_map=scene_map,
            )
        ]
    candidates: list[ShortHookCandidate] = []
    seen: set[tuple[float, float]] = set()
    for start_index, _first in enumerate(sentences):
        group: list[EditedSentence] = []
        for sentence in sentences[start_index:]:
            if group:
                candidate_duration = sentence.edited_end_sec - group[0].edited_start_sec
                if candidate_duration > max_duration_sec:
                    break
            group.append(sentence)
            start_sec = float(group[0].edited_start_sec)
            end_sec = float(group[-1].edited_end_sec)
            if end_sec - start_sec < effective_min:
                continue
            text = " ".join(_sentence_text(item) for item in group)
            if _ends_with_dangling_token(text):
                continue
            if _is_prepositional_fragment(_sentence_text(group[-1])):
                continue
            if _starts_with_continuation(_sentence_text(group[0])):
                continue
            key = (start_sec, end_sec)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                _reference_candidate(
                    start_sec=start_sec,
                    end_sec=end_sec,
                    text=text,
                    scene_map=scene_map,
                )
            )
    ranked = sorted(
        candidates,
        key=lambda item: (-item.score, item.start_sec),
    )
    effective_separation = (
        float(min_separation_sec)
        if duration >= 180.0 and min_separation_sec > 0
        else 0.0
    )
    normalized_excluded = _normalize_exclude_windows(exclude_windows)
    if normalized_excluded:
        return _select_hooks_with_exclusions(
            ranked,
            max_hooks=max_hooks,
            excluded=normalized_excluded,
            effective_separation=effective_separation,
            fits=_fits,
        )
    selected: list[ShortHookCandidate] = []
    for candidate in ranked:
        if len(selected) >= max_hooks:
            break
        if _fits(candidate, selected, effective_separation):
            selected.append(candidate)
    if len(selected) < max_hooks and effective_separation > 0:
        selected_ids = {id(item) for item in selected}
        for candidate in ranked:
            if len(selected) >= max_hooks:
                break
            if id(candidate) in selected_ids:
                continue
            if _fits(candidate, selected, 0.0):
                selected.append(candidate)
    return sorted(selected, key=lambda item: item.start_sec)


def _reference_numpy_saliency_detection(
    image: Any,
) -> tuple[float, float, float, float, str] | None:
    try:
        array = np.asarray(image, dtype=np.float32)
    except (TypeError, ValueError):
        return None
    if array.ndim != 3 or array.shape[2] < 3:
        return None
    height, width = array.shape[:2]
    if width <= 0 or height <= 0:
        return None
    blue = array[:, :, 0]
    green = array[:, :, 1]
    red = array[:, :, 2]
    cb = 128.0 - 0.168736 * red - 0.331264 * green + 0.5 * blue
    cr = 128.0 + 0.5 * red - 0.418688 * green - 0.081312 * blue
    skin = (
        (cb >= 77.0)
        & (cb <= 127.0)
        & (cr >= 133.0)
        & (cr <= 173.0)
        & (red > 60.0)
        & (green > 30.0)
        & (blue > 15.0)
    )
    skin_fraction = float(skin.mean()) if skin.size else 0.0
    gray = 0.299 * red + 0.587 * green + 0.114 * blue
    grad_x = np.abs(np.diff(gray, axis=1, prepend=gray[:, :1]))
    grad_y = np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))
    gradient = grad_x + grad_y
    grad_peak = float(gradient.max())
    if not np.isfinite(grad_peak):
        grad_peak = 0.0
    if grad_peak < 6.0 and skin_fraction < 0.004:
        return None
    row_start = max(0, min(height - 1, int(round(height * 0.10))))
    row_end = max(row_start + 1, min(height, int(round(height * 0.65)) + 1))
    band = np.zeros((height, width), dtype=np.float32)
    band[row_start:row_end, :] = 1.0
    edge_weight = (
        np.clip(gradient / max(grad_peak, 1.0), 0.0, 1.0)
        if grad_peak > 0.0
        else gradient
    )
    skin_weights = band * skin.astype(np.float32)
    weights = band * (skin_weights * 3.0 + edge_weight)
    total = float(weights.sum())
    if not np.isfinite(total) or total <= 0.0:
        return None
    skin_total = float(skin_weights.sum())
    kind = "skin" if skin_total > 0.0 and skin_total >= total * 0.25 else "gradient"
    if kind == "skin":
        weights = skin_weights
        total = skin_total
    col_weights = weights.sum(axis=0)
    row_weights = weights.sum(axis=1)
    cx_px = float(
        (col_weights * np.arange(width, dtype=np.float64)).sum() / total
    )
    cy_px = float(
        (row_weights * np.arange(height, dtype=np.float64)).sum() / total
    )
    active_cols = np.nonzero(
        col_weights > max(float(col_weights.max()) * 0.12, 1e-6)
    )[0]
    active_rows = np.nonzero(
        row_weights > max(float(row_weights.max()) * 0.12, 1e-6)
    )[0]
    bw = (
        float(active_cols[-1] - active_cols[0] + 1) / float(width)
        if active_cols.size
        else 0.25
    )
    bh = (
        float(active_rows[-1] - active_rows[0] + 1) / float(height)
        if active_rows.size
        else 0.30
    )
    cx = min(0.90, max(0.10, cx_px / float(width)))
    cy = min(1.0, max(0.0, cy_px / float(height)))
    return (
        round(cx, 6),
        round(cy, 6),
        round(min(0.8, max(0.08, bw)), 6),
        round(min(0.8, max(0.08, bh)), 6),
        kind,
    )


def _unsorted_scene_map() -> SceneMap:
    segments = [
        SceneSegment(
            start_sec=60.0,
            end_sec=80.0,
            has_face=True,
            is_screen_recording=True,
        ),
        SceneSegment(
            start_sec=0.0,
            end_sec=100.0,
            has_face=True,
        ),
        SceneSegment(
            start_sec=10.0,
            end_sec=20.0,
            in_corner=True,
            is_screen_recording=True,
        ),
        SceneSegment(
            start_sec=5.0,
            end_sec=15.0,
            has_face=True,
            in_corner=True,
        ),
        SceneSegment(
            start_sec=70.0,
            end_sec=75.0,
            in_corner=True,
        ),
        SceneSegment(
            start_sec=120.0,
            end_sec=130.0,
            has_face=True,
            is_screen_recording=True,
        ),
    ]
    return SceneMap(source_video="/tmp/source.mp4", segments=segments)


def test_scene_index_matches_linear_on_spanning_and_unsorted_segments() -> None:
    scene_map = _unsorted_scene_map()
    index = _SceneIndex(scene_map)
    windows = [
        (40.0, 70.0),
        (0.0, 100.0),
        (12.0, 18.0),
        (65.0, 72.0),
        (100.0, 120.0),
        (130.0, 140.0),
        (70.0, 70.0),
    ]
    for start_sec, end_sec in windows:
        assert index.scene_ratios(start_sec, end_sec) == _linear_scene_ratios(
            scene_map,
            start_sec,
            end_sec,
        )
        assert _scene_ratios(scene_map, start_sec, end_sec) == _linear_scene_ratios(
            scene_map,
            start_sec,
            end_sec,
        )
        open_end = min(end_sec, start_sec + 2.5)
        assert index.opens_with_face(start_sec, open_end) == _linear_opens_with_face(
            scene_map,
            start_sec,
            open_end,
        )
        if end_sec <= start_sec:
            continue
        assert _candidate(
            start_sec=start_sec,
            end_sec=end_sec,
            text="código na tela mostra 42 resultados",
            scene_map=scene_map,
        ).model_dump() == _reference_candidate(
            start_sec=start_sec,
            end_sec=end_sec,
            text="código na tela mostra 42 resultados",
            scene_map=scene_map,
        ).model_dump()


def test_suggest_short_hooks_matches_linear_reference_with_unsorted_overlapping_scene_map() -> None:
    texts = [
        "Atenção: 3 segredos importantes!",
        "linha calma do roteiro aqui",
        "código na tela mostra 42 resultados",
        "deixa o like e se inscreve no canal",
        "contexto completo da historia",
        "resultado final com 99 pontos",
    ]
    sentences = [
        _sentence(index, index * 5.0, index * 5.0 + 4.5, texts[index % len(texts)])
        for index in range(40)
    ]
    transcript = _transcript(sentences, duration=200.0)
    scene_map = _unsorted_scene_map()
    kwargs = {
        "max_hooks": 3,
        "scene_map": scene_map,
        "exclude_windows": [(55.0, 65.0)],
    }
    optimized = suggest_short_hooks(transcript, **kwargs)
    reference = _reference_suggest_short_hooks(transcript, **kwargs)
    assert [hook.model_dump() for hook in optimized] == [
        hook.model_dump() for hook in reference
    ]


def _saliency_frames() -> list[np.ndarray]:
    frames: list[np.ndarray] = []
    skin_inside = np.full((96, 160, 3), 20, dtype=np.uint8)
    skin_inside[20:60, 40:100] = (110, 150, 200)
    frames.append(skin_inside)
    skin_outside = np.full((96, 160, 3), 20, dtype=np.uint8)
    skin_outside[0:8, 20:140] = (110, 150, 200)
    frames.append(skin_outside)
    gradient = np.zeros((96, 160, 3), dtype=np.uint8)
    gradient[20:70, 60:120] = (255, 255, 255)
    frames.append(gradient)
    top_border = np.zeros((96, 160, 3), dtype=np.uint8)
    top_border[0:5, :] = (255, 255, 255)
    frames.append(top_border)
    bottom_border = np.zeros((96, 160, 3), dtype=np.uint8)
    bottom_border[90:96, :] = (255, 255, 255)
    frames.append(bottom_border)
    frames.append(np.zeros((32, 32, 3), dtype=np.uint8))
    frames.append(np.zeros((1, 1, 3), dtype=np.uint8))
    frames.append(np.zeros((1, 8, 3), dtype=np.uint8))
    frames.append(np.zeros((8, 1, 3), dtype=np.uint8))
    return frames


def test_numpy_saliency_optimized_matches_reference_all_patterns() -> None:
    for frame in _saliency_frames():
        expected = _reference_numpy_saliency_detection(frame)
        actual = face_tracker._numpy_saliency_detection(frame)
        if expected is None:
            assert actual is None
        else:
            assert actual is not None
            assert actual[4] == expected[4]
            assert actual[:4] == pytest.approx(expected[:4], abs=1e-5)


def test_detect_corner_facecam_reuses_clahe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FakeClahe:
        def apply(self, crop: Any) -> Any:
            return crop

    def fail_create_clahe(**_kwargs: Any) -> Any:
        raise AssertionError("createCLAHE should not be called when clahe is provided")

    monkeypatch.setattr(face_tracker.cv2, "createCLAHE", fail_create_clahe)
    monkeypatch.setattr(
        face_tracker,
        "_detect_largest",
        lambda _cascade, _gray: (10, 10, 20, 20),
    )
    gray = np.zeros((100, 100), dtype=np.uint8)
    result = face_tracker._detect_corner_facecam(
        gray,
        {"alt2": object(), "default": object()},
        clahe=_FakeClahe(),
    )
    assert result is not None
