"""Registro unificado dos 13 tipos de card de B-roll (v0.11)."""

from __future__ import annotations

import math
import threading
import types
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field

from .compat import (
    KenBurnsMotion,
    VideoLookEffect,
    VideoTransitionEffect,
    ViewportMode,
)
from .renderer import (
    HeadlineCardPayload,
    QuoteCardPayload,
    RenderOptions,
    TweetCardPayload,
    render_headline_card,
    render_html_template,
    render_preview_png,
    render_quote_card,
    render_tweet_card,
)
from .styles_config import (
    ASPECT_DIMENSIONS,
    CARD_STYLE_PRESETS,
    EASING_CATALOG,
    AspectPreset,
    CardEntryEffect,
    CardExitEffect,
    CardHighlightStyle,
    CardMotionEffect,
    CardStyleConfig,
    CardTheme,
    resolve_aspect_dimensions,
)
from .wallpapers import (
    WALLPAPER_PRESETS,
    resolve_wallpaper_for_render,
)

CardKind = Literal[
    "tweet",
    "headline",
    "quote",
    "stat",
    "comparison",
    "chart",
    "code",
    "list_timeline",
    "social_comment",
    "news_brief",
    "lower_third",
    "chapter_title",
    "metric_grid",
]

_TEMPLATES_DIR = Path(__file__).parent / "templates"


class StatCardPayload(BaseModel):
    """Payload do card de número/KPI."""

    model_config = ConfigDict(allow_inf_nan=False)

    label: str
    value: float
    prefix: str = ""
    suffix: str = ""
    decimals: int = Field(default=0, ge=0, le=4)
    delta_text: str = ""
    delta_direction: Literal["up", "down", "neutral"] = "up"
    subtitle: str = ""
    source_label: str = ""
    progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    animate_counter: bool = True
    alpha: bool = False
    style: CardStyleConfig | None = None


class ComparisonItem(BaseModel):
    """Uma linha do card de comparação."""

    model_config = ConfigDict(allow_inf_nan=False)

    label: str
    left_value: str
    right_value: str
    winner: Literal["none", "left", "right"] = "none"


class ComparisonCardPayload(BaseModel):
    """Payload do card de comparação/Versus."""

    model_config = ConfigDict(allow_inf_nan=False)

    title: str
    left_title: str
    right_title: str
    items: list[ComparisonItem] = Field(min_length=1, max_length=8)
    subtitle: str = ""
    source_label: str = ""
    highlight_side: Literal["none", "left", "right"] = "none"
    alpha: bool = False
    style: CardStyleConfig | None = None


class ChartBarItem(BaseModel):
    """Uma barra do card de gráfico."""

    model_config = ConfigDict(allow_inf_nan=False)

    label: str
    value: float = Field(ge=0.0)
    display_value: str = ""
    highlighted: bool = False
    color: str = ""


class ChartCardPayload(BaseModel):
    """Payload do card de gráfico de barras."""

    model_config = ConfigDict(allow_inf_nan=False)

    title: str
    items: list[ChartBarItem] = Field(min_length=2, max_length=10)
    chart_orientation: Literal["horizontal", "vertical"] = "horizontal"
    unit: str = ""
    subtitle: str = ""
    source_label: str = ""
    alpha: bool = False
    style: CardStyleConfig | None = None


class CodeCardPayload(BaseModel):
    """Payload do card de código/terminal."""

    model_config = ConfigDict(allow_inf_nan=False)

    code: str
    title: str = "terminal"
    language: Literal["python", "javascript", "bash", "json", "prompt", "text"] = "python"
    highlight_lines: list[int] = Field(default_factory=list)
    output_text: str = ""
    typewriter: bool = True
    show_line_numbers: bool = True
    alpha: bool = False
    style: CardStyleConfig | None = None


class ListTimelineItem(BaseModel):
    """Um item do card de lista/timeline."""

    model_config = ConfigDict(allow_inf_nan=False)

    title: str
    detail: str = ""
    marker: str = ""
    done: bool = False


class ListTimelineCardPayload(BaseModel):
    """Payload do card de lista/checklist/timeline."""

    model_config = ConfigDict(allow_inf_nan=False)

    title: str
    items: list[ListTimelineItem] = Field(min_length=1, max_length=8)
    layout: Literal["checklist", "numbered", "timeline"] = "numbered"
    subtitle: str = ""
    source_label: str = ""
    stagger_reveal: bool = True
    alpha: bool = False
    style: CardStyleConfig | None = None


