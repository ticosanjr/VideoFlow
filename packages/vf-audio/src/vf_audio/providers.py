"""Free music/SFX provider cascade with keyless fallbacks and WAV prep."""

from __future__ import annotations

import concurrent.futures
import hashlib
import html
import json
import math
import os
import random
import re
import shutil
import threading
import time
import unicodedata
import wave
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote
from uuid import uuid4

import httpx
import numpy as np
from vf_core.approved_media import list_approved_media
from vf_core.audio import normalize_loudness_2pass, read_wav_mono_float32
from vf_core.contracts import write_json_atomic
from vf_core.env import load_workspace_env
from vf_core.ffmpeg import (
    CoreMediaError,
    MediaProbe,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)
from vf_core.progress import compute_task_timeout
from vf_core.video_cache import (
    is_shared_cache_disabled,
    link_or_copy_file,
    resolve_shared_media_pool,
)
from vf_core.workspace import (
    SearchCache,
    collect_referenced_media_paths,
    resolve_shared_cache_dir,
)

from . import vault_adapter
from .cues import SFX_TAXONOMY
from .ducking import analyze_sfx_envelope
from .models import AudioCandidate, AudioKind, AudioProvider

USER_AGENT = "VFStudio/2.0 (https://github.com/ticosanjr/vf-studio; contact@bernardes.ai) httpx"
HTTP_TIMEOUT_SEC = 10.0
HTTP_CONNECT_TIMEOUT_SEC = 5.0
MAX_SEARCH_LIMIT = 100
MAX_BATCH_WORKERS = 16
_STDLIB_THREAD_POOL_EXECUTOR = ThreadPoolExecutor
MAX_SFX_DOWNLOAD_BYTES = 25 * 1024 * 1024
MAX_MUSIC_DOWNLOAD_BYTES = 100 * 1024 * 1024
_DOWNLOAD_CHUNK_BYTES = 65536
_SECRET_ENV_VARS = (
    "FREESOUND_API_KEY",
    "JAMENDO_CLIENT_ID",
    "COVERR_API_KEY",
)
_SECRET_QUERY_PARAM_RE = re.compile(
    r"(?i)([?&](?:token|client_id|api_key|apikey|key|access_token)=)"
    r"([^&#\s\"'<>]+)"
)
_KEYLESS_PROVIDERS = frozenset({"openverse", "wikimedia", "archive"})
_KEYLESS_CIRCUIT_COOLDOWN_SEC = 60.0
_KEYLESS_CIRCUIT_LOCK = threading.Lock()
_KEYLESS_CIRCUIT_OPEN_UNTIL: dict[tuple[str, object], float] = {}
MAX_SFX_DURATION_SEC = 45.0
SFX_MAX_SOURCE_DURATION_SEC = 3.5
SFX_TRIM_FALLBACK_MAX_SEC = 12.0
_SFX_REJECT_TERMS = (
    "laser",
    "alien",
    "horror",
    "scream",
    "monster",
    "siren",
    "alarm",
    "explosion",
    "gun",
    "laugh",
    "voice",
    "speech",
    "pack",
    "collection",
    "compilation",
    "loop",
    "ambience",
    "music",
    "song",
    "melody",
)
SFX_TRIM_MAX_SEC = 2.5
MIN_MUSIC_DURATION_SEC = 10.0
RETRY_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
RETRY_DELAYS = (0.4, 1.2)
_VOCAL_BLOCKLIST = frozenset(
    {
        "vocal",
        "vocals",
        "vocalist",
        "lyrics",
        "lyric",
        "singing",
        "singer",
        "choir",
        "rap",
        "spoken",
        "voice",
        "acapella",
    }
)
_SFX_WEATHER_BLOCKLIST = ("wind", "snow", "rain", "storm", "sonification")
_WHOOSH_SYNONYMS = {
    "whoosh": ("swoosh", "swish"),
    "swoosh": ("whoosh", "swish"),
    "swish": ("whoosh", "swoosh"),
}
_SFX_SPEECH_BLOCKLIST = (
    "lingua libre",
    "ll-q",
    "pronunciation",
    "pronounced",
    "spoken",
    "speech",
    "voice",
    "vocal",
    "saying",
    "en-us-",
    "en-uk-",
    "fr-",
    "pt-",
    "es-",
    "de-",
)
AUDIO_EXTENSIONS = {".mp3", ".ogg", ".wav", ".flac", ".m4a"}
VaultSourceMode = Literal[
    "vault_only",
    "vault_first",
    "online_only",
    "auto",
    "approved_only",
]
_VAULT_SOURCE_MODES = frozenset(
    {"vault_only", "vault_first", "online_only", "auto", "approved_only"}
)
OPENVERSE_AUDIO_API = "https://api.openverse.org/v1/audio/"
WIKIMEDIA_API = "https://commons.wikimedia.org/w/api.php"


def providers_status() -> dict[str, Any]:
    """Report optional API keys and keyless/local provider availability."""
    load_workspace_env()
    return {
        "freesound": {
            "configured": bool(os.environ.get("FREESOUND_API_KEY")),
            "requires_key": True,
        },
        "jamendo": {
            "configured": bool(os.environ.get("JAMENDO_CLIENT_ID")),
            "requires_key": True,
        },
        "openverse": {
            "configured": True,
            "requires_key": False,
        },
        "wikimedia": {
            "configured": True,
            "requires_key": False,
        },
        "local": {
            "configured": True,
            "requires_key": False,
        },
        "archive": {
            "configured": True,
            "requires_key": False,
        },
        "coverr": {
            "configured": bool(os.environ.get("COVERR_API_KEY")),
            "requires_key": True,
        },
        "vf_vault": {
            "configured": vault_adapter.vault_available(),
            "requires_key": False,
        },
    }


def _classify_license(
    raw: object,
    *,
    allow_attribution: bool,
) -> tuple[str, bool, bool] | None:
    text = " ".join(str(raw or "").upper().split())
    if not text:
        return None
    if text == "LOCAL_CURATED":
        return ("local_curated", True, False)
    if "/ZERO/" in text or "PUBLICDOMAIN" in text or "PUBLIC DOMAIN" in text:
        label = "Public Domain" if "PUBLIC DOMAIN" in text else "CC0"
        return (label, True, False)
    if "NC" in text or "ND" in text:
        return None
    slug_match = re.search(r"/LICENSES/([A-Z0-9-]+)", text)
    if slug_match:
        slug = slug_match.group(1)
        if slug in {"BY", "BY-SA"}:
            if allow_attribution:
                return (f"CC-{slug}", True, True)
            return None
    if (
        text in {"CC0", "PDM"}
        or text.startswith("PUBLIC DOMAIN")
        or "CC0" in text
        or "CREATIVE COMMONS 0" in text
        or "CREATIVE COMMONS ZERO" in text
        or "CC PDM" in text
    ):
        label = "Public Domain" if "PUBLIC DOMAIN" in text else "CC0"
        return (label, True, False)
    if "CC-BY-SA" in text or "CC BY-SA" in text or text == "BY-SA":
        if allow_attribution:
            return ("CC-BY-SA", True, True)
        return None
    if "CC-BY" in text or "CC BY" in text or text == "BY":
        if allow_attribution:
            return ("CC-BY", True, True)
        return None
    return None


def _duration_acceptable(kind: AudioKind, duration_sec: float) -> bool:
    if kind == "music":
        return duration_sec >= MIN_MUSIC_DURATION_SEC
    if duration_sec <= 0:
        return True
    return duration_sec <= MAX_SFX_DURATION_SEC


def _is_speech_blocked(
    *fields: str,
) -> bool:
    folded = " ".join(str(field or "") for field in fields).casefold()
    if not folded.strip():
        return False
    return any(term in folded for term in _SFX_SPEECH_BLOCKLIST)


def _is_rejected_sfx(*fields: str) -> bool:
    folded = " ".join(str(field or "") for field in fields).casefold()
    if not folded.strip():
        return False
    return any(term in folded for term in _SFX_REJECT_TERMS)


def _online_candidate(
    *,
    candidate_id: str,
    kind: AudioKind,
    provider: AudioProvider,
    title: str,
    raw_license: object,
    source_url: str,
    download_url: str,
    duration_sec: float,
    sample_rate: int,
    channels: int,
    query: str,
    allow_attribution: bool,
    creator: str = "",
    license_version: str = "",
) -> AudioCandidate | None:
    classified = _classify_license(
        raw_license,
        allow_attribution=allow_attribution,
    )
    if classified is None:
        return None
    if not _duration_acceptable(kind, duration_sec):
        return None
    if kind == "sfx" and _is_speech_blocked(
        title,
        source_url,
        download_url,
        creator,
    ):
        return None
    license_label, license_safe, attribution = classified
    return AudioCandidate(
        candidate_id=candidate_id,
        kind=kind,
        provider=provider,
        title=title,
        creator=creator,
        license=license_label,
        license_version=license_version,
        license_safe=license_safe,
        attribution_required=attribution,
        source_url=_clean_source_url(source_url),
        download_url=download_url,
        duration_sec=max(0.0, duration_sec),
        sample_rate=max(0, sample_rate),
        channels=max(0, channels),
        query=query,
    )


def _http_timeout(value: float | None = None) -> httpx.Timeout:
    capped = HTTP_TIMEOUT_SEC if value is None else min(
        HTTP_TIMEOUT_SEC,
        max(0.1, float(value)),
    )
    return httpx.Timeout(
        capped,
        connect=min(HTTP_CONNECT_TIMEOUT_SEC, capped),
    )


def _build_client(
    transport: httpx.BaseTransport | None = None,
) -> httpx.Client:
    return httpx.Client(
        headers={
            "User-Agent": USER_AGENT,
            "Api-User-Agent": USER_AGENT,
        },
        timeout=_http_timeout(),
        follow_redirects=True,
        transport=transport,
    )


def _keyless_circuit_key(
    provider: str,
    client: httpx.Client | None,
) -> tuple[str, object]:
    transport = getattr(client, "_transport", None) if client is not None else None
    handler = getattr(transport, "handler", None)
    if handler is not None:
        try:
            hash(handler)
        except TypeError:
            handler = id(handler)
        return provider, handler
    return provider, None


def _keyless_circuit_open(
    provider: str,
    client: httpx.Client | None,
) -> bool:
    if provider not in _KEYLESS_PROVIDERS:
        return False
    key = _keyless_circuit_key(provider, client)
    now = time.monotonic()
    with _KEYLESS_CIRCUIT_LOCK:
        until = _KEYLESS_CIRCUIT_OPEN_UNTIL.get(key)
        if until is None:
            return False
        if until <= now:
            _KEYLESS_CIRCUIT_OPEN_UNTIL.pop(key, None)
            return False
        return True


def _mark_keyless_circuit_open(
    provider: str,
    client: httpx.Client | None,
) -> None:
    if provider not in _KEYLESS_PROVIDERS:
        return
    key = _keyless_circuit_key(provider, client)
    with _KEYLESS_CIRCUIT_LOCK:
        _KEYLESS_CIRCUIT_OPEN_UNTIL[key] = (
            time.monotonic() + _KEYLESS_CIRCUIT_COOLDOWN_SEC
        )


def _clear_keyless_circuit(
    provider: str,
    client: httpx.Client | None,
) -> None:
    if provider not in _KEYLESS_PROVIDERS:
        return
    key = _keyless_circuit_key(provider, client)
    with _KEYLESS_CIRCUIT_LOCK:
        _KEYLESS_CIRCUIT_OPEN_UNTIL.pop(key, None)


def _clear_keyless_circuits() -> None:
    """Reset keyless provider circuit breakers (tests/diagnostics)."""
    with _KEYLESS_CIRCUIT_LOCK:
        _KEYLESS_CIRCUIT_OPEN_UNTIL.clear()


def _sanitize_error_text(text: str) -> str:
    """Redact API keys from exception and warning text."""
    cleaned = _SECRET_QUERY_PARAM_RE.sub(r"\1***", str(text or ""))
    for env_name in _SECRET_ENV_VARS:
        secret = os.environ.get(env_name, "")
        if secret:
            cleaned = cleaned.replace(secret, "***")
    return cleaned


def _capped_search_limit(limit: int) -> int:
    return max(1, min(int(limit), MAX_SEARCH_LIMIT))


def _sleep_retry_delay(delays: list[float]) -> None:
    delay = delays.pop(0)
    time.sleep(delay * random.uniform(0.85, 1.15))


def _request_with_retry(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    retry_delays: Sequence[float] | None = None,
    timeout: float | None = None,
    fail_fast_429_timeout: bool = False,
) -> httpx.Response:
    delays = list(RETRY_DELAYS if retry_delays is None else retry_delays)
    while True:
        try:
            request_kwargs: dict[str, Any] = {
                "params": params,
                "headers": headers,
                "timeout": _http_timeout(timeout),
            }
            response = client.get(url, **request_kwargs)
        except httpx.TimeoutException:
            if fail_fast_429_timeout or not delays:
                raise
            _sleep_retry_delay(delays)
            continue
        if response.status_code == 429 and fail_fast_429_timeout:
            return response
        if response.status_code in RETRY_STATUS_CODES and delays:
            _sleep_retry_delay(delays)
            continue
        return response


