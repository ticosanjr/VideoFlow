from __future__ import annotations

import ast
import json
import sys
from io import BytesIO
from pathlib import Path

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError
from vf_core.contracts import EditedTranscript, EditedWord
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.kdenlive import KdenliveProfile, KdenliveTransformKeyframe

import vf_broll
from vf_broll.models import BrollCandidate, BrollPlacement, BrollSlotSuggestion
from vf_broll.motion import build_ken_burns_keyframes
from vf_broll.providers import (
    _download_with_limit,
    download_candidate,
    providers_status,
    search_broll,
)

ROOT = Path(__file__).resolve().parents[1]
_ALLOWED_THIRD_PARTY = {
    "cv2",
    "fastmcp",
    "httpx",
    "numpy",
    "PIL",
    "pydantic",
    "vf_core",
}


def _png_bytes(width: int, height: int) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), (200, 30, 40)).save(
        buffer,
        format="PNG",
    )
    return buffer.getvalue()


def _write_png(path: Path, width: int, height: int) -> Path:
    path.write_bytes(_png_bytes(width, height))
    return path


def _write_mp4(path: Path, *, seconds: float = 2.0) -> Path:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=green:s=1280x720:d={seconds}:r=30",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=330:sample_rate=48000:duration={seconds}",
            "-shortest",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "96k",
            str(path),
        ],
        timeout=120.0,
        stage="broll_test_video",
    )
    return path


def test_broll_isolated_from_sibling_packages() -> None:
    source_dir = Path(vf_broll.__file__).parent
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                modules = [node.module]
            for module in modules:
                top = module.split(".", 1)[0]
                assert top not in {"vf_cut", "vf_captions"}
                assert top in sys.stdlib_module_names or top in _ALLOWED_THIRD_PARTY, (
                    f"{path}:{module}"
                )
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert 'vf-broll = "vf_broll.cli:main"' in pyproject
    assert 'vf-broll-mcp = "vf_broll.mcp_server:main"' in pyproject


def test_contracts_and_placement_validation() -> None:
    placement = BrollPlacement(
        asset_id="broll_1",
        local_path="/tmp/a.png",
        kind="image",
        start_sec=0.5,
        end_sec=2.5,
    )
    assert placement.motion == "zoom_in"
    assert placement.zoom_factor == 1.06
    assert placement.approved is True
    assert placement.anchor_lead_sec == 0.5
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="broll_1",
            local_path="/tmp/a.png",
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
            anchor_lead_sec=1.1,
        )
    with pytest.raises(
        ValidationError,
        match="placement_invalid_bounds",
    ):
        BrollPlacement(
            asset_id="broll_1",
            local_path="/tmp/a.png",
            kind="image",
            start_sec=2.5,
            end_sec=2.5,
        )
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="bad id!",
            local_path="/tmp/a.png",
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
        )
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="broll_1",
            local_path="/tmp/a.png",
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
            zoom_factor=1.5,
        )
    with pytest.raises(ValidationError):
        BrollPlacement(
            asset_id="broll_1",
            local_path="",
            kind="image",
            start_sec=0.0,
            end_sec=1.0,
        )
    slot = BrollSlotSuggestion(
        start_sec=1.0,
        end_sec=2.0,
        suggested_queries=["cidade", "rua"],
    )
    assert slot.recommended_kind == "video"
    assert slot.anchor_lead_sec == 0.5
    with pytest.raises(ValidationError):
        BrollSlotSuggestion(
            start_sec=1.0,
            end_sec=2.0,
            suggested_queries=["city street"],
            anchor_lead_sec=1.1,
        )
    with pytest.raises(ValidationError, match="slot_invalid_bounds"):
        BrollSlotSuggestion(
            start_sec=2.0,
            end_sec=2.0,
            suggested_queries=["x"],
        )


