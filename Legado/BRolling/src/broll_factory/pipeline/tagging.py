"""Auto-tagging determinístico e estritamente separado por tipo de recurso."""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from collections.abc import Sequence
from pathlib import Path
from urllib.parse import unquote, urlparse

from broll_factory.db import MediaType

_TOKEN_RE = re.compile(r"[a-z0-9]+")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "you",
        "are",
        "was",
        "were",
        "have",
        "has",
        "not",
        "but",
        "its",
        "our",
        "your",
        "they",
        "their",
        "will",
        "can",
        "all",
        "new",
        "into",
        "about",
        "more",
        "than",
        "then",
        "what",
        "when",
        "where",
        "how",
        "why",
        "who",
        "his",
        "her",
        "she",
        "him",
        "out",
        "off",
        "over",
        "under",
        "also",
        "just",
        "like",
        "some",
        "any",
        "one",
        "two",
        "way",
        "get",
        "got",
        "make",
        "made",
        "use",
        "used",
        "using",
        "que",
        "para",
        "com",
        "uma",
        "umas",
        "uns",
        "dos",
        "das",
        "por",
        "pela",
        "pelo",
        "como",
        "mais",
        "menos",
        "mas",
        "seu",
        "sua",
        "seus",
        "suas",
        "este",
        "esta",
        "estes",
        "estas",
        "isso",
        "isto",
        "aquilo",
        "sobre",
        "entre",
        "quando",
        "onde",
        "muito",
        "muita",
        "muitos",
        "muitas",
        "ser",
        "sao",
        "estao",
        "foi",
        "foram",
        "tem",
        "tinham",
        "nao",
        "sim",
        "tambem",
        "ja",
        "ainda",
        "depois",
        "antes",
        "cada",
        "todo",
        "toda",
        "todos",
        "todas",
        "outro",
        "outra",
        "outros",
        "outras",
        "ele",
        "ela",
        "eles",
        "elas",
        "nos",
        "nas",
        "num",
        "numa",
        "aos",
        "pelos",
        "pelas",
        "sem",
        "ate",
        "apos",
        "hoje",
        "agora",
        "aqui",
        "ali",
        "la",
        "bem",
        "mal",
        "voce",
        "voces",
        "meu",
        "minha",
        "meus",
        "minhas",
        "dele",
        "dela",
        "deles",
        "delas",
        "esse",
        "essa",
        "esses",
        "essas",
        "aquele",
        "aquela",
        "aqueles",
        "aquelas",
        "algo",
        "algum",
        "alguma",
        "alguns",
        "algumas",
        "nenhum",
        "nenhuma",
        "tudo",
        "nada",
        "parte",
        "contra",
        "durante",
        "atraves",
        "atras",
        "diante",
        "perante",
        "mediante",
        "conforme",
        "segundo",
        "enquanto",
        "porque",
        "portanto",
        "entao",
        "assim",
        "talvez",
        "quase",
        "apenas",
        "somente",
        "inclusive",
        "exclusive",
        "alias",
        "ou",
        "e",
        "a",
        "o",
        "as",
        "os",
        "um",
        "de",
        "do",
        "da",
        "em",
        "no",
        "na",
        "ao",
        "se",
    }
)

_SOURCE_ALIASES: dict[str, str] = {
    "twitter.com": "x",
    "x.com": "x",
    "youtu.be": "youtube",
    "youtube.com": "youtube",
    "instagr.am": "instagram",
    "instagram.com": "instagram",
    "fb.watch": "facebook",
    "facebook.com": "facebook",
}

_COUNTRY_SECOND_LEVEL = frozenset({"com", "co", "org", "net", "gov", "edu", "ac"})
_DEFAULT_FORMATS: dict[str, str] = {
    "video": "mp4",
    "image": "png",
    "sfx": "wav",
    "music": "flac",
}
_EXTENSION_ALIASES: dict[str, str] = {
    "jpeg": "jpg",
    "jpe": "jpg",
    "tiff": "tif",
}

_SFX_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("sfx:whoosh", ("whoosh", "swoosh", "swish")),
    ("sfx:pop", ("pop", "bubble")),
    ("sfx:click", ("click", "tap")),
    ("sfx:riser", ("riser", "build")),
    ("sfx:impact", ("impact", "hit", "boom", "thud")),
    ("sfx:glitch", ("glitch", "static")),
    ("sfx:typing", ("type", "typing", "keyboard", "key")),
    ("sfx:notification", ("notif", "ding", "chime", "bell")),
)

_MUSIC_KEYWORDS: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("ambient", "pad", "drone"), ("music:ambient", "mood:calm")),
    (("lofi", "chill"), ("music:lofi", "mood:calm")),
    (("tech", "cyber", "synth", "pulse"), ("music:tech", "mood:focused")),
    (("tense", "dark", "suspense", "thriller"), ("music:cinematic", "mood:tense")),
    (("epic", "cinematic", "orchestral"), ("music:cinematic", "mood:epic")),
    (("upbeat", "happy", "energetic", "corporate"), ("mood:upbeat",)),
)

