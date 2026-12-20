"""Fakes compartilhados dos testes (embedder determinístico e pipeline stub)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from vf_vault.db import AssetRepository
from vf_vault.pipeline.ingest import BatchIngestReport

_CORE_SMOKE_FILES = frozenset(
    {
        "test_vault_enum_and_cooldown.py",
        "test_vault_mograph_dedup_and_plan_export.py",
    }
)
# Legacy regression file depends on the removed local templates directory.
collect_ignore = ["test_elegant_site3d_and_cancel_v9.py"]


def _mark_if_absent(item: pytest.Item, marker: pytest.MarkDecorator) -> None:
    name = marker.name
    if not any(existing.name == name for existing in item.iter_markers()):
        item.add_marker(marker)


def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    _ = config
    tests_dir = Path(__file__).resolve().parent
    for item in items:
        raw_path = getattr(item, "fspath", None)
        if raw_path is None:
            raw_path = getattr(item, "path", "")
        item_path = Path(str(raw_path))
        if item_path.resolve().parent != tests_dir:
            continue
        filename = item_path.name
        if filename in _CORE_SMOKE_FILES:
            _mark_if_absent(item, pytest.mark.core)
            _mark_if_absent(item, pytest.mark.smoke)
            continue
        _mark_if_absent(item, pytest.mark.extended)
        lowered = filename.lower()
        if "ui" in lowered or "webui" in lowered:
            _mark_if_absent(item, pytest.mark.ui)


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