class SocialCommentCardPayload(BaseModel):
    """Payload do card de comentário/post social."""

    model_config = ConfigDict(allow_inf_nan=False)

    platform: Literal[
        "youtube", "reddit", "linkedin", "github", "callout", "definition"
    ] = "youtube"
    author_name: str
    author_meta: str = ""
    text: str
    highlight_phrase: str | None = None
    likes: int | None = None
    replies_count: int | None = None
    reply_author: str = ""
    reply_text: str = ""
    created_at: str = ""
    alpha: bool = False
    style: CardStyleConfig | None = None


class NewsBriefCardPayload(BaseModel):
    """Payload do card de notícia resumida (dados base, sem corpo da matéria)."""

    model_config = ConfigDict(allow_inf_nan=False)

    source_name: str
    headline: str
    category: str = ""
    published_at: str = ""
    summary: str = ""
    key_points: list[str] = Field(default_factory=list, max_length=4)
    source_domain: str = ""
    image_data_uri: str | None = None
    highlight_phrase: str | None = None
    alpha: bool = False
    style: CardStyleConfig | None = None


class LowerThirdCardPayload(BaseModel):
    """Payload de tarja inferior animada (ideal em alpha)."""

    model_config = ConfigDict(allow_inf_nan=False)

    title: str
    subtitle: str = ""
    kicker: str = ""
    position: Literal[
        "bottom_left", "bottom_center", "bottom_right", "top_left"
    ] = "bottom_left"
    alpha: bool = True
    style: CardStyleConfig | None = None


class ChapterTitleCardPayload(BaseModel):
    """Payload de tela de abertura de capítulo."""

    model_config = ConfigDict(allow_inf_nan=False)

    chapter_number: str = "01"
    title: str
    subtitle: str = ""
    align: Literal["left", "center"] = "center"
    alpha: bool = False
    style: CardStyleConfig | None = None


class MetricGridItem(BaseModel):
    """Um item da grade de métricas/specs."""

    model_config = ConfigDict(allow_inf_nan=False)

    label: str
    value: str
    detail: str = ""
    highlighted: bool = False


class MetricGridCardPayload(BaseModel):
    """Payload de grade 2–6 métricas/specs com revelação em cascata."""

    model_config = ConfigDict(allow_inf_nan=False)

    title: str
    items: list[MetricGridItem] = Field(min_length=2, max_length=6)
    columns: Literal[2, 3] = 2
    subtitle: str = ""
    source_label: str = ""
    stagger_reveal: bool = True
    alpha: bool = False
    style: CardStyleConfig | None = None


@dataclass(frozen=True)
class CardTemplateInfo:
    """Metadados de um tipo de card no registro unificado."""

    kind: CardKind
    label: str
    description: str
    default_tag: str
    template_name: str
    payload_model: type[BaseModel]
    example: dict[str, Any]


