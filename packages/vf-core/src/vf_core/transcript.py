"""Transcript discovery and dual 2C resolution."""

from __future__ import annotations

import json
import re
import tempfile
import unicodedata
from collections.abc import Callable, Sequence
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contracts import (
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    read_json_model,
    write_json_atomic,
)
from .ffmpeg import (
    CoreMediaError,
    MediaProbe,
    find_ffmpeg,
    probe_media,
    run_ffmpeg_safe,
)


def discover_transcript_path(
    video_path: Path,
    explicit_path: Path | None = None,
) -> Path | None:
    if explicit_path is not None:
        path = Path(explicit_path)
        if path.is_file():
            return path.resolve()
        raise FileNotFoundError("transcript_not_found")
    video = Path(video_path)
    _stems = [video.stem]
    _stripped = video.stem
    for _suffix in ("_preview", "_final", "_kdenlive"):
        if _stripped.endswith(_suffix):
            _stripped = _stripped[: -len(_suffix)]
    if _stripped != video.stem:
        _stems.append(_stripped)
    candidates = (
        *(video.with_name(f"{stem}_edited_transcript.json") for stem in _stems),
        video.with_name("edited_transcript.json"),
        *(video.parent / "_dados" / "state" / f"{stem}_edited_transcript.json" for stem in _stems),
        video.parent / "_dados" / "state" / "edited_transcript.json",
        video.parent / "work" / "edited_transcript.json",
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(value, upper))


def _build_transcript(
    video_path: Path,
    probe: MediaProbe,
    segments: Sequence[Any],
    language: str,
) -> EditedTranscript:
    duration = float(probe.duration_sec)
    sentences: list[EditedSentence] = []
    last_end = 0.0
    for sentence_id, segment in enumerate(segments):
        start = _clamp(
            float(getattr(segment, "start", 0.0) or 0.0),
            0.0,
            duration,
        )
        start = max(start, last_end)
        end = _clamp(
            float(getattr(segment, "end", start) or start),
            start,
            duration,
        )
        words: list[EditedWord] = []
        last_word_end = start
        for word in getattr(segment, "words", None) or []:
            word_start = _clamp(
                float(getattr(word, "start", start) or start),
                start,
                end,
            )
            word_start = max(word_start, last_word_end)
            word_end = _clamp(
                float(getattr(word, "end", word_start) or word_start),
                word_start,
                end,
            )
            probability = getattr(word, "probability", 1.0)
            words.append(
                EditedWord(
                    word=str(getattr(word, "word", "")).strip(),
                    edited_start_sec=round(word_start, 6),
                    edited_end_sec=round(word_end, 6),
                    source_start_sec=round(word_start, 6),
                    source_end_sec=round(word_end, 6),
                    prob=(1.0 if probability is None else _clamp(float(probability), 0.0, 1.0)),
                )
            )
            last_word_end = word_end
        sentences.append(
            EditedSentence(
                id=sentence_id,
                edited_start_sec=round(start, 6),
                edited_end_sec=round(end, 6),
                source_start_sec=round(start, 6),
                source_end_sec=round(end, 6),
                text=str(getattr(segment, "text", "")).strip(),
                words=words,
            )
        )
        last_end = end
    return EditedTranscript(
        origin="fallback_asr",
        language=language,
        source_video=str(video_path.resolve()),
        fps_num=probe.fps_num,
        fps_den=probe.fps_den,
        width=probe.width,
        height=probe.height,
        edited_duration_sec=duration,
        sentences=sentences,
    )


def fold_text(text: str) -> str:
    """NFKD-fold text for accent/case-insensitive comparisons."""
    normalized = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(character for character in normalized if not unicodedata.combining(character))


