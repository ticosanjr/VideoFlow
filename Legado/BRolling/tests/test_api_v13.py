"""Testes da Fase 3 v0.13.0: API REST, curadoria, schemas, roteiro e multi-estilo."""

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
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from broll_factory.api.server import create_app
from broll_factory.config import Settings
from broll_factory.db import (
    AssetCreate,
    AssetRecord,
    AssetRepository,
)
from broll_factory.media.ffmpeg import encode_png_stream
from broll_factory.pipeline.ingest import BatchIngestReport
from broll_factory.render.renderer import SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)

MediaType = Literal["video", "image", "sfx", "music"]
Status = Literal["inbox", "approved", "rejected"]


def _settings(tmp_path: Path, *, api_token: str | None = None) -> Settings:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
    )
    settings.ensure_dirs()
    return settings


def _make_app(
    tmp_path: Path,
    *,
    api_token: str | None = None,
    pipeline: object | None = None,
) -> tuple[Settings, AssetRepository, FastAPI, TestClient]:
    settings = _settings(tmp_path, api_token=api_token)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(
        settings,
        repo,
        engine,
        pipeline=cast(Any, pipeline) if pipeline is not None else None,
        embedder=FakeEmbedder(),
    )
    return settings, repo, app, TestClient(app)


def _create_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    media_type: MediaType = "video",
    status: Status = "inbox",
    tags: list[str] | None = None,
    labels: list[str] | None = None,
    title: str = "",
    description: str = "",
    source_url: str | None = None,
    with_files: bool = False,
) -> AssetRecord:
    base = tmp_path / "assets"
    base.mkdir(parents=True, exist_ok=True)
    suffix = ".png" if media_type == "image" else ".mp4"
    path = base / f"{name}{suffix}"
    thumb_path: Path | None = None
    if with_files:
        if media_type == "image":
            Image.new("RGB", (32, 32), (20, 120, 200)).save(
                path, format="PNG"
            )
        else:
            path.write_bytes(f"asset-{name}".encode())
        thumb_path = base / f"{name}-thumb.png"
        Image.new("RGB", (32, 32), (200, 60, 20)).save(
            thumb_path, format="PNG"
        )
    else:
        path.write_bytes(f"asset-{name}".encode())
    payload = f"asset-{name}".encode()
    return repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=hashlib.sha256(payload).hexdigest(),
            thumb_path=thumb_path,
            source_url=source_url,
            source_type="test",
            duration_sec=1.5,
            width=160,
            height=90,
            media_type=media_type,
            status=status,
            title=title or name,
            description=description,
            tags=list(tags or []),
            labels=list(labels or []),
        )
    )


def _create_tiny_video(
    repo: AssetRepository,
    tmp_path: Path,
    name: str = "tiny-video",
    *,
    status: Status = "approved",
    source_url: str | None = "https://example.com/video",
) -> AssetRecord:
    media_dir = repo.db_path.parent / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    video_path = media_dir / f"{name}.mp4"
    buffer = io.BytesIO()
    Image.new("RGB", (160, 90), (30, 120, 210)).save(buffer, format="PNG")
    frame_bytes = buffer.getvalue()
    encode_png_stream(iter([frame_bytes] * 6), video_path, fps=4)
    return repo.create_asset(
        AssetCreate(
            file_path=video_path,
            sha256=hashlib.sha256(video_path.read_bytes()).hexdigest(),
            source_url=source_url,
            source_type="video",
            duration_sec=1.5,
            width=160,
            height=90,
            media_type="video",
            status=status,
            title="Vídeo Base",
        )
    )


def _wait_job(
    client: TestClient, job_id: str, timeout: float = 15.0
) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        body: dict[str, Any] = response.json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            return body
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} não finalizou")