CARD_REGISTRY: dict[CardKind, CardTemplateInfo] = {
    "tweet": CardTemplateInfo(
        kind="tweet",
        label="Tweet / X",
        description="Post estilo rede social com autor, texto e métricas.",
        default_tag="tipo:tweet",
        template_name="tweet_card.html",
        payload_model=TweetCardPayload,
        example={
            "author_name": "Sam Altman",
            "author_handle": "sama",
            "text": "Modelos locais estão ficando mais fortes a cada mês.",
            "highlight_phrase": "mais fortes",
            "likes": 4200,
            "retweets": 310,
        },
    ),
    "headline": CardTemplateInfo(
        kind="headline",
        label="Manchete",
        description="Manchete de artigo/notícia com fonte e subtítulo.",
        default_tag="tipo:headline",
        template_name="headline_card.html",
        payload_model=HeadlineCardPayload,
        example={
            "source_name": "Tech Daily",
            "headline": "O futuro chega mais rápido do que parece",
            "subtitle": "Modelos locais ficam mais fortes a cada mês.",
            "published_at": "15 jan 2026",
            "highlight_phrase": "mais rápido",
        },
    ),
    "quote": CardTemplateInfo(
        kind="quote",
        label="Citação",
        description="Citação com autor, contexto e fonte.",
        default_tag="tipo:quote",
        template_name="quote_card.html",
        payload_model=QuoteCardPayload,
        example={
            "quote": "A melhor forma de prever o futuro é inventá-lo",
            "author": "Alan Kay",
            "context": "Engenheiro de computação",
            "source_label": "entrevista, 1971",
            "highlight_phrase": "inventá-lo",
        },
    ),
    "stat": CardTemplateInfo(
        kind="stat",
        label="Número / KPI",
        description="Número grande animado com delta, barra de progresso e fonte.",
        default_tag="tipo:stat",
        template_name="stat_card.html",
        payload_model=StatCardPayload,
        example={
            "label": "Usuários ativos",
            "value": 128450,
            "delta_text": "12% este mês",
            "delta_direction": "up",
            "subtitle": "Crescimento recorde de assinantes",
            "source_label": "Fonte: relatório interno 2026",
            "progress_pct": 72.0,
        },
    ),
    "comparison": CardTemplateInfo(
        kind="comparison",
        label="Comparação",
        description="Comparativo Antes vs Depois / A vs B com vencedor destacado.",
        default_tag="tipo:comparison",
        template_name="comparison_card.html",
        payload_model=ComparisonCardPayload,
        example={
            "title": "Antes vs Depois",
            "left_title": "Antes",
            "right_title": "Depois",
            "items": [
                {
                    "label": "Tempo de edição",
                    "left_value": "2h",
                    "right_value": "20min",
                    "winner": "right",
                },
                {
                    "label": "Custo mensal",
                    "left_value": "R$ 400",
                    "right_value": "R$ 0",
                    "winner": "right",
                },
                {
                    "label": "Retrabalho",
                    "left_value": "Alto",
                    "right_value": "Baixo",
                    "winner": "right",
                },
            ],
            "subtitle": "Fluxo com automação local",
        },
    ),
    "chart": CardTemplateInfo(
        kind="chart",
        label="Gráfico",
        description="Gráfico de barras horizontais/verticais com crescimento animado.",
        default_tag="tipo:chart",
        template_name="chart_card.html",
        payload_model=ChartCardPayload,
        example={
            "title": "Crescimento mensal",
            "items": [
                {"label": "Jan", "value": 12},
                {"label": "Fev", "value": 19},
                {"label": "Mar", "value": 27},
                {"label": "Abr", "value": 41, "highlighted": True},
            ],
            "subtitle": "Assinantes em milhares",
        },
    ),
    "code": CardTemplateInfo(
        kind="code",
        label="Código / Terminal",
        description="Janela de editor/terminal com syntax highlight seguro e typewriter.",
        default_tag="tipo:code",
        template_name="code_card.html",
        payload_model=CodeCardPayload,
        example={
            "code": "def soma(a, b):\n    return a + b\n\nprint(soma(20, 22))",
            "title": "exemplo.py",
            "language": "python",
            "highlight_lines": [2],
            "output_text": "42",
        },
    ),
    "list_timeline": CardTemplateInfo(
        kind="list_timeline",
        label="Lista / Timeline",
        description="Lista, checklist ou linha do tempo com revelação sequencial.",
        default_tag="tipo:list",
        template_name="list_timeline_card.html",
        payload_model=ListTimelineCardPayload,
        example={
            "title": "Roteiro do vídeo",
            "items": [
                {"title": "Gancho inicial", "detail": "Primeiros 30 segundos", "done": True},
                {"title": "Demonstração", "detail": "Produto em ação"},
                {"title": "Depoimento", "detail": "Cliente real"},
                {"title": "Chamada final", "detail": "Link na descrição"},
            ],
            "layout": "checklist",
        },
    ),
    "social_comment": CardTemplateInfo(
        kind="social_comment",
        label="Comentário Social",
        description="Comentário/post multi-plataforma (YouTube, Reddit, LinkedIn, GitHub).",
        default_tag="tipo:comment",
        template_name="social_comment_card.html",
        payload_model=SocialCommentCardPayload,
        example={
            "platform": "youtube",
            "author_name": "Marina Silva",
            "author_meta": "@marina.dev",
            "text": "Esse fluxo local economizou horas de edição toda semana.",
            "highlight_phrase": "economizou horas",
            "likes": 1284,
            "replies_count": 96,
            "created_at": "há 2 dias",
        },
    ),
    "news_brief": CardTemplateInfo(
        kind="news_brief",
        label="Notícia Resumida",
        description=(
            "Card de notícia com veículo, categoria, data, manchete, "
            "resumo e pontos-chave."
        ),
        default_tag="tipo:news",
        template_name="news_brief_card.html",
        payload_model=NewsBriefCardPayload,
        example={
            "source_name": "Tech Daily",
            "category": "Tecnologia",
            "published_at": "15 jan 2026",
            "headline": "Modelos locais aceleram produção de vídeo em 2026",
            "summary": "Ferramentas offline reduzem custos e mantêm controle editorial.",
            "key_points": [
                "Renderização local sem APIs pagas",
                "Fluxo reprodutível em qualquer máquina",
            ],
            "source_domain": "techdaily.example",
            "highlight_phrase": "Modelos locais",
        },
    ),
    "lower_third": CardTemplateInfo(
        kind="lower_third",
        label="Tarja Inferior",
        description="Tarja inferior animada com nome, cargo e barra de acento em alpha.",
        default_tag="tipo:lower-third",
        template_name="lower_third_card.html",
        payload_model=LowerThirdCardPayload,
        example={
            "kicker": "Entrevista",
            "title": "Marina Silva",
            "subtitle": "Diretora de Produto",
            "position": "bottom_left",
        },
    ),
    "chapter_title": CardTemplateInfo(
        kind="chapter_title",
        label="Abertura de Capítulo",
        description="Tela de abertura de capítulo com número, título, subtítulo e linha animada.",
        default_tag="tipo:chapter",
        template_name="chapter_title_card.html",
        payload_model=ChapterTitleCardPayload,
        example={
            "chapter_number": "01",
            "title": "O começo da jornada",
            "subtitle": "Como tudo mudou em 2026",
            "align": "center",
        },
    ),
    "metric_grid": CardTemplateInfo(
        kind="metric_grid",
        label="Grade de Métricas",
        description="Grade 2–6 métricas ou specs lado a lado com revelação sequencial.",
        default_tag="tipo:metrics",
        template_name="metric_grid_card.html",
        payload_model=MetricGridCardPayload,
        example={
            "title": "Resultados do trimestre",
            "subtitle": "Indicadores principais",
            "columns": 2,
            "items": [
                {
                    "label": "Receita",
                    "value": "R$ 2,4 mi",
                    "detail": "+32% ano a ano",
                    "highlighted": True,
                },
                {
                    "label": "Clientes",
                    "value": "12.400",
                    "detail": "Ativos no período",
                },
                {"label": "Retenção", "value": "94%", "detail": "Churn em queda"},
                {"label": "NPS", "value": "78", "detail": "Meta: 70"},
            ],
            "source_label": "Fonte: relatório interno",
        },
    ),
}

