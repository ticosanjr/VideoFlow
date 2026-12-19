"""Configuração tipada e fail-closed da aplicação."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VideoEncoder = Literal["auto", "h264_nvenc", "libx264"]
TweetProviderName = Literal["auto", "syndication", "twitterapi_io", "manual"]
EmbedDevice = Literal["auto", "cuda", "cpu"]
AlphaFormatChoice = Literal["mov", "webm"]
WebBrowserChannel = Literal["", "chrome", "msedge", "chromium"]


class Settings(BaseSettings):
    """Configurações locais; derivados de ``data_dir`` quando não informados."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    data_dir: Path = Path("data")
    db_path: Path | None = None
    media_dir: Path | None = None
    thumb_dir: Path | None = None
    tmp_dir: Path | None = None
    log_dir: Path | None = None
    video_encoder: VideoEncoder = "auto"
    tweet_provider: TweetProviderName = "auto"
    twitterapi_io_key: str | None = None
    embed_model_id: str = "google/siglip-base-patch16-256-multilingual"
    embed_device: EmbedDevice = "auto"
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=64011, ge=1, le=65535)
    ytdlp_cookies_file: Path | None = None
    ytdlp_cookies_from_browser: str | None = None
    ytdlp_js_runtime: str | None = None
    ytdlp_remote_components: str = "ejs:github"
    default_alpha_format: AlphaFormatChoice = "webm"
    min_search_score: float = Field(default=0.22, ge=0.0, le=1.0)
    wallpapers_dir: Path | None = None
    images_dir: Path | None = None
    templates_dir: Path | None = None
    web_extension_dirs: str = ""
    sfx_dir: Path | None = None
    sfx_target_lufs: float = Field(default=-16.0, ge=-36.0, le=-6.0)
    sfx_true_peak_db: float = Field(default=-1.5, ge=-6.0, le=0.0)
    music_dir: Path | None = None
    music_target_lufs: float = Field(default=-24.0, ge=-36.0, le=-12.0)
    music_true_peak_db: float = Field(default=-2.0, ge=-6.0, le=0.0)
    music_max_duration_sec: float = Field(default=600.0, gt=0.0)
    api_token: str | None = None
    cors_origins: str = ""
    web_browser_channel: WebBrowserChannel = ""
    web_user_data_dir: Path | None = None
    web_storage_state_path: Path | None = None
    web_cdp_url: str | None = None
    web_headless: bool = True
    web_fallback_headed: bool = True
    web_challenge_wait_sec: float = Field(default=12.0, ge=0.0, le=120.0)
    web_default_locale: str = "auto"
    site_default_duration_sec: float = Field(default=10.0, gt=0.0, le=60.0)

    @field_validator(
        "ytdlp_cookies_file",
        "web_user_data_dir",
        "web_storage_state_path",
        "log_dir",
        "wallpapers_dir",
        "images_dir",
        "templates_dir",
        mode="before",
    )
    @classmethod
    def _empty_cookies_file_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        if isinstance(value, Path) and str(value) == ".":
            return None
        return value

    @field_validator("web_cdp_url", mode="before")
    @classmethod
    def _empty_cdp_url_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator(
        "ytdlp_cookies_from_browser", "ytdlp_js_runtime", "api_token", mode="before"
    )
    @classmethod
    def _empty_optional_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _fill_derived_paths(self) -> Settings:
        if self.db_path is None:
            self.db_path = self.data_dir / "broll.db"
        if self.media_dir is None:
            self.media_dir = self.data_dir / "media"
        if self.thumb_dir is None:
            self.thumb_dir = self.data_dir / "thumbs"
        if self.tmp_dir is None:
            self.tmp_dir = self.data_dir / "tmp"
        if self.log_dir is None:
            self.log_dir = self.data_dir / "logs"
        if self.sfx_dir is None:
            self.sfx_dir = self.data_dir / "sfx"
        if self.music_dir is None:
            self.music_dir = self.data_dir / "music"
        if self.wallpapers_dir is None:
            self.wallpapers_dir = self.data_dir / "wallpapers"
        if self.images_dir is None:
            self.images_dir = self.data_dir / "images"
        if self.templates_dir is None:
            self.templates_dir = self.data_dir / "templates"
        if self.twitterapi_io_key is not None and not self.twitterapi_io_key.strip():
            self.twitterapi_io_key = None
        if self.ytdlp_cookies_from_browser is not None and (
            not self.ytdlp_cookies_from_browser.strip()
        ):
            self.ytdlp_cookies_from_browser = None
        if self.ytdlp_js_runtime is not None and not self.ytdlp_js_runtime.strip():
            self.ytdlp_js_runtime = None
        if (
            self.ytdlp_cookies_file is not None
            and self.ytdlp_cookies_from_browser is not None
        ):
            raise ValueError(
                "ytdlp_cookies_file e ytdlp_cookies_from_browser são "
                "mutuamente exclusivos; configure apenas um deles"
            )
        if self.web_cdp_url:
            if not self.web_cdp_url.startswith(
                ("http://", "https://", "ws://", "wss://")
            ):
                raise ValueError(
                    "web_cdp_url deve começar com http://, https://, ws:// ou wss://"
                )
            if self.web_user_data_dir is not None:
                raise ValueError(
                    "web_cdp_url e web_user_data_dir são mutuamente exclusivos; "
                    "configure apenas um deles"
                )
        if self.tweet_provider == "twitterapi_io" and not self.twitterapi_io_key:
            raise ValueError(
                "twitterapi_io_key é obrigatório quando "
                "tweet_provider='twitterapi_io'"
            )
        return self

    def parsed_cors_origins(self) -> list[str]:
        """Origens CORS limpas (sem vazios) a partir de ``cors_origins``."""
        origins: list[str] = []
        for part in str(self.cors_origins).split(","):
            cleaned = part.strip().strip('"').strip("'").strip()
            if cleaned:
                origins.append(cleaned)
        return origins

    def parsed_web_extension_dirs(self) -> list[Path]:
        """Pastas de extensões Chromium unpacked (``;`` ou ``,``, ``~`` expandido)."""
        paths: list[Path] = []
        for part in re.split(r"[;,]", str(self.web_extension_dirs or "")):
            cleaned = part.strip().strip('"').strip("'").strip()
            if cleaned:
                paths.append(Path(cleaned).expanduser())
        return paths

    def ensure_dirs(self) -> None:
        """Cria os diretórios de dados (idempotente)."""
        for path in self.all_dirs():
            path.mkdir(parents=True, exist_ok=True)
        if self.db_path is not None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def all_dirs(self) -> list[Path]:
        dirs = [self.data_dir]
        for derived in (
            self.media_dir,
            self.thumb_dir,
            self.tmp_dir,
            self.sfx_dir,
            self.music_dir,
            self.log_dir,
            self.wallpapers_dir,
            self.images_dir,
            self.templates_dir,
        ):
            if derived is not None:
                dirs.append(derived)
        return dirs
