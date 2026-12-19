"""Pipeline de ingestão de músicas de fundo (BGM) locais."""

from __future__ import annotations

import contextlib
import re
import shutil
import tempfile
from collections.abc import Sequence
from pathlib import Path

from broll_factory.config import Settings
from broll_factory.db import AssetCreate, AssetRecord, AssetRepository, normalize_tag
from broll_factory.extractors.video import download_audio_section
from broll_factory.http_utils import clean_source_url
from broll_factory.io_utils import move_atomic
from broll_factory.media.audio import (
    SUPPORTED_AUDIO_EXTENSIONS,
    estimate_bpm,
    generate_waveform_png,
    is_vocal_title,
    normalize_music,
)
from broll_factory.media.ffmpeg import compute_sha256
from broll_factory.media.music_synth import MUSIC_PRESETS, synthesize_music
from broll_factory.pipeline.ingest import BatchIngestReport
from broll_factory.pipeline.tagging import infer_music_tags_from_text, infer_smart_tags
from broll_factory.search.embedder import Embedder, SemanticSearchEngine


def infer_music_tags_from_name(name: str) -> list[str]:
    """Infere tags ``music:``/``mood:`` determinísticas do nome/título da trilha."""
    return infer_music_tags_from_text(name)


def _merged_music_tags(mandatory: Sequence[str], extra_tags: Sequence[str]) -> list[str]:
    merged = [normalize_tag(tag) for tag in mandatory]
    merged.extend(normalize_tag(tag) for tag in extra_tags)
    return list(dict.fromkeys(merged))


