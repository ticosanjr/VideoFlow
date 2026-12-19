"""Persistência SQLite: assets, tags, embeddings e taxonomia obrigatória."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections.abc import Mapping, Sequence
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, Field, field_validator

from broll_factory.config import Settings
from broll_factory.render.styles_config import CARD_STYLE_PRESETS, CardStyleConfig

AssetStatus = Literal["inbox", "approved", "rejected"]
MediaType = Literal["video", "image", "sfx", "music"]
OrientationFilter = Literal["landscape", "portrait", "any"]
AssetSortBy = Literal[
    "newest",
    "oldest",
    "least_used",
    "most_used",
    "duration_asc",
    "duration_desc",
    "bpm_asc",
    "bpm_desc",
]

ALLOWED_TAG_PREFIXES: tuple[str, ...] = (
    "ent",
    "tipo",
    "tema",
    "uso",
    "sfx",
    "music",
    "mood",
    "fmt",
    "orient",
    "src",
    "img",
    "vid",
)
_MEDIA_TYPES: tuple[str, ...] = ("video", "image", "sfx", "music")
_ASSET_SORT_ORDERS: dict[AssetSortBy, str] = {
    "newest": "a.created_at DESC, a.id DESC",
    "oldest": "a.created_at ASC, a.id ASC",
    "least_used": "a.use_count ASC, a.last_used_at ASC, a.id ASC",
    "most_used": "a.use_count DESC, a.last_used_at DESC, a.id DESC",
    "duration_asc": "a.duration_sec ASC, a.id ASC",
    "duration_desc": "a.duration_sec DESC, a.id DESC",
    "bpm_asc": "a.bpm ASC, a.id ASC",
    "bpm_desc": "a.bpm DESC, a.id DESC",
}

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_DHASH_RE = re.compile(r"^[0-9a-fA-F]{16}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL UNIQUE,
    thumb_path TEXT,
    source_url TEXT,
    source_type TEXT NOT NULL,
    duration_sec REAL NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    has_alpha INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('inbox','approved','rejected')) DEFAULT 'inbox',
    title TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    use_count INTEGER NOT NULL DEFAULT 0,
    media_type TEXT NOT NULL DEFAULT 'video',
    description TEXT NOT NULL DEFAULT '',
    lufs REAL,
    peak_db REAL,
    canonical_url TEXT NOT NULL DEFAULT '',
    anchor_key TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS asset_tags (
    asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (asset_id, tag_id)
);
CREATE TABLE IF NOT EXISTS embeddings (
    asset_id INTEGER PRIMARY KEY REFERENCES assets(id) ON DELETE CASCADE,
    model_id TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS card_presets (
    name TEXT PRIMARY KEY,
    style_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS labels (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#4f8cff',
    description TEXT NOT NULL DEFAULT '',
    parent_slug TEXT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS asset_labels (
    asset_id INTEGER NOT NULL,
    label_id INTEGER NOT NULL,
    PRIMARY KEY (asset_id, label_id),
    FOREIGN KEY (asset_id) REFERENCES assets(id) ON DELETE CASCADE,
    FOREIGN KEY (label_id) REFERENCES labels(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS html_templates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL,
    sample_data_json TEXT NOT NULL DEFAULT '{}',
    default_duration_sec REAL NOT NULL DEFAULT 5.0,
    tags_json TEXT NOT NULL DEFAULT '[]',
    labels_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recipes (
    slug TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    target_kind TEXT NOT NULL DEFAULT 'any',
    config_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

_CARD_PRESET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,39}$")
_COLOR_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class AssetNotFoundError(LookupError):
    """Asset inexistente para o ``asset_id`` informado."""


class DuplicateAssetError(RuntimeError):
    """``file_path`` ou ``sha256`` já cadastrado."""


def format_dhash(value: int) -> str:
    """Formata um dHash de 64 bits como hex de 16 chars (imune a overflow)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"dhash deve ser int, recebido: {value!r}")
    if not (0 <= int(value) < (1 << 64)):
        raise ValueError(f"dhash fora do intervalo de 64 bits: {value!r}")
    return f"{int(value):016x}"


def parse_dhash(raw: str) -> int:
    """Converte hex de 16 chars (canônico) de volta para o inteiro de 64 bits."""
    if not isinstance(raw, str) or not _DHASH_RE.match(raw.strip()):
        raise ValueError(f"dhash hex inválido (esperado 16 chars hex): {raw!r}")
    return int(raw.strip().lower(), 16)


def normalize_tag(raw: str) -> str:
    """Valida e normaliza uma tag ``prefixo:slug`` da taxonomia obrigatória."""
    if not isinstance(raw, str):
        raise ValueError(f"tag deve ser str, recebido: {raw!r}")
    candidate = raw.strip()
    prefix, sep, slug = candidate.partition(":")
    if sep != ":" or prefix not in ALLOWED_TAG_PREFIXES or not _SLUG_RE.match(slug):
        raise ValueError(
            f"tag inválida: {raw!r}; esperado formato prefixo:slug com prefixo "
            f"em {ALLOWED_TAG_PREFIXES} e slug ^[a-z0-9]+(?:-[a-z0-9]+)*$"
        )
    return f"{prefix}:{slug}"


def _ascii_slug(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.casefold()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def coerce_tag(raw: str, default_prefix: str = "tema") -> str:
    """Aceita tag livre do usuário e normaliza para ``prefixo:slug``."""
    text = str(raw or "").strip()
    if not text:
        raise ValueError("tag não pode ser vazia")
    raw_prefix, sep, remainder = text.partition(":")
    prefix_candidate = _ascii_slug(raw_prefix) if sep else ""
    if sep and prefix_candidate in ALLOWED_TAG_PREFIXES:
        prefix = prefix_candidate
        slug_source = remainder
    else:
        prefix = (
            default_prefix
            if default_prefix in ALLOWED_TAG_PREFIXES
            else "tema"
        )
        slug_source = text
    slug = _ascii_slug(slug_source)
    if not slug:
        raise ValueError(f"tag inválida (vazia após limpeza): {raw!r}")
    return f"{prefix}:{slug}"


def _normalize_tags(tags: Sequence[str]) -> list[str]:
    normalized = (normalize_tag(tag) for tag in tags)
    return list(dict.fromkeys(normalized))


def _parse_dt(value: str | None) -> datetime | None:
    if value is None:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.fromisoformat(text)


def _format_dt(value: datetime) -> str:
    return value.isoformat()


def _now_utc() -> datetime:
    return datetime.now(UTC)


def _parse_json_dict(raw: object) -> dict[str, object]:
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _parse_json_str_list(raw: object) -> list[str]:
    if not isinstance(raw, str) or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed if isinstance(item, str)]


def _canonical_peak_offset(value: float | None) -> float | None:
    if value is None:
        return None
    offset = float(value)
    if offset < 0.0:
        raise ValueError(f"peak_offset_sec deve ser >= 0.0: {value!r}")
    return offset


def _canonical_bpm(value: float | None) -> float | None:
    if value is None:
        return None
    bpm = float(value)
    if not (30.0 <= bpm <= 300.0):
        raise ValueError(f"bpm fora do intervalo [30.0, 300.0]: {value!r}")
    return bpm


