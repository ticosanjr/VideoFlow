"""Manutenção do banco: reindex de embeddings, GC de órfãos e backup."""

from __future__ import annotations

import contextlib
import shutil
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from pydantic import BaseModel, Field

from broll_factory.config import Settings
from broll_factory.db import AssetRecord, AssetRepository, format_dhash
from broll_factory.media.quality import compute_dhash
from broll_factory.search.embedder import SemanticSearchEngine


class ReindexReport(BaseModel):
    """Resultado de uma reindexação em lote."""

    indexed: int = 0
    skipped: int = 0
    errors: list[tuple[int, str]] = Field(default_factory=list)


class DhashBackfillReport(BaseModel):
    """Resultado do preenchimento retroativo de dHash."""

    updated: int = 0
    skipped: int = 0
    errors: list[tuple[int, str]] = Field(default_factory=list)


def _video_assets(repo: AssetRepository) -> list[AssetRecord]:
    try:
        assets = [
            *repo.list_assets(status="inbox", media_type="video", limit=100000),
            *repo.list_assets(status="approved", media_type="video", limit=100000),
        ]
    except TypeError:
        assets = [
            *repo.list_assets(status="inbox", limit=100000),
            *repo.list_assets(status="approved", limit=100000),
        ]
        assets = [
            asset for asset in assets if getattr(asset, "media_type", "video") == "video"
        ]
    assets.sort(key=lambda asset: int(asset.id))
    return assets


def backfill_dhashes(repo: AssetRepository) -> DhashBackfillReport:
    """Preenche ``dhash`` ausente de vídeos inbox/approved a partir da thumbnail."""
    report = DhashBackfillReport()
    for asset in _video_assets(repo):
        if getattr(asset, "dhash", None) is not None:
            report.skipped += 1
            continue
        try:
            if asset.thumb_path is None:
                raise ValueError("asset sem thumb_path")
            digest = compute_dhash(Path(asset.thumb_path))
            repo.update_dhash(int(asset.id), format_dhash(digest))
            report.updated += 1
        except Exception as exc:
            report.errors.append((int(asset.id), str(exc)))
    return report


class GcReport(BaseModel):
    """Resultado da coleta de lixo (órfãos e resíduos temporários)."""

    dry_run: bool = True
    orphan_db_rows: list[int] = Field(default_factory=list)
    orphan_media_files: list[str] = Field(default_factory=list)
    orphan_thumb_files: list[str] = Field(default_factory=list)
    orphan_sfx_files: list[str] = Field(default_factory=list)
    orphan_music_files: list[str] = Field(default_factory=list)
    stale_tmp_entries: list[str] = Field(default_factory=list)
    tmp_files_removed: int = 0


def reindex_embeddings(
    repo: AssetRepository,
    search_engine: SemanticSearchEngine,
    force: bool = False,
    *,
    run_backfill: bool = True,
) -> ReindexReport:
    """Indexa assets inbox/approved sem embedding válido (ou todos se force)."""
    if run_backfill:
        backfill_dhashes(repo)
    report = ReindexReport()
    try:
        existing_rows = repo.load_embeddings(status=None)
    except TypeError:
        existing_rows = repo.load_embeddings()
    existing_models: dict[int, str] = {
        int(row.asset_id): str(row.model_id) for row in existing_rows
    }
    assets = [
        *repo.list_assets(status="inbox", limit=100000),
        *repo.list_assets(status="approved", limit=100000),
    ]
    assets.sort(key=lambda asset: int(asset.id))
    wanted_model = str(search_engine.embedder.model_id)
    for asset in assets:
        current_model = existing_models.get(int(asset.id))
        needs_index = bool(force) or current_model != wanted_model
        if not needs_index:
            report.skipped += 1
            continue
        try:
            search_engine.index_asset(int(asset.id))
            report.indexed += 1
        except Exception as exc:
            report.errors.append((int(asset.id), str(exc)))
    return report


def _resolved(path: Path) -> str:
    return str(Path(path).resolve())


def _files_under(directory: Path) -> list[Path]:
    if not directory.exists() or not directory.is_dir():
        return []
    return sorted(
        (entry for entry in directory.rglob("*") if entry.is_file()),
        key=lambda entry: str(entry),
    )


