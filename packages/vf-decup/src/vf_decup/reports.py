"""Reports and vf_core bridge artifacts for Word-Atomic cut plans."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Mapping, Sequence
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
    CutPlan,
    RiskyCut,
    WordGraph,
    frame_to_sample,
)

RISKY_CUT_MARGIN_DB = 20.0
RISKY_CUT_ABSOLUTE_FLOOR_DB = -28.0
RISKY_CUT_MARGIN_CAP_DB = 65.0


def _clamp_seconds(value: float, upper: float) -> float:
    return max(0.0, min(value, upper))


def build_edited_transcript(
    plan: CutPlan,
    graph: WordGraph,
    *,
    language: str = "pt",
    edited_video: str = "",
    glossary: Sequence[str] | None = None,
    text_corrections: dict[str, str] | None = None,
) -> EditedTranscript:
    """Build the edited EditedTranscript from kept WordNodes and segments."""
    words = sorted(
        (word for word in graph.words if not word.dropped),
        key=lambda word: (word.acoustic_start_sample, word.word_id),
    )
    clip_by_id = {clip.clip_id: clip for clip in graph.clips}
    duration = plan.edited_duration_sec
    used_word_ids: set[int] = set()
    sentences: list[EditedSentence] = []
    last_word_end = 0.0
    last_sentence_end = 0.0

    for segment in sorted(plan.segments, key=lambda item: item.timeline_in_frame):
        source_in = segment.audio_source_in_sample
        source_out = segment.audio_source_out_sample
        offset_samples = (
            segment.audio_timeline_in_sample - segment.audio_source_in_sample
        )
        selected: list[tuple[int, int, int, int]] = []
        for word in words:
            if word.word_id in used_word_ids:
                continue
            word_start = word.acoustic_start_sample
            word_end = word.acoustic_end_sample
            start = max(word_start, source_in)
            end = min(word_end, source_out)
            if end <= start:
                center = (word_start + word_end) // 2
                if not (source_in <= center < source_out):
                    continue
                start = max(source_in, min(word_start, source_out - 1))
                end = min(source_out, max(word_end, start + 1))
            selected.append((word.word_id, word.clip_id, start, end))

        groups: list[list[tuple[int, int, int, int]]] = []
        for item in selected:
            if groups and groups[-1][0][1] == item[1]:
                groups[-1].append(item)
            else:
                groups.append([item])

        for group in groups:
            clip_id = group[0][1]
            words_out: list[EditedWord] = []
            for word_id, _clip_id, start, end in group:
                word = next(w for w in words if w.word_id == word_id)
                used_word_ids.add(word_id)
                edited_start = _clamp_seconds((start + offset_samples) / SAMPLE_RATE, duration)
                edited_end = _clamp_seconds((end + offset_samples) / SAMPLE_RATE, duration)
                edited_end = max(edited_start, edited_end)
                if edited_start < last_word_end:
                    edited_start = last_word_end
                    edited_end = max(edited_start, edited_end)
                words_out.append(
                    EditedWord(
                        word=word.text,
                        edited_start_sec=round(edited_start, 6),
                        edited_end_sec=round(edited_end, 6),
                        source_start_sec=round(start / SAMPLE_RATE, 6),
                        source_end_sec=round(end / SAMPLE_RATE, 6),
                        clip_id=str(clip_id),
                        prob=word.asr_prob if word.asr_prob is not None else 1.0,
                        timing_source=(
                            "ctc" if word.align_source == "mms" else "whisper"
                        ),
                    )
                )
                last_word_end = edited_end
            first_start = group[0][2]
            last_end = group[-1][3]
            sentence_start = _clamp_seconds(
                (first_start + offset_samples) / SAMPLE_RATE,
                duration,
            )
            sentence_end = _clamp_seconds(
                (last_end + offset_samples) / SAMPLE_RATE,
                duration,
            )
            sentence_end = max(sentence_start, sentence_end)
            if sentence_start < last_sentence_end:
                sentence_start = last_sentence_end
                sentence_end = max(sentence_start, sentence_end)
            text = " ".join(item.word for item in words_out)
            if not text:
                clip = clip_by_id.get(clip_id)
                text = clip.text.strip() if clip is not None else ""
            sentences.append(
                EditedSentence(
                    id=len(sentences),
                    clip_id=str(clip_id),
                    edited_start_sec=round(sentence_start, 6),
                    edited_end_sec=round(sentence_end, 6),
                    source_start_sec=round(first_start / SAMPLE_RATE, 6),
                    source_end_sec=round(last_end / SAMPLE_RATE, 6),
                    text=text,
                    words=words_out,
                )
            )
            last_sentence_end = sentence_end

    transcript = EditedTranscript(
        origin="vf_decup",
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
    graph: WordGraph,
    *,
    language: str = "pt",
) -> EditedTranscript:
    """Pre-decupagem transcript: every speech clip in source time."""
    words_by_clip: dict[int, list] = {}
    for word in graph.words:
        words_by_clip.setdefault(word.clip_id, []).append(word)
    sentences: list[EditedSentence] = []
    for clip in sorted(
        (item for item in graph.clips if item.kind == "speech"),
        key=lambda item: item.start_sample,
    ):
        clip_words = sorted(
            words_by_clip.get(clip.clip_id, []),
            key=lambda word: word.acoustic_start_sample,
        )
        words = [
            EditedWord(
                word=word.text,
                edited_start_sec=round(word.acoustic_start_sample / SAMPLE_RATE, 6),
                edited_end_sec=round(word.acoustic_end_sample / SAMPLE_RATE, 6),
                source_start_sec=round(word.acoustic_start_sample / SAMPLE_RATE, 6),
                source_end_sec=round(word.acoustic_end_sample / SAMPLE_RATE, 6),
                clip_id=str(clip.clip_id),
                prob=word.asr_prob if word.asr_prob is not None else 1.0,
                timing_source="ctc" if word.align_source == "mms" else "whisper",
            )
            for word in clip_words
        ]
        sentences.append(
            EditedSentence(
                id=len(sentences),
                clip_id=str(clip.clip_id),
                edited_start_sec=round(clip.start_sample / SAMPLE_RATE, 6),
                edited_end_sec=round(clip.end_sample / SAMPLE_RATE, 6),
                source_start_sec=round(clip.start_sample / SAMPLE_RATE, 6),
                source_end_sec=round(clip.end_sample / SAMPLE_RATE, 6),
                text=(
                    " ".join(word.word for word in words)
                    if words
                    else clip.text.strip()
                ),
                words=words,
            )
        )
    return EditedTranscript(
        origin="vf_decup",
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
    for segment in sorted(plan.segments, key=lambda item: item.timeline_in_frame):
        start_bin = int(segment.audio_source_in_sample) // samples_per_bin
        end_bin = -(-int(segment.audio_source_out_sample) // samples_per_bin)
        start_bin = max(0, min(start_bin, len(rms)))
        end_bin = max(start_bin, min(end_bin, len(rms)))
        bins.extend(round(float(value), 3) for value in rms[start_bin:end_bin])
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
    graph: WordGraph,
    *,
    language: str = "pt",
    edited_video: str = "",
    glossary: Sequence[str] | None = None,
) -> Path:
    transcript = build_edited_transcript(
        plan,
        graph,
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


def audit_risky_cuts(
    plan: CutPlan,
    rms_db_10ms: np.ndarray | None,
    *,
    noise_floor_db: float | None = None,
    margin_db: float = RISKY_CUT_MARGIN_DB,
    clips: Sequence[AtomicClip] | None = None,
) -> list[RiskyCut]:
    """List cut edges whose source energy is above the noise floor margin."""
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
        for edge, source_frame in (
            ("start", segment.source_in_frame),
            ("end", segment.source_out_frame),
        ):
            if source_frame <= 0 or source_frame >= total_frames:
                continue
            source_sample = frame_to_sample(
                source_frame,
                fps_num,
                fps_den,
                sample_rate,
            )
            index = source_sample // bin_samples
            if index >= rms.size:
                continue
            edge_db = float(rms[index])
            if not np.isfinite(edge_db) or edge_db <= threshold:
                continue
            edit_sample = (
                segment.audio_timeline_in_sample
                if edge == "start"
                else segment.audio_timeline_out_sample
            )
            matched = _nearest_clip(clips, source_sample) if clips else None
            risky.append(
                RiskyCut(
                    clip_id=(
                        f"C{matched.clip_id}"
                        if matched is not None
                        else segment.clip_id
                    ),
                    edge=edge,
                    edit_sec=edit_sample / SAMPLE_RATE,
                    source_sec=source_sample / sample_rate,
                    edge_db=edge_db,
                    margin_above_floor_db=min(
                        edge_db - floor,
                        RISKY_CUT_MARGIN_CAP_DB,
                    ),
                    nearby_word=matched.text.split()[0] if matched and matched.text else "",
                )
            )
    return risky


def _format_seconds(sample: int) -> str:
    return f"{sample / SAMPLE_RATE:.3f}"


def _mmss_d(seconds: float) -> str:
    tenths = max(0, int(round(seconds * 10.0)))
    minutes, remaining_tenths = divmod(tenths, 600)
    return f"{minutes:02d}:{remaining_tenths / 10.0:04.1f}"


def _render_audit(plan: CutPlan) -> str:
    stats = plan.stats
    lines = [
        "# Cut Audit",
        "",
        f"**Source:** `{plan.source_path}`",
        f"**Source duration:** {plan.media.duration_sec:.3f} s",
        f"**Edited duration:** {plan.edited_duration_sec:.3f} s",
        f"**Profile:** `{plan.aggressiveness}`",
        f"**Spacing:** `{plan.spacing.model_dump()}`",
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
    lines.extend(["## Removed segments", ""])
    if plan.removed_segments:
        lines.extend(["| In (s) | Out (s) | Reason |", "| --- | --- | --- |"])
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


def _render_review_script(plan: CutPlan, graph: WordGraph) -> str:
    lines = [
        "# Review Script",
        "",
        "## Sumário",
        "",
        f"- edited_duration: {plan.edited_duration_sec:.3f} s",
        f"- segment_count: {len(plan.segments)}",
        f"- dropped_clips: {len(plan.dropped_clip_ids)}",
        f"- risky_cuts: {len(plan.risky_cuts)}",
        f"- review_flags: {len(plan.review_flags)}",
        "",
        "## Silêncios Longos Removidos (>= 30 s)",
        "",
    ]
    if plan.long_silent_gaps:
        for gap in plan.long_silent_gaps:
            lines.append(
                f"- SRC {_mmss_d(gap.source_start_sec)}–"
                f"{_mmss_d(gap.source_end_sec)} "
                f"({gap.duration_sec:.1f} s; edit {_mmss_d(gap.edit_sec)}): "
                f"{gap.reason}; visual={gap.visual_kind}"
            )
    else:
        lines.append("Nenhum silêncio longo removido.")
    lines.extend(["", "## Cortes Destrutivos a Confirmar", ""])
    if plan.destructive_drop_warnings:
        for warning in plan.destructive_drop_warnings:
            lines.append(
                f"- C{warning.clip_id} "
                f"({warning.unique_content_words} palavras de conteúdo; "
                f"cobertura {warning.coverage_ratio:.0%}): {warning.text}"
            )
    else:
        lines.append("Nenhum corte destrutivo pendente.")
    lines.extend(["", "## Continuidade Suspeita", ""])
    if plan.broken_continuity_warnings:
        for warning in plan.broken_continuity_warnings:
            lines.append(
                f"- C{warning.clip_id} após C{warning.previous_kept_clip_id}: "
                f"descartados {warning.dropped_between_ids}; "
                f"começa com “{warning.starts_with}”"
            )
    else:
        lines.append("Nenhuma continuidade suspeita.")
    lines.extend(["", "## Cortes"])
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
        lines.append(
            f"- **[EDIT {_mmss_d(timeline_in / SAMPLE_RATE)}–"
            f"{_mmss_d(timeline_out / SAMPLE_RATE)} | "
            f"SRC {_mmss_d(source_in / SAMPLE_RATE)}–"
            f"{_mmss_d(source_out / SAMPLE_RATE)}]** `{segment.clip_id}`"
        )
    lines.extend(["", "## Cortes Arriscados", ""])
    if plan.risky_cuts:
        for risky in plan.risky_cuts:
            word = risky.nearby_word or "[sem palavra próxima]"
            lines.append(
                f"- {risky.clip_id} {risky.edge} SRC {_mmss_d(risky.source_sec)}: "
                f"{risky.edge_db:.1f} dBFS ({word})"
            )
    else:
        lines.append("Nenhum corte arriscado.")
    lines.extend(["", "## Trechos Sem Fala Mantidos", ""])
    non_speech = [clip for clip in graph.clips if clip.kind == "non_speech_audio"]
    if non_speech:
        for clip in non_speech:
            lines.append(
                f"- C{clip.clip_id} SRC "
                f"{_mmss_d(clip.start_sample / SAMPLE_RATE)}–"
                f"{_mmss_d(clip.end_sample / SAMPLE_RATE)}"
            )
    else:
        lines.append("Nenhum trecho sem fala mantido.")
    lines.append("")
    return "\n".join(lines)


def _render_csv(plan: CutPlan) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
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
    return buffer.getvalue()


def _render_dropped_diff(plan: CutPlan, graph: WordGraph) -> str:
    lines = [
        "# Clipes Descartados",
        "",
        "| Clipe | SRC | Motivo | Texto descartado |",
        "| --- | --- | --- | --- |",
    ]
    dropped_ids = set(plan.dropped_clip_ids)
    for clip in sorted(graph.clips, key=lambda item: item.start_sample):
        if clip.clip_id not in dropped_ids:
            continue
        reason = "descartado manualmente"
        if "HALLUCINATION" in clip.flags:
            reason = "HALLUCINATION"
        elif "RETAKE_CANDIDATE" in clip.flags:
            reason = "RETAKE_CANDIDATE"
        lines.append(
            f"| C{clip.clip_id} | "
            f"{_mmss_d(clip.start_sample / SAMPLE_RATE)}–"
            f"{_mmss_d(clip.end_sample / SAMPLE_RATE)} | "
            f"{reason} | {clip.text or '[sem texto]'} |"
        )
    return "\n".join(lines) + "\n"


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


def _segment_id_at_source(plan: CutPlan, source_sample: int) -> str:
    for segment in sorted(
        plan.segments,
        key=lambda item: item.audio_timeline_in_sample,
    ):
        if (
            int(segment.audio_source_in_sample)
            <= source_sample
            <= int(segment.audio_source_out_sample)
        ):
            return str(segment.clip_id)
    return str(plan.segments[0].clip_id) if plan.segments else "-"


def _segment_id_at_edit(plan: CutPlan, edit_sec: float) -> str:
    edit_sample = int(round(max(0.0, float(edit_sec)) * SAMPLE_RATE))
    for segment in sorted(
        plan.segments,
        key=lambda item: item.audio_timeline_in_sample,
    ):
        if (
            int(segment.audio_timeline_in_sample)
            <= edit_sample
            <= int(segment.audio_timeline_out_sample)
        ):
            return str(segment.clip_id)
    return str(plan.segments[0].clip_id) if plan.segments else "-"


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


def _discard_suggestion_seconds(
    suggestion: object,
) -> tuple[float, float, str] | None:
    if isinstance(suggestion, Mapping):
        raw_start = suggestion.get("start_sec")
        raw_end = suggestion.get("end_sec")
        reason = str(suggestion.get("reason") or "verify_heard_repetition")
    elif isinstance(suggestion, (list, tuple)) and len(suggestion) >= 2:
        raw_start, raw_end = suggestion[0], suggestion[1]
        reason = "verify_heard_repetition"
    else:
        return None
    if (
        isinstance(raw_start, (int, float))
        and not isinstance(raw_start, bool)
        and isinstance(raw_end, (int, float))
        and not isinstance(raw_end, bool)
        and float(raw_end) > float(raw_start) >= 0.0
    ):
        return float(raw_start), float(raw_end), reason
    return None


def _review_checklist_entries(
    plan: CutPlan,
    graph: WordGraph,
) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    clips_by_id = {clip.clip_id: clip for clip in graph.clips}
    for residual in plan.residual_repetitions:
        clip_ids = list(residual.sentence_ids)
        if not clip_ids:
            for ref in residual.word_refs:
                clip_id = ref.get("clip_id")
                if isinstance(clip_id, int) and clip_id not in clip_ids:
                    clip_ids.append(clip_id)
        first_clip = (
            clips_by_id.get(clip_ids[0]) if clip_ids else None
        )
        source_sec = (
            first_clip.start_sample / SAMPLE_RATE
            if first_clip is not None
            else 0.0
        )
        source_sample = (
            int(first_clip.start_sample)
            if first_clip is not None
            else 0
        )
        segment_id = (
            _segment_id_at_source(plan, source_sample)
            if first_clip is not None
            else (
                str(plan.segments[0].clip_id)
                if plan.segments
                else "-"
            )
        )
        entries.append(
            {
                "segment_id": segment_id,
                "kind": residual.kind,
                "edit_sec": (
                    _source_to_edit_sec(plan, source_sample)
                    if first_clip is not None
                    else 0.0
                ),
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
            if not autocorrection and (
                item.get("status") == "confirmed"
                or any(clip_id in confirmed for clip_id in clip_ids)
            ):
                continue
            edit_sec = float(item.get("edit_sec", 0.0) or 0.0)
            suggestion = item.get("discard_range_suggestion")
            parsed = _discard_suggestion_seconds(suggestion)
            source_sec = (
                parsed[0]
                if parsed is not None
                else _edit_to_source_sec(plan, edit_sec)
            )
            segment_id = (
                str(clip_ids[0])
                if clip_ids
                else _segment_id_at_edit(plan, edit_sec)
            )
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
            entries.append(
                {
                    "segment_id": segment_id,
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
            edit_sec = float(
                item.get("edit_sec", item.get("edited_start_sec", 0.0))
                or 0.0
            )
            duration_sec = float(item.get("duration_sec", 0.0) or 0.0)
            raw_source = item.get("source_start_sec")
            source_sec = (
                float(raw_source)
                if isinstance(raw_source, (int, float))
                and not isinstance(raw_source, bool)
                else _edit_to_source_sec(plan, edit_sec)
            )
            suggestion = item.get("discard_range_suggestion")
            parsed = _discard_suggestion_seconds(suggestion)
            if parsed is None:
                raw_end = item.get("source_end_sec")
                if (
                    isinstance(raw_end, (int, float))
                    and not isinstance(raw_end, bool)
                    and float(raw_end) > source_sec
                ):
                    suggestion = {
                        "start_sec": source_sec,
                        "end_sec": float(raw_end),
                        "reason": "dead_silence",
                    }
                else:
                    suggestion = {
                        "start_sec": source_sec,
                        "end_sec": source_sec + duration_sec,
                        "reason": "dead_silence",
                    }
            elif isinstance(suggestion, Mapping):
                reason = parsed[2]
                if reason == "verify_heard_repetition":
                    suggestion = {
                        "start_sec": parsed[0],
                        "end_sec": parsed[1],
                        "reason": "dead_silence",
                    }
            else:
                suggestion = {
                    "start_sec": parsed[0],
                    "end_sec": parsed[1],
                    "reason": "dead_silence",
                }
            segment_id = str(
                item.get("segment_id")
                or _segment_id_at_edit(plan, edit_sec)
            )
            entries.append(
                {
                    "segment_id": segment_id,
                    "kind": "dead_silence",
                    "edit_sec": edit_sec,
                    "source_sec": source_sec,
                    "text": f"silêncio morto ({duration_sec:.2f} s)",
                    "action": "revisar silêncio morto",
                    "discard_suggestion": suggestion,
                    "raw_text": "silêncio morto",
                }
            )
    for warning in plan.destructive_drop_warnings:
        source_sec = float(warning.source_start_sec)
        source_sample = int(round(source_sec * SAMPLE_RATE))
        entries.append(
            {
                "segment_id": _segment_id_at_source(plan, source_sample),
                "kind": "destructive_drop_warning",
                "edit_sec": _source_to_edit_sec(plan, source_sample),
                "source_sec": source_sec,
                "text": warning.text,
                "action": warning.note,
                "raw_text": warning.text,
            }
        )
    for warning in plan.broken_continuity_warnings:
        clip = clips_by_id.get(warning.clip_id)
        source_sample = int(clip.start_sample) if clip is not None else 0
        source_sec = source_sample / SAMPLE_RATE
        entries.append(
            {
                "segment_id": _segment_id_at_source(
                    plan, source_sample
                ),
                "kind": "broken_continuity_warning",
                "edit_sec": (
                    _source_to_edit_sec(plan, source_sample)
                    if clip is not None
                    else 0.0
                ),
                "source_sec": source_sec,
                "text": (
                    f"começa com “{warning.starts_with}”; "
                    f"descartados {warning.dropped_between_ids}"
                ),
                "action": warning.note,
                "raw_text": (
                    f"começa com “{warning.starts_with}”; "
                    f"descartados {warning.dropped_between_ids}"
                ),
            }
        )
    return entries


def _md_cell(value: object) -> str:
    text = str(value if value is not None else "")
    text = text.replace("\r", " ").replace("\n", " ")
    return text.replace("|", "\\|")


def _discard_range_already_removed(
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


def _discard_template_entries(
    entries: Sequence[Mapping[str, object]],
    *,
    plan: CutPlan | None = None,
) -> list[dict[str, object]]:
    ranges: list[dict[str, object]] = []
    seen: set[tuple[float, float]] = set()
    for entry in entries:
        parsed = _discard_suggestion_seconds(
            entry.get("discard_suggestion")
        )
        if parsed is None:
            continue
        start_sec, end_sec, reason = parsed
        if entry.get("kind") == "dead_silence":
            reason = "dead_silence"
        key = (round(start_sec, 6), round(end_sec, 6))
        if key in seen or _discard_range_already_removed(
            start_sec, end_sec, plan
        ):
            continue
        seen.add(key)
        item = {
            "start_sec": key[0],
            "end_sec": key[1],
            "reason": reason,
        }
        ranges.append(item)
    ranges.sort(key=lambda item: (item["start_sec"], item["end_sec"]))
    return ranges


def write_review_checklist(
    work_dir: Path,
    plan: CutPlan,
    graph: WordGraph,
) -> Path:
    work = Path(work_dir)
    entries = _review_checklist_entries(plan, graph)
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
                "| segment_id | tipo | edit_sec | source_sec | texto | ação | comando |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        command = (
            f'vf-decup plan "{work}" --update-mode merge '
            "--discard-ranges '@review_discard_template.json'"
        )
        for entry in entries:
            lines.append(
                "| "
                + " | ".join(
                    [
                        _md_cell(entry.get("segment_id")),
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
                "Template JSON complementar: `review_discard_template.json`.",
                "No PowerShell use aspas simples: "
                "`'@review_discard_template.json'`.",
                "",
            ]
        )
    checklist_path = write_text_atomic(
        work / "review_checklist.md",
        "\n".join(lines),
        encoding="utf-8",
    )
    template_path = work / "review_discard_template.json"
    if entries:
        ranges = _discard_template_entries(entries, plan=plan)
        if ranges:
            write_text_atomic(
                template_path,
                json.dumps(ranges, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        else:
            template_path.unlink(missing_ok=True)
    else:
        template_path.unlink(missing_ok=True)
    return checklist_path


def write_plan_reports(
    work: Path,
    plan: CutPlan,
    graph: WordGraph,
    rms_db_10ms: np.ndarray,
) -> None:
    """Atomically write all plan reports and vf_core bridge artifacts."""
    work_path = Path(work)
    work_path.mkdir(parents=True, exist_ok=True)
    write_text_atomic(
        work_path / "cut_plan.json",
        plan.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
    )
    write_text_atomic(
        work_path / "cut_audit.md",
        _render_audit(plan),
        encoding="utf-8",
    )
    write_text_atomic(
        work_path / "review_script.md",
        _render_review_script(plan, graph),
        encoding="utf-8",
    )
    write_text_atomic(
        work_path / "cut_plan.csv",
        _render_csv(plan),
        encoding="utf-8",
    )
    write_text_atomic(
        work_path / "dropped_clips_diff.md",
        _render_dropped_diff(plan, graph),
        encoding="utf-8",
    )
    transcript = build_edited_transcript(plan, graph)
    write_json_atomic(work_path / "edited_transcript.json", transcript)
    write_review_checklist(work_path, plan, graph)