def _expected_keyframes(
    motion: str,
    canvas_width: int,
    canvas_height: int,
    duration_frames: int,
    zoom_factor: float,
) -> list[dict[str, object]]:
    scaled_width = int(round(canvas_width * zoom_factor))
    scaled_height = int(round(canvas_height * zoom_factor))
    dx = scaled_width - canvas_width
    dy = scaled_height - canvas_height
    end = max(1, duration_frames - 1)
    center_x = -dx // 2
    center_y = -dy // 2

    def frame(
        offset: int,
        x: int,
        y: int,
        width: int,
        height: int,
    ) -> dict[str, object]:
        return {
            "frame_offset": offset,
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "opacity": 1.0,
            "rotation": 0.0,
        }

    if motion == "static":
        return [frame(0, 0, 0, canvas_width, canvas_height)]
    if motion == "zoom_in":
        return [
            frame(0, 0, 0, canvas_width, canvas_height),
            frame(
                end,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    if motion == "zoom_out":
        return [
            frame(
                0,
                center_x,
                center_y,
                scaled_width,
                scaled_height,
            ),
            frame(end, 0, 0, canvas_width, canvas_height),
        ]
    if motion == "pan_left":
        return [
            frame(0, 0, center_y, scaled_width, scaled_height),
            frame(
                end,
                -dx,
                center_y,
                scaled_width,
                scaled_height,
            ),
        ]
    return [
        frame(0, -dx, center_y, scaled_width, scaled_height),
        frame(end, 0, center_y, scaled_width, scaled_height),
    ]


@pytest.mark.parametrize(
    ("motion", "canvas_width", "canvas_height"),
    [
        ("zoom_in", 1920, 1080),
        ("zoom_out", 1920, 1080),
        ("pan_left", 1920, 1080),
        ("pan_right", 1920, 1080),
        ("static", 1920, 1080),
        ("zoom_in", 1080, 1920),
        ("zoom_out", 1080, 1920),
        ("pan_left", 1080, 1920),
        ("pan_right", 1080, 1920),
        ("static", 1080, 1920),
    ],
)
def test_ken_burns_exact_geometry(
    motion: str,
    canvas_width: int,
    canvas_height: int,
) -> None:
    keyframes = build_ken_burns_keyframes(
        motion,  # type: ignore[arg-type]
        canvas_width=canvas_width,
        canvas_height=canvas_height,
        duration_frames=120,
        zoom_factor=1.06,
    )
    expected = _expected_keyframes(
        motion,
        canvas_width,
        canvas_height,
        120,
        1.06,
    )
    assert keyframes == expected
    for keyframe in keyframes:
        parsed = KdenliveTransformKeyframe.model_validate(keyframe)
        assert parsed.opacity == 1.0
    if motion == "static":
        assert len(keyframes) == 1
        return
    for keyframe in keyframes:
        assert keyframe["x"] <= 0
        assert keyframe["y"] <= 0
        assert keyframe["x"] + keyframe["width"] >= canvas_width
        assert keyframe["y"] + keyframe["height"] >= canvas_height
    if motion == "pan_left":
        assert keyframes[0]["x"] == 0
        assert keyframes[-1]["x"] == -(keyframes[0]["width"] - canvas_width)
    if motion == "pan_right":
        assert keyframes[0]["x"] == -(keyframes[0]["width"] - canvas_width)
        assert keyframes[-1]["x"] == 0


def test_ken_burns_rejects_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="invalid_canvas"):
        build_ken_burns_keyframes(
            "zoom_in",
            canvas_width=0,
            canvas_height=1080,
            duration_frames=30,
        )
    with pytest.raises(ValueError, match="invalid_duration_frames"):
        build_ken_burns_keyframes(
            "zoom_in",
            canvas_width=1920,
            canvas_height=1080,
            duration_frames=0,
        )
    with pytest.raises(ValueError, match="invalid_zoom_factor"):
        build_ken_burns_keyframes(
            "zoom_in",
            canvas_width=1920,
            canvas_height=1080,
            duration_frames=30,
            zoom_factor=0.9,
        )
    with pytest.raises(ValueError, match="unknown_ken_burns_motion"):
        build_ken_burns_keyframes(
            "spin",  # type: ignore[arg-type]
            canvas_width=1920,
            canvas_height=1080,
            duration_frames=30,
        )


def test_keyless_fallback_downloads_openverse_and_wikimedia(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    status = providers_status()
    assert status["pexels"]["configured"] is False
    assert status["pixabay"]["configured"] is False
    assert status["openverse"] == {
        "configured": True,
        "requires_key": False,
    }
    assert status["wikimedia"] == {
        "configured": True,
        "requires_key": False,
    }
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-1",
                            "title": "Cidade",
                            "license": "cc0",
                            "url": "https://cdn.test/ov.png",
                            "foreign_landing_url": ("https://openverse.test/ov"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://commons.wikimedia.org/w/api.php"):
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": {
                                "pageid": 1,
                                "title": "File:Cidade.jpg",
                                "imageinfo": [
                                    {
                                        "url": ("https://cdn.test/wm.png"),
                                        "width": 1024,
                                        "height": 768,
                                        "mime": "image/jpeg",
                                        "descriptionurl": ("https://commons.test/1"),
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert [candidate.provider for candidate in candidates] == [
        "openverse",
        "wikimedia",
    ]
    assert warnings == []
    from vf_broll.providers import load_filter_stats

    stats = load_filter_stats(tmp_path / "out")
    assert stats["image_below_hd_resolution"] == 2
    for candidate in candidates:
        assert Path(candidate.local_path).is_file()
        assert candidate.local_path.endswith(".png")
        assert (candidate.width, candidate.height) == (1280, 720)
        assert candidate.query == "cidade"


def test_pexels_429_falls_back_to_openverse(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PEXELS_API_KEY", "secret")
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.pexels.com/"):
            return httpx.Response(429, json={"error": "rate limited"})
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-2",
                            "title": "Rua",
                            "license": "by",
                            "url": "https://cdn.test/ov2.png",
                            "foreign_landing_url": ("https://openverse.test/ov2"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "rua",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "openverse"
    assert any("pexels" in warning and "429" in warning for warning in warnings)


def test_local_media_dir_finds_real_files(tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    video = _write_mp4(media / "clipe.mp4")
    _write_png(media / "foto.png", 1280, 720)
    _write_png(media / "tiny.png", 100, 100)

    videos, video_warnings = search_broll(
        "local",
        tmp_path / "video-out",
        kind="video",
        local_media_dir=media,
        providers=["local"],
        source_mode="online_only",
    )
    assert video_warnings == []
    assert len(videos) == 1
    assert videos[0].provider == "local"
    assert Path(videos[0].local_path) == video.resolve()
    assert (videos[0].width, videos[0].height) == (1280, 720)
    assert 1.8 <= videos[0].duration_sec <= 2.2

    images, image_warnings = search_broll(
        "local",
        tmp_path / "image-out",
        kind="image",
        local_media_dir=media,
        providers=["local"],
        source_mode="online_only",
    )
    assert image_warnings == []
    from vf_broll.providers import load_filter_stats

    assert (
        load_filter_stats(tmp_path / "image-out")[
            "image_below_hd_resolution"
        ]
        >= 1
    )
    assert len(images) == 1
    assert images[0].provider == "local"
    assert Path(images[0].local_path).name == "foto.png"
    assert (images[0].width, images[0].height) == (1280, 720)


def test_local_fallback_when_keyless_network_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    media = tmp_path / "media"
    media.mkdir()
    _write_png(media / "foto.png", 1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    candidates, warnings = search_broll(
        "local",
        tmp_path / "out",
        kind="image",
        local_media_dir=media,
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert candidates[0].provider == "local"
    assert any("openverse" in warning for warning in warnings)
    assert any("wikimedia" in warning for warning in warnings)


def test_image_download_converts_webp_to_rgb_png(
    tmp_path: Path,
) -> None:
    buffer = BytesIO()
    Image.new("RGB", (1280, 720), (10, 20, 30)).save(
        buffer,
        format="WEBP",
    )
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=buffer.getvalue()))
    candidate = BrollCandidate(
        candidate_id="webp",
        kind="image",
        provider="wikimedia",
        download_url="https://cdn.test/webp.webp",
    )
    downloaded = download_candidate(
        candidate,
        tmp_path / "out",
        transport=transport,
    )
    path = Path(downloaded.local_path)
    assert path.suffix == ".png"
    with Image.open(path) as image:
        assert image.format == "PNG"
        assert image.mode == "RGB"
        assert image.size == (1280, 720)


def test_download_rejects_corrupt_and_small_images(
    tmp_path: Path,
) -> None:
    candidate = BrollCandidate(
        candidate_id="bad",
        kind="image",
        provider="openverse",
        download_url="https://cdn.test/bad.png",
    )
    corrupt = httpx.MockTransport(lambda request: httpx.Response(200, content=b"not an image"))
    with pytest.raises(ValueError, match="invalid_image_asset"):
        download_candidate(
            candidate,
            tmp_path / "bad",
            transport=corrupt,
        )
    assert not [path for path in (tmp_path / "bad").iterdir() if path.is_file()]
    small = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            content=_png_bytes(100, 100),
        )
    )
    with pytest.raises(
        ValueError,
        match="asset_below_min_resolution",
    ):
        download_candidate(
            candidate,
            tmp_path / "small",
            transport=small,
        )


def _archive_handler(
    video_bytes: bytes,
    *,
    query: str = "ocean",
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "archive.org/advancedsearch.php" in url:
            if "cinematic" in url:
                return httpx.Response(
                    200,
                    json={"response": {"docs": []}},
                )
            return httpx.Response(
                200,
                json={
                    "response": {
                        "docs": [
                            {
                                "identifier": "ocean_item",
                                "title": "Ocean Waves",
                                "duration": "0:02",
                            }
                        ]
                    }
                },
            )
        if "archive.org/metadata/" in url:
            return httpx.Response(
                200,
                json={
                    "metadata": {
                        "title": "Ocean Waves",
                        "license": "publicdomain",
                        "duration": "0:02",
                    },
                    "files": [
                        {"name": "ocean_big.mp4", "size": "99999999"},
                        {"name": "ocean_small.mp4", "size": "4096"},
                        {"name": "ocean_thumb.jpg", "size": "1024"},
                    ],
                },
            )
        return httpx.Response(200, content=video_bytes)

    return httpx.MockTransport(handler)


def test_archive_video_keyless_provider(tmp_path: Path) -> None:
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["archive"],
        transport=_archive_handler(video_bytes),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "archive"
    assert candidates[0].license == "CC0"
    assert candidates[0].download_url.endswith("ocean_small.mp4")
    assert Path(candidates[0].local_path).is_file()


def test_nasa_video_keyless_provider(tmp_path: Path) -> None:
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "images-api.nasa.gov/search" in url:
            return httpx.Response(
                200,
                json={
                    "collection": {
                        "items": [
                            {
                                "href": "https://nasa.test/collection.json",
                                "data": [
                                    {
                                        "media_type": "video",
                                        "nasa_id": "earth001",
                                        "title": "Earthorbit",
                                    }
                                ],
                            }
                        ]
                    }
                },
            )
        if "nasa.test/collection.json" in url:
            return httpx.Response(
                200,
                json=[
                    "https://cdn.test/earth_preview.mp4",
                    "https://cdn.test/earth_orig.mp4",
                ],
            )
        return httpx.Response(200, content=video_bytes)

    candidates, warnings = search_broll(
        "earth orbit",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["nasa"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "nasa"
    assert candidates[0].license == "Public Domain"
    assert candidates[0].download_url.endswith("earth_orig.mp4")


def test_wikimedia_video_user_agent_and_imageinfo(
    tmp_path: Path,
) -> None:
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    seen: list[tuple[dict[str, str], dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                dict(request.headers),
                dict(request.url.params),
            )
        )
        url = str(request.url)
        if "commons.wikimedia.org" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "9": {
                                "pageid": 9,
                                "title": "File:Ocean.webm",
                                "imageinfo": [
                                    {
                                        "url": "https://cdn.test/wm.mp4",
                                        "width": 1280,
                                        "height": 720,
                                        "mime": "video/mp4",
                                        "duration": 2.0,
                                        "descriptionurl": ("https://commons.test/9"),
                                        "extmetadata": {"LicenseShortName": {"value": "CC0"}},
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        return httpx.Response(200, content=video_bytes)

    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["wikimedia"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "wikimedia"
    assert seen
    headers, params = seen[0]
    assert params.get("prop") == "imageinfo"
    assert "filetype:video" in params.get("gsrsearch", "")
    user_agent = headers.get("user-agent", "")
    assert user_agent.startswith("VFStudio/2.0 (")
    assert headers.get("api-user-agent") == user_agent


def test_video_short_query_fallback(tmp_path: Path) -> None:
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    candidates, warnings = search_broll(
        "ocean waves cinematic",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["archive"],
        transport=_archive_handler(video_bytes),
        source_mode="online_only",
    )
    assert warnings == []
    assert len(candidates) == 1
    assert candidates[0].provider == "archive"
    assert candidates[0].query == "ocean waves cinematic"


def test_openverse_504_retries_then_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)
    calls = {"openverse": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            calls["openverse"] += 1
            if calls["openverse"] < 3:
                return httpx.Response(504, json={"error": "gateway timeout"})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-retry",
                            "title": "Cidade",
                            "creator": None,
                            "license": "by",
                            "license_version": "4.0",
                            "url": "https://cdn.test/retry.png",
                            "foreign_landing_url": ("https://openverse.test/retry"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert calls["openverse"] == 3
    assert len(candidates) == 1
    assert candidates[0].creator == "Unknown"
    assert candidates[0].license_version == "4.0"
    assert candidates[0].relevance_score == pytest.approx(1.0)


def test_overfetch_skips_wrong_orientation_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    seen_page_sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            seen_page_sizes.append(int(request.url.params.get("page_size", 0)))
            results = []
            for index in range(3):
                results.append(
                    {
                        "id": f"ov-portrait-{index}",
                        "title": "Cidade vertical",
                        "license": "cc0",
                        "url": f"https://cdn.test/p{index}.png",
                        "foreign_landing_url": (f"https://openverse.test/p{index}"),
                        "width": 720,
                        "height": 1280,
                    }
                )
            for index in range(2):
                results.append(
                    {
                        "id": f"ov-landscape-{index}",
                        "title": "Cidade horizontal",
                        "license": "cc0",
                        "url": f"https://cdn.test/l{index}.png",
                        "foreign_landing_url": (f"https://openverse.test/l{index}"),
                        "width": 1280,
                        "height": 720,
                    }
                )
            return httpx.Response(200, json={"results": results})
        if url.startswith("https://cdn.test/p"):
            return httpx.Response(200, content=_png_bytes(720, 1280))
        if url.startswith("https://cdn.test/l"):
            return httpx.Response(200, content=_png_bytes(1280, 720))
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert seen_page_sizes and seen_page_sizes[0] >= 12
    assert len(candidates) == 2
    assert all(candidate.width >= candidate.height for candidate in candidates)
    assert any("orientation" in warning for warning in warnings)


def test_relevance_drops_offtopic_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-goggles",
                            "title": "Google Goggles invention history",
                            "license": "cc0",
                            "url": "https://cdn.test/goggles.png",
                            "foreign_landing_url": ("https://openverse.test/goggles"),
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "id": "ov-datacenter",
                            "title": "data center server room racks",
                            "license": "cc0",
                            "url": "https://cdn.test/dc.png",
                            "foreign_landing_url": ("https://openverse.test/dc"),
                            "width": 1280,
                            "height": 720,
                        },
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=_png_bytes(1280, 720))
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "data center server room",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert [candidate.candidate_id for candidate in candidates] == ["openverse-ov-datacenter"]
    assert candidates[0].relevance_score == pytest.approx(1.0)
    assert not any("low_relevance_match" in warning for warning in warnings)
    from vf_broll.providers import load_filter_stats

    assert load_filter_stats(tmp_path / "out")["low_relevance_match"] == 1


def test_wikimedia_creator_license_version_and_truncated_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://commons.wikimedia.org/w/api.php"):
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "7": {
                                "pageid": 7,
                                "title": "File:Cidade.jpg",
                                "imageinfo": [
                                    {
                                        "url": "https://cdn.test/wm2.png",
                                        "width": 1024,
                                        "height": 768,
                                        "mime": "image/jpeg",
                                        "descriptionurl": (
                                            "https://commons.wikimedia.org/wiki/File:City.jpg..."
                                        ),
                                        "extmetadata": {
                                            "LicenseShortName": {"value": "CC BY-SA 4.0"},
                                            "Artist": {
                                                "value": (
                                                    '<a href="https://example.test">'
                                                    "Ada Lovelace</a>"
                                                )
                                            },
                                        },
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=_png_bytes(1024, 768))
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["wikimedia"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert len(candidates) == 1
    assert candidates[0].creator == "Ada Lovelace"
    assert candidates[0].license == "CC BY-SA"
    assert candidates[0].license_version == "4.0"
    assert candidates[0].source_url == ""


def test_download_head_over_40mb_rejected_before_get(
    tmp_path: Path,
) -> None:
    calls = {"head": 0, "get": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            calls["head"] += 1
            return httpx.Response(
                200,
                headers={"content-length": str(41 * 1024 * 1024)},
            )
        calls["get"] += 1
        return httpx.Response(200, content=b"x" * 1024)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(ValueError, match="broll_video_too_large"):
        _download_with_limit(
            client,
            "https://cdn.test/huge.mp4",
            tmp_path / "huge.mp4.tmp",
            is_video=True,
        )
    assert calls["head"] == 1
    assert calls["get"] == 0


def test_archive_video_over_180s_rejected(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "archive.org/advancedsearch.php" in url:
            return httpx.Response(
                200,
                json={
                    "response": {
                        "docs": [
                            {
                                "identifier": "long_item",
                                "title": "Long Ocean Film",
                                "duration": "3:30",
                            }
                        ]
                    }
                },
            )
        if "archive.org/metadata/" in url:
            return httpx.Response(
                200,
                json={
                    "metadata": {
                        "title": "Long Ocean Film",
                        "license": "publicdomain",
                        "duration": "3:30",
                    },
                    "files": [
                        {"name": "long.mp4", "size": "4096"},
                    ],
                },
            )
        return httpx.Response(200, content=b"video-bytes")

    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["archive"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert candidates == []
    assert any("broll_video_too_long" in warning for warning in warnings)


def test_search_persists_broll_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-cat",
                            "title": "Cidade",
                            "creator": "Ada Lovelace",
                            "license": "cc0",
                            "url": "https://cdn.test/cat.png",
                            "foreign_landing_url": ("https://openverse.test/cat"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert len(candidates) == 1
    catalog = json.loads((tmp_path / "out" / "broll_catalog.json").read_text(encoding="utf-8"))
    entry = catalog[candidates[0].candidate_id]
    assert entry["creator"] == "Ada Lovelace"
    assert Path(entry["local_path"]).is_file()


def test_search_downloads_into_broll_pool(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-pool",
                            "title": "Cidade",
                            "creator": "Ada Lovelace",
                            "license": "cc0",
                            "url": "https://cdn.test/pool.png",
                            "foreign_landing_url": ("https://openverse.test/pool"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert len(candidates) == 1
    local = Path(candidates[0].local_path)
    assert local.parent.name == "broll_pool"
    assert local.is_file()
    root_media = [
        path
        for path in (tmp_path / "out").iterdir()
        if path.is_file()
        and path.suffix.lower() in {".mp4", ".webm", ".png", ".jpg", ".jpeg", ".webp"}
    ]
    assert root_media == []


def test_nasa_blocked_non_space_unless_explicit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    nasa_calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "images-api.nasa.gov/search" in url:
            nasa_calls["count"] += 1
            return httpx.Response(
                200,
                json={
                    "collection": {
                        "items": [
                            {
                                "href": ("https://nasa.test/collection.json"),
                                "data": [
                                    {
                                        "media_type": "video",
                                        "nasa_id": "earth001",
                                        "title": "Earth orbit",
                                    }
                                ],
                            }
                        ]
                    }
                },
            )
        if "nasa.test/collection.json" in url:
            return httpx.Response(
                200,
                json=[
                    "https://cdn.test/earth_preview.mp4",
                    "https://cdn.test/earth_orig.mp4",
                ],
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=video_bytes)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    blocked, _warnings = search_broll(
        "computer work",
        tmp_path / "blocked out",
        kind="video",
        orientation="landscape",
        limit=1,
        transport=transport,
        source_mode="online_only",
    )
    assert blocked == []
    assert nasa_calls["count"] == 0

    allowed, _warnings = search_broll(
        "computer work",
        tmp_path / "allowed out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["nasa"],
        transport=transport,
        source_mode="online_only",
    )
    assert nasa_calls["count"] >= 1
    assert len(allowed) == 1
    assert allowed[0].provider == "nasa"


def test_local_video_below_960_rejected(tmp_path: Path) -> None:
    media = tmp_path / "media"
    media.mkdir()
    small = media / "small.mp4"
    run_ffmpeg_safe(
        [
            find_ffmpeg(),
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=green:s=640x360:d=2:r=30",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            str(small),
        ],
        timeout=120.0,
        stage="broll_small_video",
    )

    candidates, warnings = search_broll(
        "small",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        local_media_dir=media,
        providers=["local"],
        source_mode="online_only",
    )

    assert candidates == []
    assert any("asset_below_min_resolution" in warning for warning in warnings)


def test_unsplash_search_with_download_location_ping(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", "test-key")
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)
    pings = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.unsplash.com/search/photos" in url:
            assert request.headers.get("Authorization") == ("Client-ID test-key")
            assert request.headers.get("Accept-Version") == "v1"
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "photo1",
                            "alt_description": "Ocean waves",
                            "width": 1280,
                            "height": 720,
                            "user": {"name": "Ada Lovelace"},
                            "urls": {"raw": "https://cdn.test/photo.png"},
                            "links": {
                                "html": "https://unsplash.test/p1",
                                "download_location": ("https://unsplash.test/dl"),
                            },
                        }
                    ]
                },
            )
        if "unsplash.test/dl" in url:
            pings["count"] += 1
            return httpx.Response(200)
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "ocean",
        tmp_path / "unsplash out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["unsplash"],
        transport=httpx.MockTransport(handler),
        source_mode="online_only",
    )

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.provider == "unsplash"
    assert candidate.license == "Unsplash"
    assert candidate.attribution_required is True
    assert candidate.creator == "Ada Lovelace"
    assert candidate.source_url == "https://unsplash.test/p1"
    assert pings["count"] == 1
    assert Path(candidate.local_path).is_file()


def _coverr_handler(video_bytes: bytes, calls: dict[str, int]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "coverr.co/api/videos" in url:
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "videos": [
                        {
                            "id": 1,
                            "title": "Ocean waves",
                            "duration": 12,
                            "download_url": ("https://cdn.test/coverr1.mp4"),
                            "is_ai": False,
                        },
                        {
                            "id": 2,
                            "title": "Ocean storm",
                            "duration": 9,
                            "download_url": ("https://cdn.test/coverr2.mp4"),
                            "is_ai": True,
                        },
                    ]
                },
            )
        return httpx.Response(200, content=video_bytes)

    return httpx.MockTransport(handler)


def test_coverr_filters_ai_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COVERR_API_KEY", "test-key")
    video_bytes = _write_mp4(tmp_path / "src.mp4").read_bytes()
    calls = {"api": 0}
    transport = _coverr_handler(video_bytes, calls)

    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "coverr out",
        kind="video",
        orientation="landscape",
        limit=5,
        providers=["coverr"],
        transport=transport,
        source_mode="online_only",
    )
    assert [c.candidate_id for c in candidates] == ["coverr-1"]
    assert candidates[0].license == "Coverr"
    assert candidates[0].attribution_required is True
    assert "coverr_filtered_ai_videos" in warnings

    allowed, _warnings = search_broll(
        "ocean",
        tmp_path / "coverr ai out",
        kind="video",
        orientation="landscape",
        limit=5,
        providers=["coverr"],
        allow_ai_generated=True,
        transport=transport,
        source_mode="online_only",
    )
    assert {c.candidate_id for c in allowed} == {
        "coverr-1",
        "coverr-2",
    }


def test_search_cache_hit_skips_second_http_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)
    calls = {"api": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-cache",
                            "title": "Cidade",
                            "creator": "Ada Lovelace",
                            "license": "cc0",
                            "url": "https://cdn.test/cache.png",
                            "foreign_landing_url": ("https://openverse.test/cache"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        return httpx.Response(200, content=image_bytes)

    transport = httpx.MockTransport(handler)
    first, _w1 = search_broll(
        "cidade",
        tmp_path / "cache out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        source_mode="online_only",
    )
    assert calls["api"] == 1
    second, _w2 = search_broll(
        "cidade",
        tmp_path / "cache out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        source_mode="online_only",
    )
    assert second[0].candidate_id == first[0].candidate_id
    assert calls["api"] == 1


def test_all_ten_motion_presets_cover_canvas() -> None:
    motions = [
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
    ]
    for motion in motions:
        keyframes = build_ken_burns_keyframes(
            motion,  # type: ignore[arg-type]
            canvas_width=1280,
            canvas_height=720,
            duration_frames=90,
        )
        assert keyframes
        offsets = [int(item["frame_offset"]) for item in keyframes]
        assert offsets == sorted(set(offsets))
        assert offsets[0] == 0
        last = keyframes[-1]
        if motion.startswith("slide_in"):
            assert keyframes[0]["opacity"] == 0.0
            assert keyframes[1]["frame_offset"] == 9
            assert keyframes[1]["opacity"] == 1.0
            continue
        assert int(last["x"]) <= 0
        assert int(last["y"]) <= 0
        assert int(last["x"]) + int(last["width"]) >= 1280
        assert int(last["y"]) + int(last["height"]) >= 720


def test_search_broll_batch_one_client_and_fullhd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_broll.providers as providers_module
    from vf_broll.providers import search_broll_batch

    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    image_bytes = _png_bytes(1280, 720)
    client_builds = {"count": 0}
    original_build = providers_module._build_client

    def counting_build(transport=None):
        client_builds["count"] += 1
        return original_build(transport)

    monkeypatch.setattr(providers_module, "_build_client", counting_build)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/"):
            query = request.url.params.get("q", "")
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 7,
                            "tags": f"{query} scene",
                            "user": "Ada",
                            "pageURL": "https://pixabay.test/p/7",
                            "fullHDURL": (f"https://cdn.test/full-{query}.png"),
                            "largeImageURL": (f"https://cdn.test/large-{query}.png"),
                            "imageWidth": 1280,
                            "imageHeight": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    results, warnings = search_broll_batch(
        ["alpha scene", "beta scene", ""],
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert client_builds["count"] == 1
    assert warnings == ["missing_broll_query"]
    from vf_broll.providers import load_filter_stats

    stats = load_filter_stats(tmp_path / "out")
    assert stats["image_below_hd_resolution"] == 2
    queries_doc = json.loads(
        (tmp_path / "out" / "broll_api_queries.json").read_text(
            encoding="utf-8"
        )
    )
    assert queries_doc["filter_stats"]["image_below_hd_resolution"] == 2
    assert len(results) == 3
    assert results[2]["items"] == []
    for entry in results[:2]:
        assert len(entry["items"]) == 1
        candidate = entry["items"][0]
        assert candidate.download_url.endswith(f"full-{entry['query']}.png")
        assert Path(candidate.local_path).is_file()


def test_search_broll_batch_dedup_and_single_catalog_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_broll.providers as providers_module
    from vf_broll.providers import search_broll_batch

    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    image_bytes = _png_bytes(1280, 720)
    api_queries: list[str] = []
    persist_calls = {"count": 0}
    original_persist = providers_module._persist_catalog

    def counting_persist(output_dir, candidates):
        persist_calls["count"] += 1
        return original_persist(output_dir, candidates)

    monkeypatch.setattr(providers_module, "_persist_catalog", counting_persist)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/"):
            query = request.url.params.get("q", "")
            api_queries.append(query)
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 9,
                            "tags": f"{query} scene",
                            "user": "Ada",
                            "pageURL": "https://pixabay.test/p/9",
                            "fullHDURL": "https://cdn.test/full.png",
                            "imageWidth": 1280,
                            "imageHeight": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    results, _warnings = search_broll_batch(
        ["alpha scene", "ALPHA  scene", "beta scene"],
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(results) == 3
    assert [entry["query"] for entry in results] == [
        "alpha scene",
        "ALPHA  scene",
        "beta scene",
    ]
    # Cross-query dedup: exactly one of alpha/beta claims the shared
    # hit (batch workers race); the duplicate query mirrors the winner.
    assert results[0]["items"] == results[1]["items"]
    assert len(results[0]["items"]) + len(results[2]["items"]) == 1
    assert sorted(set(api_queries)) == ["alpha scene", "beta scene"]
    assert persist_calls["count"] == 1
    catalog = json.loads((tmp_path / "out" / "broll_catalog.json").read_text(encoding="utf-8"))
    assert catalog


def test_suggest_slots_variable_pacing_varies() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    def sentence(
        sid: int,
        words: list[tuple[str, float, float]],
    ) -> EditedSentence:
        return EditedSentence(
            id=sid,
            edited_start_sec=words[0][1],
            edited_end_sec=words[-1][2],
            source_start_sec=words[0][1],
            source_end_sec=words[-1][2],
            text=" ".join(word for word, _s, _e in words),
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=start,
                    edited_end_sec=end,
                    source_start_sec=start,
                    source_end_sec=end,
                )
                for word, start, end in words
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=60.0,
        sentences=[
            sentence(0, [("hoje", 0.0, 0.5), ("gato", 0.5, 2.5)]),
            sentence(
                1,
                [
                    ("o", 20.0, 20.3),
                    ("xadrez", 20.3, 20.6),
                    ("final", 20.6, 22.6),
                ],
            ),
            sentence(2, [("casa", 45.0, 45.3)]),
        ],
    )
    slots = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=True,
    )
    assert len(slots) == 3
    durations = [slot.end_sec - slot.start_sec for slot in slots]
    assert all(2.5 - 1e-9 <= d <= 5.5 + 1e-9 for d in durations)
    assert len({round(d, 3) for d in durations}) > 1
    for slot in slots:
        assert slot.start_sec <= slot.anchor_word_sec <= slot.end_sec
    for prev, nxt in zip(slots, slots[1:], strict=False):
        assert nxt.start_sec >= prev.end_sec

    fixed = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=False,
        slot_duration_sec=4.0,
    )
    assert fixed
    assert all(abs((s.end_sec - s.start_sec) - 4.0) < 1e-6 or s.end_sec >= 55.0 for s in fixed)

    with pytest.raises(ValueError, match="invalid_slot_duration_bounds"):
        suggest_broll_slots(
            transcript,
            variable_pacing=True,
            min_slot_duration_sec=6.0,
            max_slot_duration_sec=2.0,
        )


def test_anchor_word_sanitization_and_sentence_floor() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import (
        _is_valid_anchor_word,
        _pick_anchor_word,
        suggest_broll_slots,
    )

    assert not _is_valid_anchor_word(".5")
    assert not _is_valid_anchor_word(".168")
    assert not _is_valid_anchor_word("3,")
    assert not _is_valid_anchor_word("42")
    assert _is_valid_anchor_word("IA")
    assert _is_valid_anchor_word("mercado")

    def _sentence(sid: int, start: float, specs: list[tuple[str, float, float]]):
        return EditedSentence(
            id=sid,
            edited_start_sec=start,
            edited_end_sec=specs[-1][2],
            source_start_sec=start,
            source_end_sec=specs[-1][2],
            text=" ".join(word for word, _s, _e in specs),
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=s,
                    edited_end_sec=e,
                    source_start_sec=s,
                    source_end_sec=e,
                )
                for word, s, e in specs
            ],
        )

    first = _sentence(
        0,
        10.0,
        [
            ("hoje", 10.0, 10.5),
            (".5", 10.5, 10.8),
            ("3,", 10.8, 11.1),
            ("mercado", 11.1, 11.9),
            ("subiu", 11.9, 12.4),
        ],
    )
    picked = _pick_anchor_word(first)
    assert picked is not None
    assert picked.word == "mercado"

    anchor_first = _sentence(
        1,
        30.0,
        [
            ("cidade", 30.0, 30.6),
            ("grande", 30.6, 31.4),
            ("agora", 31.4, 32.0),
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=40.0,
        sentences=[first, anchor_first],
    )
    slots = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=False,
        slot_duration_sec=4.0,
    )
    by_anchor = {slot.anchor_word: slot for slot in slots}
    assert by_anchor["mercado"].start_sec == pytest.approx(11.1 - 0.5)
    assert by_anchor["mercado"].anchor_lead_sec == pytest.approx(0.5)
    # Anchor is the first word: start never precedes the sentence.
    city_slot = by_anchor["cidade"]
    assert city_slot.start_sec == pytest.approx(30.0)
    assert city_slot.start_sec >= 30.0
    assert city_slot.anchor_lead_sec == pytest.approx(0.0)
    banned = {"stock footage", "technology innovation", "abstract background"}
    for slot in slots:
        assert not (set(slot.suggested_queries) & banned)
    assert "city" in " ".join(by_anchor["cidade"].suggested_queries)


def test_anchor_lead_half_second_on_long_sentence() -> None:
    from vf_core.contracts import EditedSentence as _Sentence

    from vf_broll.slot_selector import suggest_broll_slots

    words = [
        _word_at("hoje", 0.0, 0.5),
        _word_at("eu", 0.5, 0.8),
        _word_at("falei", 0.8, 1.4),
        _word_at("muito", 1.4, 2.0),
        _word_at("sobre", 2.0, 2.6),
        _word_at("cidade", 3.8, 4.2),
        _word_at("isso", 4.2, 4.6),
        _word_at("aqui", 4.6, 5.0),
    ]
    sentence = _Sentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=5.0,
        source_start_sec=0.0,
        source_end_sec=5.0,
        text=" ".join(word.word for word in words),
        words=words,
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[sentence],
    )
    slots = suggest_broll_slots(
        transcript,
        max_slots=1,
        min_gap_sec=0.0,
        skip_initial_sec=0.0,
    )
    assert slots
    slot = slots[0]
    assert slot.anchor_word == "cidade"
    assert slot.anchor_word_sec == pytest.approx(3.8)
    assert slot.start_sec == pytest.approx(3.3)
    assert slot.anchor_lead_sec == pytest.approx(0.5)
    assert 0.0 <= slot.anchor_word_sec - slot.start_sec <= 1.0


def _openverse_handler(calls: dict | None = None, title_infix: str = ""):
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if calls is not None:
            calls["total"] = calls.get("total", 0) + 1
            if "api.openverse.org" in url:
                calls["api"] = calls.get("api", 0) + 1
        if url.startswith("https://api.openverse.org/v1/images/"):
            query = request.url.params.get("q", "")
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-cat-1",
                            "title": f"{query} {title_infix}".strip(),
                            "license": "cc0",
                            "url": "https://cdn.test/cat.png",
                            "foreign_landing_url": ("https://openverse.test/cat"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    return handler


def test_catalog_entries_carry_candidate_id(tmp_path: Path) -> None:
    candidates, _warnings = search_broll(
        "gato",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(_openverse_handler()),
        source_mode="online_only",
    )
    assert len(candidates) == 1
    catalog = json.loads((tmp_path / "out" / "broll_catalog.json").read_text(encoding="utf-8"))
    entry = catalog[candidates[0].candidate_id]
    assert entry["candidate_id"] == candidates[0].candidate_id


def test_search_batch_429_circuit_breaker_opens(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    from vf_broll.providers import search_broll_batch

    monkeypatch.setenv("PEXELS_API_KEY", "secret")
    counts = {"pexels": 0}
    lock = threading.Lock()
    base_handler = _openverse_handler()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.pexels.com/"):
            with lock:
                counts["pexels"] += 1
            return httpx.Response(429, json={"error": "rate limited"})
        return base_handler(request)

    queries = [f"tema{index} gato" for index in range(5)]
    results, warnings = search_broll_batch(
        queries,
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["pexels", "openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert warnings.count("pexels_rate_limited_circuit_open") == 1
    # Without a breaker every query would retry pexels (>= 15 calls);
    # the breaker opens after 3 failed invocations (<= 12 raw calls).
    assert counts["pexels"] <= 12
    # Cross-query dedup: the shared fallback candidate is
    # claimed once; at least one slot proves the fallback.
    assert any(entry["items"] for entry in results)


def test_search_batch_warnings_deduped_and_capped(tmp_path: Path) -> None:
    from vf_broll.providers import search_broll_batch

    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            query = request.url.params.get("q", "")
            results = [
                {
                    "id": f"ov-{query}-ok",
                    "title": f"{query} foto",
                    "license": "cc0",
                    "url": "https://cdn.test/ok.png",
                    "foreign_landing_url": "https://openverse.test/ok",
                    "width": 1280,
                    "height": 720,
                }
            ]
            for index in range(6):
                results.append(
                    {
                        "id": f"ov-{query}-noise-{index}",
                        "title": "zzz unrelated thing",
                        "license": "cc0",
                        "url": f"https://cdn.test/noise{index}.png",
                        "foreign_landing_url": ("https://openverse.test/noise"),
                        "width": 1280,
                        "height": 720,
                    }
                )
            return httpx.Response(200, json={"results": results})
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    queries = [f"tema{index}" for index in range(5)]
    results, warnings = search_broll_batch(
        queries,
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(results) == 5
    assert len(warnings) <= 25
    assert "warnings_truncated_count" not in warnings
    assert not any("low_relevance_match" in warning for warning in warnings)
    from vf_broll.providers import load_filter_stats

    stats = load_filter_stats(tmp_path / "out")
    assert stats["low_relevance_match"] == 30
    assert all(
        entry["filter_stats"]["low_relevance_match"] == 6
        for entry in results
    )


def test_search_broll_shared_cache_dir_across_outputs(
    tmp_path: Path,
) -> None:
    calls: dict = {}
    transport = httpx.MockTransport(_openverse_handler(calls))
    shared = tmp_path / "shared-cache"
    first, _w1 = search_broll(
        "gato",
        tmp_path / "out1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert len(first) == 1
    assert (shared / "search_cache.json").is_file()
    calls_after_first = calls.get("api", 0)
    second, _w2 = search_broll(
        "gato",
        tmp_path / "out2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert second[0].candidate_id == first[0].candidate_id
    assert calls.get("api", 0) == calls_after_first


def test_search_broll_shared_downloads_cache_single_http(
    tmp_path: Path,
) -> None:
    image_bytes = _png_bytes(1280, 720)
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-dl-1",
                            "title": "Cidade",
                            "license": "cc0",
                            "url": "https://cdn.test/city.png",
                            "foreign_landing_url": ("https://openverse.test/city"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            calls["cdn"] += 1
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    shared = tmp_path / "shared"
    first, _w1 = search_broll(
        "cidade",
        tmp_path / "out1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        use_cache=False,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert len(first) == 1
    assert calls["cdn"] == 1
    assert list((shared / "downloads").glob("*"))
    second, _w2 = search_broll(
        "cidade",
        tmp_path / "out2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        use_cache=False,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert len(second) == 1
    assert calls["cdn"] == 1
    assert second[0].local_path.startswith(str((tmp_path / "out2").resolve()))
    assert Path(second[0].local_path).is_file()


def test_provider_order_and_resolution_band_bonus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_broll.providers import _provider_order, _resolution_bonus

    assert _resolution_bonus(1920) == 3.0
    assert _resolution_bonus(1600) == 0.0
    assert _resolution_bonus(1599) == -1.5
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", "u-key")
    monkeypatch.setenv("PEXELS_API_KEY", "p-key")
    monkeypatch.setenv("PIXABAY_API_KEY", "x-key")
    order = _provider_order("image", None)
    assert order.index("unsplash") < order.index("pexels")
    assert order.index("pexels") < order.index("pixabay")


def test_search_broll_image_ranking_prefers_higher_resolution(
    tmp_path: Path,
) -> None:
    small_bytes = _png_bytes(1280, 720)
    big_bytes = _png_bytes(1920, 1080)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://api.openverse.org/v1/images/"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-small",
                            "title": "cidade pequena",
                            "license": "cc0",
                            "url": "https://cdn.test/small.png",
                            "foreign_landing_url": ("https://openverse.test/small"),
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "id": "ov-big",
                            "title": "cidade grande",
                            "license": "cc0",
                            "url": "https://cdn.test/big.png",
                            "foreign_landing_url": ("https://openverse.test/big"),
                            "width": 1920,
                            "height": 1080,
                        },
                    ]
                },
            )
        if url.endswith("small.png"):
            return httpx.Response(200, content=small_bytes)
        if url.endswith("big.png"):
            return httpx.Response(200, content=big_bytes)
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert [c.width for c in candidates] == [1920, 1280]


def _approved_dir(tmp_path: Path, names: list[str]) -> Path:
    directory = tmp_path / "approved_broll"
    directory.mkdir(parents=True, exist_ok=True)
    for name in names:
        _write_png(directory / name, 1280, 720)
    return directory


def test_search_broll_unsafe_content_rejected_before_download(
    tmp_path: Path,
) -> None:
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-unsafe",
                            "title": "CCTV shooting footage",
                            "license": "cc0",
                            "url": "https://cdn.test/u.png",
                            "foreign_landing_url": ("https://openverse.test/u"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        calls["cdn"] += 1
        return httpx.Response(200, content=_png_bytes(1280, 720))

    candidates, _warnings = search_broll(
        "city",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert candidates == []
    assert calls["cdn"] == 0


def test_search_broll_long_video_metadata_prefiltered(
    tmp_path: Path,
) -> None:
    calls = {"cdn": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-long",
                            "title": "city timelapse long",
                            "duration": 400,
                            "license": "cc0",
                            "url": "https://cdn.test/long.mp4",
                            "foreign_landing_url": ("https://openverse.test/long"),
                            "width": 1920,
                            "height": 1080,
                        }
                    ]
                },
            )
        calls["cdn"] += 1
        return httpx.Response(404)

    candidates, _warnings = search_broll(
        "city timelapse",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert candidates == []
    assert calls["cdn"] == 0


def test_search_batch_approved_auto_zero_http_when_enough(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll_batch

    approved = _approved_dir(tmp_path, ["alpha.png", "beta.png", "gamma.png"])
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    results, _warnings = search_broll_batch(
        ["alpha", "beta", "gamma"],
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
        source_mode="auto",
    )
    assert calls["total"] == 0
    all_items = [entry["items"][0] for entry in results]
    assert len(all_items) == 3
    assert all(item.provider == "approved" for item in all_items)
    assert len({item.candidate_id for item in all_items}) == 3


def test_search_batch_approved_auto_completes_online(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll_batch

    approved = _approved_dir(tmp_path, ["alpha.png", "beta.png", "gamma.png"])
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            query = request.url.params.get("q", "")
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": f"ov-{query}",
                            "title": f"{query} online",
                            "license": "cc0",
                            "url": f"https://cdn.test/{query}.png",
                            "foreign_landing_url": ("https://openverse.test/x"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        return httpx.Response(200, content=image_bytes)

    results, _warnings = search_broll_batch(
        ["alpha", "beta", "gamma", "delta", "epsilon"],
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
        source_mode="auto",
    )
    all_items = [entry["items"][0] for entry in results]
    assert len(all_items) == 5
    assert sum(1 for item in all_items if item.provider == "approved") == 3
    assert sum(1 for item in all_items if item.provider == "openverse") == 2
    assert len({item.candidate_id for item in all_items}) == 5


def test_search_broll_approved_only_empty_dir_no_http(
    tmp_path: Path,
) -> None:
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    empty = tmp_path / "empty_approved"
    empty.mkdir()
    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="approved_only",
        approved_dir=str(empty),
    )
    assert candidates == []
    assert "approved_broll_dir_empty" in warnings
    assert calls["total"] == 0


def test_search_batch_cross_query_dedup_and_catalog_queries(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll_batch

    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-shared",
                            "title": "cidade azul verde",
                            "license": "cc0",
                            "url": "https://cdn.test/shared.png",
                            "foreign_landing_url": ("https://openverse.test/shared"),
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "id": "ov-second",
                            "title": "cidade azul",
                            "license": "cc0",
                            "url": "https://cdn.test/second.png",
                            "foreign_landing_url": ("https://openverse.test/second"),
                            "width": 1280,
                            "height": 720,
                        },
                    ]
                },
            )
        return httpx.Response(200, content=image_bytes)

    results, _warnings = search_broll_batch(
        ["cidade azul", "cidade verde"],
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    ids = [entry["items"][0].candidate_id for entry in results]
    assert len(ids) == 2
    assert len(set(ids)) == 2

    catalog = json.loads((tmp_path / "out" / "broll_catalog.json").read_text(encoding="utf-8"))
    shared_entry = next(
        entry
        for entry in catalog.values()
        if entry.get("candidate_id") == ids[0] or "shared" in str(entry.get("local_path") or "")
    )
    assert shared_entry["queries"]
    assert shared_entry["provider"]


def test_search_batch_generates_candidates_html(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll_batch

    approved = _approved_dir(tmp_path, ["a&b.png", "beta.png"])
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    results, _warnings = search_broll_batch(
        ["a&b", "beta"],
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        approved_dir=str(approved),
        source_mode="auto",
    )
    html_path = tmp_path / "out" / "broll_candidates.html"
    assert html_path.is_file()
    content = html_path.read_text(encoding="utf-8")
    assert "a&amp;b" in content
    assert "<img" in content
    for entry in results:
        for item in entry["items"]:
            assert item.candidate_id in content


def test_search_generic_query_expanded_before_http(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import search_broll

    seen_queries: list[str] = []
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            seen_queries.append(str(request.url.params.get("q", "")))
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-person",
                            "title": "portrait person natural light",
                            "duration": 0,
                            "license": "cc0",
                            "url": "https://cdn.test/person.png",
                            "foreign_landing_url": ("https://ov.test/person"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        return httpx.Response(200, content=image_bytes)

    candidates, warnings = search_broll(
        "person",
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert "broll_generic_query_expanded" in warnings
    assert seen_queries
    assert all(q != "person" for q in seen_queries)
    assert candidates


def test_search_low_relevance_filtered(tmp_path: Path) -> None:
    from vf_broll.providers import search_broll

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-dance",
                            "title": "traditional dance festival",
                            "duration": 0,
                            "license": "cc0",
                            "url": "https://cdn.test/dance.png",
                            "foreign_landing_url": ("https://ov.test/dance"),
                            "width": 1280,
                            "height": 720,
                        }
                    ]
                },
            )
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "empty wallet coins wooden table",
        tmp_path / "out",
        kind="image",
        limit=3,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert candidates == []
    assert "broll_low_relevance_filtered" in warnings


def _slots_transcript(duration: float, step: float):
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    sentences = []
    cursor = 0.0
    index = 0
    while cursor < duration - 1e-9:
        end = min(duration, cursor + step)
        words = [
            EditedWord(
                word=f"palavra{index}",
                edited_start_sec=cursor + frac * (end - cursor) / 3,
                edited_end_sec=cursor + (frac + 1) * (end - cursor) / 3,
                source_start_sec=cursor + frac * (end - cursor) / 3,
                source_end_sec=cursor + (frac + 1) * (end - cursor) / 3,
            )
            for frac in range(3)
        ]
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=cursor,
                edited_end_sec=end,
                source_start_sec=cursor,
                source_end_sec=end,
                text=f"frase calma numero {index} aqui",
                words=words,
            )
        )
        cursor = end
        index += 1
    return EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def test_full_cover_slots_contiguous_no_cap() -> None:
    from vf_broll.slot_selector import suggest_broll_slots

    transcript = _slots_transcript(660.0, 8.0)
    slots = suggest_broll_slots(
        transcript,
        coverage_mode="full_cover",
        min_slot_duration_sec=4.0,
        max_slot_duration_sec=8.0,
    )
    assert slots[0].start_sec == 0.0
    assert slots[-1].end_sec == 660.0
    assert len(slots) > 80
    for previous, following in zip(slots, slots[1:], strict=False):
        assert following.start_sec == previous.end_sec
    assert all(slot.transition == "cut" for slot in slots)


def test_sparse_slots_avoid_v1_camera_fx_windows() -> None:
    from vf_core.timeline_occupancy import (
        OccupancyInterval,
        TimelineOccupancy,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    transcript = _slots_transcript(60.0, 4.0)
    occupancy = TimelineOccupancy(
        windows=[OccupancyInterval(track="v1_camera_fx", start_sec=10.0, end_sec=20.0)]
    )
    slots = suggest_broll_slots(
        transcript,
        coverage_mode="sparse",
        occupancy=occupancy,
    )
    assert slots
    assert all(slot.end_sec <= 10.0 or slot.start_sec >= 20.0 for slot in slots)


def _pixabay_handler(hits: list[dict], downloads: list[str]):
    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/"):
            return httpx.Response(200, json={"hits": hits})
        if url.startswith("https://cdn.test/"):
            downloads.append(url)
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    return handler


def _pixabay_hit(item_id: int, tags: str, **extra: object) -> dict:
    hit: dict = {
        "id": item_id,
        "tags": tags,
        "user": "tester",
        "pageURL": f"https://pixabay.test/{item_id}",
        "fullHDURL": f"https://cdn.test/{item_id}.png",
        "imageWidth": 1280,
        "imageHeight": 720,
    }
    hit.update(extra)
    return hit


def test_search_broll_filters_ai_generated_pixabay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool"))
    downloads: list[str] = []
    hits = [
        _pixabay_hit(101, "robot, ai generated, art"),
        _pixabay_hit(102, "robot, technology"),
        _pixabay_hit(103, "robot, machine", is_ai=True),
    ]

    candidates, _warnings = search_broll(
        "robot",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=5,
        providers=["pixabay"],
        transport=httpx.MockTransport(_pixabay_handler(hits, downloads)),
        allow_ai_generated=False,
        use_cache=False,
        source_mode="online_only",
    )

    assert [c.candidate_id for c in candidates] == ["pixabay-image-102"]
    assert downloads == ["https://cdn.test/102.png"]


def test_search_broll_exclude_candidate_ids_and_catalog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool"))
    hits = [
        _pixabay_hit(201, "robot, technology"),
        _pixabay_hit(202, "robot, machine"),
    ]
    downloads: list[str] = []
    transport = httpx.MockTransport(_pixabay_handler(hits, downloads))
    output = tmp_path / "out"

    first, _w1 = search_broll(
        "robot",
        output,
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["pixabay"],
        transport=transport,
        use_cache=False,
        source_mode="online_only",
    )
    assert {c.candidate_id for c in first} == {
        "pixabay-image-201",
        "pixabay-image-202",
    }

    second, warnings2 = search_broll(
        "robot",
        output,
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["pixabay"],
        transport=transport,
        use_cache=False,
        exclude_candidate_ids=["pixabay-image-202"],
        source_mode="online_only",
    )
    assert [c.candidate_id for c in second] == ["pixabay-image-201"]
    assert any("broll_duplicate_candidate_excluded" in warning for warning in warnings2)
    catalog = json.loads((output / "broll_catalog.json").read_text(encoding="utf-8"))
    entry = catalog["pixabay-image-202"]
    assert "robot" in entry["queries_matched"]


def test_search_broll_reuses_global_pool_without_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool"))
    monkeypatch.delenv("VF_STUDIO_DISABLE_SHARED_CACHE", raising=False)
    monkeypatch.delenv("VF_STUDIO_CACHE_DIR", raising=False)
    hits = [_pixabay_hit(301, "robot, technology")]
    downloads1: list[str] = []
    first, _w1 = search_broll(
        "robot",
        tmp_path / "proj1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(_pixabay_handler(hits, downloads1)),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(first) == 1
    assert downloads1 == ["https://cdn.test/301.png"]
    assert (tmp_path / "pool" / "broll").is_dir()

    downloads2: list[str] = []
    second, _w2 = search_broll(
        "robot",
        tmp_path / "proj2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(_pixabay_handler(hits, downloads2)),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(second) == 1
    assert downloads2 == []
    assert Path(second[0].local_path).is_file()


def test_pixabay_video_large_too_big_falls_back_to_medium(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vf_broll.providers as providers_module

    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool"))
    video_bytes = _write_mp4(tmp_path / "source.mp4", seconds=1.0).read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/videos/"):
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 501,
                            "tags": "robot machine",
                            "user": "tester",
                            "pageURL": "https://pixabay.test/501",
                            "duration": 2,
                            "videos": {
                                "large": {
                                    "url": "https://cdn.test/501-large.mp4",
                                    "width": 1920,
                                    "height": 1080,
                                    "size": (providers_module.MAX_DOWNLOAD_BYTES + 1),
                                },
                                "medium": {
                                    "url": "https://cdn.test/501-medium.mp4",
                                    "width": 1280,
                                    "height": 720,
                                    "size": 1024,
                                },
                            },
                        }
                    ]
                },
            )
        if url.endswith("/501-large.mp4"):
            raise AssertionError("large stream must not be downloaded")
        if url.endswith("/501-medium.mp4"):
            if request.method == "HEAD":
                return httpx.Response(
                    200,
                    headers={"content-length": str(len(video_bytes))},
                )
            return httpx.Response(200, content=video_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "robot",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=1,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.candidate_id == "pixabay-video-501"
    assert candidate.download_url.endswith("501-medium.mp4")
    assert (candidate.width, candidate.height) == (1280, 720)
    assert Path(candidate.local_path).is_file()
    assert not any("too_large" in warning for warning in warnings)


def test_pixabay_video_too_large_skips_only_candidate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PIXABAY_API_KEY", "test-key")
    monkeypatch.setenv("VF_STUDIO_MEDIA_POOL_DIR", str(tmp_path / "pool"))
    video_bytes = _write_mp4(tmp_path / "source.mp4", seconds=1.0).read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://pixabay.com/api/videos/"):
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "id": 601,
                            "tags": "robot machine",
                            "user": "tester",
                            "pageURL": "https://pixabay.test/601",
                            "duration": 2,
                            "videos": {
                                "large": {
                                    "url": "https://cdn.test/601-large.mp4",
                                    "width": 1920,
                                    "height": 1080,
                                }
                            },
                        },
                        {
                            "id": 602,
                            "tags": "robot technology",
                            "user": "tester",
                            "pageURL": "https://pixabay.test/602",
                            "duration": 2,
                            "videos": {
                                "large": {
                                    "url": "https://cdn.test/602-large.mp4",
                                    "width": 1920,
                                    "height": 1080,
                                }
                            },
                        },
                    ]
                },
            )
        if url.endswith("/601-large.mp4"):
            if request.method == "HEAD":
                return httpx.Response(
                    200,
                    headers={"content-length": str(41 * 1024 * 1024)},
                )
            raise AssertionError("oversized GET must not run")
        if url.endswith("/602-large.mp4"):
            if request.method == "HEAD":
                return httpx.Response(
                    200,
                    headers={"content-length": str(len(video_bytes))},
                )
            return httpx.Response(200, content=video_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "robot",
        tmp_path / "out",
        kind="video",
        orientation="landscape",
        limit=2,
        providers=["pixabay"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert [c.candidate_id for c in candidates] == ["pixabay-video-602"]
    assert not any("too_large" in warning for warning in warnings)
    from vf_broll.providers import load_filter_stats

    stats = load_filter_stats(tmp_path / "out")
    assert stats["video_too_large_skipped"] == 1


def test_suggest_slots_min_two_seconds_near_half_end() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    def _sentence(
        sentence_id: int,
        start: float,
        end: float,
        text: str,
    ) -> EditedSentence:
        tokens = text.split()
        share = (end - start) / max(1, len(tokens))
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=start,
            edited_end_sec=end,
            source_start_sec=start,
            source_end_sec=end,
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

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=600.0,
        sentences=[
            _sentence(0, 0.0, 10.0, "cidade movimentada no centro"),
            _sentence(1, 44.7, 45.0, "ponto final"),
        ],
    )
    slots = suggest_broll_slots(transcript, max_slots=0)
    assert slots
    for slot in slots:
        assert slot.end_sec - slot.start_sec >= 2.0 - 1e-9

    short = _slots_transcript(1.5, 1.5)
    short_slots = suggest_broll_slots(
        short,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        min_slot_duration_sec=1.0,
        max_slot_duration_sec=1.5,
    )
    assert all(slot.end_sec - slot.start_sec >= 1.5 - 1e-9 for slot in short_slots)


def test_queries_never_mix_portuguese_verbs_or_stopwords() -> None:
    from vf_broll.slot_selector import (
        _PT_EN_TERMS,
        _STOPWORDS_FOLDED,
        _queries,
    )

    for term in (
        "dele",
        "dela",
        "deles",
        "delas",
        "tenta",
        "tentar",
        "pensar",
        "debater",
        "devolver",
        "colar",
        "proximo",
        "proxima",
        "nova",
        "novo",
        "gratis",
        "gratuito",
        "perder",
        "ganhar",
        "venceu",
        "anos",
        "vez",
        "parte",
        "forma",
        "jeito",
        "lado",
        "ponto",
        "estao",
        "vao",
        "tava",
        "usar",
        "usou",
        "fazer",
        "fez",
    ):
        assert term in _STOPWORDS_FOLDED
    assert _PT_EN_TERMS["ferramenta"] == "developer typing laptop code"
    assert _PT_EN_TERMS["integracao"] == "software workflow"
    assert _PT_EN_TERMS["agente"] == "artificial intelligence assistant"
    assert _PT_EN_TERMS["telefone"] == "phone call smartphone"
    assert _PT_EN_TERMS["email"] == "email inbox laptop"
    assert _PT_EN_TERMS["pagamento"] == "online payment shopping"
    assert _PT_EN_TERMS["reuniao"] == "business meeting office"
    assert _PT_EN_TERMS["senha"] == "cybersecurity password laptop"
    assert _PT_EN_TERMS["aplicativo"] == "smartphone apps"
    assert _PT_EN_TERMS["restaurante"] == "restaurant table"
    assert _PT_EN_TERMS["reserva"] == "restaurant table"
    assert _PT_EN_TERMS["estrategia"] == "business strategy"
    assert _PT_EN_TERMS["controle"] == "dashboard screen"
    assert _PT_EN_TERMS["cliques"] == "computer mouse clicking"
    assert _PT_EN_TERMS["site"] == "website browser laptop"
    assert _PT_EN_TERMS["entrega"] == "delivery box"
    assert _PT_EN_TERMS["cliente"] == "customer service"
    assert _PT_EN_TERMS["navegador"] == "web browser laptop"

    banned = {
        "dele",
        "dela",
        "tenta",
        "tentar",
        "gratis",
        "gratuito",
        "venceu",
        "perder",
        "anos",
        "google",
        "gemini",
        "openai",
        "anthropic",
        "amazon",
        "meta",
    }
    for phrase in (
        "dele tenta",
        "ferramenta gratis",
        "google venceu",
        "money perder",
        "internet anos",
    ):
        queries = _queries(phrase.split(), phrase)
        assert queries
        for query in queries:
            assert query.isascii()
            assert not (set(query.casefold().split()) & banned)
            assert len(query.split()) >= 2


def test_queries_clean_abstract_translations() -> None:
    from vf_broll.slot_selector import _PT_EN_TERMS, _queries

    assert _PT_EN_TERMS["mercado"] == "digital business analytics laptop"
    assert _PT_EN_TERMS["dia"] == "person working desk morning laptop"
    assert _PT_EN_TERMS["manha"] == "person working desk morning laptop"
    assert _PT_EN_TERMS["internet"] == "data center server room technology"
    forbidden = {
        "market closeup view",
        "screen day",
        "internet closeup view",
    }
    for phrase in ("mercado", "dia na tela", "internet"):
        queries = _queries(phrase.split(), phrase)
        assert queries
        assert not (set(queries) & forbidden)
        assert all(query.isascii() and len(query.split()) >= 2 for query in queries)
    abstract_terms = {
        "market",
        "internet",
        "software",
        "system",
        "ai",
        "cloud",
        "network",
        "economy",
        "screen",
        "day",
        "data",
        "digital",
    }
    for term in abstract_terms:
        queries = _queries([term], term)
        assert queries
        assert all(
            not query.casefold().endswith(" closeup view")
            or query.casefold().removesuffix(" closeup view") not in abstract_terms
            for query in queries
        )


def test_suggest_slots_visual_english_queries_and_anchor() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    def sentence(
        sentence_id: int,
        words: list[tuple[str, float, float]],
    ) -> EditedSentence:
        return EditedSentence(
            id=sentence_id,
            edited_start_sec=words[0][1],
            edited_end_sec=words[-1][2],
            source_start_sec=words[0][1],
            source_end_sec=words[-1][2],
            text=" ".join(word for word, _s, _e in words),
            words=[
                EditedWord(
                    word=word,
                    edited_start_sec=start,
                    edited_end_sec=end,
                    source_start_sec=start,
                    source_end_sec=end,
                )
                for word, start, end in words
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=30.0,
        sentences=[
            sentence(
                0,
                [
                    ("entao", 0.0, 0.4),
                    ("o", 0.4, 0.5),
                    ("SamAltman", 0.5, 1.2),
                    ("falava", 1.2, 1.8),
                    ("sobre", 1.8, 2.2),
                    ("inteligencia", 2.2, 3.0),
                    ("artificial", 3.0, 3.8),
                    ("usando", 3.8, 4.4),
                    ("computador", 4.4, 5.2),
                ],
            )
        ],
    )

    slots = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=True,
    )

    assert slots
    for slot in slots:
        assert slot.start_sec <= slot.anchor_word_sec <= slot.end_sec
        for query in slot.suggested_queries:
            for fragment in ("falava", "usando", "entao"):
                assert fragment not in query.casefold()


def _write_rotated_mp4(path: Path) -> Path:
    """1280x720 MP4 whose tkhd matrix rotates it 90 degrees.

    ffmpeg 6.1 ignores ``rotate=90`` metadata on encode, so patch
    the first tkhd display matrix (what real phones carry).
    """
    import struct as _struct

    _write_mp4(path)
    payload = bytearray(path.read_bytes())
    tkhd_at = payload.find(b"tkhd")
    assert tkhd_at > 0
    version = payload[tkhd_at + 4]
    matrix_at = (tkhd_at - 4) + (56 if version == 1 else 48)
    payload[matrix_at : matrix_at + 36] = _struct.pack(
        ">9i",
        0,
        0x00010000,
        0,
        -0x00010000,
        0,
        0,
        0,
        0,
        0x40000000,
    )
    path.write_bytes(bytes(payload))
    return path


def test_rotated_video_rejected_landscape_accepted_portrait(
    tmp_path: Path,
) -> None:
    from vf_core.ffmpeg import probe_media

    media = tmp_path / "media"
    media.mkdir()
    rotated = _write_rotated_mp4(media / "rodado.mp4")
    probe = probe_media(rotated)
    assert probe.rotation in (90, 270)
    assert (probe.display_width, probe.display_height) == (
        720,
        1280,
    )

    landscape, warnings = search_broll(
        "local",
        tmp_path / "out-landscape",
        kind="video",
        orientation="landscape",
        local_media_dir=media,
        providers=["local"],
        source_mode="online_only",
    )
    assert landscape == []
    assert any(
        warning.startswith("broll_video_rotated_orientation_mismatch") for warning in warnings
    )

    portrait, _portrait_warnings = search_broll(
        "local",
        tmp_path / "out-portrait",
        kind="video",
        orientation="portrait",
        local_media_dir=media,
        providers=["local"],
        source_mode="online_only",
    )
    assert len(portrait) == 1
    assert (portrait[0].width, portrait[0].height) == (720, 1280)


def test_search_image_below_hd_resolution_warns(
    tmp_path: Path,
) -> None:
    media = tmp_path / "media"
    media.mkdir()
    _write_png(media / "foto.png", 1280, 853)
    candidates, warnings = search_broll(
        "local",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        local_media_dir=media,
        providers=["local"],
        source_mode="online_only",
    )
    assert len(candidates) == 1
    assert not any(
        warning.startswith("broll_image_below_hd_resolution:")
        for warning in warnings
    )
    from vf_broll.providers import load_filter_stats

    stats = load_filter_stats(tmp_path / "out")
    assert stats["image_below_hd_resolution"] == 1


def _word_at(text: str, start: float, end: float) -> EditedWord:
    return EditedWord(
        word=text,
        edited_start_sec=start,
        edited_end_sec=end,
        source_start_sec=start,
        source_end_sec=end,
    )


def test_anchor_fields_stays_inside_window() -> None:
    from vf_core.contracts import EditedSentence as _Sentence

    from vf_broll.slot_selector import _anchor_fields, _fold

    sentence = _Sentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=20.0,
        source_start_sec=0.0,
        source_end_sec=20.0,
        text="montanha altissima e depois floresta cresceu muito",
        words=[
            _word_at("montanha", 1.0, 2.0),
            _word_at("altissima", 2.0, 3.0),
            _word_at("e", 10.2, 10.4),
            _word_at("floresta", 11.0, 12.0),
            _word_at("cresceu", 12.0, 13.0),
            _word_at("muito", 13.0, 14.0),
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[sentence],
    )
    anchor_word, anchor_sec, covered = _anchor_fields(transcript, sentence, 10.0, 14.0)
    assert anchor_word == "floresta"
    assert 10.0 <= anchor_sec <= 14.0
    assert _fold(anchor_word) in _fold(covered)
    assert "montanha" not in covered


def test_paired_slots_shift_around_screen_recording() -> None:
    from vf_core.contracts import EditedSentence as _Sentence
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_broll.slot_selector import _paired_slots

    visuals = [
        "carro",
        "cachorro",
        "floresta",
        "praia",
        "montanha",
        "cidade",
        "bicicleta",
        "barco",
        "comida",
    ]
    sentences = []
    for index, visual in enumerate(visuals):
        start = index * 5.0
        words = [
            _word_at("fala", start + 0.5, start + 1.5),
            _word_at(visual, start + 2.0, start + 3.0),
            _word_at("importante", start + 3.5, start + 4.5),
        ]
        sentences.append(
            _Sentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=start + 5.0,
                source_start_sec=start,
                source_end_sec=start + 5.0,
                text=" ".join(word.word for word in words),
                words=words,
            )
        )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=45.0,
        sentences=sentences,
    )
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=15.0,
                is_screen_recording=True,
            )
        ],
    )
    slots = _paired_slots(
        transcript,
        duration=45.0,
        density_sec=45.0,
        min_gap_sec=0.0,
        slot_duration_sec=4.0,
        skip_initial_sec=0.0,
        variable_pacing=False,
        scene_map=scene_map,
        avoid_screen_recording=True,
    )
    assert len(slots) == 2
    assert {slot.recommended_kind for slot in slots} == {
        "video",
        "image",
    }
    for slot in slots:
        assert slot.start_sec >= 15.0
        assert slot.end_sec <= 45.0


def test_search_broll_cache_hit_persists_catalog(tmp_path: Path) -> None:
    calls: dict = {}
    transport = httpx.MockTransport(_openverse_handler(calls))
    shared = tmp_path / "shared-cache"
    first, _w1 = search_broll(
        "gato",
        tmp_path / "out1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert len(first) == 1
    second, _w2 = search_broll(
        "gato",
        tmp_path / "out2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert second[0].candidate_id == first[0].candidate_id
    catalog_path = tmp_path / "out2" / "broll_catalog.json"
    assert catalog_path.is_file()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    assert first[0].candidate_id in catalog


def test_search_broll_cache_hit_respects_used_ids(
    tmp_path: Path,
) -> None:
    import threading as _threading

    calls: dict = {}
    transport = httpx.MockTransport(_openverse_handler(calls))
    shared = tmp_path / "shared-cache"
    used_ids: set[str] = set()
    used_lock = _threading.Lock()
    first, _w1 = search_broll(
        "gato",
        tmp_path / "out1",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        _used_ids=used_ids,
        _used_lock=used_lock,
        source_mode="online_only",
    )
    assert len(first) == 1
    # Same claimed ids: the cache hit must not re-return the used
    # candidate (it falls through to the normal collect path).
    second, _w2 = search_broll(
        "gato",
        tmp_path / "out2",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        _used_ids=used_ids,
        _used_lock=used_lock,
        source_mode="online_only",
    )
    assert second == []
    third, _w3 = search_broll(
        "gato",
        tmp_path / "out3",
        kind="image",
        orientation="landscape",
        limit=1,
        providers=["openverse"],
        transport=transport,
        shared_cache_dir=str(shared),
        source_mode="online_only",
    )
    assert third[0].candidate_id == first[0].candidate_id


def test_candidates_html_dados_layout(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from vf_broll.providers import _candidates_html

    entry = {
        "query": "gato",
        "items": [
            SimpleNamespace(
                local_path="",
                kind="image",
                width=800,
                height=600,
                duration_sec=0.0,
                candidate_id="cand-1",
                title="Gato",
                provider="local",
                license="CC0",
            )
        ],
    }
    dados_out = tmp_path / "dados out"
    (dados_out / "_dados" / "revisao").mkdir(parents=True)
    target = _candidates_html(dados_out, [entry])
    assert target == (dados_out / "_dados" / "revisao" / "broll_candidates.html")
    assert target.is_file()

    legacy_out = tmp_path / "legacy out"
    legacy_out.mkdir()
    legacy_target = _candidates_html(legacy_out, [entry])
    assert legacy_target == legacy_out / "broll_candidates.html"
    assert legacy_target.is_file()


def test_load_broll_catalogs_finds_dados_state(
    tmp_path: Path,
) -> None:
    from vf_broll.pipeline import _load_broll_catalogs

    out = tmp_path / "proj"
    state = out / "_dados" / "state"
    state.mkdir(parents=True)
    (state / "broll_catalog.json").write_text(
        json.dumps(
            {
                "cand-1": {
                    "local_path": "/tmp/media.mp4",
                    "creator": "Ada",
                    "license": "CC0",
                }
            }
        ),
        encoding="utf-8",
    )
    merged = _load_broll_catalogs(out, out / "job_state.json")
    assert merged["cand-1"]["creator"] == "Ada"


def test_queries_clean_new_mappings_and_rotating_fallback() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )

    from vf_broll.slot_selector import (
        _FALLBACK_QUERIES,
        _PT_EN_TERMS,
        _queries,
        suggest_broll_slots,
    )

    assert _PT_EN_TERMS["ferramenta"] == "developer typing laptop code"
    assert _PT_EN_TERMS["modelagem"] == "computer monitor interface workspace"
    tool_queries = _queries(["ferramenta"], "ferramenta")
    assert "developer typing laptop code" in tool_queries
    assert "software tool" not in tool_queries
    model_queries = _queries(["modelagem", "3d"], "modelagem 3d")
    assert "computer monitor interface workspace" in model_queries
    assert "3d modeling design computer screen" not in model_queries

    sentences = []
    for index in range(18):
        start = index * 10.0
        text = "e o a de que em"
        tokens = text.split()
        step = 5.0 / len(tokens)
        sentences.append(
            EditedSentence(
                id=index,
                edited_start_sec=start,
                edited_end_sec=start + 5.0,
                source_start_sec=start,
                source_end_sec=start + 5.0,
                text=text,
                words=[
                    EditedWord(
                        word=token,
                        edited_start_sec=start + i * step,
                        edited_end_sec=start + (i + 1) * step,
                        source_start_sec=start + i * step,
                        source_end_sec=start + (i + 1) * step,
                    )
                    for i, token in enumerate(tokens)
                ],
            )
        )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=180.0,
        sentences=sentences,
    )
    slots = suggest_broll_slots(transcript, density_sec=45.0)
    windows = sorted({int(slot.start_sec // 45.0) for slot in slots})
    assert windows == [0, 1, 2, 3]
    fallback_by_window: dict[int, str] = {}
    for slot in slots:
        query = slot.suggested_queries[0]
        assert query != "daily life scene"
        assert query in _FALLBACK_QUERIES
        fallback_by_window[int(slot.start_sec // 45.0)] = query
    ordered = [fallback_by_window[index] for index in range(4)]
    assert all(left != right for left, right in zip(ordered, ordered[1:], strict=False))


def test_suggest_slots_fill_pass_closes_window_after_occupancy() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )
    from vf_core.timeline_occupancy import (
        OccupancyInterval,
        TimelineOccupancy,
    )

    from vf_broll.slot_selector import suggest_broll_slots

    def sentence(index: int) -> EditedSentence:
        start = index * 9.0
        text = f"cidade carro praia montanha radio numero {index}"
        tokens = text.split()
        step = 8.0 / len(tokens)
        return EditedSentence(
            id=index,
            edited_start_sec=start,
            edited_end_sec=start + 8.0,
            source_start_sec=start,
            source_end_sec=start + 8.0,
            text=text,
            words=[
                EditedWord(
                    word=token,
                    edited_start_sec=start + i * step,
                    edited_end_sec=start + (i + 1) * step,
                    source_start_sec=start + i * step,
                    source_end_sec=start + (i + 1) * step,
                )
                for i, token in enumerate(tokens)
            ],
        )

    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=180.0,
        sentences=[sentence(index) for index in range(20)],
    )
    occupancy = TimelineOccupancy(
        windows=[OccupancyInterval(track="V3", start_sec=45.0, end_sec=67.5)]
    )
    slots = suggest_broll_slots(
        transcript,
        density_sec=45.0,
        occupancy=occupancy,
    )
    assert len(slots) == 8
    for window in range(4):
        window_slots = [
            slot for slot in slots if window * 45.0 <= slot.start_sec < (window + 1) * 45.0
        ]
        assert sorted(slot.recommended_kind for slot in window_slots) == [
            "image",
            "video",
        ]
        for slot in window_slots:
            assert not (slot.start_sec < 67.5 and slot.end_sec > 45.0)
        ordered = sorted(window_slots, key=lambda item: item.start_sec)
        assert ordered[1].start_sec - ordered[0].end_sec >= 0.8 - 1e-6


def test_suggest_slots_all_screen_window_warns_skipped() -> None:
    from vf_core.contracts import (
        EditedSentence,
        EditedTranscript,
        EditedWord,
    )
    from vf_core.scene_map import SceneMap, SceneSegment

    from vf_broll.slot_selector import suggest_broll_slots

    text = "cidade carro praia montanha"
    tokens = text.split()
    step = 4.0 / len(tokens)
    sentence = EditedSentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=4.0,
        source_start_sec=0.0,
        source_end_sec=4.0,
        text=text,
        words=[
            EditedWord(
                word=token,
                edited_start_sec=20.0 + i * step,
                edited_end_sec=20.0 + (i + 1) * step,
                source_start_sec=20.0 + i * step,
                source_end_sec=20.0 + (i + 1) * step,
            )
            for i, token in enumerate(tokens)
        ],
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=45.0,
        sentences=[sentence],
    )
    scene_map = SceneMap(
        source_video="/tmp/source.mp4",
        segments=[
            SceneSegment(
                start_sec=0.0,
                end_sec=45.0,
                is_screen_recording=True,
            )
        ],
    )
    warnings: list[str] = []
    slots = suggest_broll_slots(
        transcript,
        density_sec=45.0,
        scene_map=scene_map,
        avoid_screen_recording=True,
        warnings_out=warnings,
    )
    assert slots == []
    assert "broll_windows_screen_skipped" in warnings


def test_search_negative_mismatch_filter_drops_woodworking_tool(
    tmp_path: Path,
) -> None:
    from vf_broll.providers import (
        _negative_mismatch_hits,
        _relevance_score,
    )

    image_bytes = _png_bytes(1280, 720)

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.openverse.org" in url:
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-bad",
                            "title": "axe woodworking tool",
                            "license": "cc0",
                            "url": "https://cdn.test/bad.png",
                            "foreign_landing_url": ("https://openverse.test/bad"),
                            "width": 1280,
                            "height": 720,
                        },
                        {
                            "id": "ov-good",
                            "title": ("developer typing laptop code desk"),
                            "license": "cc0",
                            "url": "https://cdn.test/good.png",
                            "foreign_landing_url": ("https://openverse.test/good"),
                            "width": 1280,
                            "height": 720,
                        },
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    query = "developer typing laptop code"
    assert _relevance_score(query, "axe woodworking tool") == 0.0
    assert set(_negative_mismatch_hits(query, "axe woodworking tool")) >= {
        "axe",
        "woodworking",
    }
    candidates, warnings = search_broll(
        query,
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert [candidate.candidate_id for candidate in candidates] == ["openverse-ov-good"]
    assert "broll_negative_mismatch_filtered" not in warnings
    from vf_broll.providers import load_filter_stats

    stats = load_filter_stats(tmp_path / "out")
    assert stats["negative_mismatch_filtered"] == 1


def test_sanitize_search_query_en_portuguese_examples() -> None:
    from vf_broll.slot_selector import (
        _query_is_clean_english,
        sanitize_search_query_en,
    )

    for raw in ("Eles mantiveram preço", "Pensa nisso", "", "!!! ..."):
        query = sanitize_search_query_en(raw)
        assert query
        assert query.isascii()
        assert len(query.split()) >= 2
        assert _query_is_clean_english(query)
        folded = query.casefold()
        for forbidden in ("mantiveram", "preco", "preço", "pensa", "nisso"):
            assert forbidden not in folded


def test_unsplash_orientation_landscape_skips_portrait_silently(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("UNSPLASH_ACCESS_KEY", "test-key")
    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    image_bytes = _png_bytes(1280, 720)
    seen_orientation: list[str] = []
    downloads: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "api.unsplash.com/search/photos" in url:
            seen_orientation.append(
                str(request.url.params.get("orientation") or "")
            )
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "portrait1",
                            "alt_description": "Ocean portrait",
                            "width": 720,
                            "height": 900,
                            "user": {"name": "Portrait"},
                            "urls": {"raw": "https://cdn.test/portrait.png"},
                            "links": {"html": "https://unsplash.test/p"},
                        },
                        {
                            "id": "landscape1",
                            "alt_description": "Ocean landscape",
                            "width": 1280,
                            "height": 720,
                            "user": {"name": "Landscape"},
                            "urls": {"raw": "https://cdn.test/landscape.png"},
                            "links": {"html": "https://unsplash.test/l"},
                        },
                    ]
                },
            )
        if url.startswith("https://cdn.test/"):
            downloads.append(url)
            return httpx.Response(200, content=image_bytes)
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "ocean",
        tmp_path / "out",
        kind="image",
        orientation="landscape",
        limit=2,
        providers=["unsplash"],
        transport=httpx.MockTransport(handler),
        use_cache=False,
        source_mode="online_only",
    )
    assert seen_orientation == ["landscape"]
    assert [candidate.candidate_id for candidate in candidates] == [
        "unsplash-landscape1"
    ]
    assert downloads == ["https://cdn.test/landscape.png"]
    assert not any("asset_orientation_mismatch" in item for item in warnings)


def test_openverse_429_opens_breaker_on_first_hit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vf_broll.providers import _RateLimitBreaker

    monkeypatch.delenv("PEXELS_API_KEY", raising=False)
    monkeypatch.delenv("PIXABAY_API_KEY", raising=False)
    calls = {"openverse": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if "api.openverse.org" in str(request.url):
            calls["openverse"] += 1
            return httpx.Response(429, json={"error": "rate limited"})
        return httpx.Response(404)

    breaker = _RateLimitBreaker()
    transport = httpx.MockTransport(handler)
    all_warnings: list[str] = []
    for index in range(3):
        candidates, warnings = search_broll(
            f"city street people {index}",
            tmp_path / f"out_{index}",
            kind="image",
            orientation="landscape",
            limit=1,
            providers=["openverse"],
            transport=transport,
            use_cache=False,
            source_mode="online_only",
            rate_limit_state=breaker,
        )
        assert candidates == []
        all_warnings.extend(warnings)
    assert calls["openverse"] == 1
    assert "openverse_rate_limited_circuit_open" in all_warnings



def test_ken_burns_single_frame_never_exceeds_duration() -> None:
    motions = (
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
    )
    for motion in motions:
        keyframes = build_ken_burns_keyframes(
            motion,  # type: ignore[arg-type]
            canvas_width=1920,
            canvas_height=1080,
            duration_frames=1,
            zoom_factor=1.06,
        )
        assert keyframes == [
            {
                "frame_offset": 0,
                "x": 0,
                "y": 0,
                "width": 1920,
                "height": 1080,
                "opacity": 1.0,
                "rotation": 0.0,
            }
        ]


def test_suggest_broll_slots_respects_pre_roll_sec() -> None:
    from vf_core.contracts import EditedSentence as _Sentence

    from vf_broll.slot_selector import suggest_broll_slots

    words = [
        _word_at("hoje", 0.0, 0.5),
        _word_at("cidade", 4.0, 4.6),
        _word_at("final", 4.6, 5.0),
    ]
    sentence = _Sentence(
        id=0,
        edited_start_sec=0.0,
        edited_end_sec=5.0,
        source_start_sec=0.0,
        source_end_sec=5.0,
        text="hoje cidade final",
        words=words,
    )
    transcript = EditedTranscript(
        source_video="/tmp/source.mp4",
        width=1920,
        height=1080,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=20.0,
        sentences=[sentence],
    )
    legacy = suggest_broll_slots(
        transcript,
        pair_video_and_image=False,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=False,
        slot_duration_sec=4.0,
        pre_roll_sec=0.8,
    )
    assert legacy
    slot = legacy[0]
    assert slot.anchor_word == "cidade"
    assert slot.anchor_word_sec == pytest.approx(4.0)
    assert slot.start_sec == pytest.approx(3.2)
    assert slot.anchor_lead_sec == pytest.approx(0.8)

    paired = suggest_broll_slots(
        transcript,
        pair_video_and_image=True,
        skip_initial_sec=0.0,
        min_gap_sec=0.0,
        variable_pacing=False,
        slot_duration_sec=4.0,
        pre_roll_sec=0.8,
    )
    city_slots = [item for item in paired if item.anchor_word == "cidade"]
    assert city_slots
    assert any(
        item.start_sec == pytest.approx(3.2)
        and item.anchor_lead_sec == pytest.approx(0.8)
        for item in city_slots
    )


def test_slide_in_bottom_drifts_with_ken_burns_after_entry() -> None:
    keyframes = build_ken_burns_keyframes(
        "slide_in_bottom",
        canvas_width=1920,
        canvas_height=1080,
        duration_frames=90,
        zoom_factor=1.06,
        fps=30,
    )
    assert keyframes[0]["opacity"] == 0.0
    assert keyframes[1]["frame_offset"] == 9
    assert keyframes[1]["opacity"] == 1.0
    post_entry = [
        item for item in keyframes if int(item["frame_offset"]) >= 9
    ]
    assert len(post_entry) >= 2
    assert len(
        {
            (
                int(item["x"]),
                int(item["y"]),
                int(item["width"]),
                int(item["height"]),
            )
            for item in post_entry
        }
    ) >= 2
    last = keyframes[-1]
    assert int(last["width"]) > 1920
    assert int(last["height"]) > 1080
    assert int(last["x"]) <= 0 and int(last["y"]) <= 0
    assert int(last["x"]) + int(last["width"]) >= 1920
    assert int(last["y"]) + int(last["height"]) >= 1080


def test_short_slide_in_bottom_clamps_transition_without_losing_motion() -> None:
    keyframes = build_ken_burns_keyframes(
        "slide_in_bottom",
        canvas_width=1080,
        canvas_height=1920,
        duration_frames=10,
        zoom_factor=1.06,
        fps=30,
    )
    offsets = [int(item["frame_offset"]) for item in keyframes]
    assert offsets == sorted(set(offsets))
    assert offsets[0] == 0
    assert offsets[-1] == 9
    assert keyframes[1]["frame_offset"] < 9
    assert len(keyframes) >= 3
    assert keyframes[1]["opacity"] == 1.0
    assert keyframes[-1]["width"] > 1080


def test_build_slot_ken_burns_keyframes_never_invades_top_panel() -> None:
    from vf_broll.motion import build_slot_ken_burns_keyframes

    for motion in (
        "zoom_in",
        "zoom_out",
        "pan_left",
        "pan_right",
        "diagonal_kb",
    ):
        keyframes = build_slot_ken_burns_keyframes(
            motion,
            slot_x=0,
            slot_y=960,
            slot_w=1080,
            slot_h=960,
            duration_frames=60,
            fps=30,
        )
        assert len(keyframes) >= 2
        assert keyframes[0]["frame_offset"] == 0
        assert keyframes[-1]["frame_offset"] == 59
        rects = {
            (
                int(item["x"]),
                int(item["y"]),
                int(item["width"]),
                int(item["height"]),
            )
            for item in keyframes
        }
        assert len(rects) >= 2
        for item in keyframes:
            x = int(item["x"])
            y = int(item["y"])
            w = int(item["width"])
            h = int(item["height"])
            assert y >= 960
            assert x <= 0
            assert x + w >= 1080
            assert y + h >= 1920


def test_prepare_cover_image_exact_16x9_canvas_from_square_source(
    tmp_path: Path,
) -> None:
    import numpy as np

    from vf_broll.pipeline import _prepare_cover_image

    source = tmp_path / "square.png"
    rng = np.random.default_rng(7)
    array = rng.integers(30, 230, size=(600, 600, 3), dtype=np.uint8)
    Image.fromarray(array, mode="RGB").save(source, format="PNG")
    dest = tmp_path / "out.png"
    _prepare_cover_image(
        source,
        dest,
        KdenliveProfile(width=1920, height=1080, fps_num=30, fps_den=1),
    )
    with Image.open(dest) as prepared:
        assert prepared.size == (1920, 1080)
        rgb = prepared.convert("RGB")
        for xy in ((2, 2), (1917, 2), (2, 1077), (1917, 1077)):
            pixel = rgb.getpixel(xy)
            assert max(pixel) > 30
            assert pixel != (0, 0, 0)


def test_prepare_video_clip_cover_crops_portrait_and_16x9_slots(
    tmp_path: Path,
) -> None:
    from vf_core.ffmpeg import probe_media

    from vf_broll.pipeline import _prepare_video_clip

    ffmpeg = find_ffmpeg()

    def make_clip(path: Path, width: int, height: int, color: str) -> Path:
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={color}:s={width}x{height}:d=1.2:r=30",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                str(path),
            ],
            timeout=120.0,
            stage="broll_cover_test_clip",
        )
        return path

    portrait = make_clip(tmp_path / "portrait.mp4", 1080, 1920, "red")
    landscape_out = tmp_path / "portrait_to_16x9.mkv"
    _prepare_video_clip(
        portrait,
        landscape_out,
        source_in_sec=0.0,
        duration_sec=0.8,
        probe=probe_media(portrait),
        profile=KdenliveProfile(
            width=1920,
            height=1080,
            fps_num=30,
            fps_den=1,
        ),
    )
    out_probe = probe_media(landscape_out)
    assert (out_probe.width, out_probe.height) == (1920, 1080)

    landscape = make_clip(tmp_path / "landscape.mp4", 1280, 720, "green")
    split_out = tmp_path / "landscape_to_split.mkv"
    _prepare_video_clip(
        landscape,
        split_out,
        source_in_sec=0.0,
        duration_sec=0.8,
        probe=probe_media(landscape),
        profile=KdenliveProfile(
            width=1080,
            height=960,
            fps_num=30,
            fps_den=1,
        ),
    )
    split_probe = probe_media(split_out)
    assert (split_probe.width, split_probe.height) == (1080, 960)