CARD_EXAMPLES: dict[CardKind, dict[str, Any]] = {
    kind: dict(info.example) for kind, info in CARD_REGISTRY.items()
}

_LEGACY_RENDERERS: dict[str, Callable[..., Any]] = {
    "tweet": render_tweet_card,
    "headline": render_headline_card,
    "quote": render_quote_card,
}


def _validate_payload(
    info: CardTemplateInfo,
    payload: BaseModel | Mapping[str, object],
    style_preset: str | None,
) -> BaseModel:
    if isinstance(payload, BaseModel):
        raw: Mapping[str, object] = payload.model_dump(mode="json")
    elif isinstance(payload, Mapping):
        raw = payload
    else:
        raise ValueError(f"payload inválido para o card {info.kind!r}: {type(payload).__name__}")
    validated = info.payload_model.model_validate(dict(raw))
    if style_preset is not None and getattr(validated, "style", None) is None:
        preset = CARD_STYLE_PRESETS.get(style_preset)
        if preset is None:
            raise ValueError(f"style_preset desconhecido: {style_preset!r}")
        validated = validated.model_copy(update={"style": preset})
    return validated


def _info_for_kind(kind: CardKind) -> CardTemplateInfo:
    info = CARD_REGISTRY.get(kind)
    if info is None:
        raise ValueError(f"kind de card desconhecido: {kind!r}")
    return info


def _unwrap_optional_annotation(annotation: Any) -> Any:
    origin = get_origin(annotation)
    if origin in (Union, types.UnionType):
        non_none = [
            arg for arg in get_args(annotation) if arg is not type(None)
        ]
        if len(non_none) == 1:
            return _unwrap_optional_annotation(non_none[0])
    return annotation


