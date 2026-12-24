from __future__ import annotations

import ast
import asyncio
import importlib.util
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    StageManifest,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    find_ffmpeg,
    probe_webm_has_alpha,
    run_ffmpeg_safe,
)

import vf_mograph
import vf_mograph.subject_matte as subject_matte
from vf_mograph.camera_fx import (
    build_camera_fx_keyframes,
    suggest_camera_fx,
)
from vf_mograph.models import (
    MotionGraphicSpec,
    MotionPlacement,
    MotionTemplateKind,
    Perspective25DSpec,
    TextBehindSpec,
)
from vf_mograph.renderer import (
    MotionBrowserSession,
    perspective_preset_corners,
    render_html_alpha_webm,
)
from vf_mograph.subject_matte import (
    matte_health_check,
    render_foreground_alpha_webm,
)
from vf_mograph.templates import (
    compute_min_readable_duration,
    list_templates,
    render_template,
)

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
    "cv2",
    "fastmcp",
    "numpy",
    "PIL",
    "playwright",
    "pydantic",
    "vf_core",
    "rembg",
    "onnxruntime",
}

_ALL_KINDS: list[MotionTemplateKind] = [
    "kpi_counter",
    "bar_chart",
    "lower_third",
    "news_card",
    "kinetic_title",
    "callout_box",
]

_VALID_PARAMS: dict[str, dict] = {
    "kpi_counter": {
        "value_from": 0,
        "value_to": 42,
        "prefix": "R$ ",
        "suffix": "",
        "label": "receita",
        "accent_color": "#FFD60A",
    },
    "bar_chart": {
        "title": "Vendas",
        "bars": [
            {"label": "Jan", "value": 10},
            {"label": "Fev", "value": 20, "color": "#00C2FF"},
        ],
    },
    "lower_third": {
        "name": "Ana Silva",
        "role": "Especialista",
        "accent_color": "#FFD60A",
    },
    "news_card": {
        "source": "VF NEWS",
        "headline": "Mercado em alta",
        "highlight": "hoje",
        "accent_color": "#FFD60A",
    },
    "kinetic_title": {
        "title": "Título Grande",
        "subtitle": "subtítulo aqui",
        "accent_color": "#FFD60A",
    },
    "callout_box": {
        "badge": "NOVO",
        "text": "Veja este detalhe importante",
        "position": "top_right",
        "accent_color": "#FFD60A",
    },
}


def test_motion_isolated_from_sibling_packages() -> None:
    source_dir = Path(vf_mograph.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.level == 0
            ):
                modules = [node.module]
            for module in modules:
                top = module.split(".", 1)[0]
                assert top not in {
                    "vf_cut",
                    "vf_captions",
                    "vf_broll",
                    "vf_audio",
                    "vf_shorts",
                }
                assert (
                    top in sys.stdlib_module_names
                    or top in _ALLOWED_THIRD_PARTY
                ), f"{path}:{module}"


def test_vf_mograph_source_has_no_deprecated_vsync() -> None:
    source_dir = Path(vf_mograph.__file__).parent
    offenders = [
        str(path.relative_to(ROOT))
        for path in sorted(source_dir.rglob("*.py"))
        if '"-vsync"' in path.read_text(encoding="utf-8")
        or "'-vsync'" in path.read_text(encoding="utf-8")
    ]
    assert offenders == []


def test_all_templates_offline_with_virtual_clock() -> None:
    for kind in _ALL_KINDS:
        html = render_template(
            kind,
            _VALID_PARAMS[kind],
            width=640,
            height=360,
            duration_sec=2.0,
        )
        assert "window.__vfSetTime" in html
        assert "background: transparent" in html
        assert "http://" not in html
        assert "https://" not in html
        assert "cdn" not in html.lower()
        assert "requestAnimationFrame" not in html


def test_templates_are_responsive_portrait_9x16() -> None:
    for kind in _ALL_KINDS:
        portrait = render_template(
            kind,
            _VALID_PARAMS[kind],
            width=1080,
            height=1920,
            duration_sec=2.0,
        )
        assert "stage portrait" in portrait
        assert ".stage.portrait" in portrait
        assert "window.__vfSetTime" in portrait

        landscape = render_template(
            kind,
            _VALID_PARAMS[kind],
            width=1920,
            height=1080,
            duration_sec=2.0,
        )
        assert "stage portrait" not in landscape


def test_render_portrait_alpha_webm_real_browser(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kpi_counter",
        _VALID_PARAMS["kpi_counter"],
        width=1080,
        height=1920,
        duration_sec=1.0,
    )
    output = tmp_path / "kpi_portrait.webm"
    probe = render_html_alpha_webm(
        html_content,
        output,
        width=1080,
        height=1920,
        fps=10,
        duration_sec=1.0,
    )
    assert (probe.width, probe.height) == (1080, 1920)
    frame = _extract_png_rgba(output, 0.5, tmp_path)
    assert frame.shape == (1920, 1080, 4)
    assert int(frame[:, :, 3].min()) == 0


def test_template_escapes_xss_text() -> None:
    html = render_template(
        "kinetic_title",
        {
            "title": "<script>alert(1)</script>",
            "subtitle": "<img src=x onerror=alert(2)>",
            "accent_color": "#FFD60A",
        },
    )
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<img src=x onerror=alert(2)>" not in html


def test_graphic_spec_validation() -> None:
    spec = MotionGraphicSpec(
        template="bar_chart",
        params=_VALID_PARAMS["bar_chart"],
    )
    assert spec.duration_sec == 3.5
    with pytest.raises(ValidationError):
        MotionGraphicSpec(
            template="bar_chart",
            params={"title": "Vazio", "bars": []},
        )
    with pytest.raises(ValidationError):
        MotionGraphicSpec(template="kpi_counter", params={})
    with pytest.raises(ValueError, match="unknown_motion_template"):
        render_template(
            "nope",  # type: ignore[arg-type]
            {},
        )


def test_perspective_presets() -> None:
    left = perspective_preset_corners("tilt_left")
    right = perspective_preset_corners("tilt_right")
    assert (left.tl_x, left.tl_y) == (0.12, 0.22)
    assert (left.tr_x, left.tr_y) == (0.88, 0.05)
    assert (right.tl_y, right.bl_y) == (0.05, 0.95)
    assert left.feather == 0.1
    with pytest.raises(ValueError, match="unknown_perspective_preset"):
        perspective_preset_corners("spin")
    custom = Perspective25DSpec(preset="custom", corners=left)
    assert custom.corners is not None
    with pytest.raises(ValidationError):
        Perspective25DSpec(preset="custom")
    with pytest.raises(ValueError, match="matte_window_too_long"):
        TextBehindSpec(
            start_sec=0.0,
            end_sec=12.0,
            text="Título longo demais",
        )


def _extract_png_rgba(
    video: Path,
    seconds: float,
    tmp_path: Path,
) -> np.ndarray:
    ffmpeg = find_ffmpeg()
    raw = tmp_path / f"alpha-{seconds:.2f}.png"
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-c:v",
            "libvpx-vp9",
            "-i",
            str(video),
            "-ss",
            str(seconds),
            "-frames:v",
            "1",
            str(raw),
        ],
        check=True,
        capture_output=True,
        timeout=60,
    )
    with Image.open(raw) as image:
        return np.asarray(image.convert("RGBA"))


def test_render_html_alpha_webm_real_browser(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kpi_counter",
        _VALID_PARAMS["kpi_counter"],
        width=640,
        height=360,
        duration_sec=2.0,
    )
    output = tmp_path / "kpi.webm"
    probe = render_html_alpha_webm(
        html_content,
        output,
        width=640,
        height=360,
        fps=10,
        duration_sec=2.0,
    )
    assert probe.has_video is True
    # ffprobe reports yuv420p + alpha_mode=1 for VP9a; alpha is
    # verified by decoding with libvpx in _extract_png_rgba below
    assert probe.pix_fmt in {"yuva420p", "yuv420p"}
    early = _extract_png_rgba(output, 0.2, tmp_path)
    late = _extract_png_rgba(output, 1.2, tmp_path)
    assert early.shape == late.shape == (360, 640, 4)
    assert int(early[:, :, 3].min()) == 0
    assert int(early[:, :, 3].max()) > 50
    assert int(late[:, :, 3].max()) > 200
    diff = np.abs(
        early.astype(np.int16) - late.astype(np.int16)
    ).max(axis=2)
    assert float((diff > 10).mean()) > 0.001


