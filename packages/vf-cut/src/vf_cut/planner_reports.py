"""Markdown/CSV report rendering and artifact writers for cut planning."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from vf_core.contracts import (
    AudioEnvelope,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    write_json_atomic,
)
from vf_core.transcript import sanitize_transcript_text
from vf_core.workspace import write_text_atomic

from .acoustic import estimate_noise_floor_db
from .models import (
    SAMPLE_RATE,
    AtomicClip,
    CutMode,
    CutPlan,
    RiskyCut,
    frame_to_sample,
)
from .planner_gates import _clip_text_tokens

RISKY_CUT_MARGIN_DB = 20.0
RISKY_CUT_ABSOLUTE_FLOOR_DB = -28.0
RISKY_CUT_MARGIN_CAP_DB = 65.0


@dataclass(frozen=True)
class JoinDecision:
    index: int
    boundary_sample: int
    requested: CutMode
    applied: CutMode
    delta_samples: int
    reason: str


@dataclass
class PlanBuild:
    plan: CutPlan
    decisions: list[JoinDecision]
    clips: list[AtomicClip] = field(default_factory=list)
    auto_retake_ids: list[int] = field(default_factory=list)


def _clamp_seconds(value: float, upper: float) -> float:
    return max(0.0, min(value, upper))


def build_edited_transcript(
    plan: CutPlan,
    clips: Sequence[AtomicClip],
    *,
    language: str = "pt",
    edited_video: str = "",
    aligned_clip_ids: Sequence[int] | None = None,
    glossary: Sequence[str] | None = None,
    text_corrections: dict[str, str] | None = None,
) -> EditedTranscript:
    aligned_ids = (
        set(plan.aligned_clip_ids)
        if aligned_clip_ids is None
        else set(aligned_clip_ids)
    )
    dropped = set(plan.dropped_clip_ids)
    kept = [
        clip
        for clip in clips
        if clip.clip_id not in dropped and clip.kind == "speech"
    ]
    duration = plan.edited_duration_sec
    sentences: list[EditedSentence] = []
    last_word_end = 0.0
    last_sentence_end = 0.0
    sentence_id = 0
    for segment in sorted(
        plan.segments,
        key=lambda item: item.timeline_in_frame,
    ):
        segment_source_in = segment.audio_source_in_sample
        segment_source_out = segment.audio_source_out_sample
        offset_samples = (
            segment.audio_timeline_in_sample
            - segment.audio_source_in_sample
        )
        for clip in sorted(kept, key=lambda item: item.start_sample):
            clipped_clip_start = max(
                clip.start_sample,
                segment_source_in,
            )
            clipped_clip_end = min(
                clip.end_sample,
                segment_source_out,
            )
            if clipped_clip_end <= clipped_clip_start:
                continue
            words: list[EditedWord] = []
            for word in clip.words:
                clipped_start = max(
                    word.start_sample,
                    segment_source_in,
                )
                clipped_end = min(
                    word.end_sample,
                    segment_source_out,
                )
                if clipped_end <= clipped_start:
                    continue
                edited_start = _clamp_seconds(
                    (clipped_start + offset_samples) / SAMPLE_RATE,
                    duration,
                )
                edited_end = _clamp_seconds(
                    (clipped_end + offset_samples) / SAMPLE_RATE,
                    duration,
                )
                edited_end = max(edited_start, edited_end)
                if edited_start < last_word_end:
                    edited_start = last_word_end
                    edited_end = max(edited_start, edited_end)
                words.append(
                    EditedWord(
                        word=word.text,
                        edited_start_sec=round(edited_start, 6),
                        edited_end_sec=round(edited_end, 6),
                        source_start_sec=round(
                            clipped_start / SAMPLE_RATE,
                            6,
                        ),
                        source_end_sec=round(
                            clipped_end / SAMPLE_RATE,
                            6,
                        ),
                        clip_id=str(clip.clip_id),
                        prob=(
                            word.probability
                            if word.probability is not None
                            else 1.0
                        ),
                        timing_source=(
                            "ctc"
                            if clip.clip_id in aligned_ids
                            else "whisper"
                        ),
                    )
                )
                last_word_end = edited_end
            if not words and (clip.words or not clip.text.strip()):
                continue
            sentence_start = _clamp_seconds(
                (clipped_clip_start + offset_samples) / SAMPLE_RATE,
                duration,
            )
            sentence_end = _clamp_seconds(
                (clipped_clip_end + offset_samples) / SAMPLE_RATE,
                duration,
            )
            sentence_end = max(sentence_start, sentence_end)
            if sentence_start < last_sentence_end:
                sentence_start = last_sentence_end
                sentence_end = max(sentence_start, sentence_end)
            text = (
                " ".join(word.word for word in words)
                if words
                else clip.text.strip()
            )
            sentences.append(
                EditedSentence(
                    id=sentence_id,
                    clip_id=str(clip.clip_id),
                    edited_start_sec=round(sentence_start, 6),
                    edited_end_sec=round(sentence_end, 6),
                    source_start_sec=round(
                        clipped_clip_start / SAMPLE_RATE,
                        6,
                    ),
                    source_end_sec=round(
                        clipped_clip_end / SAMPLE_RATE,
                        6,
                    ),
                    text=text,
                    words=words,
                )
            )
            sentence_id += 1
            last_sentence_end = sentence_end
    transcript = EditedTranscript(
        origin="vf_cut",
        language=language,
        source_video=str(Path(plan.source_path).resolve()),
        edited_video=edited_video,
        fps_num=plan.media.fps_num,
        fps_den=plan.media.fps_den,
        width=plan.media.width,
        height=plan.media.height,
        edited_duration_sec=duration,
        sentences=sentences,
    )
    return sanitize_transcript_text(
        transcript,
        glossary=tuple(glossary or ()),
        replacements=text_corrections or None,
    )


def build_source_transcript(
    plan: CutPlan,
    clips: Sequence[AtomicClip],
    *,
    language: str = "pt",
) -> EditedTranscript:
    """Pre-decupagem transcript: every speech clip in source time."""
    sentences: list[EditedSentence] = []
    for clip in sorted(
        (c for c in clips if c.kind == "speech"),
        key=lambda item: item.start_sample,
    ):
        words = [
            EditedWord(
                word=word.text,
                edited_start_sec=round(
                    word.start_sample / SAMPLE_RATE, 6
                ),
                edited_end_sec=round(
                    word.end_sample / SAMPLE_RATE, 6
                ),
                source_start_sec=round(
                    word.start_sample / SAMPLE_RATE, 6
                ),
                source_end_sec=round(
                    word.end_sample / SAMPLE_RATE, 6
                ),
                clip_id=str(clip.clip_id),
                prob=(
                    word.probability
                    if word.probability is not None
                    else 1.0
                ),
            )
            for word in clip.words
        ]
        sentences.append(
            EditedSentence(
                id=len(sentences),
                clip_id=str(clip.clip_id),
                edited_start_sec=round(
                    clip.start_sample / SAMPLE_RATE, 6
                ),
                edited_end_sec=round(
                    clip.end_sample / SAMPLE_RATE, 6
                ),
                source_start_sec=round(
                    clip.start_sample / SAMPLE_RATE, 6
                ),
                source_end_sec=round(
                    clip.end_sample / SAMPLE_RATE, 6
                ),
                text=(
                    " ".join(word.word for word in words)
                    if words
                    else clip.text.strip()
                ),
                words=words,
            )
        )
    return EditedTranscript(
        origin="vf_cut",
        language=language,
        source_video=str(Path(plan.source_path).resolve()),
        fps_num=plan.media.fps_num,
        fps_den=plan.media.fps_den,
        width=plan.media.width,
        height=plan.media.height,
        edited_duration_sec=float(plan.media.duration_sec),
        sentences=sentences,
    )


def build_edited_audio_envelope(
    plan: CutPlan,
    rms_db_10ms: np.ndarray,
) -> AudioEnvelope:
    """Map 10 ms RMS bins exactly over the kept plan segments."""
    rms = np.asarray(rms_db_10ms, dtype=np.float64).ravel()
    samples_per_bin = max(1, SAMPLE_RATE // 100)
    bins: list[float] = []
    for segment in sorted(
        plan.segments, key=lambda item: item.timeline_in_frame
    ):
        start_bin = int(segment.audio_source_in_sample) // samples_per_bin
        end_bin = int(
            -(-int(segment.audio_source_out_sample) // samples_per_bin)
        )
        start_bin = max(0, min(start_bin, len(rms)))
        end_bin = max(start_bin, min(end_bin, len(rms)))
        bins.extend(
            round(float(value), 3) for value in rms[start_bin:end_bin]
        )
    noise_floor = (
        estimate_noise_floor_db(np.asarray(bins, dtype=np.float64))
        if bins
        else -55.0
    )
    return AudioEnvelope(
        sample_rate=16000,
        hop_ms=10,
        noise_floor_db=round(float(noise_floor), 3),
        rms_db_10ms=bins,
    )


def write_edited_transcript(
    work_dir: Path,
    plan: CutPlan,
    clips: Sequence[AtomicClip],
    *,
    language: str = "pt",
    edited_video: str = "",
    glossary: Sequence[str] | None = None,
) -> Path:
    transcript = build_edited_transcript(
        plan,
        clips,
        language=language,
        edited_video=edited_video,
        glossary=glossary,
    )
    return write_json_atomic(
        Path(work_dir) / "edited_transcript.json",
        transcript,
    )


def _nearest_clip(
    clips: Sequence[AtomicClip],
    sample: int,
) -> AtomicClip | None:
    if not clips:
        return None
    return min(
        clips,
        key=lambda clip: min(
            abs(sample - clip.start_sample),
            abs(sample - clip.end_sample),
        ),
    )


def _clip_edge_word(clip: AtomicClip, edge: str) -> str:
    tokens = _clip_text_tokens(clip.text)
    if not tokens:
        return ""
    return tokens[0] if edge == "start" else tokens[-1]


def audit_risky_cuts(
    plan: CutPlan,
    rms_db_10ms: np.ndarray | None,
    *,
    noise_floor_db: float | None = None,
    margin_db: float = RISKY_CUT_MARGIN_DB,
    clips: Sequence[AtomicClip] | None = None,
) -> list[RiskyCut]:
    """List cut edges whose source energy is above the noise floor margin.

    This is a read-only audit: it never mutates segments, removed segments or
    the edited duration.
    """
    if rms_db_10ms is None:
        return []
    rms = np.asarray(rms_db_10ms, dtype=np.float64)
    if rms.ndim != 1 or rms.size == 0:
        return []

    floor = (
        estimate_noise_floor_db(rms)
        if noise_floor_db is None
        else float(noise_floor_db)
    )
    threshold = max(floor + margin_db, RISKY_CUT_ABSOLUTE_FLOOR_DB)
    fps_num = plan.media.fps_num
    fps_den = plan.media.fps_den
    sample_rate = plan.media.sample_rate
    bin_samples = max(1, sample_rate // 100)
    total_frames = plan.media.total_frames

    risky: list[RiskyCut] = []
    for segment in plan.segments:
        edges = (
            ("start", segment.source_in_frame, segment.timeline_in_frame),
            ("end", segment.source_out_frame, segment.timeline_out_frame),
        )
        for edge, source_frame, timeline_frame in edges:
            if source_frame <= 0 or source_frame >= total_frames:
                continue
            source_sample = frame_to_sample(
                source_frame, fps_num, fps_den, sample_rate
            )
            index = source_sample // bin_samples
            if index >= rms.size:
                continue
            edge_db = float(rms[index])
            if not np.isfinite(edge_db) or edge_db <= threshold:
                continue
            edit_sample = frame_to_sample(
                timeline_frame, fps_num, fps_den, SAMPLE_RATE
            )
            matched = _nearest_clip(clips, source_sample) if clips else None
            if matched is not None:
                clip_id = f"C{matched.clip_id}"
                nearby_word = _clip_edge_word(matched, edge)
            else:
                clip_id = segment.clip_id
                nearby_word = ""
            risky.append(
                RiskyCut(
                    clip_id=clip_id,
                    edge=edge,
                    edit_sec=edit_sample / SAMPLE_RATE,
                    source_sec=source_sample / sample_rate,
                    edge_db=edge_db,
                    margin_above_floor_db=min(
                        edge_db - floor,
                        RISKY_CUT_MARGIN_CAP_DB,
                    ),
                    nearby_word=nearby_word,
                )
            )
    return risky


def _format_seconds(sample: int) -> str:
    return f"{sample / SAMPLE_RATE:.3f}"


def _render_audit(build: PlanBuild) -> str:
    plan = build.plan
    stats = plan.stats
    lines = [
        "# Cut Audit",
        "",
        f"**Source:** `{plan.source_path}`",
        f"**Source duration:** {plan.media.duration_sec:.3f} s",
        f"**Edited duration:** {plan.edited_duration_sec:.3f} s",
        f"**Profile:** `{plan.aggressiveness}`",
        f"**Cut mode:** `{plan.cut_mode}`",
        f"**Cut offset:** {plan.cut_offset_ms} ms",
        f"**Handle check:** {plan.handle_check}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "| --- | --- |",
        f"| segment_count | {stats.segment_count} |",
        f"| removed_count | {stats.removed_count} |",
        f"| applied_offsets_count | {stats.applied_offsets_count} |",
        f"| skipped_offsets_count | {stats.skipped_offsets_count} |",
        f"| clamped_offsets_count | {stats.clamped_offsets_count} |",
        f"| rms_protected_edges | {stats.rms_protected_edges} |",
        f"| auto_dropped_hallucinations | {stats.auto_dropped_hallucinations} |",
        f"| auto_dropped_retakes | {stats.auto_dropped_retakes} |",
        f"| confirmed_keep_clip_ids | {plan.confirmed_keep_clip_ids} |",
        f"| confirm_drop_clip_ids | {plan.confirm_drop_clip_ids} |",
        f"| confirm_verify_clip_ids | {plan.confirm_verify_clip_ids} |",
        f"| aligned_clip_ids | {plan.aligned_clip_ids} |",
        f"| aligner_error | {plan.aligner_error} |",
        "",
        "## Zero-repetition gate",
        "",
        f"**repetition_gate_passed:** {plan.repetition_gate_passed}",
        f"**offset_status:** {plan.offset_status}",
        "",
    ]

    if plan.residual_repetitions:
        lines.extend(
            [
                "## Residual repetitions",
                "",
                "| Kind | Clips | Snippet | Similarity |",
                "| --- | --- | --- | --- |",
            ]
        )
        for residual in plan.residual_repetitions:
            lines.append(
                f"| {residual.kind} | {residual.sentence_ids} "
                f"| {residual.snippet} | {residual.similarity:.3f} |"
            )
        lines.append("")
    else:
        lines.extend(["No residual repetitions.", ""])

    if build.decisions:
        lines.extend(
            [
                "## Joins",
                "",
                "| # | Boundary (s) | Requested | Applied | Delta (ms) | Reason |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for decision in build.decisions:
            lines.append(
                f"| {decision.index} | {_format_seconds(decision.boundary_sample)} "
                f"| {decision.requested} | {decision.applied} "
                f"| {decision.delta_samples / 48:.0f} | {decision.reason} |"
            )
    else:
        lines.extend(["## Joins", "", "No internal joins."])

    gaps = sorted(
        (
            removed
            for removed in plan.removed_segments
            if (
                removed.source_out_sample - removed.source_in_sample
            )
            / SAMPLE_RATE
            > 10.0
        ),
        key=lambda item: (
            item.source_out_sample - item.source_in_sample
        ),
        reverse=True,
    )[:10]
    if gaps:
        lines.extend(
            [
                "",
                "## Maiores Gaps Removidos (> 10 s)",
                "",
                "| In (s) | Out (s) | Duration (s) | Reason |",
                "| --- | --- | --- | --- |",
            ]
        )
        for removed in gaps:
            duration = (
                removed.source_out_sample - removed.source_in_sample
            ) / SAMPLE_RATE
            lines.append(
                f"| {_format_seconds(removed.source_in_sample)} "
                f"| {_format_seconds(removed.source_out_sample)} "
                f"| {duration:.3f} | {removed.reason} |"
            )

    lines.extend(
        [
            "",
            "## Removed segments",
            "",
        ]
    )
    if plan.removed_segments:
        lines.extend(
            [
                "| In (s) | Out (s) | Reason |",
                "| --- | --- | --- |",
            ]
        )
        for removed in plan.removed_segments:
            lines.append(
                f"| {_format_seconds(removed.source_in_sample)} "
                f"| {_format_seconds(removed.source_out_sample)} "
                f"| {removed.reason} |"
            )
    else:
        lines.append("No removed segments.")

    lines.append("")
    return "\n".join(lines)


def _mmss_d(seconds: float) -> str:
    tenths = max(0, int(round(seconds * 10.0)))
    minutes, remaining_tenths = divmod(tenths, 600)
    return f"{minutes:02d}:{remaining_tenths / 10.0:04.1f}"


def _manifest_glossary(work_dir: Path) -> list[str]:
    import json as _json

    manifest_path = Path(work_dir) / "manifest.json"
    if not manifest_path.is_file():
        return []
    try:
        payload = _json.loads(
            manifest_path.read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        return []
    raw = payload.get("glossary") if isinstance(payload, dict) else None
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if isinstance(item, str) and item]


def _mmss_ss(seconds: float) -> str:
    hundredths = max(0, int(round(float(seconds) * 100.0)))
    minutes, remaining = divmod(hundredths, 6000)
    return f"{minutes:02d}:{remaining / 100.0:05.2f}"


def _source_to_edit_sec(plan: CutPlan, source_sample: int) -> float:
    segments = sorted(
        plan.segments,
        key=lambda item: item.audio_timeline_in_sample,
    )
    for segment in segments:
        source_in = int(segment.audio_source_in_sample)
        source_out = int(segment.audio_source_out_sample)
        if source_in <= source_sample <= source_out:
            offset = source_sample - source_in
            return max(
                0.0,
                (
                    int(segment.audio_timeline_in_sample) + offset
                )
                / SAMPLE_RATE,
            )
    if not segments:
        return 0.0
    before = [
        segment
        for segment in segments
        if int(segment.audio_source_in_sample) <= source_sample
    ]
    if before:
        last = max(
            before,
            key=lambda item: int(item.audio_source_out_sample),
        )
        return max(
            0.0,
            int(last.audio_timeline_out_sample) / SAMPLE_RATE,
        )
    return max(
        0.0,
        int(segments[0].audio_timeline_in_sample) / SAMPLE_RATE,
    )


def _edit_to_source_sec(plan: CutPlan, edit_sec: float) -> float:
    edit_sample = int(round(max(0.0, float(edit_sec)) * SAMPLE_RATE))
    segments = sorted(
        plan.segments,
        key=lambda item: item.audio_timeline_in_sample,
    )
    for segment in segments:
        timeline_in = int(segment.audio_timeline_in_sample)
        timeline_out = int(segment.audio_timeline_out_sample)
        if timeline_in <= edit_sample <= timeline_out:
            source_sample = (
                int(segment.audio_source_in_sample)
                + edit_sample
                - timeline_in
            )
            return max(0, source_sample) / SAMPLE_RATE
    if not segments:
        return max(0.0, float(edit_sec))
    before = [
        segment
        for segment in segments
        if int(segment.audio_timeline_in_sample) <= edit_sample
    ]
    if before:
        last = max(
            before,
            key=lambda item: int(item.audio_timeline_out_sample),
        )
        return max(
            0.0,
            int(last.audio_source_out_sample) / SAMPLE_RATE,
        )
    return 0.0


def _clip_label(value: object) -> str:
    if isinstance(value, bool) or value is None:
        return "-"
    text = str(value).strip()
    if not text:
        return "-"
    if text.startswith(("C", "c", "clip")):
        return text
    return f"C{text}"


def _format_action(action: object) -> str:
    if isinstance(action, Mapping):
        if not action:
            return ""
        return json.dumps(
            dict(action),
            ensure_ascii=False,
            sort_keys=True,
        )
    if action is None:
        return ""
    return str(action)


def _review_checklist_entries(
    plan: CutPlan,
    clips: Sequence[AtomicClip],
) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    clips_by_id = {clip.clip_id: clip for clip in clips}
    for residual in plan.residual_repetitions:
        clip_ids = list(residual.sentence_ids)
        if not clip_ids:
            for ref in residual.word_refs:
                clip_id = ref.get("clip_id")
                if isinstance(clip_id, int) and clip_id not in clip_ids:
                    clip_ids.append(clip_id)
        clip_label = (
            ", ".join(_clip_label(item) for item in clip_ids)
            if clip_ids
            else "-"
        )
        source_sec = 0.0
        clip = clips_by_id.get(clip_ids[0]) if clip_ids else None
        if clip is not None:
            source_sec = clip.start_sample / SAMPLE_RATE
        edit_sec = (
            _source_to_edit_sec(
                plan, int(round(source_sec * SAMPLE_RATE))
            )
            if clip is not None
            else 0.0
        )
        entries.append(
            {
                "clip_id": clip_label,
                "kind": residual.kind,
                "edit_sec": edit_sec,
                "source_sec": source_sec,
                "text": residual.snippet,
                "action": _format_action(residual.suggested_action),
                "suggested_action": residual.suggested_action,
                "raw_text": residual.snippet,
            }
        )
    summary = plan.verify_summary
    if summary is not None:
        confirmed = set(plan.confirm_verify_clip_ids)
        for item in summary.heard_repetitions:
            if not isinstance(item, Mapping):
                continue
            raw_clip_ids = item.get("clip_ids")
            clip_ids = (
                list(raw_clip_ids)
                if isinstance(raw_clip_ids, list)
                else []
            )
            autocorrection = (
                item.get("autocorrection") is True
                and item.get("discard_range_suggestion")
            )
            if not autocorrection and any(
                clip_id in confirmed for clip_id in clip_ids
            ):
                continue
            edit_sec = float(item.get("edit_sec", 0.0) or 0.0)
            suggestion = item.get("discard_range_suggestion")
            source_sec: float | None = None
            if isinstance(suggestion, Mapping):
                raw_start = suggestion.get("start_sec")
                if isinstance(raw_start, (int, float)) and not isinstance(
                    raw_start, bool
                ):
                    source_sec = float(raw_start)
            elif isinstance(suggestion, (list, tuple)) and len(
                suggestion
            ) >= 2:
                raw_start = suggestion[0]
                if isinstance(raw_start, (int, float)) and not isinstance(
                    raw_start, bool
                ):
                    source_sec = float(raw_start)
            if source_sec is None:
                source_sec = _edit_to_source_sec(plan, edit_sec)
            text = str(
                item.get("words")
                or item.get("snippet")
                or item.get("kind")
                or "repetição ouvida"
            )
            action = _format_action(item.get("suggested_action"))
            if suggestion is not None:
                suggestion_text = _format_action(suggestion)
                action = (
                    f"{action}; discard_range={suggestion_text}"
                    if action
                    else f"discard_range={suggestion_text}"
                )
            clip_label = (
                ", ".join(_clip_label(entry) for entry in clip_ids)
                if clip_ids
                else "-"
            )
            entries.append(
                {
                    "clip_id": clip_label,
                    "kind": str(item.get("kind") or "heard_repetition"),
                    "edit_sec": edit_sec,
                    "source_sec": source_sec,
                    "text": text,
                    "action": action,
                    "suggested_action": item.get("suggested_action"),
                    "discard_suggestion": suggestion,
                    "raw_text": text,
                }
            )
        for item in summary.dead_silences:
            if not isinstance(item, Mapping):
                continue
            edit_sec = float(item.get("edit_sec", 0.0) or 0.0)
            duration_sec = float(item.get("duration_sec", 0.0) or 0.0)
            source_sec = _edit_to_source_sec(plan, edit_sec)
            nearby = item.get("nearby_clip_ids")
            clip_label = "-"
            if isinstance(nearby, list) and nearby:
                clip_label = ", ".join(
                    _clip_label(value) for value in nearby[:2]
                )
            entries.append(
                {
                    "clip_id": clip_label,
                    "kind": "dead_silence",
                    "edit_sec": edit_sec,
                    "source_sec": source_sec,
                    "text": f"silêncio morto ({duration_sec:.2f} s)",
                    "action": "revisar silêncio morto",
                    "discard_suggestion": {
                        "start_sec": round(source_sec, 6),
                        "end_sec": round(source_sec + duration_sec, 6),
                        "reason": "dead_silence",
                    },
                    "raw_text": "silêncio morto",
                }
            )
    for warning in plan.destructive_drop_warnings:
        source_sec = float(warning.source_start_sec)
        edit_sec = _source_to_edit_sec(
            plan, int(round(source_sec * SAMPLE_RATE))
        )
        entries.append(
            {
                "clip_id": _clip_label(warning.clip_id),
                "kind": "destructive_drop_warning",
                "edit_sec": edit_sec,
                "source_sec": source_sec,
                "text": warning.text,
                "action": warning.note,
                "raw_text": warning.text,
            }
        )
    for warning in plan.broken_continuity_warnings:
        clip = clips_by_id.get(warning.clip_id)
        source_sec = (
            clip.start_sample / SAMPLE_RATE if clip is not None else 0.0
        )
        edit_sec = (
            _source_to_edit_sec(
                plan, int(round(source_sec * SAMPLE_RATE))
            )
            if clip is not None
            else 0.0
        )
        text = (
            f"começa com “{warning.starts_with}”; "
            f"descartados {warning.dropped_between_ids}"
        )
        entries.append(
            {
                "clip_id": _clip_label(warning.clip_id),
                "kind": "broken_continuity_warning",
                "edit_sec": edit_sec,
                "source_sec": source_sec,
                "text": text,
                "action": warning.note,
                "raw_text": text,
            }
        )
    return entries


def _md_cell(value: object) -> str:
    text = str(value if value is not None else "")
    text = text.replace("\r", " ").replace("\n", " ")
    return text.replace("|", "\\|")


def _trim_keys() -> set[str]:
    return {
        "clip_id",
        "trim_start_at_word_index",
        "trim_end_before_word_index",
        "excise_ranges",
        "expected_start_word",
        "expected_end_before_word",
        "force",
    }


def _merge_trim_actions(
    actions: Sequence[dict[str, object]],
    clips_by_id: Mapping[int, AtomicClip],
) -> dict[str, object] | None:
    if not actions:
        return None
    clip_id = actions[0].get("clip_id")
    if not isinstance(clip_id, int) or isinstance(clip_id, bool):
        return None
    clip = clips_by_id.get(clip_id)
    starts: list[tuple[int, dict[str, object]]] = []
    ends: list[tuple[int, dict[str, object]]] = []
    excises: list[dict[str, object]] = []
    for action in actions:
        raw_start = action.get("trim_start_at_word_index")
        if isinstance(raw_start, int) and not isinstance(raw_start, bool):
            starts.append((raw_start, action))
        raw_end = action.get("trim_end_before_word_index")
        if isinstance(raw_end, int) and not isinstance(raw_end, bool):
            ends.append((raw_end, action))
        raw_ranges = action.get("excise_ranges")
        if isinstance(raw_ranges, list):
            for item in raw_ranges:
                if isinstance(item, dict):
                    excises.append(dict(item))
    merged: dict[str, object] = {"clip_id": clip_id}
    word_count = len(clip.words) if clip is not None else None
    if starts:
        start_index, start_action = max(starts, key=lambda item: item[0])
        if word_count is None or 0 < start_index < word_count:
            merged["trim_start_at_word_index"] = start_index
            expected = start_action.get("expected_start_word")
            if not expected and clip is not None and 0 <= start_index < len(clip.words):
                expected = clip.words[start_index].text
            if expected:
                merged["expected_start_word"] = expected
    if ends:
        end_index, end_action = min(ends, key=lambda item: item[0])
        if word_count is None or 0 < end_index < word_count:
            merged["trim_end_before_word_index"] = end_index
            expected = end_action.get("expected_end_before_word")
            if not expected and clip is not None and 0 <= end_index < len(clip.words):
                expected = clip.words[end_index].text
            if expected:
                merged["expected_end_before_word"] = expected
    if (
        "trim_start_at_word_index" in merged
        and "trim_end_before_word_index" in merged
        and int(merged["trim_end_before_word_index"]) <= int(merged["trim_start_at_word_index"])
    ):
        merged.pop("trim_start_at_word_index", None)
        merged.pop("expected_start_word", None)
        merged.pop("trim_end_before_word_index", None)
        merged.pop("expected_end_before_word", None)
    cleaned_excises: list[dict[str, object]] = []
    for raw in sorted(
        excises,
        key=lambda item: (
            int(item.get("start_word_index", 0)),
            int(item.get("end_before_word_index", 0)),
        ),
    ):
        raw_start = raw.get("start_word_index")
        raw_end = raw.get("end_before_word_index")
        if (
            isinstance(raw_start, bool)
            or isinstance(raw_end, bool)
            or not isinstance(raw_start, int)
            or not isinstance(raw_end, int)
            or raw_end <= raw_start
        ):
            continue
        cleaned = dict(raw)
        if clip is not None and clip.words:
            if 0 <= raw_start < len(clip.words):
                cleaned["expected_start_word"] = clip.words[raw_start].text
            end_check = min(raw_end, len(clip.words) - 1)
            cleaned["expected_end_before_word"] = clip.words[end_check].text
        if cleaned_excises and raw_start <= int(
            cleaned_excises[-1].get("end_before_word_index", 0)
        ):
            previous = cleaned_excises[-1]
            previous_end = int(previous.get("end_before_word_index", 0))
            if raw_end > previous_end:
                previous["end_before_word_index"] = raw_end
                if "expected_end_before_word" in cleaned:
                    previous["expected_end_before_word"] = cleaned[
                        "expected_end_before_word"
                    ]
            continue
        cleaned_excises.append(cleaned)
    if cleaned_excises:
        merged["excise_ranges"] = cleaned_excises
    if any(action.get("force") is True for action in actions):
        merged["force"] = True
    has_trim = any(
        key in merged
        for key in (
            "trim_start_at_word_index",
            "trim_end_before_word_index",
            "excise_ranges",
        )
    )
    return merged if has_trim else None


def _range_already_removed(
    start_sec: float,
    end_sec: float,
    plan: CutPlan | None,
) -> bool:
    if plan is None or not plan.removed_segments:
        return False
    start_sample = int(round(float(start_sec) * SAMPLE_RATE))
    end_sample = int(round(float(end_sec) * SAMPLE_RATE))
    for segment in plan.removed_segments:
        overlap = min(end_sample, segment.source_out_sample) - max(
            start_sample, segment.source_in_sample
        )
        if overlap <= 0:
            continue
        if overlap >= max(1, end_sample - start_sample):
            return True
    return False


def _strip_dropped_keep_refs(
    action: Mapping[str, object],
    dropped_ids: set[int],
) -> dict[str, object]:
    cleaned = dict(action)
    for key in ("keep_clip_id", "keep_last_take_clip_id"):
        raw = cleaned.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool) and raw in dropped_ids:
            cleaned.pop(key, None)
        elif isinstance(raw, list) and any(
            isinstance(item, int) and item in dropped_ids for item in raw
        ):
            remaining = [
                item for item in raw
                if not (isinstance(item, int) and item in dropped_ids)
            ]
            if remaining:
                cleaned[key] = remaining
            else:
                cleaned.pop(key, None)
    if "keep_last_take" in cleaned and not any(
        key in cleaned for key in ("keep_clip_id", "keep_last_take_clip_id")
    ):
        cleaned.pop("keep_last_take", None)
    return cleaned


def _patch_template_from_entries(
    work_dir: Path,
    entries: Sequence[Mapping[str, object]],
    *,
    plan: CutPlan | None = None,
    clips: Sequence[AtomicClip] = (),
) -> dict[str, object]:
    dropped_ids = set(plan.dropped_clip_ids) if plan is not None else set()
    clips_by_id = {clip.clip_id: clip for clip in clips}
    kept_ids = (
        {clip.clip_id for clip in clips if clip.clip_id not in dropped_ids}
        if clips
        else None
    )

    def _is_kept(clip_id: object) -> bool:
        if not isinstance(clip_id, int) or isinstance(clip_id, bool):
            return False
        if clip_id in dropped_ids:
            return False
        return kept_ids is None or clip_id in kept_ids

    drops: list[int] = []
    trim_actions: list[dict[str, object]] = []
    discard_ranges: list[dict[str, object]] = []
    review_items: list[dict[str, object]] = []
    trim_keys = _trim_keys()
    seen_ranges: set[tuple[float, float]] = set()

    for entry in entries:
        action = entry.get("suggested_action")
        if isinstance(action, Mapping):
            raw_drops = action.get("drop_clip_ids")
            if isinstance(raw_drops, list):
                for clip_id in raw_drops:
                    if _is_kept(clip_id) and clip_id not in drops:
                        drops.append(int(clip_id))
            if any(
                key in action
                and key
                in {
                    "trim_start_at_word_index",
                    "trim_end_before_word_index",
                    "excise_ranges",
                }
                for key in action
            ):
                trim_clip_id = action.get("clip_id")
                if _is_kept(trim_clip_id):
                    trim_payload = {
                        str(key): value
                        for key, value in action.items()
                        if key in trim_keys
                    }
                    if trim_payload:
                        trim_actions.append(trim_payload)
        suggestion = entry.get("discard_suggestion")
        parsed_range: tuple[float, float, str] | None = None
        if isinstance(suggestion, Mapping):
            raw_start = suggestion.get("start_sec")
            raw_end = suggestion.get("end_sec")
            if (
                isinstance(raw_start, (int, float))
                and not isinstance(raw_start, bool)
                and isinstance(raw_end, (int, float))
                and not isinstance(raw_end, bool)
                and float(raw_end) > float(raw_start) >= 0.0
            ):
                parsed_range = (
                    float(raw_start),
                    float(raw_end),
                    str(
                        suggestion.get("reason")
                        or "verify_heard_repetition"
                    ),
                )
        elif isinstance(suggestion, (list, tuple)) and len(suggestion) >= 2:
            raw_start, raw_end = suggestion[0], suggestion[1]
            if (
                isinstance(raw_start, (int, float))
                and not isinstance(raw_start, bool)
                and isinstance(raw_end, (int, float))
                and not isinstance(raw_end, bool)
                and float(raw_end) > float(raw_start) >= 0.0
            ):
                parsed_range = (
                    float(raw_start),
                    float(raw_end),
                    "verify_heard_repetition",
                )
        if parsed_range is not None:
            raw_start, raw_end, reason = parsed_range
            key = (round(raw_start, 6), round(raw_end, 6))
            if (
                key not in seen_ranges
                and not _range_already_removed(raw_start, raw_end, plan)
            ):
                seen_ranges.add(key)
                discard_ranges.append(
                    {
                        "start_sec": key[0],
                        "end_sec": key[1],
                        "reason": reason,
                    }
                )
        item_action = entry.get("action", "")
        if isinstance(action, Mapping) and dropped_ids:
            item_action = _format_action(
                _strip_dropped_keep_refs(action, dropped_ids)
            )
        review_items.append(
            {
                "clip_id": entry.get("clip_id"),
                "kind": entry.get("kind"),
                "edit_sec": round(float(entry.get("edit_sec", 0.0)), 3),
                "source_sec": round(
                    float(entry.get("source_sec", 0.0)), 3
                ),
                "text": entry.get("raw_text", entry.get("text", "")),
                "action": item_action,
            }
        )

    drop_set = set(drops)
    trims_by_clip: dict[int, list[dict[str, object]]] = {}
    for action in trim_actions:
        clip_id = int(action["clip_id"])  # type: ignore[arg-type]
        if clip_id in drop_set:
            continue
        trims_by_clip.setdefault(clip_id, []).append(action)
    merged_trims: list[dict[str, object]] = []
    for clip_id in sorted(trims_by_clip):
        merged = _merge_trim_actions(trims_by_clip[clip_id], clips_by_id)
        if merged is not None and clip_id not in drop_set:
            merged_trims.append(merged)
    return {
        "version": 1,
        "work_dir": str(Path(work_dir).resolve()),
        "update_mode": "merge",
        "add_discard_clip_ids": drops,
        "add_trim_clips": merged_trims,
        "discard_ranges": discard_ranges,
        "confirm_drop_clip_ids": [],
        "confirm_verify_clip_ids": [],
        "review_items": review_items,
        "usage": (
            "Edite este template e passe via "
            "'--review-patch @review_patch_template.json' no vf-cut."
        ),
    }


def write_review_checklist(
    work_dir: Path,
    plan: CutPlan,
    clips: Sequence[AtomicClip],
) -> Path:
    work = Path(work_dir)
    entries = _review_checklist_entries(plan, clips)
    lines = ["# Review Checklist", ""]
    if not entries:
        lines.extend(
            [
                "## Status",
                "",
                "Nenhuma pendência de revisão.",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "| clip_id | tipo | edit_sec | source_sec | texto | ação | comando |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        command = (
            f'vf-cut plan "{work}" --update-mode merge '
            "--review-patch '@review_patch_template.json'"
        )
        for entry in entries:
            lines.append(
                "| "
                + " | ".join(
                    [
                        _md_cell(entry.get("clip_id")),
                        _md_cell(entry.get("kind")),
                        _mmss_ss(float(entry.get("edit_sec", 0.0))),
                        _mmss_ss(float(entry.get("source_sec", 0.0))),
                        _md_cell(entry.get("text")),
                        _md_cell(entry.get("action")),
                        _md_cell(command),
                    ]
                )
                + " |"
            )
        lines.extend(
            [
                "",
                "Template JSON complementar: `review_patch_template.json`.",
                "No PowerShell use aspas simples: "
                "`'@review_patch_template.json'`.",
                "",
            ]
        )
    checklist_path = write_text_atomic(
        work / "review_checklist.md",
        "\n".join(lines),
        encoding="utf-8",
    )
    template_path = work / "review_patch_template.json"
    if entries:
        template = _patch_template_from_entries(
            work,
            entries,
            plan=plan,
            clips=clips,
        )
        write_json_atomic(template_path, template)
    else:
        template_path.unlink(missing_ok=True)
    return checklist_path


def _write_outputs(
    work_dir: Path,
    build: PlanBuild,
    *,
    language: str = "pt",
) -> tuple[Path, Path]:
    plan_path = work_dir / "cut_plan.json"
    audit_path = work_dir / "cut_audit.md"
    write_text_atomic(
        plan_path,
        build.plan.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    write_text_atomic(audit_path, _render_audit(build), encoding="utf-8")
    write_review_checklist(work_dir, build.plan, build.clips)
    write_edited_transcript(
        work_dir,
        build.plan,
        build.clips,
        language=language,
        glossary=_manifest_glossary(work_dir),
    )
    return plan_path, audit_path


def _clip_text_in_range(
    clip: AtomicClip,
    start_sample: int,
    end_sample: int,
) -> str:
    if not clip.words:
        return clip.text
    return " ".join(
        word.text
        for word in clip.words
        if word.end_sample > start_sample
        and word.start_sample < end_sample
    )


def _write_clip_review_artifacts(
    work_dir: Path,
    plan: CutPlan,
    clips: Sequence[AtomicClip],
    *,
    auto_retake_ids: Sequence[int] = (),
) -> None:
    fps_num = plan.media.fps_num
    fps_den = plan.media.fps_den
    kept = {
        clip.clip_id: clip
        for clip in clips
        if clip.clip_id not in set(plan.dropped_clip_ids)
    }
    lines = [
        "# Review Script",
        "",
        "## Sumário",
        "",
        f"- edited_duration: {plan.edited_duration_sec:.3f} s",
        f"- segment_count: {len(plan.segments)}",
        f"- kept_clips: {len(kept)}",
        f"- dropped_clips: {len(plan.dropped_clip_ids)}",
        f"- risky_cuts: {len(plan.risky_cuts)}",
        f"- review_flags: {len(plan.review_flags)}",
        f"- confirmed_keep_clip_ids: {plan.confirmed_keep_clip_ids}",
        f"- confirm_drop_clip_ids: {plan.confirm_drop_clip_ids}",
        f"- confirm_verify_clip_ids: {plan.confirm_verify_clip_ids}",
        f"- aligned_clip_ids: {plan.aligned_clip_ids}",
        f"- aligner_error: {plan.aligner_error}",
        "",
    ]
    lines.extend(["## Silêncios Longos Removidos (>= 30 s)", ""])
    if plan.long_silent_gaps:
        for gap in plan.long_silent_gaps:
            visual = gap.visual_kind
            if gap.visual_motion_score is not None:
                visual = f"{visual} ({gap.visual_motion_score:.3f})"
            lines.append(
                f"- SRC {_mmss_d(gap.source_start_sec)}–"
                f"{_mmss_d(gap.source_end_sec)} "
                f"({gap.duration_sec:.1f} s; edit "
                f"{_mmss_d(gap.edit_sec)}): {gap.reason}; "
                f"visual={visual}"
            )
    else:
        lines.append("Nenhum silêncio longo removido.")
    lines.append("")
    if plan.destructive_drop_warnings:
        lines.extend(["## Cortes Destrutivos a Confirmar", ""])
        for warning in plan.destructive_drop_warnings:
            lines.append(
                f"- C{warning.clip_id} "
                f"({warning.unique_content_words} palavras de conteúdo; "
                f"cobertura {warning.coverage_ratio:.0%}): "
                f"{warning.text}"
            )
        lines.append("")
    if plan.broken_continuity_warnings:
        lines.extend(["## Continuidade Suspeita", ""])
        for warning in plan.broken_continuity_warnings:
            lines.append(
                f"- C{warning.clip_id} após "
                f"C{warning.previous_kept_clip_id}: "
                f"descartados {warning.dropped_between_ids}; "
                f"começa com “{warning.starts_with}”"
            )
        lines.append("")
    for segment in plan.segments:
        source_in = frame_to_sample(
            segment.source_in_frame, fps_num, fps_den
        )
        source_out = frame_to_sample(
            segment.source_out_frame, fps_num, fps_den
        )
        timeline_in = frame_to_sample(
            segment.timeline_in_frame, fps_num, fps_den
        )
        timeline_out = frame_to_sample(
            segment.timeline_out_frame, fps_num, fps_den
        )
        members = [
            clip
            for clip in sorted(kept.values(), key=lambda item: item.start_sample)
            if clip.end_sample > source_in
            and clip.start_sample < source_out
        ]
        if not members:
            lines.append(
                f"- **[EDIT {_mmss_d(timeline_in / SAMPLE_RATE)}–"
                f"{_mmss_d(timeline_out / SAMPLE_RATE)} | "
                f"SRC {_mmss_d(source_in / SAMPLE_RATE)}–"
                f"{_mmss_d(source_out / SAMPLE_RATE)}]** "
                f"`{segment.clip_id}`: [sem texto]"
            )
            continue
        for clip in members:
            text = _clip_text_in_range(clip, source_in, source_out)
            lines.append(
                f"- **[EDIT {_mmss_d(timeline_in / SAMPLE_RATE)}–"
                f"{_mmss_d(timeline_out / SAMPLE_RATE)} | "
                f"SRC {_mmss_d(clip.start_sample / SAMPLE_RATE)}–"
                f"{_mmss_d(clip.end_sample / SAMPLE_RATE)}]** "
                f"C{clip.clip_id}: {text or '[sem texto]'}"
            )
    lines.extend(["", "## Trechos Sem Fala Mantidos", ""])
    non_speech = [
        clip for clip in kept.values()
        if clip.kind == "non_speech_audio"
    ]
    if non_speech:
        for clip in non_speech:
            lines.append(
                f"- C{clip.clip_id} SRC "
                f"{_mmss_d(clip.start_sample / SAMPLE_RATE)}–"
                f"{_mmss_d(clip.end_sample / SAMPLE_RATE)}: "
                f"{clip.text or '[música/ruído mantido]'}"
            )
    else:
        lines.append("Nenhum trecho sem fala mantido.")
    lines.extend(["", "## Gagueiras Internas (Revisar no Recut)", ""])
    stutters = [
        clip for clip in kept.values()
        if "INTERNAL_STUTTER" in clip.flags
    ]
    if stutters:
        for clip in stutters:
            lines.append(
                f"- C{clip.clip_id}: {clip.text} "
                "(não cortado automaticamente)"
            )
    else:
        lines.append("Nenhuma gagueira interna mantida.")
    lines.extend(["", "## Blocos Sem Texto (Conferir)", ""])
    empty_asr = [
        clip for clip in kept.values()
        if "EMPTY_ASR_CHECK" in clip.flags
    ]
    if empty_asr:
        for clip in empty_asr:
            lines.append(
                f"- C{clip.clip_id} SRC "
                f"{_mmss_d(clip.start_sample / SAMPLE_RATE)}–"
                f"{_mmss_d(clip.end_sample / SAMPLE_RATE)}: "
                "[sem texto] (ASR não retornou; bloco mantido)"
            )
    else:
        lines.append("Nenhum bloco sem texto.")
    lines.extend(["", "## Reinícios Internos (Revisar no Recut)", ""])
    restarts = [
        clip for clip in kept.values()
        if "INTERNAL_RESTART" in clip.flags
    ]
    if restarts:
        for clip in restarts:
            lines.append(
                f"- C{clip.clip_id}: {clip.text} "
                "(recomeço interno; não cortado automaticamente)"
            )
    else:
        lines.append("Nenhum reinício interno.")
    lines.extend(["", "## Cortes Arriscados", ""])
    if plan.risky_cuts:
        for risky in plan.risky_cuts:
            word = risky.nearby_word or "[sem palavra próxima]"
            lines.append(
                f"- {risky.clip_id} {risky.edge} "
                f"SRC {_mmss_d(risky.source_sec)}: "
                f"{risky.edge_db:.1f} dBFS ({word})"
            )
    else:
        lines.append("Nenhum corte arriscado.")
    lines.append("")
    write_text_atomic(
        work_dir / "review_script.md",
        "\n".join(lines),
        encoding="utf-8",
    )

    ordered = sorted(clips, key=lambda item: item.start_sample)
    next_by_id: dict[int, AtomicClip | None] = {}
    for index, clip in enumerate(ordered):
        next_by_id[clip.clip_id] = next(
            (
                item
                for item in ordered[index + 1 :]
                if item.clip_id not in set(plan.dropped_clip_ids)
            ),
            None,
        )
    diff_lines = [
        "# Clipes Descartados",
        "",
        "| Clipe | SRC | Motivo | Texto descartado | Próximo clipe mantido |",
        "| --- | --- | --- | --- | --- |",
    ]
    for clip in ordered:
        if clip.clip_id not in set(plan.dropped_clip_ids):
            continue
        next_clip = next_by_id.get(clip.clip_id)
        next_text = (
            f"C{next_clip.clip_id}: {next_clip.text or '[sem texto]'}"
            if next_clip is not None
            else "[fim]"
        )
        labels: list[str] = []
        if clip.clip_id in set(auto_retake_ids):
            labels.append("AUTO_RETAKE")
        if "HALLUCINATION" in clip.flags:
            labels.append("HALLUCINATION")
        reason = " + ".join(labels) if labels else "descartado manualmente"
        diff_lines.append(
            f"| C{clip.clip_id} | "
            f"{_mmss_d(clip.start_sample / SAMPLE_RATE)}–"
            f"{_mmss_d(clip.end_sample / SAMPLE_RATE)} | "
            f"{reason} | {clip.text or '[sem texto]'} | "
            f"{next_text} |"
        )
    write_text_atomic(
        work_dir / "dropped_clips_diff.md",
        "\n".join(diff_lines) + "\n",
        encoding="utf-8",
    )
    write_review_checklist(work_dir, plan, clips)


def _write_clip_csv(work_dir: Path, plan: CutPlan) -> None:
    with (work_dir / "cut_plan.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "clip_id",
                "source_in_s",
                "source_out_s",
                "timeline_in_s",
                "timeline_out_s",
                "duration_s",
                "applied_join_in",
            ],
        )
        writer.writeheader()
        for segment in plan.segments:
            source_in = frame_to_sample(
                segment.source_in_frame,
                plan.media.fps_num,
                plan.media.fps_den,
            )
            source_out = frame_to_sample(
                segment.source_out_frame,
                plan.media.fps_num,
                plan.media.fps_den,
            )
            timeline_in = frame_to_sample(
                segment.timeline_in_frame,
                plan.media.fps_num,
                plan.media.fps_den,
            )
            timeline_out = frame_to_sample(
                segment.timeline_out_frame,
                plan.media.fps_num,
                plan.media.fps_den,
            )
            writer.writerow(
                {
                    "clip_id": segment.clip_id,
                    "source_in_s": f"{source_in / SAMPLE_RATE:.3f}",
                    "source_out_s": f"{source_out / SAMPLE_RATE:.3f}",
                    "timeline_in_s": f"{timeline_in / SAMPLE_RATE:.3f}",
                    "timeline_out_s": f"{timeline_out / SAMPLE_RATE:.3f}",
                    "duration_s": f"{(source_out - source_in) / SAMPLE_RATE:.3f}",
                    "applied_join_in": segment.applied_join_in,
                }
            )
