"""Testes da Fase 3 v0.10: card_presets SQLite + API /api/cards/*."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path
from typing import cast

import pytest
from conftest import FakeEmbedder
from fastapi.testclient import TestClient

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import AssetRepository
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.render.cards import CARD_EXAMPLES
from broll_factory.render.styles_config import CardStyleConfig
from broll_factory.search.embedder import SemanticSearchEngine


class _FakePipeline:
    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.batch_calls: list[dict[str, object]] = []
        self.url_calls: list[dict[str, object]] = []

    def ingest_urls_batch(self, urls: list[str], **kwargs: object) -> BatchIngestReport:
        self.batch_calls.append({"urls": urls, **kwargs})
        return BatchIngestReport()

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        self.url_calls.append({"url": url, **kwargs})
        return []


def _make_client(
    tmp_path: Path,
    *,
    api_token: str | None = None,
) -> tuple[Settings, AssetRepository, _FakePipeline, TestClient]:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
    )
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake = _FakePipeline(settings, repo)
    app = create_app(settings, repo, engine, cast(IngestPipeline, fake))
    return settings, repo, fake, TestClient(app)


def _wait_job(client: TestClient, job_id: str) -> dict[str, object]:
    deadline = time.time() + 15.0
    while time.time() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        body: dict[str, object] = response.json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            return body
        time.sleep(0.03)
    raise AssertionError(f"job {job_id} não atingiu estado final")


# -- SQLite card_presets ----------------------------------------------------


def test_card_presets_crud(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "presets.db")
    style = CardStyleConfig(accent_color="#FF0000", theme="neon")

    saved = repo.save_card_preset("meu-estilo", style)
    assert saved.name == "meu-estilo"
    assert saved.builtin is False
    assert saved.style.accent_color == "#ff0000"
    assert saved.updated_at is not None

    listed = repo.list_card_presets()
    assert [record.name for record in listed] == ["meu-estilo"]

    updated = repo.save_card_preset(
        "meu-estilo", CardStyleConfig(accent_color="#00ff00")
    )
    assert updated.style.accent_color == "#00ff00"
    assert [r.name for r in repo.list_card_presets()] == ["meu-estilo"]

    with pytest.raises(ValueError):
        repo.save_card_preset("tech_dark", style)
    with pytest.raises(ValueError):
        repo.save_card_preset("Nome Inválido", style)

    assert repo.delete_card_preset("meu-estilo") is True
    assert repo.delete_card_preset("meu-estilo") is False
    assert repo.list_card_presets() == []


# -- API /api/cards/* --------------------------------------------------------


def test_cards_catalog_endpoint(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    response = client.get("/api/cards/catalog")
    assert response.status_code == 200
    body = response.json()
    kinds = [card["kind"] for card in body["cards"]]
    assert len(kinds) == 13
    assert "stat" in kinds and "social_comment" in kinds
    assert "tech_dark" in body["style_presets"]
    assert "cinematic_warm" in body["look_effects"]
    assert "fade_in_out" in body["transition_effects"]


def test_cards_presets_endpoints(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)

    created = client.post(
        "/api/cards/presets",
        json={
            "name": "meu-estilo-e2e",
            "style": {"accent_color": "#FF8800", "theme": "neon"},
        },
    )
    assert created.status_code == 201
    assert created.json()["name"] == "meu-estilo-e2e"
    assert created.json()["builtin"] is False

    listed = client.get("/api/cards/presets")
    assert listed.status_code == 200
    names = {record["name"] for record in listed.json()}
    assert "tech_dark" in names and "meu-estilo-e2e" in names
    builtin = next(r for r in listed.json() if r["name"] == "tech_dark")
    assert builtin["builtin"] is True

    builtin_post = client.post(
        "/api/cards/presets",
        json={"name": "tech_dark", "style": {"accent_color": "#ff0000"}},
    )
    assert builtin_post.status_code == 400

    deleted = client.delete("/api/cards/presets/meu-estilo-e2e")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "name": "meu-estilo-e2e"}

    assert client.delete(
        "/api/cards/presets/meu-estilo-e2e"
    ).status_code == 404
    assert client.delete(
        "/api/cards/presets/tech_dark"
    ).status_code == 400


def test_cards_preview_stat_and_chart(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    for kind in ("stat", "chart"):
        response = client.post(
            "/api/cards/preview",
            json={"kind": kind, "payload": dict(CARD_EXAMPLES[kind])},
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"] == "image/png"
        assert response.content.startswith(b"\x89PNG")

    chart_vertical = client.post(
        "/api/cards/preview",
        json={
            "kind": "chart",
            "payload": {**CARD_EXAMPLES["chart"], "chart_orientation": "vertical"},
        },
    )
    assert chart_vertical.status_code == 200

    invalid = client.post(
        "/api/cards/preview",
        json={"kind": "invalido", "payload": {}},
    )
    assert invalid.status_code in (400, 422)


def test_cards_generate_code_auto_approve(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    response = client.post(
        "/api/cards/generate",
        json={
            "kind": "code",
            "payload": dict(CARD_EXAMPLES["code"]),
            "extra_tags": ["tema:demo"],
            "duration_sec": 0.5,
            "fps": 24,
            "auto_approve": True,
        },
    )
    assert response.status_code == 201, response.text
    record = response.json()
    assert "tipo:code" in record["tags"]
    assert "tema:demo" in record["tags"]
    assert record["status"] == "approved"

    invalid_tag = client.post(
        "/api/cards/generate",
        json={
            "kind": "code",
            "payload": dict(CARD_EXAMPLES["code"]),
            "extra_tags": ["tag-sem-prefixo"],
        },
    )
    assert invalid_tag.status_code == 400

    invalid_duration = client.post(
        "/api/cards/generate",
        json={
            "kind": "code",
            "payload": dict(CARD_EXAMPLES["code"]),
            "duration_sec": 0,
        },
    )
    assert invalid_duration.status_code == 400


def _tiny_mp4_bytes(tmp_path: Path) -> bytes:
    ffmpeg = shutil.which("ffmpeg")
    assert ffmpeg is not None
    source = tmp_path / "upload-src.mp4"
    result = subprocess.run(
        [
            ffmpeg,
            "-hide_banner",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=0.5:size=320x180:rate=24",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return source.read_bytes()


def test_upload_media_with_look_and_transition(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(tmp_path)
    payload = _tiny_mp4_bytes(tmp_path)
    response = client.post(
        "/api/upload/media",
        files={"file": ("clip.mp4", payload, "video/mp4")},
        data={
            "look_effect": "cinematic_warm",
            "transition_effect": "fade_in_out",
        },
    )
    assert response.status_code == 201, response.text
    assert Path(response.json()["file_path"]).is_file()


def test_ingest_endpoints_forward_effects(tmp_path: Path) -> None:
    _settings, _repo, fake, client = _make_client(tmp_path)
    response = client.post(
        "/api/ingest",
        json={
            "urls": ["https://example.com/clipe.mp4"],
            "look_effect": "cinematic_warm",
            "transition_effect": "fade_in",
        },
    )
    assert response.status_code == 200
    assert fake.batch_calls[0]["look_effect"] == "cinematic_warm"
    assert fake.batch_calls[0]["transition_effect"] == "fade_in"

    job_response = client.post(
        "/api/jobs/ingest",
        json={
            "urls": ["https://example.com/clipe.mp4"],
            "look_effect": "noir_bw",
            "transition_effect": "fade_out",
        },
    )
    assert job_response.status_code == 202
    finished = _wait_job(client, str(job_response.json()["job_id"]))
    assert finished["status"] == "completed"
    assert fake.url_calls
    assert fake.url_calls[-1]["look_effect"] == "noir_bw"
    assert fake.url_calls[-1]["transition_effect"] == "fade_out"


def test_cards_endpoints_require_token(tmp_path: Path) -> None:
    _settings, _repo, _fake, client = _make_client(
        tmp_path, api_token="secret-token"
    )
    assert client.get("/api/cards/catalog").status_code == 401
    assert client.get("/api/cards/presets").status_code == 401
    allowed = client.get(
        "/api/cards/catalog", headers={"X-API-Key": "secret-token"}
    )
    assert allowed.status_code == 200
