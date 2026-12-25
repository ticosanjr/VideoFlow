from __future__ import annotations

import errno
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from vf_mograph import subject_matte
from vf_mograph.cards_engine import wallpapers


def _reference_linear_gradient(
    width: int,
    height: int,
    color_a: str,
    color_b: str,
    angle_deg: float,
) -> np.ndarray:
    rgb_a = np.array(wallpapers._hex_to_rgb(color_a), dtype=np.float32)
    rgb_b = np.array(wallpapers._hex_to_rgb(color_b), dtype=np.float32)
    xs = np.linspace(0.0, 1.0, width, dtype=np.float32)
    ys = np.linspace(0.0, 1.0, height, dtype=np.float32)
    grid_x, grid_y = np.meshgrid(xs, ys)
    theta = math.radians(float(angle_deg))
    dx = math.sin(theta)
    dy = -math.cos(theta)
    projection = grid_x * dx + grid_y * dy
    span = float(projection.max() - projection.min())
    t = (
        np.zeros_like(projection)
        if span <= 1e-6
        else (projection - projection.min()) / span
    )
    blended = rgb_a[None, None, :] * (1.0 - t[:, :, None]) + rgb_b[
        None, None, :
    ] * t[:, :, None]
    return np.clip(blended, 0.0, 255.0).astype(np.uint8)


def test_linear_gradient_separable_matches_reference_all_angles_and_1x1() -> None:
    for width, height in ((64, 48), (17, 9), (1, 1)):
        for angle in (0.0, 45.0, 90.0, 135.0, 180.0, 270.0, 360.0):
            actual_image = wallpapers._render_linear_gradient(
                width,
                height,
                "#0b1220",
                "#f59e0b",
                angle,
            )
            actual = np.asarray(actual_image)
            expected = _reference_linear_gradient(
                width,
                height,
                "#0b1220",
                "#f59e0b",
                angle,
            )
            assert actual.shape == (height, width, 3)
            assert actual.dtype == np.uint8
            diff = np.abs(
                actual.astype(np.int16) - expected.astype(np.int16)
            )
            assert int(diff.max()) <= 1, (width, height, angle)
            assert float(diff.mean()) < 0.05, (width, height, angle)
    solid = np.asarray(
        wallpapers._render_linear_gradient(
            1,
            1,
            "#0b1220",
            "#f59e0b",
            135.0,
        )
    )
    assert solid.shape == (1, 1, 3)
    assert solid[0, 0].tolist() == list(wallpapers._hex_to_rgb("#0b1220"))


def _reference_compose_rgba(
    rgb: np.ndarray,
    alpha: np.ndarray,
    feather_px: float,
) -> np.ndarray:
    original_shape = (rgb.shape[0], rgb.shape[1])
    if alpha.dtype != np.uint8:
        alpha = alpha.astype(np.uint8)
    if alpha.shape != original_shape:
        alpha = np.asarray(
            Image.fromarray(alpha).resize(
                (original_shape[1], original_shape[0]),
                resample=Image.BILINEAR,
            )
        )
    if feather_px > 0:
        alpha = np.asarray(
            Image.fromarray(alpha).filter(
                ImageFilter.GaussianBlur(radius=float(feather_px))
            )
        )
    return np.dstack([rgb, alpha]).astype(np.uint8)


def test_compose_rgba_preallocated_matches_dstack_exact() -> None:
    rgb = np.zeros((24, 32, 3), dtype=np.uint8)
    rgb[..., 0] = np.arange(24, dtype=np.uint8)[:, None] * 7
    rgb[..., 1] = np.arange(32, dtype=np.uint8)[None, :] * 5
    rgb[..., 2] = 117
    alpha = np.zeros((24, 32), dtype=np.uint8)
    alpha[3:20, 5:27] = 173
    alpha[10:14, 11:20] = 255
    alpha_small = alpha[::2, ::2].copy()
    alpha_float = alpha.astype(np.float32)
    for case_alpha in (alpha, alpha_small, alpha_float):
        for feather_px in (0.0, 1.5):
            actual = subject_matte._compose_rgba(
                rgb,
                case_alpha,
                feather_px,
            )
            expected = _reference_compose_rgba(
                rgb,
                case_alpha,
                feather_px,
            )
            assert actual.dtype == np.uint8
            assert actual.shape == (24, 32, 4)
            assert np.array_equal(actual, expected)
            assert np.array_equal(actual[..., :3], rgb)


def test_stage_worker_frames_falls_back_to_copy_on_oserror(
    tmp_path: Path,
    monkeypatch,
) -> None:
    frame = tmp_path / "frame_source.png"
    frame.write_bytes(b"frame-bytes")
    frames_dir = tmp_path / "worker" / "frames"
    alphas_dir = tmp_path / "worker" / "alphas"
    link_calls: list[tuple[Path, Path]] = []

    def failing_link(source: Path, destination: Path) -> None:
        link_calls.append((source, destination))
        raise OSError(errno.EXDEV, "cross-device link")

    monkeypatch.setattr(subject_matte.os, "link", failing_link)
    subject_matte._stage_worker_frames(
        [frame],
        frames_dir,
        alphas_dir,
    )
    destination = frames_dir / "frame000000.png"
    assert link_calls == [(frame, destination)]
    assert destination.is_file()
    assert destination.read_bytes() == b"frame-bytes"
    assert alphas_dir.is_dir()


def test_stage_worker_frames_uses_hardlink_when_available(
    tmp_path: Path,
    monkeypatch,
) -> None:
    frame = tmp_path / "frame_source.png"
    frame.write_bytes(b"hardlink-bytes")
    frames_dir = tmp_path / "worker" / "frames"
    alphas_dir = tmp_path / "worker" / "alphas"
    linked: list[tuple[Path, Path]] = []
    original_link = subject_matte.os.link

    def recording_link(source: Path, destination: Path) -> None:
        linked.append((source, destination))
        original_link(source, destination)

    monkeypatch.setattr(subject_matte.os, "link", recording_link)
    subject_matte._stage_worker_frames(
        [frame],
        frames_dir,
        alphas_dir,
    )
    destination = frames_dir / "frame000000.png"
    assert linked == [(frame, destination)]
    assert destination.read_bytes() == b"hardlink-bytes"
