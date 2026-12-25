"""Qualidade visual de frames: luminância, nitidez Laplaciana e dHash."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict


class FrameQuality(BaseModel):
    """Avaliação de um frame para descarte de clipes ruins/duplicados."""

    model_config = ConfigDict(allow_inf_nan=False)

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
    arr = np.asarray(gray_image.resize((size + 1, size)), dtype=np.uint8)
    diff = (arr[:, 1:] > arr[:, :-1]).reshape(-1)
    if (size * size) % 8 == 0:
        packed = np.packbits(diff, bitorder="big")
        return int.from_bytes(packed.tobytes(), "big")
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
    min_luma_value = float(min_luma)
    max_luma_value = float(max_luma)
    min_sharpness_value = float(min_sharpness)
    if not (
        math.isfinite(min_luma_value)
        and math.isfinite(max_luma_value)
        and math.isfinite(min_sharpness_value)
    ):
        raise ValueError("limiares de qualidade devem ser finitos")
    if min_luma_value > max_luma_value:
        raise ValueError("min_luma deve ser <= max_luma")
    if min_sharpness_value < 0.0:
        raise ValueError("min_sharpness deve ser >= 0.0")
    with Image.open(path) as image:
        ImageOps.exif_transpose(image, in_place=True)
        gray_img = image if image.mode == "L" else image.convert("L")
        gray = np.asarray(gray_img, dtype=np.uint8)
        if gray.ndim != 2 or gray.shape[0] < 3 or gray.shape[1] < 3:
            raise ValueError(
                f"imagem menor que 3x3 px não pode ser avaliada: {path} shape={gray.shape}"
            )
        mean_luma = float(gray.mean())
        laplacian = np.empty(
            (gray.shape[0] - 2, gray.shape[1] - 2), dtype=np.float32
        )
        np.multiply(gray[1:-1, 1:-1], -4.0, out=laplacian, casting="unsafe")
        np.add(laplacian, gray[:-2, 1:-1], out=laplacian, casting="unsafe")
        np.add(laplacian, gray[2:, 1:-1], out=laplacian, casting="unsafe")
        np.add(laplacian, gray[1:-1, :-2], out=laplacian, casting="unsafe")
        np.add(laplacian, gray[1:-1, 2:], out=laplacian, casting="unsafe")
        laplacian_mean = np.mean(laplacian, dtype=np.float32)
        np.subtract(laplacian, laplacian_mean, out=laplacian)
        np.multiply(laplacian, laplacian, out=laplacian)
        sharpness = float(np.mean(laplacian, dtype=np.float32))
        dhash = _dhash_from_gray_image(gray_img)

    reject_reason: str | None = None
    if mean_luma < min_luma_value:
        reject_reason = "too_dark"
    elif mean_luma > max_luma_value:
        reject_reason = "too_bright"
    elif sharpness < min_sharpness_value:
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