def test_render_without_browser_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "vf_mograph.renderer.find_windows_browser",
        lambda: None,
    )
    with pytest.raises(CoreMediaError, match="browser"):
        try:
            render_html_alpha_webm(
                "<html></html>",
                tmp_path / "x.webm",
            )
        except CoreMediaError as exc:
            assert exc.code == "browser_not_found"
            raise


def _make_blue_video(path: Path) -> Path:
    ffmpeg = find_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=320x180:d=3:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=3",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        timeout=120.0,
        stage="motion_matte_video",
    )
    return path


def test_extract_frames_real_mp4_without_vsync(tmp_path: Path) -> None:
    video = _make_blue_video(tmp_path / "extract.mp4")
    frames_dir = tmp_path / "frames"
    frames = subject_matte._extract_frames(
        find_ffmpeg(),
        video,
        0.0,
        0.5,
        frames_dir,
        fps=10,
        timeout=60.0,
    )
    assert len(frames) >= 4
    assert all(frame.is_file() for frame in frames)


def test_foreground_matte_with_segment_fn(tmp_path: Path) -> None:
    video = _make_blue_video(tmp_path / "presenter.mp4")

    def segment(frame: np.ndarray) -> np.ndarray:
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        mask[45:135, 80:240] = 255
        return mask

    output = tmp_path / "foreground.webm"
    probe = render_foreground_alpha_webm(
        video,
        0.0,
        1.0,
        output,
        fps=10,
        segment_frame_fn=segment,
    )
    assert probe.has_video is True
    assert probe.pix_fmt in {"yuva420p", "yuv420p"}
    frame = _extract_png_rgba(output, 0.2, tmp_path)
    assert int(frame[90, 160, 3]) > 200
    assert int(frame[5, 5, 3]) == 0

    with pytest.raises(ValueError, match="matte_window_too_long"):
        render_foreground_alpha_webm(
            video,
            0.0,
            12.0,
            tmp_path / "too_long.webm",
            segment_frame_fn=segment,
        )


def test_foreground_matte_caps_15fps_and_progress_callback_best_effort(
    tmp_path: Path,
) -> None:
    video = _make_blue_video(tmp_path / "presenter_cap.mp4")
    seen_frames: list[int] = []

    def segment(frame: np.ndarray) -> np.ndarray:
        seen_frames.append(1)
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        mask[45:135, 80:240] = 255
        return mask

    events: list[tuple[int, int, str]] = []
    probe = render_foreground_alpha_webm(
        video,
        0.0,
        1.0,
        tmp_path / "capped_foreground.webm",
        fps=30,
        segment_frame_fn=segment,
        progress_callback=lambda current, total, message: events.append(
            (current, total, message)
        ),
    )
    assert probe.has_video is True
    assert len(seen_frames) == 15
    assert events[0] == (0, 15, "matte_start")
    assert events[-1][2] == "matte_done"
    assert events[-1][0] == events[-1][1] == 15
    assert all(0 <= current <= total for current, total, _msg in events)
    assert all(total > 0 for _current, total, _msg in events)

    def failing_callback(_current: int, _total: int, _message: str) -> None:
        raise OSError("progress file transiently locked")

    fallback_probe = render_foreground_alpha_webm(
        video,
        0.0,
        0.5,
        tmp_path / "callback_error_foreground.webm",
        fps=10,
        segment_frame_fn=segment,
        progress_callback=failing_callback,
    )
    assert fallback_probe.has_video is True


def test_foreground_matte_missing_dependency_fails_closed(
    tmp_path: Path,
) -> None:
    if importlib.util.find_spec("rembg") is not None:
        pytest.skip("rembg installed; missing-dependency path not testable")
    video = _make_blue_video(tmp_path / "presenter2.mp4")
    with pytest.raises(RuntimeError, match="matte_dependency_missing"):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "nope.webm",
        )


def test_matte_timeout_slow_segment_fn(tmp_path: Path) -> None:
    video = _make_blue_video(tmp_path / "slow_presenter.mp4")

    def slow_segment(frame: np.ndarray) -> np.ndarray:
        time.sleep(1.0)
        return np.zeros(frame.shape[:2], dtype=np.uint8)

    started = time.monotonic()
    with pytest.raises(TimeoutError, match="matte_timeout"):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "slow.webm",
            fps=10,
            segment_frame_fn=slow_segment,
            timeout_sec=0.5,
        )
    assert time.monotonic() - started < 2.0


def test_matte_init_timeout_slow_session_creation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_blue_video(tmp_path / "init_presenter.mp4")
    # The rembg session now runs in a killable subprocess worker, so
    # the fake must be importable by that subprocess via PYTHONPATH.
    fake_dir = tmp_path / "fake_rembg_pkg"
    fake_dir.mkdir()
    (fake_dir / "rembg.py").write_text(
        "\n".join(
            [
                "import time",
                "",
                "def new_session(_name):",
                "    time.sleep(2.0)",
                "    return object()",
                "",
                "def remove(*args, **kwargs):",
                "    return None",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(fake_dir))

    started = time.monotonic()
    with pytest.raises(TimeoutError, match="matte_timeout"):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "init.webm",
            fps=10,
            init_timeout_sec=0.2,
            allow_matte_download=True,
        )
    assert time.monotonic() - started < 2.0


def test_matte_downscale_640_keeps_original_dimensions(
    tmp_path: Path,
) -> None:
    path = tmp_path / "big_presenter.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=1280x720:d=1:r=10",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout=120.0,
        stage="motion_matte_big_video",
    )
    seen_shapes: list[tuple[int, ...]] = []

    def segment(frame: np.ndarray) -> np.ndarray:
        seen_shapes.append(frame.shape)
        mask = np.zeros(frame.shape[:2], dtype=np.uint8)
        mask[90:270, 200:440] = 255
        return mask

    output = tmp_path / "big_foreground.webm"
    probe = render_foreground_alpha_webm(
        path,
        0.0,
        1.0,
        output,
        fps=10,
        segment_frame_fn=segment,
    )
    assert probe.width == 1280
    assert probe.height == 720
    assert seen_shapes
    assert all(shape == (360, 640, 3) for shape in seen_shapes)
    frame = _extract_png_rgba(output, 0.2, tmp_path)
    assert frame.shape == (720, 1280, 4)
    assert int(frame[360, 640, 3]) > 200
    assert int(frame[5, 5, 3]) == 0


def test_motion_render_timeout_is_fast_and_typed(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kinetic_title",
        {"title": "Timeout"},
        width=320,
        height=180,
        duration_sec=2.0,
    )
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="motion_render_timeout"):
        render_html_alpha_webm(
            html_content,
            tmp_path / "slow.webm",
            width=320,
            height=180,
            fps=10,
            duration_sec=5.0,
            timeout_sec=0.5,
        )
    assert time.monotonic() - started < 10.0


def test_matte_health_check_never_downloads() -> None:
    payload = matte_health_check(smoke_test=True)
    assert set(payload) >= {
        "ok",
        "rembg_available",
        "onnxruntime_available",
        "model_cached",
        "model_path",
        "smoke_tested",
    }
    assert payload["model_path"].endswith("u2net_human_seg.onnx")
    if not payload["model_cached"]:
        assert payload["smoke_tested"] is False
        assert payload["smoke_error"] == "matte_not_ready"


