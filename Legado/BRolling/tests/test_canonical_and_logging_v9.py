"""Testes da Fase 1 v0.9: canonização de URLs, migração SQLite e logging JSONL."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

import broll_factory.logging_utils as logging_module
from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRepository
from broll_factory.extractors.web_utils import canonicalize_url, normalize_anchor_key
from broll_factory.logging_utils import LogStore, redact_secrets

# -- canonização de URLs -------------------------------------------------------------------------


def test_canonical_youtube_variants_collapse() -> None:
    expected = "https://www.youtube.com/watch?v=PTuBIC_1tmc"
    assert canonicalize_url("https://youtu.be/PTuBIC_1tmc?si=abc") == expected
    assert canonicalize_url("https://www.youtube.com/watch?v=PTuBIC_1tmc") == expected
    assert (
        canonicalize_url("https://m.youtube.com/watch?v=PTuBIC_1tmc&t=42s")
        == expected
    )
    assert canonicalize_url("https://www.youtube.com/shorts/PTuBIC_1tmc") == expected
    assert canonicalize_url("https://youtube.com/embed/PTuBIC_1tmc") == expected


def test_canonical_x_status_variants_collapse() -> None:
    expected = "https://x.com/i/status/1234567890"
    assert canonicalize_url("https://x.com/user/status/1234567890?s=20&t=abc") == expected
    assert canonicalize_url("https://twitter.com/user/status/1234567890") == expected


def test_canonical_generic_tracking_fragment_and_trailing_slash() -> None:
    url_a = "https://openai.com/index/meet-skydive/#:~:text=December%2014%2C%202026"
    url_b = "https://www.openai.com/index/meet-skydive?utm_source=x#:~:text=26%C3%97%20faster"
    expected = "https://openai.com/index/meet-skydive"
    assert canonicalize_url(url_a) == expected
    assert canonicalize_url(url_b) == expected
    assert (
        canonicalize_url("HTTPS://WWW.Example.COM:443/a//b/?b=2&a=1&fbclid=zzz")
        == "https://example.com/a/b?a=1&b=2"
    )
    assert canonicalize_url("http://example.com:80/a/b/") == "http://example.com/a/b"
    assert canonicalize_url("https://example.com:443/") == "https://example.com/"
    assert canonicalize_url("http://example.com:8080/a") == "http://example.com:8080/a"


def test_canonical_preserves_real_subdomains() -> None:
    assert (
        canonicalize_url("https://help.openai.com/en/articles/123")
        == "https://help.openai.com/en/articles/123"
    )
    assert (
        canonicalize_url("https://deploymentsafety.openai.com/approach")
        == "https://deploymentsafety.openai.com/approach"
    )
    assert canonicalize_url("https://www.example.com/x") == "https://example.com/x"


def test_canonical_data_uri_is_stable_hash() -> None:
    uri = "data:image/png;base64,iVBORw0KGgo="
    first = canonicalize_url(uri)
    assert first == canonicalize_url(uri)
    assert first.startswith("data-sha256:")
    assert len(first) == len("data-sha256:") + 24


@pytest.mark.parametrize(
    "bad_url",
    ["javascript:alert(1)", "ftp://example.com/file", "not-a-url", "", "  "],
)
def test_canonical_invalid_urls_raise(bad_url: str) -> None:
    with pytest.raises(ValueError):
        canonicalize_url(bad_url)


def test_normalize_anchor_key_equivalences() -> None:
    assert normalize_anchor_key(None) == ""
    assert normalize_anchor_key("   ") == ""
    assert normalize_anchor_key("26× faster") == "26x faster"
    assert normalize_anchor_key("  26x   FASTER ") == "26x faster"
    assert normalize_anchor_key("“Hello”  ‘World’") == '"hello" \'world\''
    long_text = "palavra " * 100
    assert len(normalize_anchor_key(long_text)) == 240


# -- migração SQLite e find_by_canonical_url ------------------------------------------------


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    return settings


def _create_asset(
    repo: AssetRepository,
    tmp_path: Path,
    name: str,
    sha_char: str,
    *,
    canonical_url: str = "",
    anchor_key: str = "",
    status: str = "inbox",
    media_type: str = "video",
) -> object:
    return repo.create_asset(
        AssetCreate(
            file_path=tmp_path / "media" / f"{name}.mp4",
            sha256=sha_char * 64,
            source_url="https://example.com/pagina",
            canonical_url=canonical_url,
            anchor_key=anchor_key,
            source_type="website",
            duration_sec=1.0,
            width=320,
            height=180,
            status=status,  # type: ignore[arg-type]
            media_type=media_type,  # type: ignore[arg-type]
        )
    )


def test_legacy_schema_migrates_idempotently(tmp_path: Path) -> None:
    legacy_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(legacy_path))
    conn.execute(
        "CREATE TABLE assets ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "file_path TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL UNIQUE, "
        "thumb_path TEXT, source_url TEXT, source_type TEXT NOT NULL, "
        "duration_sec REAL NOT NULL, width INTEGER NOT NULL, "
        "height INTEGER NOT NULL, has_alpha INTEGER NOT NULL DEFAULT 0, "
        "status TEXT NOT NULL DEFAULT 'inbox', title TEXT NOT NULL DEFAULT '', "
        "created_at TEXT NOT NULL, last_used_at TEXT, "
        "use_count INTEGER NOT NULL DEFAULT 0, "
        "media_type TEXT NOT NULL DEFAULT 'video', "
        "description TEXT NOT NULL DEFAULT '', lufs REAL, peak_db REAL)"
    )
    conn.execute(
        "INSERT INTO assets (file_path, sha256, source_url, source_type, "
        "duration_sec, width, height, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(tmp_path / "old.mp4"),
            "f" * 64,
            "https://example.com/old",
            "website",
            1.0,
            320,
            180,
            "2025-01-01T00:00:00+00:00",
        ),
    )
    conn.commit()
    conn.close()

    settings = Settings(data_dir=tmp_path / "data", db_path=legacy_path)
    repo = AssetRepository(settings)
    repo.init_schema()

    check = sqlite3.connect(str(legacy_path))
    try:
        columns = {
            str(row[1]) for row in check.execute("PRAGMA table_info(assets)")
        }
        indexes = {
            str(row[0])
            for row in check.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
        canonical_value = check.execute(
            "SELECT canonical_url, anchor_key FROM assets"
        ).fetchone()
    finally:
        check.close()
    assert "canonical_url" in columns
    assert "anchor_key" in columns
    assert "idx_assets_canonical_anchor" in indexes
    assert canonical_value == ("", "")

    created = _create_asset(
        repo,
        tmp_path,
        "novo",
        "a",
        canonical_url="https://example.com/pagina",
        anchor_key="trecho um",
    )
    fetched = repo.get_asset(int(created.id))  # type: ignore[attr-defined]
    assert fetched is not None
    assert fetched.canonical_url == "https://example.com/pagina"
    assert fetched.anchor_key == "trecho um"


def test_find_by_canonical_url_rules(tmp_path: Path) -> None:
    repo = AssetRepository(_settings(tmp_path))
    assert repo.find_by_canonical_url("") is None
    assert repo.find_by_canonical_url("   ") is None

    anchored = _create_asset(
        repo,
        tmp_path,
        "ancorado",
        "a",
        canonical_url="https://example.com/pagina",
        anchor_key="trecho um",
    )
    plain = _create_asset(
        repo,
        tmp_path,
        "pagina",
        "b",
        canonical_url="https://example.com/pagina",
        anchor_key="",
    )
    any_match = repo.find_by_canonical_url("https://example.com/pagina")
    assert any_match is not None
    assert any_match.id == plain.id  # type: ignore[attr-defined]
    exact = repo.find_by_canonical_url(
        "https://example.com/pagina", anchor_key="trecho um"
    )
    assert exact is not None
    assert exact.id == anchored.id  # type: ignore[attr-defined]
    assert (
        repo.find_by_canonical_url(
            "https://example.com/pagina", anchor_key="outro trecho"
        )
        is None
    )
    assert (
        repo.find_by_canonical_url(
            "https://example.com/pagina", media_type="sfx"
        )
        is None
    )


def test_find_by_canonical_url_ignores_rejected(tmp_path: Path) -> None:
    repo = AssetRepository(_settings(tmp_path))
    _create_asset(
        repo,
        tmp_path,
        "rejeitado",
        "c",
        canonical_url="https://example.com/rejeitada",
        anchor_key="",
        status="rejected",
    )
    assert repo.find_by_canonical_url("https://example.com/rejeitada") is None


# -- logging estruturado --------------------------------------------------------------------------


def test_redact_secrets_recursive() -> None:
    redacted = redact_secrets(
        {
            "api_token": "segredo",
            "nested": {"Cookie": "sessao123", "ok": "visivel"},
            "items": ["http://x/?token=abc&pagina=1", "Bearer abcdef"],
        }
    )
    assert isinstance(redacted, dict)
    assert redacted["api_token"] == "[REDACTED]"
    nested = redacted["nested"]
    assert isinstance(nested, dict)
    assert nested["Cookie"] == "[REDACTED]"
    assert nested["ok"] == "visivel"
    items = redacted["items"]
    assert isinstance(items, list)
    assert "abc&" not in str(items[0])
    assert "abcdef" not in str(items[1])


def test_logstore_records_redacts_and_queries(tmp_path: Path) -> None:
    store = LogStore(tmp_path / "logs")
    try:
        first = store.record(
            "INFO",
            "test.logger",
            "evento_um",
            "primeiro http://x/?token=abc",
            job_id="job-1",
            details={"api_token": "segredo", "url": "http://x/?token=abc"},
        )
        assert first.details["api_token"] == "[REDACTED]"
        file_text = store.path.read_text(encoding="utf-8")
        assert "segredo" not in file_text
        assert "token=abc" not in file_text

        store.record(
            "ERROR", "test.logger", "evento_dois", "falhou", job_id="job-2"
        )
        newest = store.query(limit=10)
        assert [entry.event for entry in newest] == ["evento_dois", "evento_um"]
        only_errors = store.query(level="ERROR")
        assert [entry.event for entry in only_errors] == ["evento_dois"]
        by_job = store.query(job_id="job-1")
        assert [entry.event for entry in by_job] == ["evento_um"]
        by_text = store.query(q="PRIMEIRO")
        assert [entry.event for entry in by_text] == ["evento_um"]

        cleared = store.clear()
        assert cleared == 2
        assert store.query() == []
        assert store.path.read_text(encoding="utf-8") == ""
    finally:
        store.close()


def test_logstore_query_reads_file_after_restart(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    first_store = LogStore(log_dir)
    first_store.record("WARNING", "test.logger", "persistido", "gravado")
    first_store.close()

    second_store = LogStore(log_dir)
    try:
        entries = second_store.query()
        assert [entry.event for entry in entries] == ["persistido"]
        assert entries[0].level == "WARNING"
    finally:
        second_store.close()


def test_logstore_exports_jsonl_txt_zip_redacted(tmp_path: Path) -> None:
    store = LogStore(tmp_path / "logs")
    try:
        store.record(
            "INFO",
            "test.logger",
            "exportavel",
            "mensagem",
            details={"twitterapi_io_key": "chave-real"},
        )
        jsonl_bytes, jsonl_media, jsonl_name = store.export_bytes("jsonl")
        assert jsonl_name == "broll-factory.jsonl"
        assert "ndjson" in jsonl_media
        lines = [
            json.loads(line)
            for line in jsonl_bytes.decode("utf-8").splitlines()
            if line.strip()
        ]
        assert lines[0]["event"] == "exportavel"
        assert "chave-real" not in jsonl_bytes.decode("utf-8")

        txt_bytes, _txt_media, txt_name = store.export_bytes("txt")
        assert txt_name == "broll-factory.txt"
        assert "exportavel" in txt_bytes.decode("utf-8")

        zip_bytes, zip_media, zip_name = store.export_bytes(
            "zip",
            extra_files={"stats.json": b'{"api_token": "nao-pode-vazar"}'},
        )
        assert zip_name == "broll-factory-debug.zip"
        assert "zip" in zip_media
        with zipfile.ZipFile(BytesIO(zip_bytes)) as archive:
            names = archive.namelist()
            assert "broll-factory.jsonl" in names
            assert "broll-factory.txt" in names
            assert "stats.json" in names
            stats_text = archive.read("stats.json").decode("utf-8")
            assert "nao-pode-vazar" not in stats_text
            assert "[REDACTED]" in stats_text

        with pytest.raises(ValueError):
            store.export_bytes("exe")  # type: ignore[arg-type]
    finally:
        store.close()


def test_module_log_helpers(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    assert settings.log_dir == tmp_path / "data" / "logs"
    store = logging_module.configure_log_store(settings)
    try:
        entry = logging_module.log_event(
            "INFO", "test.module", "via_helper", "ola", job_id="job-9"
        )
        assert entry is not None
        assert entry.event == "via_helper"
        found = logging_module.query_logs(job_id="job-9")
        assert [item.event for item in found] == ["via_helper"]
        payload, _media, _name = logging_module.export_debug_bundle("jsonl")
        assert b"via_helper" in payload
        assert logging_module.get_log_store() is store
    finally:
        store.close()
        logging_module._STORE = None


def test_log_helpers_without_store_configured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(logging_module, "_STORE", None)
    assert logging_module.log_event("INFO", "x", "y", "z") is None
    assert logging_module.query_logs() == []
    payload, _media, name = logging_module.export_debug_bundle("zip")
    assert name == "broll-factory-debug.zip"
    with zipfile.ZipFile(BytesIO(payload)) as archive:
        assert "broll-factory.jsonl" in archive.namelist()