def resolve_transcript(
    video_path: Path,
    *,
    transcript_path: Path | None = None,
    work_dir: Path | None = None,
    language: str = "pt",
    model_size: str = "large-v3",
    glossary: Sequence[str] = (),
    allow_fallback_asr: bool = True,
    model_factory: Callable[..., Any] | None = None,
) -> tuple[EditedTranscript, Path]:
    video = Path(video_path)
    if not video.is_file():
        raise FileNotFoundError("video_not_found")

    found = discover_transcript_path(video, transcript_path)
    if found is not None:
        try:
            return read_json_model(found, EditedTranscript), found
        except (ValidationError, ValueError) as exc:
            raise ValueError("invalid_transcript_schema") from exc

    if not allow_fallback_asr:
        raise FileNotFoundError("transcript_not_found")

    probe = probe_media(video)
    if not probe.has_audio:
        raise CoreMediaError(
            "source video has no audio stream",
            code="no_audio_stream",
        )

    if model_factory is not None:
        model = model_factory()
    else:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise RuntimeError(
                "asr_dependency_missing: install vf-core[asr] or provide edited_transcript.json"
            ) from exc
        model = WhisperModel(
            model_size,
            device="auto",
            compute_type="auto",
        )

    with tempfile.NamedTemporaryFile(
        suffix=".wav",
        delete=False,
    ) as handle:
        wav_path = Path(handle.name)
    try:
        ffmpeg = find_ffmpeg()
        run_ffmpeg_safe(
            [
                ffmpeg,
                "-y",
                "-i",
                str(video),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(wav_path),
            ],
            timeout=120.0,
            stage="transcript_wav",
        )
        prompt = ", ".join(glossary) if glossary else None
        result = model.transcribe(
            str(wav_path),
            language=language,
            word_timestamps=True,
            vad_filter=False,
            initial_prompt=prompt,
        )
        segments = result[0] if isinstance(result, tuple) else result
        transcript = _build_transcript(
            video,
            probe,
            list(segments),
            language,
        )
    finally:
        wav_path.unlink(missing_ok=True)

    output = (
        Path(work_dir) if work_dir is not None else video.parent
    ) / f"{video.stem}_edited_transcript.json"
    write_json_atomic(output, transcript)
    return transcript, output.resolve()


class PhraseMatch(BaseModel):
    """Deterministic phrase location inside an edited transcript."""

    model_config = ConfigDict(extra="forbid")

    query: str
    matched_text: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(ge=0.0)
    source_start_sec: float = Field(ge=0.0)
    source_end_sec: float = Field(ge=0.0)
    sentence_id: int = Field(ge=0)
    word_start_index: int = Field(ge=0)
    word_end_index: int = Field(ge=0)
    timing_source: str = "whisper"
    score: float = Field(default=1.0, ge=0.0, le=1.0)


_DECIMAL_SPACE_RE = re.compile(r"(\d)\s*\.\s*(\d)")
_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?|[^\W_]+", flags=re.UNICODE)
_TEXT_TOKEN_RE = re.compile(r"\d+(?:\s*\.\s*\d+)?|[^\W_]+", flags=re.UNICODE)


def _normalize_decimal_spaces(text: str) -> str:
    return _DECIMAL_SPACE_RE.sub(r"\1.\2", text)


def _match_tokens(text: str) -> list[str]:
    folded = _normalize_decimal_spaces(fold_text(str(text or "")))
    return _TOKEN_RE.findall(folded)


def _folded_word_key(word: EditedWord) -> str:
    return " ".join(_match_tokens(word.word))


def _multi_folded_key(text: str) -> str:
    return " ".join(_match_tokens(_normalize_decimal_spaces(str(text))))


def _build_multi_replacement_index(
    replacements: Sequence[tuple[tuple[str, ...], str]],
) -> dict[str, list[tuple[tuple[str, ...], str]]]:
    index: dict[str, list[tuple[tuple[str, ...], str]]] = {}
    for key_tokens, value in replacements:
        if len(key_tokens) < 2:
            continue
        index.setdefault(key_tokens[0], []).append((key_tokens, value))
    for bucket in index.values():
        bucket.sort(key=lambda item: len(item[0]), reverse=True)
    return index