def test_camera_fx_keyframes_shapes() -> None:
    width, height, frames = 1280, 720, 90

    def widths(effect: str) -> list[int]:
        return [
            int(item["width"])
            for item in build_camera_fx_keyframes(
                effect,  # type: ignore[arg-type]
                duration_frames=frames,
                width=width,
                height=height,
            )
        ]

    zoom_in = widths("zoom_in")
    assert zoom_in[0] == width
    assert max(zoom_in) == int(round(width * 1.14))
    assert zoom_in[-1] == width
    zoom_out = widths("zoom_out")
    assert zoom_out[0] == width
    assert max(zoom_out) == int(round(width * 1.14))
    assert zoom_out[-1] == width
    punch_in = widths("punch_in")
    assert punch_in[0] == width
    assert max(punch_in) == int(round(width * 1.14))
    assert punch_in[-1] == width
    punch_out = widths("punch_out")
    assert punch_out[0] == width
    assert max(punch_out) == int(round(width * 1.14))
    assert punch_out[-1] == width
    drift = build_camera_fx_keyframes(
        "drift_pan",
        duration_frames=frames,
        width=width,
        height=height,
    )
    assert int(drift[0]["width"]) == width
    assert int(drift[-1]["width"]) == width
    assert (int(drift[0]["x"]), int(drift[0]["y"])) == (0, 0)
    assert (int(drift[-1]["x"]), int(drift[-1]["y"])) == (0, 0)
    assert max(int(item["width"]) for item in drift) == int(
        round(width * 1.06)
    )
    for item in drift:
        if int(item["width"]) > width:
            assert int(item["x"]) <= 0
            assert int(item["x"]) + int(item["width"]) >= width
    all_kfs = build_camera_fx_keyframes(
        "zoom_in", duration_frames=frames, width=width, height=height
    )
    offsets = [int(item["frame_offset"]) for item in all_kfs]
    assert offsets == sorted(set(offsets))
    assert offsets[-1] <= frames - 1


def test_camera_fx_standalone_curves_are_edge_safe_and_capped() -> None:
    width, height, fps = 1280, 720, 30
    effects = (
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "drift_pan",
        "micro_drift",
        "drop_in",
        "drop_out",
        "jump_punch_in",
        "punch_in",
        "punch_out",
        "snap_zoom_in",
        "snap_zoom_out",
        "slow_zoom_in_drop_out",
        "drop_in_slow_zoom_out",
    )
    for effect in effects:
        keyframes = build_camera_fx_keyframes(
            effect,  # type: ignore[arg-type]
            duration_frames=90,
            width=width,
            height=height,
            fps=fps,
        )
        assert keyframes, effect
        for edge in (keyframes[0], keyframes[-1]):
            assert int(edge["x"]) == 0, (effect, edge)
            assert int(edge["y"]) == 0, (effect, edge)
            assert int(edge["width"]) == width, (effect, edge)
            assert int(edge["height"]) == height, (effect, edge)
            assert abs(float(edge["rotation"])) <= 1e-6, (effect, edge)
        intermediate_identity = [
            keyframe
            for keyframe in keyframes
            if 0 < int(keyframe["frame_offset"]) < 89
            and int(keyframe["x"]) == 0
            and int(keyframe["y"]) == 0
            and int(keyframe["width"]) == width
            and int(keyframe["height"]) == height
            and abs(float(keyframe["rotation"])) <= 1e-6
        ]
        assert intermediate_identity == [], effect
        capped = build_camera_fx_keyframes(
            effect,  # type: ignore[arg-type]
            duration_frames=600,
            width=width,
            height=height,
            fps=fps,
        )
        assert int(capped[-1]["frame_offset"]) <= 150 - 1, effect


def _fx_sentence(
    sentence_id: int,
    start: float,
    text: str,
) -> EditedSentence:
    tokens = text.split()
    share = 4.0 / len(tokens)
    return EditedSentence(
        id=sentence_id,
        edited_start_sec=start,
        edited_end_sec=start + 4.0,
        source_start_sec=start,
        source_end_sec=start + 4.0,
        text=text,
        words=[
            EditedWord(
                word=token,
                edited_start_sec=start + index * share,
                edited_end_sec=start + (index + 1) * share,
                source_start_sec=start + index * share,
                source_end_sec=start + (index + 1) * share,
            )
            for index, token in enumerate(tokens)
        ],
    )


def _fx_transcript(
    specs: list[tuple[float, str]],
    *,
    duration: float,
) -> EditedTranscript:
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=[
            _fx_sentence(index, start, text)
            for index, (start, text) in enumerate(specs)
        ],
    )


def _broll_manifest(
    assets: list[tuple[float, float, bool]],
) -> StageManifest:
    return StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id=f"broll_{index}",
                stage="broll",
                kind="video",
                path="/tmp/broll.mp4",
                start_sec=start,
                end_sec=end,
                duration_sec=end - start,
                approved=approved,
            )
            for index, (start, end, approved) in enumerate(assets)
        ],
        created_at_utc="2026-12-10T00:00:00Z",
    )


def test_suggest_camera_fx_rules_and_broll_avoidance() -> None:
    transcript = _fx_transcript(
        [
            (0.0, "gancho inicial forte aqui"),
            (40.0, "mas na verdade o segredo e outro"),
            (80.0, "sao 42% de aumento real agora"),
            (120.0, "pergunta importante para voce?"),
            (160.0, "em resumo e isso tudo agora"),
            (200.0, "fechamento final obrigado a todos"),
        ],
        duration=210.0,
    )
    broll = _broll_manifest(
        [
            (120.0, 124.0, True),
            (40.0, 44.0, False),
        ]
    )

    suggestions = suggest_camera_fx(
        transcript, broll_manifest=broll, max_effects=10
    )

    by_start = {round(item.start_sec): item.effect for item in suggestions}
    assert by_start[0] == "snap_zoom_in"
    assert by_start[40] == "jump_punch_in"
    assert by_start[80] == "jump_punch_in"
    assert 120 not in by_start
    assert by_start[160] == "zoom_out"
    assert by_start[200] == "zoom_out"
    assert all(item.score >= 2.5 for item in suggestions)
    pivot = next(item for item in suggestions if item.start_sec == 40.0)
    assert pivot.spoken_text == "mas na verdade o segredo e outro"
    assert pivot.trigger_reason.startswith("semantic_pivot")



def test_suggest_camera_fx_all_broll_covered_returns_empty() -> None:
    transcript = _fx_transcript(
        [
            (0.0, "linha calma continua aqui"),
            (4.0, "linha calma continua sempre"),
            (8.0, "linha calma continua ainda"),
        ],
        duration=12.0,
    )
    broll = _broll_manifest([(0.0, 12.0, True)])

    assert suggest_camera_fx(transcript, broll_manifest=broll) == []


def test_suggest_camera_fx_ignores_generic_continuous_speech() -> None:
    specs = [
        (100.0 + index * 4.0, "linha calma continua sempre")
        for index in range(11)
    ]
    specs.append((200.0, "em resumo final agora"))
    transcript = _fx_transcript(specs, duration=210.0)

    suggestions = suggest_camera_fx(transcript)

    effects = [item.effect for item in suggestions]
    assert "micro_drift" not in effects
    assert [item.effect for item in suggestions] == ["zoom_out"]
    assert suggestions[0].start_sec == pytest.approx(200.0)


def test_suggest_camera_fx_ignores_isolated_number_without_unit() -> None:
    transcript = _fx_transcript(
        [
            (20.0, "sao 42 itens finais agora"),
            (60.0, "em resumo final agora"),
        ],
        duration=70.0,
    )

    suggestions = suggest_camera_fx(transcript)

    assert [item.start_sec for item in suggestions] == [60.0]
    assert suggestions[0].effect == "zoom_out"


