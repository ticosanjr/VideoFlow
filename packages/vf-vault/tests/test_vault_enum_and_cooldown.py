"""Tests for closed enum catalog, query worker and cooldown policy."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError
from vf_core.contracts import VaultEnumCatalog

from vf_vault.catalog_enum import (
    CATALOG_CACHE_FILENAME,
    EnumValidationError,
    build_vault_enum_catalog,
    execute_vault_query,
    validate_enum_request,
)
from vf_vault.cli import main as cli_main
from vf_vault.db import AssetCreate, AssetRepository
from vf_vault.pipeline.matcher import (
    apply_cooldown_policy,
    gain_jitter_db,
)
from vf_vault.search.embedder import SemanticSearchEngine


class FakeEmbedder:
    """Local deterministic embedder (avoids cross-package conftest collisions)."""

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


def _make_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    *,
    media_type: str = "video",
    tags: list[str] | None = None,
    status: str = "approved",
    title: str | None = None,
    create_file: bool = True,
    **overrides: object,
) -> int:
    file_path = tmp_path / f"{name}.bin"
    if create_file and not file_path.exists():
        file_path.write_bytes(name.encode("utf-8"))
    payload: dict[str, object] = {
        "file_path": file_path,
        "sha256": hashlib.sha256(name.encode("utf-8")).hexdigest(),
        "source_type": media_type,
        "duration_sec": 5.0,
        "width": 1920,
        "height": 1080,
        "media_type": media_type,
        "title": title if title is not None else name,
        "status": "inbox",
    }
    payload.update(overrides)
    record = repo.create_asset(
        AssetCreate.model_validate(payload),
        tags=tags or [],
    )
    if status != "inbox":
        record = repo.set_status(record.id, status)  # type: ignore[arg-type]
    return int(record.id)


def _write_request(tmp_path: Path, payload: dict[str, object]) -> Path:
    path = tmp_path / "request.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _run_cli(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> tuple[int, dict[str, object]]:
    code = cli_main(argv)
    return code, json.loads(capsys.readouterr().out)


def test_empty_database_returns_valid_empty_enum_catalog(
    tmp_path: Path,
) -> None:
    repo = AssetRepository(tmp_path / "empty.db")
    catalog = build_vault_enum_catalog(
        repo,
        now=datetime(2026, 12, 19, tzinfo=UTC),
    )
    assert catalog.tags_by_type == {
        "video": [],
        "image": [],
        "sfx": [],
        "music": [],
    }
    assert catalog.labels == []
    assert catalog.audio_ids == {"sfx": [], "music": []}
    assert catalog.schema_version == 1
    assert VaultEnumCatalog.model_validate(catalog.model_dump(mode="json")) == catalog


def test_enum_catalog_filters_approved_assets_and_sorts_lists(
    tmp_path: Path,
) -> None:
    repo = AssetRepository(tmp_path / "catalog.db")
    _make_asset(
        repo,
        tmp_path,
        "approved-video",
        media_type="video",
        tags=["tipo:footage", "ent:ana", "tema:tech"],
    )
    _make_asset(
        repo,
        tmp_path,
        "inbox-video",
        media_type="video",
        tags=["tema:inbox-nao-entra"],
        status="inbox",
    )
    _make_asset(
        repo,
        tmp_path,
        "clip",
        media_type="sfx",
        tags=["sfx:whoosh", "tipo:sfx"],
        title="Whoosh A",
    )
    _make_asset(
        repo,
        tmp_path,
        "bed",
        media_type="music",
        tags=["music:tech", "mood:calm"],
        title="Tech Pulse",
    )
    repo.create_label("Zeta")
    repo.create_label("Alpha")

    catalog = build_vault_enum_catalog(repo)

    assert catalog.tags_by_type["video"] == [
        "ent:ana",
        "tema:tech",
        "tipo:footage",
    ]
    assert "tema:inbox-nao-entra" not in catalog.tags_by_type["video"]
    assert catalog.tags_by_type["sfx"] == ["sfx:whoosh", "tipo:sfx"]
    assert catalog.tags_by_type["music"] == ["mood:calm", "music:tech"]
    assert catalog.tags_by_type["image"] == []
    assert catalog.labels == ["alpha", "zeta"]
    assert catalog.audio_ids["sfx"] == ["3:Whoosh A"]
    assert catalog.audio_ids["music"] == ["4:Tech Pulse"]


def test_enum_catalog_audio_ids_respect_limits(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "limits.db")
    sfx_ids = [
        _make_asset(
            repo,
            tmp_path,
            f"sfx-{index}",
            media_type="sfx",
            tags=["sfx:pop"],
            title=f"Pop {index}",
        )
        for index in range(22)
    ]
    music_ids = [
        _make_asset(
            repo,
            tmp_path,
            f"music-{index}",
            media_type="music",
            tags=["music:tech"],
            title=f"Bed {index}",
        )
        for index in range(12)
    ]

    catalog = build_vault_enum_catalog(repo)

    assert len(catalog.audio_ids["sfx"]) == 20
    assert len(catalog.audio_ids["music"]) == 10
    assert catalog.audio_ids["sfx"][0] == f"{sfx_ids[0]}:Pop 0"
    assert catalog.audio_ids["music"][0] == f"{music_ids[0]}:Bed 0"


def test_validate_enum_request_rejects_tag_outside_closed_enum(
    tmp_path: Path,
) -> None:
    repo = AssetRepository(tmp_path / "enum.db")
    _make_asset(
        repo,
        tmp_path,
        "whoosh",
        media_type="sfx",
        tags=["sfx:whoosh"],
    )
    catalog = build_vault_enum_catalog(repo)
    valid = validate_enum_request(
        {"media_type": "sfx", "required_tags": ["sfx:whoosh"]},
        catalog,
    )
    assert valid.required_tags == ["sfx:whoosh"]

    with pytest.raises(EnumValidationError) as excinfo:
        validate_enum_request(
            {
                "media_type": "sfx",
                "required_tags": ["sfx:inventada"],
                "strict_enum": True,
            },
            catalog,
        )
    assert excinfo.value.code == "invalid_enum_tag"
    assert "invalid_enum_tag" in str(excinfo.value)

    lax = validate_enum_request(
        {
            "media_type": "sfx",
            "required_tags": ["sfx:inventada"],
            "strict_enum": False,
        },
        catalog,
    )
    assert lax.required_tags == ["sfx:inventada"]


def test_query_json_cli_rejects_invalid_enum_tag_fail_closed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data"
    request = _write_request(
        tmp_path,
        {
            "media_type": "sfx",
            "query": "whoosh",
            "required_tags": ["sfx:nao-existe"],
            "strict_enum": True,
        },
    )
    code, payload = _run_cli(
        capsys,
        [
            "query-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(request),
        ],
    )
    assert code != 0
    assert payload["ok"] is False
    assert payload["error_code"] == "invalid_enum_tag"
    assert payload["results"] == []


def test_query_resolves_closed_asset_ids_and_filters_unapproved(
    tmp_path: Path,
) -> None:
    repo = AssetRepository(tmp_path / "ids.db")
    approved_id = _make_asset(
        repo,
        tmp_path,
        "approved-sfx",
        media_type="sfx",
        tags=["sfx:whoosh"],
        peak_offset_sec=0.1234,
        duration_sec=2.5,
        creator="Ada",
        license="CC-BY",
        source_url="https://example.org/whoosh",
    )
    inbox_id = _make_asset(
        repo,
        tmp_path,
        "inbox-sfx",
        media_type="sfx",
        tags=["sfx:whoosh"],
        status="inbox",
    )

    result = execute_vault_query(
        repo,
        {
            "media_type": "sfx",
            "asset_ids": [approved_id, inbox_id, 9999],
        },
    )

    assert result["ok"] is True
    assert result["search_mode"] == "asset_ids"
    assert [item["asset_id"] for item in result["results"]] == [approved_id]
    item = result["results"][0]
    assert item["duration_ms"] == 2500
    assert item["peak_frame_ms"] == 123
    assert item["creator"] == "Ada"
    assert item["license"] == "CC-BY"
    assert item["source_url"] == "https://example.org/whoosh"
    assert item["media_type"] == "sfx"
    assert item["has_alpha"] is False
    assert item["bpm"] is None
    assert item["tags"] == ["sfx:whoosh"]


def test_peak_frame_ms_is_zero_when_peak_offset_is_null(
    tmp_path: Path,
) -> None:
    repo = AssetRepository(tmp_path / "peak.db")
    legacy_id = _make_asset(
        repo,
        tmp_path,
        "legacy-sfx",
        media_type="sfx",
        tags=["sfx:pop"],
        peak_offset_sec=None,
    )
    result = execute_vault_query(
        repo,
        {"media_type": "sfx", "asset_ids": [legacy_id]},
    )
    assert result["results"][0]["peak_frame_ms"] == 0


def test_query_json_falls_back_to_lexical_with_search_mode(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "data"
    repo = AssetRepository(data_dir / "broll.db")
    asset_id = _make_asset(
        repo,
        tmp_path,
        "whoosh",
        media_type="sfx",
        tags=["sfx:whoosh", "tipo:sfx"],
        title="Whoosh transição",
    )
    request = _write_request(
        tmp_path,
        {
            "media_type": "sfx",
            "query": "whoosh",
            "no_embed": True,
            "cooldown_window": 3,
        },
    )
    code, payload = _run_cli(
        capsys,
        [
            "query-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(request),
        ],
    )
    assert code == 0
    assert payload["ok"] is True
    assert payload["search_mode"] == "lexical"
    assert payload["count"] == 1
    item = payload["results"][0]
    assert item["asset_id"] == asset_id
    assert item["search_mode"] == "lexical"
    assert item["peak_frame_ms"] == 0
    assert payload["items"] == payload["results"]


def test_query_cooldown_blocks_last_window_in_five_sfx_pool(
    tmp_path: Path,
) -> None:
    repo = AssetRepository(tmp_path / "cooldown.db")
    ids = [
        _make_asset(
            repo,
            tmp_path,
            f"sfx-{index}",
            media_type="sfx",
            tags=["sfx:whoosh"],
            title=f"Whoosh {index}",
        )
        for index in range(5)
    ]

    blocked = execute_vault_query(
        repo,
        {
            "media_type": "sfx",
            "query": "whoosh",
            "no_embed": True,
            "limit": 5,
            "recent_used_ids": ids[:3],
            "cooldown_window": 3,
        },
    )
    assert blocked["search_mode"] == "lexical"
    assert blocked["cooldown_relaxed"] is False
    assert [item["asset_id"] for item in blocked["results"]] == ids[3:]
    assert all(item["cooldown_relaxed"] is False for item in blocked["results"])

    single = AssetRepository(tmp_path / "single.db")
    only_id = _make_asset(
        single,
        tmp_path,
        "only-sfx",
        media_type="sfx",
        tags=["sfx:whoosh"],
        title="Only Whoosh",
    )
    relaxed = execute_vault_query(
        single,
        {
            "media_type": "sfx",
            "query": "whoosh",
            "no_embed": True,
            "recent_used_ids": [only_id],
            "cooldown_window": 3,
        },
    )
    assert relaxed["cooldown_relaxed"] is True
    assert [item["asset_id"] for item in relaxed["results"]] == [only_id]
    assert relaxed["results"][0]["cooldown_relaxed"] is True


def test_cooldown_policy_and_gain_jitter_are_deterministic() -> None:
    assert apply_cooldown_policy(
        [1, 2, 3, 4, 5],
        [1, 2, 3],
        cooldown_window=3,
        pool_total=5,
    ) == ([4, 5], False)
    assert apply_cooldown_policy(
        [7],
        [7],
        cooldown_window=3,
        pool_total=1,
    ) == ([7], True)

    first = gain_jitter_db(42, occurrence=1, seed="sfx")
    second = gain_jitter_db(42, occurrence=1, seed="sfx")
    assert first == second
    assert -2.0 <= first <= 2.0
    values = [
        gain_jitter_db(asset_id, occurrence=index, seed="music")
        for asset_id in range(1, 30)
        for index in range(5)
    ]
    assert all(-2.0 <= value <= 2.0 for value in values)
    assert len(set(values)) > 10


def test_semantic_query_uses_embeddings_when_available(
    tmp_path: Path,
) -> None:
    repo = AssetRepository(tmp_path / "semantic.db")
    asset_id = _make_asset(
        repo,
        tmp_path,
        "whoosh-semantic",
        media_type="sfx",
        tags=["sfx:whoosh"],
        title="whoosh",
    )
    engine = SemanticSearchEngine(repo, FakeEmbedder())
    engine.index_asset(asset_id)
    result = execute_vault_query(
        repo,
        {"media_type": "sfx", "query": "whoosh", "limit": 5},
        embedder=FakeEmbedder(),
    )
    assert result["search_mode"] == "semantic"
    assert result["results"][0]["asset_id"] == asset_id
    assert result["results"][0]["search_mode"] == "semantic"


def test_cli_catalog_enum_ingest_json_and_record_use(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "cli-data"
    (tmp_path / "whoosh.wav").write_bytes(b"fake-wav")
    ingest_payload = _write_request(
        tmp_path,
        {
            "file_path": str(tmp_path / "whoosh.wav"),
            "media_type": "sfx",
            "source_type": "sfx",
            "title": "Whoosh CLI",
            "duration_sec": 0.75,
            "peak_offset_sec": 0.08,
            "tags": ["sfx:whoosh", "tipo:sfx"],
            "creator": "Equipe",
            "license": "local_curated",
        },
    )
    code, ingested = _run_cli(
        capsys,
        [
            "ingest-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(ingest_payload),
        ],
    )
    assert code == 0
    assert ingested["ok"] is True
    asset_id = int(ingested["ingested"][0]["id"])

    code, catalog_payload = _run_cli(
        capsys,
        ["catalog-enum", "--data-dir", str(data_dir)],
    )
    assert code == 0
    catalog = VaultEnumCatalog.model_validate(catalog_payload)
    assert catalog.tags_by_type["sfx"] == ["sfx:whoosh", "tipo:sfx"]
    assert catalog.audio_ids["sfx"] == [f"{asset_id}:Whoosh CLI"]

    code, recorded = _run_cli(
        capsys,
        [
            "record-use",
            "--data-dir",
            str(data_dir),
            "--asset-id",
            str(asset_id),
        ],
    )
    assert code == 0
    assert recorded["ok"] is True
    assert recorded["recorded"] == [asset_id]
    repo = AssetRepository(data_dir / "broll.db")
    record = repo.get_asset(asset_id)
    assert record is not None
    assert record.use_count == 1
    assert record.last_used_at is not None

    request = _write_request(
        tmp_path,
        {
            "media_type": "sfx",
            "asset_ids": [asset_id],
        },
    )
    code, queried = _run_cli(
        capsys,
        [
            "query-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(request),
        ],
    )
    assert code == 0
    assert queried["results"][0]["peak_frame_ms"] == 80
    assert queried["results"][0]["duration_ms"] == 750


def test_cli_record_use_partial_all_missing_and_empty(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "record-data"
    data_dir.mkdir()
    repo = AssetRepository(data_dir / "broll.db")
    repo.init_schema()
    valid_id = _make_asset(
        repo,
        tmp_path,
        "valid-use",
        media_type="image",
        tags=["tema:tech"],
    )

    code, partial = _run_cli(
        capsys,
        [
            "record-use",
            "--data-dir",
            str(data_dir),
            "--asset-id",
            str(valid_id),
            "--asset-id",
            "999999",
        ],
    )
    assert code == 0
    assert partial["ok"] is True
    assert partial["recorded_ids"] == [valid_id]
    assert partial["recorded"] == [valid_id]
    assert partial["missing_ids"] == [999999]
    assert partial["missing"] == [999999]
    assert "error_code" not in partial
    record = repo.get_asset(valid_id)
    assert record is not None and record.use_count == 1

    code, all_missing = _run_cli(
        capsys,
        [
            "record-use",
            "--data-dir",
            str(data_dir),
            "--asset-id",
            "999999",
        ],
    )
    assert code == 1
    assert all_missing["ok"] is False
    assert all_missing["error_code"] == "asset_not_found"
    assert all_missing["recorded_ids"] == []
    assert all_missing["missing_ids"] == [999999]

    code, empty = _run_cli(
        capsys,
        ["record-use", "--data-dir", str(data_dir)],
    )
    assert code == 0
    assert empty["ok"] is True
    assert empty["recorded_ids"] == []
    assert empty["missing_ids"] == []


def test_enum_and_query_ignore_orphan_assets_with_structured_warning(
    tmp_path: Path,
) -> None:
    repo = AssetRepository(tmp_path / "orphans.db")
    orphan_id = _make_asset(
        repo,
        tmp_path,
        "orphan-whoosh",
        media_type="sfx",
        tags=["sfx:whoosh", "sfx:orphan-tag"],
        title="Orphan Whoosh",
        create_file=False,
    )
    valid_id = _make_asset(
        repo,
        tmp_path,
        "valid-whoosh",
        media_type="sfx",
        tags=["sfx:whoosh"],
        title="Valid Whoosh",
    )
    with pytest.warns(RuntimeWarning, match="vault_orphan_asset_skipped"):
        catalog = build_vault_enum_catalog(repo)
    assert catalog.tags_by_type["sfx"] == ["sfx:whoosh"]
    assert catalog.audio_ids["sfx"] == [f"{valid_id}:Valid Whoosh"]
    assert all(str(orphan_id) not in item for item in catalog.audio_ids["sfx"])

    result = execute_vault_query(
        repo,
        {
            "media_type": "sfx",
            "query": "whoosh",
            "no_embed": True,
            "limit": 10,
        },
    )
    assert [item["asset_id"] for item in result["results"]] == [valid_id]
    assert any(
        warning == f"vault_orphan_asset_skipped:{orphan_id}"
        for warning in result["warnings"]
    )
    by_id = execute_vault_query(
        repo,
        {"media_type": "sfx", "asset_ids": [orphan_id, valid_id]},
    )
    assert [item["asset_id"] for item in by_id["results"]] == [valid_id]
    assert f"vault_orphan_asset_skipped:{orphan_id}" in by_id["warnings"]


def test_query_request_validation_fail_closed(tmp_path: Path) -> None:
    repo = AssetRepository(tmp_path / "invalid.db")
    with pytest.raises(ValidationError):
        execute_vault_query(
            repo,
            {"media_type": "sfx", "unexpected_field": True},
        )
    with pytest.raises(ValidationError):
        execute_vault_query(
            repo,
            {"media_type": "sfx", "asset_ids": ["not-an-id"]},
        )


def test_catalog_enum_disk_cache_hit_and_invalidation_after_ingest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "cache-data"
    repo = AssetRepository(data_dir / "broll.db")
    repo.init_schema()
    _make_asset(
        repo,
        tmp_path,
        "cache-whoosh",
        media_type="sfx",
        tags=["sfx:whoosh"],
        title="Cache Whoosh",
    )
    first = build_vault_enum_catalog(repo)
    cache_path = data_dir / CATALOG_CACHE_FILENAME
    assert cache_path.is_file()
    cache_payload = json.loads(cache_path.read_text(encoding="utf-8"))
    assert cache_payload["stat_key"]["schema_version"] == 1
    assert "db_mtime_ns" in cache_payload["stat_key"]
    assert "wal_mtime_ns" in cache_payload["stat_key"]
    assert not [
        path
        for path in data_dir.iterdir()
        if path.name.startswith(f".{CATALOG_CACHE_FILENAME}.")
    ]

    real_list_assets = repo.list_assets
    calls: list[str] = []

    def counted_list_assets(*args: object, **kwargs: object) -> object:
        calls.append("list_assets")
        return real_list_assets(*args, **kwargs)

    monkeypatch.setattr(repo, "list_assets", counted_list_assets)
    cached = build_vault_enum_catalog(repo)
    assert cached == first
    assert calls == []

    monkeypatch.setattr(repo, "list_assets", real_list_assets)
    _make_asset(
        repo,
        tmp_path,
        "novo-video",
        media_type="video",
        tags=["tema:novo"],
        title="Novo Video",
    )
    monkeypatch.setattr(repo, "list_assets", counted_list_assets)
    updated = build_vault_enum_catalog(repo)
    assert calls
    assert "tema:novo" in updated.tags_by_type["video"]
    assert updated != first


def test_query_batch_json_runs_three_queries_and_matches_single(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    data_dir = tmp_path / "batch-data"
    repo = AssetRepository(data_dir / "broll.db")
    repo.init_schema()
    whoosh_id = _make_asset(
        repo,
        tmp_path,
        "batch-whoosh",
        media_type="sfx",
        tags=["sfx:whoosh"],
        title="Whoosh batch",
    )
    music_id = _make_asset(
        repo,
        tmp_path,
        "batch-music",
        media_type="music",
        tags=["music:tech"],
        title="Tech bed",
    )
    queries = [
        {
            "media_type": "sfx",
            "query": "whoosh",
            "no_embed": True,
            "limit": 5,
        },
        {
            "media_type": "music",
            "query": "tech",
            "no_embed": True,
            "limit": 5,
        },
        {
            "media_type": "sfx",
            "query": "",
            "asset_ids": [whoosh_id],
            "no_embed": True,
        },
    ]
    batch_request = _write_request(tmp_path, {"queries": queries})
    code, payload = _run_cli(
        capsys,
        [
            "query-batch-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(batch_request),
        ],
    )
    assert code == 0
    assert payload["ok"] is True
    assert payload["count"] == 3
    results = payload["results"]
    assert isinstance(results, list) and len(results) == 3
    assert [entry["index"] for entry in results] == [0, 1, 2]
    assert all(entry["ok"] is True for entry in results)
    assert results[0]["items"] == results[0]["results"]
    assert [item["asset_id"] for item in results[0]["items"]] == [whoosh_id]
    assert [item["asset_id"] for item in results[1]["items"]] == [music_id]
    assert [item["asset_id"] for item in results[2]["items"]] == [whoosh_id]

    for index, query in enumerate(queries):
        single_request = _write_request(tmp_path, query)
        single_code, single_payload = _run_cli(
            capsys,
            [
                "query-json",
                "--data-dir",
                str(data_dir),
                "--request-json",
                str(single_request),
                "--no-embed",
            ],
        )
        assert single_code == 0
        assert results[index]["items"] == single_payload["items"]
        assert results[index]["search_mode"] == single_payload["search_mode"]

    invalid_request = _write_request(
        tmp_path,
        {
            "queries": [
                {
                    "media_type": "sfx",
                    "query": "whoosh",
                    "required_tags": ["sfx:nao-existe"],
                    "strict_enum": True,
                    "no_embed": True,
                },
                {
                    "media_type": "sfx",
                    "query": "whoosh",
                    "no_embed": True,
                    "limit": 5,
                },
            ]
        },
    )
    error_code, error_payload = _run_cli(
        capsys,
        [
            "query-batch-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(invalid_request),
        ],
    )
    assert error_code == 0
    assert error_payload["ok"] is True
    error_results = error_payload["results"]
    assert error_results[0]["ok"] is False
    assert error_results[0]["error_code"] == "invalid_enum_tag"
    assert error_results[0]["items"] == []
    assert error_results[1]["ok"] is True
    assert [item["asset_id"] for item in error_results[1]["items"]] == [whoosh_id]

    empty_request = _write_request(tmp_path, {"queries": []})
    empty_code, empty_payload = _run_cli(
        capsys,
        [
            "query-batch-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(empty_request),
        ],
    )
    assert empty_code == 0
    assert empty_payload == {"ok": True, "count": 0, "results": []}