_VIDEO_TIPO_BY_SOURCE_TYPE: dict[str, str] = {
    "site3d": "tipo:site3d",
    "tweet": "tipo:tweet",
    "tweet_video": "tipo:tweet-video",
    "headline": "tipo:headline",
    "quote": "tipo:quote",
    "kenburns": "tipo:kenburns",
    "card": "",
    "html_template": "tipo:template",
    "template": "tipo:template",
}
_EXISTING_TAG_TECHNICAL_PREFIXES: frozenset[str] = frozenset(
    {"fmt", "orient", "tipo", "uso"}
)
_EXISTING_TAG_PRIORITY: dict[str, int] = {
    "ent": 0,
    "tema": 1,
    "src": 2,
    "sfx": 3,
    "music": 4,
    "mood": 5,
}
_EXISTING_TAG_ALLOWED_PREFIXES: dict[str, frozenset[str]] = {
    "video": frozenset({"ent", "tema", "src", "img", "vid"}),
    "image": frozenset({"ent", "tema", "src", "img", "vid"}),
    "sfx": frozenset({"sfx", "src"}),
    "music": frozenset({"music", "mood", "src"}),
}


def _ascii_normalize(text: object) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or ""))
    without_accents = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    return without_accents.casefold()


def _slug_token(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", _ascii_normalize(value)).strip("-")
    return cleaned


def domain_to_source_tag(source_url: str | None) -> str:
    """Converte URL http(s) em ``src:<dominio-limpo>`` (ex.: openai.com → src:openai)."""
    if not source_url or not isinstance(source_url, str):
        return ""
    candidate = source_url.strip()
    if not candidate:
        return ""
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    host = (parsed.hostname or "").lower().strip(".")
    if not host:
        return ""
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix):
            host = host[len(prefix) :]
            break
    alias = _SOURCE_ALIASES.get(host)
    if alias is not None:
        label = alias
    else:
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            parts = [part for part in host.split(".") if part]
            if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in _COUNTRY_SECOND_LEVEL:
                label = parts[-3]
            elif len(parts) >= 2:
                label = parts[-2]
            elif parts:
                label = parts[0]
            else:
                label = host
        else:
            label = str(address).replace(".", "-").replace(":", "-")
    cleaned = _slug_token(label)
    return f"src:{cleaned}" if cleaned else ""


def _url_path_tokens(source_url: str) -> list[str]:
    if not source_url:
        return []
    try:
        parsed = urlparse(source_url.strip())
    except ValueError:
        return []
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return []
    return _TOKEN_RE.findall(_ascii_normalize(unquote(parsed.path)))


def extract_content_tags(
    *texts: str,
    max_tags: int = 4,
    title: str = "",
    description: str = "",
    extra_text: str = "",
    url: str = "",
    source_url: str = "",
) -> list[str]:
    """Extrai até ``max_tags`` tags ``tema:<slug>`` determinísticas de textos/URL."""
    if max_tags <= 0:
        return []
    resolved_url = str(url or source_url or "")
    tokens: list[str] = []
    for part in texts:
        tokens.extend(_TOKEN_RE.findall(_ascii_normalize(part)))
    for part in (title, extra_text):
        tokens.extend(_TOKEN_RE.findall(_ascii_normalize(part)))
    tokens.extend(_url_path_tokens(resolved_url))
    tokens.extend(_TOKEN_RE.findall(_ascii_normalize(description)))
    result: list[str] = []
    seen: set[str] = set()
    for token in tokens:
        if len(token) < 3 or token.isdigit() or token in _STOPWORDS:
            continue
        if token in seen:
            continue
        seen.add(token)
        result.append(f"tema:{token}")
        if len(result) >= int(max_tags):
            break
    return result


def _format_tag(media_type: MediaType, file_path: Path | None) -> str:
    if file_path is not None:
        suffix = Path(file_path).suffix.lower().lstrip(".")
        if suffix:
            normalized = _slug_token(_EXTENSION_ALIASES.get(suffix, suffix))
            if normalized:
                return normalized
    return _DEFAULT_FORMATS.get(str(media_type), "bin")


def _keyword_text(title: str, description: str, extra_text: str) -> str:
    combined = " ".join([title, description, extra_text])
    spaced = re.sub(r"[^a-z0-9]+", " ", _ascii_normalize(combined)).strip()
    return f" {spaced} "


def _normalize_match_text(value: object) -> str:
    normalized = re.sub(r"[^a-z0-9]+", " ", _ascii_normalize(value))
    return re.sub(r"\s+", " ", normalized).strip()


