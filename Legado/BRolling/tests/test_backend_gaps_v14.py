"""Testes da Fase 1 v0.14.0: backend de lacunas e logs verbosos."""

from __future__ import annotations

import hashlib
import io
import shutil
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal, cast

import pytest
from conftest import FakeEmbedder
from fastapi.testclient import TestClient
from PIL import Image

import broll_factory.api.server as server_module
from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
    HtmlTemplateRecord,
    MediaType,
)
from broll_factory.pipeline.ingest import IngestPipeline
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

Status = Literal["inbox", "approved", "rejected"]


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data", video_encoder="libx264")
    settings.ensure_dirs()
    return settings


def _make_app(
    tmp_path: Path,
) -> tuple[Settings, AssetRepository, Any, TestClient]:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        pipeline=IngestPipeline(settings, repo, FakeEmbedder()),
        embedder=FakeEmbedder(),
    )
    return settings, repo, app, TestClient(app)


def _png_bytes(
    size: tuple[int, int] = (160, 90),
    color: tuple[int, int, int] = (40, 110, 190),
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format="PNG")
    return buffer.getvalue()


def _create_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    media_type: MediaType = "video",
    tags: Sequence[str] = (),
    labels: Sequence[str] = (),
    status: Status = "approved",
    title: str = "",
    description: str = "",
    source_url: str | None = None,
    with_files: bool = False,
) -> AssetRecord:
    base = tmp_path / "assets"
    base.mkdir(parents=True, exist_ok=True)
    suffix = ".png" if media_type == "image" else ".mp4"
    media_path = base / f"{name}{suffix}"
    thumb_path: Path | None = None
    if with_files:
        if media_type == "image":
            media_path.write_bytes(_png_bytes((160, 90), (40, 110, 190)))
        else:
            media_path.write_bytes(f"media-{name}".encode())
        thumb_path = base / f"{name}-thumb.png"
        thumb_path.write_bytes(_png_bytes((32, 32), (200, 60, 20)))
    else:
        media_path.write_bytes(f"media-{name}".encode())
    payload = f"asset-{name}-{media_type}".encode()
    return repo.create_asset(
        AssetCreate(
            file_path=media_path,
            sha256=hashlib.sha256(payload).hexdigest(),
            thumb_path=thumb_path,
            source_url=source_url,
            source_type="test",
            duration_sec=1.5 if media_type in ("video", "sfx", "music") else 0.0,
            width=160,
            height=90,
            media_type=media_type,
            status=status,
            title=title or name,
            description=description,
            tags=list(tags),
            labels=list(labels),
        )
    )


def _events(app: Any, event: str) -> list[Any]:
    entries = app.state.log_store.query(q=event, limit=1000)
    return [entry for entry in entries if getattr(entry, "event", "") == event]