def _load_transcript_source(
    source: EditedTranscript | Path | str | JobState,
    *,
    which: Literal["edited", "source"] = "edited",
) -> EditedTranscript | None:
    """Resolve a transcript from an instance, job state or path.

    ``which="source"`` reads ``source_transcript_path`` and
    returns ``None`` when it is unset/missing (no exception);
    ``which="edited"`` keeps the historical fail-closed lookup.
    """
    if isinstance(source, EditedTranscript):
        return source
    if isinstance(source, JobState):
        job = source
        raw_path = job.source_transcript_path if which == "source" else job.edited_transcript_path
        if not raw_path:
            if which == "source":
                return None
            raise FileNotFoundError("transcript_not_found")
        target = Path(raw_path).expanduser()
        if not target.is_absolute():
            target = Path(job.project_dir).expanduser() / target
        if which == "source" and not target.is_file():
            return None
        return read_json_model(target, EditedTranscript)
    path = Path(source).expanduser()
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(raw, dict) and ("job_id" in raw or "edited_transcript_path" in raw):
        job = JobState.model_validate(raw)
        return _load_transcript_source(job, which=which)
    return EditedTranscript.model_validate(raw)


def locate_phrase(
    transcript: EditedTranscript | Path | str | JobState,
    query: str,
    *,
    near_sec: float | None = None,
    window_sec: float | None = None,
    max_matches: int = 5,
    min_score: float = 0.72,
    which: Literal["edited", "source"] = "edited",
) -> list[PhraseMatch]:
    """Locate a word/phrase in the transcript without guessing times.

    Exact folded matching runs first; fuzzy sliding windows
    (``SequenceMatcher``) fill the rest above ``min_score``. Word
    indices are global across the transcript. Returns ``[]`` when
    nothing clears ``min_score`` (never hallucinates timestamps).
    """
    query_tokens = _match_tokens(query)
    if not query_tokens:
        return []
    data = _load_transcript_source(transcript, which=which)
    if data is None:
        return []
    stream: list[tuple[str, int, EditedSentence, EditedWord]] = []
    global_index = 0
    for sentence in data.sentences:
        for word in sentence.words:
            for token in _match_tokens(word.word):
                stream.append((token, global_index, sentence, word))
            global_index += 1
    if not stream:
        return []
    stream_tokens = [item[0] for item in stream]
    width = len(query_tokens)

    def _build(start_pos: int, score: float) -> PhraseMatch:
        first_sentence, first = stream[start_pos][2], stream[start_pos][3]
        last = stream[start_pos + width - 1][3]
        matched_words: list[str] = []
        seen: set[int] = set()
        for pos in range(start_pos, start_pos + width):
            word_index = stream[pos][1]
            if word_index not in seen:
                seen.add(word_index)
                matched_words.append(stream[pos][3].word)
        return PhraseMatch(
            query=str(query),
            matched_text=" ".join(matched_words),
            start_sec=float(first.edited_start_sec),
            end_sec=float(last.edited_end_sec),
            source_start_sec=float(first.source_start_sec),
            source_end_sec=float(last.source_end_sec),
            sentence_id=int(first_sentence.id),
            word_start_index=stream[start_pos][1],
            word_end_index=stream[start_pos + width - 1][1],
            timing_source=str(getattr(first, "timing_source", "whisper") or "whisper"),
            score=round(float(score), 4),
        )

    joined_query = " ".join(query_tokens)
    matcher = SequenceMatcher(None, "", joined_query)
    scored: list[tuple[int, PhraseMatch]] = []
    for start_pos in range(0, len(stream_tokens) - width + 1):
        window = stream_tokens[start_pos : start_pos + width]
        if window == query_tokens:
            scored.append((start_pos, _build(start_pos, 1.0)))
            continue
        matcher.set_seq1(" ".join(window))
        if (
            matcher.real_quick_ratio() >= min_score
            and matcher.quick_ratio() >= min_score
        ):
            ratio = matcher.ratio()
            if ratio >= min_score:
                scored.append((start_pos, _build(start_pos, ratio)))
    # Greedy non-overlap selection: best scores claim their token
    # spans first so fuzzy neighbours of an exact hit do not echo.
    scored.sort(key=lambda item: (-item[1].score, item[0]))
    claimed: list[tuple[int, int]] = []
    matches: list[PhraseMatch] = []
    for start_pos, match in scored:
        span = (start_pos, start_pos + width)
        if any(span[0] < other_end and span[1] > other_start for other_start, other_end in claimed):
            continue
        claimed.append(span)
        matches.append(match)
    if near_sec is None:
        matches.sort(key=lambda m: (m.start_sec, m.end_sec))
    else:

        def _rank(m: PhraseMatch) -> tuple[int, float, float]:
            outside = 0
            if window_sec is not None and window_sec > 0:
                if not (near_sec - window_sec <= m.start_sec <= near_sec + window_sec):
                    outside = 1
            return (
                outside,
                abs(m.start_sec - float(near_sec)),
                m.start_sec,
            )

        matches.sort(key=_rank)
    return matches[: max(0, int(max_matches))]