def _get_json(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    retry_delays: Sequence[float] | None = None,
    keyless_provider: str = "",
) -> Any:
    fail_fast = keyless_provider in _KEYLESS_PROVIDERS
    try:
        response = _request_with_retry(
            client,
            url,
            params=params,
            headers=headers,
            retry_delays=retry_delays,
            fail_fast_429_timeout=fail_fast,
        )
    except httpx.TimeoutException:
        if fail_fast:
            _mark_keyless_circuit_open(keyless_provider, client)
        raise
    if fail_fast and response.status_code == 429:
        _mark_keyless_circuit_open(keyless_provider, client)
        response.raise_for_status()
    response.raise_for_status()
    if fail_fast:
        _clear_keyless_circuit(keyless_provider, client)
    return response.json()

def _clean_source_url(value: object) -> str:
    text = str(value or "").strip()
    if not text or "..." in text:
        return ""
    if any(character.isspace() for character in text):
        return ""
    if not text.startswith(("http://", "https://")):
        return ""
    return text


def _license_version_from_text(raw: object) -> str:
    match = re.search(r"(\d+\.\d+)", str(raw or ""))
    return match.group(1) if match else ""


def _clean_creator(raw: object) -> str:
    if isinstance(raw, (list, tuple)):
        raw = ", ".join(str(item) for item in raw if str(item).strip())
    text = re.sub(r"<[^>]+>", " ", str(raw or ""))
    text = " ".join(html.unescape(text).split())
    return text or "Unknown"


def _is_vocal_title(title: str) -> bool:
    folded = unicodedata.normalize("NFKD", title.casefold())
    folded = "".join(character for character in folded if not unicodedata.combining(character))
    tokens = set(re.findall(r"[a-z0-9]+", folded))
    if tokens & _VOCAL_BLOCKLIST:
        return True
    return any(phrase in folded for phrase in ("hip hop vocal", "feat.", "ft.", "feat ", "ft "))


def _safe_stem(value: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "-", value).strip("-_")
    return (stem or "audio")[:60]


