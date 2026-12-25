"""Wallpapers offline: presets, upload seguro e render PNG (PIL/NumPy)."""

from __future__ import annotations

import base64
import io
import math
import mimetypes
import re
from pathlib import Path
from typing import Literal

import numpy as np
from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .compat import write_bytes_atomic

WallpaperMode = Literal["preset", "solid", "gradient", "image", "transparent"]
WallpaperPreset = Literal[
    "studio_dark",
    "midnight_mesh",
    "ocean_deep",
    "sunset_warm",
    "emerald_dark",
    "slate_grid",
    "paper_clean",
    "cyber_purple",
    "minimal_black",
    "minimal_white",
]

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})

WALLPAPER_PRESETS: dict[str, dict[str, object]] = {
    "studio_dark": {
        "label": "Studio Dark",
        "color_a": "#0b1220",
        "color_b": "#1e293b",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #0b1220 0%, #1e293b 100%)",
    },
    "midnight_mesh": {
        "label": "Midnight Mesh",
        "color_a": "#0f172a",
        "color_b": "#312e81",
        "angle_deg": 160.0,
        "preview_css": "radial-gradient(circle at 25% 20%, #312e81 0%, #0f172a 60%, #05080f 100%)",
    },
    "ocean_deep": {
        "label": "Ocean Deep",
        "color_a": "#0c4a6e",
        "color_b": "#082f49",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #0c4a6e 0%, #082f49 100%)",
    },
    "sunset_warm": {
        "label": "Sunset Warm",
        "color_a": "#7c2d12",
        "color_b": "#f59e0b",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #7c2d12 0%, #f59e0b 100%)",
    },
    "emerald_dark": {
        "label": "Emerald Dark",
        "color_a": "#064e3b",
        "color_b": "#022c22",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #064e3b 0%, #022c22 100%)",
    },
    "slate_grid": {
        "label": "Slate Grid",
        "color_a": "#1e293b",
        "color_b": "#0f172a",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #1e293b 0%, #0f172a 100%)",
    },
    "paper_clean": {
        "label": "Paper Clean",
        "color_a": "#f8fafc",
        "color_b": "#e2e8f0",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #f8fafc 0%, #e2e8f0 100%)",
    },
    "cyber_purple": {
        "label": "Cyber Purple",
        "color_a": "#312e81",
        "color_b": "#7e22ce",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #312e81 0%, #7e22ce 100%)",
    },
    "minimal_black": {
        "label": "Minimal Black",
        "color_a": "#000000",
        "color_b": "#111111",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #000000 0%, #111111 100%)",
    },
    "minimal_white": {
        "label": "Minimal White",
        "color_a": "#ffffff",
        "color_b": "#f1f5f9",
        "angle_deg": 135.0,
        "preview_css": "linear-gradient(135deg, #ffffff 0%, #f1f5f9 100%)",
    },
}


