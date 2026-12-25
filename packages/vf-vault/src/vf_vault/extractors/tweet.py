"""Provedores pluggáveis de Tweet: syndication (grátis), API paga e JSON manual."""

from __future__ import annotations

import base64
import math
import re
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from vf_vault.config import Settings
from vf_vault.http_utils import build_http_client, request_with_retry
from vf_vault.io_utils import read_text_utf8

_SYNDICATION_URL = "https://cdn.syndication.twimg.com/tweet-result"
_TWITTERAPI_URL = "https://api.twitterapi.io/twitter/tweets"
_ALLOWED_HOSTS = frozenset(
    {
        "x.com",
        "www.x.com",
        "mobile.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
    }
)
_STATUS_RE = re.compile(r"/(?:[^/]+/)?status/(\d+)")
_BASE36_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


class TweetExtractionError(RuntimeError):
    """Falha ao buscar/interpretar um Tweet."""


class ProviderNotConfiguredError(RuntimeError):
    """Provedor que exige configuração (chave) não configurado."""


class TweetData(BaseModel):
    """Dados normalizados de um Tweet."""

    tweet_id: str
    author_name: str
    author_handle: str
    text: str
    created_at: str = ""
    verified: bool = False
    avatar_url: str | None = None
    media_urls: list[str] = Field(default_factory=list)
    likes: int | None = None
    retweets: int | None = None
    source_url: str = ""
    has_video: bool = False
    video_url: str | None = None


class TweetProvider(Protocol):
    """Contrato de provedores de Tweet."""

    def fetch(self, url_or_id: str) -> TweetData:
        """Busca um Tweet por URL, ID ou (manual) caminho de JSON."""
        ...


def extract_tweet_id(url_or_id: str) -> str:
    """Extrai o ID numérico de um Tweet a partir de ID ou URL x/twitter.com."""
    if isinstance(url_or_id, int):
        return str(url_or_id)
    candidate = str(url_or_id).strip()
    if candidate.isdigit():
        return candidate
    if not candidate:
        raise ValueError("URL/ID de tweet vazio")
    parse_target = candidate if "://" in candidate else f"https://{candidate}"
    parsed = urlparse(parse_target)
    host = (parsed.netloc or "").lower().split("@")[-1].split(":")[0]
    if host not in _ALLOWED_HOSTS:
        raise ValueError(
            f"URL de tweet inválida (host não permitido): {url_or_id!r}; "
            "esperado ID numérico ou URL x.com/twitter.com/.../status/{id}"
        )
    match = _STATUS_RE.search(parsed.path)
    if match is None:
        raise ValueError(
            f"URL de tweet sem '/status/{{id}}': {url_or_id!r}"
        )
    return match.group(1)


def _to_base36(value: int) -> str:
    if int(value) == 0:
        return "0"
    encoded = ""
    remaining = int(value)
    while remaining > 0:
        remaining, remainder = divmod(remaining, 36)
        encoded = _BASE36_DIGITS[remainder] + encoded
    return encoded


def _syndication_token(tweet_id: str) -> str:
    value = abs((int(tweet_id) / 1e15) * math.pi)
    int_part = int(value)
    frac = value - int_part
    frac_digits = ""
    for _ in range(11):
        if frac <= 0:
            break
        frac *= 36
        digit = int(frac)
        frac_digits += _BASE36_DIGITS[digit]
        frac -= digit
    raw = f"{_to_base36(int_part)}.{frac_digits}"
    token = re.sub(r"(0+|\.)", "", raw)
    return token or "1"


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _as_str(value: object) -> str:
    return value if isinstance(value, str) else ""


def _collect_media_urls(data: dict[str, object]) -> list[str]:
    urls: list[str] = []

    def collect(container: object) -> None:
        if not isinstance(container, dict):
            return
        media_obj = container.get("media")
        if not isinstance(media_obj, list):
            return
        for item in media_obj:
            if not isinstance(item, dict):
                continue
            for key in ("media_url_https", "media_url", "url"):
                candidate = item.get(key)
                if isinstance(candidate, str) and candidate and candidate not in urls:
                    urls.append(candidate)
                    break

    entities: object = data.get("entities")
    if isinstance(entities, dict):
        collect(entities)
    extended: object = data.get("extended_entities") or data.get("extendedEntities")
    if isinstance(extended, dict):
        collect(extended)
    return urls