def render_compact_script(
    transcript: EditedTranscript,
    *,
    include_sentence_times: bool = True,
) -> str:
    """Compact readable script: one line per sentence, no word times."""
    lines: list[str] = []
    for sentence in transcript.sentences:
        text = " ".join(" ".join(word.word.split()) for word in sentence.words).strip()
        if not text:
            text = " ".join(str(sentence.text or "").split())
        if not text:
            continue
        if include_sentence_times:
            total = int(float(sentence.edited_start_sec))
            stamp = f"[{total // 60:02d}:{total % 60:02d}]"
            lines.append(f"{stamp} {text}")
        else:
            lines.append(text)
    return "\n".join(lines)


_PUNCT_ONLY = {",", ".", ";", ":", "!", "?", "%"}
_DECIMAL_JOIN = re.compile(r"^([.,])(\d.*)$")
_LETTER_CHAR = r"[^\W\d_]"
_LEADING_HYPHEN_RE = re.compile(rf"^-(?={_LETTER_CHAR})")
_TRAILING_HYPHEN_RE = re.compile(rf"{_LETTER_CHAR}-$")
_BROKEN_HYPHEN_TEXT_RE = re.compile(
    rf"(?<={_LETTER_CHAR}) +-(?={_LETTER_CHAR})"
)
_BROKEN_HYPHEN_TEXT_REV_RE = re.compile(
    rf"(?<={_LETTER_CHAR})- +(?={_LETTER_CHAR})"
)


def _is_broken_hyphen_pair(prev_word: str, word: str) -> bool:
    if not prev_word or not word:
        return False
    if _LEADING_HYPHEN_RE.match(word):
        return True
    if _TRAILING_HYPHEN_RE.search(prev_word):
        return bool(re.match(_LETTER_CHAR, word[0]))
    return False


def _merge_broken_hyphen(prev_word: str, word: str) -> str:
    left = prev_word.rstrip("-")
    right = word.lstrip("-")
    return f"{left}-{right}"


def _glue_broken_hyphens_text(text: str) -> str:
    glued = _BROKEN_HYPHEN_TEXT_RE.sub("-", text)
    return _BROKEN_HYPHEN_TEXT_REV_RE.sub("-", glued)


