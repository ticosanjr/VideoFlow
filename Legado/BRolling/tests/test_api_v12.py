"""Testes da Fase 4 v0.12.0: API REST de imagens, Labels, Tags, Templates e Receitas."""

from __future__ import annotations

import hashlib
import io
import shutil
import time
from collections.abc import Mapping, Sequence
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
    AssetRepository,
    HtmlTemplateRecord,
)
from broll_factory.media.ffmpeg import encode_png_stream
from broll_factory.pipeline.ingest import BatchIngestReport, IngestPipeline
from broll_factory.render.renderer import RenderOptions, SiteRenderConfig
from broll_factory.search.embedder import SemanticSearchEngine

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg/ffprobe ausentes no PATH",
)


# -- helpers -------------------------------------------------------------------------


def _settings(tmp_path: Path, *, api_token: str | None = None) -> Settings:
    settings = Settings(
        data_dir=tmp_path / "data",
        video_encoder="libx264",
        api_token=api_token,
    )
    settings.ensure_dirs()
    return settings


def _make_client(
    tmp_path: Path, *, api_token: str | None = None
) -> tuple[Settings, AssetRepository, TestClient]:
    settings = _settings(tmp_path, api_token=api_token)
    repo = AssetRepository(settings)
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    app = create_app(settings, repo, engine, embedder=FakeEmbedder())
    return settings, repo, TestClient(app)


def _png_bytes(
    size: tuple[int, int] = (160, 90),
    color: tuple[int, int, int] = (20, 180, 90),
    *,
    fmt: str = "PNG",
) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt)
    return buffer.getvalue()


def _create_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    media_type: Literal["video", "image", "sfx", "music"] = "video",
    status: Literal["inbox", "approved", "rejected"] = "approved",
    tags: list[str] | None = None,
) -> int:
    path = tmp_path / "assets" / f"{name}.bin"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(f"asset-{name}".encode())
    record = repo.create_asset(
        AssetCreate(
            file_path=path,
            sha256=hashlib.sha256(name.encode("utf-8")).hexdigest(),
            source_type="test",
            duration_sec=1.0,
            width=100,
            height=100,
            media_type=media_type,
            status=status,
            title=name,
            tags=list(tags or []),
        )
    )
    return int(record.id)


def _wait_job(client: TestClient, job_id: str, timeout: float = 15.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200
        body: dict[str, Any] = response.json()
        if body["status"] in {"completed", "failed", "cancelled"}:
            return body
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} não finalizou")


class _RecordingPipeline:
    def __init__(self, settings: Settings, repo: AssetRepository) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = FakeEmbedder()
        self.calls: list[tuple[str, dict[str, object]]] = []

    def ingest_urls_batch(
        self, urls: Sequence[str], **kwargs: object
    ) -> BatchIngestReport:
        _ = (urls, kwargs)
        return BatchIngestReport()

    def ingest_url(self, url: str, **kwargs: object) -> list[object]:
        self.calls.append((url, dict(kwargs)))
        return []


# -- auth ----------------------------------------------------------------------------


def test_new_v12_endpoints_require_token(tmp_path: Path) -> None:
    _settings_obj, _repo, client = _make_client(tmp_path, api_token="segredo")
    png = _png_bytes()
    unauthorized = [
        client.get("/api/labels"),
        client.post("/api/labels", json={"name": "Canal"}),
        client.patch("/api/labels/canal", json={"color": "#ff0000"}),
        client.delete("/api/labels/canal"),
        client.put("/api/assets/1/labels", json={"labels": []}),
        client.post("/api/assets/batch-labels", json={"asset_ids": [1]}),
        client.get("/api/tags"),
        client.post(
            "/api/tags/rename",
            json={"old_tag": "tema:a", "new_tag": "tema:b"},
        ),
        client.delete("/api/tags", params={"tag": "tema:a"}),
        client.post(
            "/api/upload/image",
            files={"file": ("foto.png", png, "image/png")},
        ),
        client.post("/api/assets/1/generate-broll", json={}),
        client.get("/api/templates"),
        client.post(
            "/api/templates",
            json={"name": "T", "html_content": "<div>x</div>"},
        ),
        client.put("/api/templates/t", json={"name": "T2"}),
        client.delete("/api/templates/t"),
        client.post("/api/templates/t/preview"),
        client.post("/api/templates/t/render"),
        client.get("/api/recipes"),
        client.post("/api/recipes", json={"slug": "r", "name": "R"}),
        client.delete("/api/recipes/r"),
        client.post(
            "/api/ingest/preview-urls",
            json={"urls": ["https://example.com/artigo"]},
        ),
    ]
    assert all(response.status_code == 401 for response in unauthorized)
    authorized = client.get("/api/labels", headers={"X-API-Key": "segredo"})
    assert authorized.status_code == 200