class AssetCreate(BaseModel):
    """Dados de entrada para criação de um asset."""

    file_path: Path
    sha256: str
    thumb_path: Path | None = None
    source_url: str | None = None
    canonical_url: str = ""
    anchor_key: str = ""
    source_type: str
    duration_sec: float = 0.0
    width: int = 0
    height: int = 0
    has_alpha: bool = False
    status: AssetStatus = "inbox"
    title: str = ""
    media_type: MediaType = "video"
    description: str = ""
    lufs: float | None = None
    peak_db: float | None = None
    peak_offset_sec: float | None = None
    creator: str = ""
    license: str = "local_curated"
    license_version: str = ""
    attribution_required: bool = False
    dhash: str | None = None
    bpm: float | None = None
    musical_key: str = ""
    parent_asset_id: int | None = None
    created_at: datetime | None = None
    tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)

    @field_validator("dhash", mode="after")
    @classmethod
    def _validate_dhash(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return format_dhash(parse_dhash(value))

    @field_validator("bpm", mode="after")
    @classmethod
    def _validate_bpm(cls, value: float | None) -> float | None:
        return _canonical_bpm(value)

    @field_validator("peak_offset_sec", mode="after")
    @classmethod
    def _validate_peak_offset(cls, value: float | None) -> float | None:
        return _canonical_peak_offset(value)


class AssetRecord(BaseModel):
    """Asset persistido, com suas tags já normalizadas e ordenadas."""

    id: int
    file_path: Path
    sha256: str
    thumb_path: Path | None = None
    source_url: str | None = None
    canonical_url: str = ""
    anchor_key: str = ""
    source_type: str
    duration_sec: float
    width: int
    height: int
    has_alpha: bool = False
    status: AssetStatus = "inbox"
    title: str = ""
    media_type: MediaType = "video"
    description: str = ""
    lufs: float | None = None
    peak_db: float | None = None
    peak_offset_sec: float | None = None
    creator: str = ""
    license: str = "local_curated"
    license_version: str = ""
    attribution_required: bool = False
    dhash: str | None = None
    bpm: float | None = None
    musical_key: str = ""
    parent_asset_id: int | None = None
    created_at: datetime
    last_used_at: datetime | None = None
    use_count: int = 0
    tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)

    @field_validator("dhash", mode="after")
    @classmethod
    def _validate_dhash(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return format_dhash(parse_dhash(value))

    @field_validator("bpm", mode="after")
    @classmethod
    def _validate_bpm(cls, value: float | None) -> float | None:
        return _canonical_bpm(value)

    @field_validator("peak_offset_sec", mode="after")
    @classmethod
    def _validate_peak_offset(cls, value: float | None) -> float | None:
        return _canonical_peak_offset(value)


class EmbeddingRow(BaseModel):
    """Embedding persistido de um asset."""

    asset_id: int
    model_id: str
    dim: int
    vector: bytes
    last_used_at: datetime | None = None


class CardPresetRecord(BaseModel):
    """Preset de estilo de card persistido (custom; built-ins são virtuais)."""

    name: str
    style: CardStyleConfig
    builtin: bool = False
    updated_at: datetime | None = None


_UNSET = object()


class LabelRecord(BaseModel):
    """Label (pasta) persistida para agrupar assets pré-aprovados."""

    id: int
    slug: str
    name: str
    color: str = "#4f8cff"
    description: str = ""
    parent_slug: str | None = None
    full_path: str = ""
    created_at: datetime
    asset_count: int = 0


class BatchUpdateResult(BaseModel):
    """Resultado de atualização em lote (ids atualizados e ausentes)."""

    updated: list[int] = Field(default_factory=list)
    missing: list[int] = Field(default_factory=list)


class HtmlTemplateRecord(BaseModel):
    """Template HTML gerenciado como asset (arquivo + metadados no SQLite)."""

    id: int
    slug: str
    name: str
    description: str = ""
    file_path: Path
    sample_data: dict[str, object] = Field(default_factory=dict)
    default_duration_sec: float = 5.0
    tags: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class RecipeRecord(BaseModel):
    """Receita customizada de ingestão salva no SQLite."""

    slug: str
    name: str
    description: str = ""
    target_kind: str = "any"
    config: dict[str, object] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class LibraryStats(BaseModel):
    """Estatísticas da biblioteca para a galeria/stats da UI."""

    total_assets: int
    by_media_type: dict[str, int] = Field(default_factory=dict)
    by_status: dict[str, int] = Field(default_factory=dict)
    top_entities: list[tuple[str, int]] = Field(default_factory=list)
    top_moods: list[tuple[str, int]] = Field(default_factory=list)
    top_sfx_tags: list[tuple[str, int]] = Field(default_factory=list)


class AssetRepository:
    """Repositório SQLite de assets (WAL, conexões sempre fechadas)."""

    def __init__(
        self,
        db_path: Path | str | Settings | None = None,
        *,
        settings: Settings | None = None,
        path: Path | str | None = None,
    ) -> None:
        resolved: Path
        chosen = settings if settings is not None else db_path
        if isinstance(chosen, Settings):
            if chosen.db_path is None:
                raise ValueError("Settings sem db_path resolvido")
            resolved = chosen.db_path
        elif chosen is not None:
            resolved = Path(str(chosen))
        elif path is not None:
            resolved = Path(str(path))
        else:
            resolved = Path("data") / "broll.db"
        self.db_path = resolved
        self.init_schema()

    # -- conexão ---------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        if self.db_path.parent != Path(""):
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def init_schema(self) -> None:
        """Cria as tabelas se ainda não existirem e migra colunas (idempotente)."""
        with closing(self._connect()) as conn:
            conn.executescript(_SCHEMA)
            columns = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(assets)").fetchall()
            }
            migrations = {
                "media_type": "TEXT NOT NULL DEFAULT 'video'",
                "description": "TEXT NOT NULL DEFAULT ''",
                "lufs": "REAL",
                "peak_db": "REAL",
                "dhash": "TEXT",
                "bpm": "REAL",
                "musical_key": "TEXT NOT NULL DEFAULT ''",
                "peak_offset_sec": "REAL",
                "creator": "TEXT NOT NULL DEFAULT ''",
                "license": "TEXT NOT NULL DEFAULT 'local_curated'",
                "license_version": "TEXT NOT NULL DEFAULT ''",
                "attribution_required": "INTEGER NOT NULL DEFAULT 0",
                "canonical_url": "TEXT NOT NULL DEFAULT ''",
                "anchor_key": "TEXT NOT NULL DEFAULT ''",
                "parent_asset_id": "INTEGER NULL",
            }
            for column, ddl in migrations.items():
                if column not in columns:
                    conn.execute(f"ALTER TABLE assets ADD COLUMN {column} {ddl}")
            label_columns = {
                str(row["name"])
                for row in conn.execute("PRAGMA table_info(labels)").fetchall()
            }
            if "parent_slug" not in label_columns:
                conn.execute("ALTER TABLE labels ADD COLUMN parent_slug TEXT NULL")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_labels_parent "
                "ON labels(parent_slug)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_assets_parent "
                "ON assets(parent_asset_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_assets_media_type_status "
                "ON assets(media_type, status)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_assets_media_type_dhash "
                "ON assets(media_type, dhash)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_assets_canonical_anchor "
                "ON assets(canonical_url, anchor_key)"
            )
            conn.commit()

    # -- helpers ---------------------------------------------------------

    @staticmethod
    def _tags_for(conn: sqlite3.Connection, asset_ids: Sequence[int]) -> dict[int, list[str]]:
        result: dict[int, list[str]] = {asset_id: [] for asset_id in asset_ids}
        if not asset_ids:
            return result
        placeholders = ",".join("?" for _ in asset_ids)
        rows = conn.execute(
            "SELECT at.asset_id AS asset_id, t.name AS name "
            "FROM asset_tags at JOIN tags t ON t.id = at.tag_id "
            f"WHERE at.asset_id IN ({placeholders}) ORDER BY at.asset_id, t.name",
            tuple(int(a) for a in asset_ids),
        ).fetchall()
        for row in rows:
            result[int(row["asset_id"])].append(str(row["name"]))
        return result

    @staticmethod
    def _labels_for(
        conn: sqlite3.Connection, asset_ids: Sequence[int]
    ) -> dict[int, list[str]]:
        result: dict[int, list[str]] = {asset_id: [] for asset_id in asset_ids}
        if not asset_ids:
            return result
        placeholders = ",".join("?" for _ in asset_ids)
        rows = conn.execute(
            "SELECT al.asset_id AS asset_id, l.slug AS slug "
            "FROM asset_labels al JOIN labels l ON l.id = al.label_id "
            f"WHERE al.asset_id IN ({placeholders}) ORDER BY al.asset_id, l.slug",
            tuple(int(a) for a in asset_ids),
        ).fetchall()
        for row in rows:
            result[int(row["asset_id"])].append(str(row["slug"]))
        return result

    def _record_from_row(
        self, conn: sqlite3.Connection, row: sqlite3.Row
    ) -> AssetRecord:
        asset_id = int(row["id"])
        tags = self._tags_for(conn, [asset_id])[asset_id]
        labels = self._labels_for(conn, [asset_id])[asset_id]
        return self._row_to_record(row, tags, labels)

    @staticmethod
    def _row_to_record(
        row: sqlite3.Row, tags: list[str], labels: list[str] | None = None
    ) -> AssetRecord:
        status = str(row["status"])
        if status not in ("inbox", "approved", "rejected"):
            raise ValueError(f"status inválido no banco: {status!r}")
        keys = set(row.keys())

        def col(name: str, default: object = None) -> object:
            return row[name] if name in keys else default

        media_type_value = col("media_type", "video")
        media_type = str(media_type_value or "video")
        if media_type not in _MEDIA_TYPES:
            raise ValueError(f"media_type inválido no banco: {media_type!r}")
        lufs_value = col("lufs")
        peak_value = col("peak_db")
        peak_offset_value = col("peak_offset_sec")
        bpm_value = col("bpm")
        attribution_value = col("attribution_required", 0)
        parent_value = col("parent_asset_id")
        thumb = row["thumb_path"]
        return AssetRecord(
            id=int(row["id"]),
            file_path=Path(str(row["file_path"])),
            sha256=str(row["sha256"]),
            thumb_path=Path(str(thumb)) if thumb is not None else None,
            source_url=str(row["source_url"]) if row["source_url"] is not None else None,
            canonical_url=str(col("canonical_url", "") or ""),
            anchor_key=str(col("anchor_key", "") or ""),
            source_type=str(row["source_type"]),
            duration_sec=float(row["duration_sec"]),
            width=int(row["width"]),
            height=int(row["height"]),
            has_alpha=bool(int(row["has_alpha"])),
            status=status,  # type: ignore[arg-type]
            title=str(row["title"] or ""),
            media_type=media_type,  # type: ignore[arg-type]
            description=str(col("description", "") or ""),
            lufs=float(lufs_value) if isinstance(lufs_value, (int, float)) else None,
            peak_db=float(peak_value) if isinstance(peak_value, (int, float)) else None,
            peak_offset_sec=(
                float(peak_offset_value)
                if isinstance(peak_offset_value, (int, float))
                else None
            ),
            creator=str(col("creator", "") or ""),
            license=str(col("license", "local_curated") or "local_curated"),
            license_version=str(col("license_version", "") or ""),
            attribution_required=isinstance(attribution_value, int)
            and bool(attribution_value),
            dhash=str(col("dhash")) if col("dhash") is not None else None,
            bpm=float(bpm_value) if isinstance(bpm_value, (int, float)) else None,
            musical_key=str(col("musical_key", "") or ""),
            parent_asset_id=(
                int(parent_value)
                if isinstance(parent_value, int)
                else None
            ),
            created_at=_parse_dt(str(row["created_at"])) or _now_utc(),
            last_used_at=_parse_dt(
                str(row["last_used_at"]) if row["last_used_at"] is not None else None
            ),
            use_count=int(row["use_count"]),
            tags=list(tags),
            labels=list(labels or []),
        )

    @staticmethod
    def _insert_tags(conn: sqlite3.Connection, asset_id: int, tags: Sequence[str]) -> None:
        for tag in tags:
            conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag,))
            tag_row = conn.execute("SELECT id FROM tags WHERE name = ?", (tag,)).fetchone()
            if tag_row is None:
                raise RuntimeError(f"falha ao inserir tag {tag!r}")
            conn.execute(
                "INSERT OR IGNORE INTO asset_tags (asset_id, tag_id) VALUES (?, ?)",
                (asset_id, int(tag_row["id"])),
            )

    @staticmethod
    def _label_ids_for_slugs(
        conn: sqlite3.Connection, slugs: Sequence[str]
    ) -> list[tuple[str, int]]:
        ordered: list[str] = []
        for raw in slugs:
            slug = str(raw).strip()
            if not slug:
                raise ValueError("slug de label não pode ser vazio")
            if slug not in ordered:
                ordered.append(slug)
        if not ordered:
            return []
        placeholders = ",".join("?" for _ in ordered)
        rows = conn.execute(
            f"SELECT slug, id FROM labels WHERE slug IN ({placeholders})",
            tuple(ordered),
        ).fetchall()
        by_slug = {str(row["slug"]): int(row["id"]) for row in rows}
        missing = [slug for slug in ordered if slug not in by_slug]
        if missing:
            raise ValueError(f"label não cadastrada: {missing[0]!r}")
        return [(slug, by_slug[slug]) for slug in ordered]

    @staticmethod
    def _require(conn: sqlite3.Connection, asset_id: int) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM assets WHERE id = ?", (asset_id,)).fetchone()
        if row is None:
            raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
        return cast(sqlite3.Row, row)

    # -- CRUD ------------------------------------------------------------

    def create_asset(
        self, payload: AssetCreate, tags: Sequence[str] = ()
    ) -> AssetRecord:
        normalized = _normalize_tags([*list(payload.tags), *list(tags)])
        sha256 = payload.sha256.strip()
        if not sha256:
            raise ValueError("sha256 não pode ser vazio")
        created_at = payload.created_at or _now_utc()
        with closing(self._connect()) as conn, conn:
            label_links = self._label_ids_for_slugs(conn, payload.labels)
            try:
                cursor = conn.execute(
                    "INSERT INTO assets (file_path, sha256, thumb_path, source_url, "
                    "canonical_url, anchor_key, source_type, duration_sec, width, "
                    "height, has_alpha, status, title, created_at, last_used_at, "
                    "use_count, media_type, description, lufs, peak_db, "
                    "peak_offset_sec, creator, license, license_version, "
                    "attribution_required, dhash, bpm, musical_key, parent_asset_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0, "
                    "?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        str(payload.file_path),
                        sha256,
                        str(payload.thumb_path) if payload.thumb_path else None,
                        payload.source_url,
                        str(payload.canonical_url or ""),
                        str(payload.anchor_key or ""),
                        payload.source_type,
                        float(payload.duration_sec),
                        int(payload.width),
                        int(payload.height),
                        1 if payload.has_alpha else 0,
                        payload.status,
                        payload.title,
                        _format_dt(created_at),
                        payload.media_type,
                        payload.description,
                        float(payload.lufs) if payload.lufs is not None else None,
                        float(payload.peak_db) if payload.peak_db is not None else None,
                        (
                            float(payload.peak_offset_sec)
                            if payload.peak_offset_sec is not None
                            else None
                        ),
                        payload.creator,
                        payload.license,
                        payload.license_version,
                        1 if payload.attribution_required else 0,
                        payload.dhash,
                        float(payload.bpm) if payload.bpm is not None else None,
                        payload.musical_key,
                        payload.parent_asset_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateAssetError(
                    f"asset duplicado (file_path ou sha256 já existe): {exc}"
                ) from exc
            if cursor.lastrowid is None:
                raise RuntimeError("falha ao obter id do asset inserido")
            asset_id = int(cursor.lastrowid)
            self._insert_tags(conn, asset_id, normalized)
            for _slug, label_id in label_links:
                conn.execute(
                    "INSERT OR IGNORE INTO asset_labels (asset_id, label_id) "
                    "VALUES (?, ?)",
                    (asset_id, label_id),
                )
        record = self.get_asset(asset_id)
        if record is None:
            raise AssetNotFoundError(f"asset não encontrado após inserção: {asset_id}")
        return record

    def get_asset(self, asset_id: int) -> AssetRecord | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM assets WHERE id = ?", (asset_id,)
            ).fetchone()
            if row is None:
                return None
            return self._record_from_row(conn, row)

    def find_by_canonical_url(
        self,
        canonical_url: str,
        *,
        anchor_key: str | None = None,
        media_type: MediaType | None = "video",
        statuses: Sequence[AssetStatus] = ("inbox", "approved"),
    ) -> AssetRecord | None:
        """Busca asset reutilizável pela URL canônica (e âncora, se informada)."""
        canonical = str(canonical_url or "").strip()
        if not canonical:
            return None
        status_list = [str(status) for status in statuses]
        if not status_list:
            return None
        clauses = ["canonical_url = ?"]
        params: list[object] = [canonical]
        if anchor_key is not None:
            clauses.append("anchor_key = ?")
            params.append(str(anchor_key))
        if media_type is not None:
            clauses.append("media_type = ?")
            params.append(str(media_type))
        placeholders = ",".join("?" for _ in status_list)
        clauses.append(f"status IN ({placeholders})")
        params.extend(status_list)
        if anchor_key is not None:
            order_by = "id DESC"
        else:
            order_by = "CASE WHEN anchor_key = '' THEN 0 ELSE 1 END, id DESC"
        where_sql = " AND ".join(clauses)
        with closing(self._connect()) as conn:
            row = conn.execute(
                f"SELECT * FROM assets WHERE {where_sql} ORDER BY {order_by} LIMIT 1",
                tuple(params),
            ).fetchone()
            if row is None:
                return None
            return self._record_from_row(conn, row)

    def get_assets_by_ids(
        self, asset_ids: Sequence[int]
    ) -> dict[int, AssetRecord]:
        """Carrega assets em lote (uma conexão, chunks de até 500 IDs)."""
        ids = list(dict.fromkeys(int(item) for item in asset_ids))
        if not ids:
            return {}
        result: dict[int, AssetRecord] = {}
        with closing(self._connect()) as conn:
            for start in range(0, len(ids), 500):
                chunk = ids[start : start + 500]
                placeholders = ",".join("?" for _ in chunk)
                rows = conn.execute(
                    f"SELECT * FROM assets WHERE id IN ({placeholders})", chunk
                ).fetchall()
                if not rows:
                    continue
                row_ids = [int(row["id"]) for row in rows]
                tags_by_id = self._tags_for(conn, row_ids)
                labels_by_id = self._labels_for(conn, row_ids)
                for row in rows:
                    asset_id = int(row["id"])
                    result[asset_id] = self._row_to_record(
                        row,
                        tags_by_id.get(asset_id, []),
                        labels_by_id.get(asset_id, []),
                    )
        return result

    def get_by_sha256(self, sha256: str) -> AssetRecord | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM assets WHERE sha256 = ?", (sha256.strip(),)
            ).fetchone()
            if row is None:
                return None
            return self._record_from_row(conn, row)

    def _asset_where(
        self,
        status: AssetStatus | None,
        normalized_tags: list[str],
        media_type: MediaType | None,
        search_text: str | None,
        min_bpm: float | None,
        max_bpm: float | None,
        orientation: OrientationFilter = "any",
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
        exclude_ids: Sequence[int] | None = None,
        labels: Sequence[str] | None = None,
        include_sublabels: bool = True,
    ) -> tuple[str, list[object]]:
        if orientation not in ("landscape", "portrait", "any"):
            raise ValueError(f"orientation inválida: {orientation!r}")
        if (
            min_duration_sec is not None
            and max_duration_sec is not None
            and float(min_duration_sec) > float(max_duration_sec)
        ):
            raise ValueError("min_duration_sec deve ser <= max_duration_sec")
        clauses: list[str] = []
        params: list[object] = []
        if status is not None:
            clauses.append("a.status = ?")
            params.append(status)
        if media_type is not None:
            clauses.append("a.media_type = ?")
            params.append(media_type)
        for tag in normalized_tags:
            clauses.append(
                "EXISTS (SELECT 1 FROM asset_tags at JOIN tags t ON t.id = at.tag_id "
                "WHERE at.asset_id = a.id AND t.name = ?)"
            )
            params.append(tag)
        for raw_label in labels or []:
            label_slug = str(raw_label).strip()
            if not label_slug:
                continue
            slug_group = (
                self._label_descendant_slugs(label_slug)
                if include_sublabels
                else [label_slug]
            )
            placeholders = ",".join("?" for _ in slug_group)
            clauses.append(
                "EXISTS (SELECT 1 FROM asset_labels al "
                "JOIN labels l ON l.id = al.label_id "
                "WHERE al.asset_id = a.id "
                f"AND l.slug IN ({placeholders}))"
            )
            params.extend(slug_group)
        if search_text:
            terms = [term for term in re.findall(r"[a-z0-9]+", search_text.lower()) if term]
            if terms:
                term_clauses: list[str] = []
                for term in terms:
                    like = f"%{term}%"
                    term_clauses.append(
                        "(LOWER(a.title) LIKE ? OR LOWER(a.description) LIKE ? "
                        "OR EXISTS (SELECT 1 FROM asset_tags at2 "
                        "JOIN tags t2 ON t2.id = at2.tag_id "
                        "WHERE at2.asset_id = a.id AND LOWER(t2.name) LIKE ?))"
                    )
                    params.extend([like, like, like])
                clauses.append("(" + " OR ".join(term_clauses) + ")")
        if min_bpm is not None:
            clauses.append("a.bpm >= ?")
            params.append(float(min_bpm))
        if max_bpm is not None:
            clauses.append("a.bpm <= ?")
            params.append(float(max_bpm))
        if orientation == "landscape":
            clauses.append("(a.width >= a.height AND a.width > 0)")
        elif orientation == "portrait":
            clauses.append("(a.height > a.width AND a.height > 0)")
        if min_duration_sec is not None:
            clauses.append("a.duration_sec >= ?")
            params.append(float(min_duration_sec))
        if max_duration_sec is not None:
            clauses.append("a.duration_sec <= ?")
            params.append(float(max_duration_sec))
        excluded = [int(item) for item in exclude_ids] if exclude_ids else []
        if excluded:
            placeholders = ",".join("?" for _ in excluded)
            clauses.append(f"a.id NOT IN ({placeholders})")
            params.extend(excluded)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where, params

    def list_assets(
        self,
        status: AssetStatus | None = None,
        tags: Sequence[str] | None = None,
        limit: int = 100,
        offset: int = 0,
        media_type: MediaType | None = None,
        search_text: str | None = None,
        sort_by: AssetSortBy = "newest",
        min_bpm: float | None = None,
        max_bpm: float | None = None,
        orientation: OrientationFilter = "any",
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
        exclude_ids: Sequence[int] | None = None,
        labels: Sequence[str] | None = None,
        include_sublabels: bool = True,
    ) -> list[AssetRecord]:
        normalized_tags = _normalize_tags(list(tags)) if tags else []
        if limit < 0 or offset < 0:
            raise ValueError("limit e offset devem ser >= 0")
        if media_type is not None and media_type not in _MEDIA_TYPES:
            raise ValueError(f"media_type inválido: {media_type!r}")
        if sort_by not in _ASSET_SORT_ORDERS:
            raise ValueError(f"sort_by inválido: {sort_by!r}")
        if min_bpm is not None and max_bpm is not None and float(min_bpm) > float(max_bpm):
            raise ValueError("min_bpm deve ser <= max_bpm")
        where, params = self._asset_where(
            status,
            normalized_tags,
            media_type,
            search_text,
            min_bpm,
            max_bpm,
            orientation=orientation,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
            exclude_ids=exclude_ids,
            labels=labels,
            include_sublabels=include_sublabels,
        )
        query = (
            "SELECT a.* FROM assets a "
            f"{where} ORDER BY {_ASSET_SORT_ORDERS[sort_by]} LIMIT ? OFFSET ?"
        )
        params.extend([int(limit), int(offset)])
        with closing(self._connect()) as conn:
            rows = conn.execute(query, params).fetchall()
            if not rows:
                return []
            row_ids = [int(r["id"]) for r in rows]
            tags_by_asset = self._tags_for(conn, row_ids)
            labels_by_asset = self._labels_for(conn, row_ids)
            return [
                self._row_to_record(
                    row,
                    tags_by_asset[int(row["id"])],
                    labels_by_asset[int(row["id"])],
                )
                for row in rows
            ]

    def count_assets(
        self,
        status: AssetStatus | None = None,
        media_type: MediaType | None = None,
        tags: Sequence[str] | None = None,
        search_text: str | None = None,
        orientation: OrientationFilter = "any",
        min_duration_sec: float | None = None,
        max_duration_sec: float | None = None,
        exclude_ids: Sequence[int] | None = None,
        labels: Sequence[str] | None = None,
        include_sublabels: bool = True,
    ) -> int:
        if media_type is not None and media_type not in _MEDIA_TYPES:
            raise ValueError(f"media_type inválido: {media_type!r}")
        normalized_tags = _normalize_tags(list(tags)) if tags else []
        where, params = self._asset_where(
            status,
            normalized_tags,
            media_type,
            search_text,
            None,
            None,
            orientation=orientation,
            min_duration_sec=min_duration_sec,
            max_duration_sec=max_duration_sec,
            exclude_ids=exclude_ids,
            labels=labels,
            include_sublabels=include_sublabels,
        )
        with closing(self._connect()) as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS total FROM assets a {where}", params
            ).fetchone()
        return int(row["total"]) if row is not None else 0

    def update_metadata(
        self,
        asset_id: int,
        *,
        title: str | None = None,
        description: str | None = None,
        bpm: float | None = None,
        musical_key: str | None = None,
        peak_offset_sec: float | None = None,
        creator: str | None = None,
        license: str | None = None,
        license_version: str | None = None,
        attribution_required: bool | None = None,
    ) -> AssetRecord:
        canonical_bpm = _canonical_bpm(bpm) if bpm is not None else None
        canonical_peak = _canonical_peak_offset(peak_offset_sec)
        updates: dict[str, object] = {}
        if title is not None:
            updates["title"] = title
        if description is not None:
            updates["description"] = description
        if canonical_bpm is not None:
            updates["bpm"] = canonical_bpm
        if musical_key is not None:
            updates["musical_key"] = musical_key
        if canonical_peak is not None:
            updates["peak_offset_sec"] = canonical_peak
        if creator is not None:
            updates["creator"] = creator
        if license is not None:
            updates["license"] = license
        if license_version is not None:
            updates["license_version"] = license_version
        if attribution_required is not None:
            updates["attribution_required"] = 1 if attribution_required else 0
        with closing(self._connect()) as conn, conn:
            self._require(conn, int(asset_id))
            if updates:
                assignments = ", ".join(f"{column} = ?" for column in updates)
                conn.execute(
                    f"UPDATE assets SET {assignments} WHERE id = ?",
                    [*updates.values(), int(asset_id)],
                )
        record = self.get_asset(int(asset_id))
        if record is None:
            raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
        return record

    def batch_update_tags(
        self,
        asset_ids: Sequence[int],
        add_tags: Sequence[str] = (),
        remove_tags: Sequence[str] = (),
    ) -> dict[str, list[int]]:
        add_normalized = _normalize_tags(list(add_tags))
        remove_normalized = _normalize_tags(list(remove_tags))
        ordered_ids = list(dict.fromkeys(int(item) for item in asset_ids))
        updated: list[int] = []
        missing: list[int] = []
        with closing(self._connect()) as conn, conn:
            for asset_id in ordered_ids:
                row = conn.execute(
                    "SELECT id FROM assets WHERE id = ?", (asset_id,)
                ).fetchone()
                if row is None:
                    missing.append(asset_id)
                    continue
                if add_normalized:
                    self._insert_tags(conn, asset_id, add_normalized)
                if remove_normalized:
                    placeholders = ",".join("?" for _ in remove_normalized)
                    conn.execute(
                        "DELETE FROM asset_tags WHERE asset_id = ? AND tag_id IN "
                        f"(SELECT id FROM tags WHERE name IN ({placeholders}))",
                        [asset_id, *remove_normalized],
                    )
                updated.append(asset_id)
        return {"updated": updated, "missing": missing}

    def get_stats(self, top_n: int = 15) -> LibraryStats:
        if int(top_n) < 0:
            raise ValueError("top_n deve ser >= 0")
        by_media_type: dict[str, int] = {name: 0 for name in _MEDIA_TYPES}
        by_status: dict[str, int] = {"inbox": 0, "approved": 0, "rejected": 0}
        with closing(self._connect()) as conn:
            total_row = conn.execute("SELECT COUNT(*) AS total FROM assets").fetchone()
            total_assets = int(total_row["total"]) if total_row is not None else 0
            for row in conn.execute(
                "SELECT media_type, COUNT(*) AS total FROM assets GROUP BY media_type"
            ).fetchall():
                by_media_type[str(row["media_type"])] = int(row["total"])
            for row in conn.execute(
                "SELECT status, COUNT(*) AS total FROM assets GROUP BY status"
            ).fetchall():
                by_status[str(row["status"])] = int(row["total"])

            def top_by_prefix(prefix: str) -> list[tuple[str, int]]:
                if int(top_n) == 0:
                    return []
                rows = conn.execute(
                    "SELECT t.name AS name, COUNT(*) AS total "
                    "FROM tags t JOIN asset_tags at ON at.tag_id = t.id "
                    "WHERE t.name LIKE ? GROUP BY t.name "
                    "ORDER BY total DESC, t.name ASC LIMIT ?",
                    (f"{prefix}:%", int(top_n)),
                ).fetchall()
                return [(str(row["name"]), int(row["total"])) for row in rows]

            return LibraryStats(
                total_assets=total_assets,
                by_media_type=by_media_type,
                by_status=by_status,
                top_entities=top_by_prefix("ent"),
                top_moods=top_by_prefix("mood"),
                top_sfx_tags=top_by_prefix("sfx"),
            )

    def set_status(self, asset_id: int, status: AssetStatus) -> AssetRecord:
        if status not in ("inbox", "approved", "rejected"):
            raise ValueError(f"status inválido: {status!r}")
        with closing(self._connect()) as conn, conn:
            self._require(conn, asset_id)
            conn.execute(
                "UPDATE assets SET status = ? WHERE id = ?", (status, asset_id)
            )
        record = self.get_asset(asset_id)
        if record is None:
            raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
        return record

    def replace_tags(self, asset_id: int, tags: Sequence[str]) -> AssetRecord:
        normalized = _normalize_tags(list(tags))
        with closing(self._connect()) as conn, conn:
            self._require(conn, asset_id)
            conn.execute("DELETE FROM asset_tags WHERE asset_id = ?", (asset_id,))
            self._insert_tags(conn, asset_id, normalized)
        record = self.get_asset(asset_id)
        if record is None:
            raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
        return record

    def copy_tags_between_assets(
        self,
        source_asset_id: int,
        target_asset_ids: Sequence[int],
        *,
        mode: Literal["merge", "replace"] = "merge",
        include_labels: bool = False,
    ) -> list[AssetRecord]:
        """Propaga tags (e opcionalmente labels) sem alterar metadados dos alvos."""
        if mode not in ("merge", "replace"):
            raise ValueError(f"mode inválido: {mode!r}")
        source_id = int(source_asset_id)
        ordered_targets = [
            int(item)
            for item in dict.fromkeys(int(value) for value in target_asset_ids)
            if int(item) != source_id
        ]
        with closing(self._connect()) as conn, conn:
            source_row = conn.execute(
                "SELECT id FROM assets WHERE id = ?", (source_id,)
            ).fetchone()
            if source_row is None:
                raise ValueError(
                    f"asset de origem não encontrado: {source_asset_id}"
                )
            source_tags = self._tags_for(conn, [source_id])[source_id]
            source_labels = self._labels_for(conn, [source_id])[source_id]
            label_links = (
                self._label_ids_for_slugs(conn, source_labels)
                if include_labels and source_labels
                else []
            )
            for target_id in ordered_targets:
                self._require(conn, target_id)
                if mode == "replace":
                    conn.execute(
                        "DELETE FROM asset_tags WHERE asset_id = ?",
                        (target_id,),
                    )
                if source_tags:
                    self._insert_tags(conn, target_id, source_tags)
                if include_labels:
                    if mode == "replace":
                        conn.execute(
                            "DELETE FROM asset_labels WHERE asset_id = ?",
                            (target_id,),
                        )
                    for _slug, label_id in label_links:
                        conn.execute(
                            "INSERT OR IGNORE INTO asset_labels "
                            "(asset_id, label_id) VALUES (?, ?)",
                            (target_id, label_id),
                        )
        records = self.get_assets_by_ids(ordered_targets)
        return [
            records[target_id]
            for target_id in ordered_targets
            if target_id in records
        ]

    def mark_used(
        self, asset_id: int, used_at: datetime | None = None
    ) -> AssetRecord:
        moment = used_at or _now_utc()
        with closing(self._connect()) as conn, conn:
            self._require(conn, asset_id)
            conn.execute(
                "UPDATE assets SET last_used_at = ?, use_count = use_count + 1 "
                "WHERE id = ?",
                (_format_dt(moment), asset_id),
            )
        record = self.get_asset(asset_id)
        if record is None:
            raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
        return record

    def upsert_embedding(
        self, asset_id: int, model_id: str, vector: bytes, dim: int
    ) -> None:
        if not model_id.strip():
            raise ValueError("model_id não pode ser vazio")
        if dim < 1:
            raise ValueError("dim deve ser >= 1")
        if not vector:
            raise ValueError("vector não pode ser vazio")
        with closing(self._connect()) as conn, conn:
            self._require(conn, asset_id)
            conn.execute(
                "INSERT INTO embeddings (asset_id, model_id, dim, vector) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(asset_id) DO UPDATE SET model_id = excluded.model_id, "
                "dim = excluded.dim, vector = excluded.vector",
                (asset_id, model_id, int(dim), bytes(vector)),
            )

    def load_embeddings(
        self,
        status: AssetStatus | None = "approved",
        tags: Sequence[str] | None = None,
        media_type: MediaType | None = None,
    ) -> list[EmbeddingRow]:
        normalized_tags = _normalize_tags(list(tags)) if tags else []
        if media_type is not None and media_type not in _MEDIA_TYPES:
            raise ValueError(f"media_type inválido: {media_type!r}")
        clauses: list[str] = []
        params: list[object] = []
        if status is not None:
            clauses.append("a.status = ?")
            params.append(status)
        if media_type is not None:
            clauses.append("a.media_type = ?")
            params.append(media_type)
        for tag in normalized_tags:
            clauses.append(
                "EXISTS (SELECT 1 FROM asset_tags at JOIN tags t ON t.id = at.tag_id "
                "WHERE at.asset_id = a.id AND t.name = ?)"
            )
            params.append(tag)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = (
            "SELECT e.asset_id, e.model_id, e.dim, e.vector, a.last_used_at "
            "FROM embeddings e JOIN assets a ON a.id = e.asset_id "
            f"{where} ORDER BY e.asset_id"
        )
        with closing(self._connect()) as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            EmbeddingRow(
                asset_id=int(row["asset_id"]),
                model_id=str(row["model_id"]),
                dim=int(row["dim"]),
                vector=bytes(row["vector"]),
                last_used_at=_parse_dt(
                    str(row["last_used_at"]) if row["last_used_at"] is not None else None
                ),
            )
            for row in rows
        ]

    def list_dhashes(
        self,
        media_type: MediaType = "video",
        statuses: Sequence[AssetStatus] = ("inbox", "approved"),
    ) -> list[tuple[int, int]]:
        """Pares ``(asset_id, dhash_int)`` com hash persistido nos status dados."""
        if media_type not in _MEDIA_TYPES:
            raise ValueError(f"media_type inválido: {media_type!r}")
        status_list = list(statuses)
        for status in status_list:
            if status not in ("inbox", "approved", "rejected"):
                raise ValueError(f"status inválido: {status!r}")
        if not status_list:
            return []
        placeholders = ",".join("?" for _ in status_list)
        query = (
            "SELECT id, dhash FROM assets WHERE media_type = ? "
            f"AND status IN ({placeholders}) AND dhash IS NOT NULL ORDER BY id"
        )
        with closing(self._connect()) as conn:
            rows = conn.execute(query, [media_type, *status_list]).fetchall()
        return [(int(row["id"]), parse_dhash(str(row["dhash"]))) for row in rows]

    def update_dhash(self, asset_id: int, dhash_hex: str) -> AssetRecord:
        """Grava o dHash canônico de um asset existente."""
        canonical = format_dhash(parse_dhash(dhash_hex))
        with closing(self._connect()) as conn, conn:
            self._require(conn, int(asset_id))
            conn.execute(
                "UPDATE assets SET dhash = ? WHERE id = ?", (canonical, int(asset_id))
            )
        record = self.get_asset(int(asset_id))
        if record is None:
            raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
        return record

    def search_assets_by_text(
        self,
        query: str,
        media_type: MediaType = "sfx",
        status: AssetStatus = "approved",
        tags: Sequence[str] | None = None,
        limit: int = 20,
    ) -> list[AssetRecord]:
        """Busca textual case-insensitive em título, descrição e tags."""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("query de busca textual não pode ser vazia")
        if media_type not in _MEDIA_TYPES:
            raise ValueError(f"media_type inválido: {media_type!r}")
        if limit < 0:
            raise ValueError("limit deve ser >= 0")
        if limit == 0:
            return []
        terms = [term for term in re.findall(r"[a-z0-9]+", query.lower()) if term]
        if not terms:
            return []
        candidates = self.list_assets(
            status=status,
            tags=list(tags) if tags else None,
            limit=100000,
            media_type=media_type,
        )
        results: list[AssetRecord] = []
        for asset in candidates:
            haystacks = [
                asset.title.lower(),
                asset.description.lower(),
                *(tag.lower() for tag in asset.tags),
            ]
            if any(term in haystack for term in terms for haystack in haystacks):
                results.append(asset)
            if len(results) >= int(limit):
                break
        return results

    def list_all_tags(self) -> list[str]:
        """Todas as tags cadastradas, ordenadas (apoio a ``list_entities``)."""
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT name FROM tags ORDER BY name").fetchall()
        return [str(row["name"]) for row in rows]

    def delete_asset(self, asset_id: int) -> bool:
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
            deleted = cursor.rowcount
        return deleted > 0

    # -- labels (pastas) --------------------------------------------------

    @staticmethod
    def _label_record(
        row: sqlite3.Row,
        asset_count: int = 0,
        full_path: str = "",
    ) -> LabelRecord:
        keys = set(row.keys())
        parent_value = row["parent_slug"] if "parent_slug" in keys else None
        slug = str(row["slug"])
        parent_slug = str(parent_value) if parent_value else None
        return LabelRecord(
            id=int(row["id"]),
            slug=slug,
            name=str(row["name"]),
            color=str(row["color"]),
            description=str(row["description"] or ""),
            parent_slug=parent_slug,
            full_path=full_path or slug,
            created_at=_parse_dt(str(row["created_at"])) or _now_utc(),
            asset_count=int(asset_count),
        )

    @staticmethod
    def _labels_parent_map(conn: sqlite3.Connection) -> dict[str, str | None]:
        rows = conn.execute("SELECT slug, parent_slug FROM labels").fetchall()
        return {
            str(row["slug"]): (
                str(row["parent_slug"]) if row["parent_slug"] else None
            )
            for row in rows
        }

    @staticmethod
    def _build_label_path(
        slug: str, parent_map: Mapping[str, str | None]
    ) -> str:
        chain: list[str] = []
        current: str | None = slug
        seen: set[str] = set()
        while current and current not in seen:
            seen.add(current)
            chain.append(current)
            current = parent_map.get(current)
        chain.reverse()
        return "/".join(chain)

    def _validate_label_parent(
        self,
        conn: sqlite3.Connection,
        slug: str,
        parent_slug: str | None,
    ) -> str | None:
        if parent_slug is None:
            return None
        clean_parent = str(parent_slug).strip()
        if not clean_parent:
            return None
        if clean_parent == slug:
            raise ValueError("ciclo detectado em sublabels")
        row = conn.execute(
            "SELECT slug FROM labels WHERE slug = ?", (clean_parent,)
        ).fetchone()
        if row is None:
            raise ValueError(f"label pai não encontrada: {parent_slug!r}")
        current: str | None = clean_parent
        seen: set[str] = set()
        while current:
            if current == slug or current in seen:
                raise ValueError("ciclo detectado em sublabels")
            seen.add(current)
            parent_row = conn.execute(
                "SELECT parent_slug FROM labels WHERE slug = ?", (current,)
            ).fetchone()
            if parent_row is None:
                break
            parent_value = parent_row["parent_slug"]
            current = str(parent_value).strip() if parent_value else None
        return clean_parent

    def _label_descendant_slugs(self, root_slug: str) -> list[str]:
        with closing(self._connect()) as conn:
            rows = self._labels_parent_map(conn)
        children: dict[str, list[str]] = {}
        for slug, parent in rows.items():
            if parent:
                children.setdefault(parent, []).append(slug)
        result: list[str] = [root_slug]
        seen: set[str] = {root_slug}
        queue: list[str] = [root_slug]
        while queue:
            current = queue.pop(0)
            for child in sorted(children.get(current, [])):
                if child in seen:
                    continue
                seen.add(child)
                result.append(child)
                queue.append(child)
        return result

    def create_label(
        self,
        name: str,
        color: str = "#4f8cff",
        description: str = "",
        slug: str | None = None,
        parent_slug: str | None = None,
    ) -> LabelRecord:
        """Cria uma label (pasta); slug duplicado/inválido → ``ValueError``."""
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("nome da label não pode ser vazio")
        clean_slug = _ascii_slug(slug if slug is not None else clean_name)
        if not clean_slug or not _SLUG_RE.match(clean_slug):
            raise ValueError(f"slug de label inválido: {slug!r}")
        clean_color = str(color or "#4f8cff").strip()
        if not _COLOR_HEX_RE.match(clean_color):
            raise ValueError(
                f"cor inválida: {color!r} (esperado #RRGGBB)"
            )
        clean_color = clean_color.lower()
        now = _format_dt(_now_utc())
        with closing(self._connect()) as conn, conn:
            existing = conn.execute(
                "SELECT id FROM labels WHERE slug = ?", (clean_slug,)
            ).fetchone()
            if existing is not None:
                raise ValueError(f"label já existe: {clean_slug!r}")
            clean_parent = self._validate_label_parent(
                conn, clean_slug, parent_slug
            )
            cursor = conn.execute(
                "INSERT INTO labels "
                "(slug, name, color, description, parent_slug, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    clean_slug,
                    clean_name,
                    clean_color,
                    str(description or ""),
                    clean_parent,
                    now,
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("falha ao obter id da label inserida")
            row = conn.execute(
                "SELECT * FROM labels WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            if row is None:
                raise RuntimeError("falha ao carregar label inserida")
            parent_map = self._labels_parent_map(conn)
            return self._label_record(
                row,
                0,
                self._build_label_path(clean_slug, parent_map),
            )

    def list_labels(self) -> list[LabelRecord]:
        """Lista labels com ``asset_count``, ordenadas por slug."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT l.*, COUNT(al.asset_id) AS asset_count "
                "FROM labels l LEFT JOIN asset_labels al ON al.label_id = l.id "
                "GROUP BY l.id ORDER BY l.slug ASC"
            ).fetchall()
            parent_map = self._labels_parent_map(conn)
        return [
            self._label_record(
                row,
                int(row["asset_count"] or 0),
                self._build_label_path(str(row["slug"]), parent_map),
            )
            for row in rows
        ]

    def update_label(
        self,
        slug: str,
        name: str | None = None,
        color: str | None = None,
        description: str | None = None,
        parent_slug: str | None | object = _UNSET,
    ) -> LabelRecord:
        clean_slug = str(slug or "").strip()
        updates: dict[str, object] = {}
        if name is not None:
            clean_name = str(name).strip()
            if not clean_name:
                raise ValueError("nome da label não pode ser vazio")
            updates["name"] = clean_name
        if color is not None:
            clean_color = str(color).strip()
            if not _COLOR_HEX_RE.match(clean_color):
                raise ValueError(
                    f"cor inválida: {color!r} (esperado #RRGGBB)"
                )
            updates["color"] = clean_color.lower()
        if description is not None:
            updates["description"] = str(description)
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT * FROM labels WHERE slug = ?", (clean_slug,)
            ).fetchone()
            if row is None:
                raise ValueError(f"label não encontrada: {slug!r}")
            if parent_slug is not _UNSET:
                raw_parent = (
                    str(parent_slug)
                    if isinstance(parent_slug, str)
                    else None
                )
                updates["parent_slug"] = self._validate_label_parent(
                    conn, clean_slug, raw_parent
                )
            if updates:
                assignments = ", ".join(f"{column} = ?" for column in updates)
                conn.execute(
                    f"UPDATE labels SET {assignments} WHERE id = ?",
                    [*updates.values(), int(row["id"])],
                )
            count_row = conn.execute(
                "SELECT COUNT(*) AS total FROM asset_labels WHERE label_id = ?",
                (int(row["id"]),),
            ).fetchone()
            updated_row = conn.execute(
                "SELECT * FROM labels WHERE id = ?", (int(row["id"]),)
            ).fetchone()
            if updated_row is None:
                raise ValueError(f"label não encontrada: {slug!r}")
            count = int(count_row["total"]) if count_row is not None else 0
            parent_map = self._labels_parent_map(conn)
            return self._label_record(
                updated_row,
                count,
                self._build_label_path(clean_slug, parent_map),
            )

    def delete_label(self, slug: str) -> bool:
        clean_slug = str(slug or "").strip()
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT parent_slug FROM labels WHERE slug = ?", (clean_slug,)
            ).fetchone()
            if row is None:
                return False
            parent = row["parent_slug"]
            conn.execute(
                "UPDATE labels SET parent_slug = ? WHERE parent_slug = ?",
                (parent if parent else None, clean_slug),
            )
            cursor = conn.execute(
                "DELETE FROM labels WHERE slug = ?", (clean_slug,)
            )
            deleted = cursor.rowcount
        return deleted > 0

    def set_asset_labels(
        self, asset_id: int, label_slugs: Sequence[str]
    ) -> AssetRecord:
        with closing(self._connect()) as conn, conn:
            self._require(conn, int(asset_id))
            links = self._label_ids_for_slugs(conn, label_slugs)
            conn.execute(
                "DELETE FROM asset_labels WHERE asset_id = ?", (int(asset_id),)
            )
            for _slug, label_id in links:
                conn.execute(
                    "INSERT OR IGNORE INTO asset_labels (asset_id, label_id) "
                    "VALUES (?, ?)",
                    (int(asset_id), label_id),
                )
        record = self.get_asset(int(asset_id))
        if record is None:
            raise AssetNotFoundError(f"asset não encontrado: {asset_id}")
        return record

    def batch_update_labels(
        self,
        asset_ids: Sequence[int],
        add_labels: Sequence[str] = (),
        remove_labels: Sequence[str] = (),
    ) -> BatchUpdateResult:
        ordered_ids = list(dict.fromkeys(int(item) for item in asset_ids))
        updated: list[int] = []
        missing: list[int] = []
        with closing(self._connect()) as conn, conn:
            add_links = self._label_ids_for_slugs(conn, add_labels)
            remove_links = self._label_ids_for_slugs(conn, remove_labels)
            for asset_id in ordered_ids:
                row = conn.execute(
                    "SELECT id FROM assets WHERE id = ?", (asset_id,)
                ).fetchone()
                if row is None:
                    missing.append(asset_id)
                    continue
                for _slug, label_id in add_links:
                    conn.execute(
                        "INSERT OR IGNORE INTO asset_labels (asset_id, label_id) "
                        "VALUES (?, ?)",
                        (asset_id, label_id),
                    )
                for _slug, label_id in remove_links:
                    conn.execute(
                        "DELETE FROM asset_labels "
                        "WHERE asset_id = ? AND label_id = ?",
                        (asset_id, label_id),
                    )
                updated.append(asset_id)
        return BatchUpdateResult(updated=updated, missing=missing)

    # -- tags separadas por media_type -----------------------------------

    @staticmethod
    def _validate_media_type_filter(
        media_type: MediaType | None,
    ) -> None:
        if media_type is not None and media_type not in _MEDIA_TYPES:
            raise ValueError(f"media_type inválido: {media_type!r}")

    def list_tags_by_media_type(
        self, media_type: MediaType | None = None
    ) -> list[dict[str, object]]:
        """Agrega tags por ``media_type`` (autocomplete/gestão na UI)."""
        self._validate_media_type_filter(media_type)
        clauses: list[str] = []
        params: list[object] = []
        if media_type is not None:
            clauses.append("a.media_type = ?")
            params.append(media_type)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = (
            "SELECT t.name AS tag, COUNT(DISTINCT at.asset_id) AS total, "
            "a.media_type AS media_type "
            "FROM tags t JOIN asset_tags at ON at.tag_id = t.id "
            "JOIN assets a ON a.id = at.asset_id "
            f"{where} GROUP BY t.name, a.media_type "
            "ORDER BY a.media_type ASC, t.name ASC"
        )
        with closing(self._connect()) as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                "tag": str(row["tag"]),
                "count": int(row["total"]),
                "media_type": str(row["media_type"]),
            }
            for row in rows
        ]

    def list_related_tags(
        self,
        media_type: MediaType,
        current_tags: Sequence[str] = (),
        limit: int = 24,
    ) -> list[dict[str, object]]:
        """Lista tags co-ocorrentes (e complementares) na mesma classe de asset."""
        self._validate_media_type_filter(media_type)
        if int(limit) < 0:
            raise ValueError("limit deve ser >= 0")
        if int(limit) == 0:
            return []
        cleaned_current: list[str] = []
        for raw_tag in current_tags:
            text = str(raw_tag or "").strip()
            if not text:
                continue
            normalized = normalize_tag(text)
            if normalized not in cleaned_current:
                cleaned_current.append(normalized)
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT at.asset_id AS asset_id, t.name AS tag "
                "FROM asset_tags at "
                "JOIN tags t ON t.id = at.tag_id "
                "JOIN assets a ON a.id = at.asset_id "
                "WHERE a.media_type = ?",
                (media_type,),
            ).fetchall()
        assets_by_tag: dict[str, set[int]] = {}
        for row in rows:
            tag = str(row["tag"])
            asset_id = int(row["asset_id"])
            assets_by_tag.setdefault(tag, set()).add(asset_id)
        if not assets_by_tag:
            return []
        current_set = set(cleaned_current)
        related_asset_ids: set[int] = set()
        for tag in current_set:
            related_asset_ids.update(assets_by_tag.get(tag, set()))
        scored: list[tuple[int, int, str]] = []
        for tag, asset_ids in assets_by_tag.items():
            if tag in current_set:
                continue
            total_count = len(asset_ids)
            co_count = (
                len(asset_ids & related_asset_ids)
                if current_set and related_asset_ids
                else 0
            )
            scored.append((co_count, total_count, tag))
        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        return [
            {
                "tag": tag,
                "count": total_count,
                "related_score": co_count,
                "prefix": tag.split(":", 1)[0] if ":" in tag else "",
                "media_type": str(media_type),
            }
            for co_count, total_count, tag in scored[: int(limit)]
        ]

    def rename_tag(
        self,
        old_tag: str,
        new_tag: str,
        media_type: MediaType | None = None,
    ) -> int:
        old_norm = normalize_tag(old_tag)
        new_norm = normalize_tag(new_tag)
        self._validate_media_type_filter(media_type)
        if old_norm == new_norm:
            return 0
        with closing(self._connect()) as conn, conn:
            old_row = conn.execute(
                "SELECT id FROM tags WHERE name = ?", (old_norm,)
            ).fetchone()
            if old_row is None:
                return 0
            old_id = int(old_row["id"])
            clauses = ["at.tag_id = ?"]
            params: list[object] = [old_id]
            if media_type is not None:
                clauses.append("a.media_type = ?")
                params.append(media_type)
            rows = conn.execute(
                "SELECT at.asset_id AS asset_id FROM asset_tags at "
                "JOIN assets a ON a.id = at.asset_id "
                f"WHERE {' AND '.join(clauses)}",
                params,
            ).fetchall()
            target_ids = [int(row["asset_id"]) for row in rows]
            if not target_ids:
                return 0
            conn.execute(
                "INSERT OR IGNORE INTO tags (name) VALUES (?)", (new_norm,)
            )
            new_row = conn.execute(
                "SELECT id FROM tags WHERE name = ?", (new_norm,)
            ).fetchone()
            if new_row is None:
                raise RuntimeError(f"falha ao inserir tag {new_norm!r}")
            new_id = int(new_row["id"])
            for asset_id in target_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO asset_tags (asset_id, tag_id) "
                    "VALUES (?, ?)",
                    (asset_id, new_id),
                )
                conn.execute(
                    "DELETE FROM asset_tags WHERE asset_id = ? AND tag_id = ?",
                    (asset_id, old_id),
                )
            conn.execute(
                "DELETE FROM tags WHERE id = ? AND NOT EXISTS "
                "(SELECT 1 FROM asset_tags WHERE tag_id = ?)",
                (old_id, old_id),
            )
            return len(target_ids)

    def delete_tag(
        self, tag: str, media_type: MediaType | None = None
    ) -> int:
        normalized = normalize_tag(tag)
        self._validate_media_type_filter(media_type)
        with closing(self._connect()) as conn, conn:
            tag_row = conn.execute(
                "SELECT id FROM tags WHERE name = ?", (normalized,)
            ).fetchone()
            if tag_row is None:
                return 0
            tag_id = int(tag_row["id"])
            if media_type is None:
                cursor = conn.execute(
                    "DELETE FROM asset_tags WHERE tag_id = ?", (tag_id,)
                )
            else:
                cursor = conn.execute(
                    "DELETE FROM asset_tags WHERE tag_id = ? AND asset_id IN "
                    "(SELECT id FROM assets WHERE media_type = ?)",
                    (tag_id, media_type),
                )
            removed = int(cursor.rowcount or 0)
            conn.execute(
                "DELETE FROM tags WHERE id = ? AND NOT EXISTS "
                "(SELECT 1 FROM asset_tags WHERE tag_id = ?)",
                (tag_id, tag_id),
            )
            return removed

    # -- templates HTML gerenciados --------------------------------------

    @staticmethod
    def _html_template_record(row: sqlite3.Row) -> HtmlTemplateRecord:
        return HtmlTemplateRecord(
            id=int(row["id"]),
            slug=str(row["slug"]),
            name=str(row["name"]),
            description=str(row["description"] or ""),
            file_path=Path(str(row["file_path"])),
            sample_data=_parse_json_dict(row["sample_data_json"]),
            default_duration_sec=float(row["default_duration_sec"]),
            tags=_parse_json_str_list(row["tags_json"]),
            labels=_parse_json_str_list(row["labels_json"]),
            created_at=_parse_dt(str(row["created_at"])) or _now_utc(),
            updated_at=_parse_dt(str(row["updated_at"])) or _now_utc(),
        )

    def create_html_template(
        self,
        name: str,
        file_path: Path | str | None = None,
        *,
        description: str = "",
        slug: str | None = None,
        sample_data: Mapping[str, object] | None = None,
        default_duration_sec: float = 5.0,
        tags: Sequence[str] = (),
        labels: Sequence[str] = (),
        html_content: str | None = None,
        templates_dir: Path | None = None,
    ) -> HtmlTemplateRecord:
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("nome do template não pode ser vazio")
        clean_slug = _ascii_slug(slug if slug is not None else clean_name)
        if not clean_slug or not _SLUG_RE.match(clean_slug):
            raise ValueError(f"slug de template inválido: {slug!r}")
        if float(default_duration_sec) <= 0:
            raise ValueError("default_duration_sec deve ser > 0")
        normalized_tags = _normalize_tags(list(tags))
        clean_labels = list(
            dict.fromkeys(str(label).strip() for label in labels if str(label).strip())
        )
        sample_payload = dict(sample_data or {})
        resolved_path: Path
        if file_path is not None:
            resolved_path = Path(file_path)
            if html_content is not None:
                resolved_path.parent.mkdir(parents=True, exist_ok=True)
                resolved_path.write_text(html_content, encoding="utf-8")
        elif html_content is not None:
            base = (
                Path(templates_dir)
                if templates_dir is not None
                else Path("data") / "templates"
            )
            resolved_path = base / f"{clean_slug}.html"
            resolved_path.parent.mkdir(parents=True, exist_ok=True)
            resolved_path.write_text(html_content, encoding="utf-8")
        else:
            raise ValueError("file_path ou html_content é obrigatório")
        sample_json = json.dumps(
            sample_payload, ensure_ascii=False, sort_keys=True
        )
        tags_json = json.dumps(normalized_tags, ensure_ascii=False)
        labels_json = json.dumps(clean_labels, ensure_ascii=False)
        now = _format_dt(_now_utc())
        with closing(self._connect()) as conn, conn:
            existing = conn.execute(
                "SELECT id FROM html_templates WHERE slug = ?", (clean_slug,)
            ).fetchone()
            if existing is not None:
                raise ValueError(f"template já existe: {clean_slug!r}")
            cursor = conn.execute(
                "INSERT INTO html_templates (slug, name, description, file_path, "
                "sample_data_json, default_duration_sec, tags_json, labels_json, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    clean_slug,
                    clean_name,
                    str(description or ""),
                    str(resolved_path),
                    sample_json,
                    float(default_duration_sec),
                    tags_json,
                    labels_json,
                    now,
                    now,
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("falha ao obter id do template inserido")
            row = conn.execute(
                "SELECT * FROM html_templates WHERE id = ?", (cursor.lastrowid,)
            ).fetchone()
            if row is None:
                raise RuntimeError("falha ao carregar template inserido")
            return self._html_template_record(row)

    def get_html_template(
        self, slug_or_id: str | int
    ) -> HtmlTemplateRecord | None:
        with closing(self._connect()) as conn:
            row: sqlite3.Row | None = None
            if isinstance(slug_or_id, int) and not isinstance(slug_or_id, bool):
                row = conn.execute(
                    "SELECT * FROM html_templates WHERE id = ?", (slug_or_id,)
                ).fetchone()
            else:
                text = str(slug_or_id).strip()
                row = conn.execute(
                    "SELECT * FROM html_templates WHERE slug = ?", (text,)
                ).fetchone()
                if row is None and text.isdigit():
                    row = conn.execute(
                        "SELECT * FROM html_templates WHERE id = ?", (int(text),)
                    ).fetchone()
            return self._html_template_record(row) if row is not None else None

    def list_html_templates(self) -> list[HtmlTemplateRecord]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM html_templates ORDER BY name COLLATE NOCASE ASC, slug ASC"
            ).fetchall()
        return [self._html_template_record(row) for row in rows]

    def update_html_template(
        self,
        slug_or_id: str | int,
        *,
        name: str | None = None,
        description: str | None = None,
        file_path: Path | str | None = None,
        sample_data: Mapping[str, object] | None = None,
        default_duration_sec: float | None = None,
        tags: Sequence[str] | None = None,
        labels: Sequence[str] | None = None,
        html_content: str | None = None,
    ) -> HtmlTemplateRecord:
        existing = self.get_html_template(slug_or_id)
        if existing is None:
            raise ValueError(f"template não encontrado: {slug_or_id!r}")
        updates: dict[str, object] = {}
        if name is not None:
            clean_name = str(name).strip()
            if not clean_name:
                raise ValueError("nome do template não pode ser vazio")
            updates["name"] = clean_name
        if description is not None:
            updates["description"] = str(description)
        if file_path is not None:
            updates["file_path"] = str(Path(file_path))
        if sample_data is not None:
            updates["sample_data_json"] = json.dumps(
                dict(sample_data), ensure_ascii=False, sort_keys=True
            )
        if default_duration_sec is not None:
            if float(default_duration_sec) <= 0:
                raise ValueError("default_duration_sec deve ser > 0")
            updates["default_duration_sec"] = float(default_duration_sec)
        if tags is not None:
            updates["tags_json"] = json.dumps(
                _normalize_tags(list(tags)), ensure_ascii=False
            )
        if labels is not None:
            clean_labels = list(
                dict.fromkeys(
                    str(label).strip()
                    for label in labels
                    if str(label).strip()
                )
            )
            updates["labels_json"] = json.dumps(clean_labels, ensure_ascii=False)
        if html_content is not None:
            target_path = Path(
                str(updates.get("file_path", existing.file_path))
            )
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(html_content, encoding="utf-8")
        updates["updated_at"] = _format_dt(_now_utc())
        with closing(self._connect()) as conn, conn:
            assignments = ", ".join(f"{column} = ?" for column in updates)
            conn.execute(
                f"UPDATE html_templates SET {assignments} WHERE id = ?",
                [*updates.values(), existing.id],
            )
        updated = self.get_html_template(existing.id)
        if updated is None:
            raise ValueError(f"template não encontrado: {slug_or_id!r}")
        return updated

    def delete_html_template(self, slug_or_id: str | int) -> bool:
        existing = self.get_html_template(slug_or_id)
        if existing is None:
            return False
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "DELETE FROM html_templates WHERE id = ?", (existing.id,)
            )
            deleted = cursor.rowcount
        return deleted > 0

    # -- receitas customizadas -------------------------------------------

    @staticmethod
    def _recipe_record(row: sqlite3.Row) -> RecipeRecord:
        return RecipeRecord(
            slug=str(row["slug"]),
            name=str(row["name"]),
            description=str(row["description"] or ""),
            target_kind=str(row["target_kind"] or "any"),
            config=_parse_json_dict(row["config_json"]),
            created_at=_parse_dt(str(row["created_at"])) or _now_utc(),
            updated_at=_parse_dt(str(row["updated_at"])) or _now_utc(),
        )

    def save_recipe(
        self,
        slug: str,
        name: str,
        description: str = "",
        target_kind: str = "any",
        config: Mapping[str, object] | BaseModel | None = None,
    ) -> RecipeRecord:
        clean_slug = _ascii_slug(slug)
        if not clean_slug or not _SLUG_RE.match(clean_slug):
            raise ValueError(f"slug de receita inválido: {slug!r}")
        clean_name = str(name or "").strip()
        if not clean_name:
            raise ValueError("nome da receita não pode ser vazio")
        if isinstance(config, BaseModel):
            raw_config = config.model_dump(mode="json")
        elif config is None:
            raw_config = {}
        elif isinstance(config, Mapping):
            raw_config = dict(config)
        else:
            raise ValueError("config da receita deve ser um objeto")
        try:
            config_json = json.dumps(
                raw_config, ensure_ascii=False, sort_keys=True
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"config da receita não serializável: {exc}") from exc
        now = _format_dt(_now_utc())
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO recipes (slug, name, description, target_kind, "
                "config_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(slug) DO UPDATE SET name = excluded.name, "
                "description = excluded.description, "
                "target_kind = excluded.target_kind, "
                "config_json = excluded.config_json, "
                "updated_at = excluded.updated_at",
                (
                    clean_slug,
                    clean_name,
                    str(description or ""),
                    str(target_kind or "any"),
                    config_json,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM recipes WHERE slug = ?", (clean_slug,)
            ).fetchone()
            if row is None:
                raise RuntimeError("falha ao carregar receita salva")
            return self._recipe_record(row)

    def list_custom_recipes(self) -> list[RecipeRecord]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM recipes ORDER BY slug ASC"
            ).fetchall()
        return [self._recipe_record(row) for row in rows]

    def delete_recipe(self, slug: str) -> bool:
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "DELETE FROM recipes WHERE slug = ?",
                (_ascii_slug(slug),),
            )
            deleted = cursor.rowcount
        return deleted > 0

    # -- presets de estilo de cards --------------------------------------

    def save_card_preset(
        self, name: str, style: CardStyleConfig
    ) -> CardPresetRecord:
        """Upsert de preset custom; nome inválido ou built-in → ``ValueError``."""
        clean_name = str(name).strip()
        if not _CARD_PRESET_NAME_RE.match(clean_name):
            raise ValueError(
                f"nome de preset inválido: {name!r}; esperado "
                "^[a-z0-9][a-z0-9_-]{1,39}$"
            )
        if clean_name in CARD_STYLE_PRESETS:
            raise ValueError(
                f"nome colide com preset built-in: {clean_name!r}"
            )
        now = _format_dt(_now_utc())
        style_json = style.model_dump_json()
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO card_presets (name, style_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET "
                "style_json = excluded.style_json, updated_at = excluded.updated_at",
                (clean_name, style_json, now, now),
            )
        return CardPresetRecord(
            name=clean_name,
            style=style,
            builtin=False,
            updated_at=_parse_dt(now),
        )

    def list_card_presets(self) -> list[CardPresetRecord]:
        """Presets custom persistidos, ordenados por nome."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT name, style_json, updated_at FROM card_presets "
                "ORDER BY name"
            ).fetchall()
        return [
            CardPresetRecord(
                name=str(row["name"]),
                style=CardStyleConfig.model_validate_json(
                    str(row["style_json"])
                ),
                builtin=False,
                updated_at=_parse_dt(str(row["updated_at"]) or None),
            )
            for row in rows
        ]

    def delete_card_preset(self, name: str) -> bool:
        """Remove um preset custom; ``False`` se inexistente."""
        if str(name) in CARD_STYLE_PRESETS:
            raise ValueError(
                f"não é possível apagar preset built-in: {name!r}"
            )
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "DELETE FROM card_presets WHERE name = ?", (str(name),)
            )
            deleted = cursor.rowcount
        return deleted > 0


__all__ = [
    "ALLOWED_TAG_PREFIXES",
    "AssetCreate",
    "AssetNotFoundError",
    "AssetRecord",
    "AssetRepository",
    "AssetSortBy",
    "AssetStatus",
    "BatchUpdateResult",
    "CardPresetRecord",
    "DuplicateAssetError",
    "EmbeddingRow",
    "HtmlTemplateRecord",
    "LabelRecord",
    "LibraryStats",
    "MediaType",
    "OrientationFilter",
    "RecipeRecord",
    "coerce_tag",
    "format_dhash",
    "normalize_tag",
    "parse_dhash",
]
