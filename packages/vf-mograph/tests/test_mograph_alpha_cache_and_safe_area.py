"""Tests for WebM VP9 Alpha, deterministic cache, safe areas and camera FX."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import ValidationError
from vf_core.browser import find_windows_browser
from vf_core.contracts import AssetTimingMeta, read_json_model
from vf_core.ffmpeg import find_ffmpeg, probe_webm_has_alpha

import vf_mograph.cli as cli_module
import vf_mograph.service as service_module
from vf_mograph.cache import (
    CACHE_SCHEMA_VERSION,
    cache_file_path,
    cache_lookup,
    cache_store,
    compute_cache_key,
    validate_cache_file,
)
from vf_mograph.camera_fx import build_camera_fx_keyframes
from vf_mograph.cards_engine import compat as compat_module
from vf_mograph.cards_engine.cards import CARD_EXAMPLES
from vf_mograph.models import (
    MotionGraphicSpec,
    MotionRenderError,
    MotionRenderManifest,
)
from vf_mograph.renderer import render_html_alpha_webm
from vf_mograph.service import (
    render_card_asset,
    render_motion_template_asset,
)
from vf_mograph.templates import render_template


def _browser_available() -> bool:
    return bool(
        find_windows_browser()
        or shutil.which("google-chrome")
        or shutil.which("google-chrome-stable")
        or shutil.which("chromium")
        or shutil.which("chromium-browser")
    )


def _make_alpha_webm(path: Path) -> Path:
    command = [
        find_ffmpeg(),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=c=red:s=64x64:d=0.2:r=5",
        "-vf",
        "format=rgba,geq=r=255:g=0:b=0:a='if(lt(X,W/2),0,255)'",
        "-c:v",
        "libvpx-vp9",
        "-pix_fmt",
        "yuva420p",
        "-auto-alt-ref",
        "0",
        "-b:v",
        "0",
        "-crf",
        "30",
        str(path),
    ]
    completed = subprocess.run(
        command,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stderr
    assert probe_webm_has_alpha(path) is True
    return path


def test_cache_key_is_canonical_and_sensitive() -> None:
    first = compute_cache_key(
        template="card:stat",
        version="1",
        params={"label": "A", "value": 10},
        style={"theme": "dark"},
        aspect_preset="portrait_9_16",
        fps=30,
        duration_sec=2.0,
        alpha=True,
    )
    reordered = compute_cache_key(
        template="card:stat",
        version="1",
        params={"value": 10, "label": "A"},
        style={"theme": "dark"},
        aspect_preset="portrait_9_16",
        fps=30,
        duration_sec=2.0,
        alpha=True,
    )
    assert first == reordered
    assert len(first) == 64
    for changed in (
        compute_cache_key(
            template="card:stat",
            version="1",
            params={"label": "B", "value": 10},
            style={"theme": "dark"},
            aspect_preset="portrait_9_16",
            fps=30,
            duration_sec=2.0,
            alpha=True,
        ),
        compute_cache_key(
            template="card:stat",
            version="1",
            params={"label": "A", "value": 10},
            style={"theme": "dark"},
            aspect_preset="portrait_9_16",
            fps=30,
            duration_sec=2.0,
            alpha=False,
        ),
        compute_cache_key(
            template="card:stat",
            version="1",
            params={"label": "A", "value": 10},
            style={"theme": "light"},
            aspect_preset="portrait_9_16",
            fps=30,
            duration_sec=2.0,
            alpha=True,
        ),
    ):
        assert changed != first


def test_cache_validation_and_atomic_store(tmp_path: Path) -> None:
    source = tmp_path / "rendered.webm"
    source.write_bytes(b"video-data")
    cache_dir = tmp_path / "cache"
    key = "a" * 64
    assert cache_lookup(cache_dir, key) is None
    stored = cache_store(cache_dir, key, source, suffix=".webm")
    assert stored == cache_file_path(cache_dir, key, suffix=".webm")
    assert cache_lookup(cache_dir, key) == stored
    assert validate_cache_file(stored) is True
    zero = tmp_path / "zero.webm"
    zero.write_bytes(b"")
    assert validate_cache_file(zero) is False
    assert cache_lookup(tmp_path, "missing") is None


def test_card_cache_hit_skips_render_and_emits_timing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fixture = _make_alpha_webm(tmp_path / "fixture.webm")
    payload = dict(CARD_EXAMPLES["stat"])
    aspect = "portrait_9_16"
    duration = 1.5
    fps = 15
    cache_dir = tmp_path / "cache"
    key = compute_cache_key(
        template="card:stat",
        version=CACHE_SCHEMA_VERSION,
        params=payload,
        style=None,
        aspect_preset=aspect,
        fps=fps,
        duration_sec=duration,
        alpha=True,
    )
    cache_store(cache_dir, key, fixture, suffix=".webm")

    def fail_render(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("renderer must not be called on cache hit")

    monkeypatch.setattr(service_module, "_render_card", fail_render)
    out = tmp_path / "stat.webm"
    result = render_card_asset(
        "stat",
        payload,
        out,
        aspect_preset=aspect,
        duration_sec=duration,
        fps=fps,
        alpha=True,
        cache_dir=cache_dir,
    )
    assert result["ok"] is True
    assert result["cache_hit"] is True
    assert result["cache_key"] == key
    assert result["aspect_preset"] == "portrait_9_16"
    assert result["peak_frame_ms"] == int(round(duration * 0.16 * 1000))
    assert result["safe_area"] == {
        "aspect": "portrait_9_16",
        "width": 1080,
        "height": 1920,
        "top_px": 180,
        "bottom_px": 480,
        "left_px": 60,
        "right_px": 160,
    }
    assert out.is_file()
    assert out.read_bytes() == fixture.read_bytes()
    assert probe_webm_has_alpha(out) is True
    timing = AssetTimingMeta.model_validate(result["timing"])
    assert timing.duration_ms == 1500
    assert timing.peak_frame_ms == 240
    assert timing.aspect == "portrait_9_16"
    assert timing.has_alpha is True
    assert timing.content_hash
    manifest = read_json_model(Path(result["manifest_path"]), MotionRenderManifest)
    assert manifest.cache_hit is True
    assert manifest.cache_key == key
    assert manifest.safe_area is not None
    assert manifest.safe_area.bottom_px == 480
    assert manifest.timing is not None
    assert manifest.timing.peak_frame_ms == 240

    cli_out = tmp_path / "cli_stat.webm"
    code = cli_module.main(
        [
            "render-card",
            "--kind",
            "stat",
            "--payload-json",
            json.dumps(payload),
            "--out",
            str(cli_out),
            "--aspect-preset",
            aspect,
            "--duration",
            str(duration),
            "--fps",
            str(fps),
            "--cache-dir",
            str(cache_dir),
        ]
    )
    cli_payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert cli_payload["ok"] is True
    assert cli_payload["cache_hit"] is True
    assert cli_payload["peak_frame_ms"] == 240
    assert cli_out.is_file()


def test_motion_template_safe_area_peak_and_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = MotionGraphicSpec(
        template="lower_third",
        params={"name": "Ana"},
        aspect_preset="portrait_9_16",
        duration_sec=2.5,
    )
    assert spec.width == 1080
    assert spec.height == 1920
    assert spec.alpha_format == "webm"
    assert spec.safe_area is not None
    assert spec.safe_area.top_px == 180
    assert spec.safe_area.bottom_px == 480
    assert spec.safe_area.left_px == 60
    assert spec.safe_area.right_px == 160
    assert spec.peak_frame_ms == 400
    timing = spec.timing_meta()
    assert timing.duration_ms == 2500
    assert timing.peak_frame_ms == 400
    assert timing.aspect == "portrait_9_16"
    assert timing.has_alpha is True
    with pytest.raises(ValidationError):
        MotionGraphicSpec(
            template="lower_third",
            params={"name": "Ana"},
            alpha_format="mp4",  # type: ignore[arg-type]
        )

    html = render_template(
        "lower_third",
        {"name": "Ana"},
        width=1080,
        height=1920,
        duration_sec=2.5,
        aspect_preset="portrait_9_16",
    )
    for css_var in (
        "--safe-top:180px",
        "--safe-bottom:480px",
        "--safe-left:60px",
        "--safe-right:160px",
    ):
        assert css_var in html

    fixture = _make_alpha_webm(tmp_path / "fixture.webm")
    cache_dir = tmp_path / "cache"
    key = compute_cache_key(
        template="motion:lower_third",
        version=CACHE_SCHEMA_VERSION,
        params={"name": "Ana"},
        style={"theme": "default", "theme_path": "", "dock": "auto"},
        aspect_preset="portrait_9_16",
        fps=30,
        duration_sec=2.5,
        alpha=True,
    )
    cache_store(cache_dir, key, fixture, suffix=".webm")

    def fail_render(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("motion renderer must not run on cache hit")

    monkeypatch.setattr(service_module, "render_html_alpha_webm", fail_render)
    result = render_motion_template_asset(
        "lower_third",
        {"name": "Ana"},
        tmp_path / "out.webm",
        aspect_preset="portrait_9_16",
        duration_sec=2.5,
        cache_dir=cache_dir,
    )
    assert result["cache_hit"] is True
    assert result["peak_frame_ms"] == 400
    assert result["safe_area"]["bottom_px"] == 480
    assert probe_webm_has_alpha(Path(result["path"])) is True


def _png_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGBA", (32, 32), (255, 0, 0, 255)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_service_alpha_probe_failure_fails_with_mograph_alpha_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = tmp_path / "opaque-service.webm"

    def fake_render(
        _kind: str,
        _payload: object,
        output: Path,
        _options: object,
        **_kwargs: object,
    ) -> object:
        Path(output).write_bytes(b"opaque-webm")
        return {"ok": True}

    def opaque_probe(_path: object) -> bool:
        return False

    monkeypatch.setattr(service_module, "_render_card", fake_render)
    monkeypatch.setattr(service_module, "probe_webm_has_alpha", opaque_probe)
    with pytest.raises(MotionRenderError) as excinfo:
        render_card_asset(
            "stat",
            dict(CARD_EXAMPLES["stat"]),
            out,
            duration_sec=0.5,
            fps=2,
            alpha=True,
            use_cache=False,
        )
    assert excinfo.value.code == "mograph_alpha_missing"
    assert not out.exists()


def test_alpha_missing_and_vp9_missing_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def opaque_probe(_path: object) -> bool:
        return False

    monkeypatch.setattr(compat_module, "probe_webm_has_alpha", opaque_probe)
    out = tmp_path / "opaque.webm"
    with pytest.raises(MotionRenderError) as excinfo:
        compat_module.encode_png_stream(
            [_png_bytes()],
            out,
            fps=5,
            alpha=True,
            alpha_format="webm",
        )
    assert excinfo.value.code == "alpha_channel_missing"
    assert not out.exists()

    def missing_encoder(*_args: object, **_kwargs: object) -> object:
        return SimpleNamespace(
            returncode=0,
            stdout="Encoders:\n V..... libx264 H.264\n",
            stderr="",
        )

    monkeypatch.setattr(compat_module.subprocess, "run", missing_encoder)
    with pytest.raises(MotionRenderError) as vp9_excinfo:
        compat_module.require_vp9_encoder("ffmpeg")
    assert vp9_excinfo.value.code == "vp9_encoder_missing"


def test_template_js_error_fails_closed(tmp_path: Path) -> None:
    if not _browser_available():
        pytest.skip("no local browser available")
    html = "<html><body><script>throw new Error('boom');</script><div id='x'>x</div></body></html>"
    out = tmp_path / "js_error.webm"
    with pytest.raises(MotionRenderError) as excinfo:
        render_html_alpha_webm(
            html,
            out,
            width=160,
            height=90,
            fps=5,
            duration_sec=0.2,
        )
    assert excinfo.value.code == "template_js_error"
    assert not out.exists()


def test_camera_fx_cli_and_pan_effects_without_browser(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for effect in (
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "punch_in",
        "drift_pan",
        "drop_in",
        "drop_out",
    ):
        keyframes = build_camera_fx_keyframes(
            effect,  # type: ignore[arg-type]
            duration_frames=30,
            width=640,
            height=360,
        )
        assert keyframes
        assert all(int(item["frame_offset"]) <= 29 for item in keyframes)
    left = build_camera_fx_keyframes(
        "pan_left",
        duration_frames=30,
        width=640,
        height=360,
    )
    right = build_camera_fx_keyframes(
        "pan_right",
        duration_frames=30,
        width=640,
        height=360,
    )
    for keyframes in (left, right):
        for edge in (keyframes[0], keyframes[-1]):
            assert int(edge["x"]) == 0
            assert int(edge["y"]) == 0
            assert int(edge["width"]) == 640
            assert int(edge["height"]) == 360
            assert float(edge["rotation"]) == 0.0
    assert int(left[1]["x"]) < int(left[-2]["x"])
    assert int(right[1]["x"]) > int(right[-2]["x"])

    def forbidden(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("browser must not be instantiated")

    monkeypatch.setattr("vf_mograph.renderer.MotionBrowserSession", forbidden)
    code = cli_module.main(
        [
            "camera-fx",
            "--effect",
            "drop_in",
            "--duration-frames",
            "30",
            "--width",
            "640",
            "--height",
            "360",
        ]
    )
    payload = json.loads(capsys.readouterr().out)
    assert code == 0
    assert payload["ok"] is True
    assert payload["browser_used"] is False
    assert payload["effect"] == "drop_in"
    assert payload["keyframes"]


def test_real_card_render_webm_alpha_and_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not _browser_available():
        pytest.skip("no local browser available")
    payload = dict(CARD_EXAMPLES["stat"])
    cache_dir = tmp_path / "cache"
    out = tmp_path / "real.webm"
    first = render_card_asset(
        "stat",
        payload,
        out,
        aspect_preset="landscape_16_9",
        duration_sec=0.5,
        fps=10,
        alpha=True,
        cache_dir=cache_dir,
    )
    assert first["cache_hit"] is False
    assert first["has_alpha"] is True
    assert first["peak_frame_ms"] == 80
    assert out.is_file()
    assert probe_webm_has_alpha(out) is True
    assert first["safe_area"]["width"] == 1920
    assert first["safe_area"]["height"] == 1080

    def fail_render(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("second render must hit cache")

    monkeypatch.setattr(service_module, "_render_card", fail_render)
    second = render_card_asset(
        "stat",
        payload,
        out,
        aspect_preset="landscape_16_9",
        duration_sec=0.5,
        fps=10,
        alpha=True,
        cache_dir=cache_dir,
    )
    assert second["cache_hit"] is True
    assert second["cache_key"] == first["cache_key"]
    assert probe_webm_has_alpha(out) is True


def test_lazy_shared_browser_batch_opens_once_and_zero_on_cache_hits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_mograph.cards_engine import renderer as cards_renderer

    fixture = _make_alpha_webm(tmp_path / "shared_fixture.webm")
    fixture_bytes = fixture.read_bytes()
    launches = {"open": 0, "close": 0}

    class _FakeStack:
        def close(self) -> None:
            pass

    class _FakeBrowser:
        def is_connected(self) -> bool:
            return True

        def close(self) -> None:
            launches["close"] += 1

    def fake_open_session() -> tuple[_FakeStack, _FakeBrowser]:
        launches["open"] += 1
        return _FakeStack(), _FakeBrowser()

    monkeypatch.setattr(
        cards_renderer,
        "_open_render_browser_session",
        fake_open_session,
    )
    card_calls = {"count": 0}
    template_calls = {"count": 0}

    def fake_card_render(
        _kind: str,
        _payload: object,
        output: Path,
        _options: object,
        **_kwargs: object,
    ) -> dict[str, object]:
        card_calls["count"] += 1
        with cards_renderer._render_browser_scope() as browser:
            assert browser is not None
        Path(output).write_bytes(fixture_bytes)
        return {"ok": True}

    def fake_template_render(
        _html: str,
        output: Path,
        **kwargs: object,
    ) -> SimpleNamespace:
        template_calls["count"] += 1
        assert kwargs.get("browser") is not None
        Path(output).write_bytes(fixture_bytes)
        return SimpleNamespace(pix_fmt="yuva420p", video_codec="vp9")

    monkeypatch.setattr(service_module, "_render_card", fake_card_render)
    monkeypatch.setattr(
        service_module,
        "render_html_alpha_webm",
        fake_template_render,
    )
    cache_dir = tmp_path / "cache"
    payload_one = dict(CARD_EXAMPLES["stat"])
    payload_two = dict(CARD_EXAMPLES["stat"])
    payload_two["value"] = int(payload_two.get("value") or 0) + 1

    def render_three(tag: str) -> list[dict[str, object]]:
        return [
            render_card_asset(
                "stat",
                payload_one,
                tmp_path / f"card_one_{tag}.webm",
                aspect_preset="landscape_16_9",
                duration_sec=0.5,
                fps=2,
                alpha=True,
                cache_dir=cache_dir,
            ),
            render_card_asset(
                "stat",
                payload_two,
                tmp_path / f"card_two_{tag}.webm",
                aspect_preset="landscape_16_9",
                duration_sec=0.5,
                fps=2,
                alpha=True,
                cache_dir=cache_dir,
            ),
            render_motion_template_asset(
                "lower_third",
                {"name": "Ana"},
                tmp_path / f"motion_{tag}.webm",
                aspect_preset="portrait_9_16",
                duration_sec=0.5,
                fps=2,
                cache_dir=cache_dir,
            ),
        ]

    with service_module.reuse_render_browser():
        first_results = render_three("first")
    assert all(item["cache_hit"] is False for item in first_results)
    assert launches["open"] == 1
    assert launches["close"] == 1
    assert card_calls["count"] == 2
    assert template_calls["count"] == 1

    card_calls["count"] = 0
    template_calls["count"] = 0
    with service_module.reuse_render_browser() as browser_at_enter:
        assert browser_at_enter is None
        cached_results = render_three("cached")
    assert all(item["cache_hit"] is True for item in cached_results)
    assert launches["open"] == 1
    assert launches["close"] == 1
    assert card_calls["count"] == 0
    assert template_calls["count"] == 0


def test_reuse_render_browser_lazy_and_closes_on_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_mograph.cards_engine import renderer as cards_renderer

    launches = {"open": 0, "close": 0}

    class _FakeStack:
        def close(self) -> None:
            pass

    class _FakeBrowser:
        def is_connected(self) -> bool:
            return True

        def close(self) -> None:
            launches["close"] += 1

    def fake_open_session() -> tuple[_FakeStack, _FakeBrowser]:
        launches["open"] += 1
        return _FakeStack(), _FakeBrowser()

    monkeypatch.setattr(
        cards_renderer,
        "_open_render_browser_session",
        fake_open_session,
    )
    with cards_renderer.reuse_render_browser() as browser:
        assert browser is None
    assert launches == {"open": 0, "close": 0}
    with pytest.raises(RuntimeError, match="boom"):
        with cards_renderer.reuse_render_browser():
            with cards_renderer._render_browser_scope() as active:
                assert active is not None
                raise RuntimeError("boom")
    assert launches == {"open": 1, "close": 1}


def test_auto_dock_avoids_active_pip_caption_and_face() -> None:
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_mograph.models import MotionPlacement
    from vf_mograph.pipeline import _resolve_face_safe_dock

    placement = MotionPlacement(
        kind="graphic",
        asset_id="g01",
        template="quote_card",
        start_sec=1.0,
        end_sec=3.0,
        params={"quote": "oi", "author": "eu"},
    )
    central = SceneMap(
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=10.0,
                cx=0.52,
                cy=0.40,
                bw=0.20,
                bh=0.30,
                has_face=True,
            )
        ]
    )
    dock = _resolve_face_safe_dock(
        placement,
        central,
        0,
        pip_corner="top_right",
        caption_position="bottom",
        caption_windows=[(1.0, 3.0)],
    )
    assert dock == "top_left"
    assert dock not in {"top_right", "bottom"}

    left_face = SceneMap(
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=10.0,
                cx=0.28,
                cy=0.40,
                bw=0.20,
                bh=0.30,
                has_face=True,
            )
        ]
    )
    dock_left = _resolve_face_safe_dock(
        placement,
        left_face,
        0,
        pip_corner="top_right",
        caption_position="bottom",
        caption_windows=[(1.0, 3.0)],
    )
    assert dock_left == "right"

    explicit_center = placement.model_copy(update={"dock": "center"})
    assert _resolve_face_safe_dock(
        explicit_center,
        left_face,
        0,
        pip_corner="top_right",
        caption_position="bottom",
        caption_windows=[(1.0, 3.0)],
    ) == "center"