def _freesound_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    key = os.environ.get("FREESOUND_API_KEY", "")
    if not key:
        return []
    limit = _capped_search_limit(limit)
    payload = _get_json(
        client,
        "https://freesound.org/apiv2/search/text/",
        params={
            "query": query,
            "token": key,
            "page_size": max(1, limit),
            "fields": "id,name,duration,license,previews,url,username",
        },
    )
    candidates: list[AudioCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        previews = item.get("previews") or {}
        download_url = previews.get("preview-hq-mp3")
        if not download_url:
            continue
        candidate = _online_candidate(
            candidate_id=f"freesound-{item.get('id')}",
            kind=kind,
            provider="freesound",
            title=str(item.get("name") or query),
            raw_license=item.get("license"),
            source_url=str(item.get("url") or ""),
            download_url=str(download_url),
            duration_sec=float(item.get("duration") or 0.0),
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(item.get("username")),
            license_version=_license_version_from_text(item.get("license")),
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _jamendo_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    client_id = os.environ.get("JAMENDO_CLIENT_ID", "")
    if not client_id:
        return []
    limit = _capped_search_limit(limit)
    payload = _get_json(
        client,
        "https://api.jamendo.com/v3.0/tracks/",
        params={
            "client_id": client_id,
            "format": "json",
            "limit": max(1, limit),
            "search": query,
            "audioformat": "mp32",
        },
    )
    candidates: list[AudioCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        allowed = item.get("audiodownload_allowed")
        if allowed in {True, "true", "1"} and item.get("audiodownload"):
            download_url = str(item["audiodownload"])
        else:
            download_url = str(item.get("audio") or "")
        if not download_url:
            continue
        raw_license = (
            item.get("license") or item.get("license_ccurl") or item.get("license_cc_url") or ""
        )
        candidate = _online_candidate(
            candidate_id=f"jamendo-{item.get('id')}",
            kind=kind,
            provider="jamendo",
            title=str(item.get("name") or query),
            raw_license=raw_license,
            source_url=str(item.get("shareurl") or item.get("url") or ""),
            download_url=download_url,
            duration_sec=float(item.get("duration") or 0.0),
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(item.get("artist_displayname") or item.get("artist_name")),
            license_version=_license_version_from_text(raw_license),
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _openverse_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    limit = _capped_search_limit(limit)
    payload = _get_json(
        client,
        OPENVERSE_AUDIO_API,
        params={"q": query, "page_size": max(1, limit)},
        keyless_provider="openverse",
    )
    candidates: list[AudioCandidate] = []
    for item in (payload.get("results") or [])[:limit]:
        download_url = item.get("url")
        if not download_url:
            continue
        candidate = _online_candidate(
            candidate_id=f"openverse-{item.get('id')}",
            kind=kind,
            provider="openverse",
            title=str(item.get("title") or query),
            raw_license=item.get("license"),
            source_url=str(item.get("foreign_landing_url") or ""),
            download_url=str(download_url),
            duration_sec=float(item.get("duration") or 0.0),
            sample_rate=int(item.get("sample_rate") or 0),
            channels=int(item.get("channels") or 0),
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(item.get("creator")),
            license_version=str(
                item.get("license_version") or _license_version_from_text(item.get("license")) or ""
            ),
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _wikimedia_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    limit = _capped_search_limit(limit)
    payload = _get_json(
        client,
        WIKIMEDIA_API,
        params={
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": 6,
            "gsrsearch": f"{query} filetype:audio",
            "gsrlimit": max(1, limit),
            "prop": "imageinfo",
            "iiprop": "url|size|mime|extmetadata",
            "iilimit": 1,
        },
        keyless_provider="wikimedia",
    )
    pages = (payload.get("query") or {}).get("pages") or {}
    candidates: list[AudioCandidate] = []
    for page in pages.values():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "")
        download_url = info.get("url")
        if not mime.startswith("audio/") or not download_url:
            continue
        metadata = info.get("extmetadata") or {}
        raw_license = (metadata.get("LicenseShortName") or {}).get("value")
        candidate = _online_candidate(
            candidate_id=f"wikimedia-{page.get('pageid')}",
            kind=kind,
            provider="wikimedia",
            title=str(page.get("title") or query),
            raw_license=raw_license,
            source_url=str(info.get("descriptionurl") or ""),
            download_url=str(download_url),
            duration_sec=float(info.get("duration") or 0.0),
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(
                (metadata.get("Artist") or {}).get("value")
                or (metadata.get("Credit") or {}).get("value")
            ),
            license_version=_license_version_from_text(raw_license),
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _parse_ia_duration(raw: object) -> float:
    if isinstance(raw, bool) or raw is None:
        return 0.0
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    if not text:
        return 0.0
    if ":" in text:
        total = 0.0
        for part in text.split(":"):
            try:
                total = total * 60.0 + float(part)
            except ValueError:
                return 0.0
        return total
    try:
        return float(text)
    except ValueError:
        return 0.0


def _archive_candidates(
    client: httpx.Client,
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    allow_attribution: bool,
) -> list[AudioCandidate]:
    limit = _capped_search_limit(limit)
    payload = _get_json(
        client,
        "https://archive.org/advancedsearch.php",
        params={
            "q": f"{query} AND mediatype:audio",
            "fl[]": ["identifier", "title", "license", "duration"],
            "rows": max(1, limit),
            "page": "1",
            "output": "json",
        },
        keyless_provider="archive",
    )
    docs = ((payload.get("response") or {}).get("docs") or [])[:limit]
    candidates: list[AudioCandidate] = []
    for doc in docs:
        identifier = str(doc.get("identifier") or "")
        if not identifier:
            continue
        metadata_payload = _get_json(
            client,
            f"https://archive.org/metadata/{quote(identifier, safe='')}",
            keyless_provider="archive",
        )
        metadata = metadata_payload.get("metadata") or {}
        files = metadata_payload.get("files") or []
        audio_files = [
            entry
            for entry in files
            if str(entry.get("name") or "").lower().rsplit(".", 1)[-1]
            in {"mp3", "ogg", "wav", "flac", "m4a"}
        ]
        if not audio_files:
            continue

        def _size(entry: dict[str, Any]) -> int:
            try:
                return int(entry.get("size") or 0)
            except (TypeError, ValueError):
                return 0

        mp3_files = [
            entry for entry in audio_files if str(entry.get("name") or "").lower().endswith(".mp3")
        ]
        pool = mp3_files or audio_files
        chosen = max(pool, key=_size)
        filename = str(chosen.get("name") or "")
        if not filename:
            continue
        download_url = (
            f"https://archive.org/download/{quote(identifier, safe='')}/{quote(filename, safe='')}"
        )
        raw_license = metadata.get("license") or doc.get("license") or ""
        duration_sec = _parse_ia_duration(metadata.get("duration") or doc.get("duration"))
        candidate = _online_candidate(
            candidate_id=f"archive-{identifier}",
            kind=kind,
            provider="archive",
            title=str(metadata.get("title") or doc.get("title") or query),
            raw_license=raw_license,
            creator=_clean_creator(metadata.get("creator") or doc.get("creator")),
            license_version=_license_version_from_text(raw_license),
            source_url=(f"https://archive.org/details/{quote(identifier, safe='')}"),
            download_url=download_url,
            duration_sec=duration_sec,
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
        )
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _fast_probe_local_audio(path: Path) -> MediaProbe | None:
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as reader:
                channels = int(reader.getnchannels())
                sample_width = int(reader.getsampwidth())
                frame_rate = int(reader.getframerate())
                frames = int(reader.getnframes())
        except (OSError, EOFError, wave.Error):
            try:
                probe = probe_media(path)
            except CoreMediaError:
                return None
            return probe
        if channels <= 0 or frame_rate <= 0 or frames <= 0:
            return None
        codecs = {
            1: "pcm_u8",
            2: "pcm_s16le",
            3: "pcm_s24le",
            4: "pcm_s32le",
        }
        return MediaProbe(
            path=str(path.resolve()),
            duration_sec=frames / float(frame_rate),
            has_audio=True,
            sample_rate=frame_rate,
            channels=channels,
            audio_codec=codecs.get(sample_width, ""),
            total_frames=frames,
        )
    try:
        probe = probe_media(path)
    except CoreMediaError:
        return None
    return probe


def _local_candidates(
    query: str,
    kind: AudioKind,
    limit: int,
    local_audio_dir: Path | str | None,
) -> list[AudioCandidate]:
    if not local_audio_dir or limit <= 0:
        return []
    root = Path(local_audio_dir).expanduser()
    if not root.is_dir():
        return []
    tokens = [
        token.casefold()
        for token in re.findall(r"[A-Za-zÀ-ÿ0-9]+", query)
        if len(token) >= 2 or token.isdigit()
    ]
    matching_paths: list[Path] = []
    other_paths: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        parent_name = path.parent.name.casefold()
        if parent_name in {"music", "sfx"} and parent_name != kind:
            continue
        if kind == "sfx" and _is_speech_blocked(path.name, str(path)):
            continue
        stem_folded = path.stem.casefold()
        if any(token in stem_folded for token in tokens):
            matching_paths.append(path)
        else:
            other_paths.append(path)

    def collect(paths: Sequence[Path]) -> list[AudioCandidate]:
        collected: list[AudioCandidate] = []
        for path in paths:
            if len(collected) >= limit:
                break
            probe = _fast_probe_local_audio(path)
            if probe is None or not probe.has_audio or probe.duration_sec <= 0:
                continue
            if not _duration_acceptable(kind, probe.duration_sec):
                continue
            resolved = str(path.resolve())
            collected.append(
                AudioCandidate(
                    candidate_id=_safe_stem(f"local-{path.stem}"),
                    kind=kind,
                    provider="local",
                    title=path.stem,
                    license="local_curated",
                    license_safe=True,
                    attribution_required=False,
                    source_url=resolved,
                    download_url=resolved,
                    local_path=resolved,
                    duration_sec=probe.duration_sec,
                    sample_rate=probe.sample_rate,
                    channels=probe.channels,
                    query=query,
                )
            )
        return collected

    collected = collect(matching_paths)
    if not collected:
        collected = collect(other_paths)
    return collected[:limit]


def _convert_to_wav(
    source: Path,
    dest: Path,
    *,
    timeout: float = 180.0,
) -> None:
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout=float(timeout),
        stage="vf_audio_prepare_wav",
    )


def _first_burst_onset_sec(
    audio: np.ndarray,
    sample_rate: int,
) -> float | None:
    """First 10 ms frame ≥ noise floor (10th pct) + 12 dB, in seconds."""
    if audio.size == 0 or sample_rate <= 0:
        return None
    frame = max(1, int(round(sample_rate * 0.010)))
    usable = (audio.size // frame) * frame
    if usable <= 0:
        return None
    frames = audio[:usable].astype(np.float64).reshape(-1, frame)
    rms = np.sqrt(np.mean(frames * frames, axis=1))
    db = np.maximum(20.0 * np.log10(np.maximum(rms, 1e-9)), -80.0)
    floor_db = float(np.percentile(db, 10))
    hits = np.flatnonzero(db >= floor_db + 12.0)
    if hits.size == 0:
        return None
    return float(hits[0]) * frame / float(sample_rate)


def _trim_sfx_burst(
    source_wav: Path,
    dest_wav: Path,
    *,
    trim_sfx_max_sec: float = SFX_TRIM_MAX_SEC,
    timeout: float = 120.0,
) -> None:
    """Cut the first burst ([onset−0,05, onset+trim]) with 0,08 s fade-out."""
    audio, sample_rate = read_wav_mono_float32(source_wav)
    onset = _first_burst_onset_sec(audio, sample_rate)
    if onset is None:
        raise ValueError("sfx_pure_silence")
    start_sec = max(0.0, onset - 0.05)
    end_sec = onset + float(trim_sfx_max_sec)
    duration_sec = max(0.05, end_sec - start_sec)
    fade_start = max(0.0, duration_sec - 0.08)
    ffmpeg = find_ffmpeg()
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{start_sec:.6f}",
            "-i",
            str(source_wav),
            "-t",
            f"{duration_sec:.6f}",
            "-vn",
            "-af",
            f"afade=t=out:st={fade_start:.6f}:d=0.080000",
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(dest_wav),
        ],
        timeout=float(timeout),
        stage="vf_audio_sfx_trim",
    )


_PREPARED_AUDIO_CACHE_LOCK = threading.Lock()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _prepared_audio_cache_paths(
    source: Path,
    *,
    target_lufs: float | None,
    kind: AudioKind | None,
    trim_sfx_max_sec: float,
    shared_cache_dir: str | Path | None = None,
) -> tuple[Path, Path, str] | None:
    if is_shared_cache_disabled():
        return None
    if shared_cache_dir is not None and str(shared_cache_dir).strip():
        cache_dir = (
            Path(shared_cache_dir).expanduser() / "prepared_audio"
        )
    else:
        env_cache = (
            os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
            or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
        )
        if env_cache:
            cache_dir = Path(env_cache).expanduser() / "prepared_audio"
        else:
            cache_dir = (
                resolve_shared_media_pool("audio") / "prepared_audio"
            )
    try:
        content_hash = _sha256_file(source)
    except OSError:
        return None
    params = json.dumps(
        {
            "version": "v1",
            "normalize": target_lufs is not None,
            "target_lufs": (
                None
                if target_lufs is None
                else round(float(target_lufs), 6)
            ),
            "kind": kind or "",
            "trim_sfx_max_sec": round(float(trim_sfx_max_sec), 6),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    key = hashlib.sha256(f"{content_hash}|{params}".encode()).hexdigest()
    cached_wav = cache_dir / f"{key}.wav"
    return cached_wav, cached_wav.with_suffix(".json"), content_hash


def _probe_prepared_wav(path: Path) -> MediaProbe | None:
    try:
        if not path.is_file() or path.stat().st_size <= 44:
            return None
        with wave.open(str(path), "rb") as reader:
            channels = int(reader.getnchannels())
            sample_width = int(reader.getsampwidth())
            sample_rate = int(reader.getframerate())
            frames = int(reader.getnframes())
    except (OSError, EOFError, wave.Error):
        return None
    if (
        channels != 2
        or sample_width != 2
        or sample_rate != 48000
        or frames <= 0
    ):
        return None
    return MediaProbe(
        path=str(path.resolve()),
        duration_sec=frames / float(sample_rate),
        has_video=False,
        has_audio=True,
        sample_rate=sample_rate,
        channels=channels,
        audio_codec="pcm_s16le",
        total_frames=frames,
    )


def _prepare_audio_envelope_sidecar(
    source: Path,
    *,
    target_lufs: float | None,
    kind: AudioKind | None,
    trim_sfx_max_sec: float,
    shared_cache_dir: str | Path | None = None,
) -> dict[str, Any] | None:
    paths = _prepared_audio_cache_paths(
        source,
        target_lufs=target_lufs,
        kind=kind,
        trim_sfx_max_sec=trim_sfx_max_sec,
        shared_cache_dir=shared_cache_dir,
    )
    if paths is None:
        return None
    _cached_wav, sidecar, _content_hash = paths
    if not sidecar.is_file():
        return None
    try:
        payload = json.loads(sidecar.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def read_prepared_audio_envelope(
    source_path: Path,
    *,
    target_lufs: float | None = None,
    kind: AudioKind | None = None,
    trim_sfx_max_sec: float = SFX_TRIM_MAX_SEC,
    shared_cache_dir: str | Path | None = None,
) -> tuple[float, float] | None:
    """Read cached ``(leading_silence_sec, peak_offset_sec)`` for a source."""
    source = Path(source_path).expanduser()
    if not source.is_file():
        return None
    payload = _prepare_audio_envelope_sidecar(
        source,
        target_lufs=target_lufs,
        kind=kind,
        trim_sfx_max_sec=trim_sfx_max_sec,
        shared_cache_dir=shared_cache_dir,
    )
    if payload is None:
        return None
    raw_leading = payload.get("leading_silence_sec")
    raw_peak = payload.get("peak_offset_sec")
    if (
        isinstance(raw_leading, bool)
        or isinstance(raw_peak, bool)
        or not isinstance(raw_leading, (int, float))
        or not isinstance(raw_peak, (int, float))
    ):
        return None
    leading = float(raw_leading)
    peak = float(raw_peak)
    if (
        not math.isfinite(leading)
        or not math.isfinite(peak)
        or leading < 0.0
        or peak < 0.0
    ):
        return None
    return round(leading, 6), round(peak, 6)


def prepare_audio_wav(
    source_path: Path,
    dest_wav_path: Path,
    *,
    target_lufs: float | None = None,
    kind: AudioKind | None = None,
    trim_sfx_max_sec: float = SFX_TRIM_MAX_SEC,
    timeout_sec: float | None = None,
    shared_cache_dir: str | Path | None = None,
) -> tuple[Path, MediaProbe]:
    """Convert valid audio to atomic PCM16 48 kHz stereo WAV.

    Long SFX (15–45 s) with ``kind="sfx"`` are trimmed to the first
    RMS burst (≤ ``trim_sfx_max_sec``); pure-silence SFX are rejected.
    Prepared WAVs and SFX envelope sidecars are cached by SHA-256 of
    the source content plus conversion parameters when the shared
    cache is enabled.
    """
    source = Path(source_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError("audio_asset_missing")
    dest = Path(dest_wav_path).expanduser()
    if dest.suffix.lower() != ".wav":
        dest = dest.with_suffix(".wav")
    dest.parent.mkdir(parents=True, exist_ok=True)
    cache_paths = _prepared_audio_cache_paths(
        source,
        target_lufs=target_lufs,
        kind=kind,
        trim_sfx_max_sec=trim_sfx_max_sec,
        shared_cache_dir=shared_cache_dir,
    )
    if cache_paths is not None:
        cached_wav, _cached_sidecar, _content_hash = cache_paths
        with _PREPARED_AUDIO_CACHE_LOCK:
            cached_probe = _probe_prepared_wav(cached_wav)
            if cached_probe is not None:
                try:
                    link_or_copy_file(cached_wav, dest)
                except OSError:
                    cached_probe = None
                if cached_probe is not None:
                    return (
                        dest.resolve(),
                        cached_probe.model_copy(
                            update={"path": str(dest.resolve())}
                        ),
                    )
    if timeout_sec is None:
        try:
            source_duration = float(probe_media(source).duration_sec)
        except CoreMediaError:
            source_duration = 60.0
        timeout_sec = compute_task_timeout(
            source_duration,
            base_sec=120.0,
            per_unit_sec=1.0,
            max_sec=600.0,
        )
    temporary = dest.with_name(f"{dest.stem}.tmp.{uuid4().hex}.wav")
    try:
        if target_lufs is not None:
            intermediate = dest.with_name(f"{dest.stem}.norm.{uuid4().hex}.wav")
            try:
                normalize_loudness_2pass(
                    source,
                    intermediate,
                    target_lufs=float(target_lufs),
                    true_peak_dbtp=-1.5,
                    sample_rate=48000,
                )
                _convert_to_wav(
                    intermediate,
                    temporary,
                    timeout=float(timeout_sec),
                )
            finally:
                intermediate.unlink(missing_ok=True)
        else:
            _convert_to_wav(
                source,
                temporary,
                timeout=float(timeout_sec),
            )
        probe = probe_media(temporary)
        if not probe.has_audio or probe.duration_sec <= 0:
            raise ValueError("invalid_audio_asset")
        if kind == "sfx" and 15.0 < probe.duration_sec <= MAX_SFX_DURATION_SEC:
            trimmed = dest.with_name(f"{dest.stem}.trim.{uuid4().hex}.wav")
            try:
                _trim_sfx_burst(
                    temporary,
                    trimmed,
                    trim_sfx_max_sec=float(trim_sfx_max_sec),
                    timeout=float(timeout_sec),
                )
                trimmed.replace(temporary)
            finally:
                trimmed.unlink(missing_ok=True)
        temporary.replace(dest)
        final_probe = probe_media(dest)
        if cache_paths is not None:
            cached_wav, cached_sidecar, source_content_hash = cache_paths
            leading_silence = 0.0
            peak_offset = 0.0
            if kind == "sfx":
                leading_silence, peak_offset = analyze_sfx_envelope(dest)
            with _PREPARED_AUDIO_CACHE_LOCK:
                cached_wav.parent.mkdir(parents=True, exist_ok=True)
                tmp_cache = cached_wav.with_name(
                    f".{cached_wav.name}.{uuid4().hex}.tmp"
                )
                try:
                    link_or_copy_file(dest, tmp_cache)
                    os.replace(tmp_cache, cached_wav)
                finally:
                    tmp_cache.unlink(missing_ok=True)
                write_json_atomic(
                    cached_sidecar,
                    {
                        "schema_version": 1,
                        "source_sha256": source_content_hash,
                        "target_lufs": (
                            None
                            if target_lufs is None
                            else round(float(target_lufs), 6)
                        ),
                        "kind": kind or "",
                        "trim_sfx_max_sec": round(
                            float(trim_sfx_max_sec),
                            6,
                        ),
                        "leading_silence_sec": round(
                            float(leading_silence),
                            6,
                        ),
                        "peak_offset_sec": round(float(peak_offset), 6),
                        "duration_sec": round(
                            float(final_probe.duration_sec),
                            6,
                        ),
                        "sample_rate": final_probe.sample_rate,
                        "channels": final_probe.channels,
                    },
                )
        return dest.resolve(), final_probe
    except CoreMediaError as exc:
        raise ValueError("invalid_audio_asset") from exc
    finally:
        temporary.unlink(missing_ok=True)


def _audio_suffix(url: str) -> str:
    suffix = Path(url.split("?", 1)[0]).suffix.lower()
    return suffix if suffix in AUDIO_EXTENSIONS else ".mp3"


def _shared_downloads_dir(
    output_dir: Path,
    shared_cache_dir: str | Path | None,
) -> Path | None:
    """Shared downloads dir when a shared cache is active."""
    if shared_cache_dir is None and not (
        os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
    ):
        if is_shared_cache_disabled():
            return None
        return resolve_shared_media_pool("audio")
    if shared_cache_dir is not None and str(shared_cache_dir).strip():
        root = Path(shared_cache_dir).expanduser()
    else:
        shared_env = (
            os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
            or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
        )
        root = (
            Path(shared_env).expanduser()
            if shared_env
            else resolve_shared_cache_dir(output_dir, shared_cache_dir)
        )
    return root / "downloads"


def _cached_download(
    downloads_dir: Path | None,
    safe_id: str,
) -> Path | None:
    """First non-empty cached download for ``safe_id``, if any."""
    if downloads_dir is None or not downloads_dir.is_dir():
        return None
    for candidate in sorted(downloads_dir.glob(f"{safe_id}.*")):
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        except OSError:
            continue
    return None


def _store_in_download_cache(
    downloads_dir: Path | None,
    safe_id: str,
    prepared_wav: Path,
) -> None:
    if downloads_dir is None:
        return
    downloads_dir.mkdir(parents=True, exist_ok=True)
    dest = downloads_dir / f"{safe_id}.wav"
    temporary = downloads_dir / f".{safe_id}.{uuid4().hex}.tmp"
    try:
        shutil.copyfile(prepared_wav, temporary)
        os.replace(temporary, dest)
    finally:
        temporary.unlink(missing_ok=True)


def _validate_download_url(url: str) -> str:
    if (
        not isinstance(url, str)
        or not url.startswith(("http://", "https://"))
        or any(
            character.isspace()
            or ord(character) < 32
            or ord(character) == 127
            for character in url
        )
    ):
        raise ValueError("invalid_download_url")
    return url


def _download_limit_bytes(kind: AudioKind) -> int:
    if kind == "music":
        return MAX_MUSIC_DOWNLOAD_BYTES
    return MAX_SFX_DOWNLOAD_BYTES


def _invalid_audio_content_type(value: object) -> bool:
    content_type = str(value or "").strip().casefold()
    return (
        content_type.startswith("text/")
        or content_type.startswith("application/json")
    )


def _write_response_limited(
    response: httpx.Response,
    destination: Path,
    *,
    byte_limit: int,
) -> None:
    if _invalid_audio_content_type(response.headers.get("content-type")):
        raise ValueError("invalid_audio_content_type")
    declared = response.headers.get("content-length")
    if declared:
        try:
            declared_bytes = int(declared.strip())
        except ValueError:
            declared_bytes = 0
        if declared_bytes > byte_limit:
            raise ValueError("download_too_large")
    total = 0
    with destination.open("wb") as handle:
        for chunk in response.iter_bytes(chunk_size=_DOWNLOAD_CHUNK_BYTES):
            if not chunk:
                continue
            total += len(chunk)
            if total > byte_limit:
                raise ValueError("download_too_large")
            handle.write(chunk)


def _stream_get_to_file(
    client: httpx.Client,
    url: str,
    destination: Path,
    *,
    byte_limit: int,
    timeout: float,
    fail_fast_429_timeout: bool,
) -> None:
    delays = list(RETRY_DELAYS)
    while True:
        retry = False
        try:
            with client.stream(
                "GET",
                url,
                timeout=_http_timeout(timeout),
            ) as response:
                if response.status_code == 429 and fail_fast_429_timeout:
                    response.raise_for_status()
                if response.status_code in RETRY_STATUS_CODES and delays:
                    retry = True
                else:
                    response.raise_for_status()
                    _write_response_limited(
                        response,
                        destination,
                        byte_limit=byte_limit,
                    )
                    return
            if retry:
                _sleep_retry_delay(delays)
                continue
        except httpx.TimeoutException:
            if fail_fast_429_timeout or not delays:
                raise
            _sleep_retry_delay(delays)
            continue


def _download_prepared(
    candidate: AudioCandidate,
    output_dir: Path,
    client: httpx.Client,
    *,
    downloads_dir: Path | None = None,
) -> AudioCandidate:
    download_url = _validate_download_url(candidate.download_url)
    pool_dir = Path(output_dir) / "audio_pool"
    pool_dir.mkdir(parents=True, exist_ok=True)
    stem = _safe_stem(candidate.candidate_id)
    dest = pool_dir / f"{stem}.wav"
    same_file = False
    cached = _cached_download(downloads_dir, stem)
    if cached is not None:
        try:
            same_file = cached.resolve() == dest.resolve()
        except OSError:
            same_file = False
        restored = False
        if same_file:
            restored = True
        else:
            copy_temp = pool_dir / f".{stem}.copy.{uuid4().hex}.wav"
            try:
                shutil.copyfile(cached, copy_temp)
                os.replace(copy_temp, dest)
                restored = True
            except OSError:
                restored = False
            finally:
                copy_temp.unlink(missing_ok=True)
        if restored:
            try:
                probe = probe_media(dest)
            except (OSError, CoreMediaError):
                if not same_file:
                    dest.unlink(missing_ok=True)
            else:
                invalid_duration = (
                    candidate.kind == "sfx"
                    and probe.duration_sec > MAX_SFX_DURATION_SEC
                ) or (
                    candidate.kind == "music"
                    and probe.duration_sec < MIN_MUSIC_DURATION_SEC
                )
                if invalid_duration:
                    if not same_file:
                        dest.unlink(missing_ok=True)
                else:
                    return candidate.model_copy(
                        update={
                            "local_path": str(dest.resolve()),
                            "duration_sec": probe.duration_sec,
                            "sample_rate": probe.sample_rate,
                            "channels": probe.channels,
                        }
                    )
    raw_temp = pool_dir / (
        f".{stem}.tmp.{uuid4().hex}{_audio_suffix(download_url)}"
    )
    download_timeout = min(
        HTTP_TIMEOUT_SEC,
        compute_task_timeout(
            1,
            base_sec=30.0,
            per_unit_sec=30.0,
            max_sec=120.0,
        ),
    )
    try:
        _stream_get_to_file(
            client,
            download_url,
            raw_temp,
            byte_limit=_download_limit_bytes(candidate.kind),
            timeout=download_timeout,
            fail_fast_429_timeout=(
                candidate.provider in _KEYLESS_PROVIDERS
            ),
        )
        _prepared, probe = prepare_audio_wav(
            raw_temp,
            dest,
            kind=candidate.kind,
        )
        if candidate.kind == "music" and probe.duration_sec < MIN_MUSIC_DURATION_SEC:
            raise ValueError("asset_below_min_duration")
        if candidate.kind == "sfx" and probe.duration_sec > MAX_SFX_DURATION_SEC:
            raise ValueError("asset_above_max_duration")
        validated = candidate.model_copy(
            update={
                "local_path": str(dest.resolve()),
                "duration_sec": probe.duration_sec,
                "sample_rate": probe.sample_rate,
                "channels": probe.channels,
            }
        )
        _store_in_download_cache(downloads_dir, stem, dest)
        return validated
    except Exception:
        if not same_file:
            dest.unlink(missing_ok=True)
        raise
    finally:
        raw_temp.unlink(missing_ok=True)


_COVERR_MUSIC_UNAVAILABLE = False
_COVERR_LOCK = threading.Lock()


def _set_coverr_music_unavailable() -> None:
    global _COVERR_MUSIC_UNAVAILABLE
    with _COVERR_LOCK:
        _COVERR_MUSIC_UNAVAILABLE = True


def _coverr_music_candidates(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    allow_attribution: bool,
    allow_vocals: bool = False,
) -> list[AudioCandidate]:
    key = os.environ.get("COVERR_API_KEY", "")
    if not key:
        return []
    limit = _capped_search_limit(limit)
    payload = _get_json(
        client,
        "https://coverr.co/api/music",
        params={"query": query, "page_size": max(1, limit)},
        headers={"Authorization": f"Bearer {key}"},
    )
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        items = (
            payload.get("music")
            or payload.get("tracks")
            or payload.get("results")
            or payload.get("hits")
            or []
        )
    else:
        items = []
    candidates: list[AudioCandidate] = []
    for item in list(items)[:limit]:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("name") or query)
        tags = item.get("tags") or []
        tag_text = " ".join(str(tag) for tag in tags) if isinstance(tags, list) else str(tags)
        description = str(item.get("description") or "")
        if not allow_vocals and _is_vocal_title(f"{title} {tag_text} {description}"):
            continue
        download_url = ""
        for field in (
            "download_url",
            "audio_url",
            "mp3_url",
            "file_url",
            "url",
        ):
            value = item.get(field)
            if isinstance(value, str) and value.startswith(("http://", "https://")):
                download_url = value
                break
        if not download_url:
            continue
        creator_raw = (
            item.get("creator") or item.get("author") or (item.get("user") or {}).get("name")
            if isinstance(item.get("user"), dict)
            else item.get("creator") or item.get("author")
        )
        raw_license = item.get("license") or "CC0"
        candidate = _online_candidate(
            candidate_id=f"coverr-{item.get('id')}",
            kind="music",
            provider="coverr",
            title=title,
            raw_license=raw_license,
            source_url=str(item.get("page_url") or item.get("url") or ""),
            download_url=download_url,
            duration_sec=_parse_ia_duration(item.get("duration")),
            sample_rate=0,
            channels=0,
            query=query,
            allow_attribution=allow_attribution,
            creator=_clean_creator(creator_raw or "Coverr"),
            license_version=_license_version_from_text(raw_license),
        )
        if candidate is None:
            continue
        candidates.append(
            candidate.model_copy(
                update={
                    "license": "Coverr",
                    "attribution_required": True,
                }
            )
        )
    return candidates


def _search_coverr_music(
    client: httpx.Client,
    query: str,
    limit: int,
    *,
    allow_attribution: bool,
    allow_vocals: bool = False,
) -> list[AudioCandidate]:
    try:
        return _coverr_music_candidates(
            client,
            query,
            limit,
            allow_attribution=allow_attribution,
            allow_vocals=allow_vocals,
        )
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        if status in {404, 410}:
            _set_coverr_music_unavailable()
        raise


def _provider_order(
    kind: AudioKind,
    providers: Sequence[str] | None,
    *,
    prefer_local: bool,
) -> list[str]:
    if kind == "sfx":
        default = [
            "local",
            "freesound",
            "openverse",
            "wikimedia",
            "archive",
        ]
        if not prefer_local:
            default = [
                "freesound",
                "openverse",
                "wikimedia",
                "archive",
                "local",
            ]
    else:
        default = [
            "freesound",
            "jamendo",
            "coverr",
            "openverse",
            "wikimedia",
            "archive",
            "local",
        ]
        if prefer_local:
            default = ["local", *default]
    if providers is None:
        return default
    ordered: list[str] = []
    for name in providers:
        if name in default and name not in ordered:
            ordered.append(name)
    return ordered


_CATALOG_LOCK = threading.Lock()


def _persist_audio_catalog(
    output_dir: Path,
    candidates: Sequence[AudioCandidate],
) -> None:
    with _CATALOG_LOCK:
        catalog_path = Path(output_dir) / "audio_catalog.json"
        catalog: dict[str, Any] = {}
        if catalog_path.is_file():
            try:
                existing = json.loads(catalog_path.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                existing = None
            if isinstance(existing, dict):
                catalog = existing
        for candidate in candidates:
            catalog[candidate.candidate_id] = {
                "candidate_id": candidate.candidate_id,
                "local_path": candidate.local_path,
                "kind": candidate.kind,
                "provider": candidate.provider,
                "title": candidate.title,
                "creator": candidate.creator,
                "license": candidate.license,
                "license_version": candidate.license_version,
                "license_safe": candidate.license_safe,
                "attribution_required": candidate.attribution_required,
                "source_url": candidate.source_url,
                "download_url": candidate.download_url,
                "duration_sec": candidate.duration_sec,
                "needs_peak_trim": bool(
                    candidate.kind == "sfx"
                    and candidate.duration_sec > SFX_MAX_SOURCE_DURATION_SEC
                ),
                "sample_rate": candidate.sample_rate,
                "channels": candidate.channels,
                "asset_id": candidate.asset_id,
                "peak_frame_ms": candidate.peak_frame_ms,
                "gain_jitter_db": candidate.gain_jitter_db,
                "tags": list(candidate.tags),
                "cooldown_relaxed": candidate.cooldown_relaxed,
                "score": candidate.score,
            }
        if not catalog:
            return
        catalog_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = catalog_path.with_name(f".{catalog_path.name}.tmp.{uuid4().hex}")
        try:
            temporary.write_text(
                json.dumps(catalog, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary.replace(catalog_path)
        finally:
            temporary.unlink(missing_ok=True)


def _norm(value: str) -> str:
    return value.casefold()


_AUDIO_POOL_DELETION_EXTENSIONS = frozenset({".wav", ".mp3", ".ogg", ".flac", ".m4a", ".opus"})


def cleanup_unused_audio_pool(output_dir: Path) -> dict[str, Any]:
    """Delete unreferenced audio files from ``audio_pool/``.

    Fails closed when ``manifests/audio.json`` is missing. Only audio
    extensions are ever considered for deletion; JSON/HTML/TXT
    metadata (``progress*.json``, catalogs, reports) is never touched.
    """
    output = Path(output_dir)
    manifest_path = next(
        (
            candidate
            for candidate in (
                output / "_dados" / "manifests" / "audio.json",
                output / "manifests" / "audio.json",
            )
            if candidate.is_file()
        ),
        output / "manifests" / "audio.json",
    )
    if not manifest_path.is_file():
        raise FileNotFoundError("audio_manifest_missing")
    payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    referenced_paths: set[str] = set()
    referenced_names: set[str] = set()

    def _add_reference(raw: object) -> None:
        if not isinstance(raw, str) or not raw:
            return
        resolved = Path(raw).expanduser()
        if not resolved.is_absolute():
            resolved = output / resolved
        referenced_paths.add(_norm(str(resolved.resolve())))
        referenced_names.add(_norm(Path(raw).name))

    assets = payload.get("assets") if isinstance(payload, dict) else None
    if isinstance(assets, list):
        for asset in assets:
            if isinstance(asset, dict):
                _add_reference(asset.get("path"))
    _shared_paths, _shared_names = collect_referenced_media_paths(output)
    referenced_paths |= {_norm(p) for p in _shared_paths}
    referenced_names |= {_norm(n) for n in _shared_names}
    meta = payload.get("meta") if isinstance(payload, dict) else None
    if isinstance(meta, dict):
        _add_reference(meta.get("dialogue_wav_path"))
    pool_dir = output / "audio_pool"
    removed: list[str] = []
    _pool_dirs = [pool_dir, output / "_dados" / "assets" / "audio"]
    for _pool in _pool_dirs:
        if not _pool.is_dir():
            continue
        for candidate in sorted(_pool.iterdir()):
            if not candidate.is_file():
                continue
            if candidate.suffix.casefold() not in _AUDIO_POOL_DELETION_EXTENSIONS:
                continue
            if candidate.name == "audio_catalog.json":
                continue
            if _norm(str(candidate.resolve())) in referenced_paths:
                continue
            if _norm(candidate.name) in referenced_names:
                continue
            candidate.unlink()
            removed.append(candidate.name)
    return {
        "ok": True,
        "pool_dir": str(pool_dir.resolve()),
        "removed": removed,
        "removed_count": len(removed),
        "retention_reason": ("pool_originals_removed_processed_assets_kept"),
    }


def _vault_audio_candidate_from_item(
    item: dict[str, Any],
    *,
    kind: AudioKind,
    query: str,
) -> AudioCandidate | None:
    raw_id = item.get("asset_id")
    try:
        asset_id = int(raw_id) if raw_id is not None else 0
    except (TypeError, ValueError):
        asset_id = 0
    local_raw = str(item.get("file_path") or item.get("local_path") or "").strip()
    if not local_raw:
        return None
    local = Path(local_raw).expanduser()
    duration = max(0.0, float(item.get("duration_ms") or 0) / 1000.0)
    sample_rate = 0
    channels = 0
    if local.is_file():
        try:
            probe = probe_media(local)
        except CoreMediaError:
            return None
        if not probe.has_audio:
            return None
        duration = float(probe.duration_sec or duration)
        sample_rate = int(probe.sample_rate or 0)
        channels = int(probe.channels or 0)
    media_type = str(item.get("media_type") or kind).lower()
    resolved_kind: AudioKind = "music" if media_type == "music" else "sfx"
    if resolved_kind != kind:
        return None
    license_value = str(item.get("license") or "local_curated")
    upper_license = license_value.upper()
    license_safe = not (
        "/NC/" in upper_license
        or "/ND/" in upper_license
        or "BY-NC" in upper_license
        or "BY-ND" in upper_license
    )
    attribution_required = "CC-BY" in upper_license or "BY-SA" in upper_license
    score = item.get("score")
    try:
        score_value = 1.0 if score is None else float(score)
    except (TypeError, ValueError):
        score_value = 1.0
    score_value = max(0.0, min(1.0, score_value))
    jitter = item.get("gain_jitter_db")
    try:
        jitter_value = 0.0 if jitter is None else max(-2.0, min(2.0, float(jitter)))
    except (TypeError, ValueError):
        jitter_value = 0.0
    tags = item.get("tags")
    title = str(item.get("title") or local.stem)
    candidate_id = f"vault-{asset_id}" if asset_id > 0 else _safe_stem(f"vault-{local.stem}")
    try:
        peak_frame_ms = max(0, int(item.get("peak_frame_ms") or 0))
    except (TypeError, ValueError):
        peak_frame_ms = 0
    return AudioCandidate(
        candidate_id=candidate_id,
        kind=resolved_kind,
        provider="vf_vault",
        title=title,
        creator=str(item.get("creator") or ""),
        license=license_value,
        license_version=str(item.get("license_version") or ""),
        license_safe=license_safe,
        attribution_required=attribution_required,
        source_url=_clean_source_url(item.get("source_url") or local_raw),
        download_url=local_raw,
        local_path=local_raw,
        duration_sec=max(0.0, duration),
        sample_rate=sample_rate,
        channels=channels,
        query=query,
        asset_id=asset_id,
        peak_frame_ms=peak_frame_ms,
        gain_jitter_db=jitter_value,
        tags=[str(tag) for tag in tags] if isinstance(tags, list) else [],
        cooldown_relaxed=bool(item.get("cooldown_relaxed", False)),
        score=score_value,
    )


def _vault_search_audio_candidates(
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    min_score: float = 0.22,
    required_tags: Sequence[str] = (),
    prefer_tags: Sequence[str] = (),
    asset_ids: Sequence[int | str] | int | str | None = None,
    exclude_ids: Sequence[int | str] | int | str | None = None,
    recent_used_ids: Sequence[int | str] | int | str | None = None,
    cooldown_window: int = vault_adapter.DEFAULT_COOLDOWN_WINDOW,
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    vault_adapter_instance: object | None = None,
) -> list[AudioCandidate]:
    query_kwargs = {
        "required_tags": required_tags,
        "prefer_tags": prefer_tags,
        "asset_ids": asset_ids,
        "orientation": "any",
        "min_score": float(min_score),
        "limit": int(limit),
        "exclude_ids": exclude_ids,
        "recent_used_ids": recent_used_ids,
        "cooldown_window": int(cooldown_window),
        "strict_enum": True,
    }
    if vault_adapter_instance is not None:
        payload = vault_adapter_instance.query(kind, query, **query_kwargs)
    else:
        payload = vault_adapter.query_vault(
            kind,
            query,
            **query_kwargs,
            data_dir=vault_data_dir,
            runner=vault_runner,  # type: ignore[arg-type]
        )
    items = payload.get("results") or payload.get("items") or []
    if not isinstance(items, list):
        return []
    candidates: list[AudioCandidate] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        candidate = _vault_audio_candidate_from_item(
            item,
            kind=kind,
            query=query,
        )
        if candidate is None or candidate.candidate_id in seen:
            continue
        seen.add(candidate.candidate_id)
        candidates.append(candidate)
    return candidates[: max(0, int(limit))]


def _canonical_vault_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple, set)):
        normalized = [_canonical_vault_value(item) for item in value]
        normalized.sort(
            key=lambda item: json.dumps(
                item,
                sort_keys=True,
                ensure_ascii=False,
                default=str,
            )
        )
        return normalized
    return str(value)


def _vault_query_key(
    media_type: str,
    query: str,
    kwargs: Mapping[str, Any],
) -> str:
    return json.dumps(
        {
            "media_type": str(media_type),
            "query": str(query),
            "kwargs": {
                str(key): _canonical_vault_value(value)
                for key, value in kwargs.items()
            },
        },
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":"),
        default=str,
    )


def _vault_id_values(value: Any) -> list[int | str]:
    if value is None:
        return []
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return [value]
    if isinstance(value, Sequence):
        return [
            item
            for item in value
            if isinstance(item, (str, int)) and not isinstance(item, bool)
        ]
    return []


def _vault_batch_request(
    media_type: str,
    query: str,
    kwargs: Mapping[str, Any],
) -> dict[str, Any]:
    request: dict[str, Any] = {
        "media_type": str(media_type),
        "query": str(query),
        "required_tags": [
            str(tag) for tag in (kwargs.get("required_tags") or ())
        ],
        "prefer_tags": [
            str(tag) for tag in (kwargs.get("prefer_tags") or ())
        ],
        "asset_ids": _vault_id_values(kwargs.get("asset_ids")),
        "orientation": str(kwargs.get("orientation") or "any"),
        "min_score": float(kwargs.get("min_score", 0.0)),
        "limit": int(kwargs.get("limit", 10)),
        "exclude_ids": _vault_id_values(kwargs.get("exclude_ids")),
        "cooldown_window": int(
            kwargs.get("cooldown_window", vault_adapter.DEFAULT_COOLDOWN_WINDOW)
        ),
        "strict_enum": bool(kwargs.get("strict_enum", True)),
    }
    recent = kwargs.get("recent_used_ids")
    if recent is not None:
        request["recent_used_ids"] = _vault_id_values(recent)
    return request


class _PrefetchedVaultAdapter:
    """Serve batch-prefetched vault payloads and delegate everything else."""

    def __init__(
        self,
        base: Any,
        payloads: dict[str, dict[str, Any]],
    ) -> None:
        self._base = base
        self._payloads = payloads

    def query(
        self,
        media_type: str,
        query: str = "",
        **kwargs: Any,
    ) -> dict[str, Any]:
        key = _vault_query_key(media_type, query, kwargs)
        cached = self._payloads.get(key)
        if cached is None:
            return self._base.query(media_type, query, **kwargs)
        if not cached.get("ok", False):
            raise vault_adapter.VaultAdapterError(
                str(cached.get("error_code") or "vault_query_failed"),
                str(cached.get("error") or cached.get("message") or ""),
            )
        return cached

    def query_batch(
        self,
        queries: Sequence[Mapping[str, Any]],
    ) -> list[dict[str, Any]]:
        return self._base.query_batch(queries)

    def catalog_payload(self, *, force_refresh: bool = False) -> dict[str, Any]:
        return self._base.catalog_payload(force_refresh=force_refresh)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._base, name)


def _prefetch_audio_vault_adapter(
    parsed: Sequence[dict[str, Any]],
    *,
    shared_adapter: Any,
    source_mode: str,
    min_score: float,
    required_tags: Sequence[str],
    prefer_tags: Sequence[str],
    asset_ids: Sequence[int | str] | int | str | None,
    exclude_ids: Sequence[int | str] | int | str | None,
    recent_used_ids: Sequence[int | str] | int | str | None,
    cooldown_window: int,
    vault_required_tags: Sequence[str],
    vault_prefer_tags: Sequence[str],
    vault_asset_ids: Sequence[int | str] | int | str | None,
    vault_recent_used_ids: Sequence[int | str] | int | str | None,
) -> Any:
    if source_mode not in {"vault_only", "vault_first"} or len(parsed) < 2:
        return shared_adapter
    combined_required = (*required_tags, *vault_required_tags)
    combined_prefer = (*prefer_tags, *vault_prefer_tags)
    effective_asset_ids = (
        asset_ids if asset_ids is not None else vault_asset_ids
    )
    effective_recent = (
        recent_used_ids
        if recent_used_ids is not None
        else vault_recent_used_ids
    )
    requested_ids = _requested_audio_asset_ids(asset_ids, vault_asset_ids)
    requests_by_key: dict[str, dict[str, Any]] = {}
    for item in parsed:
        raw_query = str(item["query"]).strip()
        if not raw_query and not requested_ids:
            continue
        query = raw_query or "audio"
        kind = str(item["kind"])
        if kind not in {"music", "sfx"}:
            continue
        limit = int(item["limit"])
        if requested_ids:
            kwargs: dict[str, Any] = {
                "required_tags": (),
                "prefer_tags": (),
                "asset_ids": requested_ids,
                "orientation": "any",
                "min_score": 0.0,
                "limit": max(max(1, limit), len(requested_ids)),
                "exclude_ids": exclude_ids,
                "recent_used_ids": effective_recent,
                "cooldown_window": int(cooldown_window),
                "strict_enum": True,
            }
        else:
            kwargs = {
                "required_tags": combined_required,
                "prefer_tags": combined_prefer,
                "asset_ids": effective_asset_ids,
                "orientation": "any",
                "min_score": float(min_score),
                "limit": limit,
                "exclude_ids": exclude_ids,
                "recent_used_ids": effective_recent,
                "cooldown_window": int(cooldown_window),
                "strict_enum": True,
            }
        key = _vault_query_key(kind, query, kwargs)
        if key in requests_by_key:
            continue
        requests_by_key[key] = _vault_batch_request(kind, query, kwargs)
    if not requests_by_key:
        return shared_adapter
    ordered_keys = list(requests_by_key)
    responses = shared_adapter.query_batch(
        [requests_by_key[key] for key in ordered_keys]
    )
    payloads = {
        key: response
        for key, response in zip(ordered_keys, responses, strict=False)
    }
    if not payloads:
        return shared_adapter
    return _PrefetchedVaultAdapter(shared_adapter, payloads)


def _vault_has_media(
    kind: AudioKind,
    *,
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    vault_adapter_instance: object | None = None,
) -> bool:
    try:
        if vault_adapter_instance is not None:
            payload = vault_adapter_instance.catalog_payload()
        else:
            payload = vault_adapter.catalog_enum_payload(
                data_dir=vault_data_dir,
                runner=vault_runner,  # type: ignore[arg-type]
            )
    except vault_adapter.VaultAdapterError:
        return False
    audio_ids = payload.get("audio_ids")
    if not isinstance(audio_ids, dict):
        return False
    entries = audio_ids.get(kind)
    return bool(isinstance(entries, list) and entries)


def _approved_audio_candidates(
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    approved_dir: str | Path | None,
    search_from: Path,
) -> list[AudioCandidate]:
    """Ranked candidates from the approved-media folder."""
    files = list_approved_media(
        kind,
        explicit_dir=approved_dir,
        search_from=search_from,
    )
    tokens = [
        token.casefold()
        for token in re.findall(r"[A-Za-zÀ-ÿ0-9]+", query)
        if len(token) >= 2 or token.isdigit()
    ]

    def _score(path: Path) -> int:
        haystack = f"{path.parent.name} {path.stem}".casefold()
        return sum(1 for token in tokens if token in haystack)

    ranked = sorted(files, key=lambda p: (-_score(p), str(p)))
    candidates: list[AudioCandidate] = []
    for path in ranked:
        if len(candidates) >= limit:
            break
        try:
            probe = probe_media(path)
        except CoreMediaError:
            continue
        if not probe.has_audio or probe.duration_sec <= 0:
            continue
        if kind == "sfx" and _is_speech_blocked(path.name, str(path)):
            continue
        suffix_hash = hashlib.sha1(str(path.resolve()).encode("utf-8")).hexdigest()[:6]
        candidates.append(
            AudioCandidate(
                candidate_id=_safe_stem(f"approved-{path.stem}-{suffix_hash}"),
                kind=kind,
                provider="approved",
                title=path.stem,
                creator="Unknown",
                license="local_curated",
                license_safe=True,
                attribution_required=False,
                source_url=str(path.resolve()),
                download_url=str(path.resolve()),
                local_path=str(path.resolve()),
                duration_sec=probe.duration_sec,
                sample_rate=probe.sample_rate,
                channels=probe.channels,
                query=query,
            )
        )
    return candidates


def _requested_audio_asset_ids(
    asset_ids: Sequence[int | str] | int | str | None,
    vault_asset_ids: Sequence[int | str] | int | str | None,
) -> list[int]:
    raw = asset_ids if asset_ids is not None else vault_asset_ids
    if raw is None:
        return []
    values: Sequence[object]
    if isinstance(raw, (int, str)) and not isinstance(raw, bool):
        values = [raw]
    else:
        values = list(raw)
    ids: list[int] = []
    for value in values:
        if isinstance(value, bool):
            continue
        if isinstance(value, int):
            candidate = value
        else:
            text = str(value).strip()
            if text.startswith("vault-"):
                text = text[len("vault-") :]
            match = re.match(r"^\s*(\d+)", text)
            if match is None:
                continue
            candidate = int(match.group(1))
        if candidate > 0 and candidate not in ids:
            ids.append(candidate)
    return ids


def _audio_min_duration(kind: AudioKind, min_duration_sec: float | None) -> float:
    if min_duration_sec is not None:
        return float(min_duration_sec)
    return 60.0 if kind == "music" else 0.0


def _audio_provider_order(
    kind: AudioKind,
    providers: Sequence[str] | None,
    *,
    prefer_local: bool,
) -> list[str]:
    order = _provider_order(kind, providers, prefer_local=prefer_local)
    if (
        kind == "music"
        and providers is not None
        and any(name in order for name in ("freesound", "jamendo", "coverr"))
    ):
        for keyless in ("wikimedia", "archive"):
            if keyless not in order:
                order.append(keyless)
    return order


def _audio_search_cache(
    output: Path,
    shared_cache_dir: str | Path | None,
    *,
    use_cache: bool,
) -> SearchCache | None:
    if not use_cache:
        return None
    if shared_cache_dir is not None and str(shared_cache_dir).strip():
        cache_root = Path(shared_cache_dir).expanduser()
    else:
        shared_env = (
            os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
            or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
        )
        cache_root = (
            Path(shared_env).expanduser()
            if shared_env
            else resolve_shared_cache_dir(output, shared_cache_dir)
        )
    return SearchCache(
        cache_root,
        ttl_sec=86400.0,
    )


def _audio_search_cache_key(
    *,
    kind: AudioKind,
    providers: Sequence[str] | None,
    allow_attribution: bool,
    allow_vocals: bool,
    prefer_local: bool,
    limit: int,
    local_audio_dir: Path | str | None,
    resolved_min_duration: float,
    sfx_max_duration: float,
    effective_source_mode: str,
    query: str,
) -> str:
    return "|".join(
        [
            kind,
            ",".join(providers or []),
            f"attr={allow_attribution}",
            f"vocals={allow_vocals}",
            f"prefer={prefer_local}",
            f"limit={limit}",
            f"local={local_audio_dir}",
            f"mindur={resolved_min_duration}",
            f"maxdur={sfx_max_duration if kind == 'sfx' else ''}",
            f"mode={effective_source_mode}",
            query,
        ]
    )


def _search_direct_vault_ids(
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    requested_asset_ids: Sequence[int],
    exclude_ids: Sequence[int | str] | int | str | None,
    recent_used_ids: Sequence[int | str] | int | str | None,
    cooldown_window: int,
    vault_data_dir: str | Path | None,
    vault_runner: object | None,
    vault_adapter_instance: object | None,
    source_mode: VaultSourceMode,
    output: Path,
    persist_catalog: bool,
) -> tuple[list[AudioCandidate], list[str]]:
    direct_warnings: list[str] = []
    vault_error_code = ""
    try:
        direct_candidates = _vault_search_audio_candidates(
            query,
            kind,
            max(max(1, int(limit)), len(requested_asset_ids)),
            min_score=0.0,
            required_tags=(),
            prefer_tags=(),
            asset_ids=requested_asset_ids,
            exclude_ids=exclude_ids,
            recent_used_ids=recent_used_ids,
            cooldown_window=cooldown_window,
            vault_data_dir=vault_data_dir,
            vault_runner=vault_runner,
            vault_adapter_instance=vault_adapter_instance,
        )
    except vault_adapter.VaultAdapterError as exc:
        if exc.code in {"invalid_enum_tag", "vault_invalid_request"}:
            raise ValueError(str(exc)) from exc
        direct_candidates = []
        vault_error_code = str(exc.code or "vault_unavailable")
    direct_candidates = [
        candidate
        for candidate in direct_candidates
        if candidate.local_path
        and Path(candidate.local_path).expanduser().is_file()
    ]
    found_ids = {
        int(candidate.asset_id)
        for candidate in direct_candidates
        if int(candidate.asset_id) > 0
    }
    missing_ids = [
        asset_id for asset_id in requested_asset_ids if asset_id not in found_ids
    ]
    for asset_id in missing_ids:
        warning = f"vault_asset_id_not_found:{asset_id}"
        if warning not in direct_warnings:
            direct_warnings.append(warning)
    if missing_ids and source_mode == "vault_only":
        raise ValueError(f"vault_asset_id_not_found:{missing_ids[0]}")
    if vault_error_code:
        direct_warnings.append(
            "vault_unavailable: " f"{_sanitize_error_text(vault_error_code)}"
        )
    requested_set = set(requested_asset_ids)
    direct_results = [
        candidate
        for candidate in direct_candidates
        if int(candidate.asset_id) in requested_set
    ][: max(1, int(limit))]
    if direct_results and persist_catalog:
        _persist_audio_catalog(output, direct_results)
    return direct_results, direct_warnings


def _search_vault_candidates_or_fail(
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    min_score: float,
    required_tags: Sequence[str],
    prefer_tags: Sequence[str],
    asset_ids: Sequence[int | str] | int | str | None,
    exclude_ids: Sequence[int | str] | int | str | None,
    recent_used_ids: Sequence[int | str] | int | str | None,
    cooldown_window: int,
    vault_data_dir: str | Path | None,
    vault_runner: object | None,
    vault_adapter_instance: object | None,
    source_mode: VaultSourceMode,
    allow_external_fallback: bool,
    output: Path,
    persist_catalog: bool,
    warnings: list[str],
) -> tuple[list[AudioCandidate], list[str]] | None:
    try:
        vault_candidates = _vault_search_audio_candidates(
            query,
            kind,
            limit,
            min_score=float(min_score),
            required_tags=required_tags,
            prefer_tags=prefer_tags,
            asset_ids=asset_ids,
            exclude_ids=exclude_ids,
            recent_used_ids=recent_used_ids,
            cooldown_window=cooldown_window,
            vault_data_dir=vault_data_dir,
            vault_runner=vault_runner,
            vault_adapter_instance=vault_adapter_instance,
        )
    except vault_adapter.VaultAdapterError as exc:
        if exc.code in {"invalid_enum_tag", "vault_invalid_request"}:
            raise ValueError(str(exc)) from exc
        if source_mode == "vault_only":
            raise ValueError(f"vault_empty_no_fallback: {exc}") from exc
        vault_candidates = []
        warnings.append(
            "vault_unavailable: " f"{_sanitize_error_text(str(exc.code))}"
        )
    best_score = max(
        (candidate.score for candidate in vault_candidates),
        default=0.0,
    )
    if vault_candidates and best_score >= float(min_score):
        results = vault_candidates[:limit]
        if persist_catalog:
            _persist_audio_catalog(output, results)
        return results, warnings
    if source_mode == "vault_only":
        if not _vault_has_media(
            kind,
            vault_data_dir=vault_data_dir,
            vault_runner=vault_runner,
            vault_adapter_instance=vault_adapter_instance,
        ):
            raise ValueError(
                "vault_empty_no_fallback: vf-vault sem áudio curado "
                f"({kind}); rode vf-vault ingest-json/ingest para popular "
                "o Vault ou use source_mode='online_only' explicitamente"
            )
        warnings.append(f"audio_search_no_results: {query}")
        return [], warnings
    if not allow_external_fallback:
        warnings.append("vault_fallback_blocked")
        return [], warnings
    return None


def _search_approved_or_return(
    query: str,
    kind: AudioKind,
    limit: int,
    *,
    approved_dir: str | Path | None,
    output: Path,
    effective_source_mode: str,
    persist_catalog: bool,
    warnings: list[str],
) -> tuple[list[AudioCandidate], list[str]] | None:
    if effective_source_mode == "online_only":
        return None
    approved = _approved_audio_candidates(
        query,
        kind,
        limit,
        approved_dir=approved_dir,
        search_from=output,
    )
    if approved:
        results = approved[:limit]
        if persist_catalog:
            _persist_audio_catalog(output, results)
        return results, warnings
    if effective_source_mode == "approved_only":
        warnings.append("approved_audio_dir_empty")
        return [], warnings
    return None


def _restore_cached_audio(
    cache: SearchCache | None,
    cache_key: str,
    *,
    limit: int,
    output: Path,
    persist_catalog: bool,
) -> tuple[list[AudioCandidate], list[str]] | None:
    if cache is None:
        return None
    cached_items = cache.get("audio", cache_key)
    if cached_items is None:
        return None
    restored: list[AudioCandidate] = []
    cache_valid = True
    for raw_item in cached_items:
        try:
            restored_candidate = AudioCandidate.model_validate(raw_item)
        except Exception:  # noqa: BLE001 - stale cache refetches
            cache_valid = False
            break
        if (
            not restored_candidate.local_path
            or not Path(restored_candidate.local_path).is_file()
        ):
            cache_valid = False
            break
        restored.append(restored_candidate)
    if cache_valid and restored:
        if persist_catalog:
            _persist_audio_catalog(output, restored[:limit])
        return restored[:limit], []
    return None


def _provider_candidates_for(
    provider: str,
    client: httpx.Client,
    provider_query: str,
    *,
    effective_query: str,
    kind: AudioKind,
    remaining: int,
    allow_vocals: bool,
    allow_attribution: bool,
    local_audio_dir: Path | str | None,
    warnings: list[str],
) -> list[AudioCandidate]:
    if provider == "local":
        return _local_candidates(
            effective_query,
            kind,
            remaining,
            local_audio_dir,
        )
    if provider == "freesound":
        return _freesound_candidates(
            client,
            provider_query,
            kind,
            remaining,
            allow_attribution=allow_attribution,
        )
    if provider == "coverr":
        with _COVERR_LOCK:
            coverr_unavailable = _COVERR_MUSIC_UNAVAILABLE
        if coverr_unavailable:
            return []
        try:
            return _search_coverr_music(
                client,
                provider_query,
                remaining,
                allow_attribution=allow_attribution,
                allow_vocals=allow_vocals,
            )
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code if exc.response is not None else 0
            if status in {401, 403}:
                warnings.append("coverr_auth_error")
                return []
            if status in {404, 410}:
                _set_coverr_music_unavailable()
                warnings.append("coverr_music_endpoint_unavailable")
                return []
            raise
    if provider == "jamendo":
        return _jamendo_candidates(
            client,
            provider_query,
            kind,
            remaining,
            allow_attribution=allow_attribution,
        )
    if provider == "openverse":
        return _openverse_candidates(
            client,
            provider_query,
            kind,
            remaining,
            allow_attribution=allow_attribution,
        )
    if provider == "archive":
        return _archive_candidates(
            client,
            provider_query,
            kind,
            remaining,
            allow_attribution=allow_attribution,
        )
    return _wikimedia_candidates(
        client,
        provider_query,
        kind,
        remaining,
        allow_attribution=allow_attribution,
    )


def _candidate_filter_result(
    candidate: AudioCandidate,
    *,
    kind: AudioKind,
    allow_vocals: bool,
    effective_query: str,
    sfx_max_duration: float,
) -> str:
    if kind == "music" and not allow_vocals and _is_vocal_title(candidate.title):
        return "skip"
    if kind == "sfx" and _is_rejected_sfx(
        candidate.title,
        candidate.source_url,
        candidate.download_url,
        candidate.creator,
        candidate.local_path,
    ):
        return "skip"
    if (
        kind == "sfx"
        and candidate.duration_sec > sfx_max_duration
        and candidate.duration_sec > 0
    ):
        if candidate.duration_sec <= SFX_TRIM_FALLBACK_MAX_SEC:
            return "defer"
        return "too_long"
    if kind == "sfx" and _is_speech_blocked(
        candidate.title,
        candidate.source_url,
        candidate.download_url,
        candidate.creator,
        candidate.local_path,
    ):
        return "skip"
    if (
        kind == "sfx"
        and any(
            family in effective_query.casefold()
            for family in _WHOOSH_SYNONYMS
        )
        and any(
            term in candidate.title.casefold()
            for term in _SFX_WEATHER_BLOCKLIST
        )
    ):
        return "skip"
    return "ok"


def _download_candidate_safely(
    candidate: AudioCandidate,
    *,
    provider: str,
    output: Path,
    client: httpx.Client,
    shared_cache_dir: str | Path | None,
    warnings: list[str],
) -> tuple[AudioCandidate | None, bool]:
    try:
        validated = _download_prepared(
            candidate,
            output,
            client,
            downloads_dir=_shared_downloads_dir(output, shared_cache_dir),
        )
    except (httpx.HTTPError, OSError, ValueError) as exc:
        warnings.append(
            f"{provider}: {type(exc).__name__}: "
            f"{_sanitize_error_text(str(exc))}"
        )
        if provider in _KEYLESS_PROVIDERS and (
            isinstance(exc, httpx.TimeoutException)
            or (
                isinstance(exc, httpx.HTTPStatusError)
                and exc.response is not None
                and exc.response.status_code == 429
            )
        ):
            _mark_keyless_circuit_open(provider, client)
        return None, _keyless_circuit_open(provider, client)
    return validated, False


def _collect_provider_results(
    effective_query: str,
    client: httpx.Client,
    *,
    kind: AudioKind,
    limit: int,
    allow_vocals: bool,
    allow_attribution: bool,
    order: Sequence[str],
    local_audio_dir: Path | str | None,
    output: Path,
    shared_cache_dir: str | Path | None,
    sfx_max_duration: float,
    results: list[AudioCandidate],
    warnings: list[str],
    deferred_sfx: list[tuple[str, AudioCandidate, str]],
    sfx_long_filtered: dict[str, bool],
) -> None:
    provider_query = effective_query
    if (
        kind == "music"
        and not allow_vocals
        and "instrumental" not in effective_query.casefold()
    ):
        provider_query = f"{effective_query} instrumental"
    for provider in order:
        if len(results) >= limit:
            break
        if _keyless_circuit_open(provider, client):
            warnings.append(f"{provider}: circuit_open")
            continue
        remaining = limit - len(results)
        try:
            candidates = _provider_candidates_for(
                provider,
                client,
                provider_query,
                effective_query=effective_query,
                kind=kind,
                remaining=remaining,
                allow_vocals=allow_vocals,
                allow_attribution=allow_attribution,
                local_audio_dir=local_audio_dir,
                warnings=warnings,
            )
        except (
            httpx.HTTPError,
            AttributeError,
            KeyError,
            TypeError,
            ValueError,
        ) as exc:
            warnings.append(
                f"{provider}: {type(exc).__name__}: "
                f"{_sanitize_error_text(str(exc))}"
            )
            continue
        for candidate in candidates:
            if len(results) >= limit:
                break
            filter_result = _candidate_filter_result(
                candidate,
                kind=kind,
                allow_vocals=allow_vocals,
                effective_query=effective_query,
                sfx_max_duration=sfx_max_duration,
            )
            if filter_result == "skip":
                continue
            if filter_result == "defer":
                deferred_sfx.append((provider, candidate, effective_query))
                continue
            if filter_result == "too_long":
                sfx_long_filtered["value"] = True
                continue
            if provider == "local":
                results.append(candidate)
                continue
            validated, should_break = _download_candidate_safely(
                candidate,
                provider=provider,
                output=output,
                client=client,
                shared_cache_dir=shared_cache_dir,
                warnings=warnings,
            )
            if validated is None:
                if should_break:
                    break
                continue
            if (
                kind == "sfx"
                and validated.duration_sec > sfx_max_duration
                and validated.duration_sec > SFX_TRIM_FALLBACK_MAX_SEC
            ):
                sfx_long_filtered["value"] = True
                Path(validated.local_path).unlink(missing_ok=True)
                continue
            if validated.query != effective_query:
                validated = validated.model_copy(update={"query": effective_query})
            results.append(validated)


def _apply_sfx_fallbacks(
    query: str,
    client: httpx.Client,
    *,
    kind: AudioKind,
    results: list[AudioCandidate],
    collect: Callable[[str, httpx.Client], None],
) -> None:
    if kind != "sfx" or results:
        return
    tokens = [
        token
        for token in re.findall(r"[A-Za-zÀ-ÿ0-9]+", query)
        if len(token) >= 2 or token.isdigit()
    ]
    known = {
        token
        for token in tokens
        if token.casefold() in {"whoosh", "click", "pop", "bell", "chime"}
    }
    fallback_tokens = list(known) or tokens[:1]
    family_token = next(
        (token for token in tokens if token.casefold() in _WHOOSH_SYNONYMS),
        None,
    )
    if family_token is not None:
        for synonym in _WHOOSH_SYNONYMS[family_token.casefold()]:
            if synonym.casefold() not in {item.casefold() for item in fallback_tokens}:
                fallback_tokens.append(synonym)
    for token in fallback_tokens:
        if token.casefold() == query.casefold():
            continue
        before = len(results)
        collect(token, client)
        for index in range(before, len(results)):
            results[index] = results[index].model_copy(update={"query": query})
        if results:
            break
    if results:
        return
    folded_query = query.casefold()
    matched: list[str] = []
    for category, spec in SFX_TAXONOMY.items():
        terms = [category, *spec["queries"]]
        if any(term.casefold() in folded_query for term in terms):
            matched.append(category)
    for category in matched:
        for short_query in SFX_TAXONOMY[category]["queries"]:
            if short_query.casefold() == folded_query:
                continue
            before = len(results)
            collect(short_query, client)
            for index in range(before, len(results)):
                results[index] = results[index].model_copy(update={"query": query})
            if results:
                break
        if results:
            break


def _collect_deferred_sfx(
    deferred_sfx: Sequence[tuple[str, AudioCandidate, str]],
    *,
    kind: AudioKind,
    limit: int,
    output: Path,
    client: httpx.Client,
    shared_cache_dir: str | Path | None,
    results: list[AudioCandidate],
    warnings: list[str],
) -> None:
    if kind != "sfx" or not deferred_sfx or len(results) >= limit:
        return
    _trim_warned = False
    for _provider, _cand, _eff_query in deferred_sfx:
        if len(results) >= limit:
            break
        if _provider == "local":
            results.append(_cand)
            if not _trim_warned:
                warnings.append("sfx_long_candidate_will_trim_to_peak")
                _trim_warned = True
            continue
        try:
            _validated = _download_prepared(
                _cand,
                output,
                client,
                downloads_dir=_shared_downloads_dir(
                    output,
                    shared_cache_dir,
                ),
            )
        except (
            httpx.HTTPError,
            OSError,
            ValueError,
        ) as _exc:
            warnings.append(
                f"{_provider}: {type(_exc).__name__}: "
                f"{_sanitize_error_text(str(_exc))}"
            )
            continue
        if _validated.duration_sec > SFX_TRIM_FALLBACK_MAX_SEC:
            Path(_validated.local_path).unlink(missing_ok=True)
            continue
        if _validated.query != _eff_query:
            _validated = _validated.model_copy(update={"query": _eff_query})
        results.append(_validated)
        if not _trim_warned:
            warnings.append("sfx_long_candidate_will_trim_to_peak")
            _trim_warned = True


def _resolve_search_request(
    query: str,
    output_dir: Path,
    kind: AudioKind,
    limit: int,
    providers: Sequence[str] | None,
    prefer_local: bool,
    min_duration_sec: float | None,
    max_duration_sec: float | None,
    source_mode: VaultSourceMode,
    approved_dir: str | Path | None,
    allow_external_fallback: bool,
    min_score: float,
    required_tags: Sequence[str],
    prefer_tags: Sequence[str],
    asset_ids: Sequence[int | str] | int | str | None,
    exclude_ids: Sequence[int | str] | int | str | None,
    recent_used_ids: Sequence[int | str] | int | str | None,
    cooldown_window: int,
    vault_data_dir: str | Path | None,
    vault_runner: object | None,
    vault_adapter_instance: object | None,
    vault_required_tags: Sequence[str],
    vault_prefer_tags: Sequence[str],
    vault_asset_ids: Sequence[int | str] | int | str | None,
    vault_recent_used_ids: Sequence[int | str] | int | str | None,
    persist_catalog: bool,
) -> tuple[
    tuple[list[AudioCandidate], list[str]] | None,
    str,
    Path,
    list[str],
    float,
    float,
    str,
    list[str],
]:
    load_workspace_env()
    requested_asset_ids = _requested_audio_asset_ids(asset_ids, vault_asset_ids)
    query = query.strip()
    if not query and not requested_asset_ids:
        raise ValueError("missing_audio_query")
    if not query:
        query = "audio"
    if kind not in {"music", "sfx"}:
        raise ValueError("invalid_kind")
    if limit < 0:
        raise ValueError("invalid_limit")
    if limit == 0:
        return ([], []), query, Path(output_dir), [], 0.0, 0.0, str(source_mode), []
    resolved_min_duration = _audio_min_duration(kind, min_duration_sec)
    sfx_max_duration = (
        float(max_duration_sec)
        if max_duration_sec is not None
        else SFX_MAX_SOURCE_DURATION_SEC
    )
    order = _audio_provider_order(kind, providers, prefer_local=prefer_local)
    output = Path(output_dir)
    if source_mode not in _VAULT_SOURCE_MODES:
        raise ValueError("invalid_source_mode")
    effective_source_mode = str(source_mode)
    required_tags = (*required_tags, *vault_required_tags)
    prefer_tags = (*prefer_tags, *vault_prefer_tags)
    if asset_ids is None:
        asset_ids = vault_asset_ids
    if recent_used_ids is None:
        recent_used_ids = vault_recent_used_ids
    warnings: list[str] = []
    if requested_asset_ids:
        direct_result = _search_direct_vault_ids(
            query,
            kind,
            limit,
            requested_asset_ids=requested_asset_ids,
            exclude_ids=exclude_ids,
            recent_used_ids=recent_used_ids,
            cooldown_window=cooldown_window,
            vault_data_dir=vault_data_dir,
            vault_runner=vault_runner,
            vault_adapter_instance=vault_adapter_instance,
            source_mode=source_mode,
            output=output,
            persist_catalog=persist_catalog,
        )
        return (
            direct_result,
            query,
            output,
            order,
            resolved_min_duration,
            sfx_max_duration,
            effective_source_mode,
            warnings,
        )
    if source_mode in {"vault_only", "vault_first"}:
        vault_result = _search_vault_candidates_or_fail(
            query,
            kind,
            limit,
            min_score=min_score,
            required_tags=required_tags,
            prefer_tags=prefer_tags,
            asset_ids=asset_ids,
            exclude_ids=exclude_ids,
            recent_used_ids=recent_used_ids,
            cooldown_window=cooldown_window,
            vault_data_dir=vault_data_dir,
            vault_runner=vault_runner,
            vault_adapter_instance=vault_adapter_instance,
            source_mode=source_mode,
            allow_external_fallback=allow_external_fallback,
            output=output,
            persist_catalog=persist_catalog,
            warnings=warnings,
        )
        if vault_result is not None:
            return (
                vault_result,
                query,
                output,
                order,
                resolved_min_duration,
                sfx_max_duration,
                effective_source_mode,
                warnings,
            )
        effective_source_mode = "online_only"
    approved_result = _search_approved_or_return(
        query,
        kind,
        limit,
        approved_dir=approved_dir,
        output=output,
        effective_source_mode=effective_source_mode,
        persist_catalog=persist_catalog,
        warnings=warnings,
    )
    if approved_result is not None:
        return (
            approved_result,
            query,
            output,
            order,
            resolved_min_duration,
            sfx_max_duration,
            effective_source_mode,
            warnings,
        )
    return (
        None,
        query,
        output,
        order,
        resolved_min_duration,
        sfx_max_duration,
        effective_source_mode,
        warnings,
    )


def _finalize_audio_search(
    results: list[AudioCandidate],
    warnings: list[str],
    *,
    kind: AudioKind,
    query: str,
    cache: SearchCache | None,
    cache_key: str,
    resolved_min_duration: float,
    sfx_long_filtered: dict[str, bool],
    output: Path,
    persist_catalog: bool,
) -> list[AudioCandidate]:
    if kind == "music" and results and resolved_min_duration > 0:
        long_tracks = [c for c in results if c.duration_sec >= resolved_min_duration]
        if long_tracks:
            results = long_tracks
        else:
            results = sorted(results, key=lambda c: -c.duration_sec)
            warnings.append("music_short_track_fallback")
    if cache is not None and results:
        cache.set(
            "audio",
            cache_key,
            [candidate.model_dump(mode="json") for candidate in results],
        )
    if kind == "sfx" and not results and sfx_long_filtered["value"]:
        warnings.append("sfx_candidates_exceeded_max_duration")
    if not results:
        warnings.append(f"audio_search_no_results: {query}")
    if persist_catalog:
        _persist_audio_catalog(output, results)
    return results


def _run_online_audio_search(
    query: str,
    output: Path,
    *,
    kind: AudioKind,
    limit: int,
    providers: Sequence[str] | None,
    local_audio_dir: Path | str | None,
    prefer_local: bool,
    allow_attribution: bool,
    allow_vocals: bool,
    use_cache: bool,
    shared_cache_dir: str | Path | None,
    resolved_min_duration: float,
    sfx_max_duration: float,
    effective_source_mode: str,
    order: Sequence[str],
    warnings: list[str],
    transport: httpx.BaseTransport | None,
    client: httpx.Client | None,
    persist_catalog: bool,
) -> tuple[list[AudioCandidate], list[str]]:
    if kind == "sfx" and providers and "coverr" in providers:
        warnings.append("coverr_supports_music_only")
    results: list[AudioCandidate] = []
    cache = _audio_search_cache(output, shared_cache_dir, use_cache=use_cache)
    sfx_long_filtered = {"value": False}
    deferred_sfx: list[tuple[str, AudioCandidate, str]] = []
    cache_key = _audio_search_cache_key(
        kind=kind,
        providers=providers,
        allow_attribution=allow_attribution,
        allow_vocals=allow_vocals,
        prefer_local=prefer_local,
        limit=limit,
        local_audio_dir=local_audio_dir,
        resolved_min_duration=resolved_min_duration,
        sfx_max_duration=sfx_max_duration,
        effective_source_mode=effective_source_mode,
        query=query,
    )
    restored = _restore_cached_audio(
        cache,
        cache_key,
        limit=limit,
        output=output,
        persist_catalog=persist_catalog,
    )
    if restored is not None:
        return restored

    def collect(effective_query: str, active_client: httpx.Client) -> None:
        _collect_provider_results(
            effective_query,
            active_client,
            kind=kind,
            limit=limit,
            allow_vocals=allow_vocals,
            allow_attribution=allow_attribution,
            order=order,
            local_audio_dir=local_audio_dir,
            output=output,
            shared_cache_dir=shared_cache_dir,
            sfx_max_duration=sfx_max_duration,
            results=results,
            warnings=warnings,
            deferred_sfx=deferred_sfx,
            sfx_long_filtered=sfx_long_filtered,
        )

    client_ctx = nullcontext(client) if client is not None else _build_client(transport)
    with client_ctx as active_client:
        collect(query, active_client)
        _apply_sfx_fallbacks(
            query,
            active_client,
            kind=kind,
            results=results,
            collect=collect,
        )
        _collect_deferred_sfx(
            deferred_sfx,
            kind=kind,
            limit=limit,
            output=output,
            client=active_client,
            shared_cache_dir=shared_cache_dir,
            results=results,
            warnings=warnings,
        )
    results = _finalize_audio_search(
        results,
        warnings,
        kind=kind,
        query=query,
        cache=cache,
        cache_key=cache_key,
        resolved_min_duration=resolved_min_duration,
        sfx_long_filtered=sfx_long_filtered,
        output=output,
        persist_catalog=persist_catalog,
    )
    return results, warnings


def search_audio(
    query: str,
    output_dir: Path,
    *,
    kind: AudioKind = "music",
    limit: int = 5,
    local_audio_dir: Path | str | None = None,
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str | Path | None = None,
    source_mode: VaultSourceMode = "vault_only",
    approved_dir: str | Path | None = None,
    allow_external_fallback: bool = False,
    min_score: float = 0.22,
    required_tags: Sequence[str] = (),
    prefer_tags: Sequence[str] = (),
    asset_ids: Sequence[int | str] | int | str | None = None,
    exclude_ids: Sequence[int | str] | int | str | None = None,
    recent_used_ids: Sequence[int | str] | int | str | None = None,
    cooldown_window: int = vault_adapter.DEFAULT_COOLDOWN_WINDOW,
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    vault_adapter_instance: object | None = None,
    vault_required_tags: Sequence[str] = (),
    vault_prefer_tags: Sequence[str] = (),
    vault_asset_ids: Sequence[int | str] | int | str | None = None,
    vault_recent_used_ids: Sequence[int | str] | int | str | None = None,
    persist_catalog: bool = True,
    client: httpx.Client | None = None,
) -> tuple[list[AudioCandidate], list[str]]:
    """Vault-only by default; external providers require explicit opt-in."""
    (
        early_result, query, output, order, resolved_min_duration,
        sfx_max_duration, effective_source_mode, warnings,
    ) = _resolve_search_request(
        query, output_dir, kind, limit, providers, prefer_local,
        min_duration_sec, max_duration_sec, source_mode, approved_dir,
        allow_external_fallback, min_score, required_tags, prefer_tags,
        asset_ids, exclude_ids, recent_used_ids, cooldown_window,
        vault_data_dir, vault_runner, vault_adapter_instance,
        vault_required_tags, vault_prefer_tags, vault_asset_ids,
        vault_recent_used_ids, persist_catalog,
    )
    if early_result is not None:
        return early_result
    return _run_online_audio_search(
        query, output, kind=kind, limit=limit, providers=providers,
        local_audio_dir=local_audio_dir, prefer_local=prefer_local,
        allow_attribution=allow_attribution, allow_vocals=allow_vocals,
        use_cache=use_cache, shared_cache_dir=shared_cache_dir,
        resolved_min_duration=resolved_min_duration,
        sfx_max_duration=sfx_max_duration,
        effective_source_mode=effective_source_mode, order=order,
        warnings=warnings, transport=transport, client=client,
        persist_catalog=persist_catalog,
    )

def _thread_pool_executor(max_workers: int) -> ThreadPoolExecutor:
    if concurrent.futures.ThreadPoolExecutor is not _STDLIB_THREAD_POOL_EXECUTOR:
        return concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
    return ThreadPoolExecutor(max_workers=max_workers)


def search_audio_batch(
    queries: Sequence[dict[str, Any] | str],
    output_dir: Path,
    *,
    kind: AudioKind = "music",
    limit: int = 2,
    local_audio_dir: Path | str | None = None,
    prefer_local: bool = True,
    allow_attribution: bool = False,
    providers: Sequence[str] | None = None,
    transport: httpx.BaseTransport | None = None,
    allow_vocals: bool = False,
    use_cache: bool = True,
    min_duration_sec: float | None = None,
    max_duration_sec: float | None = None,
    shared_cache_dir: str | Path | None = None,
    source_mode: VaultSourceMode = "vault_only",
    approved_dir: str | Path | None = None,
    allow_external_fallback: bool = False,
    min_score: float = 0.22,
    required_tags: Sequence[str] = (),
    prefer_tags: Sequence[str] = (),
    asset_ids: Sequence[int | str] | int | str | None = None,
    exclude_ids: Sequence[int | str] | int | str | None = None,
    recent_used_ids: Sequence[int | str] | int | str | None = None,
    cooldown_window: int = vault_adapter.DEFAULT_COOLDOWN_WINDOW,
    vault_data_dir: str | Path | None = None,
    vault_runner: object | None = None,
    vault_required_tags: Sequence[str] = (),
    vault_prefer_tags: Sequence[str] = (),
    vault_asset_ids: Sequence[int | str] | int | str | None = None,
    vault_recent_used_ids: Sequence[int | str] | int | str | None = None,
    max_workers: int = 4,
    client: httpx.Client | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Run music/SFX searches in parallel and persist one catalog.

    ``queries`` accepts strings or dicts with ``query`` (or ``category``)
    and optional ``kind``, ``limit``, ``providers``, ``local_audio_dir``,
    ``allow_attribution``, ``allow_vocals``, ``min_duration_sec`` and
    ``max_duration_sec``.
    """
    output = Path(output_dir)
    parsed: list[dict[str, Any]] = []
    for entry in queries:
        if isinstance(entry, dict):
            raw_query = entry.get("query") or entry.get("category") or ""
            entry_kind = entry.get("kind") or kind
            if "kind" not in entry and "category" in entry and entry.get("category"):
                entry_kind = "sfx"
            parsed.append(
                {
                    "query": str(raw_query),
                    "kind": entry_kind,
                    "limit": int(entry.get("limit") or limit),
                    "local_audio_dir": entry.get("local_audio_dir", local_audio_dir),
                    "prefer_local": bool(entry.get("prefer_local", prefer_local)),
                    "allow_attribution": bool(entry.get("allow_attribution", allow_attribution)),
                    "providers": entry.get("providers", providers),
                    "allow_vocals": bool(entry.get("allow_vocals", allow_vocals)),
                    "use_cache": bool(entry.get("use_cache", use_cache)),
                    "min_duration_sec": entry.get("min_duration_sec", min_duration_sec),
                    "max_duration_sec": entry.get("max_duration_sec", max_duration_sec),
                }
            )
        else:
            parsed.append(
                {
                    "query": str(entry),
                    "kind": kind,
                    "limit": int(limit),
                    "local_audio_dir": local_audio_dir,
                    "prefer_local": bool(prefer_local),
                    "allow_attribution": bool(allow_attribution),
                    "providers": providers,
                    "allow_vocals": bool(allow_vocals),
                    "use_cache": bool(use_cache),
                    "min_duration_sec": min_duration_sec,
                    "max_duration_sec": max_duration_sec,
                }
            )
    if not parsed:
        return [], []
    shared_vault_adapter = vault_adapter.VaultAdapter(
        data_dir=vault_data_dir,
        runner=vault_runner,
    )
    effective_vault_adapter = _prefetch_audio_vault_adapter(
        parsed,
        shared_adapter=shared_vault_adapter,
        source_mode=str(source_mode),
        min_score=float(min_score),
        required_tags=required_tags,
        prefer_tags=prefer_tags,
        asset_ids=asset_ids,
        exclude_ids=exclude_ids,
        recent_used_ids=recent_used_ids,
        cooldown_window=cooldown_window,
        vault_required_tags=vault_required_tags,
        vault_prefer_tags=vault_prefer_tags,
        vault_asset_ids=vault_asset_ids,
        vault_recent_used_ids=vault_recent_used_ids,
    )

    def _run_one(
        item: dict[str, Any],
        shared_client: httpx.Client | None,
    ) -> tuple[list[AudioCandidate], list[str]]:
        query = str(item["query"])
        if not query.strip():
            return [], ["missing_audio_query"]
        try:
            return search_audio(
                query,
                output,
                kind=item["kind"],
                limit=int(item["limit"]),
                local_audio_dir=item["local_audio_dir"],
                prefer_local=bool(item["prefer_local"]),
                allow_attribution=bool(item["allow_attribution"]),
                providers=item["providers"],
                transport=transport,
                allow_vocals=bool(item["allow_vocals"]),
                use_cache=bool(item["use_cache"]),
                min_duration_sec=item["min_duration_sec"],
                max_duration_sec=item["max_duration_sec"],
                shared_cache_dir=shared_cache_dir,
                source_mode=source_mode,
                approved_dir=approved_dir,
                allow_external_fallback=allow_external_fallback,
                min_score=min_score,
                required_tags=required_tags,
                prefer_tags=prefer_tags,
                asset_ids=asset_ids,
                exclude_ids=exclude_ids,
                recent_used_ids=recent_used_ids,
                cooldown_window=cooldown_window,
                vault_data_dir=vault_data_dir,
                vault_runner=vault_runner,
                vault_adapter_instance=effective_vault_adapter,
                vault_required_tags=vault_required_tags,
                vault_prefer_tags=vault_prefer_tags,
                vault_asset_ids=vault_asset_ids,
                vault_recent_used_ids=vault_recent_used_ids,
                persist_catalog=False,
                client=shared_client,
            )
        except ValueError as exc:
            return [], [_sanitize_error_text(str(exc))]

    workers = max(1, min(int(max_workers), MAX_BATCH_WORKERS, len(parsed)))
    results_models: list[tuple[list[AudioCandidate], list[str]]] = [([], []) for _ in parsed]
    client_ctx = nullcontext(client) if client is not None else _build_client(transport)
    with client_ctx as shared_client:
        if workers <= 1:
            for index, item in enumerate(parsed):
                results_models[index] = _run_one(item, shared_client)
        else:
            with _thread_pool_executor(workers) as executor:
                futures = {
                    executor.submit(_run_one, item, shared_client): index
                    for index, item in enumerate(parsed)
                }
                for future, index in futures.items():
                    results_models[index] = future.result()
    all_candidates: list[AudioCandidate] = []
    for items, _warnings in results_models:
        all_candidates.extend(items)
    if all_candidates:
        _persist_audio_catalog(output, all_candidates)
    results_by_query: list[dict[str, Any]] = []
    all_warnings: list[str] = []
    for item, (items, item_warnings) in zip(parsed, results_models, strict=True):
        results_by_query.append(
            {
                "query": item["query"],
                "kind": item["kind"],
                "items": items,
                "candidates": items,
                "warnings": item_warnings,
            }
        )
        all_warnings.extend(item_warnings)
    return results_by_query, all_warnings