def test_suggest_camera_fx_avoids_motion_manifest_windows() -> None:
    transcript = _fx_transcript(
        [
            (0.0, "gancho inicial forte aqui"),
            (40.0, "mas na verdade o segredo e outro"),
            (120.0, "em resumo final agora"),
        ],
        duration=130.0,
    )
    motion = _broll_manifest([(40.0, 44.0, True)]).model_copy(
        update={"stage": "motion"}
    )

    suggestions = suggest_camera_fx(transcript, motion_manifest=motion)

    starts = {round(item.start_sec) for item in suggestions}
    assert starts == {0, 120}


def test_compute_min_readable_duration_floors_and_cap() -> None:
    rows = [
        {"criterion": "Tempo", "left": "2h", "right": "20min"},
        {"criterion": "Custo", "left": "alto", "right": "baixo"},
        {"criterion": "Risco", "left": "maior", "right": "menor"},
        {"criterion": "Escala", "left": "local", "right": "global"},
    ]
    table = compute_min_readable_duration(
        "comparison_table",
        {
            "title": "Antes x depois",
            "left_header": "Antes",
            "right_header": "Depois",
            "rows": rows,
        },
    )
    assert table >= 7.5
    assert (
        compute_min_readable_duration(
            "kpi_counter", {"value_to": 42, "label": "receita"}
        )
        == 4.5
    )
    assert (
        compute_min_readable_duration(
            "timeline_steps",
            {
                "heading": "Roteiro",
                "steps": [
                    {"title": "Um", "subtitle": "dois"},
                    {"title": "Tres", "subtitle": "quatro"},
                ],
            },
        )
        >= 7.5
    )
    many_words = " ".join(["palavra"] * 40)
    assert (
        compute_min_readable_duration(
            "kinetic_title", {"title": many_words}
        )
        == 12.0
    )


def test_no_template_font_below_readable_floor() -> None:
    import re as _re

    all_params = {**_VALID_PARAMS, **_NEW_TEMPLATE_PARAMS}
    assert len(all_params) == 16
    for name, params in all_params.items():
        html_content = render_template(
            name,  # type: ignore[arg-type]
            params,
            width=1920,
            height=1080,
            duration_sec=2.0,
        )
        css_sizes = [
            int(value)
            for value in _re.findall(r"font-size:\s*(\d+)px", html_content)
        ]
        svg_sizes = [
            int(value)
            for value in _re.findall(r'font-size="(\d+)"', html_content)
        ]
        assert css_sizes, name
        assert min(css_sizes) >= 26, (name, css_sizes)
        assert all(value >= 26 for value in svg_sizes), (name, svg_sizes)
        assert "max-width: 1580px" in html_content or name in {
            "kinetic_title",
            "quote_card",
            "lower_third",
        }


def test_motion_placement_prerendered_webm_without_template() -> None:
    placement = MotionPlacement(
        kind="graphic",
        start_sec=1.0,
        end_sec=3.0,
        local_path="/tmp/g01.webm",
    )
    assert placement.asset_id == ""
    assert placement.template is None
    assert placement.anchor_text == ""
    assert placement.enforce_reading_time is True
    assert placement.allow_broll_overlap is False
    with pytest.raises(ValidationError, match="missing_motion_template"):
        MotionPlacement(
            kind="graphic",
            start_sec=1.0,
            end_sec=3.0,
        )



def test_matte_preflight_not_cached_fails_fast(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_blue_video(tmp_path / "preflight.mp4")
    monkeypatch.setattr(
        subject_matte, "_rembg_available", lambda: True
    )
    monkeypatch.setattr(
        subject_matte, "matte_model_cached", lambda: False
    )
    started = time.monotonic()
    with pytest.raises(
        FileNotFoundError, match="matte_model_not_cached"
    ):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "preflight.webm",
            fps=10,
        )
    assert time.monotonic() - started < 0.5


