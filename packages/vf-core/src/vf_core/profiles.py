"""Channel profiles: per-channel editorial defaults for the studio."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .contracts import (
    CaptionPosition,
    CaptionSize,
    DecupEngine,
    DecupProfile,
)


class ChannelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)

    name: str
    description: str = ""
    theme: str = "default"
    caption_preset: str = "yt_bold_karaoke"
    caption_size: CaptionSize = "media"
    caption_position: CaptionPosition = "bottom"
    caption_mode: Literal["smart", "first_seconds", "full", "ranges"] = "smart"
    voice_polish: Literal["off", "clean", "broadcast"] = "clean"
    ducking_mode: Literal["standard", "tight_adaptive"] = "tight_adaptive"
    music_min_duration_sec: float = Field(default=60.0, ge=0.0)
    broll_min_duration_sec: float = Field(default=2.5, ge=0.0)
    broll_max_duration_sec: float = Field(default=5.5, gt=0.0)
    speaker_x_hint: float | None = None
    local_music_dir: str = ""
    local_sfx_dir: str = ""
    local_broll_dir: str = ""
    default_glossary: list[str] = Field(default_factory=list)
    smart_captions_per_min: float | None = Field(default=None, gt=0.0)
    smart_captions_window_sec: float = Field(default=60.0, gt=0.0)
    captions_allow_over_broll: bool = False
    camera_fx_enabled: bool = True
    camera_fx_mode: Literal["semantic", "hybrid", "cadence"] = "semantic"
    camera_fx_styles: list[str] = Field(default_factory=list)
    broll_coverage_mode: Literal["off", "sparse", "dense", "full_cover"] = "sparse"
    broll_slots_per_45s: int = Field(default=2, ge=1)
    motion_graphics_enabled: bool = True
    music_enabled: bool = True
    sfx_enabled: bool = True
    hide_v1: bool = False
    decup_engine: DecupEngine = "vf_cut"
    decup_profile: DecupProfile = "balanced"

    @model_validator(mode="after")
    def _check_broll_bounds(self) -> ChannelProfile:
        if self.broll_min_duration_sec > self.broll_max_duration_sec:
            raise ValueError("invalid_broll_duration_bounds")
        return self


_SAFE_PROFILE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


_AI_TECH_GLOSSARY = [
    "IA",
    "OpenAI",
    "Anthropic",
    "Claude",
    "ChatGPT",
    "Gemini",
    "DeepSeek",
    "n8n",
    "MCP",
    "GitHub",
    "API",
    "LLM",
]


_BUILTIN_PROFILES: dict[str, ChannelProfile] = {
    "default": ChannelProfile(name="default"),
    "bernardes_ai": ChannelProfile(
        name="bernardes_ai",
        description=("Bernardes AI — tecnologia e manutenção com acabamento de canal"),
        theme="bernardes_ai",
        caption_preset="editorial_gold",
        caption_size="media",
        caption_position="bottom",
        voice_polish="broadcast",
        default_glossary=list(_AI_TECH_GLOSSARY),
    ),
    "canal_principal": ChannelProfile(
        name="canal_principal",
        description="Canal principal — vídeos longos de YouTube",
        theme="canal_principal",
        caption_preset="opus_punch",
        caption_size="media",
        caption_position="bottom",
        voice_polish="clean",
        default_glossary=["Bernardes AI", *_AI_TECH_GLOSSARY],
    ),
    "paula_simples": ChannelProfile(
        name="paula_simples",
        description="Paula Simples — vídeos limpos só com voz e legendas contidas",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="canal_principal",
        caption_preset="opus_punch",
        caption_mode="smart",
        smart_captions_per_min=2.5,
        captions_allow_over_broll=False,
        voice_polish="clean",
        music_enabled=False,
        sfx_enabled=False,
        broll_coverage_mode="off",
        motion_graphics_enabled=False,
        camera_fx_enabled=True,
        camera_fx_mode="hybrid",
        camera_fx_styles=[
            "zoom_in",
            "zoom_out",
            "drop_in",
            "drop_out",
            "drop_in_slow_zoom_out",
            "slow_zoom_in_drop_out",
        ],
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
    "paula_full": ChannelProfile(
        name="paula_full",
        description="Paula Full — vídeos completos com B-roll denso, música e legendas frequentes",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="canal_principal",
        caption_preset="opus_punch",
        caption_mode="smart",
        smart_captions_per_min=4.0,
        captions_allow_over_broll=True,
        voice_polish="clean",
        ducking_mode="tight_adaptive",
        music_enabled=True,
        sfx_enabled=True,
        broll_coverage_mode="dense",
        broll_slots_per_45s=3,
        broll_min_duration_sec=4.0,
        broll_max_duration_sec=8.0,
        motion_graphics_enabled=False,
        camera_fx_enabled=True,
        camera_fx_mode="hybrid",
        camera_fx_styles=[
            "zoom_in",
            "zoom_out",
            "drop_in",
            "drop_out",
            "drop_in_slow_zoom_out",
            "slow_zoom_in_drop_out",
        ],
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
    "dark_channel": ChannelProfile(
        name="dark_channel",
        description="Dark Channel — narração sem apresentador, B-roll em tela cheia",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="bernardes_ai",
        caption_preset="editorial_gold",
        caption_mode="smart",
        smart_captions_per_min=4.0,
        smart_captions_window_sec=45.0,
        captions_allow_over_broll=True,
        voice_polish="broadcast",
        ducking_mode="tight_adaptive",
        music_enabled=True,
        sfx_enabled=True,
        broll_coverage_mode="full_cover",
        broll_min_duration_sec=4.0,
        broll_max_duration_sec=8.0,
        motion_graphics_enabled=False,
        camera_fx_enabled=False,
        caption_size="media",
        caption_position="bottom",
        hide_v1=True,
    ),
    "tech_demo": ChannelProfile(
        name="tech_demo",
        description="Tech Demo — demonstrações técnicas com gráficos de tela",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="bernardes_ai",
        caption_preset="editorial_gold",
        caption_mode="smart",
        smart_captions_per_min=2.5,
        captions_allow_over_broll=False,
        voice_polish="broadcast",
        ducking_mode="tight_adaptive",
        music_enabled=True,
        sfx_enabled=True,
        broll_coverage_mode="sparse",
        broll_slots_per_45s=2,
        motion_graphics_enabled=True,
        camera_fx_enabled=True,
        camera_fx_mode="semantic",
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
    "news_rapido": ChannelProfile(
        name="news_rapido",
        description="News Rápido — notícias curtas em ritmo acelerado",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="canal_principal",
        caption_preset="opus_punch",
        caption_mode="smart",
        smart_captions_per_min=3.5,
        captions_allow_over_broll=True,
        voice_polish="clean",
        ducking_mode="tight_adaptive",
        music_enabled=True,
        sfx_enabled=True,
        broll_coverage_mode="sparse",
        broll_slots_per_45s=2,
        motion_graphics_enabled=True,
        camera_fx_enabled=True,
        camera_fx_mode="hybrid",
        camera_fx_styles=[
            "zoom_in",
            "zoom_out",
            "drop_in",
            "drop_out",
            "drop_in_slow_zoom_out",
            "slow_zoom_in_drop_out",
        ],
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
    "aula_limpa": ChannelProfile(
        name="aula_limpa",
        description="Aula Limpa — aulas diretas só com voz, sem distração visual",
        default_glossary=list(_AI_TECH_GLOSSARY),
        theme="bernardes_ai",
        caption_preset="editorial_gold",
        caption_mode="smart",
        smart_captions_per_min=1.5,
        captions_allow_over_broll=False,
        voice_polish="broadcast",
        music_enabled=False,
        sfx_enabled=False,
        broll_coverage_mode="off",
        motion_graphics_enabled=True,
        camera_fx_enabled=True,
        camera_fx_mode="semantic",
        caption_size="media",
        caption_position="bottom",
        hide_v1=False,
    ),
}


def list_channel_profiles() -> list[ChannelProfile]:
    """Return the built-in channel profiles (default first)."""
    return list(_BUILTIN_PROFILES.values())


def _load_profile_file(path: Path) -> ChannelProfile:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise ValueError("invalid_channel_profile") from exc
    if not isinstance(payload, dict):
        raise ValueError("invalid_channel_profile")
    data: dict[str, Any] = dict(payload)
    data.setdefault("name", path.stem)
    return ChannelProfile.model_validate(data)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def load_channel_profile(
    name: str = "default",
    *,
    profile_path: Path | None = None,
    search_from: Path | None = None,
) -> ChannelProfile:
    """Load a channel profile by precedence.

    ``profile_path`` -> ``<search_from>/channel_profile.json`` ->
    ``<repo_root>/channels/<name>.json`` -> built-in preset.
    Unknown names raise ``ValueError("unknown_channel_profile")``.
    """
    wanted = str(name or "default").strip() or "default"
    if profile_path is not None:
        explicit = Path(profile_path).expanduser()
        if not explicit.is_absolute() and search_from is not None:
            base = Path(search_from).expanduser()
            if base.is_file():
                base = base.parent
            explicit = base / explicit
        return _load_profile_file(explicit)
    if not _SAFE_PROFILE_NAME_RE.match(wanted):
        raise ValueError("unknown_channel_profile")
    if search_from is not None:
        local = Path(search_from).expanduser() / "channel_profile.json"
        if local.is_file():
            return _load_profile_file(local)
        for parent in Path(search_from).expanduser().resolve().parents:
            candidate = parent / "channels" / f"{wanted}.json"
            if candidate.is_file():
                return _load_profile_file(candidate)
    repo_file = _repo_root() / "channels" / f"{wanted}.json"
    if repo_file.is_file():
        return _load_profile_file(repo_file)
    builtin = _BUILTIN_PROFILES.get(wanted)
    if builtin is None:
        raise ValueError("unknown_channel_profile")
    return builtin
