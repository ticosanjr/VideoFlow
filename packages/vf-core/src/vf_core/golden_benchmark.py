"""Golden Set benchmark and offline HTML report for decup engine comparison."""

from __future__ import annotations

import html
import json
import math
import os
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contracts import (
    AudioEnvelope,
    DecupEngine,
    DecupProfile,
    EditedTranscript,
    JobState,
    read_json_model,
    write_json_atomic,
)
from .workspace import write_text_atomic

GoldenMode = Literal["explicit_golden", "auto_baseline"]
ReferenceMode = Literal["golden_file", "auto_baseline"]
CompositeStatus = Literal[
    "PASS", "PASS_COM_ALERTA_GOLDEN", "NEEDS_REVIEW", "FAIL"
]

_AUTO_BASELINE_NOISE_TOKENS = frozenset(
    {"hum", "uhm", "aham", "ahem", "eh", "ahn"}
)
_AUTO_BASELINE_EXCLUDED_FLAGS = frozenset(
    {
        "hallucination",
        "aborted",
        "stutter",
        "internal_stutter",
        "filler",
        "discarded",
        "dropped",
        "retake_dropped",
        "retake_removed",
    }
)
_AUTO_BASELINE_LOSS_RATES: dict[str, float] = {
    "conservative": 0.02,
    "balanced": 0.04,
    "aggressive": 0.06,
}
_AUTO_BASELINE_NATURAL_PAUSE_MS = 850
_SILENCE_THRESHOLD_MIN_DB = -55.0
_SILENCE_THRESHOLD_MAX_DB = -35.0
_SILENCE_THRESHOLD_MARGIN_DB = 6.0

_WORD_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)


def compute_composite_status(
    pipeline_ok: bool,
    golden_passed: Mapping[str, bool] | bool | Sequence[bool] = True,
    *,
    needs_review: bool = False,
) -> CompositeStatus:
    """Return PASS/PASS_COM_ALERTA_GOLDEN/NEEDS_REVIEW/FAIL for gates."""
    if needs_review:
        return "NEEDS_REVIEW"
    if not pipeline_ok:
        return "FAIL"
    if isinstance(golden_passed, Mapping):
        gates_ok = all(bool(value) for value in golden_passed.values())
    elif isinstance(golden_passed, (bool, int)):
        gates_ok = bool(golden_passed)
    else:
        gates_ok = all(bool(value) for value in golden_passed)
    return "PASS" if gates_ok else "PASS_COM_ALERTA_GOLDEN"


def _effective_max_residual_silence_ms(
    golden: GoldenReferenceSpec,
    reference_mode: ReferenceMode,
) -> int:
    base_limit = max(0, int(golden.max_residual_silence_ms))
    if reference_mode == "auto_baseline":
        return max(base_limit, _AUTO_BASELINE_NATURAL_PAUSE_MS)
    return base_limit


def _adaptive_silence_threshold_db(
    envelope: AudioEnvelope | None,
) -> float:
    noise_floor = (
        float(envelope.noise_floor_db)
        if envelope is not None
        else -55.0
    )
    if not math.isfinite(noise_floor):
        noise_floor = -55.0
    threshold = max(
        _SILENCE_THRESHOLD_MIN_DB,
        min(
            _SILENCE_THRESHOLD_MAX_DB,
            noise_floor + _SILENCE_THRESHOLD_MARGIN_DB,
        ),
    )
    return round(threshold, 3)


def _residual_silence_threshold_db(
    envelope: AudioEnvelope | None,
) -> float:
    """Match the decup_guards noise-floor gate without relaxing 600 ms."""
    adaptive = _adaptive_silence_threshold_db(envelope)
    return round(max(-42.0, adaptive), 3)

_METRIC_ROWS: tuple[tuple[str, str, str], ...] = (
    ("edited_duration_sec", "Duração editada (s)", "neutral"),
    ("source_duration_sec", "Duração fonte (s)", "neutral"),
    ("removed_sec", "Removido (s)", "neutral"),
    ("compression_pct", "Compressão (%)", "neutral"),
    ("clip_count", "Clipes", "neutral"),
    ("words_kept", "Palavras mantidas", "positive"),
    ("words_lost_count", "Palavras perdidas", "zero"),
    ("lost_words", "Palavras perdidas (alias)", "zero"),
    ("word_recall_pct", "Recall de palavras (%)", "recall"),
    ("retakes_remaining_count", "Retakes restantes", "zero"),
    ("residual_silences_gt_600ms", "Silêncios residuais >600ms", "neutral"),
    ("residual_silences_above_gate", "Silêncios residuais acima do gate", "zero"),
    ("silence_gate_threshold_ms", "Limiar do gate de silêncio (ms)", "neutral"),
    ("silence_gate_passed", "Gate de silêncio", "bool"),
    ("max_residual_silence_ms", "Maior silêncio residual (ms)", "silence"),
    ("max_silence_ms", "Maior silêncio (ms) (alias)", "silence"),
    ("elapsed_sec", "Tempo de execução (s)", "neutral"),
    ("score_total", "Score total (0-100)", "score"),
    ("kdenlive_valid", "Kdenlive válido", "bool"),
    ("reference_mode", "Modo de referência", "neutral"),
    ("failure_reasons", "Motivos de falha", "neutral"),
    ("passed", "Golden PASS", "bool"),
)


class GoldenReferenceSpec(BaseModel):
    """Reference expectations used to score one decup engine output."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    video_name: str
    expected_words: list[str]
    retake_phrases: list[str] = Field(default_factory=list)
    silence_threshold_db: float = -42.0
    max_residual_silence_ms: int = Field(default=600, ge=0)
    max_words_lost_conservative: int = Field(default=0, ge=0)
    max_words_lost_aggressive: int = Field(default=2, ge=0)


class DecupEngineMetrics(BaseModel):
    """Numeric benchmark metrics for one decup engine output."""

    model_config = ConfigDict(extra="forbid")

    engine: DecupEngine
    profile: DecupProfile = "balanced"
    elapsed_sec: float = 0.0
    source_duration_sec: float = 0.0
    edited_duration_sec: float = 0.0
    removed_sec: float = 0.0
    compression_pct: float = 0.0
    clip_count: int = 0
    words_kept: int = 0
    words_lost_count: int = 0
    words_lost_samples: list[str] = Field(default_factory=list)
    lost_word_samples: list[str] = Field(default_factory=list)
    lost_words: int = 0
    word_recall_pct: float = 100.0
    retakes_remaining_count: int = 0
    residual_silences_gt_600ms: int = 0
    residual_silences_above_gate: int = 0
    silence_gate_threshold_ms: int = 600
    silence_gate_passed: bool = True
    effective_silence_gate_ms: int = 600
    recipe_strict_silence_ms: int = 600
    max_residual_silence_ms: int = 0
    max_silence_ms: int = 0
    thresholds_used: dict[str, Any] = Field(default_factory=dict)
    kdenlive_valid: bool = False
    kdenlive_path: str = ""
    reference_mode: ReferenceMode = "golden_file"
    score_total: float = 0.0
    passed: bool = False
    failure_reasons: list[str] = Field(default_factory=list)
    ok: bool = True
    error_code: str = ""
    warnings: list[str] = Field(default_factory=list)
    kept_intervals_sec: list[tuple[float, float]] = Field(default_factory=list)
    cut_intervals_sec: list[tuple[float, float]] = Field(default_factory=list)
    silence_threshold_db: float | None = None


class DecupComparisonReport(BaseModel):
    """Full comparison report consumed by JSON artifacts and the HTML renderer."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    video_name: str = ""
    profile: DecupProfile = "balanced"
    golden_mode: GoldenMode = "auto_baseline"
    reference_mode: ReferenceMode = "auto_baseline"
    golden: GoldenReferenceSpec | None = None
    golden_reference_path: str = ""
    engines: dict[str, DecupEngineMetrics] = Field(default_factory=dict)
    winner: str = ""
    comparison: dict[str, Any] = Field(default_factory=dict)
    word_diff: list[dict[str, Any]] = Field(default_factory=list)
    word_diff_total: int = 0
    warnings: list[str] = Field(default_factory=list)
    execution_notes: dict[str, str] = Field(default_factory=dict)
    html_path: str = ""
    pipeline_ok: bool = True
    all_gates_passed: bool = True
    ok: bool = False
    ok_with_golden_alert: bool = False
    effective_silence_gate_ms: int = 600
    recipe_strict_silence_ms: int = 600
    golden_passed: dict[str, bool] = Field(default_factory=dict)
    golden_failure_reasons: dict[str, list[str]] = Field(
        default_factory=dict
    )
    silence_threshold_db: float | None = None
    composite_status: CompositeStatus = "PASS"

    @property
    def winner_suggested(self) -> str:
        return self.winner

    @property
    def golden_reference(self) -> GoldenReferenceSpec | None:
        return self.golden

    @property
    def metrics(self) -> dict[str, DecupEngineMetrics]:
        return self.engines

    @property
    def vf_cut(self) -> DecupEngineMetrics | None:
        return self.engines.get("vf_cut")

    @property
    def vf_decup(self) -> DecupEngineMetrics | None:
        return self.engines.get("vf_decup")


def normalize_text_words(text: str) -> list[str]:
    """NFKD-fold, lowercase and strip punctuation from free text."""
    raw = str(text or "")
    raw = re.sub(r"\s*-\s*", "-", raw)
    folded = unicodedata.normalize("NFKD", raw.casefold())
    stripped = "".join(
        character
        for character in folded
        if not unicodedata.combining(character)
    )
    return [match.group(0) for match in _WORD_RE.finditer(stripped)]


def normalize_words(value: str | Sequence[str] | None) -> list[str]:
    """Normalize a string or sequence of words/phrases into token list."""
    if value is None:
        return []
    if isinstance(value, str):
        return normalize_text_words(value)
    words: list[str] = []
    for item in value:
        words.extend(normalize_text_words(str(item)))
    return words


@dataclass
class _TranscriptBundle:
    tokens: list[str]
    raw_word_count: int
    sentences: list[dict[str, float]]
    edited_duration_sec: float
    source_video: str
    timed_tokens: list[float | None] = dataclass_field(default_factory=list)


def _as_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def _as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _transcript_from_model(transcript: EditedTranscript) -> _TranscriptBundle:
    tokens: list[str] = []
    timed_tokens: list[float | None] = []
    raw_word_count = 0
    sentences: list[dict[str, float]] = []
    for sentence in transcript.sentences:
        word_items = [word for word in sentence.words if str(word.word).strip()]
        sent_start = float(sentence.edited_start_sec)
        sent_end = float(sentence.edited_end_sec)
        if word_items:
            for word in word_items:
                normalized = normalize_text_words(word.word)
                tokens.extend(normalized)
                start = float(word.edited_start_sec)
                end = float(word.edited_end_sec)
                midpoint = (start + end) / 2.0
                timed_tokens.extend([midpoint] * len(normalized))
            raw_word_count += len(word_items)
        else:
            normalized = normalize_text_words(sentence.text)
            tokens.extend(normalized)
            raw_word_count += len(normalized)
            count = len(normalized)
            for index in range(count):
                fraction = (index + 0.5) / float(count)
                timed_tokens.append(
                    sent_start + (sent_end - sent_start) * fraction
                )
        sentences.append(
            {
                "edited_start_sec": sent_start,
                "edited_end_sec": sent_end,
                "source_start_sec": float(sentence.source_start_sec),
                "source_end_sec": float(sentence.source_end_sec),
            }
        )
    edited_duration = float(transcript.edited_duration_sec)
    if edited_duration <= 0.0 and sentences:
        edited_duration = max(
            float(sentence["edited_end_sec"]) for sentence in sentences
        )
    return _TranscriptBundle(
        tokens=tokens,
        raw_word_count=raw_word_count,
        sentences=sentences,
        edited_duration_sec=edited_duration,
        source_video=str(transcript.source_video or ""),
        timed_tokens=timed_tokens,
    )


