"""CLI unificada ``vf-vault`` (argparse)."""

from __future__ import annotations

import argparse
import base64
import hashlib
import inspect
import json
import mimetypes
import re
import shutil
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast, get_args
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError

from vf_vault.catalog_enum import (
    EnumValidationError,
    build_vault_enum_catalog,
    execute_vault_query,
    ingest_asset_payload,
)
from vf_vault.config import Settings
from vf_vault.db import (
    AssetNotFoundError,
    AssetRecord,
    AssetRepository,
    normalize_tag,
)
from vf_vault.doctor import run_doctor
from vf_vault.extractors.tweet import TweetData, download_image_as_data_uri
from vf_vault.extractors.video import search_youtube_urls
from vf_vault.extractors.web import (
    WebBrowserChannel,
    WebSessionConfig,
    _validate_http_url,
    capture_website_passages,
    open_interactive_login_session,
)
from vf_vault.extractors.web_utils import (
    canonicalize_url,
    infer_locale_from_url,
    parse_text_fragment,
)
from vf_vault.io_utils import read_text_utf8, write_bytes_atomic
from vf_vault.logging_utils import (
    ExportFormat,
    LogLevel,
    configure_log_store,
)
from vf_vault.media.ffmpeg import compose_video_over_wallpaper, probe_media
from vf_vault.pipeline.export_plan import export_match_plan_json
from vf_vault.pipeline.ingest import (
    BatchIngestReport,
    IngestPipeline,
    classify_url,
    group_urls_for_ingest,
)
from vf_vault.pipeline.maintenance import (
    backfill_dhashes,
    backup_database,
    garbage_collect,
    reindex_embeddings,
)
from vf_vault.pipeline.matcher import (
    attach_music_tracks,
    attach_sfx_suggestions,
    group_cues_into_windows,
    match_cues,
    parse_srt,
)
from vf_vault.pipeline.matcher import (
    suggest_assets_for_script as suggest_assets_for_script_service,
)
from vf_vault.pipeline.music import MusicIngestPipeline
from vf_vault.pipeline.recipes import (
    list_all_recipes,
    randomize_card_style,
    randomize_site_config,
    resolve_recipe,
)
from vf_vault.pipeline.sfx import SfxIngestPipeline
from vf_vault.render.cards import (
    CARD_REGISTRY,
    preview_card_png,
    render_card,
)
from vf_vault.render.renderer import (
    HeadlineCardPayload,
    QuoteCardPayload,
    RenderOptions,
    Site3DPayload,
    SiteRenderConfig,
    TweetCardPayload,
    render_site_3d,
)
from vf_vault.render.styles_config import (
    CARD_STYLE_PRESETS,
    CardStyleConfig,
    EasingCurve,
)
from vf_vault.render.wallpapers import (
    WALLPAPER_PRESETS,
    WallpaperConfig,
    render_wallpaper_png,
)
from vf_vault.render_bridge import (
    RenderBridgeError,
    cards_catalog_via_mograph,
    resolve_template_schema_via_mograph,
)
from vf_vault.search.embedder import (
    SemanticSearchEngine,
    SiglipEmbedder,
    search_music_lexical,
    search_sfx_lexical,
)


def _settings_from_args(args: argparse.Namespace) -> Settings:
    data_dir = getattr(args, "data_dir", None)
    if data_dir is not None:
        return Settings(data_dir=Path(data_dir))
    return Settings()


def _build_repo(settings: Settings) -> AssetRepository:
    settings.ensure_dirs()
    repo = AssetRepository(settings)
    repo.init_schema()
    return repo


def _build_engine(settings: Settings, repo: AssetRepository) -> SemanticSearchEngine:
    return SemanticSearchEngine(repo, SiglipEmbedder(settings))


def _build_pipeline(
    settings: Settings, repo: AssetRepository, no_embed: bool = False
) -> IngestPipeline:
    embedder = None if no_embed else SiglipEmbedder(settings)
    return IngestPipeline(settings, repo, embedder)