def _clean_word_texts(
    words: list[EditedWord],
    replacements: dict[str, str],
) -> list[EditedWord]:
    """Glue broken decimals/punctuation/hyphens; timestamps preserved."""
    cleaned: list[EditedWord] = []
    for original in words:
        word = original.model_copy(deep=True)
        if word.word in replacements:
            word.word = replacements[word.word]
        folded_key = " ".join(_match_tokens(word.word))
        if folded_key in replacements:
            word.word = replacements[folded_key]
        word.word = re.sub(r" +([,.;:!?%])", r"\1", word.word).strip()
        if not word.word:
            continue
        if cleaned:
            prev = cleaned[-1]
            if _is_broken_hyphen_pair(prev.word, word.word):
                prev.word = _merge_broken_hyphen(prev.word, word.word)
                prev.edited_end_sec = word.edited_end_sec
                prev.source_end_sec = word.source_end_sec
                continue
            decimal = _DECIMAL_JOIN.match(word.word)
            if decimal and prev.word and prev.word[-1].isdigit():
                prev.word = prev.word + word.word
                prev.edited_end_sec = word.edited_end_sec
                prev.source_end_sec = word.source_end_sec
                continue
            if word.word in _PUNCT_ONLY:
                prev.word = prev.word + word.word
                prev.edited_end_sec = word.edited_end_sec
                prev.source_end_sec = word.source_end_sec
                continue
        cleaned.append(word)
    return cleaned


def _apply_glossary_terms(
    words: list[EditedWord],
    canonical_specs: Sequence[tuple[list[str], list[str]]],
) -> list[EditedWord]:
    """Rewrite folded matches to canonical glossary spellings."""
    folded_words = [_folded_word_key(word) for word in words]
    for canonical, folded_term in canonical_specs:
        width = len(folded_term)
        if not width:
            continue
        matched = False
        for start in range(0, len(words) - width + 1):
            if folded_words[start : start + width] == folded_term:
                if len(canonical) == width:
                    for offset, piece in enumerate(canonical):
                        words[start + offset].word = piece
                else:
                    words[start].word = " ".join(canonical)
                    for extra in words[start + 1 : start + width]:
                        extra.word = ""
                    words = [w for w in words if w.word]
                matched = True
                break
        if matched:
            folded_words = [_folded_word_key(word) for word in words]
            continue
        if width == 1 and len(canonical) == 1:
            _apply_fuzzy_glossary_token(words, folded_words, folded_term[0], canonical[0])
    return words


def _apply_fuzzy_glossary_token(
    words: list[EditedWord],
    folded_words: list[str],
    term_folded: str,
    canonical: str,
) -> None:
    if len(term_folded) < 4:
        return
    best_index: int | None = None
    best_ratio = 0.0
    second_ratio = 0.0
    for index, folded in enumerate(folded_words):
        if not folded or " " in folded:
            continue
        matcher = SequenceMatcher(None, term_folded, folded)
        if matcher.real_quick_ratio() < 0.82:
            continue
        if matcher.quick_ratio() < 0.82:
            continue
        ratio = matcher.ratio()
        if ratio > best_ratio:
            second_ratio = best_ratio
            best_ratio = ratio
            best_index = index
        elif ratio > second_ratio:
            second_ratio = ratio
    if best_index is not None and best_ratio >= 0.82 and best_ratio > second_ratio:
        words[best_index].word = canonical
        folded_words[best_index] = _folded_word_key(words[best_index])


def _apply_multi_word_replacements(
    words: list[EditedWord],
    replacements: (
        Sequence[tuple[tuple[str, ...], str]]
        | dict[str, list[tuple[tuple[str, ...], str]]]
    ),
) -> list[EditedWord]:
    """Apply multi-word replacements to word spans preserving timestamps."""
    if isinstance(replacements, dict):
        index = replacements
    else:
        index = _build_multi_replacement_index(replacements)
    if not index:
        return words
    result = words
    folded = [_multi_folded_key(word.word) for word in result]
    position = 0
    while position < len(result):
        bucket = index.get(folded[position])
        if not bucket:
            position += 1
            continue
        matched = False
        for key_tokens, value in bucket:
            width = len(key_tokens)
            if width < 2 or position + width > len(result):
                continue
            if tuple(folded[position : position + width]) != key_tokens:
                continue
            replacement = str(value).strip()
            pieces = replacement.split()
            if len(pieces) == width:
                for offset, piece in enumerate(pieces):
                    result[position + offset].word = piece
                    folded[position + offset] = _multi_folded_key(piece)
                position += width
            else:
                first = result[position]
                last = result[position + width - 1]
                first.word = replacement
                first.edited_end_sec = last.edited_end_sec
                first.source_end_sec = last.source_end_sec
                del result[position + 1 : position + width]
                del folded[position + 1 : position + width]
                folded[position] = _multi_folded_key(first.word)
                position += 1
            matched = True
            break
        if not matched:
            position += 1
    return result