def _read_json_file(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _transcript_bundle(value: Any) -> _TranscriptBundle | None:
    if value is None:
        return None
    if isinstance(value, _TranscriptBundle):
        return value
    if isinstance(value, EditedTranscript):
        return _transcript_from_model(value)
    if isinstance(value, Mapping):
        if "sentences" in value:
            try:
                return _transcript_from_model(
                    EditedTranscript.model_validate(dict(value))
                )
            except ValidationError:
                pass
        raw_tokens: list[str] = []
        if isinstance(value.get("tokens"), Sequence) and not isinstance(
            value.get("tokens"), (str, bytes)
        ):
            raw_tokens = normalize_words(value.get("tokens"))
        elif isinstance(value.get("words"), Sequence) and not isinstance(
            value.get("words"), (str, bytes)
        ):
            raw_tokens = normalize_words(value.get("words"))
        elif "text" in value:
            raw_tokens = normalize_text_words(str(value.get("text") or ""))
        if raw_tokens or "text" in value or "tokens" in value or "words" in value:
            return _TranscriptBundle(
                tokens=raw_tokens,
                raw_word_count=len(raw_tokens),
                sentences=[],
                edited_duration_sec=_as_float(value.get("edited_duration_sec")),
                source_video=str(value.get("source_video") or ""),
            )
        return None
    if isinstance(value, JobState):
        if value.edited_transcript_path:
            return _transcript_bundle(Path(value.edited_transcript_path))
        return None
    if isinstance(value, Path):
        if not value.is_file():
            return None
        try:
            return _transcript_bundle(_read_json_file(value))
        except (OSError, ValueError, json.JSONDecodeError):
            return None
    if isinstance(value, str):
        candidate = Path(value).expanduser()
        if candidate.is_file():
            return _transcript_bundle(candidate)
        stripped = value.strip()
        if stripped.startswith("{") or stripped.startswith("["):
            try:
                return _transcript_bundle(json.loads(stripped))
            except json.JSONDecodeError:
                pass
        tokens = normalize_text_words(value)
        return _TranscriptBundle(
            tokens=tokens,
            raw_word_count=len(tokens),
            sentences=[],
            edited_duration_sec=0.0,
            source_video="",
        )
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        items = list(value)
        if not items:
            return _TranscriptBundle([], 0, [], 0.0, "")
        if all(isinstance(item, str) for item in items):
            tokens = normalize_words(items)
            return _TranscriptBundle(tokens, len(tokens), [], 0.0, "")
        if all(isinstance(item, EditedTranscript) for item in items):
            merged_tokens: list[str] = []
            merged_sentences: list[dict[str, float]] = []
            raw_count = 0
            duration = 0.0
            source = ""
            for item in items:
                bundle = _transcript_from_model(item)
                merged_tokens.extend(bundle.tokens)
                merged_sentences.extend(bundle.sentences)
                raw_count += bundle.raw_word_count
                duration = max(duration, bundle.edited_duration_sec)
                source = source or bundle.source_video
            return _TranscriptBundle(
                tokens=merged_tokens,
                raw_word_count=raw_count,
                sentences=merged_sentences,
                edited_duration_sec=duration,
                source_video=source,
            )
    return None


def _envelope_model(value: Any) -> AudioEnvelope | None:
    if value is None:
        return None
    if isinstance(value, AudioEnvelope):
        return value
    if isinstance(value, Mapping):
        try:
            return AudioEnvelope.model_validate(dict(value))
        except ValidationError:
            return None
    if isinstance(value, (str, Path)):
        path = Path(value).expanduser()
        if not path.is_file():
            return None
        try:
            payload = _read_json_file(path)
        except (OSError, ValueError, json.JSONDecodeError):
            return None
        if isinstance(payload, Mapping):
            return _envelope_model(payload)
    return None


def golden_from_value(
    value: Any,
) -> GoldenReferenceSpec | None:
    """Load a ``GoldenReferenceSpec`` from a model, mapping or JSON path."""
    if value is None:
        return None
    if isinstance(value, GoldenReferenceSpec):
        return value
    if isinstance(value, Mapping):
        return GoldenReferenceSpec.model_validate(dict(value))
    if isinstance(value, (str, Path)):
        path = Path(value).expanduser()
        if path.is_file():
            try:
                payload = _read_json_file(path)
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                raise ValueError(f"invalid_golden_json: {exc}") from exc
            return GoldenReferenceSpec.model_validate(payload)
        text = str(value).strip()
        if text.startswith("{"):
            try:
                return GoldenReferenceSpec.model_validate(json.loads(text))
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid_golden_json: {exc}") from exc
        raise FileNotFoundError(f"golden_reference_not_found: {path}")
    raise ValueError("invalid_golden_reference")


def _lcs_matched_indices(expected: Sequence[str], kept: Sequence[str]) -> set[int]:
    matcher = SequenceMatcher(None, expected, kept, autojunk=False)
    matched: set[int] = set()
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            matched.add(block.a + offset)
    return matched


def _retake_phrase_positions(
    expected: Sequence[str],
    retake_phrases: Sequence[str],
) -> set[int]:
    positions: set[int] = set()
    for phrase in retake_phrases:
        pattern = normalize_words(phrase)
        if not pattern or len(pattern) > len(expected):
            continue
        width = len(pattern)
        for index in range(0, len(expected) - width + 1):
            if list(expected[index : index + width]) == pattern:
                positions.update(range(index, index + width))
    return positions


def _retake_count(tokens: Sequence[str], retake_phrases: Sequence[str]) -> int:
    total = 0
    for phrase in retake_phrases:
        pattern = normalize_words(phrase)
        if not pattern or len(pattern) > len(tokens):
            continue
        width = len(pattern)
        for index in range(0, len(tokens) - width + 1):
            if list(tokens[index : index + width]) == pattern:
                total += 1
    return total


_GOLDEN_PARAPHRASE_WINDOW_SEC = 20.0


def _lcs_matched_pairs(
    expected: Sequence[str],
    kept: Sequence[str],
) -> dict[int, int]:
    pairs: dict[int, int] = {}
    matcher = SequenceMatcher(None, expected, kept, autojunk=False)
    for block in matcher.get_matching_blocks():
        for offset in range(block.size):
            pairs[block.a + offset] = block.b + offset
    return pairs


def _token_form_matches(left: str, right: str) -> bool:
    """Match normalized forms or a shared lemma/prefix >= 5 characters."""
    if not left or not right:
        return False
    if left == right:
        return True
    if len(left) < 5 or len(right) < 5:
        return False
    if left.startswith(right) or right.startswith(left):
        return True
    if any(character.isdigit() for character in left + right):
        return False
    shared = 0
    for left_char, right_char in zip(left, right, strict=False):
        if left_char != right_char:
            break
        shared += 1
    if shared < 5:
        return False
    return (
        len(left) - shared <= 3
        and len(right) - shared <= 3
    )


def _bundle_token_times(
    bundle: _TranscriptBundle | None,
    kept_tokens: Sequence[str],
) -> list[float | None]:
    if bundle is None:
        return [None] * len(kept_tokens)
    if len(bundle.timed_tokens) == len(kept_tokens):
        return list(bundle.timed_tokens)
    if not kept_tokens:
        return []
    duration = float(bundle.edited_duration_sec or 0.0)
    if duration <= 0.0 and bundle.sentences:
        duration = max(
            float(sentence.get("edited_end_sec") or 0.0)
            for sentence in bundle.sentences
        )
    if duration <= 0.0:
        return [None] * len(kept_tokens)
    count = len(kept_tokens)
    return [
        duration * (index + 0.5) / float(count)
        for index in range(count)
    ]


def _expected_token_times(
    expected: Sequence[str],
    matched_pairs: Mapping[int, int],
    kept_times: Sequence[float | None],
    edited_duration_sec: float,
) -> list[float | None]:
    anchors = [
        (expected_index, kept_times[kept_index])
        for expected_index, kept_index in matched_pairs.items()
        if 0 <= kept_index < len(kept_times)
        and kept_times[kept_index] is not None
    ]
    anchors.sort(key=lambda item: item[0])
    result: list[float | None] = []
    for index in range(len(expected)):
        matched_kept = matched_pairs.get(index)
        if (
            matched_kept is not None
            and 0 <= matched_kept < len(kept_times)
            and kept_times[matched_kept] is not None
        ):
            result.append(kept_times[matched_kept])
            continue
        previous = [
            (anchor_index, anchor_time)
            for anchor_index, anchor_time in anchors
            if anchor_index < index and anchor_time is not None
        ]
        following = [
            (anchor_index, anchor_time)
            for anchor_index, anchor_time in anchors
            if anchor_index > index and anchor_time is not None
        ]
        if previous and following:
            left_index, left_time = previous[-1]
            right_index, right_time = following[0]
            assert left_time is not None and right_time is not None
            span = max(1, right_index - left_index)
            fraction = (index - left_index) / float(span)
            result.append(left_time + (right_time - left_time) * fraction)
        elif previous:
            left_index, left_time = previous[-1]
            # Keep the closest anchored instant; the ±20 s window still
            # governs whether a kept form is considered covered.
            result.append(left_time)
        elif following:
            _right_index, right_time = following[0]
            result.append(right_time)
        elif edited_duration_sec > 0.0 and expected:
            result.append(
                edited_duration_sec
                * (index + 0.5)
                / float(len(expected))
            )
        else:
            result.append(None)
    return result


def _covered_unmatched_indices(
    expected: Sequence[str],
    kept_tokens: Sequence[str],
    bundle: _TranscriptBundle | None,
    matched_pairs: Mapping[int, int],
    *,
    edited_duration_sec: float,
) -> set[int]:
    """Unmatched expected terms covered by a retake/paraphrase nearby.

    A missing expected token whose normalized form (or a lemma/prefix of
    >=5 chars) appears in the edited timeline within ±20 s counts as
    covered. Truly deleted unique speech has no kept form and stays
    counted in ``lost_words`` (fail-closed).
    """
    if not expected or not kept_tokens:
        return set()
    kept_times = _bundle_token_times(bundle, kept_tokens)
    expected_times = _expected_token_times(
        expected,
        matched_pairs,
        kept_times,
        edited_duration_sec,
    )
    covered: set[int] = set()
    for index, token in enumerate(expected):
        if index in matched_pairs:
            continue
        expected_time = expected_times[index]
        for kept_index, kept_token in enumerate(kept_tokens):
            if not _token_form_matches(token, kept_token):
                continue
            kept_time = (
                kept_times[kept_index]
                if kept_index < len(kept_times)
                else None
            )
            if expected_time is None or kept_time is None:
                covered.add(index)
                break
            if (
                abs(float(kept_time) - float(expected_time))
                <= _GOLDEN_PARAPHRASE_WINDOW_SEC + 1e-9
            ):
                covered.add(index)
                break
    return covered


def _detect_residual_silences(
    rms_db: Sequence[float],
    *,
    hop_ms: int,
    threshold_db: float,
    max_residual_silence_ms: int,
    inclusive_limit: bool = True,
) -> tuple[int, int, bool]:
    if not rms_db:
        return 0, 0, True
    hop = max(1, int(hop_ms))
    limit_ms = max(0, int(max_residual_silence_ms))
    longest_ms = 0
    count = 0
    current = 0
    for raw_value in [*rms_db, threshold_db + 1.0]:
        value = _as_float(raw_value, threshold_db + 1.0)
        if value < threshold_db:
            current += 1
            continue
        if current > 0:
            duration_ms = current * hop
            longest_ms = max(longest_ms, duration_ms)
            exceeds_limit = (
                duration_ms >= limit_ms
                if inclusive_limit
                else duration_ms > limit_ms
            )
            if exceeds_limit and limit_ms > 0:
                count += 1
            elif limit_ms == 0:
                count += 1
            current = 0
    return count, longest_ms, False


def _merge_intervals(
    intervals: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    cleaned = sorted(
        (float(start), float(end))
        for start, end in intervals
        if float(end) > float(start)
    )
    merged: list[tuple[float, float]] = []
    for start, end in cleaned:
        if not merged or start > merged[-1][1] + 1e-9:
            merged.append((start, end))
            continue
        previous_start, previous_end = merged[-1]
        merged[-1] = (previous_start, max(previous_end, end))
    return merged


def _complement_intervals(
    kept: Sequence[tuple[float, float]],
    total: float,
) -> list[tuple[float, float]]:
    if total <= 0.0:
        return []
    cuts: list[tuple[float, float]] = []
    cursor = 0.0
    for start, end in _merge_intervals(kept):
        bounded_start = max(0.0, min(start, total))
        bounded_end = max(0.0, min(end, total))
        if bounded_start > cursor + 1e-9:
            cuts.append((round(cursor, 6), round(bounded_start, 6)))
        cursor = max(cursor, bounded_end)
    if cursor < total - 1e-9:
        cuts.append((round(cursor, 6), round(total, 6)))
    return cuts


def _kept_intervals_from_bundle(
    bundle: _TranscriptBundle | None,
    *,
    fallback_total: float,
) -> list[tuple[float, float]]:
    if bundle is None:
        return []
    raw: list[tuple[float, float]] = []
    for sentence in bundle.sentences:
        start = _as_float(sentence.get("source_start_sec"))
        end = _as_float(sentence.get("source_end_sec"))
        if end <= start:
            start = _as_float(sentence.get("edited_start_sec"))
            end = _as_float(sentence.get("edited_end_sec"))
        if end > start:
            raw.append((start, end))
    if not raw and bundle.tokens and fallback_total > 0.0:
        raw.append((0.0, fallback_total))
    return _merge_intervals(raw)


def _max_words_lost_for_profile(
    golden: GoldenReferenceSpec,
    profile: DecupProfile,
    *,
    reference_mode: ReferenceMode = "golden_file",
) -> int:
    if reference_mode == "auto_baseline":
        total_expected = len(normalize_words(golden.expected_words))
        rate = _AUTO_BASELINE_LOSS_RATES.get(profile, 0.04)
        return max(5, int(round(total_expected * rate)))
    if profile == "conservative":
        return int(golden.max_words_lost_conservative)
    if profile == "aggressive":
        return int(golden.max_words_lost_aggressive)
    low = int(golden.max_words_lost_conservative)
    high = int(golden.max_words_lost_aggressive)
    if high < low:
        high = low
    return low + (high - low) // 2


def _score_for_profile(
    *,
    profile: DecupProfile,
    golden: GoldenReferenceSpec,
    word_recall_pct: float,
    words_lost_count: int,
    residual_silences: int,
    max_residual_silence_ms: int,
    compression_pct: float,
    retakes_remaining: int,
    max_residual_silence_limit_ms: int | None = None,
) -> float:
    silence_limit_ms = (
        int(max_residual_silence_limit_ms)
        if max_residual_silence_limit_ms is not None
        else int(golden.max_residual_silence_ms)
    )
    silence_penalty = (
        residual_silences * 35.0
        + max(0.0, float(max_residual_silence_ms - silence_limit_ms))
        / 10.0
    )
    silence_score = max(0.0, 100.0 - silence_penalty)
    pace_score = 100.0 * min(
        1.0,
        max(0.0, float(compression_pct)) / 45.0,
    )
    retake_penalty = min(30.0, float(retakes_remaining) * 10.0)
    if profile == "conservative":
        word_score = (
            0.5 * word_recall_pct
            + 0.5 * max(0.0, 100.0 - float(words_lost_count) * 50.0)
        )
        score = (
            0.85 * word_score
            + 0.10 * silence_score
            + 0.05 * pace_score
            - retake_penalty * 1.2
            - float(words_lost_count) * 10.0
        )
    elif profile == "aggressive":
        word_score = (
            0.6 * word_recall_pct
            + 0.4 * max(0.0, 100.0 - float(words_lost_count) * 20.0)
        )
        score = (
            0.50 * word_score
            + 0.25 * silence_score
            + 0.25 * pace_score
            - retake_penalty
        )
    else:
        word_score = (
            0.55 * word_recall_pct
            + 0.45 * max(0.0, 100.0 - float(words_lost_count) * 30.0)
        )
        score = (
            0.65 * word_score
            + 0.20 * silence_score
            + 0.15 * pace_score
            - retake_penalty
        )
    return round(max(0.0, min(100.0, score)), 3)


def _build_metrics(
    *,
    engine: DecupEngine,
    profile: DecupProfile,
    golden: GoldenReferenceSpec,
    bundle: _TranscriptBundle | None,
    envelope: AudioEnvelope | None,
    source_duration_sec: float | None,
    edited_duration_sec: float | None,
    elapsed_sec: float | None,
    clip_count: int | None,
    words_kept: int | None,
    kdenlive_valid: bool,
    kdenlive_path: str,
    ok: bool,
    error_code: str,
    reference_mode: ReferenceMode = "golden_file",
) -> DecupEngineMetrics:
    warnings: list[str] = []
    expected = normalize_words(golden.expected_words)
    kept_tokens = list(bundle.tokens) if bundle is not None else []
    matched_pairs = _lcs_matched_pairs(expected, kept_tokens)
    matched_indices = set(matched_pairs)
    retake_positions = _retake_phrase_positions(
        expected,
        golden.retake_phrases,
    )
    edited = (
        float(edited_duration_sec)
        if edited_duration_sec is not None
        else float(bundle.edited_duration_sec if bundle else 0.0)
    )
    if edited < 0.0:
        edited = 0.0
    paraphrase_covered = _covered_unmatched_indices(
        expected,
        kept_tokens,
        bundle,
        matched_pairs,
        edited_duration_sec=edited,
    )
    lost_samples = [
        expected[index]
        for index in range(len(expected))
        if index not in matched_indices
        and index not in retake_positions
        and index not in paraphrase_covered
    ]
    words_lost = len(lost_samples)
    recall = (
        round(100.0 * (len(expected) - words_lost) / len(expected), 3)
        if expected
        else 100.0
    )
    if bundle is None:
        warnings.append("transcript_missing")
    retakes = _retake_count(kept_tokens, golden.retake_phrases)
    source = (
        float(source_duration_sec)
        if source_duration_sec is not None and float(source_duration_sec) > 0.0
        else 0.0
    )
    if source <= 0.0 and bundle is not None:
        source_candidates = [
            _as_float(sentence.get("source_end_sec"))
            for sentence in bundle.sentences
        ]
        source = max([edited, *source_candidates, 0.0])
    if source <= 0.0:
        source = edited
    removed = max(0.0, source - edited)
    compression = round(100.0 * removed / source, 3) if source > 0.0 else 0.0
    residual_silence_limit_ms = _effective_max_residual_silence_ms(
        golden,
        reference_mode,
    )
    if envelope is None or not envelope.rms_db_10ms:
        warnings.append("envelope_missing")
        residual_gt_600_count, max_residual_ms = 0, 0
        residual_above_gate = 0
    else:
        detection_threshold_db = _residual_silence_threshold_db(
            envelope,
        )
        residual_gt_600_count, max_residual_ms, _missing = (
            _detect_residual_silences(
                envelope.rms_db_10ms,
                hop_ms=int(envelope.hop_ms or 10),
                threshold_db=detection_threshold_db,
                max_residual_silence_ms=600,
                inclusive_limit=False,
            )
        )
        residual_above_gate, _gate_longest, _gate_missing = (
            _detect_residual_silences(
                envelope.rms_db_10ms,
                hop_ms=int(envelope.hop_ms or 10),
                threshold_db=detection_threshold_db,
                max_residual_silence_ms=residual_silence_limit_ms,
                inclusive_limit=reference_mode == "golden_file",
            )
        )
    silence_gate_passed = bool(
        residual_above_gate == 0
        and max_residual_ms <= residual_silence_limit_ms
    )
    kept_intervals = _kept_intervals_from_bundle(
        bundle,
        fallback_total=max(edited, source),
    )
    cut_intervals = _complement_intervals(
        kept_intervals,
        max(source, edited),
    )
    default_words_kept = (
        int(bundle.raw_word_count) if bundle is not None else 0
    )
    final_words_kept = (
        int(words_kept)
        if words_kept is not None and int(words_kept) >= 0
        else default_words_kept
    )
    default_clips = (
        len(bundle.sentences)
        if bundle is not None and bundle.sentences
        else len(kept_intervals)
    )
    final_clips = int(clip_count) if clip_count is not None else default_clips
    if not ok:
        warnings.append("engine_failed")
    score = (
        0.0
        if not ok
        else _score_for_profile(
            profile=profile,
            golden=golden,
            word_recall_pct=recall,
            words_lost_count=words_lost,
            residual_silences=residual_above_gate,
            max_residual_silence_ms=max_residual_ms,
            compression_pct=compression,
            retakes_remaining=retakes,
            max_residual_silence_limit_ms=residual_silence_limit_ms,
        )
    )
    max_lost = _max_words_lost_for_profile(
        golden,
        profile,
        reference_mode=reference_mode,
    )
    failure_reasons: list[str] = []
    if not ok:
        failure_reasons.append(f"engine_error={error_code or 'failed'}")
    if not kdenlive_valid:
        failure_reasons.append("kdenlive_invalid")
    if edited <= 0.0:
        failure_reasons.append("edited_duration_invalid")
    if words_lost > max_lost:
        failure_reasons.append(f"lost_words={words_lost}")
    if retakes > 0:
        failure_reasons.append(f"retakes_remaining={retakes}")
    if residual_above_gate > 0:
        if residual_gt_600_count > 0:
            failure_reasons.append(
                f"residual_silences_gt_600ms={residual_gt_600_count}"
            )
        else:
            failure_reasons.append(
                f"residual_silences_above_gate={residual_above_gate}"
            )
    if max_residual_ms > residual_silence_limit_ms:
        failure_reasons.append(f"max_silence_ms={max_residual_ms}")
    thresholds_used = {
        "profile": profile,
        "reference_mode": reference_mode,
        "max_words_lost": max_lost,
        "max_silence_ms": residual_silence_limit_ms,
        "effective_silence_gate_ms": residual_silence_limit_ms,
        "recipe_strict_silence_ms": max(
            0, int(golden.max_residual_silence_ms)
        ),
        "silence_threshold_db": float(golden.silence_threshold_db),
    }
    passed = bool(
        ok
        and kdenlive_valid
        and edited > 0.0
        and words_lost <= max_lost
        and retakes == 0
        and silence_gate_passed
    )
    if not ok:
        passed = False
        score = 0.0
    if passed:
        failure_reasons = []
    return DecupEngineMetrics(
        engine=engine,
        profile=profile,
        elapsed_sec=round(_as_float(elapsed_sec), 3),
        source_duration_sec=round(source, 6),
        edited_duration_sec=round(edited, 6),
        removed_sec=round(removed, 3),
        compression_pct=round(compression, 3),
        clip_count=max(0, final_clips),
        words_kept=max(0, final_words_kept),
        words_lost_count=words_lost,
        words_lost_samples=lost_samples[:20],
        lost_word_samples=lost_samples[:15],
        lost_words=words_lost,
        word_recall_pct=recall,
        retakes_remaining_count=retakes,
        residual_silences_gt_600ms=residual_gt_600_count,
        residual_silences_above_gate=residual_above_gate,
        silence_gate_threshold_ms=residual_silence_limit_ms,
        silence_gate_passed=silence_gate_passed,
        effective_silence_gate_ms=residual_silence_limit_ms,
        recipe_strict_silence_ms=max(
            0, int(golden.max_residual_silence_ms)
        ),
        max_residual_silence_ms=max_residual_ms,
        max_silence_ms=max_residual_ms,
        thresholds_used=thresholds_used,
        kdenlive_valid=bool(kdenlive_valid) if ok else False,
        kdenlive_path=str(kdenlive_path or ""),
        reference_mode=reference_mode,
        score_total=score,
        passed=passed,
        failure_reasons=failure_reasons,
        ok=bool(ok),
        error_code=str(error_code or ""),
        warnings=warnings,
        kept_intervals_sec=kept_intervals,
        cut_intervals_sec=cut_intervals,
        silence_threshold_db=float(golden.silence_threshold_db),
    )


def _looks_golden(value: Any) -> bool:
    if isinstance(value, GoldenReferenceSpec):
        return True
    if isinstance(value, Mapping):
        return "expected_words" in value and "video_name" in value
    if isinstance(value, (str, Path)):
        path = Path(value).expanduser()
        if path.is_file():
            try:
                payload = _read_json_file(path)
            except (OSError, ValueError, json.JSONDecodeError):
                return False
            return isinstance(payload, Mapping) and _looks_golden(payload)
    return False


def _looks_envelope(value: Any) -> bool:
    if isinstance(value, AudioEnvelope):
        return True
    if isinstance(value, Mapping):
        return "rms_db_10ms" in value or "noise_floor_db" in value
    if isinstance(value, (str, Path)):
        path = Path(value).expanduser()
        if path.is_file():
            try:
                payload = _read_json_file(path)
            except (OSError, ValueError, json.JSONDecodeError):
                return False
            return isinstance(payload, Mapping) and _looks_envelope(payload)
    return False


def _looks_engine_result(value: Any) -> bool:
    if isinstance(value, DecupEngineMetrics):
        return True
    if not isinstance(value, Mapping):
        return False
    keys = set(value)
    if keys.intersection({"sentences", "expected_words"}):
        return False
    if keys.intersection(
        {
            "edited_transcript_path",
            "audio_envelope_path",
            "job_state_path",
            "metrics",
            "transcript",
            "edited_transcript",
            "envelope",
            "audio_envelope",
        }
    ):
        return True
    return bool({"ok", "engine"}.intersection(keys) and "kdenlive_valid" in keys)


def evaluate_decup_against_golden(
    transcript: Any = None,
    golden: Any = None,
    envelope: Any = None,
    *,
    profile: DecupProfile = "balanced",
    engine: DecupEngine = "vf_cut",
    source_duration_sec: float | None = None,
    edited_duration_sec: float | None = None,
    elapsed_sec: float | None = None,
    clip_count: int | None = None,
    words_kept: int | None = None,
    kdenlive_valid: bool = True,
    kdenlive_path: str = "",
    ok: bool = True,
    error_code: str = "",
    engine_result: Mapping[str, Any] | None = None,
    reference_mode: ReferenceMode = "golden_file",
) -> DecupEngineMetrics:
    """Evaluate one engine transcript/envelope against ``GoldenReferenceSpec``."""
    engine_data: dict[str, Any] = dict(engine_result or {})
    if _looks_engine_result(transcript) or (
        isinstance(transcript, Mapping)
        and not _looks_golden(transcript)
        and not _looks_envelope(transcript)
        and bool(
            {
                "transcript",
                "edited_transcript",
                "edited_transcript_path",
                "job_state_path",
            }.intersection(transcript)
        )
    ):
        engine_data = {**dict(transcript), **engine_data}
        transcript = None
    if _looks_golden(transcript) and not _looks_golden(golden):
        transcript, golden = golden, transcript
    if _looks_envelope(transcript) and not _looks_envelope(golden):
        transcript, golden = golden, transcript
    if _looks_envelope(golden) and not _looks_envelope(envelope):
        golden, envelope = envelope, golden
    if _looks_golden(envelope) and not _looks_golden(golden):
        golden, envelope = envelope, golden
    if (
        isinstance(transcript, Mapping)
        and not _looks_golden(transcript)
        and not _looks_envelope(transcript)
        and bool(
            {"transcript", "edited_transcript", "edited_transcript_path"}
            .intersection(transcript)
        )
    ):
        engine_data = {**dict(transcript), **engine_data}
        transcript = None

    engine_nested = engine_data.get("metrics")
    nested = dict(engine_nested) if isinstance(engine_nested, Mapping) else {}
    if transcript is None:
        transcript = engine_data.get("transcript")
        if transcript is None:
            transcript = engine_data.get("edited_transcript")
        if transcript is None:
            transcript = engine_data.get("edited_transcript_path")
        if transcript is None and engine_data.get("job_state_path"):
            job_path = Path(str(engine_data["job_state_path"])).expanduser()
            if job_path.is_file():
                try:
                    job = read_json_model(job_path, JobState)
                    transcript = job.edited_transcript_path or None
                except (OSError, ValueError, ValidationError):
                    transcript = None
    if envelope is None:
        envelope = engine_data.get("envelope")
        if envelope is None:
            envelope = engine_data.get("audio_envelope")
        if envelope is None:
            envelope = engine_data.get("audio_envelope_path")
        if envelope is None and engine_data.get("job_state_path"):
            job_path = Path(str(engine_data["job_state_path"])).expanduser()
            if job_path.is_file():
                try:
                    job = read_json_model(job_path, JobState)
                    envelope = job.audio_envelope_path or None
                except (OSError, ValueError, ValidationError):
                    envelope = None
    if golden is None:
        raise ValueError("golden_reference_required")
    golden_model = golden_from_value(golden)
    if golden_model is None:
        raise ValueError("golden_reference_required")
    bundle = _transcript_bundle(transcript)
    envelope_model = _envelope_model(envelope)
    ok_value = ok and engine_data.get("ok", True) is not False
    if engine_data.get("status") == "failed":
        ok_value = False
    error_value = str(
        error_code
        or engine_data.get("error_code")
        or engine_data.get("code")
        or ""
    )
    def _pick(name: str, nested_name: str = "") -> Any:
        if name in engine_data and engine_data.get(name) is not None:
            return engine_data.get(name)
        if nested_name and nested_name in engine_data and engine_data.get(nested_name) is not None:
            return engine_data.get(nested_name)
        if nested_name and nested.get(nested_name) is not None:
            return nested.get(nested_name)
        if name in nested and nested.get(name) is not None:
            return nested.get(name)
        return None

    edited_value = edited_duration_sec
    if edited_value is None:
        raw_edited = _pick("edited_duration_sec", "edited_duration_sec")
        edited_value = _as_float(raw_edited) if raw_edited is not None else None
    elapsed_value = elapsed_sec
    if elapsed_value is None:
        raw_elapsed = _pick("elapsed_sec", "elapsed_sec")
        elapsed_value = _as_float(raw_elapsed) if raw_elapsed is not None else 0.0
    clips_value = clip_count
    if clips_value is None:
        raw_clips = _pick("clip_count", "segment_count")
        clips_value = _as_int(raw_clips) if raw_clips is not None else None
    kept_value = words_kept
    if kept_value is None:
        raw_kept = _pick("words_kept", "kept_word_count")
        kept_value = _as_int(raw_kept) if raw_kept is not None else None
    kdenlive_value = kdenlive_valid
    raw_valid = _pick("kdenlive_valid")
    if raw_valid is not None and isinstance(raw_valid, (bool, int, float)):
        kdenlive_value = bool(raw_valid)
    kdenlive_path_value = str(kdenlive_path or engine_data.get("kdenlive_path") or "")
    source_value = source_duration_sec
    if source_value is None:
        raw_source = _pick("source_duration_sec")
        source_value = _as_float(raw_source) if raw_source is not None else None
    engine_name = engine
    raw_engine = engine_data.get("engine")
    if raw_engine in ("vf_cut", "vf_decup"):
        engine_name = raw_engine  # type: ignore[assignment]
    return _build_metrics(
        engine=engine_name,
        profile=profile,
        golden=golden_model,
        bundle=bundle,
        envelope=envelope_model,
        source_duration_sec=source_value,
        edited_duration_sec=edited_value,
        elapsed_sec=elapsed_value,
        clip_count=clips_value,
        words_kept=kept_value,
        kdenlive_valid=kdenlive_value,
        kdenlive_path=kdenlive_path_value,
        ok=ok_value,
        error_code=error_value,
        reference_mode=reference_mode,
    )


def _flag_set(value: Any) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        raw_items: Sequence[Any] = [value]
    elif isinstance(value, (list, tuple, set, frozenset)):
        raw_items = list(value)
    else:
        return set()
    flags: set[str] = set()
    for item in raw_items:
        text = str(item or "").strip().casefold().replace("-", "_")
        if text:
            flags.add(text)
    return flags


def _has_auto_baseline_excluded_flag(value: Any) -> bool:
    for flag in _flag_set(value):
        if flag in _AUTO_BASELINE_EXCLUDED_FLAGS:
            return True
        if any(
            fragment in flag
            for fragment in (
                "abort",
                "stutter",
                "hallucin",
                "discard",
                "dropped",
                "retake_dropped",
                "retake_removed",
            )
        ):
            return True
    return False


def _raw_item_drop_reason_excluded(item: object) -> bool:
    reason_raw = (
        item.get("drop_reason")
        or item.get("removal_reason")
        or item.get("discard_reason")
        if isinstance(item, Mapping)
        else getattr(item, "drop_reason", None)
        or getattr(item, "removal_reason", None)
        or getattr(item, "discard_reason", None)
    )
    reason = str(reason_raw or "").strip().casefold()
    if not reason:
        return False
    return any(
        token in reason
        for token in (
            "abort",
            "discard",
            "dropped",
            "filler",
            "hallucin",
            "retake",
            "stutter",
        )
    )


def _raw_item_flag_excluded(item: object) -> bool:
    if isinstance(item, Mapping):
        for key in ("flags", "flag"):
            if _has_auto_baseline_excluded_flag(item.get(key)):
                return True
        for key in (
            "aborted",
            "stutter",
            "hallucination",
            "dropped",
            "discarded",
            "removed",
        ):
            if item.get(key) is True:
                return True
        if item.get("kept") is False:
            return True
        return _raw_item_drop_reason_excluded(item)
    for key in ("flags", "flag"):
        if _has_auto_baseline_excluded_flag(getattr(item, key, None)):
            return True
    if any(
        getattr(item, key, False) is True
        for key in (
            "aborted",
            "stutter",
            "hallucination",
            "dropped",
            "discarded",
            "removed",
        )
    ):
        return True
    if getattr(item, "kept", True) is False:
        return True
    return _raw_item_drop_reason_excluded(item)


def _raw_item_retake_group(item: object) -> int | None:
    raw = (
        item.get("retake_group")
        if isinstance(item, Mapping)
        else getattr(item, "retake_group", None)
    )
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    return raw


def _clean_auto_baseline_tokens(tokens: Sequence[str]) -> list[str]:
    cleaned: list[str] = []
    for token in tokens:
        normalized = str(token or "").strip()
        if (
            not normalized
            or normalized in _AUTO_BASELINE_NOISE_TOKENS
            or normalized.isdigit()
        ):
            continue
        cleaned.append(normalized)
    return cleaned


def _raw_word_text(word: object) -> str:
    if isinstance(word, Mapping):
        return str(word.get("word") or word.get("text") or "")
    return str(
        getattr(word, "word", None)
        or getattr(word, "text", None)
        or ""
    )


def _raw_words_tokens(
    container: object,
    *,
    filter_noise: bool = True,
) -> list[str] | None:
    raw_words = (
        container.get("words")
        if isinstance(container, Mapping)
        else getattr(container, "words", None)
    )
    if not isinstance(raw_words, Sequence) or isinstance(
        raw_words, (str, bytes)
    ):
        return None
    tokens: list[str] = []
    saw_words = False
    for word in raw_words:
        if filter_noise and _raw_item_flag_excluded(word):
            saw_words = True
            continue
        text = _raw_word_text(word)
        if not text.strip():
            continue
        saw_words = True
        tokens.extend(normalize_text_words(text))
    return tokens if saw_words else None


def _tokens_from_raw_transcript(
    value: Any,
    *,
    filter_noise: bool = True,
    skip_marked_removed: bool = False,
) -> list[str] | None:
    def finish(tokens: Sequence[str]) -> list[str]:
        return (
            _clean_auto_baseline_tokens(tokens)
            if filter_noise
            else list(tokens)
        )

    skip_flagged = bool(filter_noise or skip_marked_removed)

    if value is None:
        return None
    if isinstance(value, EditedTranscript):
        bundle = _transcript_from_model(value)
        return finish(bundle.tokens)
    if isinstance(value, _TranscriptBundle):
        return finish(value.tokens)
    if isinstance(value, Mapping):
        for key in (
            "transcript",
            "edited_transcript",
            "edited_transcript_path",
        ):
            nested = value.get(key)
            if nested is None:
                continue
            tokens = _tokens_from_raw_transcript(
                nested,
                filter_noise=filter_noise,
                skip_marked_removed=skip_marked_removed,
            )
            if tokens is not None:
                return tokens
        job_raw = value.get("job_state_path")
        if job_raw:
            job_path = Path(str(job_raw)).expanduser()
            if job_path.is_file():
                try:
                    job = read_json_model(job_path, JobState)
                except (OSError, ValueError, ValidationError):
                    job = None
                if job is not None and job.edited_transcript_path:
                    tokens = _tokens_from_raw_transcript(
                        job.edited_transcript_path,
                        filter_noise=filter_noise,
                        skip_marked_removed=skip_marked_removed,
                    )
                    if tokens is not None:
                        return tokens
        clips = value.get("clips")
        if isinstance(clips, Sequence) and not isinstance(
            clips, (str, bytes)
        ):
            clip_list = list(clips)
            last_in_group: dict[int, int] = {}
            clip_tokens: list[list[str]] = []
            for clip_index, clip in enumerate(clip_list):
                group = _raw_item_retake_group(clip)
                if group is not None:
                    last_in_group[group] = clip_index
                tokens_for_clip = _raw_words_tokens(
                    clip,
                    filter_noise=False,
                )
                if tokens_for_clip is None:
                    clip_text = (
                        clip.get("text")
                        if isinstance(clip, Mapping)
                        else getattr(clip, "text", "")
                    )
                    tokens_for_clip = normalize_text_words(
                        str(clip_text or "")
                    )
                clip_tokens.append(tokens_for_clip)
            tokens: list[str] = []
            for clip_index, clip in enumerate(clip_list):
                if skip_flagged and _raw_item_flag_excluded(clip):
                    continue
                if skip_flagged:
                    group = _raw_item_retake_group(clip)
                    if (
                        group is not None
                        and last_in_group.get(group) != clip_index
                    ):
                        # Earlier takes in a retake group are discarded in
                        # favor of the final take; never add them to the
                        # auto_baseline expectation.
                        continue
                    raw_flags = (
                        clip.get("flags")
                        if isinstance(clip, Mapping)
                        else getattr(clip, "flags", None)
                    )
                    is_retake_candidate = any(
                        "retake" in flag
                        for flag in _flag_set(raw_flags)
                    )
                    if is_retake_candidate and group is None:
                        current_tokens = clip_tokens[clip_index]
                        replaced_by_later = bool(current_tokens) and any(
                            not _raw_item_flag_excluded(
                                clip_list[later_index]
                            )
                            and bool(clip_tokens[later_index])
                            and SequenceMatcher(
                                None,
                                current_tokens,
                                clip_tokens[later_index],
                                autojunk=False,
                            ).ratio()
                            >= 0.5
                            for later_index in range(
                                clip_index + 1,
                                len(clip_list),
                            )
                        )
                        if replaced_by_later:
                            continue
                kind = (
                    clip.get("kind")
                    if isinstance(clip, Mapping)
                    else getattr(clip, "kind", "speech")
                )
                if kind == "non_speech_audio":
                    continue
                word_tokens = _raw_words_tokens(
                    clip,
                    filter_noise=skip_flagged,
                )
                if word_tokens is not None:
                    tokens.extend(word_tokens)
                    continue
                clip_text = (
                    clip.get("text")
                    if isinstance(clip, Mapping)
                    else getattr(clip, "text", "")
                )
                tokens.extend(normalize_text_words(str(clip_text or "")))
            return finish(tokens)
        sentences = value.get("sentences")
        if isinstance(sentences, Sequence) and not isinstance(
            sentences, (str, bytes)
        ):
            tokens = []
            for sentence in sentences:
                if skip_flagged and _raw_item_flag_excluded(sentence):
                    continue
                word_tokens = _raw_words_tokens(
                    sentence,
                    filter_noise=skip_flagged,
                )
                if word_tokens is not None:
                    tokens.extend(word_tokens)
                    continue
                text = (
                    sentence.get("text")
                    if isinstance(sentence, Mapping)
                    else getattr(sentence, "text", "")
                )
                tokens.extend(normalize_text_words(str(text or "")))
            return finish(tokens)
        word_tokens = _raw_words_tokens(
            value,
            filter_noise=skip_flagged,
        )
        if word_tokens is not None:
            return finish(word_tokens)
        if isinstance(value.get("tokens"), Sequence) and not isinstance(
            value.get("tokens"), (str, bytes)
        ):
            tokens = []
            for item in value.get("tokens") or []:
                if skip_flagged and _raw_item_flag_excluded(item):
                    continue
                tokens.extend(
                    normalize_text_words(_raw_word_text(item))
                )
            return finish(tokens)
        if isinstance(value.get("text"), str):
            return finish(
                normalize_text_words(value.get("text") or "")
            )
        return None
    if isinstance(value, (str, Path)):
        candidate = Path(str(value)).expanduser()
        if candidate.is_file():
            try:
                payload = _read_json_file(candidate)
            except (OSError, ValueError, json.JSONDecodeError):
                return None
            return _tokens_from_raw_transcript(
                payload,
                filter_noise=filter_noise,
                skip_marked_removed=skip_marked_removed,
            )
        if isinstance(value, str):
            return finish(normalize_text_words(value))
        return None
    if isinstance(value, Sequence) and not isinstance(
        value, (bytes, bytearray)
    ):
        if all(isinstance(item, str) for item in value):
            return finish(normalize_words(list(value)))
        return None
    word_tokens = _raw_words_tokens(
        value,
        filter_noise=skip_flagged,
    )
    if word_tokens is not None:
        return finish(word_tokens)
    sentences = getattr(value, "sentences", None)
    if isinstance(sentences, Sequence) and not isinstance(
        sentences, (str, bytes)
    ):
        tokens = []
        for sentence in sentences:
            word_tokens = _raw_words_tokens(
                sentence,
                filter_noise=skip_flagged,
            )
            if word_tokens is not None:
                tokens.extend(word_tokens)
                continue
            tokens.extend(
                normalize_text_words(
                    str(getattr(sentence, "text", "") or "")
                )
            )
        return finish(tokens)
    return None


def _source_video_hint(value: Any) -> str:
    if isinstance(value, EditedTranscript):
        return str(value.source_video or "")
    if isinstance(value, _TranscriptBundle):
        return str(value.source_video or "")
    if isinstance(value, Mapping):
        raw = value.get("source_video") or value.get("source_path")
        if raw:
            return str(raw)
        for key in (
            "transcript",
            "edited_transcript",
            "edited_transcript_path",
        ):
            if value.get(key) is not None:
                hint = _source_video_hint(value.get(key))
                if hint:
                    return hint
        return ""
    if isinstance(value, (str, Path)):
        candidate = Path(str(value)).expanduser()
        if candidate.is_file():
            try:
                return _source_video_hint(_read_json_file(candidate))
            except (OSError, ValueError, json.JSONDecodeError):
                return ""
        return ""
    return ""


def derive_baseline_golden(
    source_transcript_or_union: Any = None,
    *additional_transcripts: Any,
    video_name: str = "",
    envelope: Any = None,
    retake_phrases: Sequence[str] | None = None,
    reference_transcript: Any = None,
) -> GoldenReferenceSpec:
    """Derive deterministic golden expectations from transcript word union."""
    sources: list[Any] = [source_transcript_or_union]
    sources.extend(additional_transcripts)
    video_hints: list[str] = []
    reference_tokens = (
        _tokens_from_raw_transcript(
            reference_transcript,
            filter_noise=False,
            skip_marked_removed=True,
        )
        if reference_transcript is not None
        else None
    )
    unique_words: list[str] = []
    if reference_tokens is not None:
        unique_words = list(reference_tokens)
        hint = _source_video_hint(reference_transcript)
        if hint:
            video_hints.append(hint)
    if not unique_words:
        token_sets: list[list[str]] = []
        for source in sources:
            if source is None:
                continue
            if isinstance(source, Mapping) and _looks_engine_result(source):
                tokens = _tokens_from_raw_transcript(source)
                if tokens is not None:
                    token_sets.append(tokens)
                hint = _source_video_hint(source)
                if hint:
                    video_hints.append(hint)
                continue
            if isinstance(source, Mapping) and {
                "vf_cut",
                "vf_decup",
            }.intersection(source.keys()):
                for engine in ("vf_cut", "vf_decup"):
                    raw = source.get(engine)
                    tokens = _tokens_from_raw_transcript(raw)
                    if tokens is not None:
                        token_sets.append(tokens)
                    hint = _source_video_hint(raw)
                    if hint:
                        video_hints.append(hint)
                continue
            if isinstance(source, Sequence) and not isinstance(
                source, (str, bytes, bytearray)
            ) and not all(isinstance(item, str) for item in source):
                for item in source:
                    tokens = _tokens_from_raw_transcript(item)
                    if tokens is not None:
                        token_sets.append(tokens)
                    hint = _source_video_hint(item)
                    if hint:
                        video_hints.append(hint)
                continue
            tokens = _tokens_from_raw_transcript(source)
            if tokens is None:
                bundle = _transcript_bundle(source)
                if bundle is not None:
                    tokens = _clean_auto_baseline_tokens(bundle.tokens)
                    if bundle.source_video:
                        video_hints.append(bundle.source_video)
            if tokens is not None:
                token_sets.append(tokens)
        seen: set[str] = set()
        for token_list in token_sets:
            for token in token_list:
                if token in seen:
                    continue
                seen.add(token)
                unique_words.append(token)
    resolved_video = video_name.strip()
    if not resolved_video:
        for hint in video_hints:
            if hint:
                resolved_video = Path(hint).name
                break
    resolved_video = resolved_video or "video"
    envelope_model = _envelope_model(envelope)
    threshold = _adaptive_silence_threshold_db(envelope_model)
    total_words = len(unique_words)
    max_words_lost_conservative = max(
        5,
        int(round(total_words * _AUTO_BASELINE_LOSS_RATES["conservative"])),
    )
    max_words_lost_aggressive = max(
        5,
        int(round(total_words * _AUTO_BASELINE_LOSS_RATES["aggressive"])),
    )
    return GoldenReferenceSpec(
        schema_version=1,
        video_name=resolved_video,
        expected_words=unique_words,
        retake_phrases=[str(phrase) for phrase in (retake_phrases or [])],
        silence_threshold_db=threshold,
        max_words_lost_conservative=max_words_lost_conservative,
        max_words_lost_aggressive=max_words_lost_aggressive,
    )


def _transcript_bundle_for_engine_mapping(raw: Any) -> _TranscriptBundle | None:
    if not isinstance(raw, Mapping):
        return _transcript_bundle(raw)
    for key in ("transcript", "edited_transcript", "edited_transcript_path"):
        if raw.get(key) is not None:
            bundle = _transcript_bundle(raw.get(key))
            if bundle is not None:
                return bundle
    if raw.get("job_state_path"):
        job_path = Path(str(raw["job_state_path"])).expanduser()
        if job_path.is_file():
            try:
                job = read_json_model(job_path, JobState)
            except (OSError, ValueError, ValidationError):
                return None
            if job.edited_transcript_path:
                return _transcript_bundle(Path(job.edited_transcript_path))
    return None


def _envelope_for_engine_mapping(raw: Any) -> AudioEnvelope | None:
    if isinstance(raw, Mapping):
        for key in ("envelope", "audio_envelope", "audio_envelope_path"):
            if raw.get(key) is not None:
                envelope = _envelope_model(raw.get(key))
                if envelope is not None:
                    return envelope
        if raw.get("job_state_path"):
            job_path = Path(str(raw["job_state_path"])).expanduser()
            if job_path.is_file():
                try:
                    job = read_json_model(job_path, JobState)
                except (OSError, ValueError, ValidationError):
                    return None
                if job.audio_envelope_path:
                    return _envelope_model(job.audio_envelope_path)
    return _envelope_model(raw)


def _resolve_relative_path(raw: str, bases: Sequence[Path]) -> Path | None:
    if not raw:
        return None
    path = Path(raw).expanduser()
    if path.is_absolute():
        return path if path.is_file() else None
    for base in bases:
        candidate = base / path
        if candidate.is_file():
            return candidate
    return path if path.is_file() else None


def _engine_result_transcript(
    raw: Mapping[str, Any],
    explicit: Any,
    bases: Sequence[Path],
) -> Any:
    if explicit is not None:
        return explicit
    for key in ("transcript", "edited_transcript", "edited_transcript_path"):
        value = raw.get(key)
        if value is None:
            continue
        if isinstance(value, (str, Path)):
            resolved = _resolve_relative_path(str(value), bases)
            if resolved is not None:
                return resolved
            continue
        return value
    job_raw = raw.get("job_state_path")
    if job_raw:
        job_path = _resolve_relative_path(str(job_raw), bases)
        if job_path is not None:
            try:
                job = read_json_model(job_path, JobState)
            except (OSError, ValueError, ValidationError):
                return None
            if job.edited_transcript_path:
                return _resolve_relative_path(
                    job.edited_transcript_path,
                    [job_path.parent, *bases],
                ) or job.edited_transcript_path
    return None


def _engine_result_envelope(
    raw: Mapping[str, Any],
    explicit: Any,
    bases: Sequence[Path],
) -> Any:
    if explicit is not None:
        return explicit
    for key in ("envelope", "audio_envelope", "audio_envelope_path"):
        value = raw.get(key)
        if value is None:
            continue
        if isinstance(value, (str, Path)):
            resolved = _resolve_relative_path(str(value), bases)
            if resolved is not None:
                return resolved
            continue
        return value
    job_raw = raw.get("job_state_path")
    if job_raw:
        job_path = _resolve_relative_path(str(job_raw), bases)
        if job_path is not None:
            try:
                job = read_json_model(job_path, JobState)
            except (OSError, ValueError, ValidationError):
                return None
            if job.audio_envelope_path:
                return _resolve_relative_path(
                    job.audio_envelope_path,
                    [job_path.parent, *bases],
                ) or job.audio_envelope_path
    return None


def _normalize_engines_input(
    engines: Any,
    *,
    cut: Any = None,
    decup: Any = None,
    vf_cut: Any = None,
    vf_decup: Any = None,
) -> dict[str, dict[str, Any]]:
    merged: dict[str, Any] = {}
    if isinstance(engines, Mapping):
        if "engines" in engines and isinstance(engines.get("engines"), Mapping):
            merged.update(dict(engines["engines"]))
        else:
            merged.update(dict(engines))
    for key, value in (
        ("vf_cut", vf_cut if vf_cut is not None else cut),
        ("vf_decup", vf_decup if vf_decup is not None else decup),
    ):
        if value is not None:
            merged[key] = value
    if "cut" in merged and "vf_cut" not in merged:
        merged["vf_cut"] = merged.pop("cut")
    if "decup" in merged and "vf_decup" not in merged:
        merged["vf_decup"] = merged.pop("decup")
    normalized: dict[str, dict[str, Any]] = {}
    for engine in ("vf_cut", "vf_decup"):
        raw = merged.get(engine)
        if isinstance(raw, DecupEngineMetrics):
            normalized[engine] = raw.model_dump(mode="json")
        elif isinstance(raw, Mapping):
            normalized[engine] = dict(raw)
        elif raw is not None:
            normalized[engine] = {"value": raw}
    return normalized


def build_decup_comparison(
    engines: Any = None,
    *extra_args: Any,
    decup_results: Any = None,
    profile: DecupProfile = "balanced",
    golden: Any = None,
    golden_json: str | Path | None = None,
    video_name: str = "",
    source_duration_sec: float | None = None,
    transcripts: Mapping[str, Any] | None = None,
    envelopes: Mapping[str, Any] | None = None,
    cut: Any = None,
    decup: Any = None,
    vf_cut: Any = None,
    vf_decup: Any = None,
    golden_mode: str | None = None,
    output_dir: Path | str | None = None,
    source_transcript: Any = None,
    reference_transcript: Any = None,
) -> DecupComparisonReport:
    """Build comparison metrics/report for ``vf_cut`` and ``vf_decup``."""
    resolved_golden = golden
    positional_engines: list[Any] = []
    for value in [engines, *extra_args]:
        if value is None:
            continue
        if _looks_golden(value):
            if resolved_golden is None:
                resolved_golden = value
            continue
        if isinstance(value, Mapping):
            keys = set(value)
            if "engines" in value and isinstance(value.get("engines"), Mapping):
                positional_engines.append(dict(value["engines"]))
                continue
            if {"vf_cut", "vf_decup"}.intersection(keys) and not _looks_engine_result(
                value
            ):
                positional_engines.append(dict(value))
                continue
            if "cut" in keys or "decup" in keys:
                nested: dict[str, Any] = {}
                if value.get("cut") is not None:
                    nested["vf_cut"] = value.get("cut")
                if value.get("decup") is not None:
                    nested["vf_decup"] = value.get("decup")
                if nested:
                    positional_engines.append(nested)
                    continue
            if _looks_engine_result(value):
                positional_engines.append(dict(value))
                continue
            positional_engines.append(dict(value))
            continue
        positional_engines.append(value)
    engine_mapping: dict[str, Any] = {}
    if positional_engines:
        first = positional_engines[0]
        if isinstance(first, Mapping) and {
            "vf_cut",
            "vf_decup",
            "cut",
            "decup",
        }.intersection(first):
            for key, target in (
                ("vf_cut", "vf_cut"),
                ("cut", "vf_cut"),
                ("vf_decup", "vf_decup"),
                ("decup", "vf_decup"),
            ):
                if first.get(key) is not None:
                    engine_mapping[target] = first[key]
        else:
            engine_mapping["vf_cut"] = first
    if len(positional_engines) > 1:
        second = positional_engines[1]
        if isinstance(second, Mapping) and {
            "vf_cut",
            "vf_decup",
            "cut",
            "decup",
        }.intersection(second):
            for key, target in (
                ("vf_cut", "vf_cut"),
                ("cut", "vf_cut"),
                ("vf_decup", "vf_decup"),
                ("decup", "vf_decup"),
            ):
                if second.get(key) is not None:
                    engine_mapping[target] = second[key]
        else:
            engine_mapping["vf_decup"] = second
    if vf_cut is not None:
        engine_mapping["vf_cut"] = vf_cut
    if cut is not None:
        engine_mapping["vf_cut"] = cut
    if vf_decup is not None:
        engine_mapping["vf_decup"] = vf_decup
    if decup is not None:
        engine_mapping["vf_decup"] = decup
    normalized = _normalize_engines_input(engine_mapping)
    output_root = Path(output_dir).expanduser().resolve() if output_dir else None
    bases: list[Path] = []
    if output_root is not None:
        bases.append(output_root)
    for raw in normalized.values():
        for key in ("output_dir", "project_dir"):
            raw_value = raw.get(key)
            if raw_value:
                bases.append(Path(str(raw_value)).expanduser())
        for key in ("job_state_path", "kdenlive_path"):
            raw_value = raw.get(key)
            if raw_value:
                bases.append(Path(str(raw_value)).expanduser().parent)
    bases.append(Path.cwd())
    transcript_values: dict[str, _TranscriptBundle | None] = {}
    raw_transcript_values: dict[str, Any] = {}
    envelope_values: dict[str, AudioEnvelope | None] = {}
    for engine in ("vf_cut", "vf_decup"):
        raw = normalized.get(engine, {})
        explicit_transcript = None
        if transcripts is not None:
            for key in (engine, "cut" if engine == "vf_cut" else "decup"):
                if transcripts.get(key) is not None:
                    explicit_transcript = transcripts.get(key)
                    break
        transcript_raw = _engine_result_transcript(raw, explicit_transcript, bases)
        raw_transcript_values[engine] = transcript_raw
        transcript_values[engine] = _transcript_bundle(transcript_raw)
        explicit_envelope = None
        if envelopes is not None:
            for key in (engine, "cut" if engine == "vf_cut" else "decup"):
                if envelopes.get(key) is not None:
                    explicit_envelope = envelopes.get(key)
                    break
        envelope_raw = _engine_result_envelope(raw, explicit_envelope, bases)
        envelope_values[engine] = _envelope_model(envelope_raw)
    golden_path_value = golden_json if golden_json is not None else resolved_golden
    golden_model = golden_from_value(golden_path_value) if golden_path_value is not None else None
    explicit_reference = golden_path_value is not None
    if golden_model is None:
        golden_model = derive_baseline_golden(
            [
                raw_transcript_values.get("vf_cut"),
                raw_transcript_values.get("vf_decup"),
            ],
            video_name=video_name,
            envelope=envelope_values.get("vf_cut") or envelope_values.get("vf_decup"),
            reference_transcript=reference_transcript,
        )
        resolved_mode: GoldenMode = "auto_baseline"
        reference_mode: ReferenceMode = "auto_baseline"
    else:
        resolved_mode = "explicit_golden"
        if golden_mode in ("explicit_golden", "auto_baseline"):
            resolved_mode = golden_mode  # type: ignore[assignment]
        reference_mode = "golden_file" if explicit_reference else "auto_baseline"
    resolved_duration = source_duration_sec
    if resolved_duration is None or resolved_duration <= 0.0:
        candidates = [
            _as_float(raw.get("source_duration_sec"))
            for raw in normalized.values()
            if raw.get("source_duration_sec") is not None
        ]
        candidates.extend(
            bundle.edited_duration_sec
            for bundle in transcript_values.values()
            if bundle is not None
        )
        resolved_duration = max(candidates, default=0.0) or None
    resolved_video = video_name.strip() or golden_model.video_name.strip()
    if not resolved_video:
        for bundle in transcript_values.values():
            if bundle is not None and bundle.source_video:
                resolved_video = Path(bundle.source_video).name
                break
    resolved_video = resolved_video or "video"
    metrics: dict[str, DecupEngineMetrics] = {}
    warnings: list[str] = []
    for engine in ("vf_cut", "vf_decup"):
        raw = normalized.get(engine)
        if raw is None:
            missing_gate_threshold = _effective_max_residual_silence_ms(
                golden_model,
                reference_mode,
            )
            missing_max_lost = _max_words_lost_for_profile(
                golden_model,
                profile,
                reference_mode=reference_mode,
            )
            metrics[engine] = DecupEngineMetrics(
                engine=engine,  # type: ignore[arg-type]
                profile=profile,
                kdenlive_valid=False,
                reference_mode=reference_mode,
                passed=False,
                failure_reasons=["engine_missing"],
                ok=False,
                error_code="engine_missing",
                score_total=0.0,
                warnings=["engine_missing"],
                residual_silences_gt_600ms=0,
                residual_silences_above_gate=0,
                silence_gate_threshold_ms=missing_gate_threshold,
                silence_gate_passed=False,
                effective_silence_gate_ms=missing_gate_threshold,
                recipe_strict_silence_ms=max(
                    0, int(golden_model.max_residual_silence_ms)
                ),
                thresholds_used={
                    "profile": profile,
                    "reference_mode": reference_mode,
                    "max_words_lost": missing_max_lost,
                    "max_silence_ms": missing_gate_threshold,
                    "effective_silence_gate_ms": missing_gate_threshold,
                    "recipe_strict_silence_ms": max(
                        0, int(golden_model.max_residual_silence_ms)
                    ),
                    "silence_threshold_db": float(
                        golden_model.silence_threshold_db
                    ),
                },
            )
            warnings.append(f"{engine}:engine_missing")
            continue
        if "engine" in raw and raw.get("engine") not in (None, engine):
            # Engine summaries must stay keyed by the requested engine.
            raw = {**raw, "engine": engine}
        metric = evaluate_decup_against_golden(
            transcript=transcript_values.get(engine),
            golden=golden_model,
            envelope=envelope_values.get(engine),
            profile=profile,
            engine=engine,  # type: ignore[arg-type]
            source_duration_sec=resolved_duration,
            engine_result=raw,
            reference_mode=reference_mode,
        )
        metrics[engine] = metric
        warnings.extend(f"{engine}:{item}" for item in metric.warnings)
    winner = _pick_winner(metrics)
    word_diff, word_total = _word_diff(
        transcript_values.get("vf_cut"),
        transcript_values.get("vf_decup"),
    )
    execution_notes: dict[str, str] = {}
    for engine in ("vf_cut", "vf_decup"):
        raw = normalized.get(engine)
        if not isinstance(raw, Mapping):
            continue
        note = str(
            raw.get("execution_mode")
            or raw.get("decup_execution_mode")
            or ""
        ).strip()
        if note:
            execution_notes[engine] = note
    golden_passed = {
        engine: bool(metrics[engine].passed)
        for engine in ("vf_cut", "vf_decup")
    }
    golden_failure_reasons = {
        engine: (
            []
            if metrics[engine].passed
            else list(metrics[engine].failure_reasons)
            or [
                "engine_failed"
                if not metrics[engine].ok
                else "golden_failed"
            ]
        )
        for engine in ("vf_cut", "vf_decup")
    }
    pipeline_ok = all(
        metrics[engine].ok for engine in ("vf_cut", "vf_decup")
    )
    all_gates_passed = bool(
        pipeline_ok and all(golden_passed.values())
    )
    composite_status = compute_composite_status(
        pipeline_ok,
        golden_passed,
    )
    effective_silence_gate_ms = _effective_max_residual_silence_ms(
        golden_model,
        reference_mode,
    )
    recipe_strict_silence_ms = max(
        0, int(golden_model.max_residual_silence_ms)
    )
    golden_reference_path = ""
    if output_root is not None:
        persisted = write_json_atomic(
            output_root / "golden_reference.json",
            golden_model,
        )
        golden_reference_path = str(persisted.resolve())
    report = DecupComparisonReport(
        schema_version=1,
        video_name=resolved_video,
        profile=profile,
        golden_mode=resolved_mode,
        reference_mode=reference_mode,
        golden=golden_model,
        golden_reference_path=golden_reference_path,
        engines=metrics,
        winner=winner,
        comparison=_comparison_table(metrics),
        word_diff=word_diff[:200],
        word_diff_total=word_total,
        warnings=_unique(warnings),
        execution_notes=execution_notes,
        pipeline_ok=pipeline_ok,
        all_gates_passed=all_gates_passed,
        ok=bool(pipeline_ok and all_gates_passed),
        ok_with_golden_alert=bool(pipeline_ok and not all_gates_passed),
        effective_silence_gate_ms=effective_silence_gate_ms,
        recipe_strict_silence_ms=recipe_strict_silence_ms,
        golden_passed=golden_passed,
        golden_failure_reasons=golden_failure_reasons,
        silence_threshold_db=float(golden_model.silence_threshold_db),
        composite_status=composite_status,
    )
    _ = decup_results, source_transcript
    return report


def _unique(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def _pick_winner(metrics: Mapping[str, DecupEngineMetrics]) -> str:
    if not metrics:
        return ""
    ranked = sorted(
        metrics.items(),
        key=lambda pair: (
            1 if pair[1].ok else 0,
            1 if pair[1].passed else 0,
            float(pair[1].score_total),
            float(pair[1].word_recall_pct),
            -float(pair[1].elapsed_sec),
        ),
        reverse=True,
    )
    return ranked[0][0]


def _metric_value_for_engine(
    metrics: Mapping[str, DecupEngineMetrics],
    field: str,
) -> dict[str, Any]:
    cut = metrics.get("vf_cut")
    decup = metrics.get("vf_decup")
    cut_value = getattr(cut, field, None) if cut is not None else None
    decup_value = getattr(decup, field, None) if decup is not None else None
    if isinstance(cut_value, bool) or isinstance(decup_value, bool):
        return {"vf_cut": bool(cut_value), "vf_decup": bool(decup_value)}
    result: dict[str, Any] = {
        "vf_cut": cut_value,
        "vf_decup": decup_value,
    }
    if isinstance(cut_value, (int, float)) and isinstance(
        decup_value, (int, float)
    ):
        delta = round(float(decup_value) - float(cut_value), 6)
        result["delta"] = delta
        result["difference"] = delta
    return result


def _comparison_table(
    metrics: Mapping[str, DecupEngineMetrics],
) -> dict[str, Any]:
    table: dict[str, Any] = {}
    for field, _label, _criterion in _METRIC_ROWS:
        table[field] = _metric_value_for_engine(metrics, field)
    return table


def _word_diff(
    cut_bundle: _TranscriptBundle | None,
    decup_bundle: _TranscriptBundle | None,
) -> tuple[list[dict[str, Any]], int]:
    if cut_bundle is None and decup_bundle is None:
        return [], 0
    cut_tokens = list(cut_bundle.tokens) if cut_bundle is not None else []
    decup_tokens = list(decup_bundle.tokens) if decup_bundle is not None else []
    matcher = SequenceMatcher(None, cut_tokens, decup_tokens, autojunk=False)
    entries: list[dict[str, Any]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        if tag in {"delete", "replace"}:
            for token in cut_tokens[i1:i2]:
                entries.append(
                    {
                        "word": token,
                        "present_in": "vf_cut",
                        "absent_in": "vf_decup",
                    }
                )
        if tag in {"insert", "replace"}:
            for token in decup_tokens[j1:j2]:
                entries.append(
                    {
                        "word": token,
                        "present_in": "vf_decup",
                        "absent_in": "vf_cut",
                    }
                )
    return entries, len(entries)


def _criterion_status(
    field: str,
    criterion: str,
    metrics: DecupEngineMetrics,
    golden: GoldenReferenceSpec | None,
    profile: DecupProfile,
) -> str:
    if not metrics.ok or not metrics.kdenlive_valid:
        return "fail"
    if field == "kdenlive_valid":
        return "pass" if metrics.kdenlive_valid else "fail"
    if field == "passed":
        return "pass" if metrics.passed else "fail"
    if criterion == "zero":
        return "pass" if getattr(metrics, field, 0) == 0 else "fail"
    if criterion == "silence":
        threshold = (
            _effective_max_residual_silence_ms(
                golden,
                metrics.reference_mode,
            )
            if golden is not None
            else 600
        )
        passed = (
            bool(metrics.silence_gate_passed)
            and metrics.residual_silences_above_gate == 0
            and metrics.max_residual_silence_ms <= threshold
        )
        return "pass" if passed else "fail"
    if criterion == "recall":
        allowed = (
            _max_words_lost_for_profile(
                golden,
                profile,
                reference_mode=metrics.reference_mode,
            )
            if golden is not None
            else 0
        )
        threshold = 100.0 if allowed == 0 else 90.0
        return "pass" if metrics.word_recall_pct >= threshold else "fail"
    if criterion == "score":
        if metrics.score_total >= 85.0:
            return "pass"
        if metrics.score_total >= 60.0:
            return "warn"
        return "fail"
    if criterion == "bool":
        return "pass" if bool(getattr(metrics, field, False)) else "fail"
    if criterion == "positive":
        return "pass" if getattr(metrics, field, 0) > 0 else "warn"
    return "neutral"


def _format_metric_value(value: Any) -> str:
    if isinstance(value, bool):
        return "PASS" if value else "FAIL"
    if isinstance(value, list):
        return ", ".join(str(item) for item in value) if value else "—"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".") or "0"
    if value is None:
        return "—"
    return str(value)


def _escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _relative_href(raw_path: str, html_dir: Path, fallback: str) -> str:
    if not raw_path.strip():
        return fallback
    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        return candidate.as_posix()
    try:
        return os.path.relpath(candidate.resolve(), html_dir.resolve()).replace(
            os.sep, "/"
        )
    except ValueError:
        return candidate.as_uri()


def _timeline_svg(
    metrics: Mapping[str, DecupEngineMetrics],
    *,
    source_duration_sec: float,
) -> str:
    total = float(source_duration_sec or 0.0)
    for metric in metrics.values():
        total = max(
            total,
            float(metric.source_duration_sec),
            float(metric.edited_duration_sec),
        )
        if metric.kept_intervals_sec:
            total = max(
                total, max(float(end) for _start, end in metric.kept_intervals_sec)
            )
    width = 1000
    left = 130
    bar_width = width - left - 24
    row_height = 54
    top = 42
    height = top + row_height * max(1, len(metrics)) + 18
    scale = bar_width / total if total > 0 else 0.0
    rows: list[str] = []
    engines = [
        (engine, metrics.get(engine))
        for engine in ("vf_cut", "vf_decup")
        if metrics.get(engine) is not None
    ]
    if not engines:
        engines = [("", None)]
    for index, (engine, metric) in enumerate(engines):
        y = top + index * row_height
        label = engine or "sem dados"
        rows.append(
            f'<text x="8" y="{y + 18}" class="timeline-label">'
            f"{_escape(label)}</text>"
        )
        rows.append(
            f'<rect x="{left}" y="{y}" width="{bar_width}" height="22" '
            'rx="4" class="timeline-cut"/>'
        )
        if metric is None or total <= 0:
            rows.append(
                f'<text x="{left}" y="{y + 16}" class="timeline-empty">'
                "sem intervalos</text>"
            )
            continue
        kept = metric.kept_intervals_sec
        if not kept:
            kept = [(0.0, metric.edited_duration_sec)] if metric.edited_duration_sec > 0 else []
        for start, end in kept:
            start_value = max(0.0, min(total, float(start)))
            end_value = max(start_value, min(total, float(end)))
            x = left + start_value * scale
            w = max(1.0, (end_value - start_value) * scale)
            rows.append(
                f'<rect x="{x:.2f}" y="{y}" width="{w:.2f}" height="22" '
                'rx="3" class="timeline-kept"/>'
            )
        rows.append(
            f'<text x="{left}" y="{y + 36}" class="timeline-caption">'
            f"mantidos={len(kept)} · cortados={len(metric.cut_intervals_sec)}</text>"
        )
    return (
        f'<svg class="timeline-svg" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="Linha do tempo mantida e cortada">'
        f'<rect x="0" y="0" width="{width}" height="{height}" '
        'class="timeline-bg"/>'
        + "".join(rows)
        + "</svg>"
    )


def _coerce_report(
    report: DecupComparisonReport | Mapping[str, Any],
) -> DecupComparisonReport:
    if isinstance(report, DecupComparisonReport):
        return report
    return DecupComparisonReport.model_validate(dict(report))


def render_decup_comparison_html(
    report: DecupComparisonReport | Mapping[str, Any],
    output_path: Path | str | None = None,
    *,
    output_dir: Path | str | None = None,
    output_name: str = "decup_comparison.html",
    title: str = "VideoFlow Studio — Comparativo de Decupagem",
    links: Mapping[str, str] | None = None,
    video_stem: str = "",
) -> Path:
    """Render a fully offline HTML comparison and write it atomically."""
    resolved_report = _coerce_report(report)
    if output_path is None and output_dir is None:
        target = Path.cwd() / output_name
    else:
        raw_target = Path(
            output_path if output_path is not None else str(output_dir)
        ).expanduser()
        if output_dir is not None and output_path is None:
            target = raw_target / output_name
        elif raw_target.exists() and raw_target.is_dir():
            target = raw_target / output_name
        elif raw_target.suffix.lower() not in {".html", ".htm"}:
            target = raw_target / output_name
        else:
            target = raw_target
    target = target.resolve()
    html_dir = target.parent
    metrics = resolved_report.engines
    golden = resolved_report.golden
    profile = resolved_report.profile
    video_name = resolved_report.video_name or "video"
    stem = video_stem.strip()
    if not stem:
        stem = Path(video_name).stem or "video"
    engine_buttons: list[str] = []
    for engine in ("vf_cut", "vf_decup"):
        metric = metrics.get(engine)
        default_name = f"{stem}_{engine}_final.kdenlive"
        raw_link = ""
        if links is not None:
            link_engine = "cut" if engine == "vf_cut" else "decup"
            raw_link = str(links.get(engine) or links.get(link_engine) or "")
        if not raw_link and metric is not None:
            raw_link = metric.kdenlive_path or ""
        href = _relative_href(raw_link, html_dir, default_name)
        engine_buttons.append(
            f'<a class="button" href="{_escape(href)}" '
            f'data-file="{_escape(default_name)}" '
            f'title="{_escape(raw_link or default_name)}" '
            f'target="_blank" rel="noopener">{_escape(default_name)}</a>'
        )

    rows: list[str] = []
    for field, label, criterion in _METRIC_ROWS:
        cells: list[str] = []
        statuses: list[str] = []
        for engine in ("vf_cut", "vf_decup"):
            metric = metrics.get(engine)
            if metric is None:
                cells.append(
                    '<td class="metric-fail"><span class="status fail">'
                    "FAIL</span> ausente</td>"
                )
                statuses.append("fail")
                continue
            status = _criterion_status(
                field,
                criterion,
                metric,
                golden,
                profile,
            )
            statuses.append(status)
            value = (
                f"FAILED ({metric.error_code})"
                if not metric.ok
                else _format_metric_value(getattr(metric, field))
            )
            status_badge = (
                f'<span class="status {status}">{status.upper()}</span> '
                if status in {"pass", "fail", "warn"}
                else ""
            )
            cells.append(
                f'<td class="metric-{status}">{status_badge}{_escape(value)}</td>'
            )
        if "fail" in statuses:
            row_status = "fail"
        elif "warn" in statuses:
            row_status = "warn"
        else:
            row_status = "pass"
        rows.append(
            f'<tr class="row-{row_status}"><th scope="row" '
            f'data-field="{_escape(field)}">{_escape(label)}</th>'
            + "".join(cells)
            + f'<td class="metric-{row_status}">'
            f'<span class="status {row_status}">{row_status.upper()}</span></td></tr>'
        )

    diff_rows: list[str] = []
    for entry in resolved_report.word_diff[:200]:
        diff_rows.append(
            "<tr>"
            f"<td>{_escape(entry.get('word', ''))}</td>"
            f"<td>{_escape(entry.get('present_in', ''))}</td>"
            f"<td>{_escape(entry.get('absent_in', ''))}</td>"
            "</tr>"
        )
    if not diff_rows:
        diff_table = (
            '<p class="empty">Nenhuma diferença textual entre os motores.</p>'
        )
    else:
        shown = min(200, len(resolved_report.word_diff))
        total_diff = max(
            resolved_report.word_diff_total,
            len(resolved_report.word_diff),
        )
        diff_table = (
            f'<p class="summary">Mostrando {shown} de '
            f"{total_diff} diferenças textuais.</p>"
            '<table class="diff-table"><thead><tr>'
            "<th>Palavra</th><th>Presente em</th><th>Ausente em</th>"
            "</tr></thead><tbody>"
            + "".join(diff_rows)
            + "</tbody></table>"
        )

    execution_notes_items: list[str] = []
    has_execution_warning = False
    for engine_name in ("vf_cut", "vf_decup"):
        note = str(
            resolved_report.execution_notes.get(engine_name) or ""
        ).strip()
        if not note:
            continue
        lowered_note = note.casefold()
        if any(
            token in lowered_note
            for token in ("fallback", "seeded", "aligner_unavailable")
        ):
            has_execution_warning = True
        execution_notes_items.append(
            f"<li><strong>{_escape(engine_name)}</strong>: "
            f"{_escape(note)}</li>"
        )
    execution_notes_html = ""
    if execution_notes_items:
        notes_class = (
            "execution-notes warning"
            if has_execution_warning
            else "execution-notes"
        )
        notes_title = (
            "Aviso de execução"
            if has_execution_warning
            else "Modo de execução"
        )
        execution_notes_html = (
            f'<section class="{notes_class}">'
            f"<strong>{_escape(notes_title)}</strong>"
            f"<ul>{''.join(execution_notes_items)}</ul></section>\n"
        )
    winner = resolved_report.winner or "empate"
    winner_text = {
        "vf_cut": "vf-cut",
        "vf_decup": "vf-decup",
    }.get(winner, winner)
    timeline_svg = _timeline_svg(
        metrics,
        source_duration_sec=max(
            [float(metric.source_duration_sec) for metric in metrics.values()]
            or [0.0]
        ),
    )
    warnings_html = ""
    if resolved_report.warnings:
        warnings_html = (
            '<section class="warnings"><h2>Avisos</h2><ul>'
            + "".join(
                f"<li>{_escape(item)}</li>" for item in resolved_report.warnings
            )
            + "</ul></section>"
        )
    golden_words = len(golden.expected_words) if golden is not None else 0
    failure_reasons_map: dict[str, list[str]] = {
        engine: [str(item) for item in reasons]
        for engine, reasons in resolved_report.golden_failure_reasons.items()
    }
    if not any(failure_reasons_map.values()):
        for engine in ("vf_cut", "vf_decup"):
            metric = metrics.get(engine)
            golden_flag = resolved_report.golden_passed.get(engine)
            if metric is not None and not metric.passed:
                failure_reasons_map[engine] = list(
                    metric.failure_reasons
                ) or ["golden_failed"]
            elif golden_flag is False:
                failure_reasons_map[engine] = ["golden_failed"]
    composite_status = str(resolved_report.composite_status)
    if not resolved_report.pipeline_ok and composite_status != "NEEDS_REVIEW":
        composite_status = "FAIL"
    elif composite_status == "PASS":
        if resolved_report.golden_passed:
            composite_status = compute_composite_status(
                True,
                resolved_report.golden_passed,
            )
        elif not resolved_report.all_gates_passed:
            composite_status = "PASS_COM_ALERTA_GOLDEN"
        elif any(
            not metric.ok or not metric.passed
            for metric in metrics.values()
        ):
            composite_status = compute_composite_status(
                all(metric.ok for metric in metrics.values()),
                {
                    engine: bool(metrics[engine].passed)
                    for engine in ("vf_cut", "vf_decup")
                    if engine in metrics
                },
            )
    composite_class = {
        "PASS": "pass",
        "PASS_COM_ALERTA_GOLDEN": "warn",
        "NEEDS_REVIEW": "warn",
        "FAIL": "fail",
    }.get(composite_status, "fail")
    composite_reason_items = [
        f"<li><strong>{_escape(engine)}</strong>: "
        f"{_escape(reason)}</li>"
        for engine in ("vf_cut", "vf_decup")
        for reason in failure_reasons_map.get(engine, [])
    ]
    composite_reasons_html = (
        f"<ul>{''.join(composite_reason_items)}</ul>"
        if composite_reason_items
        else ""
    )
    composite_note = {
        "PASS": "Todos os gates passaram.",
        "PASS_COM_ALERTA_GOLDEN": (
            "Pipeline concluído, mas o Golden falhou em pelo menos um motor."
        ),
        "NEEDS_REVIEW": (
            "Decupagem interrompida aguardando revisão manual."
        ),
        "FAIL": "Pipeline falhou.",
    }.get(composite_status, "")
    composite_banner = (
        f'<section class="composite-banner {composite_class}">'
        f'<p class="composite-label">Status composto: '
        f'<strong class="composite-status {composite_class}">'
        f"{_escape(composite_status)}</strong></p>"
        f'<p class="composite-note">{_escape(composite_note)}</p>'
        f"{composite_reasons_html}</section>\n"
    )
    threshold_value = (
        resolved_report.silence_threshold_db
        if resolved_report.silence_threshold_db is not None
        else (
            float(golden.silence_threshold_db)
            if golden is not None
            else None
        )
    )
    threshold_label = (
        f"{threshold_value:.3f}".rstrip("0").rstrip(".")
        if threshold_value is not None
        else "—"
    )
    thresholds_payload = {
        "effective_silence_gate_ms": resolved_report.effective_silence_gate_ms,
        "recipe_strict_silence_ms": resolved_report.recipe_strict_silence_ms,
        "reference_mode": resolved_report.reference_mode,
        "engines": {
            engine: dict(metrics[engine].thresholds_used)
            for engine in ("vf_cut", "vf_decup")
            if engine in metrics and metrics[engine].thresholds_used
        },
    }
    thresholds_html = (
        '<section class="thresholds-used">'
        "<h2>thresholds_used — Thresholds usados</h2>"
        "<pre>"
        f"{_escape(json.dumps(thresholds_payload, ensure_ascii=False, indent=2, sort_keys=True))}"
        "</pre></section>\n"
    )
    generated = (
        "<!doctype html>\n"
        '<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{_escape(title)}</title>\n"
        "<style>\n"
        "body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;"
        "margin:0;padding:24px;background:#f8fafc;color:#0f172a;}\n"
        "header{background:#0f172a;color:#fff;padding:24px;border-radius:12px;}\n"
        "h1{margin:0 0 8px;font-size:1.7rem;}h2{margin:28px 0 12px;}\n"
        ".meta{margin:4px 0;color:#cbd5e1;}.winner{margin:12px 0;font-size:1.1rem;}\n"
        ".actions{display:flex;gap:12px;flex-wrap:wrap;margin-top:16px;}\n"
        ".button{display:inline-block;background:#38bdf8;color:#082f49;"
        "padding:10px 14px;border-radius:8px;text-decoration:none;font-weight:700;}\n"
        "table{border-collapse:collapse;width:100%;background:#fff;"
        "border-radius:10px;overflow:hidden;}\n"
        "th,td{padding:9px 12px;border-bottom:1px solid #e2e8f0;text-align:left;}\n"
        "th{background:#e2e8f0;}.metric-pass{background:#dcfce7;color:#166534;}\n"
        ".metric-warn{background:#fef3c7;color:#92400e;}"
        ".metric-fail{background:#fee2e2;color:#991b1b;}"
        ".metric-neutral{background:#fff;}\n"
        ".status{display:inline-block;padding:1px 7px;border-radius:999px;"
        "font-size:.75rem;font-weight:700;margin-right:6px;}\n"
        ".status.pass{background:#16a34a;color:#fff;}"
        ".status.warn{background:#d97706;color:#fff;}"
        ".status.fail{background:#dc2626;color:#fff;}\n"
        ".timeline-bg{fill:#fff;stroke:#e2e8f0;}"
        ".timeline-kept{fill:#2563eb;}.timeline-cut{fill:#fecaca;}"
        ".timeline-label{font-size:14px;font-weight:700;fill:#0f172a;}"
        ".timeline-caption,.timeline-empty{font-size:11px;fill:#475569;}\n"
        ".summary,.empty{color:#475569;}.thresholds-used{background:#fff;"
        "border:1px solid #cbd5e1;border-radius:10px;padding:10px 14px;"
        "margin:12px 0 0;color:#0f172a;}"
        ".thresholds-used pre{margin:6px 0 0;white-space:pre-wrap;}"
        ".warnings{background:#fff7ed;"
        "padding:12px 20px;border-radius:10px;border:1px solid #fdba74;}\n"
        ".composite-banner{padding:12px 16px;border-radius:10px;"
        "margin:0 0 14px;border:1px solid transparent;color:#0f172a;}\n"
        ".composite-banner.pass{background:#dcfce7;border-color:#86efac;}\n"
        ".composite-banner.warn{background:#fef3c7;border-color:#fbbf24;}\n"
        ".composite-banner.fail{background:#fee2e2;border-color:#fca5a5;}\n"
        ".composite-label{margin:0;font-size:1.05rem;}"
        ".composite-note{margin:6px 0 0;}"
        ".composite-banner ul{margin:8px 0 0 18px;padding:0;}\n"
        ".composite-status.pass{color:#166534;}"
        ".composite-status.warn{color:#92400e;}"
        ".composite-status.fail{color:#991b1b;}\n"
        ".execution-notes{background:#eff6ff;border:1px solid #93c5fd;"
        "border-radius:10px;padding:12px 16px;margin:14px 0 0;color:#0f172a;}\n"
        ".execution-notes.warning{background:#fff7ed;"
        "border-color:#fb923c;color:#7c2d12;}\n"
        ".execution-notes ul{margin:8px 0 0 18px;padding:0;}\n"
        "</style>\n</head>\n<body>\n"
        "<header>\n"
        f"{composite_banner}"
        f"<h1>{_escape(title)}</h1>\n"
        f'<p class="meta">Vídeo: {_escape(video_name)} · Perfil: '
        f"{_escape(profile)} · Golden: "
        f"{_escape(resolved_report.golden_mode)} · "
        f"Palavras de referência: {golden_words} · "
        f"Limiar de silêncio: {_escape(threshold_label)} dB</p>\n"
        f'<p class="winner">Vencedor sugerido: <strong>'
        f"{_escape(winner_text)}</strong></p>\n"
        f"{thresholds_html}"
        f"{execution_notes_html}"
        f'<nav class="actions">{"".join(engine_buttons)}</nav>\n'
        "</header>\n"
        "<main>\n"
        "<section>\n<h2>Comparação lado a lado</h2>\n"
        '<table class="comparison-table"><thead><tr>'
        "<th>Critério</th><th>vf-cut</th><th>vf-decup</th><th>Status</th>"
        "</tr></thead><tbody>\n"
        + "\n".join(rows)
        + "\n</tbody></table>\n</section>\n"
        "<section>\n<h2>Linha do tempo (intervalos mantidos e cortados)</h2>\n"
        + timeline_svg
        + "\n</section>\n"
        "<section>\n<h2>Diff textual palavra a palavra</h2>\n"
        + diff_table
        + "\n</section>\n"
        + warnings_html
        + "\n</main>\n</body>\n</html>\n"
    )
    write_text_atomic(target, generated)
    return target


__all__ = [
    "CompositeStatus",
    "DecupComparisonReport",
    "DecupEngineMetrics",
    "GoldenMode",
    "GoldenReferenceSpec",
    "ReferenceMode",
    "build_decup_comparison",
    "compute_composite_status",
    "derive_baseline_golden",
    "evaluate_decup_against_golden",
    "golden_from_value",
    "normalize_text_words",
    "normalize_words",
    "render_decup_comparison_html",
]
