"""Templates HTML gerenciados como assets, preview Lorem Ipsum e animação segura."""

from __future__ import annotations

import base64
import math
import re
import tempfile
import threading
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from pydantic import BaseModel
from vf_core.workspace import write_text_atomic

from .compat import HtmlTemplateRecord, MediaInfo
from .renderer import (
    RenderOptions,
    render_html_template,
    render_preview_png,
)
from .styles_config import (
    AspectPreset,
    resolve_aspect_dimensions,
)
from .wallpapers import (
    WallpaperConfig,
    resolve_wallpaper_for_render,
)

_COMMON_JS_PATH = (Path(__file__).parent / "templates" / "_common.js").resolve()
_COMMON_JS_URI = _COMMON_JS_PATH.as_uri()
_TEMPLATES_DIR = _COMMON_JS_PATH.parent
_COMMON_SCRIPT_RE = re.compile(
    r"""src\s*=\s*(["'])(?:\.?/?)?(?:static/)?(?:templates/)?_common\.js\1"""
)
_HTML_SLOT_RE = re.compile(
    r"""data-slot\s*=\s*["']([a-zA-Z0-9_-]+)["']"""
    r"""|\{\{\s*([a-zA-Z0-9_-]+)\s*\}\}"""
)
_SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")

LOREM_IPSUM_SAMPLE: dict[str, object] = {
    "title": "Lorem Ipsum Dolor",
    "subtitle": "Sit amet consectetur adipiscing elit",
    "headline": "Lorem ipsum dolor sit amet",
    "text": "Lorem ipsum dolor sit amet, consectetur adipiscing elit.",
    "quote": "Lorem ipsum dolor sit amet.",
    "author": "Lorem Ipsum",
    "source_name": "Lorem Ipsum",
    "label": "Lorem Ipsum",
    "value": 42,
    "items": [
        {
            "label": "Lorem",
            "value": 42,
            "display_value": "42",
            "title": "Lorem Ipsum",
            "detail": "Dolor sit amet",
            "left_value": "Lorem",
            "right_value": "Ipsum",
            "winner": "right",
            "highlighted": True,
            "done": True,
        },
        {
            "label": "Ipsum",
            "value": 18,
            "display_value": "18",
            "title": "Dolor Sit",
            "detail": "Consectetur adipiscing",
            "left_value": "Ipsum",
            "right_value": "Dolor",
            "winner": "none",
            "highlighted": False,
            "done": False,
        },
    ],
    "code": "print('Lorem Ipsum')",
    "style": {
        "theme": "dark",
        "accent_color": "#1d9bf0",
        "background_style": "radial",
        "alpha": False,
    },
}


def _style_payload(style: object) -> dict[str, object] | None:
    if style is None:
        return None
    if isinstance(style, BaseModel):
        return dict(style.model_dump(mode="json"))
    if isinstance(style, Mapping):
        return {str(key): value for key, value in style.items()}
    raise ValueError(f"style inválido: {type(style).__name__}")


def _requests_ken_burns(
    data: Mapping[str, object], style_data: Mapping[str, object] | None
) -> bool:
    if bool(data.get("ken_burns")):
        return True
    if style_data is not None and bool(style_data.get("ken_burns")):
        return True
    for source in (data, style_data or {}):
        if str(source.get("motion_effect", "")) == "ken_burns_subtle":
            return True
    return False


def _build_template_payload(
    base_payload: Mapping[str, object],
    style: object,
    wallpapers_dir: Path | None,
    ken_burns: bool = False,
) -> tuple[dict[str, object], bool, bool]:
    data = dict(base_payload)
    if ken_burns:
        data["ken_burns"] = True
    style_data = _style_payload(style)
    transparent = False
    style_alpha = False
    if style_data is None:
        existing_style = data.get("style")
        if isinstance(existing_style, Mapping):
            style_data = dict(existing_style)
    if style_data is not None:
        raw_wallpaper = style_data.get("wallpaper")
        if isinstance(raw_wallpaper, Mapping):
            wallpaper = WallpaperConfig.model_validate(dict(raw_wallpaper))
            resolved_wallpaper, transparent = resolve_wallpaper_for_render(
                wallpaper, wallpapers_dir
            )
            style_data["wallpaper"] = resolved_wallpaper.model_dump(mode="json")
            if transparent:
                style_data["alpha"] = True
        if _requests_ken_burns(data, style_data):
            style_data["motion_effect"] = "ken_burns_subtle"
        data["style"] = style_data
        style_alpha = bool(style_data.get("alpha", False))
    elif _requests_ken_burns(data, None):
        data["style"] = {"motion_effect": "ken_burns_subtle"}
    return data, transparent, style_alpha