def _replace_folded_phrases(
    text: str,
    replacements: list[tuple[tuple[str, ...], str]],
) -> str:
    """Accent/case-insensitive phrase replacement preserving separators."""
    if not text or not replacements:
        return text
    matches = list(_TEXT_TOKEN_RE.finditer(text))
    if not matches:
        return text
    folded = [" ".join(_match_tokens(match.group(0))) for match in matches]
    pieces: list[str] = []
    cursor = 0
    index = 0
    while index < len(matches):
        replaced = False
        for key_tokens, value in replacements:
            width = len(key_tokens)
            if index + width > len(matches):
                continue
            if tuple(folded[index : index + width]) != key_tokens:
                continue
            start = matches[index].start()
            end = matches[index + width - 1].end()
            pieces.append(text[cursor:start])
            pieces.append(str(value).strip())
            cursor = end
            index += width
            replaced = True
            break
        if not replaced:
            index += 1
    pieces.append(text[cursor:])
    return "".join(pieces)


def sanitize_transcript_text(
    transcript: EditedTranscript,
    *,
    glossary: Sequence[str] = (),
    replacements: dict[str, str] | None = None,
) -> EditedTranscript:
    """Fix broken decimals/punctuation and glossary spellings.

    Timestamps and sentence structure are preserved; only word and
    sentence texts change. Glossary matching is folded (accent/case
    insensitive) with a conservative fuzzy fallback for single
    tokens, rewriting matched words to the glossary spelling.
    """
    result = transcript.model_copy(deep=True)
    canonical_terms: list[list[str]] = []
    for term in glossary or ():
        parts = str(term).split()
        if parts:
            canonical_terms.append(parts)
    canonical_specs = [
        (canonical, _match_tokens(" ".join(canonical)))
        for canonical in canonical_terms
    ]
    folded_replacements: dict[str, str] = {}
    for key, value in (replacements or {}).items():
        tokens = _match_tokens(str(key))
        if tokens:
            folded_replacements[" ".join(tokens)] = str(value)
    single_replacements = {
        key: value for key, value in folded_replacements.items() if " " not in key
    }
    replacement_pairs = [
        (tuple(key.split()), value)
        for key, value in folded_replacements.items()
    ]
    all_replacements = sorted(
        replacement_pairs,
        key=lambda item: len(item[0]),
        reverse=True,
    )
    multi_replacements = [
        item for item in all_replacements if len(item[0]) > 1
    ]
    replacement_index = _build_multi_replacement_index(multi_replacements)
    for sentence in result.sentences:
        if sentence.words:
            sentence.words = _clean_word_texts(sentence.words, single_replacements)
            sentence.words = _apply_multi_word_replacements(
                sentence.words,
                replacement_index,
            )
            if canonical_specs:
                sentence.words = _apply_glossary_terms(
                    sentence.words,
                    canonical_specs,
                )
            sentence.text = " ".join(word.word for word in sentence.words)
        else:
            text = " ".join(str(sentence.text or "").split())
            text = re.sub(r" +([,.;:!?%])", r"\1", text)
            text = _glue_broken_hyphens_text(text)
            text = _replace_folded_phrases(text, all_replacements)
            for canonical, folded_term in canonical_specs:
                if folded_term:
                    text = _replace_folded_phrase(text, folded_term, canonical)
            sentence.text = text
    return result


def _replace_folded_phrase(
    text: str,
    folded_tokens: list[str],
    canonical: list[str],
) -> str:
    pattern = r"\b" + r"\s+".join(re.escape(token) for token in folded_tokens) + r"\b"
    return re.sub(pattern, " ".join(canonical), text, flags=re.IGNORECASE)