def test_matte_worker_timeout_kills_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = _make_blue_video(tmp_path / "worker_slow.mp4")
    fake_dir = tmp_path / "fake_rembg_slow"
    fake_dir.mkdir()
    (fake_dir / "rembg.py").write_text(
        "\n".join(
            [
                "import time",
                "",
                "def new_session(_name):",
                "    return object()",
                "",
                "def remove(*args, **kwargs):",
                "    time.sleep(5.0)",
                "    return None",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(fake_dir))
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="matte_timeout"):
        render_foreground_alpha_webm(
            video,
            0.0,
            1.0,
            tmp_path / "worker_slow.webm",
            fps=10,
            timeout_sec=0.5,
            init_timeout_sec=10.0,
            allow_matte_download=True,
        )
    assert time.monotonic() - started < 2.0


def test_render_html_alpha_webm_fps_cap_and_has_alpha(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kinetic_title",
        {"title": "Cap"},
        width=320,
        height=180,
        duration_sec=1.0,
    )
    output = tmp_path / "capped.webm"
    probe = render_html_alpha_webm(
        html_content,
        output,
        width=320,
        height=180,
        fps=60,
        duration_sec=1.0,
    )
    assert probe.fps_den > 0
    assert probe.fps_num / probe.fps_den <= 30.0
    assert probe.total_frames <= 31
    assert probe_webm_has_alpha(output) is True


_NEW_TEMPLATE_PARAMS: dict[str, dict] = {
    "line_chart": {
        "title": "Receita",
        "kicker": "2026",
        "unit": "R$ mil",
        "points": [
            {"label": "Jan", "value": 10},
            {"label": "Fev", "value": 18},
        ],
    },
    "donut_chart": {
        "title": "Participação",
        "center_value": "100%",
        "center_label": "total",
        "slices": [
            {"label": "Desktop", "value": 60},
            {"label": "Mobile", "value": 40},
        ],
    },
    "comparison_table": {
        "title": "Antes x depois",
        "left_header": "Antes",
        "right_header": "Depois",
        "winner": "right",
        "rows": [
            {"criterion": "Tempo", "left": "2h", "right": "20min"}
        ],
    },
    "timeline_steps": {
        "heading": "Roteiro",
        "steps": [
            {"title": "Roteiro", "subtitle": "escreva"},
            {"title": "Grave", "subtitle": "filme"},
        ],
    },
    "quote_card": {
        "quote": "Menos, mas melhor.",
        "author": "Dieter Rams",
        "role": "Designer",
    },
    "bullet_checklist": {
        "title": "Checklist",
        "position": "right",
        "items": ["Item um", "Item dois"],
    },
    "code_block": {
        "title": "exemplo.py",
        "language": "python",
        "lines": ["print('ola')", "print('mundo')"],
        "highlight_lines": [1],
    },
    "terminal_command": {
        "command": "uv run pytest -q",
        "output": ["156 passed"],
    },
    "architecture_flow": {
        "title": "Pipeline",
        "nodes": [
            {"label": "Captura"},
            {"label": "Transcreve"},
            {"label": "Publica"},
        ],
    },
    "prompt_card": {
        "prompt": "Explique o conceito em 3 linhas.",
        "model": "modelo-x",
    },
}


def test_twelve_templates_listed_and_rendered() -> None:
    listed = {item["name"]: item for item in list_templates()}
    assert len(listed) == 16
    for name, params in _NEW_TEMPLATE_PARAMS.items():
        html_content = render_template(
            name,  # type: ignore[arg-type]
            params,
            width=640,
            height=360,
            duration_sec=2.0,
        )
        assert "window.__vfSetTime" in html_content
        assert listed[name]["required"]


def test_new_templates_escape_xss() -> None:
    payload = "<script>alert(1)</script>"
    cases = {
        "line_chart": {**_NEW_TEMPLATE_PARAMS["line_chart"], "title": payload},
        "donut_chart": {
            **_NEW_TEMPLATE_PARAMS["donut_chart"],
            "title": payload,
        },
        "comparison_table": {
            **_NEW_TEMPLATE_PARAMS["comparison_table"],
            "left_header": payload,
        },
        "timeline_steps": {
            **_NEW_TEMPLATE_PARAMS["timeline_steps"],
            "heading": payload,
        },
        "quote_card": {
            **_NEW_TEMPLATE_PARAMS["quote_card"],
            "quote": payload,
        },
        "bullet_checklist": {
            **_NEW_TEMPLATE_PARAMS["bullet_checklist"],
            "items": [payload],
        },
    }
    for name, params in cases.items():
        html_content = render_template(
            name,  # type: ignore[arg-type]
            params,
            width=640,
            height=360,
            duration_sec=1.0,
        )
        assert "<script>alert(1)" not in html_content


def test_new_template_param_validation() -> None:
    with pytest.raises(
        ValueError, match="line_chart_requires_two_points"
    ):
        render_template(
            "line_chart",
            {"title": "T", "points": [{"label": "A", "value": 1}]},
        )
    with pytest.raises(
        ValueError, match="donut_chart_positive_values_required"
    ):
        render_template(
            "donut_chart",
            {
                "title": "T",
                "slices": [
                    {"label": "A", "value": 0},
                    {"label": "B", "value": 0},
                ],
            },
        )
    with pytest.raises(ValidationError, match="line_chart_requires_two_points"):
        MotionGraphicSpec(
            template="line_chart",
            params={"title": "T", "points": []},
        )


def test_template_theme_injection_and_explicit_accent_priority(
    tmp_path: Path,
) -> None:
    themed = render_template(
        "line_chart",
        _NEW_TEMPLATE_PARAMS["line_chart"],
        theme="bernardes_ai",
    )
    assert "--vf-accent:#38BDF8" in themed

    custom = tmp_path / "tema.json"
    custom.write_text(
        '{"name": "custom", "accent_color": "#112233",'
        ' "secondary_color": "#445566"}',
        encoding="utf-8",
    )
    by_path = render_template(
        "quote_card",
        _NEW_TEMPLATE_PARAMS["quote_card"],
        theme_path=str(custom),
    )
    assert "--vf-accent:#112233" in by_path

    explicit = render_template(
        "kpi_counter",
        {"value_to": 5, "label": "x", "accent_color": "#FF0000"},
        theme="bernardes_ai",
    )
    assert "#FF0000" in explicit


def test_template_portrait_layout() -> None:
    html_content = render_template(
        "comparison_table",
        _NEW_TEMPLATE_PARAMS["comparison_table"],
        width=1080,
        height=1920,
    )
    assert "stage portrait" in html_content
    assert ".stage.portrait .wide-card" in html_content


def test_new_camera_fx_effects_keyframes() -> None:
    def widths(effect: str) -> list[int]:
        return [
            int(item["width"])
            for item in build_camera_fx_keyframes(
                effect,  # type: ignore[arg-type]
                duration_frames=90,
                width=1280,
                height=720,
                fps=30,
            )
        ]

    jump = build_camera_fx_keyframes(
        "jump_punch_in",
        duration_frames=90,
        width=1280,
        height=720,
        fps=30,
    )
    assert int(jump[0]["width"]) == 1280
    assert max(int(item["width"]) for item in jump) == int(
        round(1280 * 1.15)
    )
    assert int(jump[-1]["width"]) == 1280

    snap_in = build_camera_fx_keyframes(
        "snap_zoom_in",
        duration_frames=90,
        width=1280,
        height=720,
        fps=30,
    )
    assert int(snap_in[1]["frame_offset"]) == 6
    assert int(snap_in[1]["width"]) == int(round(1280 * 1.14))
    assert int(snap_in[0]["width"]) == 1280
    assert int(snap_in[-1]["width"]) == 1280

    snap_out = build_camera_fx_keyframes(
        "snap_zoom_out",
        duration_frames=90,
        width=1280,
        height=720,
        fps=30,
    )
    assert int(snap_out[0]["width"]) == 1280
    assert max(int(item["width"]) for item in snap_out) == int(
        round(1280 * 1.18)
    )
    assert int(snap_out[-1]["width"]) == 1280

    micro = build_camera_fx_keyframes(
        "micro_drift",
        duration_frames=90,
        width=1280,
        height=720,
        fps=30,
    )
    assert 5 <= len(micro) <= 7
    assert all(
        abs(float(item["rotation"])) <= 0.3 for item in micro
    )
    assert any(
        abs(float(item["rotation"])) > 0.05 for item in micro
    )
    assert int(micro[0]["width"]) == 1280
    assert int(micro[-1]["width"]) == 1280
    assert max(int(item["width"]) for item in micro) == int(
        round(1280 * 1.04)
    )


def test_browser_session_single_launch_two_renders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    launches = {"count": 0}
    original_launch = __import__(
        "vf_mograph.renderer", fromlist=["_launch_browser"]
    )._launch_browser

    def counting_launch(playwright, executable, *args, **kwargs):
        launches["count"] += 1
        return original_launch(playwright, executable, *args, **kwargs)

    monkeypatch.setattr(
        "vf_mograph.renderer._launch_browser", counting_launch
    )
    with MotionBrowserSession() as session:
        for index in range(2):
            html_content = render_template(
                "kinetic_title",
                {"title": f"T {index}"},
                width=320,
                height=180,
                duration_sec=1.0,
            )
            dest = tmp_path / f"shared{index}.webm"
            probe = render_html_alpha_webm(
                html_content,
                dest,
                width=320,
                height=180,
                fps=10,
                duration_sec=1.0,
                browser=session.browser,
            )
            assert probe.has_video is True
            assert probe_webm_has_alpha(dest) is True
    assert launches["count"] == 1


@pytest.mark.integration
def test_new_template_real_render_has_alpha(tmp_path: Path) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    for name in ("line_chart", "comparison_table"):
        output = tmp_path / f"{name}.webm"
        html_content = render_template(
            name,  # type: ignore[arg-type]
            _NEW_TEMPLATE_PARAMS[name],
            width=640,
            height=360,
            duration_sec=1.5,
        )
        probe = render_html_alpha_webm(
            html_content,
            output,
            width=640,
            height=360,
            fps=10,
            duration_sec=1.5,
        )
        assert probe.has_video is True
        assert probe_webm_has_alpha(output) is True


def test_browser_session_inside_event_loop_single_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    launches = {"count": 0}
    original_launch = __import__(
        "vf_mograph.renderer", fromlist=["_launch_browser"]
    )._launch_browser

    def counting_launch(playwright, executable, *args, **kwargs):
        launches["count"] += 1
        return original_launch(playwright, executable, *args, **kwargs)

    monkeypatch.setattr(
        "vf_mograph.renderer._launch_browser", counting_launch
    )

    async def _run() -> list[Path]:
        outputs: list[Path] = []
        with MotionBrowserSession() as session:
            assert session._executor is not None
            for index in range(2):
                html_content = render_template(
                    "kinetic_title",
                    {"title": f"A {index}"},
                    width=320,
                    height=180,
                    duration_sec=1.0,
                )
                dest = tmp_path / f"async{index}.webm"
                probe = render_html_alpha_webm(
                    html_content,
                    dest,
                    width=320,
                    height=180,
                    fps=10,
                    duration_sec=1.0,
                    browser=session,
                )
                assert probe.has_video is True
                assert probe_webm_has_alpha(dest) is True
                outputs.append(dest)
            assert session.browser is not None
            assert session._executor is not None
        assert session.browser is None
        assert session._executor is None
        return outputs

    outputs = asyncio.run(_run())
    assert len(outputs) == 2
    assert launches["count"] == 1


def test_isolated_render_real_alpha(tmp_path: Path) -> None:
    from vf_mograph.renderer import render_html_alpha_webm_isolated

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kinetic_title",
        {"title": "Isolado"},
        width=320,
        height=180,
        duration_sec=1.0,
    )
    dest = tmp_path / "isolated.webm"
    probe = render_html_alpha_webm_isolated(
        html_content,
        dest,
        width=320,
        height=180,
        fps=10,
        duration_sec=1.0,
    )
    assert probe.has_video is True
    assert dest.is_file()
    assert probe_webm_has_alpha(dest) is True


