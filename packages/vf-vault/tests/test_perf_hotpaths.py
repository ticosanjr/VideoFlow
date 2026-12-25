"""Testes da Fase 6: equivalência numérica/exata dos hot paths otimizados."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageOps

import vf_vault.media.quality as quality_module
from vf_vault.media.audio import _autocorrelate_onset
from vf_vault.media.quality import evaluate_frame_quality
from vf_vault.pipeline.ingest import IngestPipeline


def test_autocorrelate_onset_fft_matches_direct_correlate() -> None:
    rng = np.random.default_rng(42)
    for n in (1, 2, 7, 100, 2250):
        centered = rng.standard_normal(n).astype(np.float64)
        if n > 1:
            centered -= float(centered.mean())
        expected = np.correlate(centered, centered, mode="full")[n - 1 :]
        actual = _autocorrelate_onset(centered)
        assert actual.shape == expected.shape
        assert np.allclose(actual, expected, atol=1e-10, rtol=0.0)


def _reference_dhash(gray_image: Image.Image, hash_size: int) -> int:
    size = int(hash_size)
    arr = np.array(gray_image.resize((size + 1, size)), dtype=np.float32)
    diff = (arr[:, 1:] > arr[:, :-1]).reshape(-1)
    result = 0
    for bit in diff:
        result = (result << 1) | int(bit)
    return int(result)


def _reference_quality(path: Path) -> tuple[float, float, int]:
    with Image.open(path) as image:
        gray_img = ImageOps.exif_transpose(image).convert("L")
        gray = np.array(gray_img, dtype=np.float32)
        mean_luma = float(np.asarray(gray_img, dtype=np.uint8).mean())
        center = gray[1:-1, 1:-1]
        laplacian = (
            center * -4.0
            + gray[:-2, 1:-1]
            + gray[2:, 1:-1]
            + gray[1:-1, :-2]
            + gray[1:-1, 2:]
        )
        sharpness = float(np.var(laplacian))
        dhash = _reference_dhash(gray_img, 8)
    return mean_luma, sharpness, dhash


def test_quality_packbits_and_inplace_laplacian_match_reference(
    tmp_path: Path,
) -> None:
    yy, xx = np.mgrid[0:48, 0:64]
    patterns = [
        ((((xx // 4) + (yy // 4)) % 2) * 255).astype(np.uint8),
        (xx * 4 + yy * 2).astype(np.uint8),
        np.where(xx < 32, 10, 240).astype(np.uint8),
        np.random.default_rng(7).integers(0, 256, (48, 64), dtype=np.uint8),
    ]
    for index, array in enumerate(patterns):
        image = Image.fromarray(array, mode="L")
        for hash_size in (8, 5):
            assert quality_module._dhash_from_gray_image(
                image, hash_size
            ) == _reference_dhash(image, hash_size)
        path = tmp_path / f"pattern_{index}.png"
        image.save(path)
        quality = evaluate_frame_quality(path)
        ref_mean, ref_sharpness, ref_dhash = _reference_quality(path)
        assert quality.mean_luma == pytest.approx(ref_mean, abs=1e-4)
        assert quality.sharpness == pytest.approx(ref_sharpness, abs=1e-4)
        assert quality.dhash == ref_dhash


def _scalar_find_visual_duplicate(
    pipeline: IngestPipeline,
    candidate: np.ndarray,
    max_duplicate_sim: float = 0.95,
) -> int | None:
    vector = np.asarray(candidate, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    if norm > 0:
        vector = (vector / norm).astype(np.float32)
    best_id: int | None = None
    best_sim = -2.0
    for status in ("inbox", "approved"):
        for row in pipeline.repo.load_embeddings(status=status, media_type="video"):
            if row.model_id != pipeline.embedder.model_id:
                continue
            existing = np.frombuffer(row.vector, dtype=np.float32)
            if existing.size != vector.size or int(row.dim) != int(existing.size):
                continue
            existing_norm = float(np.linalg.norm(existing))
            if existing_norm > 0:
                existing = (existing / existing_norm).astype(np.float32)
            sim = float(np.dot(vector, existing))
            if sim >= float(max_duplicate_sim) and sim > best_sim:
                best_sim = sim
                best_id = int(row.asset_id)
    return best_id


def test_find_visual_duplicate_vectorized_matches_scalar_edge_cases() -> None:
    dim = 4
    candidate = np.array([0.3, 0.4, 0.5, 0.6], dtype=np.float32)
    duplicate_bytes = candidate.tobytes()
    rows_by_status: dict[str, list[SimpleNamespace]] = {
        "inbox": [
            SimpleNamespace(
                asset_id=10,
                model_id="other-model",
                dim=dim,
                vector=duplicate_bytes,
            ),
            SimpleNamespace(
                asset_id=11,
                model_id="fake-model",
                dim=3,
                vector=np.array([1.0, 2.0, 3.0], dtype=np.float32).tobytes(),
            ),
            SimpleNamespace(
                asset_id=12,
                model_id="fake-model",
                dim=dim,
                vector=np.zeros(dim, dtype=np.float32).tobytes(),
            ),
            SimpleNamespace(
                asset_id=13,
                model_id="fake-model",
                dim=dim,
                vector=duplicate_bytes,
            ),
            SimpleNamespace(
                asset_id=14,
                model_id="fake-model",
                dim=dim,
                vector=duplicate_bytes,
            ),
        ],
        "approved": [
            SimpleNamespace(
                asset_id=20,
                model_id="fake-model",
                dim=dim,
                vector=duplicate_bytes,
            ),
            SimpleNamespace(
                asset_id=21,
                model_id="fake-model",
                dim=dim,
                vector=np.array([1.0, 2.0, 3.0], dtype=np.float32).tobytes(),
            ),
            SimpleNamespace(
                asset_id=22,
                model_id="fake-model",
                dim=dim,
                vector=np.array(
                    [-0.3, -0.4, -0.5, -0.6], dtype=np.float32
                ).tobytes(),
            ),
            SimpleNamespace(
                asset_id=23,
                model_id="fake-model",
                dim=dim,
                vector=np.array([0.0, 0.0, 0.0, 1.0], dtype=np.float32).tobytes(),
            ),
        ],
    }

    class _FakeRepo:
        def load_embeddings(
            self,
            status: str = "approved",
            tags: Any = None,
            media_type: Any = None,
        ) -> list[SimpleNamespace]:
            _ = tags, media_type
            return rows_by_status.get(status, [])

    class _FakeEmbedder:
        model_id = "fake-model"

    pipeline = object.__new__(IngestPipeline)
    pipeline.repo = _FakeRepo()
    pipeline.embedder = _FakeEmbedder()

    expected = _scalar_find_visual_duplicate(pipeline, candidate)
    assert expected == 13
    assert pipeline._find_visual_duplicate(candidate) == expected
    assert pipeline._find_visual_duplicate(np.zeros(dim, np.float32)) is None
    assert pipeline._find_visual_duplicate(np.ones(5, np.float32)) is None
    assert pipeline._find_visual_duplicate(candidate) == (
        _scalar_find_visual_duplicate(pipeline, candidate)
    )
    assert (
        pipeline._find_visual_duplicate(
            candidate, max_duplicate_sim=0.999999
        )
        == 13
    )
    rng = np.random.default_rng(7)
    for _ in range(10):
        query = rng.standard_normal(dim).astype(np.float32)
        assert pipeline._find_visual_duplicate(query) == (
            _scalar_find_visual_duplicate(pipeline, query)
        )