def _variant_candidates_from_item(item: dict[str, object]) -> list[dict[str, object]]:
    candidates: list[dict[str, object]] = []
    direct = item.get("video_url")
    if isinstance(direct, str) and direct:
        candidates.append(
            {"url": direct, "content_type": "video/mp4", "bitrate": 0}
        )
    containers: list[object] = [item.get("video_info"), item.get("videoInfo"), item]
    for container in containers:
        if not isinstance(container, dict):
            continue
        variants = container.get("variants")
        if not isinstance(variants, list):
            continue
        for variant in variants:
            if isinstance(variant, dict):
                candidates.append(variant)
    return candidates


def _pick_best_mp4(candidates: list[dict[str, object]]) -> str | None:
    mp4_candidates: list[tuple[int, str]] = []
    for candidate in candidates:
        url = candidate.get("url")
        if not isinstance(url, str) or not url:
            continue
        content_type = candidate.get("content_type")
        is_mp4_type = isinstance(content_type, str) and "mp4" in content_type.lower()
        is_mp4_url = url.split("?")[0].lower().endswith(".mp4")
        if is_mp4_type or is_mp4_url:
            mp4_candidates.append((_as_int(candidate.get("bitrate")) or 0, url))
    if not mp4_candidates:
        return None
    return max(mp4_candidates)[1]