def _schema_type_for_value(value: object) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "string"


def inspect_html_template_schema(
    template_record: HtmlTemplateRecord,
) -> dict[str, object]:
    """Introspecção dos slots/placeholders e do sample de um template HTML."""
    raw_html = Path(template_record.file_path).read_text(encoding="utf-8-sig")
    field_names: list[str] = []
    for match in _HTML_SLOT_RE.finditer(raw_html):
        name = str(match.group(1) or match.group(2) or "").strip()
        if name and name not in field_names:
            field_names.append(name)
    sample_data = dict(template_record.sample_data or {})
    for key in sample_data:
        name = str(key).strip()
        if name and name not in field_names:
            field_names.append(name)
    lorem_sample: dict[str, object] = dict(LOREM_IPSUM_SAMPLE)
    lorem_sample.update(sample_data)
    fields: list[dict[str, object]] = []
    for name in field_names:
        value = lorem_sample.get(name)
        if name not in lorem_sample or value is None or value == "":
            value = "Lorem Ipsum"
            lorem_sample[name] = value
        fields.append(
            {
                "name": name,
                "type": _schema_type_for_value(
                    sample_data.get(name, value)
                ),
                "required": False,
                "default": value,
                "options": None,
            }
        )
    return {
        "id": template_record.slug,
        "slug": template_record.slug,
        "category": "html_template",
        "label": template_record.name,
        "name": template_record.name,
        "description": template_record.description,
        "default_duration_sec": float(template_record.default_duration_sec),
        "tags": list(template_record.tags),
        "labels": list(template_record.labels),
        "fields": fields,
        "example": dict(lorem_sample),
        "lorem_sample": lorem_sample,
        "supports": {"wallpaper": True, "alpha": True, "ken_burns": True},
    }


def inspect_any_template_schema(
    slug_or_kind: str, repo: object | None = None
) -> dict[str, object]:
    """Resolve schema de um card (kind) ou de um template HTML (slug)."""
    from .cards import CARD_REGISTRY, get_card_schema

    DbTemplateRecord = HtmlTemplateRecord

    clean = str(slug_or_kind or "").strip()
    if not clean:
        raise ValueError("slug_or_kind não pode ser vazio")
    if clean in CARD_REGISTRY:
        return get_card_schema(clean)
    record: DbTemplateRecord | None = None
    if repo is not None:
        getter = getattr(repo, "get_html_template", None)
        if callable(getter):
            found = getter(clean)
            if found is not None:
                record = cast(DbTemplateRecord, found)
        if record is None:
            lister = getattr(repo, "list_html_templates", None)
            if callable(lister):
                for item in cast(list[DbTemplateRecord], lister()):
                    if str(item.slug) == clean:
                        record = item
                        break
    if record is None and _SAFE_SLUG_RE.match(clean):
        templates_root = _TEMPLATES_DIR.resolve()
        package_path = (_TEMPLATES_DIR / f"{clean}.html").resolve()
        if (
            package_path.is_relative_to(templates_root)
            and package_path.is_file()
        ):
            now = datetime.now(UTC)
            record = DbTemplateRecord(
                id=-1,
                slug=clean,
                name=clean.replace("_", " ").title(),
                description="Template HTML built-in.",
                file_path=package_path,
                sample_data={},
                default_duration_sec=5.0,
                tags=["tipo:template"],
                labels=[],
                created_at=now,
                updated_at=now,
            )
    if record is None:
        raise ValueError(f"template não encontrado: {clean!r}")
    return inspect_html_template_schema(record)


def _free_html_harness(raw_html: str) -> str:
    encoded = base64.b64encode(raw_html.encode("utf-8")).decode("ascii")
    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Managed HTML Template</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{ width: 100%; height: 100%; overflow: hidden; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(1200px 800px at 30% 20%, #24344d 0%, #0b1220 60%, #05080f 100%);
    display: grid; place-items: center;
  }}
  body.alpha {{ background: transparent; }}
  #stage {{ width: 100%; height: 100%; display: grid; place-items: center; padding: 24px; }}
  #card {{
    width: min(1120px, 92vw);
    max-height: 92vh;
    padding: 32px;
    overflow: hidden;
    transform-origin: center center;
    will-change: transform, opacity;
  }}