class MusicIngestPipeline:
    """Ingere arquivos, pastas e URLs de áudio como assets ``media_type=music``."""

    def __init__(
        self,
        settings: Settings,
        repo: AssetRepository,
        embedder: Embedder | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.embedder = embedder
        self.settings.ensure_dirs()

    def ingest_file(
        self,
        audio_path: Path,
        title: str | None = None,
        description: str = "",
        bpm: float | None = None,
        musical_key: str = "",
        extra_tags: Sequence[str] = (),
        auto_approve: bool = False,
        creator: str = "",
        license: str = "local_curated",
        attribution_required: bool = False,
        allow_vocals: bool = True,
        source_url: str | None = None,
    ) -> AssetRecord:
        """Normaliza um arquivo de áudio para FLAC -24 LUFS e registra como música."""
        source = Path(audio_path)
        if not source.exists():
            raise FileNotFoundError(f"arquivo de áudio não encontrado: {source}")
        suffix = source.suffix.lower()
        if suffix not in SUPPORTED_AUDIO_EXTENSIONS:
            raise ValueError(
                f"extensão de áudio não suportada: {suffix or '<sem extensão>'}; "
                f"esperado uma de {sorted(SUPPORTED_AUDIO_EXTENSIONS)}"
            )
        resolved_title = (title or "").strip() or source.stem
        if not allow_vocals and is_vocal_title(f"{resolved_title} {description}"):
            raise ValueError("music_vocals_filtered")
        mandatory = infer_music_tags_from_text(f"{source.stem} {resolved_title}")
        tmp_root = Path(self.settings.tmp_dir or (self.settings.data_dir / "tmp"))
        tmp_root.mkdir(parents=True, exist_ok=True)
        work_dir = Path(tempfile.mkdtemp(prefix="music-ingest-", dir=str(tmp_root)))
        try:
            temp_normalized = work_dir / "normalized.flac"
            info = normalize_music(
                source,
                temp_normalized,
                target_lufs=float(self.settings.music_target_lufs),
                true_peak_db=float(self.settings.music_true_peak_db),
                max_duration_sec=float(self.settings.music_max_duration_sec),
            )
            sha256 = compute_sha256(temp_normalized)
            existing = self.repo.get_by_sha256(sha256)
            if existing is not None:
                return existing
            slug = re.sub(r"[^A-Za-z0-9]+", "-", resolved_title).strip("-").lower()
            stem = f"{slug or 'music'}_{sha256[:12]}"
            music_root = Path(
                self.settings.music_dir or (self.settings.data_dir / "music")
            )
            music_root.mkdir(parents=True, exist_ok=True)
            final_path = music_root / f"{stem}.flac"
            move_atomic(temp_normalized, final_path)
            thumb_root = Path(
                self.settings.thumb_dir or (self.settings.data_dir / "thumbs")
            )
            thumb_root.mkdir(parents=True, exist_ok=True)
            thumb_path = thumb_root / f"{stem}.png"
            generate_waveform_png(final_path, thumb_path)
            resolved_bpm = float(bpm) if bpm is not None else estimate_bpm(final_path)
            existing_tags: list[str] = []
            lister = getattr(self.repo, "list_tags_by_media_type", None)
            if callable(lister):
                for row in lister("music"):
                    tag = (
                        str(row.get("tag", "") or "").strip()
                        if isinstance(row, dict)
                        else str(getattr(row, "tag", "") or "").strip()
                    )
                    if tag and tag not in existing_tags:
                        existing_tags.append(tag)
            inferred = infer_smart_tags(
                media_type="music",
                title=resolved_title,
                description=description,
                source_url=source_url,
                source_type="music",
                file_path=final_path,
                duration_sec=float(info.duration_sec),
                bpm=resolved_bpm,
                existing_tags=existing_tags,
            )
            tags = _merged_music_tags([*mandatory, *inferred], list(extra_tags))
            payload = AssetCreate(
                file_path=final_path,
                sha256=sha256,
                thumb_path=thumb_path,
                source_url=clean_source_url(source_url) or None,
                creator=creator,
                license=license,
                attribution_required=bool(attribution_required),
                source_type="music",
                duration_sec=float(info.duration_sec),
                width=0,
                height=0,
                has_alpha=False,
                status="approved" if auto_approve else "inbox",
                title=resolved_title,
                media_type="music",
                description=description or "",
                lufs=float(info.lufs) if info.lufs is not None else None,
                peak_db=float(info.peak_db) if info.peak_db is not None else None,
                bpm=resolved_bpm,
                musical_key=musical_key or "",
            )
            record = self.repo.create_asset(payload, tags=tags)
            if self.embedder is not None:
                SemanticSearchEngine(self.repo, self.embedder).index_asset(record.id)
            return record
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def ingest_folder(
        self,
        folder: Path,
        extra_tags: Sequence[str] = (),
        auto_approve: bool = False,
        recursive: bool = True,
        allow_vocals: bool = True,
    ) -> BatchIngestReport:
        """Ingere todos os áudios suportados de uma pasta, sem abortar o lote."""
        source_dir = Path(folder)
        if not source_dir.exists():
            raise FileNotFoundError(f"pasta de música não encontrada: {source_dir}")
        if not source_dir.is_dir():
            raise NotADirectoryError(f"o caminho não é um diretório: {source_dir}")
        if recursive:
            candidates = sorted(source_dir.rglob("*"), key=lambda item: str(item))
        else:
            candidates = sorted(source_dir.iterdir(), key=lambda item: str(item))
        report = BatchIngestReport()
        for candidate in candidates:
            if not candidate.is_file():
                continue
            if candidate.suffix.lower() not in SUPPORTED_AUDIO_EXTENSIONS:
                continue
            try:
                record = self.ingest_file(
                    candidate,
                    extra_tags=list(extra_tags),
                    auto_approve=bool(auto_approve),
                    allow_vocals=bool(allow_vocals),
                )
                report.created.append(record)
            except Exception as exc:
                report.errors.append(
                    (str(candidate), type(exc).__name__, str(exc))
                )
        return report

    def ingest_url(
        self,
        url: str,
        start_sec: float | None = None,
        end_sec: float | None = None,
        title: str | None = None,
        description: str = "",
        bpm: float | None = None,
        musical_key: str = "",
        extra_tags: Sequence[str] = (),
        auto_approve: bool = False,
        allow_vocals: bool = False,
    ) -> AssetRecord:
        """Baixa o áudio de uma URL via yt-dlp e delega para ``ingest_file``."""
        target_url = str(url).strip()
        if not target_url:
            raise ValueError("url não pode ser vazia")
        if (start_sec is None) != (end_sec is None):
            raise ValueError("start_sec e end_sec devem ser informados juntos")
        if start_sec is not None and end_sec is not None and (
            start_sec < 0 or not start_sec < end_sec
        ):
            raise ValueError("esperado 0 <= start_sec < end_sec")
        tmp_root = Path(self.settings.tmp_dir or (self.settings.data_dir / "tmp"))
        tmp_root.mkdir(parents=True, exist_ok=True)
        work_dir = Path(tempfile.mkdtemp(prefix="music-url-", dir=str(tmp_root)))
        try:
            downloaded = download_audio_section(
                target_url,
                work_dir,
                start_sec=start_sec,
                end_sec=end_sec,
                cookies_file=self.settings.ytdlp_cookies_file,
                cookies_from_browser=self.settings.ytdlp_cookies_from_browser,
                js_runtime=self.settings.ytdlp_js_runtime,
                timeout=900,
            )
            return self.ingest_file(
                downloaded,
                title=title,
                description=description,
                bpm=bpm,
                musical_key=musical_key,
                extra_tags=list(extra_tags),
                auto_approve=bool(auto_approve),
                allow_vocals=bool(allow_vocals),
                source_url=clean_source_url(target_url) or None,
            )
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def seed_starter_pack(self, auto_approve: bool = True) -> list[AssetRecord]:
        """Gera os 4 beds sintetizados de forma idempotente (por sha256)."""
        records: list[AssetRecord] = []
        tmp_root = Path(self.settings.tmp_dir or (self.settings.data_dir / "tmp"))
        tmp_root.mkdir(parents=True, exist_ok=True)
        for spec in MUSIC_PRESETS:
            work_dir = Path(
                tempfile.mkdtemp(
                    prefix=f"music-seed-{spec.preset}-", dir=str(tmp_root)
                )
            )
            try:
                raw_path = work_dir / f"{spec.preset}.wav"
                synthesize_music(spec.preset, raw_path)
                record = self.ingest_file(
                    raw_path,
                    title=spec.title,
                    description=spec.description,
                    bpm=float(spec.bpm),
                    musical_key=spec.musical_key,
                    extra_tags=list(spec.tags),
                    auto_approve=bool(auto_approve),
                )
                records.append(record)
            finally:
                with contextlib.suppress(OSError):
                    shutil.rmtree(work_dir, ignore_errors=True)
        return records


__all__ = [
    "MusicIngestPipeline",
    "infer_music_tags_from_name",
]