def _validate_image_name(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if "/" in text or "\\" in text or ".." in text or Path(text).name != text:
        raise ValueError(f"image_name inseguro: {value!r}")
    if not _SAFE_NAME_RE.match(text):
        raise ValueError(f"image_name inválido: {value!r}")
    return text


def _validate_hex_color(value: object, field_name: str) -> str:
    text = str(value or "")
    if not _HEX_COLOR_RE.match(text):
        raise ValueError(f"{field_name} inválido: {value!r} (esperado #RRGGBB)")
    return text.lower()


class WallpaperConfig(BaseModel):
    """Configuração de wallpaper (preset, cor, gradiente, imagem ou alpha)."""

    model_config = ConfigDict(allow_inf_nan=False)

    mode: WallpaperMode = "preset"
    preset: WallpaperPreset = "studio_dark"
    color_a: str = "#0b1220"
    color_b: str = "#1e293b"
    angle_deg: float = Field(default=135.0, ge=0.0, le=360.0)
    image_name: str | None = None
    image_data_uri: str | None = None
    blur_px: float = Field(default=0.0, ge=0.0, le=40.0)
    dim_opacity: float = Field(default=0.0, ge=0.0, le=0.85)
    scale: float = Field(default=1.0, ge=1.0, le=1.5)

    @field_validator("color_a", mode="before")
    @classmethod
    def _validate_color_a(cls, value: object) -> str:
        return _validate_hex_color(value, "color_a")

    @field_validator("color_b", mode="before")
    @classmethod
    def _validate_color_b(cls, value: object) -> str:
        return _validate_hex_color(value, "color_b")

    @field_validator("image_name", mode="before")
    @classmethod
    def _validate_image_name_field(cls, value: object) -> str | None:
        return _validate_image_name(value)


def _hex_to_rgb(value: str) -> tuple[int, int, int]:
    text = value.lstrip("#")
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


def resolve_wallpaper_css(wallpaper: WallpaperConfig) -> str:
    """Retorna uma representação CSS do wallpaper (para previews/UI)."""
    if wallpaper.mode == "transparent":
        return "transparent"
    if wallpaper.mode == "solid":
        return wallpaper.color_a
    if wallpaper.mode == "gradient":
        return (
            f"linear-gradient({wallpaper.angle_deg:g}deg, "
            f"{wallpaper.color_a}, {wallpaper.color_b})"
        )
    if wallpaper.mode == "image":
        if wallpaper.image_data_uri:
            return f'url("{wallpaper.image_data_uri}") center/cover no-repeat'
        if wallpaper.image_name:
            return f'url("/wallpapers/{wallpaper.image_name}") center/cover no-repeat'
        return "none"
    preset = WALLPAPER_PRESETS.get(wallpaper.preset)
    if preset is not None:
        return str(preset["preview_css"])
    return str(WALLPAPER_PRESETS["studio_dark"]["preview_css"])


def _resolve_contained_wallpaper(
    wallpapers_dir: Path,
    image_name: str,
) -> Path:
    base = Path(wallpapers_dir).expanduser().resolve()
    target = (base / image_name).resolve()
    if not target.is_relative_to(base):
        raise ValueError(
            "image_name escapa do diretório de wallpapers: "
            f"{image_name!r}"
        )
    return target


def file_to_data_uri(
    path: Path,
    *,
    max_bytes: int = 20 * 1024 * 1024,
) -> str:
    """Lê uma imagem local e retorna ``data:<mime>;base64,...``."""
    source = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"imagem não encontrada: {source}")
    if source.stat().st_size > int(max_bytes):
        raise ValueError(f"imagem excede o limite de {max_bytes} bytes")
    mime, _encoding = mimetypes.guess_type(str(source))
    if mime is None or not mime.startswith("image/"):
        mime = "image/png"
    data = source.read_bytes()
    if len(data) > int(max_bytes):
        raise ValueError(f"imagem excede o limite de {max_bytes} bytes")
    encoded = base64.b64encode(data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def resolve_wallpaper_for_render(
    wallpaper: WallpaperConfig, wallpapers_dir: Path | None
) -> tuple[WallpaperConfig, bool]:
    """Resolve ``image_name`` para data URI e informa se é transparente."""
    transparent = wallpaper.mode == "transparent"
    resolved = wallpaper
    if wallpaper.mode == "image" and not wallpaper.image_data_uri:
        if not wallpaper.image_name:
            raise FileNotFoundError(
                "wallpaper em modo image exige image_name ou image_data_uri"
            )
        if wallpapers_dir is None:
            raise FileNotFoundError(
                "wallpaper em modo image exige wallpapers_dir para resolver image_name"
            )
        image_path = _resolve_contained_wallpaper(
            wallpapers_dir,
            wallpaper.image_name,
        )
        if not image_path.exists():
            raise FileNotFoundError(
                f"imagem de wallpaper não encontrada: {image_path}"
            )
        resolved = wallpaper.model_copy(
            update={"image_data_uri": file_to_data_uri(image_path)}
        )
    return resolved, transparent


def _render_linear_gradient(
    width: int,
    height: int,
    color_a: str,
    color_b: str,
    angle_deg: float,
) -> Image.Image:
    rgb_a = np.array(_hex_to_rgb(color_a), dtype=np.float32)
    rgb_b = np.array(_hex_to_rgb(color_b), dtype=np.float32)
    theta = math.radians(float(angle_deg))
    dx = math.sin(theta)
    dy = -math.cos(theta)
    px = np.linspace(0.0, 1.0, width, dtype=np.float32) * np.float32(dx)
    py = np.linspace(0.0, 1.0, height, dtype=np.float32) * np.float32(dy)
    p_min = float(px.min()) + float(py.min())
    p_max = float(px.max()) + float(py.max())
    span = p_max - p_min
    if span <= 1e-6:
        return Image.new("RGB", (width, height), _hex_to_rgb(color_a))
    px = (px - px.min()) / span
    py = (py - py.min()) / span
    t = py[:, None] + px[None, :]
    out = np.empty((height, width, 3), dtype=np.uint8)
    buf = np.empty((height, width), dtype=np.float32)
    for channel in (0, 1, 2):
        np.multiply(t, rgb_b[channel] - rgb_a[channel], out=buf)
        np.add(buf, rgb_a[channel], out=buf)
        np.clip(buf, 0.0, 255.0, out=buf)
        out[..., channel] = buf
    return Image.fromarray(out, mode="RGB")


def _load_image_wallpaper(
    wallpaper: WallpaperConfig,
    wallpapers_dir: Path | None,
    *,
    max_bytes: int = 20 * 1024 * 1024,
) -> Image.Image:
    if wallpaper.image_data_uri and wallpaper.image_data_uri.startswith("data:"):
        _header, comma, payload = wallpaper.image_data_uri.partition(",")
        if not comma:
            raise ValueError("image_data_uri inválida")
        try:
            decoded = base64.b64decode(payload, validate=True)
        except Exception as exc:
            raise ValueError(f"image_data_uri inválida: {exc}") from exc
        if len(decoded) > int(max_bytes):
            raise ValueError(f"imagem excede o limite de {max_bytes} bytes")
        try:
            with Image.open(io.BytesIO(decoded)) as source_image:
                source_image.load()
                return source_image.convert("RGB").copy()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError(f"image_data_uri não contém imagem válida: {exc}") from exc
    if not wallpaper.image_name or wallpapers_dir is None:
        raise FileNotFoundError(
            "wallpaper em modo image exige image_name em wallpapers_dir"
        )
    image_path = _resolve_contained_wallpaper(
        wallpapers_dir,
        wallpaper.image_name,
    )
    if not image_path.exists():
        raise FileNotFoundError(f"imagem de wallpaper não encontrada: {image_path}")
    if image_path.stat().st_size > int(max_bytes):
        raise ValueError(f"imagem excede o limite de {max_bytes} bytes")
    with Image.open(image_path) as source_image:
        source_image.load()
        return source_image.convert("RGB").copy()


def _apply_dim(image: Image.Image, dim_opacity: float) -> Image.Image:
    if dim_opacity <= 0.0:
        return image
    black = Image.new("RGB", image.size, (0, 0, 0))
    return Image.blend(image, black, float(dim_opacity))


def render_wallpaper_png(
    wallpaper: WallpaperConfig,
    output_png: Path,
    width: int,
    height: int,
    *,
    wallpapers_dir: Path | None = None,
) -> Path:
    """Gera um PNG estático do wallpaper (100% offline via PIL/NumPy)."""
    if int(width) <= 0 or int(height) <= 0:
        raise ValueError("width e height devem ser > 0")
    if wallpaper.mode == "transparent":
        raise ValueError("wallpaper mode='transparent' não gera PNG opaco")
    w = int(width)
    h = int(height)
    if wallpaper.mode == "image":
        source = _load_image_wallpaper(wallpaper, wallpapers_dir)
        if wallpaper.scale > 1.0:
            zoom = float(wallpaper.scale)
            zoomed_size = (
                max(w, int(round(source.width * zoom))),
                max(h, int(round(source.height * zoom))),
            )
            source = ImageOps.fit(source, zoomed_size, method=Image.Resampling.LANCZOS)
        image = ImageOps.fit(source, (w, h), method=Image.Resampling.LANCZOS)
        if wallpaper.blur_px > 0.0:
            image = image.filter(ImageFilter.GaussianBlur(float(wallpaper.blur_px)))
        image = _apply_dim(image, float(wallpaper.dim_opacity))
    else:
        if wallpaper.mode == "solid":
            image = Image.new("RGB", (w, h), _hex_to_rgb(wallpaper.color_a))
        elif wallpaper.mode == "gradient":
            image = _render_linear_gradient(
                w, h, wallpaper.color_a, wallpaper.color_b, wallpaper.angle_deg
            )
        else:
            preset = WALLPAPER_PRESETS.get(wallpaper.preset) or WALLPAPER_PRESETS[
                "studio_dark"
            ]
            image = _render_linear_gradient(
                w,
                h,
                str(preset["color_a"]),
                str(preset["color_b"]),
                float(str(preset["angle_deg"])),
            )
        image = _apply_dim(image, float(wallpaper.dim_opacity))
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    destination = Path(output_png)
    write_bytes_atomic(destination, buffer.getvalue())
    return destination


def _sanitized_filename(filename: str) -> str:
    raw = str(filename or "").strip()
    if not raw or "/" in raw or "\\" in raw or ".." in raw or Path(raw).name != raw:
        raise ValueError(f"nome de wallpaper inválido: {filename!r}")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip(".-")
    if not cleaned:
        raise ValueError(f"nome de wallpaper inválido: {filename!r}")
    if Path(cleaned).suffix.lower() not in _IMAGE_EXTENSIONS:
        raise ValueError(
            f"extensão de wallpaper não suportada: {Path(cleaned).suffix or '<vazia>'}"
        )
    return cleaned[:121]


def save_wallpaper_image(
    wallpapers_dir: Path,
    filename: str,
    data: bytes,
    *,
    max_bytes: int = 20 * 1024 * 1024,
) -> Path:
    """Valida e salva uma imagem de wallpaper atomicamente."""
    if len(data) > int(max_bytes):
        raise ValueError(f"wallpaper excede o limite de {max_bytes} bytes")
    if not data:
        raise ValueError("arquivo de wallpaper vazio")
    safe_name = _sanitized_filename(filename)
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError(f"imagem de wallpaper inválida: {exc}") from exc
    destination = Path(wallpapers_dir) / safe_name
    write_bytes_atomic(destination, data)
    return destination


def list_saved_wallpapers(wallpapers_dir: Path) -> list[Path]:
    """Lista imagens de wallpaper salvas, ordenadas por nome."""
    directory = Path(wallpapers_dir)
    if not directory.exists() or not directory.is_dir():
        return []
    return sorted(
        (
            entry
            for entry in directory.iterdir()
            if entry.is_file()
            and entry.suffix.lower() in _IMAGE_EXTENSIONS
            and _SAFE_NAME_RE.match(entry.name)
        ),
        key=lambda entry: entry.name,
    )


def delete_wallpaper_image(wallpapers_dir: Path, name: str) -> bool:
    """Remove um wallpaper salvo; retorna ``False`` se não existir."""
    safe_name = _sanitized_filename(name)
    target = _resolve_contained_wallpaper(wallpapers_dir, safe_name)
    if not target.exists() or not target.is_file():
        return False
    target.unlink()
    return True


__all__ = [
    "WALLPAPER_PRESETS",
    "WallpaperConfig",
    "WallpaperMode",
    "WallpaperPreset",
    "delete_wallpaper_image",
    "file_to_data_uri",
    "list_saved_wallpapers",
    "render_wallpaper_png",
    "resolve_wallpaper_css",
    "resolve_wallpaper_for_render",
    "save_wallpaper_image",
]
