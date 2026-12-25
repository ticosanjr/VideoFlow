"""Deterministic characterization baseline for vf-shorts optimization phases.

These tests stay entirely in memory (NumPy/Pydantic) and pin the exact
reference outputs of hook selection, saliency/crop geometry and pipeline
slicing helpers before any hardening, refactor or performance change.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from vf_core.contracts import EditedSentence, EditedTranscript, EditedWord
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
    KdenliveTransformKeyframe,
    KdenliveVolumeKeyframe,
)
from vf_core.scene_map import SceneMap, SceneSegment

from vf_shorts.face_tracker import (
    _numpy_saliency_detection,
    _saliency_centroid,
    _static_saliency_centroid,
    build_smoothed_crop_keyframes,
    compute_safe_face_crop,
)
from vf_shorts.hook_selector import suggest_short_hooks
from vf_shorts.models import FaceTrackPoint
from vf_shorts.pipeline import (
    _closer_facepip_crop,
    _compute_screen_only_crop,
    _portrait_ass_events,
    slice_base_timeline,
    slice_edited_transcript,
)


def _sentence(
    sentence_id: int,
    start: float,
    end: float,
    text: str,
    *,
    with_words: bool = True,
) -> EditedSentence:
    if not with_words:
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
            text=text,
            words=[],
        )
    tokens = text.split()
    share = (end - start) / len(tokens)
    words = [
        EditedWord(
            word=token,
            edited_start_sec=start + index * share,
            edited_end_sec=start + (index + 1) * share,
            source_start_sec=start + index * share,
            source_end_sec=start + (index + 1) * share,
        )
        for index, token in enumerate(tokens)
    ]
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
        text=text,
        words=words,
    )


def _transcript(
    sentences: list[EditedSentence],
    *,
    duration: float,
    fps_num: int = 30,
    fps_den: int = 1,
    width: int = 1920,
    height: int = 1080,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=width,
        height=height,
        fps_num=fps_num,
        fps_den=fps_den,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def _hook_fixture() -> tuple[EditedTranscript, SceneMap]:
    special = {
        1: "Atenção: 3 segredos importantes!",
        2: "deixa o like e se inscreve no canal",
        5: "código na tela mostra 42 resultados",
        6: "o gráfico revela 7 padrões",
        12: "mas o erro verdadeiro aparece agora",
        20: "planilha com 8 números do projeto",
        30: "resultado final com 99 pontos",
        37: "resultado final com 77 pontos",
    }
    texts = [
        special.get(
            index,
            "linha calma do roteiro aqui"
            if index % 2
            else "contexto completo da historia",
        )
        for index in range(48)
    ]
    sentences = [
        _sentence(index, index * 5.0, index * 5.0 + 4.5, texts[index])
        for index in range(48)
    ]
    transcript = _transcript(sentences, duration=240.0)
    segments = []
    for index in range(48):
        start = index * 5.0
        screen = 4 <= index < 16
        has_face = (index % 2 == 0) if screen else (index % 3 != 0)
        segments.append(
            SceneSegment(
                start_sec=start,
                end_sec=start + 5.0,
                has_face=has_face,
                in_corner=index in {12, 13, 14, 37, 38},
                is_screen_recording=screen,
            )
        )
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=segments,
    )
    return transcript, scene_map


_EXPECTED_HOOKS: list[dict[str, Any]] = [
    {
        "start_sec": 5.0,
        "end_sec": 34.5,
        "duration_sec": 29.5,
        "score": 5.85,
        "text": (
            "Atenção: 3 segredos importantes! deixa o like e se inscreve no canal "
            "linha calma do roteiro aqui contexto completo da historia "
            "código na tela mostra 42 resultados o gráfico revela 7 padrões"
        ),
        "recommended_layout": "screen_speaker_split",
        "signals": [
            "hook_first_30s",
            "metric_or_number",
            "question_or_emphasis",
            "editorial_turn",
            "tech_or_entity",
            "cta_penalty",
            "screen_open_face_bonus",
        ],
        "has_face_ratio": 0.661017,
        "pip_corner_ratio": 0.0,
        "screen_recording_ratio": 0.491525,
        "framing_warning": "",
    },
    {
        "start_sec": 140.0,
        "end_sec": 169.5,
        "duration_sec": 29.5,
        "score": 3.0,
        "text": (
            "contexto completo da historia linha calma do roteiro aqui "
            "resultado final com 99 pontos linha calma do roteiro aqui "
            "contexto completo da historia linha calma do roteiro aqui"
        ),
        "recommended_layout": "full_face",
        "signals": ["metric_or_number"],
        "has_face_ratio": 0.677966,
        "pip_corner_ratio": 0.0,
        "screen_recording_ratio": 0.0,
        "framing_warning": "",
    },
    {
        "start_sec": 185.0,
        "end_sec": 239.5,
        "duration_sec": 54.5,
        "score": 1.449542,
        "text": (
            "resultado final com 77 pontos contexto completo da historia "
            "linha calma do roteiro aqui contexto completo da historia "
            "linha calma do roteiro aqui contexto completo da historia "
            "linha calma do roteiro aqui contexto completo da historia "
            "linha calma do roteiro aqui contexto completo da historia "
            "linha calma do roteiro aqui"
        ),
        "recommended_layout": "full_face",
        "signals": ["metric_or_number", "pip_corner_penalty"],
        "has_face_ratio": 0.724771,
        "pip_corner_ratio": 0.183486,
        "screen_recording_ratio": 0.0,
        "framing_warning": "pip_corner_risk_avoid_full_face_or_split",
    },
]


def test_suggest_short_hooks_baseline_scene_map_exclusions_and_signals() -> None:
    transcript, scene_map = _hook_fixture()
    excludes = [(55.0, 65.0), (120.0, 125.0)]
    hooks = suggest_short_hooks(
        transcript,
        max_hooks=3,
        scene_map=scene_map,
        exclude_windows=excludes,
    )

    assert [hook.model_dump() for hook in hooks] == _EXPECTED_HOOKS
    for previous, following in zip(hooks, hooks[1:], strict=False):
        assert following.start_sec - previous.end_sec >= 15.0
    for hook in hooks:
        for win_start, win_end in excludes:
            assert hook.end_sec <= win_start or hook.start_sec >= win_end


def test_numpy_saliency_and_centroid_baselines() -> None:
    skin_frame = np.full((96, 160, 3), 20, dtype=np.uint8)
    skin_frame[20:60, 40:100] = (110, 150, 200)
    skin = _numpy_saliency_detection(skin_frame)
    assert skin is not None
    assert skin[:4] == pytest.approx((0.434375, 0.411458, 0.375, 0.416667), abs=1e-5)
    assert skin[4] == "skin"

    gradient_frame = np.zeros((96, 160, 3), dtype=np.uint8)
    gradient_frame[20:70, 60:120] = (255, 255, 255)
    gradient = _numpy_saliency_detection(gradient_frame)
    assert gradient is not None
    assert gradient[:4] == pytest.approx(
        (0.561216, 0.337186, 0.38125, 0.08),
        abs=1e-5,
    )
    assert gradient[4] == "gradient"
    assert _numpy_saliency_detection(np.zeros((16, 16, 3), dtype=np.uint8)) is None

    previous = np.zeros((64, 96), dtype=np.uint8)
    current = np.zeros((64, 96), dtype=np.uint8)
    current[10:40, 10:40] = 200
    current[20:50, 60:80] = 120
    motion = _saliency_centroid(previous, current)
    assert motion == pytest.approx(
        (0.3880243532702561, 0.4270845066456409),
        abs=1e-9,
    )
    assert _saliency_centroid(previous, previous) is None

    static = np.zeros((64, 96), dtype=np.uint8)
    static[8:24, 10:30] = 200
    static[40:56, 60:90] = 100
    static_centroid = _static_saliency_centroid(static)
    assert static_centroid == pytest.approx(
        (0.426465395480226, 0.4371027542372881),
        abs=1e-5,
    )


def test_face_crop_and_smoothed_keyframes_baseline() -> None:
    assert compute_safe_face_crop(
        1920,
        1080,
        1080,
        1920,
        cx=0.42,
        cy=0.38,
        bw=0.07,
        bh=0.11,
    ) == (240, 430, 686, 195)
    assert compute_safe_face_crop(
        1920,
        1080,
        1080,
        1920,
        cx=0.42,
        cy=0.38,
        bw=0.07,
        bh=0.11,
        tight_head=True,
    ) == (322, 572, 645, 124)

    points = [
        FaceTrackPoint(time_sec=0.0, cx=0.30, cy=0.40, bw=0.18, bh=0.25),
        FaceTrackPoint(time_sec=0.5, cx=0.42, cy=0.48, bw=0.20, bh=0.27),
        FaceTrackPoint(time_sec=1.5, cx=0.22, cy=0.35, bw=0.18, bh=0.25),
        FaceTrackPoint(time_sec=3.0, cx=0.35, cy=0.43, bw=0.20, bh=0.26),
    ]
    keyframes = build_smoothed_crop_keyframes(
        points,
        duration_sec=5.0,
        fps_num=30,
        fps_den=1,
        source_width=1920,
        source_height=1080,
        target_width=1080,
        target_height=1920,
    )
    assert keyframes == [
        {
            "frame_offset": 0,
            "x": -484,
            "y": 0,
            "width": 3413,
            "height": 1920,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 15,
            "x": -586,
            "y": 0,
            "width": 3413,
            "height": 1920,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 45,
            "x": -492,
            "y": 0,
            "width": 3413,
            "height": 1920,
            "opacity": 1.0,
            "rotation": 0.0,
        },
        {
            "frame_offset": 90,
            "x": -492,
            "y": 0,
            "width": 3413,
            "height": 1920,
            "opacity": 1.0,
            "rotation": 0.0,
        },
    ]


def _base_timeline_with_keyframes() -> BaseTimeline:
    profile = KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1)
    asset = KdenliveAsset(
        asset_id="source",
        path="/tmp/source.mp4",
        kind="video",
        duration_frames=300,
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=100,
            duration_frames=90,
            av_group_key="cut-1",
            transform_keyframes=[
                KdenliveTransformKeyframe(
                    frame_offset=0,
                    x=0,
                    y=0,
                    width=1920,
                    height=1080,
                    opacity=1.0,
                ),
                KdenliveTransformKeyframe(
                    frame_offset=60,
                    x=100,
                    y=20,
                    width=1800,
                    height=1000,
                    opacity=0.5,
                ),
            ],
            volume_keyframes=[
                KdenliveVolumeKeyframe(frame_offset=0, db=0.0),
                KdenliveVolumeKeyframe(frame_offset=60, db=-6.0),
            ],
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=90,
            source_in_frame=200,
            duration_frames=90,
            av_group_key="cut-2",
        ),
    ]
    return BaseTimeline(
        source_video="/tmp/source.mp4",
        edited_duration_sec=6.0,
        profile=profile,
        assets=[asset],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
        ],
    )


def test_pipeline_slicers_baseline() -> None:
    sliced = slice_base_timeline(
        _base_timeline_with_keyframes(),
        1.0,
        3.5,
        target_width=720,
        target_height=1280,
    )
    assert sliced.edited_duration_sec == 2.5
    assert (sliced.profile.width, sliced.profile.height) == (720, 1280)
    assert sliced.aspect_preset == "portrait_9_16"
    assert sliced.safe_area is not None
    assert sliced.safe_area.model_dump() == {
        "aspect": "portrait_9_16",
        "width": 1080,
        "height": 1920,
        "top_px": 180,
        "bottom_px": 480,
        "left_px": 60,
        "right_px": 160,
    }
    for track in sliced.tracks:
        assert [clip.model_dump() for clip in track.clips] == [
            {
                "asset_id": "source",
                "timeline_in_frame": 0,
                "source_in_frame": 130,
                "duration_frames": 60,
                "av_group_key": "cut-1",
                "fade_in_frames": 0,
                "fade_out_frames": 0,
                "video_fade_in_frames": 0,
                "video_fade_out_frames": 0,
                "transform_keyframes": [
                    {
                        "frame_offset": 0,
                        "x": 50,
                        "y": 10,
                        "width": 1860,
                        "height": 1040,
                        "opacity": 0.75,
                        "rotation": 0.0,
                    },
                    {
                        "frame_offset": 30,
                        "x": 100,
                        "y": 20,
                        "width": 1800,
                        "height": 1000,
                        "opacity": 0.5,
                        "rotation": 0.0,
                    },
                    {
                        "frame_offset": 59,
                        "x": 100,
                        "y": 20,
                        "width": 1800,
                        "height": 1000,
                        "opacity": 0.5,
                        "rotation": 0.0,
                    },
                ],
                "volume_keyframes": [
                    {"frame_offset": 0, "db": -3.0},
                    {"frame_offset": 30, "db": -6.0},
                    {"frame_offset": 59, "db": -6.0},
                ],
                "gain_db": 0.0,
                "crop": None,
                "corners": None,
            },
            {
                "asset_id": "source",
                "timeline_in_frame": 60,
                "source_in_frame": 200,
                "duration_frames": 15,
                "av_group_key": "cut-2",
                "fade_in_frames": 0,
                "fade_out_frames": 0,
                "video_fade_in_frames": 0,
                "video_fade_out_frames": 0,
                "transform_keyframes": [],
                "volume_keyframes": [],
                "gain_db": 0.0,
                "crop": None,
                "corners": None,
            },
        ]

    transcript = _transcript(
        [
            _sentence(0, 0.0, 1.0, "antes da janela", with_words=True),
            _sentence(1, 1.0, 3.0, "dentro da janela agora", with_words=True),
            _sentence(2, 2.0, 3.0, "sem palavras aqui", with_words=False),
            _sentence(3, 3.5, 5.0, "depois da janela", with_words=True),
        ],
        duration=5.0,
    )
    sliced_transcript = slice_edited_transcript(
        transcript,
        1.0,
        3.5,
        target_width=720,
        target_height=1280,
    )
    assert sliced_transcript.edited_duration_sec == 2.5
    assert (sliced_transcript.width, sliced_transcript.height) == (720, 1280)
    assert [
        (
            sentence.id,
            sentence.edited_start_sec,
            sentence.edited_end_sec,
            sentence.source_start_sec,
            sentence.source_end_sec,
            sentence.text,
            [
                (
                    word.word,
                    word.edited_start_sec,
                    word.edited_end_sec,
                    word.source_start_sec,
                    word.source_end_sec,
                )
                for word in sentence.words
            ],
        )
        for sentence in sliced_transcript.sentences
    ] == [
        (
            1,
            0.0,
            2.0,
            1.0,
            3.0,
            "dentro da janela agora",
            [
                ("dentro", 0.0, 0.5, 1.0, 1.5),
                ("da", 0.5, 1.0, 1.5, 2.0),
                ("janela", 1.0, 1.5, 2.0, 2.5),
                ("agora", 1.5, 2.0, 2.5, 3.0),
            ],
        ),
        (
            2,
            1.0,
            2.0,
            2.0,
            3.0,
            "sem palavras aqui",
            [
                ("sem", 1.0, 1.333333, 2.0, 2.333333),
                ("palavras", 1.333333, 1.666667, 2.333333, 2.666667),
                ("aqui", 1.666667, 2.0, 2.666667, 3.0),
            ],
        ),
    ]


def test_pipeline_crops_and_portrait_ass_baseline() -> None:
    common: dict[str, Any] = {
        "source_width": 1920,
        "source_height": 1080,
        "target_width": 1080,
        "bottom_h": 960,
        "cy": 0.21,
        "bw": 0.11,
        "bh": 0.17,
    }
    assert _compute_screen_only_crop(cx=0.88, **common) == (1062, 944, 0, 68)
    assert _compute_screen_only_crop(cx=0.12, **common) == (1062, 944, 858, 68)
    assert _compute_screen_only_crop(cx=0.50, **common) == (1062, 944, 0, 68)

    assert _closer_facepip_crop(
        1920,
        1080,
        324,
        576,
        cx=0.43,
        cy=0.38,
        bw=0.20,
        bh=0.28,
    ) == (450, 800, 601, 115)
    assert _closer_facepip_crop(
        1920,
        1080,
        324,
        576,
        cx=0.70,
        cy=0.30,
        bw=0.15,
        bh=0.22,
    ) == (382, 680, 1153, 83)

    ass_transcript = _transcript(
        [
            _sentence(0, 0.0, 1.0, "Olá mundo", with_words=True),
            _sentence(1, 1.0, 2.5, "uma frase sem palavras", with_words=False),
            _sentence(2, 2.6, 4.0, "fim {aqui}", with_words=True),
        ],
        duration=5.0,
    )
    assert _portrait_ass_events(ass_transcript, 5.0) == [
        (0.0, 1.495, "OLÁ MUNDO UMA"),
        (1.495, 2.62, "FRASE SEM PALAVRAS"),
        (2.62, 4.12, "FIM \\{AQUI\\}"),
    ]