def match_existing_tags(
    text: str,
    existing_tags: Sequence[str],
    *,
    max_matches: int = 8,
) -> list[str]:
    """Encontra tags existentes cujo slug aparece como palavra no texto."""
    limit = int(max_matches)
    if limit <= 0:
        return []
    normalized_text = _normalize_match_text(text)
    if not normalized_text:
        return []
    candidates: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for index, raw_tag in enumerate(existing_tags or ()):
        tag = str(raw_tag or "").strip()
        if not tag or ":" not in tag or tag in seen:
            continue
        raw_prefix, raw_slug = tag.split(":", 1)
        prefix = raw_prefix.strip().casefold()
        if not prefix or prefix in _EXISTING_TAG_TECHNICAL_PREFIXES:
            continue
        phrase = _normalize_match_text(raw_slug)
        if len(phrase) < 3:
            continue
        pattern = rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])"
        if re.search(pattern, normalized_text):
            seen.add(tag)
            candidates.append(
                (_EXISTING_TAG_PRIORITY.get(prefix, 6), index, tag)
            )
    candidates.sort(key=lambda item: (item[0], item[1]))
    return [tag for _priority, _index, tag in candidates[:limit]]


def infer_sfx_tags_from_text(text: str) -> list[str]:
    """Infere tags ``sfx:`` determinísticas de um texto/nome de efeito."""
    padded = _keyword_text(str(text or ""), "", "")
    tags: list[str] = ["tipo:sfx"]
    for tag, keywords in _SFX_KEYWORDS:
        if any(keyword in padded for keyword in keywords) and tag not in tags:
            tags.append(tag)
    return tags


def infer_music_tags_from_text(text: str) -> list[str]:
    """Infere tags ``music:``/``mood:`` determinísticas de um texto/trilha."""
    padded = _keyword_text(str(text or ""), "", "")
    tags: list[str] = ["tipo:music", "uso:bgm"]
    for keywords, mapped in _MUSIC_KEYWORDS:
        if any(keyword in padded for keyword in keywords):
            for tag in mapped:
                if tag not in tags:
                    tags.append(tag)
    return tags


def infer_smart_tags(
    *,
    media_type: MediaType,
    title: str = "",
    description: str = "",
    source_url: str | None = None,
    source_type: str = "",
    file_path: Path | None = None,
    width: int = 0,
    height: int = 0,
    has_alpha: bool = False,
    duration_sec: float = 0.0,
    bpm: float | None = None,
    extra_text: str = "",
    existing_tags: Sequence[str] = (),
) -> list[str]:
    """Infere tags determinísticas com namespaces estritamente separados por tipo."""
    _ = duration_sec
    if media_type not in ("video", "image", "sfx", "music"):
        raise ValueError(f"media_type inválido: {media_type!r}")
    tags: list[str] = []
    seen: set[str] = set()

    def add(tag: str) -> None:
        if tag and tag not in seen:
            seen.add(tag)
            tags.append(tag)

    if media_type == "video":
        normalized_source = str(source_type or "").strip().casefold()
        add(
            _VIDEO_TIPO_BY_SOURCE_TYPE.get(
                normalized_source, "tipo:footage"
            )
        )
    elif media_type == "image":
        add("tipo:image")
    elif media_type == "sfx":
        add("tipo:sfx")
    else:
        add("tipo:music")
        add("uso:bgm")

    add(f"fmt:{_format_tag(media_type, file_path)}")
    if has_alpha:
        add("fmt:alpha")
    if media_type in ("video", "image"):
        if width > height:
            add("orient:landscape")
        elif height > width:
            add("orient:portrait")
        else:
            add("orient:square")
    source_tag = domain_to_source_tag(source_url)
    if source_tag:
        add(source_tag)
    if existing_tags:
        allowed_prefixes = _EXISTING_TAG_ALLOWED_PREFIXES.get(
            media_type, frozenset()
        )
        filtered_existing = [
            str(tag).strip()
            for tag in existing_tags
            if ":" in str(tag)
            and str(tag).split(":", 1)[0].strip().casefold()
            in allowed_prefixes
        ]
        match_text = " ".join(
            [title, description, extra_text, source_url or ""]
        )
        for tag in match_existing_tags(match_text, filtered_existing):
            add(tag)

    if media_type in ("video", "image"):
        for tag in extract_content_tags(
            title=title,
            description=description,
            extra_text=extra_text,
            source_url=source_url or "",
        ):
            add(tag)
    elif media_type == "sfx":
        for tag in infer_sfx_tags_from_text(
            " ".join([title, description, extra_text])
        ):
            add(tag)
    else:
        for tag in infer_music_tags_from_text(
            " ".join([title, description, extra_text])
        ):
            add(tag)
        if bpm is not None:
            tempo = float(bpm)
            if tempo < 90.0:
                add("mood:slow")
            elif tempo <= 120.0:
                add("mood:mid")
            else:
                add("mood:fast")
    return tags


__all__ = [
    "domain_to_source_tag",
    "extract_content_tags",
    "infer_music_tags_from_text",
    "infer_sfx_tags_from_text",
    "infer_smart_tags",
    "match_existing_tags",
]