def _schema_type_for_annotation(annotation: Any) -> str:
    resolved = _unwrap_optional_annotation(annotation)
    origin = get_origin(resolved)
    if origin is Literal:
        values = get_args(resolved)
        if values and all(isinstance(value, bool) for value in values):
            return "boolean"
        if values and all(
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            for value in values
        ):
            return "number"
        return "string"
    if resolved is bool:
        return "boolean"
    if resolved in (int, float):
        return "number"
    if resolved is str:
        return "string"
    if origin in (list, tuple, set, frozenset):
        return "array"
    if origin is dict:
        return "object"
    if isinstance(resolved, type) and issubclass(resolved, BaseModel):
        return "object"
    return "string"


def _schema_options_for_annotation(annotation: Any) -> list[str] | None:
    resolved = _unwrap_optional_annotation(annotation)
    if get_origin(resolved) is Literal:
        return [str(value) for value in get_args(resolved)]
    return None


def _schema_default_for_field(field_info: Any, required: bool) -> object:
    if required:
        return None
    value = field_info.get_default(call_default_factory=True)
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return list(value)
    if isinstance(value, dict):
        return dict(value)
    return value


def get_card_schema(kind: CardKind) -> dict[str, object]:
    """Retorna schema introspectável dos campos/opções de um card."""
    info = _info_for_kind(kind)
    fields: list[dict[str, object]] = []
    for name, field_info in info.payload_model.model_fields.items():
        required = bool(field_info.is_required())
        fields.append(
            {
                "name": name,
                "type": _schema_type_for_annotation(field_info.annotation),
                "required": required,
                "default": _schema_default_for_field(field_info, required),
                "options": _schema_options_for_annotation(
                    field_info.annotation
                ),
            }
        )
    return {
        "id": info.kind,
        "category": "card",
        "label": info.label,
        "description": info.description,
        "default_tag": info.default_tag,
        "fields": fields,
        "example": dict(info.example),
        "supports": {"wallpaper": True, "alpha": True, "ken_burns": True},
    }


def _apply_card_wallpaper(
    validated: BaseModel,
    wallpapers_dir: Path | None,
) -> tuple[BaseModel, bool]:
    """Resolve wallpaper de imagem e força alpha para wallpaper transparente."""
    style = getattr(validated, "style", None)
    if not isinstance(style, CardStyleConfig) or style.wallpaper is None:
        return validated, False
    resolved_wallpaper, transparent = resolve_wallpaper_for_render(
        style.wallpaper, wallpapers_dir
    )
    if resolved_wallpaper is style.wallpaper and not transparent:
        return validated, False
    style_update: dict[str, Any] = {"wallpaper": resolved_wallpaper}
    if transparent:
        style_update["alpha"] = True
    new_style = style.model_copy(update=style_update)
    return validated.model_copy(update={"style": new_style}), transparent


def _card_payload_alpha(validated: BaseModel) -> bool:
    style = getattr(validated, "style", None)
    style_alpha = bool(isinstance(style, CardStyleConfig) and style.alpha)
    return bool(getattr(validated, "alpha", False) or style_alpha)


def _resolve_card_render_options(
    options: RenderOptions | None,
    *,
    aspect_preset: AspectPreset,
    transparent: bool,
) -> tuple[RenderOptions, bool]:
    width, height = resolve_aspect_dimensions(aspect_preset)
    if options is None:
        resolved_options = RenderOptions(
            width=width, height=height, alpha=transparent
        )
    else:
        resolved_options = options
        if aspect_preset != "landscape_16_9":
            # Proporção explícita vence as dimensões default do options
            # (fps/duração/encoder do options são preservados).
            resolved_options = resolved_options.model_copy(
                update={"width": width, "height": height}
            )
        if transparent:
            resolved_options = resolved_options.model_copy(
                update={"alpha": True}
            )
    effective_alpha = bool(resolved_options.alpha or transparent)
    encode_options = resolved_options.model_copy(
        update={"alpha": effective_alpha}
    )
    return encode_options, effective_alpha


