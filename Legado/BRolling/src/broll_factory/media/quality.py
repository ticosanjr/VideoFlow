"""Qualidade visual de frames: luminância, nitidez Laplaciana e dHash."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel


class FrameQuality(BaseModel):
    """Avaliação de um frame para descarte de clipes ruins/duplicados."""

    mean_luma: float
    sharpness: float
    dhash: int
    accepted: bool
    reject_reason: str | None = None


def _dhash_from_gray_image(gray_image: Image.Image, hash_size: int = 8) -> int:
    """Empacota os bits do dHash (MSB-first) a partir de uma imagem em escala de cinza."""
    if int(hash_size) < 1:
        raise ValueError("hash_size deve ser >= 1")
    size = int(hash_size)
    arr = np.array(gray_image.resize((size + 1, size)), dtype=np.float32)
    diff = (arr[:, 1:] > arr[:, :-1]).reshape(-1)
    result = 0
    for bit in diff:
        result = (result << 1) | int(bit)
    return int(result)


def compute_dhash(image_path: Path, hash_size: int = 8) -> int:
    """dHash de ``hash_size*hash_size`` bits por comparação horizontal."""
    if int(hash_size) < 1:
        raise ValueError("hash_size deve ser >= 1")
    with Image.open(Path(image_path)) as image:
        transposed = ImageOps.exif_transpose(image)
        return _dhash_from_gray_image(transposed.convert("L"), int(hash_size))


def hamming_distance(a: int, b: int) -> int:
    """Distância de Hamming entre dois hashes (`popcount` do XOR)."""
    return int(a ^ b).bit_count()


def is_visual_duplicate(
    candidate_hash: int, existing_hashes: Sequence[int], max_hamming: int = 6
) -> bool:
    """True se algum hash existente está a no máximo ``max_hamming`` bits."""
    if int(max_hamming) < 0:
        raise ValueError("max_hamming deve ser >= 0")
    return any(
        hamming_distance(int(candidate_hash), int(existing)) <= int(max_hamming)
        for existing in existing_hashes
    )


def evaluate_frame_quality(
    image_path: Path,
    min_luma: float = 18.0,
    max_luma: float = 240.0,
    min_sharpness: float = 35.0,
) -> FrameQuality:
    """Avalia luminância e nitidez (variância Laplaciana) de um frame."""
    path = Path(image_path)
    if min_luma > max_luma:
        raise ValueError("min_luma deve ser <= max_luma")
    with Image.open(path) as image:
        gray_img = ImageOps.exif_transpose(image).convert("L")
        gray = np.array(gray_img, dtype=np.float32)
        if gray.ndim != 2 or gray.shape[0] < 3 or gray.shape[1] < 3:
            raise ValueError(
                f"imagem menor que 3x3 px não pode ser avaliada: {path} shape={gray.shape}"
            )
        mean_luma = float(gray.mean())
        center = gray[1:-1, 1:-1]
        laplacian = (
            center * -4.0
            + gray[:-2, 1:-1]
            + gray[2:, 1:-1]
            + gray[1:-1, :-2]
            + gray[1:-1, 2:]
        )
        sharpness = float(np.var(laplacian))
        dhash = _dhash_from_gray_image(gray_img)

    reject_reason: str | None = None
    if mean_luma < float(min_luma):
        reject_reason = "too_dark"
    elif mean_luma > float(max_luma):
        reject_reason = "too_bright"
    elif sharpness < float(min_sharpness):
        reject_reason = "too_blurry"
    return FrameQuality(
        mean_luma=mean_luma,
        sharpness=sharpness,
        dhash=int(dhash),
        accepted=reject_reason is None,
        reject_reason=reject_reason,
    )


__all__ = [
    "FrameQuality",
    "compute_dhash",
    "evaluate_frame_quality",
    "hamming_distance",
    "is_visual_duplicate",
]
