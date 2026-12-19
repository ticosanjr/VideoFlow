"""Global brand themes shared by vf-motion and vf-captions."""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class BrandTheme(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    description: str = ""
    accent_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    secondary_color: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")
    bg_rgba: str = "rgba(15, 23, 42, 0.90)"
    border_rgba: str = "rgba(148, 163, 184, 0.25)"
    text_color: str = "#F8FAFC"
    muted_color: str = "#94A3B8"
    font_family: str = "Segoe UI, Arial, sans-serif"
    caption_font: str = "Montserrat"
    caption_active_hex: str = Field(
        default="#FACC15", pattern=r"^#[0-9A-Fa-f]{6}$"
    )


_BUILTIN_THEMES: dict[str, BrandTheme] = {
    "default": BrandTheme(
        name="default",
        description="Tema padrão do VF Studio",
        accent_color="#38BDF8",
        secondary_color="#22D3EE",
        caption_active_hex="#FACC15",
    ),
    "bernardes_ai": BrandTheme(
        name="bernardes_ai",
        description="Técnico escuro (Bernardes AI)",
        accent_color="#38BDF8",
        secondary_color="#FACC15",
        caption_active_hex="#22D3EE",
    ),
    "canal_principal": BrandTheme(
        name="canal_principal",
        description="Editorial vibrante do canal principal",
        accent_color="#F59E0B",
        secondary_color="#38BDF8",
        caption_active_hex="#EC4899",
    ),
}


def list_brand_themes() -> list[BrandTheme]:
    """Return the built-in brand theme presets."""
    return list(_BUILTIN_THEMES.values())


def hex_to_ass_color(hex_color: str) -> str:
    """Convert ``#RRGGBB`` to ASS ``&H00BBGGRR`` (BGR order)."""
    value = str(hex_color or "").strip()
    if not _HEX_RE.match(value):
        raise ValueError("invalid_hex_color")
    red, green, blue = value[1:3], value[3:5], value[5:7]
    return f"&H00{blue}{green}{red}".upper()


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _load_theme_file(path: Path) -> BrandTheme:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid_brand_theme: {path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"invalid_brand_theme: {path}")
    try:
        return BrandTheme.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(f"invalid_brand_theme: {path}") from exc


def load_brand_theme(
    name: str = "default",
    *,
    theme_path: str | Path | None = None,
    search_from: Path | None = None,
) -> BrandTheme:
    """Load a theme by precedence: explicit path, local, repo, builtin."""
    candidate_name = str(name or "default").strip() or "default"
    if theme_path is not None:
        explicit = Path(theme_path).expanduser()
        if not explicit.is_absolute() and search_from is not None:
            base = Path(search_from).expanduser()
            if base.is_file():
                base = base.parent
            explicit = base / explicit
        if not explicit.is_file():
            raise ValueError("unknown_brand_theme")
        return _load_theme_file(explicit.resolve())
    if search_from is not None:
        base = Path(search_from).expanduser()
        if base.is_file():
            base = base.parent
        local_path = base / "brand_theme.json"
        if local_path.is_file():
            return _load_theme_file(local_path.resolve())
    if _SAFE_NAME_RE.match(candidate_name):
        repo_path = _repo_root() / "themes" / f"{candidate_name}.json"
        if repo_path.is_file():
            return _load_theme_file(repo_path.resolve())
    theme = _BUILTIN_THEMES.get(candidate_name)
    if theme is None:
        raise ValueError("unknown_brand_theme")
    return theme