def render_card(
    kind: CardKind,
    payload: BaseModel | Mapping[str, object],
    output_path: Path,
    options: RenderOptions | None = None,
    *,
    style_preset: str | None = None,
    aspect_preset: AspectPreset = "landscape_16_9",
    cancel_event: threading.Event | None = None,
    wallpapers_dir: Path | None = None,
) -> Any:
    """Renderiza um card (13 tipos) para vídeo via registro unificado."""
    info = _info_for_kind(kind)
    validated = _validate_payload(info, payload, style_preset)
    validated, transparent = _apply_card_wallpaper(validated, wallpapers_dir)
    encode_options, effective_alpha = _resolve_card_render_options(
        options,
        aspect_preset=aspect_preset,
        transparent=transparent,
    )
    legacy_renderer = _LEGACY_RENDERERS.get(kind)
    if legacy_renderer is not None:
        validated_any: Any = validated
        return legacy_renderer(validated_any, Path(output_path), encode_options)
    data: dict[str, object] = validated.model_dump(mode="json")
    data["alpha"] = bool(_card_payload_alpha(validated) or effective_alpha)
    return render_html_template(
        _TEMPLATES_DIR / info.template_name,
        data,
        Path(output_path),
        encode_options,
        cancel_event,
    )


def preview_card_png(
    kind: CardKind,
    payload: BaseModel | Mapping[str, object],
    output_png: Path,
    *,
    sample_t: float = 0.5,
    style_preset: str | None = None,
    aspect_preset: AspectPreset = "landscape_16_9",
    alpha: bool | None = None,
    wallpapers_dir: Path | None = None,
) -> Path:
    """Gera PNG de preview de um card em ``sample_t`` (barato)."""
    try:
        parsed_sample_t = float(sample_t)
    except (OverflowError, TypeError, ValueError) as exc:
        raise ValueError("invalid_sample_t") from exc
    if not math.isfinite(parsed_sample_t):
        raise ValueError("invalid_sample_t")
    info = _info_for_kind(kind)
    validated = _validate_payload(info, payload, style_preset)
    validated, transparent = _apply_card_wallpaper(validated, wallpapers_dir)
    width, height = resolve_aspect_dimensions(aspect_preset)
    effective_alpha = (
        bool(alpha) if alpha is not None else _card_payload_alpha(validated)
    )
    if transparent:
        effective_alpha = True
    data: dict[str, object] = validated.model_dump(mode="json")
    data["alpha"] = effective_alpha
    return render_preview_png(
        _TEMPLATES_DIR / info.template_name,
        data,
        Path(output_png),
        width=width,
        height=height,
        sample_t=parsed_sample_t,
        alpha=effective_alpha,
    )


def get_card_catalog(
    custom_presets: Mapping[str, CardStyleConfig] | None = None,
) -> dict[str, object]:
    """Catálogo completo: 13 cards, presets, efeitos, curvas e wallpapers."""
    presets: dict[str, object] = {
        name: preset.model_dump(mode="json")
        for name, preset in CARD_STYLE_PRESETS.items()
    }
    if custom_presets:
        for name, preset in custom_presets.items():
            presets[name] = preset.model_dump(mode="json")
    return {
        "cards": [
            {
                "kind": info.kind,
                "label": info.label,
                "description": info.description,
                "default_tag": info.default_tag,
                "example": dict(info.example),
            }
            for info in CARD_REGISTRY.values()
        ],
        "style_presets": presets,
        "themes": list(get_args(CardTheme)),
        "entry_effects": list(get_args(CardEntryEffect)),
        "exit_effects": list(get_args(CardExitEffect)),
        "motion_effects": list(get_args(CardMotionEffect)),
        "highlight_styles": list(get_args(CardHighlightStyle)),
        "look_effects": list(get_args(VideoLookEffect)),
        "transition_effects": list(get_args(VideoTransitionEffect)),
        "ken_burns_motions": list(get_args(KenBurnsMotion)),
        "aspects": {
            name: [int(w), int(h)] for name, (w, h) in ASPECT_DIMENSIONS.items()
        },
        "easings": [
            {
                "id": name,
                "label": entry["label"],
                "description": entry["description"],
            }
            for name, entry in EASING_CATALOG.items()
        ],
        "wallpaper_presets": [
            {
                "id": name,
                "label": str(preset["label"]),
                "preview_css": str(preset["preview_css"]),
            }
            for name, preset in WALLPAPER_PRESETS.items()
        ],
        "viewport_modes": list(get_args(ViewportMode)),
    }