def _video_from_media_items(
    items: list[object],
) -> tuple[bool, str | None]:
    has_video = False
    candidates: list[dict[str, object]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        media_type = item.get("type")
        if media_type in ("video", "animated_gif"):
            has_video = True
            candidates.extend(_variant_candidates_from_item(item))
    return has_video, _pick_best_mp4(candidates)


def _media_items_from_container(container: object) -> list[object]:
    if not isinstance(container, dict):
        return []
    media_obj = container.get("media")
    if isinstance(media_obj, list):
        return list(media_obj)
    return []


def _syndication_video_info(
    data: dict[str, object],
) -> tuple[bool, str | None]:
    items: list[object] = []
    video_obj = data.get("video")
    if isinstance(video_obj, dict):
        items.append({"type": "video", "video_info": video_obj})
    media_details = data.get("mediaDetails")
    if isinstance(media_details, list):
        items.extend(media_details)
    elif isinstance(media_details, dict):
        items.append(media_details)
    for key in ("entities", "extended_entities", "extendedEntities"):
        items.extend(_media_items_from_container(data.get(key)))
    top_media = data.get("media")
    if isinstance(top_media, list):
        items.extend(top_media)
    return _video_from_media_items(items)


def _twitterapi_video_info(raw: dict[str, object]) -> tuple[bool, str | None]:
    items: list[object] = []
    video_obj = raw.get("video")
    if isinstance(video_obj, dict):
        items.append({"type": "video", "video_info": video_obj})
    direct_url = raw.get("video_url")
    if isinstance(direct_url, str) and direct_url:
        items.append({"type": "video", "video_url": direct_url})
    for key in ("extendedEntities", "extended_entities", "entities"):
        items.extend(_media_items_from_container(raw.get(key)))
    media_details = raw.get("mediaDetails")
    if isinstance(media_details, list):
        items.extend(media_details)
    top_media = raw.get("media")
    if isinstance(top_media, list):
        items.extend(top_media)
    return _video_from_media_items(items)


class SyndicationTweetProvider:
    """Provider gratuito via endpoint público de syndication do X/Twitter."""

    def __init__(
        self,
        transport: httpx.BaseTransport | None = None,
        *,
        client: httpx.Client | None = None,
        timeout: float = 15.0,
    ) -> None:
        self._transport = transport
        self._client = client
        self._timeout = float(timeout)

    def fetch(self, url_or_id: str) -> TweetData:
        tweet_id = extract_tweet_id(url_or_id)
        token = _syndication_token(tweet_id)
        url = f"{_SYNDICATION_URL}?id={tweet_id}&lang=en&token={token}"
        try:
            if self._client is not None:
                response = request_with_retry(self._client, url)
            else:
                with build_http_client(
                    timeout=self._timeout, transport=self._transport
                ) as client:
                    response = request_with_retry(client, url)
        except httpx.HTTPError as exc:
            raise TweetExtractionError(
                f"falha de rede ao buscar tweet {tweet_id} via syndication: {exc}"
            ) from exc
        if response.status_code != 200:
            raise TweetExtractionError(
                f"syndication retornou HTTP {response.status_code} para "
                f"o tweet {tweet_id}; tente o provider manual com JSON local"
            )
        try:
            parsed: object = response.json()
        except ValueError as exc:
            raise TweetExtractionError(
                f"syndication retornou JSON inválido para o tweet {tweet_id}"
            ) from exc
        if not isinstance(parsed, dict):
            raise TweetExtractionError(
                f"syndication retornou formato inesperado para o tweet {tweet_id}"
            )
        data = parsed
        text = data.get("text")
        user_obj = data.get("user")
        if not isinstance(text, str) or not text:
            raise TweetExtractionError(
                f"resposta da syndication sem campo 'text' para o tweet {tweet_id}; "
                "tente o provider manual com JSON local"
            )
        if not isinstance(user_obj, dict):
            raise TweetExtractionError(
                f"resposta da syndication sem campo 'user' para o tweet {tweet_id}; "
                "tente o provider manual com JSON local"
            )
        user = user_obj
        resolved_id = _as_str(data.get("id_str")) or tweet_id
        has_video, video_url = _syndication_video_info(data)
        handle = _as_str(user.get("screen_name"))
        avatar = user.get("profile_image_url_https") or user.get("profile_image_url")
        return TweetData(
            tweet_id=resolved_id,
            author_name=_as_str(user.get("name")),
            author_handle=handle,
            text=text,
            created_at=_as_str(data.get("created_at")),
            verified=bool(user.get("verified", False)),
            avatar_url=avatar if isinstance(avatar, str) else None,
            media_urls=_collect_media_urls(data),
            likes=_as_int(data.get("favorite_count")),
            retweets=_as_int(data.get("retweet_count")),
            has_video=has_video,
            video_url=video_url,
            source_url=(
                f"https://x.com/{handle}/status/{resolved_id}"
                if handle
                else f"https://x.com/i/status/{resolved_id}"
            ),
        )


def _map_twitterapi_tweet(raw: dict[str, object], fallback_id: str) -> TweetData:
    text = raw.get("text")
    if not isinstance(text, str) or not text:
        raise TweetExtractionError("resposta do twitterapi.io sem campo 'text'")
    author_obj = raw.get("author")
    author: dict[str, object] = author_obj if isinstance(author_obj, dict) else {}
    handle = ""
    for source in (author, raw):
        for key in ("userName", "screen_name", "username", "handle"):
            candidate = source.get(key)
            if isinstance(candidate, str) and candidate:
                handle = candidate
                break
        if handle:
            break
    name = _as_str(author.get("name")) or _as_str(raw.get("author_name"))
    avatar_obj: object = None
    for key in ("profilePicture", "avatar_url", "profile_image_url_https", "profile_image_url"):
        if author.get(key) is not None:
            avatar_obj = author.get(key)
            break
    if avatar_obj is None:
        avatar_obj = raw.get("avatar_url")
    verified_value = None
    for key in ("isBlueVerified", "verified", "verifiedBlue"):
        if author.get(key) is not None:
            verified_value = author.get(key)
            break
    if verified_value is None:
        verified_value = raw.get("verified", False)
    created = ""
    for key in ("createdAt", "created_at", "date"):
        candidate = raw.get(key)
        if isinstance(candidate, str) and candidate:
            created = candidate
            break
    likes = _as_int(raw.get("likeCount"))
    if likes is None:
        likes = _as_int(raw.get("favorite_count"))
    retweets = _as_int(raw.get("retweetCount"))
    if retweets is None:
        retweets = _as_int(raw.get("retweet_count"))
    tweet_id = (
        _as_str(raw.get("id_str"))
        or _as_str(raw.get("id"))
        or _as_str(raw.get("tweet_id"))
        or fallback_id
    )
    if tweet_id.isdigit() is False and raw.get("id") is not None:
        tweet_id = str(raw.get("id"))
    media_urls = _collect_media_urls(raw)
    if not media_urls:
        entities: object = raw.get("entities")
        if isinstance(entities, dict):
            media_urls = _collect_media_urls({"entities": entities})
    has_video, video_url = _twitterapi_video_info(raw)
    source_url = _as_str(raw.get("url")) or _as_str(raw.get("source_url"))
    if not source_url:
        source_url = (
            f"https://x.com/{handle}/status/{tweet_id}"
            if handle
            else f"https://x.com/i/status/{tweet_id}"
        )
    return TweetData(
        tweet_id=tweet_id,
        author_name=name,
        author_handle=handle,
        text=text,
        created_at=created,
        verified=bool(verified_value),
        avatar_url=avatar_obj if isinstance(avatar_obj, str) else None,
        media_urls=media_urls,
        likes=likes,
        retweets=retweets,
        has_video=has_video,
        video_url=video_url,
        source_url=source_url,
    )


class TwitterApiIoProvider:
    """Provider plugável twitterapi.io (exige chave; custo 0 quando ausente)."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        client: httpx.Client | None = None,
        timeout: float = 15.0,
    ) -> None:
        if api_key is None or not str(api_key).strip():
            raise ProviderNotConfiguredError(
                "twitterapi_io requer chave: defina TWITTERAPI_IO_KEY no .env "
                "ou use tweet_provider='syndication'"
            )
        self._api_key = str(api_key).strip()
        self._transport = transport
        self._client = client
        self._timeout = float(timeout)

    def fetch(self, url_or_id: str) -> TweetData:
        tweet_id = extract_tweet_id(url_or_id)
        url = f"{_TWITTERAPI_URL}?tweet_ids={tweet_id}"
        headers = {"X-API-Key": self._api_key}
        try:
            if self._client is not None:
                response = request_with_retry(self._client, url, headers=headers)
            else:
                with build_http_client(
                    timeout=self._timeout, transport=self._transport
                ) as client:
                    response = request_with_retry(client, url, headers=headers)
        except httpx.HTTPError as exc:
            raise TweetExtractionError(
                f"falha de rede ao buscar tweet {tweet_id} via twitterapi.io: {exc}"
            ) from exc
        if response.status_code != 200:
            raise TweetExtractionError(
                f"twitterapi.io retornou HTTP {response.status_code} "
                f"para o tweet {tweet_id}"
            )
        try:
            parsed: object = response.json()
        except ValueError as exc:
            raise TweetExtractionError(
                f"twitterapi.io retornou JSON inválido para o tweet {tweet_id}"
            ) from exc
        candidates: list[dict[str, object]] = []
        if isinstance(parsed, dict):
            data_obj: object = parsed.get("data")
            tweets_obj: object = None
            if isinstance(data_obj, dict):
                tweets_obj = data_obj.get("tweets")
                if tweets_obj is None and data_obj.get("text") is not None:
                    candidates.append(data_obj)
            if tweets_obj is None:
                tweets_obj = parsed.get("tweets")
            if isinstance(tweets_obj, list):
                for item in tweets_obj:
                    if isinstance(item, dict):
                        candidates.append(item)
            elif parsed.get("text") is not None:
                candidates.append(parsed)
        elif isinstance(parsed, list):
            for item in parsed:
                if isinstance(item, dict):
                    candidates.append(item)
        if not candidates:
            raise TweetExtractionError(
                f"twitterapi.io não retornou tweets para o ID {tweet_id}"
            )
        return _map_twitterapi_tweet(candidates[0], tweet_id)


class ManualTweetProvider:
    """Provider offline: lê e valida um JSON local de TweetData."""

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path is not None else None

    def fetch(self, url_or_id: str) -> TweetData:
        candidate = Path(str(url_or_id))
        source_path = candidate if candidate.exists() else self._path
        if source_path is None:
            raise FileNotFoundError(
                f"arquivo JSON de tweet não encontrado: {url_or_id}"
            )
        if not source_path.exists():
            raise FileNotFoundError(f"arquivo JSON de tweet não encontrado: {source_path}")
        content = read_text_utf8(source_path)
        try:
            return TweetData.model_validate_json(content)
        except Exception as exc:
            raise TweetExtractionError(
                f"JSON manual inválido em {source_path}: {exc}"
            ) from exc


def resolve_tweet_provider(settings: Settings) -> TweetProvider:
    """Escolhe o provider conforme ``Settings.tweet_provider`` (auto = grátis)."""
    provider_name = settings.tweet_provider
    if provider_name == "syndication":
        return SyndicationTweetProvider()
    if provider_name == "twitterapi_io":
        return TwitterApiIoProvider(settings.twitterapi_io_key or "")
    if provider_name == "manual":
        return ManualTweetProvider()
    if provider_name == "auto":
        if settings.twitterapi_io_key and settings.twitterapi_io_key.strip():
            return TwitterApiIoProvider(settings.twitterapi_io_key)
        return SyndicationTweetProvider()
    raise ValueError(f"tweet_provider inválido: {provider_name!r}")


def download_image_as_data_uri(
    url: str, max_bytes: int = 10 * 1024 * 1024
) -> str | None:
    """Baixa uma imagem em stream com limite de bytes e retorna data URI, ou None."""
    try:
        max_bytes_value = int(max_bytes)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("max_bytes deve ser > 0") from exc
    if max_bytes_value <= 0:
        raise ValueError("max_bytes deve ser > 0")
    candidate = str(url).strip()
    if not candidate:
        return None
    if candidate.startswith("data:"):
        return candidate
    local = Path(candidate)
    if not candidate.startswith(("http://", "https://")) and local.is_file():
        mime = "image/png"
        suffix = local.suffix.lower()
        if suffix in (".jpg", ".jpeg"):
            mime = "image/jpeg"
        elif suffix == ".webp":
            mime = "image/webp"
        elif suffix == ".gif":
            mime = "image/gif"
        try:
            if local.stat().st_size > max_bytes_value:
                return None
            local_payload = local.read_bytes()
        except OSError:
            return None
        if len(local_payload) > max_bytes_value:
            return None
        encoded_local = base64.b64encode(local_payload).decode("ascii")
        return f"data:{mime};base64,{encoded_local}"
    try:
        with (
            build_http_client(timeout=10.0) as client,
            client.stream("GET", candidate) as response,
        ):
            if not str(response.url).lower().startswith(
                ("http://", "https://")
            ):
                return None
            if response.status_code != 200:
                return None
            length_header = response.headers.get("content-length")
            if length_header is not None:
                try:
                    if int(length_header) > max_bytes_value:
                        return None
                except ValueError:
                    pass
            content_type = response.headers.get("content-type", "")
            mime = content_type.split(";")[0].strip().lower()
            if not mime.startswith("image/"):
                return None
            data = bytearray()
            for chunk in response.iter_bytes():
                if not chunk:
                    continue
                data.extend(chunk)
                if len(data) > max_bytes_value:
                    return None
    except (httpx.HTTPError, OSError, ValueError, RuntimeError):
        return None
    if not data:
        return None
    encoded = base64.b64encode(bytes(data)).decode("ascii")
    return f"data:{mime};base64,{encoded}"


__all__ = [
    "ManualTweetProvider",
    "ProviderNotConfiguredError",
    "SyndicationTweetProvider",
    "TweetData",
    "TweetExtractionError",
    "TweetProvider",
    "TwitterApiIoProvider",
    "download_image_as_data_uri",
    "extract_tweet_id",
    "resolve_tweet_provider",
]