def test_list_related_tags_isolation_cooccurrence_and_validation(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    _create_asset(
        repo,
        tmp_path,
        "v1",
        tags=["tema:ia", "ent:openai", "fmt:mp4"],
        status="inbox",
    )
    _create_asset(repo, tmp_path, "v2", tags=["tema:ia", "ent:sam-altman"])
    _create_asset(repo, tmp_path, "v3", tags=["tema:games", "ent:openai"])
    _create_asset(repo, tmp_path, "v4", tags=["tema:whoosh"])
    _create_asset(repo, tmp_path, "v5", tags=["tema:ia"])
    _create_asset(
        repo, tmp_path, "s1", media_type="sfx", tags=["sfx:whoosh", "mood:tense"]
    )
    _create_asset(repo, tmp_path, "s2", media_type="sfx", tags=["sfx:whoosh"])
    _create_asset(
        repo,
        tmp_path,
        "i1",
        media_type="image",
        tags=["tema:ia", "ent:openai"],
    )

    related_video = repo.list_related_tags(
        "video", current_tags=["tema:ia"], limit=24
    )
    assert related_video[0] == {
        "tag": "ent:openai",
        "count": 2,
        "related_score": 1,
        "prefix": "ent",
        "media_type": "video",
    }
    assert [item["tag"] for item in related_video] == [
        "ent:openai",
        "ent:sam-altman",
        "fmt:mp4",
        "tema:games",
        "tema:whoosh",
    ]
    assert all(item["tag"] != "tema:ia" for item in related_video)
    assert all(item["media_type"] == "video" for item in related_video)
    assert repo.list_related_tags("video", ["tema:ia"], limit=2) == related_video[:2]
    assert repo.list_related_tags("video", limit=0) == []

    related_sfx = repo.list_related_tags(
        "sfx", current_tags=["sfx:whoosh"], limit=24
    )
    assert related_sfx == [
        {
            "tag": "mood:tense",
            "count": 1,
            "related_score": 1,
            "prefix": "mood",
            "media_type": "sfx",
        }
    ]
    sfx_frequent = repo.list_related_tags("sfx", limit=24)
    assert [item["tag"] for item in sfx_frequent] == ["sfx:whoosh", "mood:tense"]
    assert all(item["related_score"] == 0 for item in sfx_frequent)

    with pytest.raises(ValueError):
        repo.list_related_tags(cast(MediaType, "invalido"))
    with pytest.raises(ValueError):
        repo.list_related_tags("video", limit=-1)
    with pytest.raises(ValueError):
        repo.list_related_tags("video", current_tags=["tag sem prefixo"])


def test_related_tags_endpoint_isolated_by_media_type(tmp_path: Path) -> None:
    _settings_obj, repo, _app, client = _make_app(tmp_path)
    _create_asset(
        repo,
        tmp_path,
        "vid",
        tags=["tema:whoosh", "sfx:whoosh", "mood:video"],
    )
    _create_asset(
        repo,
        tmp_path,
        "sfx",
        media_type="sfx",
        tags=["sfx:whoosh", "mood:sfx"],
    )
    response = client.get(
        "/api/tags/related",
        params={"media_type": "sfx", "tags": "sfx:whoosh", "limit": 24},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body == [
        {
            "tag": "mood:sfx",
            "count": 1,
            "related_score": 1,
            "prefix": "mood",
            "media_type": "sfx",
        }
    ]
    assert (
        client.get("/api/tags/related", params={"media_type": "video"}).status_code
        == 200
    )
    assert (
        client.get("/api/tags/related", params={"media_type": "invalido"}).status_code
        == 400
    )
    assert client.get("/api/tags/related").status_code == 400
    assert (
        client.get(
            "/api/tags/related",
            params={"media_type": "video", "limit": -1},
        ).status_code
        == 422
    )


def test_template_thumbnail_cache_invalidation_and_verbose_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, _repo, app, client = _make_app(tmp_path)
    calls: list[dict[str, object]] = []

    def fake_preview(
        template_record: HtmlTemplateRecord,
        output_png: Path,
        **kwargs: object,
    ) -> Path:
        calls.append(
            {
                "slug": template_record.slug,
                "kwargs": dict(kwargs),
                "output": str(output_png),
            }
        )
        Path(output_png).parent.mkdir(parents=True, exist_ok=True)
        Path(output_png).write_bytes(
            _png_bytes((64, 36), (20, 120 + len(calls), 200))
        )
        return Path(output_png)

    monkeypatch.setattr(
        server_module, "preview_managed_template_lorem", fake_preview
    )
    created = client.post(
        "/api/templates",
        json={
            "name": "Template Thumb v14",
            "slug": "thumb-v14",
            "html_content": '<div><h1>{{titulo}}</h1></div>',
            "sample_data": {"titulo": "Olá"},
            "tags": ["tipo:template"],
        },
    )
    assert created.status_code == 201, created.text
    created_body = created.json()
    thumb_dir = Path(
        settings.thumb_dir or (settings.data_dir / "thumbs")
    )
    assert [p.name for p in thumb_dir.glob("tpl_thumb-v14_*.png")] == []

    first = client.get("/api/templates/thumb-v14/thumb")
    assert first.status_code == 200, first.text
    assert first.headers["content-type"].startswith("image/png")
    assert first.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert len(calls) == 1
    assert calls[0]["slug"] == "thumb-v14"
    preview_kwargs = cast(dict[str, object], calls[0]["kwargs"])
    assert preview_kwargs["sample_t"] == 0.5
    assert "wallpapers_dir" in preview_kwargs
    cached_files = sorted(thumb_dir.glob("tpl_thumb-v14_*.png"))
    assert len(cached_files) == 1

    second = client.get("/api/templates/thumb-v14/thumb")
    assert second.status_code == 200
    assert len(calls) == 1

    created_logs = _events(app, "template_created")
    assert created_logs
    created_details = cast(dict[str, object], created_logs[-1].details)
    assert created_details["slug"] == "thumb-v14"
    assert created_details["status_before"] is None
    assert created_details["status_after"] == "created"
    assert created_details["deleted_files"] is False

    time.sleep(0.01)
    updated = client.put(
        "/api/templates/thumb-v14",
        json={
            "html_content": "<div><h1>{{titulo}} novo</h1></div>",
            "tags": ["tipo:template", "tema:novo"],
        },
    )
    assert updated.status_code == 200, updated.text
    assert list(thumb_dir.glob("tpl_thumb-v14_*.png")) == []
    update_logs = _events(app, "template_updated")
    assert update_logs
    update_details = cast(dict[str, object], update_logs[-1].details)
    assert update_details["slug"] == "thumb-v14"
    assert update_details["added_tags"] == ["tema:novo"]
    assert update_details["removed_tags"] == []
    assert update_details["deleted_files"] is True
    assert update_details["deleted_file_paths"]

    third = client.get("/api/templates/thumb-v14/thumb")
    assert third.status_code == 200
    assert len(calls) == 2
    assert len(list(thumb_dir.glob("tpl_thumb-v14_*.png"))) == 1

    missing = client.get("/api/templates/inexistente/thumb")
    assert missing.status_code == 404

    deleted = client.delete("/api/templates/thumb-v14")
    assert deleted.status_code == 200, deleted.text
    assert list(thumb_dir.glob("tpl_thumb-v14_*.png")) == []
    assert not Path(str(created_body["file_path"])).exists()
    delete_logs = _events(app, "template_deleted")
    assert delete_logs
    delete_details = cast(dict[str, object], delete_logs[-1].details)
    assert delete_details["slug"] == "thumb-v14"
    assert delete_details["deleted_files"] is True
    assert len(cast(list[str], delete_details["deleted_file_paths"])) >= 2


def test_patch_and_delete_asset_emit_verbose_curation_logs(
    tmp_path: Path,
) -> None:
    _settings_obj, repo, app, client = _make_app(tmp_path)
    record = _create_asset(
        repo,
        tmp_path,
        "mutavel",
        title="Antes",
        tags=["tema:base"],
        with_files=True,
    )
    patched = client.patch(
        f"/api/assets/{record.id}",
        json={"title": "Depois", "description": "Nova descrição"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["title"] == "Depois"
    patch_logs = _events(app, "asset_metadata_updated")
    assert patch_logs
    assert patch_logs[-1].logger == "curation"
    patch_details = cast(dict[str, object], patch_logs[-1].details)
    assert patch_details["asset_id"] == record.id
    assert patch_details["media_type"] == "video"
    assert patch_details["title"] == "Depois"
    assert patch_details["status_before"] == "approved"
    assert patch_details["status_after"] == "approved"
    assert patch_details["added_tags"] == []
    assert patch_details["removed_tags"] == []
    assert patch_details["deleted_files"] is False
    assert patch_details["changed_fields"] == ["description", "title"]

    html_file = Path(record.file_path)
    assert html_file.exists()
    deleted = client.delete(f"/api/assets/{record.id}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["files_removed"] is True
    assert not html_file.exists()
    delete_logs = _events(app, "asset_deleted")
    assert delete_logs
    assert delete_logs[-1].logger == "curation"
    delete_details = cast(dict[str, object], delete_logs[-1].details)
    assert delete_details["asset_id"] == record.id
    assert delete_details["media_type"] == "video"
    assert delete_details["title"] == "Depois"
    assert delete_details["status_before"] == "approved"
    assert delete_details["status_after"] == "deleted"
    assert delete_details["added_tags"] == []
    assert delete_details["removed_tags"] == []
    assert delete_details["deleted_files"] is True
    assert delete_details["deleted_file_paths"]


def test_generate_broll_from_image_3d_orbit_alpha_preserves_original(
    tmp_path: Path,
) -> None:
    settings, repo, _app, client = _make_app(tmp_path)
    image_asset = _create_asset(
        repo,
        tmp_path,
        "imagem-3d",
        media_type="image",
        title="Imagem Base 3D",
        source_url="https://example.com/imagem-original",
        tags=["tema:base"],
        with_files=True,
    )
    original_path = Path(image_asset.file_path)
    original_bytes = original_path.read_bytes()

    response = client.post(
        f"/api/assets/{image_asset.id}/generate-broll",
        json={
            "animation_mode": "3d_orbit",
            "duration_sec": 0.6,
            "alpha": True,
            "extra_tags": ["tema:3d"],
            "auto_approve": True,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["media_type"] == "video"
    assert body["parent_asset_id"] == image_asset.id
    assert body["source_url"] == "https://example.com/imagem-original"
    assert body["status"] == "approved"
    assert body["has_alpha"] is True
    assert body["title"] == "Imagem Base 3D"
    created_path = Path(str(body["file_path"]))
    assert created_path.exists()
    assert created_path.suffix.casefold() == (
        f".{settings.default_alpha_format.casefold()}"
    )
    tags = cast(list[str], body["tags"])
    assert "tipo:site3d" in tags
    assert "uso:alpha" in tags
    assert "tema:3d" in tags

    preserved = repo.get_asset(image_asset.id)
    assert preserved is not None
    assert preserved.media_type == "image"
    assert original_path.exists()
    assert original_path.read_bytes() == original_bytes

    invalid = client.post(
        f"/api/assets/{image_asset.id}/generate-broll",
        json={"animation_mode": "modo-invalido", "duration_sec": 0.5},
    )
    assert invalid.status_code == 422

    pipeline = IngestPipeline(settings, repo, FakeEmbedder())
    with pytest.raises(ValueError):
        pipeline.generate_broll_from_image(
            int(image_asset.id),
            animation_mode=cast(Any, "invalido"),
        )


def test_generate_card_variants_and_logs(
    tmp_path: Path,
) -> None:
    _settings_obj, repo, app, client = _make_app(tmp_path)
    repo.create_label("Canal V14", slug="canal-v14")
    response = client.post(
        "/api/cards/generate-variants",
        json={
            "kind": "stat",
            "payload": {
                "label": "Usuários ativos",
                "value": 1234,
                "delta_direction": "up",
            },
            "count": 3,
            "randomize": True,
            "duration_sec": 0.5,
            "fps": 30,
            "extra_tags": ["tema:variante"],
            "labels": ["canal-v14"],
            "auto_approve": False,
        },
    )
    assert response.status_code == 201, response.text
    records = cast(list[dict[str, object]], response.json())
    assert len(records) == 3
    ids = [int(str(item["id"])) for item in records]
    paths = [str(item["file_path"]) for item in records]
    assert len(set(ids)) == 3
    assert len(set(paths)) == 3
    for item in records:
        assert item["media_type"] == "video"
        assert item["status"] == "inbox"
        assert item["labels"] == ["canal-v14"]
        tags = cast(list[str], item["tags"])
        assert "tema:variante" in tags
        assert Path(str(item["file_path"])).exists()

    summary_logs = _events(app, "card_variants_generated")
    assert summary_logs
    assert summary_logs[-1].logger == "cards"
    details = cast(dict[str, object], summary_logs[-1].details)
    assert details["kind"] == "stat"
    assert details["count"] == 3
    assert details["asset_ids"] == ids
    assert details["media_type"] == "video"
    assert details["status_before"] is None
    assert details["status_after"] == "inbox"
    assert details["added_tags"]
    assert details["removed_tags"] == []
    assert details["deleted_files"] is False
    assert len(_events(app, "card_variant_generated")) == 3

    for invalid_body in (
        {
            "kind": "stat",
            "payload": {"label": "X", "value": 1},
            "count": 0,
        },
        {
            "kind": "stat",
            "payload": {"label": "X", "value": 1},
            "count": 7,
        },
        {
            "kind": "stat",
            "payload": {"label": "X", "value": 1},
            "count": 2,
            "style_presets": ["preset-inexistente"],
        },
        {
            "kind": "kind-inexistente",
            "payload": {"label": "X", "value": 1},
            "count": 1,
        },
        {
            "kind": "stat",
            "payload": {"label": "X", "value": 1},
            "count": 1,
            "fps": 29,
        },
    ):
        bad = client.post("/api/cards/generate-variants", json=invalid_body)
        assert bad.status_code == 400, (invalid_body, bad.status_code, bad.text)

    single = client.post(
        "/api/cards/generate",
        json={
            "kind": "quote",
            "payload": {
                "quote": "Plano v0.14",
                "author": "Equipe",
            },
            "duration_sec": 0.5,
            "fps": 30,
            "auto_approve": True,
        },
    )
    assert single.status_code == 201, single.text
    card_logs = _events(app, "card_generated")
    assert card_logs
    assert card_logs[-1].logger == "cards"
    card_details = cast(dict[str, object], card_logs[-1].details)
    assert card_details["asset_id"] == single.json()["id"]
    assert card_details["status_before"] is None
    assert card_details["status_after"] == "approved"
    assert card_details["deleted_files"] is False