def _log_events(
    app: FastAPI, event: str, **filters: object
) -> list[Any]:
    job_filter = filters.pop("job_id", None)
    job_id = str(job_filter) if job_filter is not None else None
    entries = app.state.log_store.query(
        q=event, job_id=job_id, limit=1000
    )
    matched: list[Any] = []
    for entry in entries:
        if entry.event != event:
            continue
        details = cast(dict[str, object], entry.details)
        if all(details.get(key) == value for key, value in filters.items()):
            matched.append(entry)
    return matched


class _RecordingPipeline:
    """Pipeline fake que grava chamadas e cria um asset real por ingestão."""

    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.calls: list[tuple[str, dict[str, object]]] = []
        self._counter = 0

    def ingest_urls_batch(
        self, urls: Sequence[str], **kwargs: object
    ) -> BatchIngestReport:
        _ = (urls, kwargs)
        return BatchIngestReport()

    def ingest_url(self, url: str, **kwargs: object) -> list[AssetRecord]:
        self.calls.append((url, dict(kwargs)))
        self._counter += 1
        index = self._counter
        media_dir = self.settings.media_dir or (
            self.settings.data_dir / "media"
        )
        media_dir.mkdir(parents=True, exist_ok=True)
        media_path = media_dir / f"job-v13-{index}.mp4"
        payload = f"job-v13-{index}-{url}".encode()
        media_path.write_bytes(payload)
        record = self.repo.create_asset(
            AssetCreate(
                file_path=media_path,
                sha256=hashlib.sha256(payload).hexdigest(),
                source_url=url,
                source_type="website",
                duration_sec=1.0,
                width=320,
                height=180,
                media_type="video",
                status="inbox",
                title=f"job-{index}",
            )
        )
        return [record]


# -- autenticação -------------------------------------------------------------


def test_new_v13_endpoints_require_token(tmp_path: Path) -> None:
    _settings_obj, _repo, _app, client = _make_app(
        tmp_path, api_token="segredo"
    )
    unauthorized = [
        client.post(
            "/api/assets/copy-tags",
            json={"source_asset_id": 1, "target_asset_ids": [2]},
        ),
        client.post("/api/assets/1/extract-images", json={"count": 2}),
        client.get("/api/templates/catalog"),
        client.get("/api/templates/tweet/schema"),
        client.get("/api/cards/stat/schema"),
        client.post(
            "/api/script/suggest-assets", json={"script_content": "cena"}
        ),
        client.post(
            "/api/jobs/ingest",
            json={
                "urls": ["https://example.com/a"],
                "style_variants": ["site_elegant_3d"],
            },
        ),
    ]
    assert all(response.status_code == 401 for response in unauthorized)
    authorized = client.get(
        "/api/cards/stat/schema", headers={"X-API-Key": "segredo"}
    )
    assert authorized.status_code == 200


# -- sublabels ----------------------------------------------------------------