def test_isolated_render_timeout_kills_worker_fast(
    tmp_path: Path,
) -> None:
    from vf_mograph.renderer import render_html_alpha_webm_isolated

    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    html_content = render_template(
        "kinetic_title",
        {"title": "Lento"},
        width=320,
        height=180,
        duration_sec=1.0,
    )
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="motion_render_timeout"):
        render_html_alpha_webm_isolated(
            html_content,
            tmp_path / "slow.webm",
            width=320,
            height=180,
            fps=10,
            duration_sec=1.0,
            timeout_sec=0.05,
        )
    assert time.monotonic() - started < 3.0


def test_render_template_rejects_nan_and_inf_values() -> None:
    line_html = render_template(
        "line_chart",
        {
            "title": "Serie",
            "points": [
                {"label": "jan", "value": float("nan")},
                {"label": "fev", "value": float("inf")},
                {"label": "mar", "value": 3},
            ],
        },
        width=640,
        height=360,
        duration_sec=1.0,
    )
    assert "NaN" not in line_html
    assert "Infinity" not in line_html
    assert "nan" not in line_html.casefold().replace("finance", "")

    donut_html = render_template(
        "donut_chart",
        {
            "title": "Parte",
            "slices": [
                {"label": "a", "value": float("nan")},
                {"label": "b", "value": 2},
            ],
        },
        width=640,
        height=360,
        duration_sec=1.0,
    )
    assert "NaN" not in donut_html
    assert "Infinity" not in donut_html


def test_suggest_camera_fx_snaps_to_v1_cut() -> None:
    from vf_core.envelope import BaseTimeline
    from vf_core.kdenlive import (
        KdenliveAsset,
        KdenliveClipItem,
        KdenliveProfile,
        KdenliveTrackSpec,
    )

    from vf_mograph.camera_fx import suggest_camera_fx

    def _sentence(sid: int, start: float, end: float, text: str):
        words = text.split()
        step = (end - start) / len(words)
        return EditedSentence(
            id=sid,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
            text=text,
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=start + i * step,
                    edited_end_sec=start + (i + 1) * step,
                    source_start_sec=start + i * step,
                    source_end_sec=start + (i + 1) * step,
                )
                for i, word in enumerate(words)
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1280,
        height=720,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[
            _sentence(0, 10.15, 12.0, "voce ja viu isso aqui?"),
        ],
    )
    clips = [
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=0,
            source_in_frame=0,
            duration_frames=300,
            av_group_key="cut-1",
        ),
        KdenliveClipItem(
            asset_id="source",
            timeline_in_frame=300,
            source_in_frame=300,
            duration_frames=300,
            av_group_key="cut-2",
        ),
    ]
    base = BaseTimeline(
        source_video="/tmp/source.mp4",
        edited_duration_sec=20.0,
        profile=KdenliveProfile(
            width=1280, height=720, fps_num=30, fps_den=1
        ),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path="/tmp/source.mp4",
                kind="video",
                duration_frames=600,
                width=1280,
                height=720,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="V1", kind="video", clips=clips),
            KdenliveTrackSpec(name="A1", kind="audio", clips=clips),
        ],
    )
    suggestions = suggest_camera_fx(
        transcript, base_timeline=base
    )
    assert suggestions
    assert suggestions[0].start_sec == pytest.approx(10.0)


def test_snap_to_v1_boundaries_rejects_blocked_and_shrink() -> None:
    from types import SimpleNamespace

    from vf_mograph.camera_fx import _snap_to_v1_boundaries
    from vf_mograph.models import CameraFxSuggestion

    def _clip(start_frame: int, duration: int):
        return SimpleNamespace(
            timeline_in_frame=start_frame,
            duration_frames=duration,
        )

    base = SimpleNamespace(
        profile=SimpleNamespace(fps_num=30, fps_den=1),
        tracks=[
            SimpleNamespace(
                kind="video",
                clips=[_clip(0, 300), _clip(300, 300)],
            )
        ],
    )
    blocked = [
        CameraFxSuggestion(
            start_sec=10.15, end_sec=12.0, effect="punch_in"
        )
    ]
    snapped = _snap_to_v1_boundaries(
        blocked, base, blocked_windows=[(9.5, 10.5)], duration_sec=20.0
    )
    # Snapping start to the 10.0 cut would intersect the blocked
    # window, so the original edge is kept.
    assert snapped[0].start_sec == pytest.approx(10.15)

    shrinking = [
        CameraFxSuggestion(
            start_sec=9.9, end_sec=10.4, effect="punch_in"
        )
    ]
    snapped2 = _snap_to_v1_boundaries(
        shrinking, base, blocked_windows=[], duration_sec=20.0
    )
    # Either snap would shrink below 1.0 s: keep original edges.
    assert snapped2[0].start_sec == pytest.approx(9.9)
    assert snapped2[0].end_sec == pytest.approx(10.4)

    beyond = [
        CameraFxSuggestion(
            start_sec=18.0, end_sec=19.9, effect="punch_in"
        )
    ]
    snapped3 = _snap_to_v1_boundaries(
        beyond, base, blocked_windows=[], duration_sec=19.95
    )
    assert snapped3[0].end_sec == pytest.approx(19.9)

    free = [
        CameraFxSuggestion(
            start_sec=10.15, end_sec=12.0, effect="punch_in"
        )
    ]
    snapped4 = _snap_to_v1_boundaries(
        free, base, blocked_windows=[], duration_sec=20.0
    )
    assert snapped4[0].start_sec == pytest.approx(10.0)


def test_quote_card_long_quote_no_overlap_or_header() -> None:
    quote = " ".join(["palavra"] * 30)
    html_content = render_template(
        "quote_card", {"quote": quote}
    )
    assert "FAA" not in html_content
    assert "quote-mark" in html_content
    # Decorative quote glyph is its own block, never absolute.
    mark_block = html_content.split(".quote-mark", 1)[1].split("}", 1)[0]
    assert "display: block" in mark_block
    assert "absolute" not in mark_block
    # 239-char quote truncates at a word boundary with ellipsis
    # and shrinks the font tier.
    assert "font-size:34px" in html_content
    over = render_template(
        "quote_card", {"quote": " ".join(["termo"] * 60)}
    )
    assert "…" in over
    assert "FAA" not in over


