"""Fakes compartilhados dos testes (embedder determinístico e pipeline stub)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image

from broll_factory.db import AssetRepository
from broll_factory.pipeline.ingest import BatchIngestReport


class FakeEmbedder:
    """Embedder determinístico: imagens viram RGB médio; textos usam keywords."""

    model_id = "fake-model-v1"
    _KEYWORDS = (
        (0, ("red", "pop")),
        (1, ("green", "whoosh")),
        (2, ("blue", "click", "impact")),
        (3, ("riser",)),
        (4, ("glitch",)),
        (5, ("typing",)),
        (6, ("notification",)),
    )

    def embed_image(self, image_path: Path) -> np.ndarray:
        with Image.open(Path(image_path)) as image:
            pixel = image.convert("RGB").resize((1, 1)).getpixel((0, 0))
        assert isinstance(pixel, tuple)
        vector = np.zeros(8, dtype=np.float32)
        vector[0] = float(pixel[0]) / 255.0
        vector[1] = float(pixel[1]) / 255.0
        vector[2] = float(pixel[2]) / 255.0
        norm = float(np.linalg.norm(vector))
        return vector / norm if norm > 0 else vector

    def embed_text(self, text: str) -> np.ndarray:
        vector = np.zeros(8, dtype=np.float32)
        lowered = text.lower()
        for index, keywords in self._KEYWORDS:
            if any(keyword in lowered for keyword in keywords):
                vector[index] = 1.0
        if not np.any(vector):
            vector[0] = 1.0
        norm = float(np.linalg.norm(vector))
        return (vector / norm).astype(np.float32) if norm > 0 else vector


class FakePipeline:
    """Stub de ingestão: URLs http retornam o primeiro asset do repo (se houver)."""

    def __init__(self, repo: AssetRepository | None = None) -> None:
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.calls: list[dict[str, object]] = []

    def ingest_urls_batch(
        self,
        urls: Sequence[str],
        extra_tags: Sequence[str] = (),
        alpha: bool = False,
        **kwargs: object,
    ) -> BatchIngestReport:
        _ = kwargs
        self.calls.append(
            {
                "urls": list(urls),
                "extra_tags": list(extra_tags),
                "alpha": bool(alpha),
            }
        )
        report = BatchIngestReport()
        for url in urls:
            if url.startswith("http"):
                if self.repo is not None:
                    existing = self.repo.list_assets(limit=1)
                    if existing:
                        report.created.append(existing[0])
            else:
                report.errors.append((str(url), "ValueError", "url inválida"))
        return report