def test_labels_sublabels_and_assets_include_sublabels_filter(
    tmp_path: Path,
) -> None:
    _settings_obj, repo, _app, client = _make_app(tmp_path)
    root = client.post(
        "/api/labels", json={"name": "Canal", "slug": "canal"}
    )
    assert root.status_code == 201, root.text
    assert root.json()["parent_slug"] is None
    assert root.json()["full_path"] == "canal"
    assert root.json()["asset_count"] == 0

    child = client.post(
        "/api/labels",
        json={
            "name": "IA Notícias",
            "slug": "ia-noticias",
            "parent_slug": "canal",
        },
    )
    assert child.status_code == 201, child.text
    assert child.json()["parent_slug"] == "canal"
    assert child.json()["full_path"] == "canal/ia-noticias"

    assert client.post(
        "/api/labels",
        json={"name": "Órfã", "slug": "orfa", "parent_slug": "nao-existe"},
    ).status_code == 400
    assert client.patch(
        "/api/labels/canal", json={"parent_slug": "ia-noticias"}
    ).status_code == 400

    renamed = client.patch(
        "/api/labels/ia-noticias", json={"name": "IA News"}
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["parent_slug"] == "canal"

    listed = client.get("/api/labels")
    assert listed.status_code == 200
    by_slug = {item["slug"]: item for item in listed.json()}
    assert by_slug["ia-noticias"]["parent_slug"] == "canal"
    assert by_slug["ia-noticias"]["full_path"] == "canal/ia-noticias"
    assert "asset_count" in by_slug["canal"]

    root_asset = _create_asset(repo, tmp_path, "root")
    child_asset = _create_asset(repo, tmp_path, "child")
    other_asset = _create_asset(repo, tmp_path, "other")
    assert client.put(
        f"/api/assets/{root_asset.id}/labels", json={"labels": ["canal"]}
    ).status_code == 200
    assert client.put(
        f"/api/assets/{child_asset.id}/labels",
        json={"labels": ["ia-noticias"]},
    ).status_code == 200
    assert client.put(
        f"/api/assets/{other_asset.id}/labels", json={"labels": []}
    ).status_code == 200

    inclusive = client.get("/api/assets", params={"labels": "canal"})
    assert inclusive.status_code == 200
    assert {item["id"] for item in inclusive.json()} == {
        root_asset.id,
        child_asset.id,
    }
    assert int(inclusive.headers["X-Total-Count"]) == 2
    exact = client.get(
        "/api/assets",
        params={"labels": "canal", "include_sublabels": "false"},
    )
    assert exact.status_code == 200
    assert {item["id"] for item in exact.json()} == {root_asset.id}
    assert int(exact.headers["X-Total-Count"]) == 1

    cleared = client.patch(
        "/api/labels/ia-noticias", json={"parent_slug": None}
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["parent_slug"] is None
    assert cleared.json()["full_path"] == "ia-noticias"


# -- curadoria, logs e propagação de tags -------------------------------------


def test_curation_logs_approve_tags_labels_and_reject_delete(
    tmp_path: Path,
) -> None:
    settings, repo, app, client = _make_app(tmp_path)
    repo.create_label("Canal", slug="canal")
    asset = _create_asset(
        repo,
        tmp_path,
        "curadoria",
        status="inbox",
        tags=["tipo:footage"],
        labels=["canal"],
        with_files=True,
    )
    proxy_path = (
        Path(settings.thumb_dir or (settings.data_dir / "thumbs"))
        / f"preview_v2_{asset.id}_{asset.sha256[:12]}.mp4"
    )
    proxy_path.parent.mkdir(parents=True, exist_ok=True)
    proxy_path.write_bytes(b"proxy")

    approved = client.post(f"/api/assets/{asset.id}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    approved_logs = _log_events(app, "asset_approved", asset_id=asset.id)
    assert approved_logs
    approved_log = approved_logs[0]
    assert approved_log.level == "INFO"
    assert approved_log.logger == "curation"
    assert approved_log.details == {
        "asset_id": asset.id,
        "media_type": "video",
        "title": asset.title,
        "tags": ["tipo:footage"],
        "labels": ["canal"],
    }

    tagged = client.put(
        f"/api/assets/{asset.id}/tags", json={"tags": ["ent:openai", "tema:ia"]}
    )
    assert tagged.status_code == 200, tagged.text
    tag_logs = _log_events(app, "asset_tags_updated", asset_id=asset.id)
    assert tag_logs
    assert tag_logs[0].logger == "curation"
    assert set(cast(list[str], tag_logs[0].details["tags"])) == {
        "ent:openai",
        "tema:ia",
    }

    labeled = client.put(
        f"/api/assets/{asset.id}/labels", json={"labels": ["canal"]}
    )
    assert labeled.status_code == 200, labeled.text
    label_logs = _log_events(app, "asset_labels_updated", asset_id=asset.id)
    assert label_logs
    assert label_logs[0].logger == "curation"
    assert label_logs[0].details["labels"] == ["canal"]

    rejected = client.post(f"/api/assets/{asset.id}/reject")
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "rejected"
    assert repo.get_asset(asset.id) is None
    assert not Path(asset.file_path).exists()
    assert asset.thumb_path is not None
    assert not Path(asset.thumb_path).exists()
    assert not proxy_path.exists()
    reject_logs = _log_events(app, "asset_rejected_deleted", asset_id=asset.id)
    assert reject_logs
    assert reject_logs[0].details == {
        "asset_id": asset.id,
        "media_type": "video",
        "title": asset.title,
        "deleted_files": True,
    }

    kept = _create_asset(
        repo, tmp_path, "kept", status="inbox", with_files=True
    )
    soft_rejected = client.post(
        f"/api/assets/{kept.id}/reject?delete_file=false"
    )
    assert soft_rejected.status_code == 200
    assert soft_rejected.json()["status"] == "rejected"
    stored = repo.get_asset(kept.id)
    assert stored is not None and stored.status == "rejected"
    assert Path(kept.file_path).exists()


def test_copy_tags_merge_replace_logs_and_errors(tmp_path: Path) -> None:
    _settings_obj, repo, app, client = _make_app(tmp_path)
    repo.create_label("Canal", slug="canal")
    source = _create_asset(
        repo,
        tmp_path,
        "source",
        tags=["ent:openai", "tema:ia"],
        labels=["canal"],
    )
    target = _create_asset(
        repo,
        tmp_path,
        "target",
        tags=["tema:existente"],
        title="Título Alvo",
        description="Descrição Alvo",
        source_url="https://example.com/alvo",
    )

    merged = client.post(
        "/api/assets/copy-tags",
        json={
            "source_asset_id": source.id,
            "target_asset_ids": [target.id, source.id],
            "mode": "merge",
            "include_labels": False,
        },
    )
    assert merged.status_code == 200, merged.text
    body = merged.json()
    assert body["mode"] == "merge"
    assert len(body["updated"]) == 1
    updated_target = body["updated"][0]
    assert updated_target["id"] == target.id
    assert set(updated_target["tags"]) == {
        "tema:existente",
        "ent:openai",
        "tema:ia",
    }
    assert updated_target["title"] == "Título Alvo"
    assert updated_target["description"] == "Descrição Alvo"
    assert updated_target["source_url"] == "https://example.com/alvo"
    assert updated_target["labels"] == []

    replaced = client.post(
        "/api/assets/copy-tags",
        json={
            "source_asset_id": source.id,
            "target_asset_ids": [target.id],
            "mode": "replace",
            "include_labels": True,
        },
    )
    assert replaced.status_code == 200, replaced.text
    replaced_target = replaced.json()["updated"][0]
    assert set(replaced_target["tags"]) == {"ent:openai", "tema:ia"}
    assert replaced_target["labels"] == ["canal"]
    assert replaced_target["title"] == "Título Alvo"
    assert replaced_target["description"] == "Descrição Alvo"
    assert replaced_target["source_url"] == "https://example.com/alvo"

    copy_logs = _log_events(
        app, "asset_tags_copied", source_asset_id=source.id, mode="replace"
    )
    assert copy_logs
    assert copy_logs[0].details["target_asset_ids"] == [target.id]
    assert copy_logs[0].details["include_labels"] is True

    assert client.post(
        "/api/assets/copy-tags",
        json={"source_asset_id": 99999, "target_asset_ids": [target.id]},
    ).status_code == 404
    assert client.post(
        "/api/assets/copy-tags",
        json={"source_asset_id": source.id, "target_asset_ids": []},
    ).status_code == 400


# -- vídeo -> imagens ----------------------------------------------------------


def test_extract_images_endpoint_from_video_and_errors(tmp_path: Path) -> None:
    _settings_obj, repo, _app, client = _make_app(tmp_path)
    repo.create_label("Frames", slug="frames")
    video = _create_tiny_video(repo, tmp_path)
    image = _create_asset(
        repo, tmp_path, "still", media_type="image", status="approved"
    )

    extracted = client.post(
        f"/api/assets/{video.id}/extract-images",
        json={
            "count": 2,
            "extra_tags": ["tema:teste"],
            "labels": ["frames"],
            "auto_approve": True,
        },
    )
    assert extracted.status_code == 201, extracted.text
    records = extracted.json()
    assert len(records) == 2
    for record in records:
        assert record["media_type"] == "image"
        assert record["parent_asset_id"] == video.id
        assert record["source_url"] == video.source_url
        assert record["status"] == "approved"
        assert "tema:teste" in record["tags"]
        assert record["labels"] == ["frames"]
        assert Path(record["file_path"]).exists()
    original = repo.get_asset(video.id)
    assert original is not None
    assert Path(original.file_path).exists()

    assert client.post(
        f"/api/assets/{image.id}/extract-images", json={"count": 1}
    ).status_code == 400
    assert client.post(
        "/api/assets/99999/extract-images", json={"count": 1}
    ).status_code == 404
    assert client.post(
        f"/api/assets/{video.id}/extract-images", json={"count": 0}
    ).status_code == 400


# -- schemas de templates/cards ------------------------------------------------


def test_templates_catalog_schemas_and_card_schema(tmp_path: Path) -> None:
    _settings_obj, _repo, _app, client = _make_app(tmp_path)
    created = client.post(
        "/api/templates",
        json={
            "name": "Template Schema",
            "slug": "schema-tpl",
            "html_content": (
                "<div>"
                '<span data-slot="preco"></span>'
                "<h1>{{produto}}</h1>"
                "</div>"
            ),
        },
    )
    assert created.status_code == 201, created.text

    catalog = client.get("/api/templates/catalog")
    assert catalog.status_code == 200, catalog.text
    body = catalog.json()
    assert len(body["cards"]) == 13
    card_by_id = {item["id"]: item for item in body["cards"]}
    assert card_by_id["tweet"]["schema"]["category"] == "card"
    assert card_by_id["tweet"]["supports"] == {
        "wallpaper": True,
        "alpha": True,
        "ken_burns": True,
    }
    template_by_slug = {
        item["slug"]: item for item in body["html_templates"]
    }
    assert "schema-tpl" in template_by_slug
    tpl_entry = template_by_slug["schema-tpl"]
    assert tpl_entry["supports"] == {
        "wallpaper": True,
        "alpha": True,
        "ken_burns": True,
    }
    assert tpl_entry["schema"]["category"] == "html_template"
    assert [
        field["name"] for field in tpl_entry["schema"]["fields"]
    ] == ["preco", "produto"]

    template_schema = client.get("/api/templates/schema-tpl/schema")
    assert template_schema.status_code == 200, template_schema.text
    assert template_schema.json()["slug"] == "schema-tpl"
    assert template_schema.json()["lorem_sample"]["preco"] == "Lorem Ipsum"
    builtin_schema = client.get("/api/templates/tweet/schema")
    assert builtin_schema.status_code == 200
    assert builtin_schema.json()["category"] == "html_template"
    assert client.get("/api/templates/nao-existe/schema").status_code == 404

    card_schema = client.get("/api/cards/stat/schema")
    assert card_schema.status_code == 200, card_schema.text
    stat_body = card_schema.json()
    assert stat_body["id"] == "stat"
    assert stat_body["category"] == "card"
    field_names = {field["name"] for field in stat_body["fields"]}
    assert {"label", "value", "delta_direction"} <= field_names
    assert client.get("/api/cards/invalido/schema").status_code == 404


# -- roteiro & sugestões -------------------------------------------------------


def test_script_suggest_assets_endpoint_separates_classes(tmp_path: Path) -> None:
    _settings_obj, repo, _app, client = _make_app(tmp_path)
    video = _create_asset(
        repo,
        tmp_path,
        "script-video",
        media_type="video",
        status="approved",
        title="gato fofo pulando",
    )
    image = _create_asset(
        repo,
        tmp_path,
        "script-image",
        media_type="image",
        status="approved",
        title="gato fofo dormindo",
    )
    sfx = _create_asset(
        repo,
        tmp_path,
        "script-sfx",
        media_type="sfx",
        status="approved",
        title="gato fofo miado",
    )
    music = _create_asset(
        repo,
        tmp_path,
        "script-music",
        media_type="music",
        status="approved",
        title="gato fofo calmo",
    )

    response = client.post(
        "/api/script/suggest-assets",
        json={
            "script_content": "gato fofo\nalguma outra cena",
            "max_per_class": 2,
            "min_score": 0.15,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_cues"] == 2
    first = body["cues"][0]
    assert first["cue_index"] == 1
    assert first["query"] == "gato fofo"
    assert [item["asset_id"] for item in first["videos"]] == [video.id]
    assert [item["asset_id"] for item in first["images"]] == [image.id]
    assert [item["asset_id"] for item in first["sfx"]] == [sfx.id]
    assert [item["asset_id"] for item in first["music"]] == [music.id]
    assert client.post(
        "/api/script/suggest-assets", json={"script_content": "   "}
    ).status_code == 400


# -- jobs: multi-estilo e estilo aleatório ------------------------------------


def test_jobs_ingest_style_variants_and_randomize_styles(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    fake = _RecordingPipeline(settings, repo)
    app = create_app(
        settings,
        repo,
        engine,
        pipeline=cast(Any, fake),
        embedder=FakeEmbedder(),
    )
    client = TestClient(app)
    url = "https://example.com/artigo"
    submitted = client.post(
        "/api/jobs/ingest",
        json={
            "urls": [url],
            "style_variants": [
                "site_elegant_3d",
                "site_distant_wallpaper",
            ],
        },
    )
    assert submitted.status_code == 202, submitted.text
    initial = submitted.json()
    assert initial["total"] == 2
    finished = _wait_job(client, str(initial["job_id"]))
    assert finished["status"] == "completed", finished
    assert finished["total"] == 2
    assert finished["completed"] == 2
    assert len(finished["created_ids"]) == 2
    assert len(set(finished["created_ids"])) == 2
    assert len(fake.calls) == 2
    configs = [
        cast(SiteRenderConfig, call_kwargs["site_config"])
        for _called_url, call_kwargs in fake.calls
    ]
    assert all(isinstance(config, SiteRenderConfig) for config in configs)
    assert configs[0] != configs[1]
    assert configs[0].window_distance == "close"
    assert configs[1].window_distance == "far"
    assert configs[1].wallpaper is not None
    assert configs[1].wallpaper.preset == "studio_dark"
    created_logs = _log_events(app, "job_item_created", job_id=initial["job_id"])
    assert {
        cast(str, entry.details["style_variant"]) for entry in created_logs
    } == {"site_elegant_3d", "site_distant_wallpaper"}

    invalid = client.post(
        "/api/jobs/ingest",
        json={
            "urls": [url],
            "style_variants": ["receita-inexistente"],
        },
    )
    assert invalid.status_code == 400

    fake.calls.clear()
    random_urls = [
        "https://example.com/aleatorio-a",
        "https://example.com/aleatorio-b",
    ]
    submitted_random = client.post(
        "/api/jobs/ingest",
        json={
            "urls": random_urls,
            "randomize_styles": True,
        },
    )
    assert submitted_random.status_code == 202, submitted_random.text
    finished_random = _wait_job(
        client, str(submitted_random.json()["job_id"])
    )
    assert finished_random["status"] == "completed", finished_random
    assert finished_random["total"] == 2
    assert len(fake.calls) == 2
    random_configs = [
        cast(SiteRenderConfig, call_kwargs["site_config"])
        for _called_url, call_kwargs in fake.calls
    ]
    assert random_configs[0] != random_configs[1]
    for config in random_configs:
        assert config.camera_preset in {
            "gentle_orbit",
            "cinematic_push",
            "drift_left",
            "drift_right",
            "showcase_reveal",
        }
        assert config.window_distance in ("close", "medium")
        assert 1.04 <= config.zoom_end <= 1.10
        assert config.wallpaper is not None
        assert config.wallpaper.mode == "preset"
    client.close()