def test_real_render_lower_third_and_quote_have_alpha(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    cases = {
        "lower_third": {"name": "Ana Silva", "role": "Especialista"},
        "quote_card": {
            "quote": "Menos, mas melhor sempre.",
            "author": "Dieter Rams",
        },
    }
    for template, params in cases.items():
        html_content = render_template(
            template, params, width=640, height=360
        )
        out = tmp_path / f"{template}.webm"
        probe = render_html_alpha_webm(
            html_content,
            out,
            width=640,
            height=360,
            fps=10,
            duration_sec=0.5,
        )
        assert probe.has_video
        assert probe_webm_has_alpha(out) is True


def test_technical_templates_render_and_escape() -> None:
    code_html = render_template(
        "code_block",
        {
            "language": "python",
            "lines": ["<script>alert(1)</script>", "a & b"],
            "highlight_lines": [1],
        },
    )
    assert "&lt;script&gt;" in code_html
    assert "<script>alert" not in code_html
    assert "code-line hl" in code_html
    flow_html = render_template(
        "architecture_flow",
        {"nodes": [{"label": "A"}, {"label": "B"}, {"label": "C"}]},
    )
    assert "flow-label" in flow_html
    assert flow_html.count("fn0") >= 1
    with pytest.raises(
        ValueError, match="architecture_flow:nodes"
    ):
        render_template("architecture_flow", {"nodes": []})


def test_terminal_command_webm_has_alpha(tmp_path: Path) -> None:
    html_content = render_template(
        "terminal_command",
        {"command": "uv run pytest -q", "output": ["156 passed"]},
        width=320,
        height=180,
        duration_sec=1.0,
    )
    output = tmp_path / "terminal.webm"
    render_html_alpha_webm(
        html_content,
        output,
        width=320,
        height=180,
        fps=30,
        duration_sec=1.0,
    )
    assert probe_webm_has_alpha(output) is True


def test_camera_fx_hard_cut_curves() -> None:
    def scales(effect: str, frames: int = 90):
        kfs = build_camera_fx_keyframes(
            effect,  # type: ignore[arg-type]
            duration_frames=frames,
            width=1920,
            height=1080,
        )
        return [
            (int(k["frame_offset"]), round(int(k["width"]) / 1920, 3))
            for k in kfs
        ]

    drop_in = scales("drop_in")
    assert drop_in[0] == (0, 1.0)
    assert drop_in[-1] == (89, 1.0)
    assert max(scale for _offset, scale in drop_in) == 1.14
    assert drop_in[1][0] > 1
    drop_out = scales("drop_out")
    assert drop_out[0] == (0, 1.0)
    assert drop_out[-1] == (89, 1.0)
    assert max(scale for _offset, scale in drop_out) == 1.14
    combo_in = scales("drop_in_slow_zoom_out")
    assert combo_in[0] == (0, 1.0)
    assert combo_in[-1] == (89, 1.0)
    assert max(scale for _offset, scale in combo_in) == 1.14
    combo_out = scales("slow_zoom_in_drop_out")
    assert combo_out[0] == (0, 1.0)
    assert combo_out[-1] == (89, 1.0)
    assert max(scale for _offset, scale in combo_out) == 1.14
    tiny = scales("drop_out", frames=2)
    offsets = [offset for offset, _s in tiny]
    assert offsets == sorted(set(offsets))


def test_suggest_camera_fx_hybrid_fills_without_repeat() -> None:
    from vf_mograph.camera_fx import suggest_camera_fx

    sentences = []
    for index in range(24):
        start = index * 5.0
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=start + 4.0,
                source_start_sec=start,
                source_end_sec=start + 4.0,
                text=f"frase comum numero {index} aqui",
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start,
                        edited_end_sec=start + 1.0,
                        source_start_sec=start,
                        source_end_sec=start + 1.0,
                    )
                    for token in "frase comum numero aqui".split()
                ],
            )
        )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=120.0,
        sentences=sentences,
    )
    broll = StageManifest(
        stage="broll",
        base_video="/tmp/source.mp4",
        assets=[
            AssetEntry(
                asset_id="b1",
                stage="broll",
                kind="video",
                path="/tmp/b.mp4",
                start_sec=30.0,
                end_sec=60.0,
                duration_sec=30.0,
            )
        ],
        created_at_utc="2026-12-12T00:00:00Z",
    )
    allowed = [
        "zoom_in",
        "zoom_out",
        "drop_in",
        "drop_out",
        "drop_in_slow_zoom_out",
        "slow_zoom_in_drop_out",
    ]
    suggestions = suggest_camera_fx(
        transcript,
        broll_manifest=broll,
        max_effects=20,
        mode="hybrid",
        allowed_effects=allowed,  # type: ignore[arg-type]
    )
    assert suggestions
    for item in suggestions:
        assert item.effect in allowed
        assert not (
            item.start_sec < 60.0 and item.end_sec > 30.0
        )
    for previous, current in zip(
        suggestions, suggestions[1:], strict=False
    ):
        assert current.effect != previous.effect
    assert any(item.start_sec < 30.0 for item in suggestions)
    assert any(item.start_sec >= 60.0 for item in suggestions)


def test_suggest_camera_fx_hybrid_spoken_text_and_allow_cadence_fill() -> None:
    specs = [
        (index * 5.0, f"frase comum numero {index} aqui")
        for index in range(24)
    ]
    transcript = _fx_transcript(specs, duration=120.0)
    allowed = [
        "zoom_in",
        "zoom_out",
        "drop_in",
        "drop_out",
        "drop_in_slow_zoom_out",
        "slow_zoom_in_drop_out",
    ]
    suggestions = suggest_camera_fx(
        transcript,
        max_effects=20,
        mode="hybrid",
        allowed_effects=allowed,  # type: ignore[arg-type]
    )
    assert suggestions
    assert any(item.reason == "cadence_fill" for item in suggestions)
    assert all(item.spoken_text.strip() for item in suggestions)
    sentence_texts = {sentence.text for sentence in transcript.sentences}
    for item in suggestions:
        if item.reason == "cadence_fill":
            assert item.spoken_text in sentence_texts

    disabled = suggest_camera_fx(
        transcript,
        max_effects=20,
        mode="hybrid",
        allowed_effects=allowed,  # type: ignore[arg-type]
        allow_cadence_fill=False,
    )
    assert disabled
    assert all(item.reason != "cadence_fill" for item in disabled)
    assert all(item.spoken_text.strip() for item in disabled)

    sparse = _fx_transcript(
        [(0.0, "gancho inicial forte aqui")],
        duration=80.0,
    )
    sparse_suggestions = suggest_camera_fx(
        sparse,
        max_effects=20,
        mode="cadence",
        allowed_effects=allowed,  # type: ignore[arg-type]
    )
    assert all(item.spoken_text.strip() for item in sparse_suggestions)
    assert all(
        item.reason != "cadence_fill" for item in sparse_suggestions
    )


def test_placement_duration_sec_derives_end() -> None:
    placement = MotionPlacement(
        kind="graphic",
        template="lower_third",
        start_sec=5.0,
        duration_sec=4.0,
        params={"name": "Ana"},
    )
    assert placement.end_sec == 9.0
    with pytest.raises(ValidationError) as excinfo:
        MotionPlacement(
            kind="graphic",
            template="lower_third",
            start_sec=5.0,
            params={"name": "Ana"},
        )
    assert "duration_sec" in str(excinfo.value)


def test_batch_render_single_browser_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_mograph.renderer as renderer_module
    from vf_mograph.renderer import (
        HtmlBatchRenderJob,
        render_html_alpha_webm_batch,
    )
    from vf_mograph.templates import render_template

    launches = {"count": 0}
    real_launch = renderer_module._launch_browser

    def counting_launch(*args, **kwargs):
        launches["count"] += 1
        return real_launch(*args, **kwargs)

    monkeypatch.setattr(
        renderer_module, "_launch_browser", counting_launch
    )
    jobs = []
    for index in range(2):
        html = render_template(
            "terminal_command",
            {"command": f"echo {index}", "output": ["ok"]},
            width=320,
            height=180,
            duration_sec=1.0,
        )
        jobs.append(
            HtmlBatchRenderJob(
                html_content=html,
                output_webm=tmp_path / f"batch{index}.webm",
                asset_id=f"g{index}",
                width=320,
                height=180,
                fps=30,
                duration_sec=1.0,
            )
        )
    events: list[dict] = []
    probes, errors = render_html_alpha_webm_batch(
        jobs,
        per_item_timeout_sec=60.0,
        progress_callback=events.append,
    )
    assert errors == {}
    assert launches["count"] == 1
    for index in range(2):
        assert probe_webm_has_alpha(
            tmp_path / f"batch{index}.webm"
        ) is True
    kinds = [event["type"] for event in events]
    assert kinds.count("item_started") == 2
    assert kinds.count("item_done") == 2
    assert probes[f"g{0}"].has_video is True


def test_suggest_camera_fx_avoids_occupancy_windows() -> None:
    from vf_core.timeline_occupancy import (
        OccupancyInterval,
        TimelineOccupancy,
    )

    transcript = _fx_transcript(
        [
            (0.0, "gancho inicial forte aqui"),
            (40.0, "mas na verdade o segredo e outro"),
            (200.0, "fechamento final obrigado a todos"),
        ],
        duration=210.0,
    )
    occupancy = TimelineOccupancy(
        windows=[
            OccupancyInterval(track="V2", start_sec=0.0, end_sec=4.0),
            OccupancyInterval(
                track="screen_recording", start_sec=40.0, end_sec=44.0
            ),
            OccupancyInterval(track="V3", start_sec=80.0, end_sec=90.0),
        ]
    )
    suggestions = suggest_camera_fx(
        transcript, occupancy=occupancy, max_effects=10
    )
    starts = [round(item.start_sec) for item in suggestions]
    assert 0 not in starts
    assert 40 not in starts
    assert 200 in starts