def _err(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def _validate_tags(tags: Sequence[str]) -> list[str]:
    return [normalize_tag(tag) for tag in tags]


def _accepts_keyword(fn: object, keyword: str) -> bool:
    try:
        signature = inspect.signature(cast(Any, fn))
    except (TypeError, ValueError):
        return False
    if keyword in signature.parameters:
        return True
    return any(
        parameter.kind is inspect.Parameter.VAR_KEYWORD
        for parameter in signature.parameters.values()
    )


# -- comandos ----------------------------------------------------------------


def _cmd_init(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    settings.ensure_dirs()
    repo = _build_repo(settings)
    if getattr(args, "json", False):
        print(
            json.dumps(
                {
                    "data_dir": str(settings.data_dir),
                    "db_path": str(repo.db_path),
                },
                ensure_ascii=False,
            )
        )
    else:
        print(f"initialized: {repo.db_path}")
    return 0


def _read_url_file(path: Path) -> list[str]:
    lines = read_text_utf8(Path(path)).splitlines()
    return [
        line.strip()
        for line in lines
        if line.strip() and not line.strip().startswith("#")
    ]


def _file_to_data_uri(path: Path) -> str:
    mime, _encoding = mimetypes.guess_type(str(path))
    if mime is None or not mime.startswith("image/"):
        mime = "image/png"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _wallpaper_image_config(
    image_value: str,
) -> tuple[str | None, str | None]:
    candidate = Path(image_value)
    looks_like_path = (
        "/" in image_value
        or "\\" in image_value
        or candidate.is_absolute()
        or image_value.startswith(".")
    )
    if candidate.exists() and candidate.is_file() and looks_like_path:
        return _file_to_data_uri(candidate), None
    return None, image_value


def _ingest_wallpaper_from_args(args: argparse.Namespace) -> WallpaperConfig | None:
    preset = getattr(args, "wallpaper_preset", None)
    image = getattr(args, "wallpaper_image", None)
    color_a = str(getattr(args, "wallpaper_color_a", "#0b1220") or "#0b1220")
    color_b = str(getattr(args, "wallpaper_color_b", "#1e293b") or "#1e293b")
    if image:
        image_data_uri, image_name = _wallpaper_image_config(str(image))
        return WallpaperConfig(
            mode="image",
            color_a=color_a,
            color_b=color_b,
            image_data_uri=image_data_uri,
            image_name=image_name,
        )
    if preset:
        return WallpaperConfig(
            mode="preset",
            preset=cast(Any, preset),
            color_a=color_a,
            color_b=color_b,
        )
    if color_a.lower() != "#0b1220" or color_b.lower() != "#1e293b":
        return WallpaperConfig(
            mode="gradient", color_a=color_a, color_b=color_b
        )
    return None


def _apply_wallpaper_from_args(args: argparse.Namespace) -> WallpaperConfig:
    preset = getattr(args, "preset", None)
    image = getattr(args, "image", None)
    color_a = str(getattr(args, "color_a", "#0b1220") or "#0b1220")
    color_b = str(getattr(args, "color_b", "#1e293b") or "#1e293b")
    blur = float(getattr(args, "blur", 0.0) or 0.0)
    dim = float(getattr(args, "dim", 0.0) or 0.0)
    if image:
        image_data_uri, image_name = _wallpaper_image_config(str(image))
        return WallpaperConfig(
            mode="image",
            color_a=color_a,
            color_b=color_b,
            blur_px=blur,
            dim_opacity=dim,
            image_data_uri=image_data_uri,
            image_name=image_name,
        )
    if preset:
        return WallpaperConfig(
            mode="preset",
            preset=cast(Any, preset),
            color_a=color_a,
            color_b=color_b,
            blur_px=blur,
            dim_opacity=dim,
        )
    if color_a.lower() != "#0b1220" or color_b.lower() != "#1e293b":
        return WallpaperConfig(
            mode="gradient",
            color_a=color_a,
            color_b=color_b,
            blur_px=blur,
            dim_opacity=dim,
        )
    return WallpaperConfig(
        mode="preset",
        preset="studio_dark",
        blur_px=blur,
        dim_opacity=dim,
    )


def _site_config_from_args(args: argparse.Namespace, settings: Settings) -> SiteRenderConfig:
    duration = getattr(args, "site_duration", None)
    zoom_start = getattr(args, "zoom_start", None)
    zoom_end = getattr(args, "zoom_end", None)
    page_zoom_value = getattr(args, "page_zoom", 1.08)
    page_zoom = 1.08 if page_zoom_value is None else float(page_zoom_value)
    return SiteRenderConfig(
        duration_sec=(
            float(duration)
            if duration is not None
            else float(settings.site_default_duration_sec)
        ),
        camera_preset=getattr(args, "site_camera", "gentle_orbit") or "gentle_orbit",
        scroll_mode=getattr(args, "site_scroll", "down") or "down",
        window_fit=getattr(args, "window_fit", "fill") or "fill",
        dedup_mode=getattr(args, "dedup_mode", "per_anchor") or "per_anchor",
        animated=not bool(getattr(args, "site_static", False)),
        enable_3d=not bool(getattr(args, "site_flat", False)),
        enable_scroll=not bool(getattr(args, "no_site_scroll", False)),
        enable_highlight=not bool(getattr(args, "no_site_highlight", False)),
        scroll_easing=getattr(args, "scroll_easing", "slow_fast_slow")
        or "slow_fast_slow",
        camera_easing=getattr(args, "camera_easing", "ease_in_out_cubic")
        or "ease_in_out_cubic",
        zoom_easing=getattr(args, "zoom_easing", "ease_in_out_sine")
        or "ease_in_out_sine",
        zoom_start=1.0 if zoom_start is None else float(zoom_start),
        zoom_end=1.06 if zoom_end is None else float(zoom_end),
        viewport_mode=getattr(args, "viewport_mode", "desktop") or "desktop",
        aspect_preset=getattr(args, "aspect_preset", "landscape_16_9")
        or "landscape_16_9",
        show_chrome=not bool(getattr(args, "no_chrome", False)),
        wallpaper=_ingest_wallpaper_from_args(args),
        page_zoom=page_zoom,
        window_distance=cast(
            Any, getattr(args, "window_distance", "close") or "close"
        ),
    )


def _cmd_ingest(args: argparse.Namespace) -> int:
    urls = [str(url) for url in (getattr(args, "urls", None) or [])]
    urls_file = getattr(args, "urls_file", None)
    if urls_file:
        try:
            urls.extend(_read_url_file(Path(urls_file)))
        except OSError as exc:
            print(f"erro ao ler --urls-file: {exc}", file=sys.stderr)
            return 2
    if not urls:
        print(
            "nenhuma URL informada (passe URLs ou --urls-file <arquivo.txt>)",
            file=sys.stderr,
        )
        return 2
    try:
        tags = _validate_tags(list(args.tag or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    labels = list(
        dict.fromkeys(
            str(label).strip()
            for label in (getattr(args, "label", []) or [])
            if str(label).strip()
        )
    )
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    try:
        site_config = _site_config_from_args(args, settings)
    except (ValueError, ValidationError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if bool(getattr(args, "group_preview", False)):
        plan = group_urls_for_ingest(urls, repo=repo, site_config=site_config)
        if getattr(args, "json", False):
            print(json.dumps(plan.model_dump(mode="json"), ensure_ascii=False))
        else:
            print(
                f"total={plan.total_urls} criar={plan.to_create} "
                f"reuso={plan.to_reuse_db} duplicado_lote={plan.dedup_in_batch} "
                f"inválidos={plan.invalid_count}"
            )
            for bucket in plan.groups:
                if bucket.total > 0:
                    print(
                        f"{bucket.label}: total={bucket.total} "
                        f"criar={bucket.to_create} reuso={bucket.to_reuse} "
                        f"duplicado_lote={bucket.dedup_in_batch}"
                    )
        return 0
    style_variants = [
        str(slug).strip()
        for slug in (getattr(args, "style_variant", []) or [])
        if str(slug).strip()
    ]
    style_variants = list(dict.fromkeys(style_variants))
    randomize_styles = bool(getattr(args, "randomize_styles", False))
    custom_recipes = repo.list_custom_recipes()
    try:
        for slug in style_variants:
            resolve_recipe(slug, custom_recipes)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    pipeline = _build_pipeline(settings, repo, no_embed=bool(args.no_embed))
    batch_kwargs: dict[str, object] = {
        "extra_tags": tags,
        "alpha": bool(args.alpha),
        "include_ken_burns": bool(args.ken_burns),
        "fit_mode": getattr(args, "fit_mode", "auto") or "auto",
        "site_config": site_config,
        "slice_long_videos": bool(getattr(args, "slice_long", False)),
        "clips_per_video": int(getattr(args, "clips_per_video", 5) or 5),
        "look_effect": getattr(args, "look_effect", "none") or "none",
        "transition_effect": getattr(args, "transition_effect", "none") or "none",
        "labels": labels,
        "recipe": getattr(args, "recipe", None),
    }
    try:
        batch_fn = cast(Any, pipeline.ingest_urls_batch)
        style_requested = bool(style_variants) or randomize_styles
        style_kwargs: dict[str, object] = {}
        if style_requested:
            if _accepts_keyword(batch_fn, "style_variants"):
                style_kwargs["style_variants"] = list(style_variants)
            if _accepts_keyword(batch_fn, "randomize_styles"):
                style_kwargs["randomize_styles"] = randomize_styles
        if style_requested and not style_kwargs:
            report = BatchIngestReport()
            if randomize_styles or not style_variants:
                ingest_one = getattr(pipeline, "ingest_url", None)
                if not callable(ingest_one):
                    raise ValueError(
                        "pipeline não suporta randomize_styles por URL"
                    )
                targets_cli: list[tuple[str | None, int, str]]
                if style_variants:
                    targets_cli = [
                        (variant_slug, variant_index, raw_url)
                        for variant_index, variant_slug in enumerate(
                            style_variants
                        )
                        for raw_url in urls
                    ]
                else:
                    base_recipe_value = batch_kwargs.get("recipe")
                    base_recipe = (
                        str(base_recipe_value)
                        if base_recipe_value is not None
                        else None
                    )
                    targets_cli = [
                        (base_recipe, 0, raw_url)
                        for raw_url in urls
                    ]
                for variant_slug, variant_index, raw_url in targets_cli:
                    url = str(raw_url)
                    effective_config = site_config
                    if randomize_styles:
                        seed_text = (
                            f"{url}|{variant_slug}|{variant_index}"
                            if style_variants
                            else url
                        )
                        seed = int.from_bytes(
                            hashlib.sha256(
                                seed_text.encode("utf-8")
                            ).digest()[:8],
                            "big",
                        )
                        effective_config = randomize_site_config(
                            site_config, seed=seed
                        )
                    call_kwargs = dict(batch_kwargs)
                    call_kwargs.pop("include_ken_burns", None)
                    call_kwargs["site_config"] = effective_config
                    call_kwargs["recipe"] = variant_slug
                    records = cast(
                        list[Any],
                        ingest_one(url, **call_kwargs),
                    )
                    report.created.extend(records)
            else:
                for variant_slug in style_variants:
                    part_kwargs = dict(batch_kwargs)
                    part_kwargs["recipe"] = variant_slug
                    part = batch_fn(urls, **part_kwargs)
                    report.created.extend(part.created)
                    report.errors.extend(part.errors)
        else:
            batch_kwargs.update(style_kwargs)
            report = batch_fn(urls, **batch_kwargs)
    except Exception as exc:
        print(f"erro ao ingerir URLs: {exc}", file=sys.stderr)
        return 2
    if getattr(args, "json", False):
        dump = getattr(report, "model_dump_json", None)
        if callable(dump):
            print(dump())
        else:
            print(json.dumps(report, ensure_ascii=False, default=str))
    else:
        print(f"criados: {len(report.created)}")
        for url, error_type, message in report.errors:
            print(f"{url}: {error_type}: {message}", file=sys.stderr)
    return 0 if not report.errors else 2


def _cmd_slice_entity(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    pipeline = _build_pipeline(settings, repo, no_embed=bool(args.no_embed))
    try:
        records = pipeline.ingest_entity_video(
            str(args.url_or_path),
            str(args.entity),
            max_clips=int(args.max_clips),
            auto_approve=bool(args.approve),
            fit_mode=getattr(args, "fit_mode", "auto") or "auto",
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"erro ao fatiar entidade: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps([record.id for record in records], ensure_ascii=False))
    else:
        print(f"criados: {len(records)}")
    return 0


def _load_tweet_data(path: Path) -> TweetData:
    content = read_text_utf8(path)
    try:
        return TweetData.model_validate_json(content)
    except ValidationError:
        parsed: object = json.loads(content)
        if isinstance(parsed, dict) and isinstance(parsed.get("tweet"), dict):
            nested = parsed["tweet"]
            return TweetData.model_validate(nested)
        if isinstance(parsed, dict) and isinstance(parsed.get("user"), dict):
            user = parsed["user"]
            media_urls: list[str] = []
            entities = parsed.get("entities")
            if isinstance(entities, dict) and isinstance(entities.get("media"), list):
                for item in entities["media"]:
                    if isinstance(item, dict):
                        candidate = item.get("media_url_https") or item.get("media_url")
                        if isinstance(candidate, str):
                            media_urls.append(candidate)
            handle = str(user.get("screen_name") or "")
            tweet_id = str(parsed.get("id_str") or parsed.get("id") or "")
            avatar = user.get("profile_image_url_https") or user.get("profile_image_url")
            return TweetData(
                tweet_id=tweet_id,
                author_name=str(user.get("name") or ""),
                author_handle=handle,
                text=str(parsed.get("text") or ""),
                created_at=str(parsed.get("created_at") or ""),
                verified=bool(user.get("verified", False)),
                avatar_url=avatar if isinstance(avatar, str) else None,
                media_urls=media_urls,
                source_url=f"https://x.com/{handle}/status/{tweet_id}",
            )
        raise


def _cmd_render_tweet(args: argparse.Namespace) -> int:
    json_path = Path(args.json)
    output_path = Path(args.out)
    if not json_path.exists():
        print(f"arquivo JSON não encontrado: {json_path}", file=sys.stderr)
        return 1
    try:
        tweet = _load_tweet_data(json_path)
    except (ValidationError, ValueError, OSError) as exc:
        print(f"JSON de tweet inválido: {exc}", file=sys.stderr)
        return 1
    settings = _settings_from_args(args)
    avatar_uri = (
        download_image_as_data_uri(tweet.avatar_url) if tweet.avatar_url else None
    )
    media_uri: str | None = None
    if tweet.media_urls:
        media_uri = download_image_as_data_uri(tweet.media_urls[0])
    payload = TweetCardPayload(
        author_name=tweet.author_name,
        author_handle=tweet.author_handle,
        text=tweet.text,
        created_at=tweet.created_at,
        verified=bool(tweet.verified),
        avatar_data_uri=avatar_uri,
        media_data_uri=media_uri,
        likes=tweet.likes,
        retweets=tweet.retweets,
        alpha=bool(args.alpha),
    )
    try:
        render_card(
            "tweet",
            payload,
            output_path,
            RenderOptions(
                duration_sec=float(args.duration),
                alpha=bool(args.alpha),
                encoder=settings.video_encoder,
            ),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"erro ao renderizar tweet: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json_output", False):
        print(json.dumps({"output": str(output_path)}, ensure_ascii=False))
    else:
        print(str(output_path))
    return 0


def _cmd_render_site(args: argparse.Namespace) -> int:
    screenshot = Path(args.screenshot)
    output_path = Path(args.out)
    if not screenshot.exists():
        print(f"screenshot não encontrado: {screenshot}", file=sys.stderr)
        return 1
    settings = _settings_from_args(args)
    payload = Site3DPayload(
        screenshot_path=screenshot,
        title=str(args.title or ""),
        url_label=str(args.url_label or ""),
        alpha=bool(args.alpha),
    )
    try:
        render_site_3d(
            payload,
            output_path,
            RenderOptions(
                duration_sec=float(args.duration),
                alpha=bool(args.alpha),
                encoder=settings.video_encoder,
            ),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"erro ao renderizar site 3d: {exc}", file=sys.stderr)
        return 1
    print(str(output_path))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = str(args.query)
    if not query.strip():
        print("query de busca vazia", file=sys.stderr)
        return 2
    try:
        tags = _validate_tags(list(args.tag or []))
        prefer_tags = _validate_tags(list(getattr(args, "prefer_tag", []) or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    engine = _build_engine(settings, repo)
    resolved_min_score = (
        settings.min_search_score
        if getattr(args, "min_score", None) is None
        else float(args.min_score)
    )
    try:
        hits = engine.search(
            query,
            tags=tags or None,
            prefer_tags=prefer_tags or None,
            min_score=resolved_min_score,
            limit=int(args.limit),
            exclude_ids=[int(item) for item in (getattr(args, "exclude_id", []) or [])]
            or None,
            orientation=getattr(args, "orientation", "any") or "any",
            min_duration_sec=getattr(args, "min_duration", None),
            max_duration_sec=getattr(args, "max_duration", None),
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"erro na busca: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps([hit.model_dump(mode="json") for hit in hits], ensure_ascii=False))
    else:
        for hit in hits:
            file_path = hit.asset.file_path if hit.asset is not None else ""
            print(f"#{hit.asset_id} score={hit.score:.4f} {file_path}")
        if not hits:
            print("nenhum resultado")
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    report = run_doctor(settings)
    if getattr(args, "json", False):
        print(report.model_dump_json())
    else:
        for check in report.checks:
            line = f"[{check.status}] {check.name}: {check.detail}"
            if check.fix_hint:
                line += f" (fix: {check.fix_hint})"
            print(line)
        print(f"ok: {report.ok}")
    return 0 if report.ok else 1


def _cmd_discover(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    try:
        videos = search_youtube_urls(
            str(args.query),
            max_results=int(args.max_results),
            min_duration_sec=float(args.min_sec),
            max_duration_sec=float(args.max_sec),
            cookies_file=settings.ytdlp_cookies_file,
            js_runtime=settings.ytdlp_js_runtime,
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"erro na descoberta: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps([video.model_dump(mode="json") for video in videos], ensure_ascii=False))
    else:
        for video in videos:
            duration = f"{video.duration_sec:.0f}s" if video.duration_sec is not None else "?"
            print(f"{video.url} · {duration} · {video.channel} · {video.title}")
        if not videos:
            print("nenhum vídeo encontrado")
    return 0


def _cmd_match_script(args: argparse.Namespace) -> int:
    srt_path = Path(args.srt)
    if not srt_path.exists():
        print(f"arquivo SRT não encontrado: {srt_path}", file=sys.stderr)
        return 1
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    engine = _build_engine(settings, repo)
    resolved_min_score = (
        settings.min_search_score
        if getattr(args, "min_score", None) is None
        else float(args.min_score)
    )
    try:
        cues = group_cues_into_windows(
            parse_srt(read_text_utf8(srt_path)),
            min_window_sec=float(args.min_window),
            max_window_sec=float(args.max_window),
        )
        plan = match_cues(
            cues,
            engine,
            min_score=resolved_min_score,
            allow_intra_video_reuse=bool(args.allow_reuse),
        )
        if not getattr(args, "no_sfx", False):
            attach_sfx_suggestions(plan, repo, engine)
        if getattr(args, "include_music", False):
            attach_music_tracks(
                plan,
                repo,
                engine,
                music_query=str(getattr(args, "music_query", "") or ""),
            )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"erro ao montar plano: {exc}", file=sys.stderr)
        return 1
    payload = plan.model_dump(mode="json")
    if getattr(args, "out", None):
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(str(out_path))
    elif getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(
            f"matched: {plan.matched_count}/{plan.total_cues} "
            f"(gaps: {plan.gap_count}, cobertura: {plan.coverage_ratio:.2f})"
        )
    return 0


def _cmd_render_headline(args: argparse.Namespace) -> int:
    json_path = Path(args.json)
    output_path = Path(args.out)
    if not json_path.exists():
        print(f"arquivo JSON não encontrado: {json_path}", file=sys.stderr)
        return 1
    try:
        payload = HeadlineCardPayload.model_validate_json(read_text_utf8(json_path))
    except (OSError, ValidationError, ValueError) as exc:
        print(f"JSON de headline inválido: {exc}", file=sys.stderr)
        return 1
    settings = _settings_from_args(args)
    try:
        if payload.image_data_uri:
            payload = payload.model_copy(
                update={"image_data_uri": download_image_as_data_uri(payload.image_data_uri)}
            )
        render_card(
            "headline",
            payload,
            output_path,
            RenderOptions(
                duration_sec=float(args.duration),
                alpha=bool(args.alpha),
                encoder=settings.video_encoder,
            ),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"erro ao renderizar headline: {exc}", file=sys.stderr)
        return 1
    print(str(output_path))
    return 0


def _cmd_render_quote(args: argparse.Namespace) -> int:
    json_path = Path(args.json)
    output_path = Path(args.out)
    if not json_path.exists():
        print(f"arquivo JSON não encontrado: {json_path}", file=sys.stderr)
        return 1
    try:
        payload = QuoteCardPayload.model_validate_json(read_text_utf8(json_path))
    except (OSError, ValidationError, ValueError) as exc:
        print(f"JSON de quote inválido: {exc}", file=sys.stderr)
        return 1
    settings = _settings_from_args(args)
    try:
        render_card(
            "quote",
            payload,
            output_path,
            RenderOptions(
                duration_sec=float(args.duration),
                alpha=bool(args.alpha),
                encoder=settings.video_encoder,
            ),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"erro ao renderizar quote: {exc}", file=sys.stderr)
        return 1
    print(str(output_path))
    return 0


def _cmd_reindex(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    engine = _build_engine(settings, repo)
    dhash_report = backfill_dhashes(repo)
    report = reindex_embeddings(
        repo, engine, force=bool(args.force), run_backfill=False
    )
    if getattr(args, "json", False):
        payload = report.model_dump(mode="json")
        payload["dhashes_updated"] = int(dhash_report.updated)
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(
            f"dhashes_updated: {dhash_report.updated} "
            f"indexed: {report.indexed} skipped: {report.skipped} "
            f"errors: {len(report.errors)}"
        )
        for asset_id, message in report.errors:
            print(f"#{asset_id}: {message}", file=sys.stderr)
    return 0


def _cmd_gc(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    settings.ensure_dirs()
    repo = _build_repo(settings)
    report = garbage_collect(settings, repo, dry_run=not bool(args.apply))
    if getattr(args, "json", False):
        print(report.model_dump_json())
    else:
        print(
            f"dry_run={report.dry_run} orphan_db_rows={len(report.orphan_db_rows)} "
            f"orphan_media_files={len(report.orphan_media_files)} "
            f"orphan_thumb_files={len(report.orphan_thumb_files)} "
            f"orphan_sfx_files={len(report.orphan_sfx_files)} "
            f"tmp_files_removed={report.tmp_files_removed}"
        )
    return 0


def _cmd_backup(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    if settings.db_path is None:
        print("db_path não configurado", file=sys.stderr)
        return 1
    try:
        dest = backup_database(settings.db_path, Path(args.out))
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"erro no backup: {exc}", file=sys.stderr)
        return 1
    print(str(dest))
    return 0


def _build_sfx_pipeline(
    settings: Settings, repo: AssetRepository, no_embed: bool = False
) -> SfxIngestPipeline:
    embedder = None if no_embed else SiglipEmbedder(settings)
    return SfxIngestPipeline(settings, repo, embedder)


def _cmd_seed_sfx(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    pipeline = _build_sfx_pipeline(settings, repo, no_embed=bool(args.no_embed))
    try:
        records = pipeline.seed_starter_pack(auto_approve=not bool(args.inbox))
    except (OSError, RuntimeError) as exc:
        print(f"erro ao gerar pack SFX: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(
            json.dumps(
                [record.model_dump(mode="json") for record in records],
                ensure_ascii=False,
            )
        )
    else:
        print(f"criados: {len(records)}")
        for record in records:
            print(f"#{record.id} {record.title}")
    return 0


def _cmd_ingest_sfx(args: argparse.Namespace) -> int:
    try:
        tags = _validate_tags(list(args.tag or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    source = str(args.source)
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    pipeline = _build_sfx_pipeline(settings, repo, no_embed=bool(args.no_embed))
    try:
        if source.startswith(("http://", "https://")):
            record = pipeline.ingest_url(
                source,
                start_sec=args.start,
                end_sec=args.end,
                title=args.title or None,
                extra_tags=tags,
                auto_approve=bool(args.approve),
            )
            print(f"#{record.id} {record.file_path}")
            return 0
        source_path = Path(source)
        if source_path.is_dir():
            report = pipeline.ingest_folder(
                source_path,
                extra_tags=tags,
                auto_approve=bool(args.approve),
            )
            if getattr(args, "json", False):
                print(report.model_dump_json())
            else:
                print(f"criados: {len(report.created)}")
                for path, error_type, message in report.errors:
                    print(f"{path}: {error_type}: {message}", file=sys.stderr)
            return 0 if not report.errors else 2
        if source_path.is_file():
            record = pipeline.ingest_file(
                source_path,
                title=args.title or None,
                extra_tags=tags,
                auto_approve=bool(args.approve),
            )
            print(f"#{record.id} {record.file_path}")
            return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, RuntimeError) as exc:
        print(f"erro ao ingerir SFX: {exc}", file=sys.stderr)
        return 1
    print(
        f"fonte não encontrada (informe URL http(s):// ou caminho existente): {source}",
        file=sys.stderr,
    )
    return 1


def _cmd_search_sfx(args: argparse.Namespace) -> int:
    query = str(args.query)
    if not query.strip():
        print("query de busca vazia", file=sys.stderr)
        return 2
    try:
        tags = _validate_tags(list(args.tag or []))
        prefer_tags = _validate_tags(list(getattr(args, "prefer_tag", []) or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    try:
        if getattr(args, "no_embed", False):
            hits = search_sfx_lexical(
                repo,
                query,
                tags=tags or None,
                prefer_tags=prefer_tags or None,
                limit=int(args.limit),
                exclude_ids=[int(item) for item in (getattr(args, "exclude_id", []) or [])]
                or None,
                min_duration_sec=getattr(args, "min_duration", None),
                max_duration_sec=getattr(args, "max_duration", None),
            )
        else:
            engine = _build_engine(settings, repo)
            hits = engine.search_sfx(
                query,
                tags=tags or None,
                prefer_tags=prefer_tags or None,
                limit=int(args.limit),
                exclude_ids=[int(item) for item in (getattr(args, "exclude_id", []) or [])]
                or None,
                min_duration_sec=getattr(args, "min_duration", None),
                max_duration_sec=getattr(args, "max_duration", None),
            )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"erro na busca SFX: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(json.dumps([hit.model_dump(mode="json") for hit in hits], ensure_ascii=False))
    else:
        for hit in hits:
            file_path = hit.asset.file_path if hit.asset is not None else ""
            print(f"#{hit.asset_id} score={hit.score:.4f} {file_path}")
        if not hits:
            print("nenhum resultado")
    return 0


def _cmd_export_plan_json(args: argparse.Namespace) -> int:
    srt_path = Path(args.srt)
    if not srt_path.exists():
        print(f"arquivo SRT não encontrado: {srt_path}", file=sys.stderr)
        return 1
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    engine = _build_engine(settings, repo)
    resolved_min_score = (
        settings.min_search_score
        if getattr(args, "min_score", None) is None
        else float(args.min_score)
    )
    try:
        cues = group_cues_into_windows(parse_srt(read_text_utf8(srt_path)))
        plan = match_cues(cues, engine, min_score=resolved_min_score)
        if not getattr(args, "no_sfx", False):
            attach_sfx_suggestions(plan, repo, engine)
        if getattr(args, "include_music", False):
            attach_music_tracks(
                plan,
                repo,
                engine,
                music_query=str(getattr(args, "music_query", "") or ""),
            )
        dest = export_match_plan_json(
            plan,
            Path(args.out),
            project_name=str(args.project_name),
            aspect_preset=str(getattr(args, "aspect_preset", "landscape_16_9")),
            fps=int(args.fps),
        )
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"erro ao exportar plano JSON: {exc}", file=sys.stderr)
        return 1
    print(str(dest))
    return 0


def _cmd_mcp_config(args: argparse.Namespace) -> int:
    if getattr(args, "project_dir", None):
        project_dir = Path(args.project_dir).resolve()
    else:
        project_dir = Path.cwd().resolve()
    if getattr(args, "use_python", False):
        command = sys.executable
        mcp_args = ["-m", "vf_vault.cli", "mcp"]
    else:
        command = str(project_dir / "vf-vault.bat")
        mcp_args = ["mcp"]
    config = {
        "mcpServers": {
            "vf-vault": {
                "command": command,
                "args": mcp_args,
                "cwd": str(project_dir),
            }
        }
    }
    print(json.dumps(config, ensure_ascii=False, indent=2))
    return 0


def _cmd_web_login(args: argparse.Namespace) -> int:
    try:
        _validate_http_url(str(args.url))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    settings = _settings_from_args(args)
    storage_arg = getattr(args, "storage_state", None)
    storage_path = (
        Path(storage_arg)
        if storage_arg
        else (
            settings.web_storage_state_path
            or (settings.data_dir / "web_session.json")
        )
    )
    user_data_dir = getattr(args, "user_data_dir", None)
    try:
        saved = open_interactive_login_session(
            str(args.url),
            storage_state_path=storage_path,
            user_data_dir=Path(user_data_dir) if user_data_dir else None,
            browser_channel=cast(
                WebBrowserChannel, str(getattr(args, "channel", "") or "")
            ),
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"erro na sessão web interativa: {exc}", file=sys.stderr)
        return 1
    print(f"sessão salva em: {saved}")
    print("configure no .env: WEB_STORAGE_STATE_PATH=" + str(saved))
    return 0


def _verify_live_video(url: str) -> tuple[bool, str]:
    import subprocess

    try:
        result = subprocess.run(
            [sys.executable, "-m", "yt_dlp", "--simulate", "--no-warnings", url],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return (False, str(exc))
    if result.returncode != 0:
        return (False, (result.stderr or "").strip()[-300:])
    return (True, "")


def _cmd_verify_urls(args: argparse.Namespace) -> int:
    urls: list[str] = [str(url) for url in (getattr(args, "urls", None) or [])]
    urls_file = getattr(args, "urls_file", None)
    if urls_file:
        try:
            urls.extend(_read_url_file(Path(urls_file)))
        except OSError as exc:
            print(f"erro ao ler --urls-file: {exc}", file=sys.stderr)
            return 2
    if not urls:
        print(
            "nenhuma URL informada (passe URLs ou --urls-file <arquivo.txt>)",
            file=sys.stderr,
        )
        return 2
    settings = _settings_from_args(args)
    results: list[dict[str, object]] = []
    invalid: list[str] = []
    web_bases: dict[str, list[str]] = {}
    video_urls: list[str] = []
    for url in urls:
        try:
            kind = classify_url(url)
        except ValueError:
            invalid.append(url)
            results.append(
                {"url": url, "valid": False, "error": "URL/data URI inválida"}
            )
            continue
        base_url, highlight_text = parse_text_fragment(url)
        try:
            canonical_url = canonicalize_url(url)
        except ValueError:
            canonical_url = ""
        entry: dict[str, object] = {
            "url": url,
            "valid": True,
            "kind": kind,
            "base_url": base_url,
            "canonical_url": canonical_url,
            "highlight_text": highlight_text,
            "locale": infer_locale_from_url(url, settings.web_default_locale),
        }
        results.append(entry)
        if kind == "website":
            web_bases.setdefault(base_url, []).append(url)
        elif kind == "video":
            video_urls.append(url)

    live_failures = 0
    if bool(getattr(args, "live", False)):
        session = WebSessionConfig.from_settings(settings)
        tmp_root = settings.data_dir / "tmp"
        tmp_root.mkdir(parents=True, exist_ok=True)
        for base_url, originals in web_bases.items():
            passages = [parse_text_fragment(url)[1] for url in originals]
            try:
                captured = capture_website_passages(
                    base_url,
                    passages,
                    tmp_root / "verify-urls",
                    session=session,
                )
                for result in captured:
                    entry = next(
                        item
                        for item in results
                        if item.get("url") == base_url
                        and item.get("highlight_text") == result.highlight_text
                    )
                    entry["highlight_found"] = bool(result.highlight_found)
                    if not result.highlight_found:
                        entry["live_ok"] = False
                        live_failures += 1
                    else:
                        entry["live_ok"] = True
            except Exception as exc:
                live_failures += len(originals)
                for original in originals:
                    for entry in results:
                        if entry.get("url") == original:
                            entry["live_ok"] = False
                            entry["live_error"] = f"{type(exc).__name__}: {exc}"
        for video_url in video_urls:
            ok, detail = _verify_live_video(video_url)
            for entry in results:
                if entry.get("url") == video_url:
                    entry["live_ok"] = ok
                    if not ok:
                        entry["live_error"] = detail
                        live_failures += 1

    unique_bases = sorted(web_bases)
    group_counts: dict[str, int] = {}
    for entry in results:
        group_kind = str(entry.get("kind") or "invalid")
        group_counts[group_kind] = group_counts.get(group_kind, 0) + 1
    payload: dict[str, object] = {
        "results": results,
        "total": len(urls),
        "valid": len(urls) - len(invalid),
        "invalid": invalid,
        "groups": group_counts,
        "unique_base_urls": unique_bases,
        "unique_base_url_count": len(unique_bases),
        "youtube_count": len(video_urls),
        "live": bool(getattr(args, "live", False)),
    }
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False))
    else:
        for entry in results:
            if not entry.get("valid"):
                print(f"INVALID {entry['url']}")
            elif entry.get("live_ok") is False:
                print(f"FAIL {entry['url']} ({entry.get('live_error', '')})")
            else:
                print(
                    f"OK {entry.get('kind')} {entry.get('base_url')} "
                    f"locale={entry.get('locale')} "
                    f"canonical={entry.get('canonical_url', '')}"
                )
        print(
            f"total={len(urls)} valid={len(urls) - len(invalid)} "
            f"invalid={len(invalid)} bases={len(unique_bases)} videos={len(video_urls)}"
        )
    if invalid or live_failures:
        return 2
    return 0


def _cmd_export_logs(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    out_path = Path(str(getattr(args, "out", "")))
    format_arg = getattr(args, "format", None)
    suffix = out_path.suffix.lower()
    if format_arg:
        fmt = str(format_arg).strip().lower()
    elif suffix in (".zip", ".jsonl", ".txt"):
        fmt = suffix[1:]
    elif suffix:
        print(
            f"formato não suportado para {out_path} "
            "(use .zip/.jsonl/.txt ou --format zip|jsonl|txt)",
            file=sys.stderr,
        )
        return 2
    else:
        fmt = "zip"
    if fmt not in ("zip", "jsonl", "txt"):
        print(f"formato não suportado: {fmt}", file=sys.stderr)
        return 2
    store = None
    try:
        store = configure_log_store(settings)
        extra_files: dict[str, bytes] = {}
        if fmt == "zip":
            repo = _build_repo(settings)
            extra_files["stats.json"] = json.dumps(
                repo.get_stats().model_dump(mode="json"), ensure_ascii=False
            ).encode("utf-8")
            if not bool(getattr(args, "no_doctor", False)):
                extra_files["doctor.json"] = json.dumps(
                    run_doctor(settings).model_dump(mode="json"),
                    ensure_ascii=False,
                ).encode("utf-8")
        payload, _media_type, _filename = store.export_bytes(
            cast(ExportFormat, fmt),
            job_id=getattr(args, "job_id", None),
            level=cast(LogLevel | None, getattr(args, "level", None)),
            extra_files=extra_files,
        )
        write_bytes_atomic(out_path, payload)
    except (OSError, ValueError) as exc:
        print(f"erro ao exportar logs: {exc}", file=sys.stderr)
        return 2
    finally:
        if store is not None:
            store.close()
    print(f"logs exportados: {out_path} ({len(payload)} bytes, formato {fmt})")
    return 0


def _build_music_pipeline(
    settings: Settings, repo: AssetRepository, no_embed: bool = False
) -> MusicIngestPipeline:
    embedder = None if no_embed else SiglipEmbedder(settings)
    return MusicIngestPipeline(settings, repo, embedder)


def _cmd_seed_music(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    pipeline = _build_music_pipeline(settings, repo, no_embed=bool(args.no_embed))
    try:
        records = pipeline.seed_starter_pack(auto_approve=not bool(args.inbox))
    except (OSError, RuntimeError) as exc:
        print(f"erro ao gerar pack de músicas: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(
            json.dumps(
                [record.model_dump(mode="json") for record in records],
                ensure_ascii=False,
            )
        )
    else:
        print(f"criados: {len(records)}")
        for record in records:
            print(f"#{record.id} {record.title}")
    return 0


def _cmd_ingest_music(args: argparse.Namespace) -> int:
    try:
        tags = _validate_tags(list(args.tag or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    source = str(args.source)
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    pipeline = _build_music_pipeline(settings, repo, no_embed=bool(args.no_embed))
    try:
        if source.startswith(("http://", "https://")):
            record = pipeline.ingest_url(
                source,
                title=args.title or None,
                bpm=args.bpm,
                musical_key=str(args.key or ""),
                extra_tags=tags,
                auto_approve=bool(args.approve),
            )
            print(f"#{record.id} {record.file_path}")
            return 0
        source_path = Path(source)
        if source_path.is_dir():
            report = pipeline.ingest_folder(
                source_path,
                extra_tags=tags,
                auto_approve=bool(args.approve),
            )
            if getattr(args, "json", False):
                print(report.model_dump_json())
            else:
                print(f"criados: {len(report.created)}")
                for path, error_type, message in report.errors:
                    print(f"{path}: {error_type}: {message}", file=sys.stderr)
            return 0 if not report.errors else 2
        if source_path.is_file():
            record = pipeline.ingest_file(
                source_path,
                title=args.title or None,
                bpm=args.bpm,
                musical_key=str(args.key or ""),
                extra_tags=tags,
                auto_approve=bool(args.approve),
            )
            print(f"#{record.id} {record.file_path}")
            return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, RuntimeError) as exc:
        print(f"erro ao ingerir música: {exc}", file=sys.stderr)
        return 1
    print(
        f"fonte não encontrada (informe URL http(s):// ou caminho existente): {source}",
        file=sys.stderr,
    )
    return 1


def _cmd_search_music(args: argparse.Namespace) -> int:
    query = str(args.query)
    if not query.strip():
        print("query de busca vazia", file=sys.stderr)
        return 2
    try:
        tags = _validate_tags(list(args.tag or []))
        prefer_tags = _validate_tags(list(getattr(args, "prefer_tag", []) or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    try:
        if getattr(args, "no_embed", False):
            hits = search_music_lexical(
                repo,
                query,
                tags=tags or None,
                prefer_tags=prefer_tags or None,
                min_bpm=args.min_bpm,
                max_bpm=args.max_bpm,
                limit=int(args.limit),
                exclude_ids=[int(item) for item in (getattr(args, "exclude_id", []) or [])]
                or None,
                min_duration_sec=getattr(args, "min_duration", None),
                max_duration_sec=getattr(args, "max_duration", None),
            )
        else:
            engine = _build_engine(settings, repo)
            hits = engine.search_music(
                query,
                tags=tags or None,
                prefer_tags=prefer_tags or None,
                min_bpm=args.min_bpm,
                max_bpm=args.max_bpm,
                limit=int(args.limit),
                exclude_ids=[int(item) for item in (getattr(args, "exclude_id", []) or [])]
                or None,
                min_duration_sec=getattr(args, "min_duration", None),
                max_duration_sec=getattr(args, "max_duration", None),
            )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"erro na busca de música: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(
            json.dumps(
                [hit.model_dump(mode="json") for hit in hits], ensure_ascii=False
            )
        )
    else:
        for hit in hits:
            file_path = hit.asset.file_path if hit.asset is not None else ""
            print(f"#{hit.asset_id} score={hit.score:.4f} {file_path}")
        if not hits:
            print("nenhum resultado")
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    stats = repo.get_stats()
    if getattr(args, "json", False):
        print(stats.model_dump_json())
    else:
        print(f"total_assets: {stats.total_assets}")
        print(f"by_media_type: {stats.by_media_type}")
        print(f"by_status: {stats.by_status}")
        print(f"top_entities: {stats.top_entities}")
        print(f"top_moods: {stats.top_moods}")
        print(f"top_sfx_tags: {stats.top_sfx_tags}")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from vf_vault.api.server import create_app

    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    engine = _build_engine(settings, repo)
    pipeline = _build_pipeline(settings, repo, no_embed=False)
    app = create_app(settings, repo, engine, pipeline)
    host = str(args.host or settings.api_host)
    port = int(args.port or settings.api_port)
    uvicorn.run(app, host=host, port=port)
    return 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    from vf_vault.mcp_server import run_mcp_server

    settings = _settings_from_args(args)
    run_mcp_server(settings)
    return 0


def _card_title(payload: dict[str, object], kind: str) -> str:
    for key in ("title", "label", "headline", "quote", "text", "author_name"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:80]
    return f"card-{kind}"


def _cmd_card_catalog(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    try:
        raw_catalog = cards_catalog_via_mograph()
    except RenderBridgeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    catalog: dict[str, Any] = {
        key: value for key, value in raw_catalog.items() if key != "ok"
    }
    style_presets = dict(
        cast(Mapping[str, object], catalog.get("style_presets") or {})
    )
    for record in repo.list_card_presets():
        style = record.style
        style_presets[record.name] = (
            style.model_dump(mode="json")
            if hasattr(style, "model_dump")
            else dict(cast(Mapping[str, object], style))
        )
    catalog["style_presets"] = style_presets
    catalog["presets"] = style_presets
    if getattr(args, "json", False):
        print(json.dumps(catalog, ensure_ascii=False))
    else:
        for card in cast(list[dict[str, object]], catalog["cards"]):
            print(f"{card['kind']}: {card['label']} ({card['default_tag']})")
        print(f"presets: {', '.join(sorted(style_presets))}")
        print(f"looks: {', '.join(cast(list[str], catalog['look_effects']))}")
        print(
            f"transitions: {', '.join(cast(list[str], catalog['transition_effects']))}"
        )
        print(f"aspects: {', '.join(cast(list[str], catalog['aspects']))}")
    return 0


def _card_alpha_effective(
    kind: str,
    payload: dict[str, object],
    requested_alpha: bool,
) -> bool:
    alpha_effective = bool(requested_alpha) or bool(payload.get("alpha"))
    info = CARD_REGISTRY.get(cast(Any, kind))
    if info is not None:
        try:
            validated = info.payload_model.model_validate(payload)
        except Exception:
            validated = None
        if validated is not None:
            alpha_effective = alpha_effective or bool(
                getattr(validated, "alpha", False)
            )
            style = getattr(validated, "style", None)
            if isinstance(style, CardStyleConfig):
                alpha_effective = alpha_effective or bool(style.alpha)
                if (
                    style.wallpaper is not None
                    and style.wallpaper.mode == "transparent"
                ):
                    alpha_effective = True
    style_raw = payload.get("style")
    if isinstance(style_raw, dict):
        alpha_effective = alpha_effective or bool(style_raw.get("alpha"))
        wallpaper_raw = style_raw.get("wallpaper")
        if (
            isinstance(wallpaper_raw, dict)
            and wallpaper_raw.get("mode") == "transparent"
        ):
            alpha_effective = True
    return alpha_effective


def _render_card_variant_record(
    *,
    kind: str,
    payload: dict[str, object],
    settings: Settings,
    repo: AssetRepository,
    pipeline: IngestPipeline,
    tags: list[str],
    work_dir: Path,
    index: int,
    total: int,
    duration: float,
    fps: int,
    aspect_preset: str,
    requested_alpha: bool,
    approve: bool,
) -> AssetRecord:
    alpha_effective = _card_alpha_effective(kind, payload, requested_alpha)
    suffix = (
        f".{settings.default_alpha_format}" if alpha_effective else ".mp4"
    )
    filename = f"card-{kind}" + (f"-{index}" if total > 1 else "") + suffix
    temp_output = work_dir / filename
    render_card(
        cast(Any, kind),
        payload,
        temp_output,
        RenderOptions(
            duration_sec=float(duration),
            fps=int(fps),
            alpha=alpha_effective,
            alpha_format=settings.default_alpha_format,
            encoder=settings.video_encoder,
        ),
        aspect_preset=cast(Any, aspect_preset),
        wallpapers_dir=settings.wallpapers_dir,
    )
    uso_tag = "uso:alpha" if alpha_effective else "uso:fullscreen"
    merged_tags = list(
        dict.fromkeys([CARD_REGISTRY[cast(Any, kind)].default_tag, uso_tag, *tags])
    )
    record = pipeline._register_file(
        temp_file=temp_output,
        stem_hint=f"card-{kind}",
        source_url=None,
        source_type=kind,
        title=_card_title(payload, kind),
        tags=merged_tags,
    )
    if approve and record.status != "approved":
        record = repo.set_status(record.id, "approved")
    return record


def _cmd_card(args: argparse.Namespace) -> int:
    kind = str(args.kind)
    if float(args.duration) <= 0:
        print("duration deve ser > 0", file=sys.stderr)
        return 2
    variants = int(getattr(args, "variants", 1) or 1)
    if not (1 <= variants <= 6):
        print("variants deve estar entre 1 e 6", file=sys.stderr)
        return 2
    try:
        tags = _validate_tags(list(args.tag or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    raw_payload = str(args.payload_json)
    try:
        candidate = Path(raw_payload)
        text = read_text_utf8(candidate) if candidate.exists() else raw_payload
        parsed = json.loads(text)
        if not isinstance(parsed, dict):
            raise ValueError("payload deve ser um objeto JSON")
        payload: dict[str, object] = parsed
    except (OSError, ValueError) as exc:
        print(f"payload JSON inválido: {exc}", file=sys.stderr)
        return 2
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    preset_name = getattr(args, "preset", None)
    if preset_name and payload.get("style") is None:
        preset = CARD_STYLE_PRESETS.get(str(preset_name))
        if preset is None:
            for preset_record in repo.list_card_presets():
                if preset_record.name == preset_name:
                    preset = preset_record.style
                    break
        if preset is None:
            print(f"preset desconhecido: {preset_name!r}", file=sys.stderr)
            return 2
        payload = {**payload, "style": preset.model_dump(mode="json")}
    preview_out = getattr(args, "preview_out", None)
    if preview_out:
        try:
            result = preview_card_png(
                cast(Any, kind),
                payload,
                Path(preview_out),
                aspect_preset=cast(Any, args.aspect_preset),
                alpha=True if bool(args.alpha) else None,
                wallpapers_dir=settings.wallpapers_dir,
            )
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        except (OSError, RuntimeError) as exc:
            print(f"erro ao gerar preview: {exc}", file=sys.stderr)
            return 1
        if getattr(args, "json", False):
            print(
                json.dumps(
                    {"output_path": str(result), "kind": kind},
                    ensure_ascii=False,
                )
            )
        else:
            print(str(result))
        return 0
    pipeline = _build_pipeline(settings, repo, no_embed=bool(args.no_embed))
    tmp_root = settings.tmp_dir or (settings.data_dir / "tmp")
    tmp_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="card-", dir=str(tmp_root)))
    try:
        records: list[AssetRecord] = []
        used_styles: set[str] = set()
        for index in range(variants):
            variant_payload = dict(payload)
            style: CardStyleConfig | None = None
            if variants > 1 and not (index == 0 and payload.get("style") is not None):
                offset = 0
                while True:
                    candidate_style = randomize_card_style(seed=index + offset)
                    style_key = candidate_style.model_dump_json()
                    if style_key not in used_styles or offset >= 64:
                        style = candidate_style
                        break
                    offset += 1
            if style is not None:
                used_styles.add(style.model_dump_json())
                variant_payload["style"] = style.model_dump(mode="json")
            elif isinstance(variant_payload.get("style"), dict):
                used_styles.add(
                    json.dumps(
                        variant_payload["style"], sort_keys=True, ensure_ascii=False
                    )
                )
            records.append(
                _render_card_variant_record(
                    kind=kind,
                    payload=variant_payload,
                    settings=settings,
                    repo=repo,
                    pipeline=pipeline,
                    tags=tags,
                    work_dir=work_dir,
                    index=index,
                    total=variants,
                    duration=float(args.duration),
                    fps=int(args.fps),
                    aspect_preset=str(args.aspect_preset),
                    requested_alpha=bool(args.alpha),
                    approve=bool(args.approve),
                )
            )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, RuntimeError) as exc:
        print(f"erro ao gerar card: {exc}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    if getattr(args, "json", False):
        if variants == 1:
            print(records[0].model_dump_json())
        else:
            print(
                json.dumps(
                    [record.model_dump(mode="json") for record in records],
                    ensure_ascii=False,
                )
            )
    elif variants == 1:
        print(str(records[0].file_path))
    else:
        print(f"variações geradas: {len(records)}")
        for record in records:
            print(f"#{record.id} {record.file_path}")
    return 0


def _cmd_apply_wallpaper(args: argparse.Namespace) -> int:
    try:
        tags = _validate_tags(list(args.tag or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        wallpaper = _apply_wallpaper_from_args(args)
    except (ValidationError, ValueError) as exc:
        print(f"wallpaper inválido: {exc}", file=sys.stderr)
        return 2
    if wallpaper.mode == "transparent":
        print(
            "wallpaper transparente não gera versão opaca MP4",
            file=sys.stderr,
        )
        return 2
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    asset_id = int(args.asset_id)
    record = repo.get_asset(asset_id)
    if record is None:
        print(f"asset não encontrado: {asset_id}", file=sys.stderr)
        return 1
    if record.media_type != "video":
        print(
            "apply-wallpaper exige um asset de vídeo",
            file=sys.stderr,
        )
        return 1
    if not record.has_alpha:
        print(
            "asset sem transparência (has_alpha=False); "
            "use um master alpha (.mov/.webm)",
            file=sys.stderr,
        )
        return 1
    source_path = Path(record.file_path)
    if not source_path.exists():
        print(f"arquivo de mídia ausente: {source_path}", file=sys.stderr)
        return 1
    pipeline = _build_pipeline(settings, repo, no_embed=bool(args.no_embed))
    tmp_root = settings.tmp_dir or (settings.data_dir / "tmp")
    tmp_root.mkdir(parents=True, exist_ok=True)
    wallpapers_dir = settings.wallpapers_dir or (
        settings.data_dir / "wallpapers"
    )
    wallpapers_dir.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="apply-wallpaper-", dir=str(tmp_root)))
    try:
        wallpaper_png = work_dir / "wallpaper.png"
        render_wallpaper_png(
            wallpaper,
            wallpaper_png,
            width=max(1, int(record.width)),
            height=max(1, int(record.height)),
            wallpapers_dir=wallpapers_dir,
        )
        composed_path = work_dir / f"wallpaper-{record.id}.mp4"
        compose_video_over_wallpaper(
            source_path,
            wallpaper_png,
            composed_path,
            encoder=settings.video_encoder,
        )
        base_tags = [tag for tag in record.tags if tag != "uso:alpha"]
        merged_tags = list(
            dict.fromkeys([*base_tags, "uso:fullscreen", *tags])
        )
        new_record = pipeline._register_file(
            temp_file=composed_path,
            stem_hint=f"wallpaper_{record.id}",
            source_url=None,
            source_type=record.source_type,
            title=record.title or "wallpaper",
            tags=merged_tags,
        )
        if bool(args.approve) and new_record.status != "approved":
            new_record = repo.set_status(new_record.id, "approved")
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"erro ao aplicar wallpaper: {exc}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    if getattr(args, "json", False):
        print(new_record.model_dump_json())
    else:
        print(str(new_record.file_path))
    return 0


def _image_suffix_from_source(source_url: str, content_type: str) -> str:
    suffix = Path(urlparse(source_url).path).suffix.lower()
    if suffix in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        return suffix
    mime = content_type.split(";", 1)[0].strip().lower()
    return {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }.get(mime, ".png")


def _download_image_to_temp(
    source_url: str, settings: Settings
) -> tuple[Path, Path]:
    tmp_root = Path(
        settings.tmp_dir or (Path(settings.data_dir) / "tmp")
    )
    tmp_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(
        tempfile.mkdtemp(prefix="cli-image-", dir=str(tmp_root))
    )
    try:
        with httpx.Client(
            timeout=30.0, follow_redirects=True
        ) as client:
            response = client.get(source_url)
            response.raise_for_status()
            content = response.content
        if len(content) > 50 * 1024 * 1024:
            raise ValueError("imagem excede 50 MB")
        suffix = _image_suffix_from_source(
            source_url, response.headers.get("content-type", "")
        )
        input_path = work_dir / f"source{suffix}"
        write_bytes_atomic(input_path, content)
        return input_path, work_dir
    except Exception:
        shutil.rmtree(work_dir, ignore_errors=True)
        raise


def _cmd_ingest_image(args: argparse.Namespace) -> int:
    try:
        tags = _validate_tags(list(getattr(args, "tag", []) or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    labels = list(
        dict.fromkeys(
            str(label).strip()
            for label in (getattr(args, "label", []) or [])
            if str(label).strip()
        )
    )
    source = str(getattr(args, "source", "") or "").strip()
    if not source:
        print("source não pode ser vazio", file=sys.stderr)
        return 2
    duration_value = getattr(args, "duration", 5.0)
    duration_sec = float(5.0 if duration_value is None else duration_value)
    if duration_sec <= 0:
        print("duration deve ser > 0", file=sys.stderr)
        return 2
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    pipeline = _build_pipeline(
        settings, repo, no_embed=bool(getattr(args, "no_embed", False))
    )
    work_dir: Path | None = None
    try:
        if source.startswith(("http://", "https://")):
            input_path, work_dir = _download_image_to_temp(source, settings)
            title_value = str(getattr(args, "title", None) or "").strip()
            if not title_value:
                title_value = (
                    Path(urlparse(source).path).stem or "image"
                )
            resolved_source_url = (
                getattr(args, "source_url", None) or source
            )
        else:
            input_path = Path(source)
            if not input_path.exists():
                print(f"imagem não encontrada: {source}", file=sys.stderr)
                return 1
            title_value = str(getattr(args, "title", None) or "").strip()
            resolved_source_url = getattr(args, "source_url", None)
        source_url_value = (
            str(resolved_source_url).strip()
            if resolved_source_url is not None
            else ""
        )
        generate_broll_flag = bool(getattr(args, "generate_broll", False))
        animation_mode = str(
            getattr(args, "animation_mode", "ken_burns") or "ken_burns"
        )
        if animation_mode not in ("ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"):
            print(
                f"animation-mode inválido: {animation_mode!r}",
                file=sys.stderr,
            )
            return 2
        alpha_flag = bool(getattr(args, "alpha", False))
        wallpaper_config: WallpaperConfig | None = None
        if getattr(args, "wallpaper_preset", None):
            try:
                wallpaper_config = _ingest_wallpaper_from_args(args)
            except (ValidationError, ValueError) as exc:
                print(f"wallpaper inválido: {exc}", file=sys.stderr)
                return 2
        motion_value = str(getattr(args, "motion", "zoom_in") or "zoom_in")
        look_effect_value = str(
            getattr(args, "look_effect", "none") or "none"
        )
        transition_effect_value = str(
            getattr(args, "transition_effect", "none") or "none"
        )
        approve_flag = bool(getattr(args, "approve", False))
        ingest_kwargs: dict[str, object] = {
            "title": title_value,
            "description": str(getattr(args, "description", "") or ""),
            "source_url": source_url_value or None,
            "extra_tags": tags,
            "labels": labels,
            "auto_approve": approve_flag,
            "generate_broll": False,
            "motion": cast(Any, motion_value),
            "duration_sec": duration_sec,
            "look_effect": cast(Any, look_effect_value),
            "transition_effect": cast(Any, transition_effect_value),
        }
        ingest_fn = pipeline.ingest_image_file
        supports_conversion_kwargs = all(
            _accepts_keyword(ingest_fn, key)
            for key in ("animation_mode", "wallpaper", "alpha")
        )
        if supports_conversion_kwargs:
            ingest_kwargs.update(
                {
                    "generate_broll": generate_broll_flag,
                    "animation_mode": animation_mode,
                    "wallpaper": wallpaper_config,
                    "alpha": alpha_flag,
                }
            )
            records = cast(
                list[AssetRecord],
                cast(Any, ingest_fn)(input_path, **ingest_kwargs),
            )
        elif generate_broll_flag:
            records = cast(
                list[AssetRecord],
                cast(Any, ingest_fn)(input_path, **ingest_kwargs),
            )
            generate_fn = getattr(pipeline, "generate_broll_from_image", None)
            if not callable(generate_fn):
                ingest_kwargs["generate_broll"] = True
                records = cast(
                    list[AssetRecord],
                    cast(Any, ingest_fn)(input_path, **ingest_kwargs),
                )
            elif records:
                cast(Any, generate_fn)(
                    int(records[0].id),
                    motion=cast(Any, motion_value),
                    duration_sec=duration_sec,
                    encoder=settings.video_encoder,
                    look_effect=cast(Any, look_effect_value),
                    transition_effect=cast(Any, transition_effect_value),
                    animation_mode=animation_mode,
                    wallpaper=wallpaper_config,
                    alpha=alpha_flag,
                    extra_tags=tags,
                    auto_approve=approve_flag,
                )
        else:
            records = cast(
                list[AssetRecord],
                cast(Any, ingest_fn)(input_path, **ingest_kwargs),
            )
        if not records:
            print("ingest-image não retornou asset", file=sys.stderr)
            return 1
        primary = records[0]
        if getattr(args, "json", False):
            print(primary.model_dump_json())
        else:
            print(f"#{primary.id} {primary.file_path}")
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except httpx.HTTPError as exc:
        print(f"erro ao baixar imagem: {exc}", file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, RuntimeError) as exc:
        print(f"erro ao ingerir imagem: {exc}", file=sys.stderr)
        return 1
    finally:
        if work_dir is not None:
            shutil.rmtree(work_dir, ignore_errors=True)


def _cmd_extract_images(args: argparse.Namespace) -> int:
    try:
        tags = _validate_tags(list(getattr(args, "tag", []) or []))
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    labels = list(
        dict.fromkeys(
            str(label).strip()
            for label in (getattr(args, "label", []) or [])
            if str(label).strip()
        )
    )
    timestamps: list[float] = []
    for value in getattr(args, "timestamp", []) or []:
        timestamps.append(float(value))
    for value in getattr(args, "timestamps_list", None) or []:
        timestamps.append(float(value))
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    pipeline = _build_pipeline(
        settings, repo, no_embed=bool(getattr(args, "no_embed", False))
    )
    try:
        records = pipeline.extract_images_from_video(
            int(args.asset_id),
            count=int(getattr(args, "count", 4)),
            timestamps=timestamps or None,
            extra_tags=tags,
            labels=labels,
            auto_approve=bool(getattr(args, "auto_approve", False)),
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, RuntimeError) as exc:
        print(f"erro ao extrair imagens: {exc}", file=sys.stderr)
        return 1
    if getattr(args, "json", False):
        print(
            json.dumps(
                [record.model_dump(mode="json") for record in records],
                ensure_ascii=False,
            )
        )
    else:
        print(f"frames extraídos: {len(records)}")
        for record in records:
            print(f"#{record.id} {record.file_path}")
    return 0


def _cmd_inspect_template(args: argparse.Namespace) -> int:
    target = (
        getattr(args, "slug_or_kind", None)
        or getattr(args, "slug", None)
        or getattr(args, "kind", None)
    )
    target_text = str(target or "").strip()
    if not target_text:
        print("informe o slug ou kind do template/card", file=sys.stderr)
        return 2
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    try:
        schema = resolve_template_schema_via_mograph(target_text, repo=repo)
    except RenderBridgeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if getattr(args, "json", False):
        print(json.dumps(schema, ensure_ascii=False))
        return 0
    print(
        f"{schema.get('id')}: {schema.get('label') or schema.get('name') or ''} "
        f"[{schema.get('category')}]"
    )
    if schema.get("description"):
        print(str(schema["description"]))
    fields = schema.get("fields") or []
    if isinstance(fields, list):
        for field in fields:
            if isinstance(field, dict):
                print(
                    f"  - {field.get('name')}: {field.get('type')} "
                    f"(required={bool(field.get('required'))})"
                )
    return 0


def _cmd_suggest_script(args: argparse.Namespace) -> int:
    content = (
        getattr(args, "script_text_pos", None)
        or getattr(args, "script_text_opt", None)
    )
    file_arg = getattr(args, "script_file", None)
    if not content and file_arg:
        file_path = Path(str(file_arg))
        if not file_path.exists():
            print(
                f"arquivo de roteiro não encontrado: {file_path}",
                file=sys.stderr,
            )
            return 1
        try:
            content = read_text_utf8(file_path)
        except OSError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    if not isinstance(content, str) or not content.strip():
        print("roteiro vazio (informe texto ou --file)", file=sys.stderr)
        return 2
    labels = list(
        dict.fromkeys(
            str(label).strip()
            for label in (getattr(args, "label", []) or [])
            if str(label).strip()
        )
    )
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    engine = _build_engine(settings, repo)
    try:
        report = suggest_assets_for_script_service(
            content,
            repo,
            engine,
            max_per_class=int(getattr(args, "max_per_class", 3)),
            min_score=float(getattr(args, "min_score", 0.15)),
            labels=labels or None,
        )
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, RuntimeError) as exc:
        print(f"erro ao sugerir assets: {exc}", file=sys.stderr)
        return 1
    payload = report.model_dump(mode="json")
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False))
    else:
        print(f"trechos: {report.total_cues}")
        for cue in report.cues:
            print(
                f"#{cue.cue_index} [{cue.start_sec:.1f}-{cue.end_sec:.1f}s] "
                f"{cue.query}: vídeos={len(cue.videos)} imagens={len(cue.images)} "
                f"sfx={len(cue.sfx)} músicas={len(cue.music)}"
            )
    return 0


def _cmd_labels(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    as_json = bool(getattr(args, "json", False))
    try:
        create_name = getattr(args, "create", None)
        if create_name:
            label_record = repo.create_label(
                str(create_name),
                color=str(getattr(args, "color", "#4f8cff") or "#4f8cff"),
                description=str(getattr(args, "description", "") or ""),
                slug=getattr(args, "slug", None),
                parent_slug=getattr(args, "parent", None),
            )
            if as_json:
                print(label_record.model_dump_json())
            else:
                print(
                    f"{label_record.slug}: {label_record.name} "
                    f"({label_record.color})"
                )
            return 0
        delete_slug = getattr(args, "delete", None)
        if delete_slug:
            deleted = repo.delete_label(str(delete_slug))
            if not deleted:
                print(
                    f"label não encontrada: {delete_slug}",
                    file=sys.stderr,
                )
                return 1
            if as_json:
                print(
                    json.dumps(
                        {"deleted": True, "slug": str(delete_slug)},
                        ensure_ascii=False,
                    )
                )
            else:
                print(f"label removida: {delete_slug}")
            return 0
        asset_id = getattr(args, "asset_id", None)
        assign_labels = [
            str(label).strip()
            for label in (getattr(args, "assign", []) or [])
            if str(label).strip()
        ]
        if asset_id is not None and assign_labels:
            asset_record = repo.set_asset_labels(
                int(asset_id), assign_labels
            )
            if as_json:
                print(asset_record.model_dump_json())
            else:
                print(
                    f"#{asset_record.id} labels: "
                    f"{', '.join(asset_record.labels)}"
                )
            return 0
        labels = repo.list_labels()
        if as_json:
            print(
                json.dumps(
                    [
                        item.model_dump(mode="json")
                        for item in labels
                    ],
                    ensure_ascii=False,
                )
            )
        else:
            for item in labels:
                print(
                    f"{item.slug}: {item.name} ({item.color}) · "
                    f"{item.asset_count} asset(s)"
                )
        return 0
    except AssetNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2


def _cmd_recipes(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    recipes = list_all_recipes(repo.list_custom_recipes())
    if getattr(args, "json", False):
        print(
            json.dumps(
                [recipe.model_dump(mode="json") for recipe in recipes],
                ensure_ascii=False,
            )
        )
        return 0
    for recipe in recipes:
        suffix = (
            f" — {recipe.description}" if recipe.description else ""
        )
        print(f"{recipe.slug}: {recipe.name}{suffix}")
    return 0


def _cmd_templates(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    templates = repo.list_html_templates()
    if getattr(args, "json", False):
        print(
            json.dumps(
                [
                    record.model_dump(mode="json")
                    for record in templates
                ],
                ensure_ascii=False,
            )
        )
        return 0
    for record in templates:
        print(
            f"{record.slug}: {record.name} "
            f"({record.default_duration_sec}s)"
        )
    return 0


def _read_json_argument(raw_path: str) -> object:
    return json.loads(
        Path(raw_path).expanduser().read_text(encoding="utf-8-sig")
    )


def _worker_error_payload(
    error_code: str,
    message: str,
    **extra: object,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "ok": False,
        "error_code": error_code,
        "error": message,
        "results": [],
        "items": [],
    }
    payload.update(extra)
    return payload


def _emit_worker_json(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False))


def _parse_cli_ids(values: Sequence[object]) -> list[int]:
    parsed: list[int] = []
    for value in values:
        if isinstance(value, int):
            parsed.append(value)
            continue
        match = _LEADING_ID_RE.match(str(value))
        if match is None:
            raise ValueError(f"asset id inválido: {value!r}")
        parsed.append(int(match.group(1)))
    return parsed


_LEADING_ID_RE = re.compile(r"^\s*(\d+)")


def _cmd_catalog_enum(args: argparse.Namespace) -> int:
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    catalog = build_vault_enum_catalog(repo)
    _emit_worker_json(catalog.model_dump(mode="json"))
    return 0


def _cmd_query_json(args: argparse.Namespace) -> int:
    try:
        raw = _read_json_argument(str(args.request_json))
    except OSError as exc:
        _emit_worker_json(
            _worker_error_payload(
                "request_not_found",
                f"{type(exc).__name__}: {exc}",
            )
        )
        return 1
    except ValueError as exc:
        _emit_worker_json(
            _worker_error_payload("invalid_request_json", str(exc))
        )
        return 2
    if not isinstance(raw, dict):
        _emit_worker_json(
            _worker_error_payload(
                "invalid_request",
                "request JSON deve ser um objeto",
            )
        )
        return 2
    if bool(getattr(args, "no_embed", False)):
        raw = {**raw, "no_embed": True}
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    try:
        result = execute_vault_query(repo, raw, settings=settings)
    except EnumValidationError as exc:
        _emit_worker_json(
            _worker_error_payload(exc.code, str(exc))
        )
        return 2
    except ValidationError as exc:
        _emit_worker_json(
            _worker_error_payload("invalid_request", str(exc))
        )
        return 2
    except ValueError as exc:
        _emit_worker_json(
            _worker_error_payload("invalid_request", str(exc))
        )
        return 2
    except (OSError, RuntimeError) as exc:
        _emit_worker_json(
            _worker_error_payload(
                "query_failed",
                f"{type(exc).__name__}: {exc}",
            )
        )
        return 1
    _emit_worker_json(result)
    return 0


def _batch_item_error(
    index: int,
    error_code: str,
    message: str,
) -> dict[str, object]:
    return {
        "index": index,
        "ok": False,
        "error_code": error_code,
        "error": message,
        "results": [],
        "items": [],
    }


def _batch_shared_embedder(
    settings: Settings,
    queries: Sequence[object],
    *,
    no_embed: bool,
) -> Any | None:
    if no_embed:
        return None
    needs_embedding = any(
        isinstance(query, dict)
        and not bool(query.get("no_embed", False))
        and str(query.get("query") or "").strip()
        for query in queries
    )
    if not needs_embedding:
        return None
    try:
        return SiglipEmbedder(settings)
    except (ImportError, RuntimeError, TypeError):
        return None


def _cmd_query_batch_json(args: argparse.Namespace) -> int:
    try:
        raw = _read_json_argument(str(args.request_json))
    except OSError as exc:
        _emit_worker_json(
            _worker_error_payload(
                "request_not_found",
                f"{type(exc).__name__}: {exc}",
            )
        )
        return 1
    except ValueError as exc:
        _emit_worker_json(
            _worker_error_payload("invalid_request_json", str(exc))
        )
        return 2
    if not isinstance(raw, dict):
        _emit_worker_json(
            _worker_error_payload(
                "invalid_request",
                "request JSON deve ser um objeto",
            )
        )
        return 2
    queries = raw.get("queries")
    if not isinstance(queries, list):
        _emit_worker_json(
            _worker_error_payload(
                "invalid_request",
                "queries deve ser uma lista",
            )
        )
        return 2
    if not queries:
        _emit_worker_json({"ok": True, "count": 0, "results": []})
        return 0
    no_embed = bool(getattr(args, "no_embed", False))
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    catalog = build_vault_enum_catalog(repo)
    embedder = _batch_shared_embedder(settings, queries, no_embed=no_embed)
    results: list[dict[str, object]] = []
    for index, raw_query in enumerate(queries):
        if not isinstance(raw_query, dict):
            results.append(
                _batch_item_error(
                    index,
                    "invalid_request",
                    "cada query deve ser um objeto JSON",
                )
            )
            continue
        query_payload = dict(raw_query)
        if no_embed:
            query_payload["no_embed"] = True
        try:
            payload = execute_vault_query(
                repo,
                query_payload,
                catalog=catalog,
                settings=settings,
                embedder=embedder,
            )
        except EnumValidationError as exc:
            results.append(_batch_item_error(index, exc.code, str(exc)))
        except ValidationError as exc:
            results.append(
                _batch_item_error(index, "invalid_request", str(exc))
            )
        except ValueError as exc:
            results.append(
                _batch_item_error(index, "invalid_request", str(exc))
            )
        except (OSError, RuntimeError) as exc:
            results.append(
                _batch_item_error(
                    index,
                    "query_failed",
                    f"{type(exc).__name__}: {exc}",
                )
            )
        else:
            entry: dict[str, object] = dict(payload)
            entry["index"] = index
            entry["ok"] = True
            if not isinstance(entry.get("items"), list):
                raw_items = entry.get("results")
                entry["items"] = (
                    list(raw_items) if isinstance(raw_items, list) else []
                )
            results.append(entry)
    _emit_worker_json(
        {
            "ok": True,
            "count": len(queries),
            "results": results,
        }
    )
    return 0


def _cmd_record_use(args: argparse.Namespace) -> int:
    raw_ids: list[object] = []
    raw_ids.extend(getattr(args, "asset_ids", []) or [])
    raw_ids.extend(getattr(args, "asset_id", []) or [])
    raw_ids.extend(getattr(args, "asset_ids_opt", []) or [])
    request_json = getattr(args, "request_json", None)
    if request_json:
        try:
            payload = _read_json_argument(str(request_json))
        except (OSError, ValueError) as exc:
            _emit_worker_json(
                _worker_error_payload("invalid_request", str(exc))
            )
            return 2
        if isinstance(payload, dict):
            extra_ids = payload.get("asset_ids", payload.get("asset_id"))
            if isinstance(extra_ids, (str, int)):
                raw_ids.append(extra_ids)
            elif isinstance(extra_ids, Sequence):
                raw_ids.extend(extra_ids)
            else:
                _emit_worker_json(
                    _worker_error_payload(
                        "invalid_request",
                        "asset_ids ausente no request JSON",
                    )
                )
                return 2
        elif isinstance(payload, Sequence) and not isinstance(payload, str):
            raw_ids.extend(payload)
        else:
            _emit_worker_json(
                _worker_error_payload(
                    "invalid_request",
                    "request JSON deve conter asset_ids",
                )
            )
            return 2
    try:
        asset_ids = list(dict.fromkeys(_parse_cli_ids(raw_ids)))
    except ValueError as exc:
        _emit_worker_json(
            _worker_error_payload("invalid_request", str(exc))
        )
        return 2
    if not asset_ids:
        _emit_worker_json(
            {
                "ok": True,
                "recorded_ids": [],
                "recorded": [],
                "missing_ids": [],
                "missing": [],
            }
        )
        return 0
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    recorded_ids: list[int] = []
    missing_ids: list[int] = []
    for asset_id in asset_ids:
        try:
            repo.mark_used(int(asset_id))
        except AssetNotFoundError:
            missing_ids.append(int(asset_id))
            continue
        recorded_ids.append(int(asset_id))
    ok = bool(recorded_ids) or not missing_ids
    payload_out: dict[str, object] = {
        "ok": ok,
        "recorded_ids": recorded_ids,
        "recorded": recorded_ids,
        "missing_ids": missing_ids,
        "missing": missing_ids,
    }
    if missing_ids and not recorded_ids:
        payload_out.update(
            {
                "error_code": "asset_not_found",
                "error": "assets não encontrados: "
                + ", ".join(str(item) for item in missing_ids),
            }
        )
    _emit_worker_json(payload_out)
    return 0 if ok else 1


def _cmd_ingest_json(args: argparse.Namespace) -> int:
    raw_path = getattr(args, "request_json", None) or getattr(
        args, "request_file", None
    )
    if not raw_path:
        _emit_worker_json(
            _worker_error_payload(
                "invalid_request",
                "informe --request-json <path>",
            )
        )
        return 2
    try:
        payload = _read_json_argument(str(raw_path))
    except OSError as exc:
        _emit_worker_json(
            _worker_error_payload(
                "request_not_found",
                f"{type(exc).__name__}: {exc}",
            )
        )
        return 1
    except ValueError as exc:
        _emit_worker_json(
            _worker_error_payload("invalid_request_json", str(exc))
        )
        return 2
    if isinstance(payload, list):
        entries = payload
    elif isinstance(payload, dict) and isinstance(payload.get("assets"), list):
        entries = list(payload["assets"])  # type: ignore[arg-type]
    elif isinstance(payload, dict):
        entries = [payload]
    else:
        _emit_worker_json(
            _worker_error_payload(
                "invalid_request",
                "payload deve ser objeto ou lista de assets",
            )
        )
        return 2
    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    ingested: list[dict[str, object]] = []
    try:
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("cada asset deve ser um objeto JSON")
            record = ingest_asset_payload(repo, entry)
            ingested.append(record.model_dump(mode="json"))
    except (ValidationError, ValueError, RuntimeError, OSError) as exc:
        _emit_worker_json(
            _worker_error_payload(
                "ingest_failed",
                f"{type(exc).__name__}: {exc}",
                ingested=ingested,
            )
        )
        return 2
    _emit_worker_json(
        {
            "ok": True,
            "count": len(ingested),
            "ingested": ingested,
        }
    )
    return 0


_IMPORT_VIDEO_EXTENSIONS = frozenset({".mp4", ".mkv", ".mov", ".webm"})
_IMPORT_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_IMPORT_AUDIO_EXTENSIONS = frozenset(
    {".wav", ".mp3", ".ogg", ".flac", ".m4a"}
)
_IMPORT_CATEGORY_KINDS = {
    "videos": "video",
    "images": "image",
    "sfx": "sfx",
    "music": "music",
}


def _import_is_eligible_file(candidate: Path, root: Path | None = None) -> bool:
    if not candidate.is_file():
        return False
    if root is not None:
        try:
            relative = candidate.relative_to(root)
        except ValueError:
            relative = Path(candidate.name)
        parts = relative.parts
    else:
        parts = (candidate.name,)
    if any(part.startswith(".") for part in parts):
        return False
    if candidate.name.casefold().endswith(".tmp"):
        return False
    try:
        return candidate.stat().st_size > 0
    except OSError:
        return False


def _import_iter_files(root: Path) -> list[Path]:
    if root.is_file():
        return [root] if _import_is_eligible_file(root) else []
    if not root.is_dir():
        raise FileNotFoundError(f"diretório não encontrado: {root}")
    return [
        candidate
        for candidate in sorted(root.rglob("*"), key=lambda item: str(item))
        if _import_is_eligible_file(candidate, root)
    ]


def _import_audio_kind(path: Path) -> str:
    joined = "/".join(part.casefold() for part in path.parts)
    if any(
        token in joined
        for token in ("music", "musica", "música", "bgm", "trilha")
    ):
        return "music"
    return "sfx"


def _import_kind_for_path(path: Path) -> str | None:
    suffix = path.suffix.casefold()
    if suffix in _IMPORT_VIDEO_EXTENSIONS:
        return "video"
    if suffix in _IMPORT_IMAGE_EXTENSIONS:
        return "image"
    if suffix in _IMPORT_AUDIO_EXTENSIONS:
        return _import_audio_kind(path)
    return None


def _import_kind_allowed_for_extension(kind: str, path: Path) -> bool:
    suffix = path.suffix.casefold()
    if kind == "video":
        return suffix in _IMPORT_VIDEO_EXTENSIONS
    if kind == "image":
        return suffix in _IMPORT_IMAGE_EXTENSIONS
    if kind in {"sfx", "music"}:
        return suffix in _IMPORT_AUDIO_EXTENSIONS
    return False


def _cmd_import_dir(args: argparse.Namespace) -> int:
    raw_dirs = [
        str(item).strip()
        for item in (getattr(args, "directories", None) or [])
        if str(item).strip()
    ]
    raw_tags = [
        part.strip()
        for value in (getattr(args, "tags", None) or [])
        for part in str(value).split(",")
        if part.strip()
    ]
    raw_labels = [
        part.strip()
        for value in (getattr(args, "labels", None) or [])
        for part in str(value).split(",")
        if part.strip()
    ]
    labels = list(dict.fromkeys(raw_labels))
    from_approved = bool(getattr(args, "from_approved", False))
    approved_root_arg = getattr(args, "approved_root", None)
    category_sources: dict[str, list[object]] = {
        kind: list(getattr(args, f"{category}_source", None) or [])
        for category, kind in _IMPORT_CATEGORY_KINDS.items()
    }
    enabled_kinds: set[str] = set()
    forced_sources: list[tuple[Path, str]] = []
    for kind, values in category_sources.items():
        for value in values:
            if value is True:
                enabled_kinds.add(kind)
            elif str(value).strip():
                forced_sources.append((Path(str(value)).expanduser(), kind))
    non_empty_categories = [
        kind for kind, values in category_sources.items() if values
    ]
    if (
        not raw_dirs
        and len(forced_sources) == 1
        and len(non_empty_categories) > 1
    ):
        forced_kind = forced_sources[0][1]
        other_kinds = [
            kind for kind in non_empty_categories if kind != forced_kind
        ]
        if other_kinds and all(
            True in category_sources[kind] for kind in other_kinds
        ):
            candidate_dir = forced_sources[0][0]
            if candidate_dir.is_dir():
                raw_dirs.append(str(candidate_dir))
                enabled_kinds.update(non_empty_categories)
                forced_sources.clear()
    has_source_arg = bool(
        raw_dirs
        or from_approved
        or approved_root_arg
        or forced_sources
    )
    if not has_source_arg:
        _emit_worker_json(
            {
                "ok": False,
                "error_code": "no_import_source",
            }
        )
        return 2
    try:
        tags = _validate_tags(raw_tags)
    except ValueError as exc:
        _emit_worker_json(
            {
                "ok": False,
                "error_code": "invalid_tags",
                "errors": [["tags", "ValueError", str(exc)]],
            }
        )
        return 2
    errors: list[list[str]] = []
    tasks: list[tuple[Path, str]] = []
    seen_tasks: set[tuple[str, str]] = set()

    def _add_task(path: Path, kind: str) -> None:
        resolved = str(path.expanduser().resolve())
        key = (resolved, kind)
        if key in seen_tasks:
            return
        seen_tasks.add(key)
        tasks.append((Path(resolved), kind))

    for source_path, kind in forced_sources:
        try:
            files = _import_iter_files(source_path)
        except OSError as exc:
            errors.append([str(source_path), type(exc).__name__, str(exc)])
            continue
        for candidate in files:
            if _import_kind_allowed_for_extension(kind, candidate):
                _add_task(candidate, kind)
    allowed_kinds = enabled_kinds or {
        "video",
        "image",
        "sfx",
        "music",
    }
    for raw_dir in raw_dirs:
        source_path = Path(raw_dir).expanduser()
        try:
            files = _import_iter_files(source_path)
        except OSError as exc:
            errors.append([str(source_path), type(exc).__name__, str(exc)])
            continue
        for candidate in files:
            kind = _import_kind_for_path(candidate)
            if kind is not None and kind in allowed_kinds:
                _add_task(candidate, kind)
    if from_approved or approved_root_arg:
        approved_root = (
            Path(str(approved_root_arg)).expanduser()
            if approved_root_arg
            else Path.home() / ".vf-studio" / "approved"
        )
        try:
            approved_files = _import_iter_files(approved_root)
        except OSError as exc:
            errors.append(
                [str(approved_root), type(exc).__name__, str(exc)]
            )
            approved_files = []
        for candidate in approved_files:
            suffix = candidate.suffix.casefold()
            relative = candidate.relative_to(approved_root)
            top = (
                relative.parts[0].casefold()
                if len(relative.parts) > 1
                else ""
            )
            kind: str | None
            if suffix in _IMPORT_VIDEO_EXTENSIONS:
                kind = "video"
            elif suffix in _IMPORT_IMAGE_EXTENSIONS:
                kind = "image"
            elif suffix in _IMPORT_AUDIO_EXTENSIONS:
                if top == "music":
                    kind = "music"
                elif top == "sfx":
                    kind = "sfx"
                else:
                    kind = _import_audio_kind(candidate)
            else:
                kind = None
            if kind is not None and kind in allowed_kinds:
                _add_task(candidate, kind)

    settings = _settings_from_args(args)
    repo = _build_repo(settings)
    no_embed = bool(getattr(args, "no_embed", False))
    auto_approve = bool(getattr(args, "auto_approve", False))
    pipelines: dict[str, object] = {}
    tmp_root = Path(
        settings.tmp_dir or (Path(settings.data_dir) / "tmp")
    )
    tmp_root.mkdir(parents=True, exist_ok=True)

    def _pipeline_for(kind: str) -> object:
        key = "ingest" if kind in {"video", "image"} else kind
        cached = pipelines.get(key)
        if cached is not None:
            return cached
        if key == "ingest":
            pipeline: object = _build_pipeline(
                settings, repo, no_embed=no_embed
            )
        elif key == "sfx":
            pipeline = _build_sfx_pipeline(
                settings, repo, no_embed=no_embed
            )
        else:
            pipeline = _build_music_pipeline(
                settings, repo, no_embed=no_embed
            )
        pipelines[key] = pipeline
        return pipeline

    def _extract_record(kind: str, source: Path) -> AssetRecord:
        if kind == "video":
            probe_media(source)
            pipeline = cast(Any, _pipeline_for("video"))
            work_dir = Path(
                tempfile.mkdtemp(
                    prefix="vault-import-video-",
                    dir=str(tmp_root),
                )
            )
            try:
                temp_file = work_dir / source.name
                shutil.copy2(source, temp_file)
                return cast(
                    AssetRecord,
                    pipeline._register_file(
                        temp_file=temp_file,
                        stem_hint=source.stem,
                        source_url=None,
                        source_type="video",
                        title=source.stem,
                        tags=[
                            "tipo:footage",
                            "uso:fullscreen",
                            *tags,
                        ],
                        labels=labels,
                    ),
                )
            finally:
                shutil.rmtree(work_dir, ignore_errors=True)
        if kind == "image":
            pipeline = cast(Any, _pipeline_for("image"))
            records = cast(
                list[AssetRecord],
                pipeline.ingest_image_file(
                    source,
                    title=source.stem,
                    extra_tags=tags,
                    labels=labels,
                    auto_approve=auto_approve,
                ),
            )
            if not records:
                raise RuntimeError(
                    f"ingestão de imagem não retornou asset: {source}"
                )
            return records[0]
        if kind == "sfx":
            pipeline = cast(Any, _pipeline_for("sfx"))
            return cast(
                AssetRecord,
                pipeline.ingest_file(
                    source,
                    title=source.stem,
                    extra_tags=tags,
                    auto_approve=auto_approve,
                    source_url=None,
                ),
            )
        pipeline = cast(Any, _pipeline_for("music"))
        return cast(
            AssetRecord,
            pipeline.ingest_file(
                source,
                title=source.stem,
                extra_tags=tags,
                auto_approve=auto_approve,
                source_url=None,
            ),
        )

    imported = 0
    reused = 0
    for source, kind in tasks:
        try:
            before_total = repo.get_stats().total_assets
            record = _extract_record(kind, source)
            if auto_approve and record.status != "approved":
                record = repo.set_status(record.id, "approved")
            if labels:
                merged_labels = list(
                    dict.fromkeys([*record.labels, *labels])
                )
                if merged_labels != list(record.labels):
                    record = repo.set_asset_labels(
                        record.id, merged_labels
                    )
            after_total = repo.get_stats().total_assets
            if after_total > before_total:
                imported += 1
            else:
                reused += 1
        except Exception as exc:  # noqa: BLE001 - item isolado no lote
            errors.append([str(source), type(exc).__name__, str(exc)])
    payload_out: dict[str, object] = {
        "ok": not errors,
        "imported": imported,
        "reused": reused,
        "errors": errors,
    }
    _emit_worker_json(payload_out)
    return 0 if not errors else 2


# -- parser ------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--data-dir", type=Path, default=None, help="diretório de dados (default: data)"
    )

    parser = argparse.ArgumentParser(
        prog="vf-vault", description="vf-vault — biblioteca local de assets curados"
    )
    subparsers = parser.add_subparsers(dest="command")

    p_init = subparsers.add_parser("init", parents=[common], help="criar diretórios e schema")
    p_init.add_argument("--json", action="store_true")
    p_init.set_defaults(handler=_cmd_init)

    p_ingest = subparsers.add_parser("ingest", parents=[common], help="ingerir URLs")
    p_ingest.add_argument("urls", nargs="*")
    p_ingest.add_argument("--urls-file", default=None)
    p_ingest.add_argument("--tag", action="append", default=[])
    p_ingest.add_argument("--alpha", action="store_true")
    p_ingest.add_argument("--ken-burns", action="store_true")
    p_ingest.add_argument(
        "--fit-mode", choices=["auto", "cover", "blur_bg", "pad"], default="auto"
    )
    p_ingest.add_argument("--site-duration", type=float, default=None)
    p_ingest.add_argument(
        "--site-camera",
        choices=[
            "gentle_orbit",
            "cinematic_push",
            "drift_left",
            "drift_right",
            "showcase_reveal",
            "auto_rotate",
            "static",
            "flat",
            "tilt_left",
            "tilt_right",
            "zoom_in",
            "zoom_out",
            "full_turn",
            "spin_360",
        ],
        default="gentle_orbit",
    )
    p_ingest.add_argument(
        "--site-scroll",
        choices=["none", "down", "up", "down_up", "up_down"],
        default="down",
    )
    p_ingest.add_argument(
        "--window-fit",
        choices=["fill", "adaptive", "wide", "compact", "fullscreen"],
        default="fill",
    )
    easing_choices = list(get_args(EasingCurve))
    p_ingest.add_argument(
        "--scroll-easing",
        choices=easing_choices,
        default="slow_fast_slow",
    )
    p_ingest.add_argument(
        "--camera-easing",
        choices=easing_choices,
        default="ease_in_out_cubic",
    )
    p_ingest.add_argument(
        "--zoom-easing",
        choices=easing_choices,
        default="ease_in_out_sine",
    )
    p_ingest.add_argument("--zoom-start", type=float, default=1.0)
    p_ingest.add_argument("--zoom-end", type=float, default=1.06)
    p_ingest.add_argument(
        "--viewport-mode",
        choices=["desktop", "mobile", "tablet"],
        default="desktop",
    )
    p_ingest.add_argument(
        "--site-aspect",
        dest="aspect_preset",
        choices=["landscape_16_9", "portrait_9_16", "square_1_1"],
        default="landscape_16_9",
    )
    p_ingest.add_argument("--no-chrome", action="store_true")
    p_ingest.add_argument(
        "--wallpaper-preset",
        choices=list(WALLPAPER_PRESETS),
        default=None,
    )
    p_ingest.add_argument("--wallpaper-image", default=None)
    p_ingest.add_argument("--wallpaper-color-a", default="#0b1220")
    p_ingest.add_argument("--wallpaper-color-b", default="#1e293b")
    p_ingest.add_argument(
        "--dedup-mode",
        choices=["per_anchor", "static_anchors_only", "per_page"],
        default="per_anchor",
        help="como agrupar sites: 1 B-roll por passagem (#:~:text=), "
        "âncoras só no modo estático, ou 1 B-roll por página única",
    )
    p_ingest.add_argument("--page-zoom", type=float, default=1.08)
    p_ingest.add_argument(
        "--window-distance",
        choices=["close", "medium", "far"],
        default="close",
    )
    p_ingest.add_argument("--recipe", default=None)
    p_ingest.add_argument("--label", action="append", default=[])
    p_ingest.add_argument("--style-variant", action="append", default=[])
    p_ingest.add_argument("--randomize-styles", action="store_true")
    p_ingest.add_argument("--site-static", action="store_true")
    p_ingest.add_argument("--site-flat", action="store_true")
    p_ingest.add_argument("--no-site-scroll", action="store_true")
    p_ingest.add_argument("--no-site-highlight", action="store_true")
    p_ingest.add_argument("--group-preview", action="store_true")
    p_ingest.add_argument("--slice-long", action="store_true")
    p_ingest.add_argument("--clips-per-video", type=int, default=5)
    p_ingest.add_argument(
        "--look-effect",
        choices=[
            "none",
            "cinematic_warm",
            "cinematic_cool",
            "noir_bw",
            "high_contrast",
            "vignette",
            "tech_cyan",
        ],
        default="none",
    )
    p_ingest.add_argument(
        "--transition-effect",
        choices=["none", "fade_in", "fade_out", "fade_in_out"],
        default="none",
    )
    p_ingest.add_argument("--no-embed", action="store_true")
    p_ingest.add_argument("--json", action="store_true")
    p_ingest.set_defaults(handler=_cmd_ingest)

    p_slice = subparsers.add_parser(
        "slice-entity", parents=[common], help="criar biblioteca de uma entidade"
    )
    p_slice.add_argument("url_or_path")
    p_slice.add_argument("--entity", required=True)
    p_slice.add_argument("--max-clips", type=int, default=30)
    p_slice.add_argument("--approve", action="store_true")
    p_slice.add_argument(
        "--fit-mode", choices=["auto", "cover", "blur_bg", "pad"], default="auto"
    )
    p_slice.add_argument("--no-embed", action="store_true")
    p_slice.add_argument("--json", action="store_true")
    p_slice.set_defaults(handler=_cmd_slice_entity)

    p_tweet = subparsers.add_parser(
        "render-tweet", parents=[common], help="renderizar tweet de JSON local"
    )
    p_tweet.add_argument("--json", required=True, dest="json")
    p_tweet.add_argument("--out", required=True)
    p_tweet.add_argument("--alpha", action="store_true")
    p_tweet.add_argument("--duration", type=float, default=5.0)
    p_tweet.add_argument("--json-output", action="store_true")
    p_tweet.set_defaults(handler=_cmd_render_tweet)

    p_site = subparsers.add_parser(
        "render-site", parents=[common], help="renderizar site 3D de screenshot"
    )
    p_site.add_argument("--screenshot", required=True)
    p_site.add_argument("--out", required=True)
    p_site.add_argument("--title", default="")
    p_site.add_argument("--url-label", default="")
    p_site.add_argument("--alpha", action="store_true")
    p_site.add_argument("--duration", type=float, default=5.0)
    p_site.set_defaults(handler=_cmd_render_site)

    p_card_catalog = subparsers.add_parser(
        "card-catalog", parents=[common], help="catálogo de cards/efeitos (v0.11)"
    )
    p_card_catalog.add_argument("--json", action="store_true")
    p_card_catalog.set_defaults(handler=_cmd_card_catalog)

    p_card = subparsers.add_parser(
        "card", parents=[common], help="gerar/preview de card unificado (13 tipos)"
    )
    p_card.add_argument(
        "kind",
        choices=[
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
        ],
    )
    p_card.add_argument("--payload-json", required=True, dest="payload_json")
    p_card.add_argument("--preset", default=None)
    p_card.add_argument(
        "--aspect",
        dest="aspect_preset",
        choices=["landscape_16_9", "portrait_9_16", "square_1_1"],
        default="landscape_16_9",
    )
    p_card.add_argument("--duration", type=float, default=5.0)
    p_card.add_argument("--fps", type=int, default=30)
    p_card.add_argument("--alpha", action="store_true")
    p_card.add_argument("--tag", action="append", default=[])
    p_card.add_argument("--approve", action="store_true")
    p_card.add_argument("--preview-out", dest="preview_out", default=None)
    p_card.add_argument("--variants", type=int, default=1)
    p_card.add_argument("--no-embed", action="store_true")
    p_card.add_argument("--json", action="store_true")
    p_card.set_defaults(handler=_cmd_card)

    p_apply_wallpaper = subparsers.add_parser(
        "apply-wallpaper",
        parents=[common],
        help="compor vídeo alpha sobre wallpaper em novo MP4 opaco",
    )
    p_apply_wallpaper.add_argument("asset_id", type=int)
    p_apply_wallpaper.add_argument(
        "--preset",
        choices=list(WALLPAPER_PRESETS),
        default=None,
    )
    p_apply_wallpaper.add_argument("--image", default=None)
    p_apply_wallpaper.add_argument("--color-a", dest="color_a", default="#0b1220")
    p_apply_wallpaper.add_argument("--color-b", dest="color_b", default="#1e293b")
    p_apply_wallpaper.add_argument("--blur", type=float, default=0.0)
    p_apply_wallpaper.add_argument("--dim", type=float, default=0.0)
    p_apply_wallpaper.add_argument("--approve", action="store_true")
    p_apply_wallpaper.add_argument("--tag", action="append", default=[])
    p_apply_wallpaper.add_argument("--no-embed", action="store_true")
    p_apply_wallpaper.add_argument("--json", action="store_true")
    p_apply_wallpaper.set_defaults(handler=_cmd_apply_wallpaper)

    p_search = subparsers.add_parser("search", parents=[common], help="busca semântica")
    p_search.add_argument("query")
    p_search.add_argument("--tag", action="append", default=[])
    p_search.add_argument("--prefer-tag", action="append", default=[], dest="prefer_tag")
    p_search.add_argument("--min-score", type=float, default=None)
    p_search.add_argument("--limit", type=int, default=5)
    p_search.add_argument(
        "--orientation", choices=["any", "landscape", "portrait"], default="any"
    )
    p_search.add_argument("--min-duration", type=float, default=None)
    p_search.add_argument("--max-duration", type=float, default=None)
    p_search.add_argument("--exclude-id", type=int, action="append", default=[])
    p_search.add_argument("--json", action="store_true")
    p_search.set_defaults(handler=_cmd_search)

    p_doctor = subparsers.add_parser(
        "doctor", parents=[common], help="diagnóstico de ambiente"
    )
    p_doctor.add_argument("--json", action="store_true")
    p_doctor.set_defaults(handler=_cmd_doctor)

    p_discover = subparsers.add_parser(
        "discover", parents=[common], help="descobrir vídeos no YouTube"
    )
    p_discover.add_argument("query")
    p_discover.add_argument("--max-results", type=int, default=5)
    p_discover.add_argument("--min-sec", type=float, default=120.0)
    p_discover.add_argument("--max-sec", type=float, default=7200.0)
    p_discover.add_argument("--json", action="store_true")
    p_discover.set_defaults(handler=_cmd_discover)

    p_match = subparsers.add_parser(
        "match-script", parents=[common], help="casar roteiro SRT com B-rolls"
    )
    p_match.add_argument("--srt", required=True)
    p_match.add_argument("--min-score", type=float, default=None)
    p_match.add_argument("--min-window", type=float, default=2.0)
    p_match.add_argument("--max-window", type=float, default=8.0)
    p_match.add_argument("--allow-reuse", action="store_true")
    p_match.add_argument("--no-sfx", action="store_true")
    p_match.add_argument("--include-music", action="store_true")
    p_match.add_argument("--music-query", default="")
    p_match.add_argument("--out", default=None)
    p_match.add_argument("--json", action="store_true")
    p_match.set_defaults(handler=_cmd_match_script)

    p_headline = subparsers.add_parser(
        "render-headline", parents=[common], help="renderizar headline de JSON local"
    )
    p_headline.add_argument("--json", required=True, dest="json")
    p_headline.add_argument("--out", required=True)
    p_headline.add_argument("--alpha", action="store_true")
    p_headline.add_argument("--duration", type=float, default=5.0)
    p_headline.set_defaults(handler=_cmd_render_headline)

    p_quote = subparsers.add_parser(
        "render-quote", parents=[common], help="renderizar quote de JSON local"
    )
    p_quote.add_argument("--json", required=True, dest="json")
    p_quote.add_argument("--out", required=True)
    p_quote.add_argument("--alpha", action="store_true")
    p_quote.add_argument("--duration", type=float, default=5.0)
    p_quote.set_defaults(handler=_cmd_render_quote)

    p_reindex = subparsers.add_parser(
        "reindex", parents=[common], help="reindexar embeddings"
    )
    p_reindex.add_argument("--force", action="store_true")
    p_reindex.add_argument("--json", action="store_true")
    p_reindex.set_defaults(handler=_cmd_reindex)

    p_gc = subparsers.add_parser(
        "gc", parents=[common], help="coleta de lixo (dry-run sem --apply)"
    )
    p_gc.add_argument("--apply", action="store_true")
    p_gc.add_argument("--json", action="store_true")
    p_gc.set_defaults(handler=_cmd_gc)

    p_backup = subparsers.add_parser("backup", parents=[common], help="backup do SQLite")
    p_backup.add_argument("--out", required=True)
    p_backup.set_defaults(handler=_cmd_backup)

    p_seed_sfx = subparsers.add_parser(
        "seed-sfx", parents=[common], help="gerar pack inicial de 8 SFX sintetizados"
    )
    p_seed_sfx.add_argument("--inbox", action="store_true")
    p_seed_sfx.add_argument("--no-embed", action="store_true")
    p_seed_sfx.add_argument("--json", action="store_true")
    p_seed_sfx.set_defaults(handler=_cmd_seed_sfx)

    p_ingest_sfx = subparsers.add_parser(
        "ingest-sfx", parents=[common], help="ingerir SFX de arquivo, pasta ou URL"
    )
    p_ingest_sfx.add_argument("source")
    p_ingest_sfx.add_argument("--tag", action="append", default=[])
    p_ingest_sfx.add_argument("--start", type=float, default=None)
    p_ingest_sfx.add_argument("--end", type=float, default=None)
    p_ingest_sfx.add_argument("--title", default=None)
    p_ingest_sfx.add_argument("--approve", action="store_true")
    p_ingest_sfx.add_argument("--no-embed", action="store_true")
    p_ingest_sfx.add_argument("--json", action="store_true")
    p_ingest_sfx.set_defaults(handler=_cmd_ingest_sfx)

    p_search_sfx = subparsers.add_parser(
        "search-sfx", parents=[common], help="buscar efeitos sonoros"
    )
    p_search_sfx.add_argument("query")
    p_search_sfx.add_argument("--tag", action="append", default=[])
    p_search_sfx.add_argument("--prefer-tag", action="append", default=[], dest="prefer_tag")
    p_search_sfx.add_argument("--limit", type=int, default=5)
    p_search_sfx.add_argument("--min-duration", type=float, default=None)
    p_search_sfx.add_argument("--max-duration", type=float, default=None)
    p_search_sfx.add_argument("--exclude-id", type=int, action="append", default=[])
    p_search_sfx.add_argument("--no-embed", action="store_true")
    p_search_sfx.add_argument("--json", action="store_true")
    p_search_sfx.set_defaults(handler=_cmd_search_sfx)

    p_export = subparsers.add_parser(
        "export-plan-json",
        parents=[common],
        help="exportar plano SRT para rascunho JSON Kdenlive/edit_plan",
    )
    p_export.add_argument("--srt", required=True)
    p_export.add_argument("--out", required=True)
    p_export.add_argument("--project-name", default="broll_plan")
    p_export.add_argument("--aspect-preset", default="landscape_16_9")
    p_export.add_argument("--fps", type=int, default=30)
    p_export.add_argument("--min-score", type=float, default=None)
    p_export.add_argument("--no-sfx", action="store_true")
    p_export.add_argument("--include-music", action="store_true")
    p_export.add_argument("--music-query", default="")
    p_export.set_defaults(handler=_cmd_export_plan_json)

    p_mcp_config = subparsers.add_parser(
        "mcp-config", parents=[common], help="imprimir JSON de configuração MCP"
    )
    p_mcp_config.add_argument("--project-dir", type=Path, default=None)
    p_mcp_config.add_argument("--use-python", action="store_true")
    p_mcp_config.set_defaults(handler=_cmd_mcp_config)

    p_web_login = subparsers.add_parser(
        "web-login",
        parents=[common],
        help="abrir janela para login manual e salvar a sessão web",
    )
    p_web_login.add_argument("url")
    p_web_login.add_argument("--storage-state", default=None)
    p_web_login.add_argument("--user-data-dir", default=None)
    p_web_login.add_argument(
        "--channel", choices=["chrome", "msedge", "chromium"], default=None
    )
    p_web_login.set_defaults(handler=_cmd_web_login)

    p_verify_urls = subparsers.add_parser(
        "verify-urls",
        parents=[common],
        help="auditar classificação/locale de URLs (offline ou --live)",
    )
    p_verify_urls.add_argument("urls", nargs="*")
    p_verify_urls.add_argument("--urls-file", default=None)
    p_verify_urls.add_argument("--live", action="store_true")
    p_verify_urls.add_argument("--json", action="store_true")
    p_verify_urls.set_defaults(handler=_cmd_verify_urls)

    p_export_logs = subparsers.add_parser(
        "export-logs",
        parents=[common],
        help="exportar logs estruturados (jsonl/txt/zip) com segredos redigidos",
    )
    p_export_logs.add_argument("--out", required=True)
    p_export_logs.add_argument(
        "--format", choices=["zip", "jsonl", "txt"], default=None
    )
    p_export_logs.add_argument("--job-id", default=None)
    p_export_logs.add_argument(
        "--level", choices=["DEBUG", "INFO", "WARNING", "ERROR"], default=None
    )
    p_export_logs.add_argument("--no-doctor", action="store_true")
    p_export_logs.set_defaults(handler=_cmd_export_logs)

    p_seed_music = subparsers.add_parser(
        "seed-music", parents=[common], help="gerar pack inicial de 4 beds de música"
    )
    p_seed_music.add_argument("--inbox", action="store_true")
    p_seed_music.add_argument("--no-embed", action="store_true")
    p_seed_music.add_argument("--json", action="store_true")
    p_seed_music.set_defaults(handler=_cmd_seed_music)

    p_ingest_music = subparsers.add_parser(
        "ingest-music", parents=[common], help="ingerir música de arquivo, pasta ou URL"
    )
    p_ingest_music.add_argument("source")
    p_ingest_music.add_argument("--tag", action="append", default=[])
    p_ingest_music.add_argument("--bpm", type=float, default=None)
    p_ingest_music.add_argument("--key", default=None)
    p_ingest_music.add_argument("--title", default=None)
    p_ingest_music.add_argument("--approve", action="store_true")
    p_ingest_music.add_argument("--no-embed", action="store_true")
    p_ingest_music.add_argument("--json", action="store_true")
    p_ingest_music.set_defaults(handler=_cmd_ingest_music)

    p_search_music = subparsers.add_parser(
        "search-music", parents=[common], help="buscar músicas de fundo"
    )
    p_search_music.add_argument("query")
    p_search_music.add_argument("--tag", action="append", default=[])
    p_search_music.add_argument("--prefer-tag", action="append", default=[], dest="prefer_tag")
    p_search_music.add_argument("--min-bpm", type=float, default=None)
    p_search_music.add_argument("--max-bpm", type=float, default=None)
    p_search_music.add_argument("--limit", type=int, default=5)
    p_search_music.add_argument("--min-duration", type=float, default=None)
    p_search_music.add_argument("--max-duration", type=float, default=None)
    p_search_music.add_argument("--exclude-id", type=int, action="append", default=[])
    p_search_music.add_argument("--no-embed", action="store_true")
    p_search_music.add_argument("--json", action="store_true")
    p_search_music.set_defaults(handler=_cmd_search_music)

    p_ingest_image = subparsers.add_parser(
        "ingest-image",
        parents=[common],
        help="ingerir imagem local ou URL como recurso image",
    )
    p_ingest_image.add_argument("source")
    p_ingest_image.add_argument("--tag", action="append", default=[])
    p_ingest_image.add_argument("--label", action="append", default=[])
    p_ingest_image.add_argument("--source-url", default=None)
    p_ingest_image.add_argument("--title", default=None)
    p_ingest_image.add_argument("--description", default="")
    p_ingest_image.add_argument("--generate-broll", action="store_true")
    p_ingest_image.add_argument(
        "--animation-mode",
        choices=["ken_burns", "3d_orbit", "3d_tilt", "3d_zoom"],
        default="ken_burns",
    )
    p_ingest_image.add_argument(
        "--wallpaper-preset",
        choices=list(WALLPAPER_PRESETS),
        default=None,
    )
    p_ingest_image.add_argument("--alpha", action="store_true")
    p_ingest_image.add_argument("--motion", default="zoom_in")
    p_ingest_image.add_argument("--duration", type=float, default=5.0)
    p_ingest_image.add_argument("--look-effect", default="none")
    p_ingest_image.add_argument("--transition-effect", default="none")
    p_ingest_image.add_argument("--approve", action="store_true")
    p_ingest_image.add_argument("--no-embed", action="store_true")
    p_ingest_image.add_argument("--json", action="store_true")
    p_ingest_image.set_defaults(handler=_cmd_ingest_image)

    p_labels = subparsers.add_parser(
        "labels",
        parents=[common],
        help="listar/gerenciar Labels (pastas)",
    )
    p_labels.add_argument("--json", action="store_true")
    p_labels.add_argument("--create", default=None)
    p_labels.add_argument("--color", default="#4f8cff")
    p_labels.add_argument("--description", default="")
    p_labels.add_argument("--slug", default=None)
    p_labels.add_argument("--parent", default=None)
    p_labels.add_argument("--delete", default=None)
    p_labels.add_argument("--asset-id", type=int, default=None)
    p_labels.add_argument("--assign", action="append", default=[])
    p_labels.set_defaults(handler=_cmd_labels)

    p_extract_images = subparsers.add_parser(
        "extract-images",
        parents=[common],
        help="extrair frames de um asset vídeo como assets image",
    )
    p_extract_images.add_argument("asset_id", type=int)
    p_extract_images.add_argument("--count", type=int, default=4)
    p_extract_images.add_argument(
        "--timestamp", action="append", type=float, default=[]
    )
    p_extract_images.add_argument(
        "--timestamps",
        dest="timestamps_list",
        nargs="*",
        type=float,
        default=None,
    )
    p_extract_images.add_argument("--tag", action="append", default=[])
    p_extract_images.add_argument("--label", action="append", default=[])
    p_extract_images.add_argument(
        "--auto-approve", "--approve", dest="auto_approve", action="store_true"
    )
    p_extract_images.add_argument("--no-embed", action="store_true")
    p_extract_images.add_argument("--json", action="store_true")
    p_extract_images.set_defaults(handler=_cmd_extract_images)

    p_inspect_template = subparsers.add_parser(
        "inspect-template",
        parents=[common],
        help="inspecionar schema completo de card ou template HTML",
    )
    p_inspect_template.add_argument("slug_or_kind", nargs="?")
    p_inspect_template.add_argument("--slug", default=None)
    p_inspect_template.add_argument("--kind", default=None)
    p_inspect_template.add_argument("--json", action="store_true")
    p_inspect_template.set_defaults(handler=_cmd_inspect_template)

    p_suggest_script = subparsers.add_parser(
        "suggest-script",
        parents=[common],
        help="sugerir assets separados por classe para roteiro/Kdenlive",
    )
    p_suggest_script.add_argument("script_text_pos", nargs="?")
    p_suggest_script.add_argument(
        "--script", "--text", dest="script_text_opt", default=None
    )
    p_suggest_script.add_argument(
        "--file", "--srt", dest="script_file", default=None
    )
    p_suggest_script.add_argument("--max-per-class", type=int, default=3)
    p_suggest_script.add_argument("--min-score", type=float, default=0.15)
    p_suggest_script.add_argument("--label", action="append", default=[])
    p_suggest_script.add_argument("--json", action="store_true")
    p_suggest_script.set_defaults(handler=_cmd_suggest_script)

    p_recipes = subparsers.add_parser(
        "recipes", parents=[common], help="listar receitas de ingestão"
    )
    p_recipes.add_argument("--json", action="store_true")
    p_recipes.set_defaults(handler=_cmd_recipes)

    p_templates = subparsers.add_parser(
        "templates", parents=[common], help="listar templates HTML gerenciados"
    )
    p_templates.add_argument("--json", action="store_true")
    p_templates.set_defaults(handler=_cmd_templates)

    p_stats = subparsers.add_parser(
        "stats", parents=[common], help="estatísticas da biblioteca"
    )
    p_stats.add_argument("--json", action="store_true")
    p_stats.set_defaults(handler=_cmd_stats)

    p_catalog_enum = subparsers.add_parser(
        "catalog-enum",
        parents=[common],
        help="emitir JSON do Enum fechado (VaultEnumCatalog)",
    )
    p_catalog_enum.set_defaults(handler=_cmd_catalog_enum)

    p_query_json = subparsers.add_parser(
        "query-json",
        parents=[common],
        help="consulta JSON worker (Enum fechado + cooldown + fallback léxico)",
    )
    p_query_json.add_argument("--request-json", required=True)
    p_query_json.add_argument("--no-embed", action="store_true")
    p_query_json.set_defaults(handler=_cmd_query_json)

    p_query_batch = subparsers.add_parser(
        "query-batch-json",
        parents=[common],
        help="consulta JSON em lote (1 processo/embedder para N queries)",
    )
    p_query_batch.add_argument("--request-json", required=True)
    p_query_batch.add_argument("--no-embed", action="store_true")
    p_query_batch.set_defaults(handler=_cmd_query_batch_json)

    p_record_use = subparsers.add_parser(
        "record-use",
        parents=[common],
        help="registrar uso de assets aprovados (JSON)",
    )
    p_record_use.add_argument("asset_ids", nargs="*")
    p_record_use.add_argument("--asset-id", action="append", type=int, default=[], dest="asset_id")
    p_record_use.add_argument(
        "--asset-ids", nargs="+", type=int, default=[], dest="asset_ids_opt"
    )
    p_record_use.add_argument("--request-json", default=None)
    p_record_use.set_defaults(handler=_cmd_record_use)

    p_ingest_json = subparsers.add_parser(
        "ingest-json",
        parents=[common],
        help="registrar asset via JSON worker",
    )
    p_ingest_json.add_argument("request_file", nargs="?")
    p_ingest_json.add_argument("--request-json", default=None)
    p_ingest_json.set_defaults(handler=_cmd_ingest_json)

    p_import_dir = subparsers.add_parser(
        "import-dir",
        parents=[common],
        help="importar em lote pastas de vídeos, imagens, SFX e músicas",
    )
    p_import_dir.add_argument(
        "directories",
        nargs="*",
        help="pastas (ou arquivos) locais para varredura genérica",
    )
    for category in _IMPORT_CATEGORY_KINDS:
        p_import_dir.add_argument(
            f"--{category}",
            dest=f"{category}_source",
            action="append",
            nargs="?",
            const=True,
            default=None,
            metavar="DIR",
            help=(
                f"pasta/arquivo de {category} (opcional; sem valor usa "
                "como filtro de categoria)"
            ),
        )
    p_import_dir.add_argument(
        "--approved-root",
        default=None,
        help="raiz de mídia aprovada (default: ~/.vf-studio/approved)",
    )
    p_import_dir.add_argument(
        "--from-approved",
        action="store_true",
        help="importar também a raiz de mídia aprovada",
    )
    p_import_dir.add_argument("--tags", action="append", default=[])
    p_import_dir.add_argument("--labels", action="append", default=[])
    p_import_dir.add_argument("--auto-approve", action="store_true")
    p_import_dir.add_argument("--no-embed", action="store_true")
    p_import_dir.add_argument("--json", action="store_true")
    p_import_dir.set_defaults(handler=_cmd_import_dir)

    p_serve = subparsers.add_parser("serve", parents=[common], help="API + UI local")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.set_defaults(handler=_cmd_serve)

    p_mcp = subparsers.add_parser("mcp", parents=[common], help="servidor MCP (stdio)")
    p_mcp.set_defaults(handler=_cmd_mcp)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 2
    return int(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
