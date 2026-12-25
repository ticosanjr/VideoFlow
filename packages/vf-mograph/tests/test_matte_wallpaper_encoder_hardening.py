from __future__ import annotations

import base64
import io
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from vf_mograph import subject_matte
from vf_mograph.cards_engine import cards, compat, wallpapers


def _png_bytes(size: tuple[int, int] = (8, 8)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (10, 20, 30)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_normalize_alpha_preserves_float_mask_across_resize() -> None:
    mask = np.full((10, 10), 0.5, dtype=np.float32)
    normalized = subject_matte._normalize_alpha(mask, (20, 20))
    assert normalized.dtype == np.uint8
    assert normalized.shape == (20, 20)
    assert abs(float(normalized.mean()) - 127.0) <= 1.5
    assert int(normalized.min()) > 100
    assert int(normalized.max()) <= 128

    rgba = np.zeros((10, 10, 4), dtype=np.float32)
    rgba[..., 3] = 0.5
    from_rgba = subject_matte._normalize_alpha(rgba, (20, 20))
    assert from_rgba.dtype == np.uint8
    assert from_rgba.shape == (20, 20)
    assert abs(float(from_rgba.mean()) - 127.0) <= 1.5


def test_matte_worker_init_timeout_triggers_before_status_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    killed: list[object] = []

    class _FakeProcess:
        def __init__(self) -> None:
            self.returncode: int | None = None

        def poll(self) -> int | None:
            return self.returncode

        def wait(self, timeout: float | None = None) -> int:
            _ = timeout
            if self.returncode is None:
                self.returncode = 0
            return self.returncode

        def kill(self) -> None:
            self.returncode = -9

    process = _FakeProcess()

    def fake_popen(_command: object, **_kwargs: object) -> _FakeProcess:
        return process

    def fake_kill_tree(target: object) -> None:
        killed.append(target)
        process.returncode = -9

    monkeypatch.setattr(subject_matte.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(
        subject_matte,
        "_kill_process_tree",
        fake_kill_tree,
    )
    with pytest.raises(TimeoutError, match="matte_timeout"):
        subject_matte._segment_frames_via_worker(
            [],
            tmp_path / "rgba",
            feather_px=0.0,
            matte_max_width=640,
            deadline=None,
            progress=None,
            init_timeout_sec=0.15,
            allow_download=False,
        )
    assert killed == [process]


def test_matte_worker_missing_alpha_raises_runtime_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frame_path = tmp_path / "frame000000.png"
    frame_path.write_bytes(_png_bytes())

    class _FakeProcess:
        returncode = 0

        def poll(self) -> int:
            return 0

        def wait(self, timeout: float | None = None) -> int:
            _ = timeout
            return 0

        def kill(self) -> None:
            pass

    process = _FakeProcess()

    def fake_popen(_command: object, **_kwargs: object) -> _FakeProcess:
        return process

    monkeypatch.setattr(subject_matte.subprocess, "Popen", fake_popen)
    with pytest.raises(
        RuntimeError,
        match="matte_worker_missing_alpha:frame000000.png",
    ):
        subject_matte._segment_frames_via_worker(
            [frame_path],
            tmp_path / "rgba",
            feather_px=0.0,
            matte_max_width=640,
            deadline=None,
            progress=None,
            init_timeout_sec=5.0,
            allow_download=False,
        )


def test_wallpapers_rejects_symlink_escape_and_oversized_data_uri(
    tmp_path: Path,
) -> None:
    wallpapers_dir = tmp_path / "wallpapers"
    wallpapers_dir.mkdir()
    outside_png = tmp_path / "outside.png"
    outside_png.write_bytes(_png_bytes())
    evil_link = wallpapers_dir / "evil.png"
    try:
        evil_link.symlink_to(outside_png)
    except OSError as exc:
        pytest.skip(f"symlink unavailable: {exc}")
    config = wallpapers.WallpaperConfig(
        mode="image",
        image_name="evil.png",
    )
    with pytest.raises(ValueError, match="escapa"):
        wallpapers.resolve_wallpaper_for_render(config, wallpapers_dir)
    with pytest.raises(ValueError, match="escapa"):
        wallpapers._load_image_wallpaper(config, wallpapers_dir)
    with pytest.raises(ValueError, match="escapa"):
        wallpapers.delete_wallpaper_image(wallpapers_dir, "evil.png")
    assert outside_png.is_file()
    assert outside_png.read_bytes() == _png_bytes()

    small_png = tmp_path / "small.png"
    small_png.write_bytes(_png_bytes())
    with pytest.raises(ValueError, match="limite"):
        wallpapers.file_to_data_uri(small_png, max_bytes=4)
    data_uri = wallpapers.file_to_data_uri(small_png, max_bytes=100000)
    assert data_uri.startswith("data:image/png;base64,")
    encoded = base64.b64encode(_png_bytes()).decode("ascii")
    big_config = wallpapers.WallpaperConfig(
        mode="image",
        image_data_uri=f"data:image/png;base64,{encoded}",
    )
    with pytest.raises(ValueError, match="limite"):
        wallpapers._load_image_wallpaper(
            big_config,
            None,
            max_bytes=4,
        )


def test_wallpaper_and_card_payloads_reject_nan_and_infinity(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValidationError):
        wallpapers.WallpaperConfig(blur_px=float("nan"))
    with pytest.raises(ValidationError):
        wallpapers.WallpaperConfig(angle_deg=float("inf"))
    with pytest.raises(ValidationError):
        wallpapers.WallpaperConfig(dim_opacity=float("nan"))
    with pytest.raises(ValidationError):
        cards.StatCardPayload(label="x", value=float("nan"))
    with pytest.raises(ValidationError):
        cards.StatCardPayload(label="x", value=float("inf"))
    with pytest.raises(ValidationError):
        cards.ChartBarItem(label="x", value=float("nan"))
    with pytest.raises(ValueError, match="invalid_sample_t"):
        cards.preview_card_png(
            "stat",
            dict(cards.CARD_EXAMPLES["stat"]),
            tmp_path / "preview.png",
            sample_t=float("nan"),
        )


def test_download_image_rejects_non_http_redirect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read_called = {"value": False}

    class _FakeResponse:
        headers = {"Content-Type": "image/png"}

        def __enter__(self) -> _FakeResponse:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

        def geturl(self) -> str:
            return "file:///etc/passwd"

        def read(self, _limit: int = -1) -> bytes:
            read_called["value"] = True
            return b"should-not-be-read"

    def fake_urlopen(_request: object, timeout: float = 10.0) -> _FakeResponse:
        _ = timeout
        return _FakeResponse()

    monkeypatch.setattr(
        compat.urllib.request,
        "urlopen",
        fake_urlopen,
    )
    assert (
        compat.download_image_as_data_uri("https://example.invalid/image.png")
        is None
    )
    assert read_called["value"] is False


def test_encode_png_stream_kills_process_tree_and_cleans_temp_on_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    killed: list[object] = []

    class _FakeStdin:
        def __init__(self) -> None:
            self.closed = False

        def write(self, data: bytes) -> int:
            return len(data)

        def close(self) -> None:
            self.closed = True

    class _FakeProcess:
        def __init__(self) -> None:
            self.stdin = _FakeStdin()
            self.returncode: int | None = None

        def poll(self) -> int | None:
            return self.returncode

        def wait(self, timeout: float | None = None) -> int:
            _ = timeout
            if self.returncode is None:
                self.returncode = 0
            return self.returncode

        def kill(self) -> None:
            self.returncode = -9

    process = _FakeProcess()

    def fake_popen(_command: object, **_kwargs: object) -> _FakeProcess:
        return process

    def fake_kill_tree(target: object) -> None:
        killed.append(target)
        process.returncode = -9

    monkeypatch.setattr(compat, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(compat.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(compat, "kill_process_tree", fake_kill_tree)

    def failing_frames():
        yield b"frame-1"
        raise RuntimeError("boom after first frame")

    with pytest.raises(RuntimeError, match="boom after first frame"):
        compat.encode_png_stream(
            failing_frames(),
            tmp_path / "out.mp4",
            fps=5,
            alpha=False,
        )
    assert killed == [process]
    assert not (tmp_path / "out.mp4").exists()
    assert not list(tmp_path.glob(".*.tmp*"))


def test_encode_png_stream_translates_timeout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    killed: list[object] = []

    class _FakeStdin:
        def write(self, data: bytes) -> int:
            return len(data)

        def close(self) -> None:
            pass

    class _TimeoutProcess:
        def __init__(self) -> None:
            self.stdin = _FakeStdin()
            self.returncode: int | None = None

        def poll(self) -> int | None:
            return self.returncode

        def wait(self, timeout: float | None = None) -> int:
            if self.returncode is None:
                raise subprocess.TimeoutExpired(
                    "ffmpeg",
                    timeout or 600,
                )
            return self.returncode

        def kill(self) -> None:
            self.returncode = -9

    process = _TimeoutProcess()

    def fake_popen(_command: object, **_kwargs: object) -> _TimeoutProcess:
        return process

    def fake_kill_tree(target: object) -> None:
        killed.append(target)
        process.returncode = -9

    monkeypatch.setattr(compat, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(compat.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(compat, "kill_process_tree", fake_kill_tree)
    with pytest.raises(
        compat.MediaProcessingError,
        match="ffmpeg timeout ao codificar stream PNG",
    ):
        compat.encode_png_stream(
            [b"frame-1"],
            tmp_path / "timeout.mp4",
            fps=5,
            alpha=False,
        )
    assert killed == [process]
    assert not list(tmp_path.glob(".*.tmp*"))