# -- Labels --------------------------------------------------------------------------


def test_labels_crud_asset_labels_and_filter(tmp_path: Path) -> None:
    _settings_obj, repo, client = _make_client(tmp_path)
    created = client.post(
        "/api/labels",
        json={
            "name": "Canal A",
            "color": "#FF8800",
            "description": "canal principal",
        },
    )
    assert created.status_code == 201, created.text
    label = created.json()
    assert label["slug"] == "canal-a"
    assert label["color"] == "#ff8800"
    assert label["asset_count"] == 0

    second = client.post(
        "/api/labels", json={"name": "Canal B", "slug": "canal-b"}
    )
    assert second.status_code == 201
    assert client.post(
        "/api/labels", json={"name": "Canal A", "slug": "canal-a"}
    ).status_code == 400
    assert client.post(
        "/api/labels", json={"name": "Ruim", "color": "vermelho"}
    ).status_code == 400

    listed = client.get("/api/labels")
    assert listed.status_code == 200
    assert [item["slug"] for item in listed.json()] == ["canal-a", "canal-b"]

    patched = client.patch(
        "/api/labels/canal-a",
        json={"name": "Canal A2", "color": "#00ff00"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Canal A2"
    assert patched.json()["color"] == "#00ff00"
    assert client.patch(
        "/api/labels/nao-existe", json={"name": "X"}
    ).status_code == 404
    assert client.patch(
        "/api/labels/canal-a", json={"color": "invalida"}
    ).status_code == 400

    video_id = _create_asset(
        repo, tmp_path, "video-label", tags=["tipo:footage"]
    )
    image_id = _create_asset(
        repo, tmp_path, "image-label", media_type="image", tags=["tipo:image"]
    )
    linked = client.put(
        f"/api/assets/{video_id}/labels", json={"labels": ["canal-a"]}
    )
    assert linked.status_code == 200, linked.text
    assert linked.json()["labels"] == ["canal-a"]
    assert client.put(
        f"/api/assets/{video_id}/labels", json={"labels": ["nao-existe"]}
    ).status_code == 400
    assert client.put(
        "/api/assets/9999/labels", json={"labels": ["canal-a"]}
    ).status_code == 404

    batch = client.post(
        "/api/assets/batch-labels",
        json={
            "asset_ids": [video_id, image_id, 9999],
            "add_labels": ["canal-a", "canal-b"],
            "remove_labels": ["canal-b"],
        },
    )
    assert batch.status_code == 200, batch.text
    batch_body = batch.json()
    assert batch_body["updated"] == [video_id, image_id]
    assert batch_body["missing"] == [9999]
    assert client.post(
        "/api/assets/batch-labels",
        json={"asset_ids": [], "add_labels": ["canal-a"]},
    ).status_code == 400
    assert client.post(
        "/api/assets/batch-labels",
        json={"asset_ids": [video_id], "add_labels": ["nao-existe"]},
    ).status_code == 400

    by_comma = client.get("/api/assets", params={"labels": "canal-a"})
    assert by_comma.status_code == 200, by_comma.text
    assert {item["id"] for item in by_comma.json()} == {video_id, image_id}
    assert int(by_comma.headers["X-Total-Count"]) == 2

    by_repeated = client.get(
        "/api/assets",
        params=[("labels", "canal-a"), ("labels", "canal-a")],
    )
    assert by_repeated.status_code == 200
    assert {item["id"] for item in by_repeated.json()} == {video_id, image_id}

    only_images = client.get(
        "/api/assets", params={"labels": "canal-a", "media_type": "image"}
    )
    assert only_images.status_code == 200
    assert [item["id"] for item in only_images.json()] == [image_id]

    empty_media_type = client.get("/api/assets", params={"media_type": ""})
    assert empty_media_type.status_code == 200
    assert {item["id"] for item in empty_media_type.json()} == {
        video_id,
        image_id,
    }

    deleted = client.delete("/api/labels/canal-a")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "slug": "canal-a"}
    assert client.delete("/api/labels/canal-a").status_code == 404


# -- Tags separadas por media_type ---------------------------------------------------


def test_tags_separated_rename_delete_and_coerced_asset_tags(tmp_path: Path) -> None:
    _settings_obj, repo, client = _make_client(tmp_path)
    video_id = _create_asset(
        repo, tmp_path, "tag-video", tags=["tema:ia", "tipo:footage"]
    )
    image_id = _create_asset(
        repo,
        tmp_path,
        "tag-image",
        media_type="image",
        tags=["tema:ia", "tipo:image"],
    )
    sfx_id = _create_asset(
        repo, tmp_path, "tag-sfx", media_type="sfx", tags=["tema:ia"]
    )

    video_tags = client.get("/api/tags", params={"media_type": "video"})
    assert video_tags.status_code == 200, video_tags.text
    video_rows = video_tags.json()
    assert {row["tag"] for row in video_rows} == {"tema:ia", "tipo:footage"}
    assert all(row["media_type"] == "video" for row in video_rows)
    assert all(isinstance(row["count"], int) for row in video_rows)

    all_tags = client.get("/api/tags")
    assert all_tags.status_code == 200
    assert {row["media_type"] for row in all_tags.json()} >= {
        "video",
        "image",
        "sfx",
    }
    assert client.get(
        "/api/tags", params={"media_type": "invalido"}
    ).status_code == 400

    renamed = client.post(
        "/api/tags/rename",
        json={
            "old_tag": "tema:ia",
            "new_tag": "tema:ai",
            "media_type": "video",
        },
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json() == {"updated": 1}
    video_after = repo.get_asset(video_id)
    image_after = repo.get_asset(image_id)
    sfx_after = repo.get_asset(sfx_id)
    assert video_after is not None and "tema:ai" in video_after.tags
    assert image_after is not None and "tema:ia" in image_after.tags
    assert sfx_after is not None and "tema:ia" in sfx_after.tags
    assert client.post(
        "/api/tags/rename",
        json={"old_tag": "tema:ia", "new_tag": "tema:x", "media_type": "x"},
    ).status_code in (400, 422)

    free_tags = client.put(
        f"/api/assets/{image_id}/tags",
        json={"tags": ["OpenAI Skydive", "tema:ia"]},
    )
    assert free_tags.status_code == 200, free_tags.text
    assert "tema:openai-skydive" in free_tags.json()["tags"]
    assert "tema:ia" in free_tags.json()["tags"]
    assert client.put(
        "/api/assets/9999/tags", json={"tags": ["tema:x"]}
    ).status_code == 404

    batch = client.post(
        "/api/assets/batch-tags",
        json={
            "asset_ids": [video_id, image_id, 9999],
            "add_tags": ["Tag Livre"],
            "remove_tags": ["tema:ia"],
        },
    )
    assert batch.status_code == 200, batch.text
    assert batch.json()["updated"] == [video_id, image_id]
    assert batch.json()["missing"] == [9999]
    image_after_batch = repo.get_asset(image_id)
    assert image_after_batch is not None
    assert "tema:tag-livre" in image_after_batch.tags
    assert "tema:ia" not in image_after_batch.tags

    extra = client.post(
        "/api/assets/batch-tags",
        json={
            "asset_ids": [image_id, sfx_id],
            "add_tags": ["tema:remover"],
        },
    )
    assert extra.status_code == 200
    removed = client.delete(
        "/api/tags", params={"tag": "tema:remover", "media_type": "image"}
    )
    assert removed.status_code == 200
    assert removed.json() == {"removed": 1}
    image_after_delete = repo.get_asset(image_id)
    sfx_after_delete = repo.get_asset(sfx_id)
    assert image_after_delete is not None
    assert "tema:remover" not in image_after_delete.tags
    assert sfx_after_delete is not None and "tema:remover" in sfx_after_delete.tags
    assert client.delete(
        "/api/tags", params={"tag": "tema:nao-existe"}
    ).json() == {"removed": 0}


# -- Imagens e B-roll ----------------------------------------------------------------


def test_upload_image_mime_and_generate_broll_preserves_original(
    tmp_path: Path,
) -> None:
    settings, repo, client = _make_client(tmp_path)
    label = client.post(
        "/api/labels", json={"name": "Fotos", "slug": "canal-fotos"}
    )
    assert label.status_code == 201

    uploaded_formats = {
        "foto.png": ("PNG", "image/png"),
        "foto.jpg": ("JPEG", "image/jpeg"),
        "foto.webp": ("WEBP", "image/webp"),
    }
    uploaded_ids: list[int] = []
    for filename, (fmt, expected_mime) in uploaded_formats.items():
        data = _png_bytes((1280, 720), fmt=fmt)
        response = client.post(
            "/api/upload/image",
            files={"file": (filename, data, expected_mime)},
            data={
                "tags": "tema:teste",
                "labels": "canal-fotos",
                "source_url": f"https://example.com/{filename}",
                "auto_approve": "true",
            },
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert len(body) == 1
        record = body[0]
        uploaded_ids.append(int(record["id"]))
        assert record["media_type"] == "image"
        assert record["status"] == "approved"
        assert record["source_url"] == f"https://example.com/{filename}"
        assert record["labels"] == ["canal-fotos"]
        assert "tema:teste" in record["tags"]
        assert "tipo:image" in record["tags"]
        file_path = Path(record["file_path"])
        assert file_path.exists()
        assert settings.images_dir is not None
        assert file_path.is_relative_to(settings.images_dir)
        assert file_path.read_bytes() == data
        media = client.get(f"/media/{record['id']}")
        assert media.status_code == 200
        assert media.headers["content-type"].startswith(expected_mime)
        assert media.content == data
        thumb = client.get(f"/thumbs/{record['id']}")
        assert thumb.status_code == 200
        assert thumb.headers["content-type"].startswith("image/png")

    image_id = uploaded_ids[0]
    original_record = repo.get_asset(image_id)
    assert original_record is not None
    original_path = Path(original_record.file_path)
    original_bytes = original_path.read_bytes()

    generated = client.post(
        f"/api/assets/{image_id}/generate-broll",
        json={
            "motion": "zoom_out",
            "duration_sec": 0.3,
            "look_effect": "none",
            "transition_effect": "none",
            "extra_tags": ["tema:broll"],
            "auto_approve": True,
        },
    )
    assert generated.status_code == 201, generated.text
    child = generated.json()
    assert child["id"] != image_id
    assert child["media_type"] == "video"
    assert child["parent_asset_id"] == image_id
    assert child["source_url"] == "https://example.com/foto.png"
    assert child["status"] == "approved"
    assert Path(child["file_path"]).exists()
    assert "tipo:kenburns" in child["tags"]
    assert "uso:fullscreen" in child["tags"]
    assert "tema:broll" in child["tags"]
    assert "tipo:footage" in child["tags"]

    preserved = repo.get_asset(image_id)
    assert preserved is not None
    assert preserved.media_type == "image"
    assert Path(preserved.file_path).exists()
    assert Path(preserved.file_path).read_bytes() == original_bytes

    video_id = _create_asset(repo, tmp_path, "video-nao-imagem")
    assert client.post(
        f"/api/assets/{video_id}/generate-broll", json={}
    ).status_code == 400
    assert client.post(
        "/api/assets/9999/generate-broll", json={}
    ).status_code == 404
    assert client.post(
        f"/api/assets/{image_id}/generate-broll",
        json={"extra_tags": ["tag-invalida"]},
    ).status_code == 400

    from_file = client.post(
        "/api/upload/image",
        files={
            "file": (
                "foto2.png",
                _png_bytes((1280, 720), (200, 40, 40)),
                "image/png",
            )
        },
        data={
            "tags": "tema:gerar",
            "labels": "canal-fotos",
            "source_url": "https://example.com/foto2.png",
            "generate_broll": "true",
            "auto_approve": "true",
        },
    )
    assert from_file.status_code == 201, from_file.text
    pair = from_file.json()
    assert len(pair) == 2
    assert pair[0]["media_type"] == "image"
    assert pair[1]["media_type"] == "video"
    assert pair[1]["parent_asset_id"] == pair[0]["id"]
    assert pair[1]["source_url"] == "https://example.com/foto2.png"
    assert Path(pair[0]["file_path"]).exists()

    assert client.post(
        "/api/upload/image",
        files={"file": ("arquivo.txt", b"nao e imagem", "text/plain")},
    ).status_code == 400
    assert client.post(
        "/api/upload/image",
        files={"file": ("falso.png", b"nao sou png", "image/png")},
    ).status_code == 400


# -- Templates HTML ------------------------------------------------------------------


def test_templates_crud_preview_render_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, _repo, client = _make_client(tmp_path)
    label = client.post(
        "/api/labels", json={"name": "Templates", "slug": "canal-templates"}
    )
    assert label.status_code == 201

    listed = client.get("/api/templates")
    assert listed.status_code == 200
    listed_slugs = {item["slug"] for item in listed.json()}
    assert {"news_brief", "site_3d"} <= listed_slugs

    raw_html = (
        "<div style='padding:32px;background:#123456;color:#fff;"
        "font-size:48px'><h1 data-slot='title'></h1><p>{{text}}</p></div>"
    )
    created = client.post(
        "/api/templates",
        json={
            "name": "Template Cru",
            "slug": "template-cru",
            "description": "desc",
            "html_content": raw_html,
            "sample_data": {},
            "default_duration_sec": 3.0,
            "tags": ["tema:tpl"],
            "labels": ["canal-templates"],
        },
    )
    assert created.status_code == 201, created.text
    template = created.json()
    assert template["slug"] == "template-cru"
    assert template["tags"] == ["tema:tpl"]
    assert template["labels"] == ["canal-templates"]
    template_path = Path(template["file_path"])
    assert template_path.exists()
    assert settings.templates_dir is not None
    assert template_path.is_relative_to(settings.templates_dir)
    assert template_path.read_text(encoding="utf-8") == raw_html

    with_created = client.get("/api/templates").json()
    assert any(item["slug"] == "template-cru" for item in with_created)
    assert client.post(
        "/api/templates",
        json={"name": "Vazio", "html_content": "   "},
    ).status_code == 400
    assert client.post(
        "/api/templates",
        json={
            "name": "Duplicado",
            "slug": "template-cru",
            "html_content": "<div>x</div>",
        },
    ).status_code == 400

    updated_html = raw_html.replace("padding:32px", "padding:40px")
    updated = client.put(
        "/api/templates/template-cru",
        json={
            "name": "Template Cru 2",
            "description": "nova",
            "html_content": updated_html,
            "sample_data": {},
            "default_duration_sec": 4.0,
            "tags": ["tema:tpl2"],
            "labels": ["canal-templates"],
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Template Cru 2"
    assert updated.json()["default_duration_sec"] == 4.0
    assert template_path.read_text(encoding="utf-8") == updated_html
    assert client.put(
        "/api/templates/nao-existe", json={"name": "X"}
    ).status_code == 404
    assert client.put(
        "/api/templates/news_brief", json={"name": "X"}
    ).status_code == 400

    preview = client.post(
        "/api/templates/template-cru/preview",
        json={"aspect_preset": "landscape_16_9", "sample_t": 0.5},
    )
    assert preview.status_code == 200, preview.text
    assert preview.headers["content-type"] == "image/png"
    assert preview.content.startswith(b"\x89PNG")
    with Image.open(io.BytesIO(preview.content)) as image:
        assert image.size == (1920, 1080)
    tmp_dir = settings.tmp_dir or (settings.data_dir / "tmp")
    assert list(tmp_dir.glob("template-preview-*.png")) == []

    render_calls: list[dict[str, object]] = []

    def fake_render_managed_template(
        template_record: HtmlTemplateRecord,
        output_video: Path,
        *,
        payload: Mapping[str, object] | None = None,
        style: object = None,
        options: RenderOptions | None = None,
        aspect_preset: str = "landscape_16_9",
        wallpapers_dir: Path | None = None,
        cancel_event: object = None,
    ) -> object:
        render_calls.append(
            {
                "slug": template_record.slug,
                "payload": dict(payload) if payload is not None else None,
                "style": style,
                "options": options,
                "aspect_preset": aspect_preset,
                "wallpapers_dir": wallpapers_dir,
                "cancel_event": cancel_event,
            }
        )
        opts = options or RenderOptions()
        alpha = bool(opts.alpha)
        frame = Image.new(
            "RGBA" if alpha else "RGB",
            (160, 90),
            (30, 120, 200, 170) if alpha else (30, 120, 200),
        )
        buffer = io.BytesIO()
        frame.save(buffer, format="PNG")
        png = buffer.getvalue()
        encode_png_stream(
            iter([png, png]),
            Path(output_video),
            fps=int(opts.fps),
            alpha=alpha,
            alpha_format=opts.alpha_format,
            encoder=opts.encoder,
        )
        return None

    monkeypatch.setattr(
        server_module,
        "render_managed_template",
        fake_render_managed_template,
    )
    rendered = client.post(
        "/api/templates/template-cru/render",
        json={
            "payload": {"title": "Gerado"},
            "style": {},
            "duration_sec": 0.3,
            "fps": 24,
            "aspect_preset": "landscape_16_9",
            "source_url": "https://origem.example.com/template",
            "extra_tags": ["tema:render"],
            "labels": ["canal-templates"],
            "auto_approve": True,
        },
    )
    assert rendered.status_code == 201, rendered.text
    asset = rendered.json()
    assert asset["media_type"] == "video"
    assert asset["source_url"] == "https://origem.example.com/template"
    assert asset["status"] == "approved"
    assert "tema:render" in asset["tags"]
    assert "tema:tpl2" in asset["tags"]
    assert "uso:fullscreen" in asset["tags"]
    assert "tipo:template" in asset["tags"]
    assert asset["labels"] == ["canal-templates"]
    assert len(render_calls) == 1
    first_call = render_calls[0]
    assert first_call["slug"] == "template-cru"
    assert first_call["payload"] == {"title": "Gerado"}
    first_options = cast(RenderOptions, first_call["options"])
    assert first_options.alpha is False

    transparent = client.post(
        "/api/templates/template-cru/render",
        json={
            "payload": {"title": "Alpha"},
            "style": {"wallpaper": {"mode": "transparent"}},
            "duration_sec": 0.3,
            "fps": 24,
            "auto_approve": True,
        },
    )
    assert transparent.status_code == 201, transparent.text
    transparent_asset = transparent.json()
    assert transparent_asset["has_alpha"] is True
    assert "uso:alpha" in transparent_asset["tags"]
    assert Path(transparent_asset["file_path"]).suffix == ".mov"
    second_options = cast(RenderOptions, render_calls[1]["options"])
    assert second_options.alpha is True

    assert client.post(
        "/api/templates/template-cru/render",
        json={"duration_sec": 0},
    ).status_code == 400
    assert client.post(
        "/api/templates/template-cru/render",
        json={"fps": 13},
    ).status_code == 400
    assert client.post(
        "/api/templates/template-cru/render",
        json={"extra_tags": ["tag-invalida"]},
    ).status_code == 400
    assert client.post(
        "/api/templates/nao-existe/render", json={}
    ).status_code == 404
    assert client.post(
        "/api/templates/nao-existe/preview", json={}
    ).status_code == 404

    deleted = client.delete("/api/templates/template-cru")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "slug": "template-cru"}
    assert not template_path.exists()
    assert client.delete("/api/templates/template-cru").status_code == 404
    assert client.delete("/api/templates/news_brief").status_code == 400


# -- Receitas, preview de URLs e jobs ------------------------------------------------


def test_recipes_crud_preview_urls_and_job_validation(tmp_path: Path) -> None:
    _settings_obj, _repo, client = _make_client(tmp_path)
    listed = client.get("/api/recipes")
    assert listed.status_code == 200
    recipes = listed.json()
    assert len(recipes) >= 11
    slugs = {item["slug"] for item in recipes}
    assert {"site_elegant_3d", "site_news_card"} <= slugs
    assert all("config" in item and "name" in item for item in recipes)

    created = client.post(
        "/api/recipes",
        json={
            "slug": "minha-receita",
            "name": "Minha Receita",
            "description": "custom",
            "target_kind": "website",
            "config": {"window_distance": "far"},
        },
    )
    assert created.status_code == 201, created.text
    assert created.json()["slug"] == "minha-receita"
    assert created.json()["config"] == {"window_distance": "far"}
    after_create = client.get("/api/recipes").json()
    assert {item["slug"] for item in after_create} >= {
        "site_elegant_3d",
        "minha-receita",
    }
    assert client.post(
        "/api/recipes",
        json={"slug": "site_elegant_3d", "name": "Colide"},
    ).status_code == 400
    assert client.post(
        "/api/recipes", json={"slug": "", "name": "Vazia"}
    ).status_code == 400

    preview = client.post(
        "/api/ingest/preview-urls",
        json={
            "urls": [
                "https://example.com/artigo",
                "https://www.youtube.com/watch?v=abc",
            ]
        },
    )
    assert preview.status_code == 200, preview.text
    plan = preview.json()
    assert plan["total_urls"] == 2
    assert "recipes" in plan
    assert "minha-receita" in {item["slug"] for item in plan["recipes"]}
    items = [
        item
        for bucket in plan["groups"]
        for item in bucket["items"]
    ]
    suggested = {item["raw_url"]: item["suggested_recipe"] for item in items}
    assert suggested == {
        "https://example.com/artigo": "site_elegant_3d",
        "https://www.youtube.com/watch?v=abc": "video_smart_slice",
    }
    assert client.post(
        "/api/ingest/preview-urls", json={"urls": []}
    ).status_code == 400

    invalid_job = client.post(
        "/api/jobs/ingest",
        json={
            "urls": ["https://exemplo.com/a"],
            "url_recipes": {"https://exemplo.com/a": "receita-inexistente"},
        },
    )
    assert invalid_job.status_code == 400
    assert client.get("/api/jobs").json() == []

    deleted = client.delete("/api/recipes/minha-receita")
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "slug": "minha-receita"}
    assert client.delete("/api/recipes/minha-receita").status_code == 404
    assert client.delete("/api/recipes/site_elegant_3d").status_code == 400


def test_jobs_ingest_forwards_default_recipe_and_accepts_labels(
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
        cast(IngestPipeline, fake),
        embedder=FakeEmbedder(),
    )
    client = TestClient(app)
    url = "https://example.com/artigo"
    submitted = client.post(
        "/api/jobs/ingest",
        json={
            "urls": [url],
            "default_recipe": "site_static_anchor",
            "labels": ["canal-a"],
        },
    )
    assert submitted.status_code == 202, submitted.text
    final = _wait_job(client, str(submitted.json()["job_id"]))
    assert final["status"] == "completed", final
    assert len(fake.calls) == 1
    called_url, kwargs = fake.calls[0]
    assert called_url == url
    site_config = kwargs.get("site_config")
    assert isinstance(site_config, SiteRenderConfig)
    assert site_config.camera_preset == "static"
    assert site_config.scroll_mode == "none"
    assert site_config.animated is False