def test_all_templates_dock_classes_and_contrast() -> None:
    entries = list_templates()
    assert len(entries) == 16
    for entry in entries:
        name = entry["name"]
        params = entry["example_params"]
        right = render_template(
            name,
            params,
            width=1920,
            height=1080,
            duration_sec=2.0,
            dock="right",
        )
        assert "dock-right" in right, name
        assert ".stage.dock-right" in right, name
        assert "max-width: 38vw" in right, name
        assert "rgba(15, 23, 42, 0.94)" in right, name
        bottom = render_template(
            name,
            params,
            width=1920,
            height=1080,
            duration_sec=2.0,
            dock="bottom",
        )
        assert "dock-bottom" in bottom, name
        assert ".stage.dock-bottom" in bottom, name
        assert "max-width: 82vw" in bottom, name
        assert "var(--vf-bottom-safe" in bottom, name
        auto = render_template(
            name,
            params,
            width=1920,
            height=1080,
            duration_sec=2.0,
        )
        assert 'class="stage dock-center"' not in auto, name
        assert 'class="stage portrait dock-center"' not in auto, name


def test_dock_right_keeps_face_rect_transparent(
    tmp_path: Path,
) -> None:
    if find_windows_browser() is None:
        pytest.skip("no local Edge/Chrome browser found")
    cases = {
        "quote_card": {
            "quote": "Menos, mas melhor.",
            "author": "Dieter Rams",
            "role": "Designer",
        },
        "kpi_counter": _VALID_PARAMS["kpi_counter"],
    }
    for name, params in cases.items():
        html_content = render_template(
            name,  # type: ignore[arg-type]
            params,
            width=1920,
            height=1080,
            duration_sec=1.0,
            dock="right",
        )
        output = tmp_path / f"{name}_dock.webm"
        render_html_alpha_webm(
            html_content,
            output,
            width=1920,
            height=1080,
            fps=10,
            duration_sec=1.0,
        )
        frame = _extract_png_rgba(output, 0.5, tmp_path)
        assert frame.shape == (1080, 1920, 4), name
        alpha = frame[:, :, 3]
        assert int(alpha.max()) > 0, name
        face_rect = alpha[180:680, 720:1140]
        assert int(face_rect.max()) == 0, name


def test_motion_placement_template_kind_coercion() -> None:
    coerced = MotionPlacement(
        asset_id="g01",
        kind="lower_third",  # type: ignore[arg-type]
        start_sec=0.5,
        end_sec=2.0,
        params={"name": "Ana"},
    )
    assert coerced.kind == "graphic"
    assert coerced.template == "lower_third"
    with pytest.raises(ValidationError):
        MotionPlacement(
            asset_id="g02",
            kind="lower_third",  # type: ignore[arg-type]
            template="bar_chart",
            start_sec=0.5,
            end_sec=2.0,
            params={"name": "Ana"},
        )
    with pytest.raises(ValidationError):
        MotionPlacement(
            asset_id="g03",
            kind="invalido",  # type: ignore[arg-type]
            start_sec=0.5,
            end_sec=2.0,
        )


def test_text_behind_sign_breaks_long_text_balanced() -> None:
    from vf_mograph.templates import _text_behind_sign

    long_text = "Uma frase bem longa para o letreiro"
    html = _text_behind_sign(long_text)
    assert html.count("<br>") == 1
    assert "max-width: 78vw" in html
    assert "line-height: 0.94" in html
    left, right = html.split(
        '<div class="kinetic-title"', 1
    )[1].split("</div>", 1)[0].split("<br>")
    left_text = left.rsplit(">", 1)[-1]
    right_text = right
    assert abs(len(left_text) - len(right_text)) <= 6
    short_html = _text_behind_sign("Oi")
    assert "<br>" not in short_html
    rendered = render_template(
        "kinetic_title",
        {"title": long_text},
        width=1920,
        height=1080,
        duration_sec=2.0,
    )
    assert "<br>" in rendered
    assert "max-width: 78vw" in rendered
    assert "line-height: 0.94" in rendered
    params_html = _text_behind_sign(
        {"text": long_text, "subtitle": "sub"}
    )
    assert "<br>" in params_html
    assert "sub" in params_html



def test_cache_store_streams_without_read_bytes_and_is_atomic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_mograph import cache as cache_module
    from vf_mograph.cache import cache_file_path, cache_store

    source = tmp_path / "rendered.webm"
    payload = b"streamed-video-bytes" * 1024
    source.write_bytes(payload)
    cache_dir = tmp_path / "cache"
    key = "b" * 64

    original_read_bytes = Path.read_bytes

    def _forbidden_read_bytes(self: Path) -> bytes:
        if self == source:
            raise AssertionError("cache_store must stream with shutil.copyfile")
        return original_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", _forbidden_read_bytes)
    stored = cache_store(cache_dir, key, source, suffix=".webm")

    assert stored == cache_file_path(cache_dir, key, suffix=".webm")
    with stored.open("rb") as handle:
        assert handle.read() == payload
    assert not list(cache_dir.glob(".*.tmp"))

    def _failing_copyfile(_src: object, dst: object) -> None:
        Path(dst).write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(cache_module.shutil, "copyfile", _failing_copyfile)
    with pytest.raises(OSError, match="disk full"):
        cache_store(cache_dir, "c" * 64, source, suffix=".webm")
    failed_target = cache_file_path(cache_dir, "c" * 64, suffix=".webm")
    assert not failed_target.exists()
    assert not list(cache_dir.glob(".*.tmp"))


def test_encode_png_stream_broken_pipe_reports_stderr(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_mograph.cards_engine import compat as compat_module

    output = tmp_path / "broken.mp4"

    class _BrokenStdin:
        def write(self, _data: bytes) -> int:
            raise BrokenPipeError("pipe closed")

        def close(self) -> None:
            return None

    class _FakeProcess:
        def __init__(self) -> None:
            self.stdin = _BrokenStdin()
            self.stdout = None
            self.returncode: int | None = None

        def poll(self) -> int | None:
            return self.returncode

        def wait(self, timeout: float | None = None) -> int:
            _ = timeout
            self.returncode = 1
            return 1

        def kill(self) -> None:
            self.returncode = 1

    def _fake_popen(_cmd: object, **kwargs: object) -> _FakeProcess:
        stderr_handle = kwargs.get("stderr")
        if stderr_handle is not None:
            stderr_handle.write(b"Unknown encoder 'libx264'\n")
            stderr_handle.flush()
        return _FakeProcess()

    monkeypatch.setattr(compat_module, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(compat_module.subprocess, "Popen", _fake_popen)
    with pytest.raises(compat_module.MediaProcessingError) as exc_info:
        compat_module.encode_png_stream(
            [b"png-frame"],
            output,
            fps=5,
            alpha=False,
        )
    assert "Unknown encoder 'libx264'" in str(exc_info.value)
    assert not output.exists()


def test_require_vp9_encoder_caches_probe_per_executable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from vf_mograph.cards_engine import compat as compat_module

    calls: list[list[str]] = []

    def _fake_run(command: list[str], **_kwargs: object) -> SimpleNamespace:
        calls.append(list(command))
        return SimpleNamespace(
            returncode=0,
            stdout="Encoders:\n V..... libvpx-vp9 VP9",
            stderr="",
        )

    monkeypatch.setattr(compat_module.subprocess, "run", _fake_run)
    executable = "ffmpeg-cached-vp9-probe"
    compat_module._vp9_encoder_available.cache_clear()
    try:
        compat_module.require_vp9_encoder(executable)
        compat_module.require_vp9_encoder(executable)
    finally:
        compat_module._vp9_encoder_available.cache_clear()
    assert len(calls) == 1