def _settings_dir(settings: Settings, field: str, fallback: str) -> Path:
    value = getattr(settings, field, None)
    return Path(value) if value is not None else settings.data_dir / fallback


def garbage_collect(
    settings: Settings,
    repo: AssetRepository,
    dry_run: bool = True,
    stale_tmp_age_sec: float = 3600.0,
) -> GcReport:
    """Reporta (e opcionalmente remove) órfãos de banco/disco e resíduos tmp."""
    if isinstance(stale_tmp_age_sec, bool) or float(stale_tmp_age_sec) < 0:
        raise ValueError("stale_tmp_age_sec deve ser >= 0")
    media_dir = _settings_dir(settings, "media_dir", "media")
    thumb_dir = _settings_dir(settings, "thumb_dir", "thumbs")
    tmp_dir = _settings_dir(settings, "tmp_dir", "tmp")
    sfx_dir = _settings_dir(settings, "sfx_dir", "sfx")
    music_dir = _settings_dir(settings, "music_dir", "music")

    all_assets = repo.list_assets(status=None, limit=100000)
    orphan_db_rows = [
        int(asset.id)
        for asset in all_assets
        if not Path(asset.file_path).exists()
    ]
    referenced_media = {_resolved(Path(asset.file_path)) for asset in all_assets}
    referenced_thumbs = {
        _resolved(Path(asset.thumb_path))
        for asset in all_assets
        if asset.thumb_path is not None
    }
    for asset in all_assets:
        referenced_thumbs.add(
            _resolved(
                thumb_dir / f"preview_v2_{asset.id}_{asset.sha256[:12]}.mp4"
            )
        )
    orphan_media = [
        path
        for path in _files_under(media_dir)
        if _resolved(path) not in referenced_media
    ]
    orphan_thumbs = [
        path
        for path in _files_under(thumb_dir)
        if _resolved(path) not in referenced_thumbs
    ]
    orphan_sfx = [
        path
        for path in _files_under(sfx_dir)
        if _resolved(path) not in referenced_media
    ]
    orphan_music = [
        path
        for path in _files_under(music_dir)
        if _resolved(path) not in referenced_media
    ]
    stale_entries: list[Path] = []
    if tmp_dir.exists() and tmp_dir.is_dir():
        cutoff = time.time() - float(stale_tmp_age_sec)
        for entry in sorted(tmp_dir.iterdir(), key=lambda item: str(item)):
            try:
                if entry.stat().st_mtime < cutoff:
                    stale_entries.append(entry)
            except OSError:
                continue

    tmp_removed = 0
    if not dry_run:
        for path in orphan_media:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        for path in orphan_thumbs:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        for path in orphan_sfx:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        for path in orphan_music:
            with contextlib.suppress(OSError):
                path.unlink(missing_ok=True)
        for asset_id in orphan_db_rows:
            repo.delete_asset(int(asset_id))
        for entry in stale_entries:
            try:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
            except OSError:
                continue
            tmp_removed += 1

    return GcReport(
        dry_run=bool(dry_run),
        orphan_db_rows=orphan_db_rows,
        orphan_media_files=[str(path) for path in orphan_media],
        orphan_thumb_files=[str(path) for path in orphan_thumbs],
        orphan_sfx_files=[str(path) for path in orphan_sfx],
        orphan_music_files=[str(path) for path in orphan_music],
        stale_tmp_entries=[str(path) for path in stale_entries],
        tmp_files_removed=tmp_removed,
    )


def backup_database(db_path: Path, dest_path: Path) -> Path:
    """Cópia online e consistente do SQLite via ``Connection.backup``."""
    source = Path(db_path)
    destination = Path(dest_path)
    if not source.exists():
        raise FileNotFoundError(f"banco de origem não encontrado: {source}")
    if destination.resolve() == source.resolve():
        raise ValueError("destino do backup não pode ser o próprio banco")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(source))) as source_conn, closing(
        sqlite3.connect(str(destination))
    ) as dest_conn:
        source_conn.backup(dest_conn)
    return destination


__all__ = [
    "DhashBackfillReport",
    "GcReport",
    "ReindexReport",
    "backfill_dhashes",
    "backup_database",
    "garbage_collect",
    "reindex_embeddings",
]