</style>
</head>
<body>
<div id="stage"><div id="card"></div></div>
<script src="{_COMMON_JS_URI}"></script>
<script>
(function () {{
  "use strict";
  var state = null;
  var cardEl = null;
  var markEl = null;
  var styleObj = null;
  var Common = window.__BrollCommon;

  function decodeBase64Utf8(encoded) {{
    var binary = atob(encoded);
    var bytes = new Uint8Array(binary.length);
    for (var i = 0; i < binary.length; i += 1) {{
      bytes[i] = binary.charCodeAt(i);
    }}
    if (typeof TextDecoder !== "undefined") {{
      return new TextDecoder("utf-8").decode(bytes);
    }}
    return decodeURIComponent(escape(binary));
  }}

  function stateValue(key) {{
    if (!state || !Object.prototype.hasOwnProperty.call(state, key)) {{
      return undefined;
    }}
    return state[key];
  }}

  function escapeHtml(text) {{
    return String(text).replace(/[&<>"']/g, function (ch) {{
      if (ch === "&") {{ return "&amp;"; }}
      if (ch === "<") {{ return "&lt;"; }}
      if (ch === ">") {{ return "&gt;"; }}
      if (ch === '"') {{ return "&quot;"; }}
      return "&#39;";
    }});
  }}

  function interpolate(raw) {{
    return raw.replace(/\\{{\\{{\\s*([a-zA-Z0-9_-]+)\\s*\\}}\\}}/g, function (_m, key) {{
      var value = stateValue(key);
      if (value === undefined || value === null || typeof value === "object") {{
        return "";
      }}
      return escapeHtml(value);
    }});
  }}

  window.__initTemplate = async function (payload) {{
    state = payload || {{}};
    styleObj = (state.style && typeof state.style === "object") ? state.style : null;
    cardEl = document.getElementById("card");
    markEl = null;
    var rawText = decodeBase64Utf8("{encoded}");
    var alphaOn = state.alpha === true || (styleObj && styleObj.alpha === true);
    document.body.className = alphaOn ? "alpha" : "";
    var stage = document.getElementById("stage");
    document.querySelectorAll('style[data-broll-raw-style="1"]').forEach(function (node) {{
      node.remove();
    }});
    if (cardEl) {{ cardEl.replaceChildren(); }}
    var parser = new DOMParser();
    var parsed = parser.parseFromString(interpolate(rawText), "text/html");
    Array.prototype.forEach.call(parsed.querySelectorAll("style"), function (styleNode) {{
      var clonedStyle = document.importNode(styleNode, true);
      clonedStyle.setAttribute("data-broll-raw-style", "1");
      document.head.appendChild(clonedStyle);
    }});
    if (cardEl) {{
      Array.prototype.forEach.call(parsed.body.childNodes, function (node) {{
        if (
          node.nodeType === 1
          && (String(node.tagName).toUpperCase() === "STYLE"
            || String(node.tagName).toUpperCase() === "SCRIPT")
        ) {{
          return;
        }}
        cardEl.appendChild(document.importNode(node, true));
      }});
      Array.prototype.forEach.call(cardEl.querySelectorAll("[data-slot]"), function (slotEl) {{
        var key = slotEl.getAttribute("data-slot") || "";
        if (!Object.prototype.hasOwnProperty.call(state, key)) {{ return; }}
        var value = state[key];
        if (value === null || value === undefined) {{
          slotEl.textContent = "";
        }} else if (typeof value !== "object") {{
          slotEl.textContent = String(value);
        }}
      }});
    }}
    if (styleObj && styleObj.wallpaper && !alphaOn) {{
      Common.applyWallpaper(stage, styleObj.wallpaper);
    }}
    if (cardEl && styleObj && Object.keys(styleObj).length > 0) {{
      Common.applyCardStyle(cardEl, styleObj, state);
    }}
    if (document.fonts && document.fonts.ready) {{ await document.fonts.ready; }}
    if (cardEl) {{ await Common.waitForImages(cardEl); }}
    window.__renderFrame(0, 2);
    return true;
  }};

  window.__renderFrame = function (frameIndex, totalFrames) {{
    if (!cardEl) {{ return true; }}
    return Common.applyCardMotionV2(
      cardEl, markEl, styleObj || {{}}, frameIndex, totalFrames
    );
  }};
}})();
</script>
</body>
</html>
"""


def prepare_animatable_html(raw_html: str, output_html: Path) -> Path:
    """Grava template completo ou encapsula HTML livre em harness animável offline."""
    output = Path(output_html)
    output.parent.mkdir(parents=True, exist_ok=True)
    text = str(raw_html or "")
    if "__initTemplate" in text and "__renderFrame" in text:
        resolved = _COMMON_SCRIPT_RE.sub(f'src="{_COMMON_JS_URI}"', text)
        write_text_atomic(output, resolved, encoding="utf-8")
        return output
    harness = _free_html_harness(text)
    write_text_atomic(output, harness, encoding="utf-8")
    return output


def preview_managed_template_lorem(
    template_record: HtmlTemplateRecord,
    output_png: Path,
    *,
    sample_data: Mapping[str, object] | None = None,
    style: object = None,
    aspect_preset: AspectPreset = "landscape_16_9",
    sample_t: float = 0.5,
    wallpapers_dir: Path | None = None,
    ken_burns: bool = False,
) -> Path:
    """Gera preview PNG usando dados "Lorem Ipsum" (ou ``sample_data``)."""
    try:
        parsed_sample_t = float(sample_t)
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid_sample_t") from exc
    if not math.isfinite(parsed_sample_t):
        raise ValueError("invalid_sample_t")
    raw_html = Path(template_record.file_path).read_text(encoding="utf-8-sig")
    if sample_data:
        base_payload: Mapping[str, object] = sample_data
    elif template_record.sample_data:
        base_payload = template_record.sample_data
    else:
        base_payload = LOREM_IPSUM_SAMPLE
    data, transparent, style_alpha = _build_template_payload(
        base_payload, style, wallpapers_dir, ken_burns=ken_burns
    )
    alpha = bool(transparent or style_alpha or data.get("alpha", False))
    width, height = resolve_aspect_dimensions(aspect_preset)
    destination = Path(output_png)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="broll-tpl-preview-") as temp_dir:
        prepared = prepare_animatable_html(
            raw_html, Path(temp_dir) / "prepared.html"
        )
        render_preview_png(
            prepared,
            data,
            destination,
            width=width,
            height=height,
            sample_t=parsed_sample_t,
            alpha=alpha,
        )
    return destination


def _resolve_managed_render_options(
    options: RenderOptions | None,
    *,
    aspect_preset: AspectPreset,
    transparent: bool,
    style_alpha: bool,
) -> tuple[RenderOptions, bool]:
    width, height = resolve_aspect_dimensions(aspect_preset)
    if options is None:
        resolved_options = RenderOptions(
            width=width,
            height=height,
            alpha=bool(transparent or style_alpha),
        )
    else:
        resolved_options = options
        if aspect_preset != "landscape_16_9":
            resolved_options = resolved_options.model_copy(
                update={"width": width, "height": height}
            )
        if transparent or style_alpha:
            resolved_options = resolved_options.model_copy(
                update={"alpha": True}
            )
    effective_alpha = bool(resolved_options.alpha or transparent or style_alpha)
    encode_options = resolved_options.model_copy(
        update={"alpha": effective_alpha}
    )
    return encode_options, effective_alpha


def render_managed_template(
    template_record: HtmlTemplateRecord,
    output_video: Path,
    *,
    payload: Mapping[str, object] | None = None,
    style: object = None,
    options: RenderOptions | None = None,
    aspect_preset: AspectPreset = "landscape_16_9",
    wallpapers_dir: Path | None = None,
    cancel_event: threading.Event | None = None,
    ken_burns: bool = False,
) -> MediaInfo:
    """Renderiza vídeo de um template HTML gerenciado (completo ou HTML livre)."""
    raw_html = Path(template_record.file_path).read_text(encoding="utf-8-sig")
    if payload is not None:
        base_payload: Mapping[str, object] = payload
    elif template_record.sample_data:
        base_payload = template_record.sample_data
    else:
        base_payload = LOREM_IPSUM_SAMPLE
    data, transparent, style_alpha = _build_template_payload(
        base_payload, style, wallpapers_dir, ken_burns=ken_burns
    )
    encode_options, effective_alpha = _resolve_managed_render_options(
        options,
        aspect_preset=aspect_preset,
        transparent=transparent,
        style_alpha=style_alpha,
    )
    data["alpha"] = bool(data.get("alpha", False) or effective_alpha)
    destination = Path(output_video)
    with tempfile.TemporaryDirectory(prefix="broll-tpl-render-") as temp_dir:
        prepared = prepare_animatable_html(
            raw_html, Path(temp_dir) / "prepared.html"
        )
        return render_html_template(
            prepared,
            data,
            destination,
            encode_options,
            cancel_event,
        )


__all__ = [
    "LOREM_IPSUM_SAMPLE",
    "inspect_any_template_schema",
    "inspect_html_template_schema",
    "prepare_animatable_html",
    "preview_managed_template_lorem",
    "render_managed_template",
]
