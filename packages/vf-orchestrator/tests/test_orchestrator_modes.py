"""Phase 7 orchestrator tests: modes, cache separation, compare and resume."""

from __future__ import annotations

import json
import shutil
import wave
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from vf_core import load_recipe_spec
from vf_core.cli_bridge import WorkerBridgeError
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    MediaInputSpec,
    StageManifest,
    read_json_model,
    write_json_atomic,
)
from vf_core.decup_protocol import DecupResult
from vf_core.envelope import (
    BaseTimeline,
    base_timeline_from_video,
    canonical_final_kdenlive_path,
    compile_envelope_kdenlive,
)
from vf_core.ffmpeg import find_ffmpeg, run_ffmpeg_safe
from vf_core.profiles import ChannelProfile
from vf_core.workspace import ensure_project_layout
from vf_orchestrator.models import StudioRunSpec
from vf_orchestrator.runner import StudioRunner


def _make_template_media(root: Path) -> dict[str, Path]:
    ffmpeg = find_ffmpeg()
    video = root / "template.mp4"
    run_ffmpeg_safe(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30:duration=1.2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=1.2",
            "-t",
            "1.2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            str(video),
        ],
        timeout=60.0,
        stage="test_orchestrator_media",
    )
    image = root / "template.png"
    Image.new("RGB", (640, 360), color=(20, 30, 40)).save(image)
    music = root / "music.wav"
    sfx = root / "sfx.wav"
    for path, frequency in ((music, 220.0), (sfx, 880.0)):
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            import math
            import struct

            frames = bytearray()
            for index in range(16000):
                value = int(8000 * math.sin(2 * math.pi * frequency * index / 16000))
                frames.extend(struct.pack("<h", value))
            handle.writeframes(bytes(frames))
    return {"video": video, "image": image, "music": music, "sfx": sfx}


@pytest.fixture(scope="module")
def media_templates(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("vf_orchestrator_media")
    return _make_template_media(root)


def _copy_media(
    templates: dict[str, Path],
    tmp_path: Path,
    *,
    corrupt: bool = False,
) -> dict[str, Path]:
    tmp_path.mkdir(parents=True, exist_ok=True)
    video = tmp_path / "video.mp4"
    if corrupt:
        video.write_bytes(b"not-a-valid-video")
    else:
        shutil.copyfile(templates["video"], video)
    broll = tmp_path / "broll_asset.mp4"
    shutil.copyfile(templates["video"], broll)
    music = tmp_path / "music.wav"
    sfx = tmp_path / "sfx.wav"
    shutil.copyfile(templates["music"], music)
    shutil.copyfile(templates["sfx"], sfx)
    return {"video": video, "broll": broll, "music": music, "sfx": sfx}


def _transcript_for(engine: str, base: Any, *, duration: float | None = None) -> EditedTranscript:
    edited_duration = float(duration if duration is not None else base.edited_duration_sec)
    sentences: list[EditedSentence] = []
    texts = [("teste de abertura", 0.0, 0.45), ("fechamento final", 0.55, 1.0)]
    for index, (text, start, end) in enumerate(texts):
        if start >= edited_duration:
            continue
        end = min(end, edited_duration)
        words = text.split()
        if not words:
            continue
        step = (end - start) / len(words)
        sentences.append(
            EditedSentence(
                id=index,
                clip_id=f"clip_{index}",
                edited_start_sec=start,
                edited_end_sec=end,
                source_start_sec=start,
                source_end_sec=end,
                text=text,
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=round(start + i * step, 4),
                        edited_end_sec=round(start + (i + 1) * step, 4),
                        source_start_sec=round(start + i * step, 4),
                        source_end_sec=round(start + (i + 1) * step, 4),
                        clip_id=f"clip_{index}",
                    )
                    for i, word in enumerate(words)
                ],
            )
        )
    return EditedTranscript(
        origin="vf_decup" if engine == "vf_decup" else "vf_cut",
        source_video=str(base.source_video),
        width=base.profile.width,
        height=base.profile.height,
        fps_num=base.profile.fps_num,
        fps_den=base.profile.fps_den,
        edited_duration_sec=edited_duration,
        sentences=sentences,
    )


def _ass_text(duration: float) -> str:
    return "\n".join(
        [
            "[Script Info]",
            "ScriptType: v4.00+",
            "",
            "[Kdenlive Extradata]",
            "MaxLayer: 0",
            "DefaultStyles: Default",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
            f"Dialogue: 0,0:00:00.00,0:00:{min(duration, 0.9):05.2f},Default,,0,0,0,,Teste",
            "",
        ]
    )


class FakeWorkerRunner:
    """In-process strict worker fake creating real pipeline artifacts."""

    def __init__(
        self,
        *,
        broll_asset: Path,
        music_asset: Path,
        sfx_asset: Path,
        fail_audio_once: bool = False,
        verify_fail_attempts: int = 0,
    ) -> None:
        self.broll_asset = broll_asset
        self.music_asset = music_asset
        self.sfx_asset = sfx_asset
        self.fail_audio_once = fail_audio_once
        self.audio_failed_once = False
        self.verify_fail_attempts = max(0, int(verify_fail_attempts))
        self.decup_verify_failures = 0
        self.calls: list[list[str]] = []
        self.decup_requests: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    def __call__(self, command: list[str], **kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        self.calls.append(list(command))
        binary = command[4] if len(command) > 4 else ""
        args = command[5:] if len(command) > 5 else []
        if args and args[0] == "health":
            return {"ok": True, "version": "test"}
        if binary in {"vf-cut", "vf-decup"}:
            return self._handle_decup(binary, args)
        if binary == "vf-broll":
            return self._handle_broll(args)
        if binary == "vf-mograph":
            return self._handle_mograph(args)
        if binary == "vf-audio":
            return self._handle_audio(args)
        if binary == "vf-captions":
            return self._handle_captions(args)
        if binary == "vf-shorts":
            return self._handle_shorts(args)
        if binary == "vf-vault":
            return self._handle_vault(args)
        raise AssertionError(f"unexpected worker command: {command}")

    # ------------------------------------------------------------------
    def calls_for(self, binary: str, subcommand: str) -> list[list[str]]:
        result: list[list[str]] = []
        for command in self.calls:
            if len(command) > 5 and command[4] == binary and command[5] == subcommand:
                result.append(command)
        return result

    @staticmethod
    def _arg(args: list[str], flag: str) -> str:
        if flag not in args:
            return ""
        index = args.index(flag)
        return args[index + 1] if index + 1 < len(args) else ""

    # ------------------------------------------------------------------
    def _handle_decup(self, binary: str, args: list[str]) -> dict[str, Any]:
        _ = binary
        request_path = Path(self._arg(args, "--request-json"))
        request = json.loads(request_path.read_text(encoding="utf-8"))
        self.decup_requests.append(request)
        output_dir = Path(request["output_dir"])
        video = Path(request["video_path"])
        layout = ensure_project_layout(output_dir)
        stem = video.stem or "video"
        work_dir = Path(request["work_dir"])
        work_dir.mkdir(parents=True, exist_ok=True)
        if self.decup_verify_failures < self.verify_fail_attempts:
            self.decup_verify_failures += 1
            plan_path = work_dir / "cut_plan.json"
            blocking = [
                "verify_not_passed",
                "dead_silences=1",
                "heard_repetitions=1",
            ]
            write_json_atomic(
                plan_path,
                {
                    "verify_passed": False,
                    "blocking_reasons": blocking,
                    "verify_summary": {
                        "dead_silences_count": 1,
                        "dead_silences": [
                            {
                                "edit_sec": 0.2,
                                "duration_sec": 0.5,
                                "discard_range_suggestion": {
                                    "start_sec": 0.1,
                                    "end_sec": 0.6,
                                    "reason": "dead_silence",
                                },
                            }
                        ],
                        "heard_repetitions_count": 1,
                        "heard_repetitions": [
                            {
                                "kind": "consecutive_word",
                                "clip_ids": [1],
                                "words": "teste teste",
                                "suggested_action": {
                                    "drop_clip_ids": [1]
                                },
                                "discard_range_suggestion": {
                                    "start_sec": 0.2,
                                    "end_sec": 0.4,
                                    "reason": "verify_heard_repetition",
                                },
                            }
                        ],
                    },
                },
            )
            failed_result = DecupResult(
                ok=True,
                engine=str(request["engine"]),  # type: ignore[arg-type]
                status="needs_review",
                job_state_path="",
                base_timeline_path="",
                edited_transcript_path="",
                aligned_words_path="",
                audio_envelope_path="",
                kdenlive_path="",
                metrics={},
                error_code="",
                blocking_reasons=blocking,
                plan_path=str(plan_path),
                review_summary={
                    "blocking_reasons": blocking,
                    "dead_silences_count": 1,
                    "heard_repetitions_count": 1,
                },
            )
            return failed_result.model_dump(mode="json")
        try:
            base = base_timeline_from_video(video)
        except Exception as exc:  # noqa: BLE001 - worker failure simulation
            raise WorkerBridgeError(
                "worker_failed",
                returncode=1,
                stderr_tail=f"analysis_failed: {type(exc).__name__}",
            ) from exc
        engine = str(request["engine"])
        duration = float(base.edited_duration_sec)
        if engine == "vf_decup":
            duration = max(0.1, duration - 0.05)
        transcript = _transcript_for(engine, base, duration=duration)
        base_path = layout.state_dir / f"{stem}_base_timeline.json"
        transcript_path = layout.state_dir / f"{stem}_edited_transcript.json"
        aligned_path = layout.state_dir / f"{stem}_aligned_words.json"
        envelope_path = layout.state_dir / f"{stem}_audio_envelope.json"
        write_json_atomic(base_path, base)
        write_json_atomic(transcript_path, transcript)
        write_json_atomic(aligned_path, {"words": []})
        write_json_atomic(envelope_path, {"schema_version": 1, "rms_db_10ms": []})
        job = JobState(
            job_id=f"{stem}_job",
            project_dir=str(output_dir.resolve()),
            source_video=str(video.resolve()),
            base_video=str(video.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript_path.resolve()),
            audio_envelope_path=str(envelope_path.resolve()),
            cut_aligned_words_path=str(aligned_path.resolve()),
            completed_stages=["cut"],
            layout_version=2,
            video_fingerprint="fake",
            decup_engine=engine,  # type: ignore[arg-type]
            aspect_preset=request.get("aspect_preset", "landscape_16_9"),
            inputs=[MediaInputSpec(path=str(video.resolve()), role="a_roll")],
        )
        job_path = layout.state_dir / f"{stem}_job_state.json"
        write_json_atomic(job_path, job)
        kdenlive_path = canonical_final_kdenlive_path(output_dir, stem)
        compile_envelope_kdenlive(job_path, kdenlive_path)
        if self.verify_fail_attempts:
            write_json_atomic(
                work_dir / "cut_plan.json",
                {
                    "verify_passed": True,
                    "blocking_reasons": [],
                    "verify_summary": {
                        "dead_silences_count": 0,
                        "dead_silences": [],
                        "heard_repetitions_count": 0,
                        "heard_repetitions": [],
                    },
                },
            )
        words = sum(len(sentence.words) for sentence in transcript.sentences)
        metrics: dict[str, float | int] = {
            "edited_duration_sec": round(duration, 6),
            "segment_count": 2 if engine == "vf_cut" else 3,
            "kept_word_count": words if engine == "vf_cut" else words + 1,
            "kdenlive_valid": 1,
            "elapsed_sec": 0.02 if engine == "vf_cut" else 0.03,
        }
        result = DecupResult(
            ok=True,
            engine=engine,  # type: ignore[arg-type]
            status="completed",
            job_state_path=str(job_path.resolve()),
            base_timeline_path=str(base_path.resolve()),
            edited_transcript_path=str(transcript_path.resolve()),
            aligned_words_path=str(aligned_path.resolve()),
            audio_envelope_path=str(envelope_path.resolve()),
            kdenlive_path=str(kdenlive_path.resolve()),
            metrics=metrics,
            error_code="",
        )
        return result.model_dump(mode="json")

    # ------------------------------------------------------------------
    def _handle_broll(self, args: list[str]) -> dict[str, Any]:
        subcommand = args[0] if args else ""
        if subcommand == "suggest-slots":
            return {
                "ok": True,
                "warnings": [],
                "slots": [
                    {
                        "start_sec": 0.1,
                        "end_sec": 0.5,
                        "spoken_context": "teste de abertura",
                        "suggested_queries": ["tecnologia"],
                        "recommended_kind": "video",
                        "suggested_motion": "zoom_in",
                        "score": 1.0,
                        "signals": ["test"],
                        "anchor_word": "teste",
                        "anchor_word_sec": 0.1,
                        "anchor_lead_sec": 0.15,
                        "covered_text": "teste",
                        "transition": "fade",
                    }
                ],
                "slot_count": 1,
            }
        if subcommand == "search":
            kind = self._arg(args, "--kind") or "video"
            return {
                "ok": True,
                "query": self._arg(args, "--query"),
                "kind": kind,
                "orientation": self._arg(args, "--orientation"),
                "candidates": [
                    {
                        "candidate_id": "local-video-1",
                        "kind": "video" if kind in {"video", "any"} else kind,
                        "provider": "local",
                        "title": "Local clip",
                        "creator": "Local",
                        "license": "local_curated",
                        "license_version": "",
                        "source_url": "",
                        "local_path": str(self.broll_asset),
                        "relevance_score": 0.9,
                        "query": self._arg(args, "--query"),
                    }
                ],
                "count": 1,
                "warnings": [],
            }
        if subcommand == "apply":
            return self._apply_broll(args)
        raise AssertionError(f"unexpected vf-broll command: {args}")

    def _apply_broll(self, args: list[str]) -> dict[str, Any]:
        items_path = Path(self._arg(args, "--items"))
        items = json.loads(items_path.read_text(encoding="utf-8"))
        output_dir = Path(self._arg(args, "--output-dir"))
        job_path = Path(self._arg(args, "--job-state"))
        layout = ensure_project_layout(output_dir)
        job = read_json_model(job_path, JobState)
        assets: list[AssetEntry] = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                continue
            start = float(item.get("start_sec") or 0.0)
            end = float(item.get("end_sec") or start + 0.2)
            if end <= start:
                continue
            path = Path(str(item.get("local_path") or self.broll_asset))
            if not path.is_file():
                path = self.broll_asset
            assets.append(
                AssetEntry(
                    asset_id=f"broll_local_{index + 1:02d}",
                    stage="broll",
                    kind="video",
                    path=str(path),
                    start_sec=start,
                    end_sec=end,
                    duration_sec=end - start,
                    z_hint=10,
                    provider="local",
                    creator="Local",
                    license="local_curated",
                    approved=True,
                    meta={
                        "width": 320,
                        "height": 180,
                        "fps_num": 30,
                        "fps_den": 1,
                        "source_in_frame": 0,
                        "peak_frame_ms": 250,
                        "timing": {
                            "duration_ms": int(round((end - start) * 1000)),
                            "peak_frame_ms": 250,
                            "aspect": "landscape_16_9",
                            "has_alpha": False,
                            "content_hash": "",
                        },
                    },
                )
            )
        manifest = StageManifest(
            stage="broll",
            base_video=job.base_video or job.source_video,
            assets=assets,
            created_at_utc="2026-12-19T00:00:00Z",
        )
        manifest_path = layout.manifests_dir / "broll.json"
        write_json_atomic(manifest_path, manifest)
        manifests = dict(job.manifests)
        manifests["broll"] = str(manifest_path.resolve())
        completed = list(job.completed_stages)
        if "broll" not in completed:
            completed.append("broll")
        job = job.model_copy(
            update={"manifests": manifests, "completed_stages": completed}
        )
        write_json_atomic(job_path, job)
        return {
            "ok": True,
            "output_dir": str(output_dir),
            "manifest_path": str(manifest_path.resolve()),
            "kdenlive_path": "",
            "review_html_path": "",
            "job_state_path": str(job_path),
            "placement_count": len(items),
            "approved_count": len(assets),
            "warnings": [],
            "applied_video_paths": [str(asset.path) for asset in assets],
        }

    # ------------------------------------------------------------------
    def _handle_mograph(self, args: list[str]) -> dict[str, Any]:
        subcommand = args[0] if args else ""
        if subcommand == "suggest-camera-fx":
            return {
                "ok": True,
                "suggestions": [
                    {
                        "start_sec": 0.1,
                        "end_sec": 0.5,
                        "effect": "zoom_in",
                        "reason": "test",
                        "score": 1.0,
                        "signals": ["test"],
                        "spoken_text": "teste",
                        "trigger_reason": "test",
                    }
                ],
                "count": 1,
            }
        if subcommand == "render-template":
            out = Path(self._arg(args, "--out"))
            return {"ok": True, "path": str(out), "has_alpha": True}
        if subcommand == "apply":
            return self._apply_mograph(args)
        raise AssertionError(f"unexpected vf-mograph command: {args}")

    def _apply_mograph(self, args: list[str]) -> dict[str, Any]:
        items_path = Path(self._arg(args, "--items"))
        items = json.loads(items_path.read_text(encoding="utf-8"))
        output_dir = Path(self._arg(args, "--output-dir"))
        job_path = Path(self._arg(args, "--job-state"))
        layout = ensure_project_layout(output_dir)
        job = read_json_model(job_path, JobState)
        manifest = StageManifest(
            stage="motion",
            base_video=job.base_video or job.source_video,
            assets=[],
            created_at_utc="2026-12-19T00:00:00Z",
            meta={},
        )
        manifest_path = layout.manifests_dir / "motion.json"
        write_json_atomic(manifest_path, manifest)
        manifests = dict(job.manifests)
        manifests["motion"] = str(manifest_path.resolve())
        completed = list(job.completed_stages)
        for marker in ("motion", "mograph"):
            if marker not in completed:
                completed.append(marker)
        job = job.model_copy(
            update={"manifests": manifests, "completed_stages": completed}
        )
        write_json_atomic(job_path, job)
        return {
            "ok": True,
            "output_dir": str(output_dir),
            "manifest_path": str(manifest_path.resolve()),
            "kdenlive_path": "",
            "review_html_path": "",
            "job_state_path": str(job_path),
            "placement_count": len(items),
            "approved_count": len(items),
            "status": "completed",
            "warnings": [],
        }

    # ------------------------------------------------------------------
    def _handle_audio(self, args: list[str]) -> dict[str, Any]:
        subcommand = args[0] if args else ""
        if subcommand == "suggest-cues":
            if self.fail_audio_once and not self.audio_failed_once:
                self.audio_failed_once = True
                raise WorkerBridgeError(
                    "worker_failed",
                    returncode=1,
                    stderr_tail="simulated audio stage failure",
                )
            job_path = Path(self._arg(args, "--job-state"))
            job = read_json_model(job_path, JobState)
            transcript = read_json_model(
                Path(job.edited_transcript_path),
                EditedTranscript,
            )
            duration = float(transcript.edited_duration_sec)
            return {
                "ok": True,
                "cues": [
                    {
                        "start_sec": 0.0,
                        "end_sec": duration,
                        "kind": "music",
                        "suggested_queries": ["ambient instrumental"],
                        "reason": "background_bed",
                        "score": 10.0,
                        "signals": ["background_music"],
                        "category": "ambience",
                        "gain_db": -18.0,
                    },
                    {
                        "start_sec": 0.2,
                        "end_sec": 0.6,
                        "kind": "sfx",
                        "suggested_queries": ["whoosh"],
                        "reason": "broll_transition",
                        "score": 4.0,
                        "signals": ["broll"],
                        "category": "whoosh",
                        "gain_db": -18.0,
                    },
                ],
                "cue_count": 2,
                "music_count": 1,
                "sfx_count": 1,
            }
        if subcommand == "search":
            kind = self._arg(args, "--kind") or "music"
            local_path = self.music_asset if kind == "music" else self.sfx_asset
            return {
                "ok": True,
                "query": self._arg(args, "--query"),
                "kind": kind,
                "candidates": [
                    {
                        "candidate_id": f"{kind}-1",
                        "kind": kind,
                        "provider": "local",
                        "title": "Curado",
                        "creator": "Local",
                        "license": "CC0",
                        "license_version": "1.0",
                        "source_url": "",
                        "local_path": str(local_path),
                        "relevance_score": 0.95,
                    }
                ],
                "count": 1,
                "warnings": [],
            }
        if subcommand == "apply":
            return self._apply_audio(args)
        raise AssertionError(f"unexpected vf-audio command: {args}")

    def _apply_audio(self, args: list[str]) -> dict[str, Any]:
        music_path = self._arg(args, "--music")
        sfx_path = self._arg(args, "--sfx")
        music_items = (
            json.loads(Path(music_path).read_text(encoding="utf-8"))
            if music_path
            else []
        )
        sfx_items = (
            json.loads(Path(sfx_path).read_text(encoding="utf-8"))
            if sfx_path
            else []
        )
        output_dir = Path(self._arg(args, "--output-dir"))
        job_path = Path(self._arg(args, "--job-state"))
        layout = ensure_project_layout(output_dir)
        job = read_json_model(job_path, JobState)
        assets: list[AssetEntry] = []
        for index, item in enumerate(music_items):
            if not isinstance(item, dict):
                continue
            start = float(item.get("start_sec") or 0.0)
            end = float(item.get("end_sec") or start + 0.5)
            if end <= start:
                continue
            path = Path(str(item.get("local_path") or self.music_asset))
            assets.append(
                AssetEntry(
                    asset_id=f"music_{index + 1:02d}",
                    stage="audio",
                    kind="music",
                    path=str(path if path.is_file() else self.music_asset),
                    start_sec=start,
                    end_sec=end,
                    duration_sec=end - start,
                    z_hint=10,
                    provider="local",
                    creator="Local",
                    license="CC0",
                    approved=True,
                    meta={
                        "asset_duration_frames": 60,
                        "sample_rate": 16000,
                        "channels": 1,
                        "gain_db": float(item.get("base_gain_db") or -18.0),
                        "volume_keyframes": [],
                    },
                )
            )
        for index, item in enumerate(sfx_items):
            if not isinstance(item, dict):
                continue
            at_sec = float(item.get("at_sec") or 0.0)
            duration = float(item.get("max_duration_sec") or 0.3)
            end = at_sec + max(0.1, duration)
            path = Path(str(item.get("local_path") or self.sfx_asset))
            assets.append(
                AssetEntry(
                    asset_id=f"sfx_{index + 1:02d}",
                    stage="audio",
                    kind="sfx",
                    path=str(path if path.is_file() else self.sfx_asset),
                    start_sec=at_sec,
                    end_sec=end,
                    duration_sec=end - at_sec,
                    z_hint=10,
                    provider="local",
                    creator="Local",
                    license="CC0",
                    approved=True,
                    meta={
                        "asset_duration_frames": 60,
                        "sample_rate": 16000,
                        "channels": 1,
                        "gain_db": float(item.get("gain_db") or -18.0),
                        "peak_frame_ms": int(item.get("peak_frame_ms") or 0),
                        "volume_keyframes": [],
                    },
                )
            )
        manifest = StageManifest(
            stage="audio",
            base_video=job.base_video or job.source_video,
            assets=assets,
            created_at_utc="2026-12-19T00:00:00Z",
            meta={
                "dialog": {"mode": "track_gain"},
                "dialogue_mode_used": "track_gain",
                "measured_lufs": -16.2,
                "true_peak_dbtp": -1.8,
                "effective_lufs": -16.1,
                "target_reached": True,
                "dialogue_gain_db": 0.0,
            },
        )
        manifest_path = layout.manifests_dir / "audio.json"
        write_json_atomic(manifest_path, manifest)
        manifests = dict(job.manifests)
        manifests["audio"] = str(manifest_path.resolve())
        completed = list(job.completed_stages)
        if "audio" not in completed:
            completed.append("audio")
        job = job.model_copy(
            update={"manifests": manifests, "completed_stages": completed}
        )
        write_json_atomic(job_path, job)
        return {
            "ok": True,
            "output_dir": str(output_dir),
            "manifest_path": str(manifest_path.resolve()),
            "kdenlive_path": "",
            "review_html_path": "",
            "job_state_path": str(job_path),
            "music_count": len(music_items),
            "sfx_count": len(sfx_items),
            "approved_count": len(assets),
            "dialogue_gain_db": 0.0,
            "measured_lufs": -16.2,
            "true_peak_dbtp": -1.8,
            "effective_lufs": -16.1,
            "target_reached": True,
            "dialogue_mode_used": "track_gain",
            "warnings": [],
        }

    # ------------------------------------------------------------------
    def _handle_captions(self, args: list[str]) -> dict[str, Any]:
        subcommand = args[0] if args else ""
        if subcommand != "generate":
            raise AssertionError(f"unexpected vf-captions command: {args}")
        output_dir = Path(self._arg(args, "--output-dir"))
        job_path = Path(self._arg(args, "--job-state"))
        layout = ensure_project_layout(output_dir)
        job = read_json_model(job_path, JobState)
        transcript = read_json_model(Path(job.edited_transcript_path), EditedTranscript)
        duration = float(transcript.edited_duration_sec)
        ass_path = layout.legendas_dir / "captions.ass"
        ass_path.write_text(_ass_text(duration), encoding="utf-8")
        manifest = StageManifest(
            stage="captions",
            base_video=job.base_video or job.source_video,
            assets=[
                AssetEntry(
                    asset_id="captions_ass",
                    stage="captions",
                    kind="subtitle",
                    path=str(ass_path.resolve()),
                    start_sec=0.0,
                    end_sec=duration,
                    duration_sec=duration,
                    z_hint=40,
                    provider="generated",
                    creator="vf-captions",
                    license="generated",
                    approved=True,
                    meta={},
                )
            ],
            created_at_utc="2026-12-19T00:00:00Z",
        )
        manifest_path = layout.manifests_dir / "captions.json"
        write_json_atomic(manifest_path, manifest)
        manifests = dict(job.manifests)
        manifests["captions"] = str(manifest_path.resolve())
        completed = list(job.completed_stages)
        if "captions" not in completed:
            completed.append("captions")
        job = job.model_copy(
            update={"manifests": manifests, "completed_stages": completed}
        )
        write_json_atomic(job_path, job)
        return {
            "ok": True,
            "kdenlive_path": "",
            "ass_path": str(ass_path.resolve()),
            "srt_path": "",
            "manifest_path": str(manifest_path.resolve()),
            "job_state_path": str(job_path),
            "caption_plan_path": "",
            "preset_used": "editorial_gold",
            "chunk_count": 1,
            "dialogue_count": 1,
            "transcript_origin": "vf_cut",
            "alignment_applied": False,
            "aligned_sentences": 0,
            "reused_cut_alignments": 0,
            "selection_diff": [],
            "collision_shifts": 0,
            "clamped_chunks_count": 0,
            "reuse_reason": "",
            "effective_tail_linger_sec": 0.22,
            "tail_linger_note": "",
            "warnings": [],
            "range_presets": [],
            "alignment_reason": "",
            "caption_mode": "smart",
            "caption_size": "media",
            "caption_position": "bottom",
            "sizes_used": ["media"],
            "selected_moments": [],
        }

    # ------------------------------------------------------------------
    def _handle_shorts(self, args: list[str]) -> dict[str, Any]:
        subcommand = args[0] if args else ""
        if subcommand == "suggest-hooks":
            return {
                "ok": True,
                "hooks": [
                    {
                        "start_sec": 0.0,
                        "end_sec": 0.8,
                        "duration_sec": 0.8,
                        "score": 1.0,
                        "text": "teste",
                        "recommended_layout": "full_face",
                        "signals": ["hook"],
                    }
                ],
                "hook_count": 1,
            }
        if subcommand == "create":
            output_dir = Path(self._arg(args, "--output-dir"))
            short_name = self._arg(args, "--short-name") or "short_01"
            layout = ensure_project_layout(output_dir)
            job_path = layout.state_dir / f"{short_name}_job_state.json"
            write_json_atomic(
                job_path,
                JobState(
                    job_id=short_name,
                    project_dir=str(output_dir.resolve()),
                    source_video=self._arg(args, "--video") or "source",
                    completed_stages=["cut"],
                    layout_version=2,
                ),
            )
            kdenlive_path = output_dir / f"{short_name}.kdenlive"
            kdenlive_path.write_text("<mlt/>", encoding="utf-8")
            return {
                "ok": True,
                "short_name": short_name,
                "output_dir": str(output_dir),
                "kdenlive_path": str(kdenlive_path),
                "job_state_path": str(job_path),
                "base_timeline_path": "",
                "edited_transcript_path": "",
                "layout": self._arg(args, "--layout") or "full_face",
                "source_mode": self._arg(args, "--source-mode") or "from_long_job",
                "safe_area": {},
                "start_sec": float(self._arg(args, "--start") or 0.0),
                "end_sec": float(self._arg(args, "--end") or 0.0),
                "duration_sec": 0.8,
                "width": 1080,
                "height": 1920,
                "face_points": 0,
                "subtitle_ass_path": "",
                "tracking_method": "centered_fallback",
                "speaker_cx_median": 0.5,
                "qa_sheet_path": "",
                "upload_md_path": "",
                "segment_tracking": [],
                "recommended_caption_size": "grande",
                "recommended_caption_position": "lower_third",
                "bottom_media_repeat_factor": 0.0,
                "adapted_non_screen_segments_count": 0,
                "pip_segments_count": 0,
                "warnings": [],
            }
        raise AssertionError(f"unexpected vf-shorts command: {args}")

    # ------------------------------------------------------------------
    def _handle_vault(self, args: list[str]) -> dict[str, Any]:
        subcommand = args[0] if args else ""
        if subcommand == "catalog-enum":
            return {
                "schema_version": 1,
                "tags_by_type": {"video": ["tech"], "image": ["tech"]},
                "labels": ["demo"],
                "audio_ids": {"sfx": [], "music": []},
                "updated_at_utc": "2026-12-19T00:00:00+00:00",
            }
        if subcommand == "doctor":
            return {"ok": True, "checks": []}
        if subcommand == "query-json":
            return {"ok": True, "results": []}
        if subcommand == "record-use":
            return {"ok": True, "recorded": [], "missing": []}
        raise AssertionError(f"unexpected vf-vault command: {args}")


def _make_runner(media: dict[str, Path], **kwargs: Any) -> tuple[StudioRunner, FakeWorkerRunner]:
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        **kwargs,
    )
    return StudioRunner(worker_runner=fake, timeout_sec=30.0), fake


def test_single_mode_runs_fixed_pipeline_and_finalize(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    studio, fake = _make_runner(media)
    out = tmp_path / "single_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        decup_engine="vf_cut",
        decup_profile="balanced",
        stages=["decup", "broll", "mograph", "audio", "captions", "finalize"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    assert report.stages_completed == [
        "decup",
        "broll",
        "mograph",
        "audio",
        "captions",
        "finalize",
    ]
    assert report.errors == []
    final = Path(report.final_kdenlive_path)
    assert final.is_file()
    assert final.name == "video_final.kdenlive"
    assert Path(report.job_state_path).is_file()
    assert Path(report.dashboard_path).is_file()
    assert Path(report.youtube_upload_path).is_file()
    assert report.validation.get("ok") is True
    assert report.manifests.keys() >= {"broll", "motion", "audio", "captions"}
    assert len(fake.calls_for("vf-cut", "protocol-run")) == 1
    assert not fake.calls_for("vf-decup", "protocol-run")
    assert len(fake.calls_for("vf-broll", "apply")) == 1
    assert len(fake.calls_for("vf-mograph", "apply")) == 1
    assert len(fake.calls_for("vf-audio", "apply")) == 1
    assert len(fake.calls_for("vf-captions", "generate")) == 1
    # B-roll search is Vault-first and audio search is Vault-only.
    broll_search = fake.calls_for("vf-broll", "search")[0]
    assert broll_search[broll_search.index("--source-mode") + 1] == "vault_first"
    audio_search = fake.calls_for("vf-audio", "search")
    assert all(
        command[command.index("--source-mode") + 1] == "vault_only"
        for command in audio_search
    )
    job = read_json_model(Path(report.job_state_path), JobState)
    assert job.decup_engine == "vf_cut"
    assert "finalize" in job.completed_stages
    assert job.safe_area is not None and job.safe_area.aspect == "landscape_16_9"


def test_batch_independent_isolates_corrupt_video(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    good_one = _copy_media(media_templates, tmp_path / "one")
    corrupt_dir = tmp_path / "two"
    corrupt_dir.mkdir()
    corrupt = _copy_media(media_templates, corrupt_dir, corrupt=True)
    good_three = _copy_media(media_templates, tmp_path / "three")
    root = tmp_path / "batch_out"
    # Distinct video stems make isolated folders predictable.
    v1 = good_one["video"]
    v2 = corrupt["video"]
    v3 = good_three["video"]
    for path, name in ((v1, "um.mp4"), (v2, "dois.mp4"), (v3, "tres.mp4")):
        path.rename(path.with_name(name))
    v1, v2, v3 = (
        good_one["video"].with_name("um.mp4"),
        corrupt["video"].with_name("dois.mp4"),
        good_three["video"].with_name("tres.mp4"),
    )
    fake = FakeWorkerRunner(
        broll_asset=good_one["broll"],
        music_asset=good_one["music"],
        sfx_asset=good_one["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    spec = StudioRunSpec(
        mode="batch_independent",
        inputs=[str(v1), str(v2), str(v3)],
        output_dir=str(root),
        decup_engine="vf_cut",
        decup_profile="balanced",
        stages=["decup", "broll", "mograph", "audio", "captions", "finalize"],
    )
    report = studio.run(spec)
    assert report.ok is False
    assert len(report.items) == 3
    assert [item.ok for item in report.items] == [True, False, True]
    assert report.items[0].errors == []
    assert report.items[2].errors == []
    assert len(report.items[1].errors) == 1
    failure = report.items[1].errors[0]
    assert failure["stage"] == "decup"
    assert failure["item_index"] == 1
    assert "um_final.kdenlive" in report.items[0].final_kdenlive_path
    assert "tres_final.kdenlive" in report.items[2].final_kdenlive_path
    assert Path(report.items[0].final_kdenlive_path).is_file()
    assert Path(report.items[2].final_kdenlive_path).is_file()
    assert report.items[0].output_dir == str(root / "um")
    assert report.items[1].output_dir == str(root / "dois")
    assert report.items[2].output_dir == str(root / "tres")
    assert len(report.errors) == 1
    assert report.errors[0]["input"] == str(v2)


def test_cache_key_separates_decup_engines(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    studio, fake = _make_runner(media)
    base_kwargs = {
        "mode": "single",
        "inputs": [str(media["video"])],
        "stages": ["decup"],
        "channel_profile": "default",
    }
    first = studio.run(
        StudioRunSpec(
            **base_kwargs,
            decup_profile="balanced",
            output_dir=str(tmp_path / "out_cut_1"),
            decup_engine="vf_cut",
        )
    )
    assert first.ok is True, first.errors
    assert first.cache_hit is False
    assert "vf_cut" in first.cache_key
    assert "engine_vf_cut" in first.cache_dir
    assert [request["engine"] for request in fake.decup_requests] == ["vf_cut"]

    second = studio.run(
        StudioRunSpec(
            **base_kwargs,
            decup_profile="balanced",
            output_dir=str(tmp_path / "out_cut_2"),
            decup_engine="vf_cut",
        )
    )
    assert second.ok is True, second.errors
    assert second.cache_hit is True
    assert len(fake.decup_requests) == 1  # cache hit skipped worker

    other_engine = studio.run(
        StudioRunSpec(
            **base_kwargs,
            output_dir=str(tmp_path / "out_decup"),
            decup_engine="vf_decup",
            decup_profile="balanced",
        )
    )
    assert other_engine.ok is True, other_engine.errors
    assert other_engine.cache_hit is False
    assert "vf_decup" in other_engine.cache_key
    assert "engine_vf_decup" in other_engine.cache_dir
    assert [request["engine"] for request in fake.decup_requests] == [
        "vf_cut",
        "vf_decup",
    ]
    assert other_engine.cache_dir != first.cache_dir
    assert (tmp_path / "_vf_cache").is_dir()


def test_multi_source_uses_core_timeline_local_pool_and_narrator_pip(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    b_roll_source = tmp_path / "pool" / "b_roll_source.mp4"
    b_roll_source.parent.mkdir()
    shutil.copyfile(media_templates["video"], b_roll_source)
    narrator_audio = tmp_path / "narrator.wav"
    shutil.copyfile(media_templates["music"], narrator_audio)
    studio, fake = _make_runner(media)
    out = tmp_path / "multi_out"
    spec = StudioRunSpec(
        mode="multi_source",
        inputs=[
            MediaInputSpec(path=str(media["video"]), role="a_roll", label="host"),
            MediaInputSpec(
                path=str(b_roll_source),
                role="b_roll_source",
                label="pool",
                start_sec=0.1,
                end_sec=0.6,
            ),
            MediaInputSpec(
                path=str(narrator_audio),
                role="audio_narrator",
                label="narrator",
            ),
        ],
        output_dir=str(out),
        channel_profile="default",
        decup_engine="vf_cut",
        decup_profile="balanced",
        narrator_pip=True,
        narrator_pip_corner="top_right",
        stages=["decup", "broll", "mograph", "audio", "captions", "finalize"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    job = read_json_model(Path(report.job_state_path), JobState)
    base = read_json_model(Path(job.base_timeline_path), BaseTimeline)
    assert base.multi_source is True
    assert base.multi_source_mode == "multi_source_single_project"
    assert base.input_roles == ["a_roll", "b_roll_source", "audio_narrator"]
    assert {track.name for track in base.tracks} >= {"A1", "V1", "V2"}
    assert report.artifacts["multi_source"]["mode"] == "multi_source_single_project"
    assert report.artifacts["multi_source"]["narrator_pip"] is True
    assert report.artifacts["narrator_pip"]["enabled"] is True
    assert report.artifacts["narrator_pip"]["corner"] == "top_right"
    # b_roll_source parent directory is passed as the local priority pool.
    search_calls = fake.calls_for("vf-broll", "search")
    assert search_calls
    first_search = search_calls[0]
    assert first_search[first_search.index("--source-mode") + 1] == "vault_first"
    assert first_search[first_search.index("--local-media-dir") + 1] == str(
        b_roll_source.parent
    )
    # Narrator PiP is injected in the broll manifest with V3 metadata.
    manifest = read_json_model(Path(job.manifests["broll"]), StageManifest)
    pip_assets = [
        asset
        for asset in manifest.assets
        if asset.meta.get("narrator_pip") is True
    ]
    assert len(pip_assets) == 1
    pip = pip_assets[0]
    assert pip.z_hint == 15
    assert pip.meta["pip_corner"] == "top_right"
    assert pip.meta["allow_broll_overlap"] is True
    # Final project contains the PiP clip and remains valid.
    final = Path(report.final_kdenlive_path)
    assert final.is_file()
    assert report.validation.get("ok") is True
    assert "qtblend" in final.read_text(encoding="utf-8")


def test_multi_source_b_roll_source_round_robin_and_pip_metadata(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    source_one = tmp_path / "pool_one" / "source_one.mp4"
    source_two = tmp_path / "pool_two" / "source_two.mp4"
    for source in (source_one, source_two):
        source.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(media_templates["video"], source)
    presenter = tmp_path / "presenter.mp4"
    shutil.copyfile(media_templates["video"], presenter)
    studio, fake = _make_runner(media)
    _ = fake
    out = tmp_path / "multi_offsets_out"
    pip_face_box = [0.55, 0.35, 0.22, 0.28]
    slots: list[dict[str, Any]] = []
    for index in range(4):
        start = round(0.05 + index * 0.2, 2)
        item: dict[str, Any] = {
            "asset_id": f"b{index + 1}",
            "candidate_id": "local-video-1",
            "local_path": str(media["broll"]),
            "kind": "video",
            "source": "b_roll_source",
            "start_sec": start,
            "end_sec": round(start + 0.2, 2),
            "motion": "zoom_in",
        }
        if index in {0, 2}:
            item["pip_narrator"] = True
            item["pip_corner"] = "top_left"
        slots.append(item)
    spec = StudioRunSpec(
        mode="multi_source",
        inputs=[
            MediaInputSpec(path=str(media["video"]), role="a_roll", label="host"),
            MediaInputSpec(
                path=str(source_one),
                role="b_roll_source",
                label="pool_one",
                start_sec=0.1,
                end_sec=1.1,
            ),
            MediaInputSpec(
                path=str(source_two),
                role="b_roll_source",
                label="pool_two",
                start_sec=0.0,
                end_sec=0.6,
            ),
        ],
        output_dir=str(out),
        channel_profile="default",
        decup_engine="vf_cut",
        decup_profile="balanced",
        narrator_pip=False,
        narrator_pip_source=str(presenter),
        narrator_pip_face_box=pip_face_box,
        broll_items=slots,
        stages=["decup", "broll", "mograph", "audio", "captions", "finalize"],
    )
    report = studio.run(spec)
    assert report.ok is True, report.errors
    items_path = out / "_dados" / "state" / "broll_items.json"
    placements = json.loads(items_path.read_text(encoding="utf-8"))
    assert len(placements) == 4
    offsets = [float(item["source_in_sec"]) for item in placements]
    assert offsets == pytest.approx([0.1, 0.0, 0.6, 0.3], abs=1e-6)
    assert len(set(offsets)) == 4
    for index, placement in enumerate(placements):
        if index in {0, 2}:
            assert placement["pip_narrator"] is True
            assert placement["pip_corner"] == "top_left"
            assert placement["pip_source_path"] == str(presenter.resolve())
            assert placement["pip_face_box"] == pytest.approx(pip_face_box)
        else:
            assert placement.get("pip_narrator", False) is False
            assert "pip_source_path" not in placement
            assert "pip_face_box" not in placement
    hinted = StudioRunner._broll_pip_face_box(
        StudioRunSpec(),
        ChannelProfile(name="hint", speaker_x_hint=0.42),
    )
    assert hinted == pytest.approx([0.42, 0.35, 0.22, 0.30])


def test_batch_missing_video_isolated_file_not_found(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    good_one = _copy_media(media_templates, tmp_path / "missing_one")
    good_three = _copy_media(media_templates, tmp_path / "missing_three")
    v1 = good_one["video"].with_name("um.mp4")
    v3 = good_three["video"].with_name("tres.mp4")
    good_one["video"].rename(v1)
    good_three["video"].rename(v3)
    missing = tmp_path / "dois.mp4"
    root = tmp_path / "batch_missing_out"
    fake = FakeWorkerRunner(
        broll_asset=good_one["broll"],
        music_asset=good_one["music"],
        sfx_asset=good_one["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    spec = StudioRunSpec(
        mode="batch_independent",
        inputs=[str(v1), str(missing), str(v3)],
        output_dir=str(root),
        decup_engine="vf_cut",
        decup_profile="balanced",
        stages=["decup"],
    )
    report = studio.run(spec)
    assert report.ok is False
    assert len(report.items) == 3
    assert [item.ok for item in report.items] == [True, False, True]
    assert len(report.completed) == 2
    assert len(report.failed) == 1
    assert report.failed[0].errors[0]["code"] == "file_not_found"
    assert report.failed[0].item_index == 1
    assert report.errors[0]["input"] == str(missing)
    assert Path(report.items[0].output_dir).is_dir()
    assert Path(report.items[2].output_dir).is_dir()
    assert not Path(report.items[1].output_dir).joinpath(
        "um_final.kdenlive"
    ).exists()


def test_short_standalone_defaults_aggressive_and_respects_override(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    studio, fake = _make_runner(media)
    default_report = studio.run(
        StudioRunSpec(
            mode="short_standalone",
            inputs=[str(media["video"])],
            output_dir=str(tmp_path / "short_standalone_default"),
            channel_profile="default",
            decup_engine="vf_cut",
            stages=["decup"],
        )
    )
    assert default_report.ok is True, default_report.errors
    assert default_report.mode == "short_standalone"
    assert fake.decup_requests[-1]["profile"] == "aggressive"

    override_report = studio.run(
        StudioRunSpec(
            mode="short_standalone",
            inputs=[str(media["video"])],
            output_dir=str(tmp_path / "short_standalone_override"),
            channel_profile="default",
            decup_engine="vf_cut",
            decup_profile="conservative",
            stages=["decup"],
        )
    )
    assert override_report.ok is True, override_report.errors
    assert fake.decup_requests[-1]["profile"] == "conservative"


def test_multi_source_missing_audio_raises_value_error(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    studio, fake = _make_runner(media)
    spec = StudioRunSpec(
        mode="multi_source",
        inputs=[
            MediaInputSpec(
                path=str(media["video"]),
                role="b_roll_source",
                label="pool",
            )
        ],
        output_dir=str(tmp_path / "multi_missing_audio"),
        stages=["decup"],
    )
    with pytest.raises(ValueError, match="multi_source_missing_audio_track"):
        studio.run(spec)
    assert fake.decup_requests == []


def test_short_from_long_reuses_decup_and_renders_portrait_mograph_captions(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    studio, fake = _make_runner(media)
    long_report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(tmp_path / "short_source_long"),
            channel_profile="default",
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
        )
    )
    assert long_report.ok is True, long_report.errors
    source_job_path = Path(long_report.job_state_path)
    decup_before = len(fake.decup_requests)
    short_out = tmp_path / "short_from_long_out"
    report = studio.run(
        StudioRunSpec(
            mode="short_from_long",
            source_job_state=str(source_job_path),
            output_dir=str(short_out),
            channel_profile="default",
            stages=["shorts", "mograph", "captions"],
            short_windows=[
                {
                    "start_sec": 0.1,
                    "end_sec": 0.8,
                    "layout": "full_face",
                    "short_name": "short_01",
                }
            ],
        )
    )
    assert report.ok is True, report.errors
    assert report.mode == "short_from_long"
    assert len(fake.decup_requests) == decup_before
    shorts_calls = fake.calls_for("vf-shorts", "create")
    assert len(shorts_calls) == 1
    short_cmd = shorts_calls[0]
    assert short_cmd[short_cmd.index("--job-state") + 1] == str(source_job_path)
    assert short_cmd[short_cmd.index("--source-mode") + 1] == "from_long_job"
    caption_calls = fake.calls_for("vf-captions", "generate")
    assert caption_calls
    caption_cmd = caption_calls[-1]
    assert caption_cmd[caption_cmd.index("--caption-size") + 1] == "grande"
    assert caption_cmd[caption_cmd.index("--caption-position") + 1] == "lower_third"
    assert fake.calls_for("vf-mograph", "apply")
    created = report.artifacts["shorts"]
    assert created
    short_job = read_json_model(Path(created[0]["job_state_path"]), JobState)
    assert short_job.aspect_preset == "portrait_9_16"
    assert short_job.safe_area is not None
    assert short_job.safe_area.aspect == "portrait_9_16"
    assert report.artifacts["short_from_long"]["reused_decup"] is True
    assert set(report.stages_completed) >= {"shorts", "mograph", "captions"}


def test_short_from_long_missing_source_transcript_fails_closed(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    studio, fake = _make_runner(media)
    source_job_path = tmp_path / "long_without_transcript_job.json"
    write_json_atomic(
        source_job_path,
        JobState(
            job_id="long_no_transcript",
            project_dir=str(tmp_path),
            source_video=str(media["video"].resolve()),
            edited_transcript_path="",
            completed_stages=["cut"],
            layout_version=2,
        ),
    )
    report = studio.run(
        StudioRunSpec(
            mode="short_from_long",
            source_job_state=str(source_job_path),
            output_dir=str(tmp_path / "short_missing_transcript"),
            short_windows=[
                {
                    "start_sec": 0.1,
                    "end_sec": 0.8,
                    "layout": "full_face",
                    "short_name": "short_01",
                }
            ],
        )
    )
    assert report.ok is False
    assert report.errors
    assert report.errors[0]["code"] == "missing_source_transcript"
    assert not fake.calls_for("vf-shorts", "create")


def test_studio_mode_aliases_and_strict_schema() -> None:
    from pydantic import ValidationError

    assert StudioRunSpec(mode="batch").mode == "batch_independent"
    assert StudioRunSpec(mode="short_from_long").mode == "short_from_long"
    assert StudioRunSpec(mode="short_standalone").mode == "short_standalone"
    with pytest.raises(ValidationError):
        StudioRunSpec(mode="invalid_mode")
    with pytest.raises(ValidationError):
        StudioRunSpec(unlisted_field=True)


def test_resume_after_audio_failure_skips_completed_stages(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        fail_audio_once=True,
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "resume_out"
    spec = StudioRunSpec(
        mode="single",
        inputs=[str(media["video"])],
        output_dir=str(out),
        channel_profile="default",
        decup_engine="vf_cut",
        decup_profile="balanced",
        stages=["decup", "broll", "mograph", "audio", "captions", "finalize"],
    )
    first = studio.run(spec)
    assert first.ok is False
    assert first.stages_completed == ["decup", "broll", "mograph"]
    assert first.stages_failed == ["audio"]
    assert first.errors[0]["stage"] == "audio"
    assert len(fake.decup_requests) == 1
    searches_before = len(fake.calls_for("vf-broll", "suggest-slots"))
    mograph_before = len(fake.calls_for("vf-mograph", "suggest-camera-fx"))
    job = read_json_model(Path(first.job_state_path), JobState)
    assert {"decup", "cut", "broll", "mograph", "motion"} <= set(
        job.completed_stages
    )
    assert "audio" not in job.completed_stages

    second = studio.run(spec)
    assert second.ok is True, second.errors
    assert second.stages_skipped == ["decup", "broll", "mograph"]
    assert second.stages_completed[-3:] == ["audio", "captions", "finalize"]
    assert len(fake.decup_requests) == 1
    assert len(fake.calls_for("vf-broll", "suggest-slots")) == searches_before
    assert len(fake.calls_for("vf-broll", "apply")) == 1
    assert len(fake.calls_for("vf-mograph", "suggest-camera-fx")) == mograph_before
    assert len(fake.calls_for("vf-mograph", "apply")) == 1
    assert len(fake.calls_for("vf-audio", "apply")) == 1
    assert Path(second.final_kdenlive_path).is_file()
    assert second.validation.get("ok") is True


def test_compare_decup_isolates_engines_and_writes_comparison(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "compare_out"
    payload = studio.compare_decup(
        media["video"],
        out,
        decup_profile="balanced",
        channel_profile="default",
    )
    assert payload["ok"] is True
    assert payload["engines"]["vf_cut"]["ok"] is True
    assert payload["engines"]["vf_decup"]["ok"] is True
    assert payload["engines"]["vf_cut"]["kdenlive_valid"] is True
    assert payload["engines"]["vf_decup"]["kdenlive_valid"] is True
    assert (out / "cut").is_dir()
    assert (out / "decup").is_dir()
    assert (out / "cut" / "video_final.kdenlive").is_file()
    assert (out / "decup" / "video_final.kdenlive").is_file()
    comparison = payload["comparison"]
    assert comparison["edited_duration_sec"]["vf_cut"] > comparison[
        "edited_duration_sec"
    ]["vf_decup"]
    assert comparison["clip_count"]["vf_cut"] == 2
    assert comparison["clip_count"]["vf_decup"] == 3
    assert comparison["words_kept"]["vf_decup"] > comparison["words_kept"]["vf_cut"]
    assert comparison["kdenlive_valid"] == {"vf_cut": True, "vf_decup": True}
    comparison_file = out / "decup_comparison.json"
    assert comparison_file.is_file()
    saved = json.loads(comparison_file.read_text(encoding="utf-8"))
    assert saved["ok"] is True
    assert saved["outputs"] == {"vf_cut": "cut", "vf_decup": "decup"}
    assert [request["engine"] for request in fake.decup_requests] == [
        "vf_cut",
        "vf_decup",
    ]
    # Both requests were run in isolated output folders.
    assert str(out / "cut") in fake.decup_requests[0]["output_dir"]
    assert str(out / "decup") in fake.decup_requests[1]["output_dir"]
    assert fake.decup_requests[0]["work_dir"] != fake.decup_requests[1]["work_dir"]


def test_cli_health_catalog_and_compare_wiring(
    media_templates: dict[str, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from vf_orchestrator import cli as studio_cli

    media = _copy_media(media_templates, tmp_path)
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    original_cls = studio_cli.StudioRunner
    studio_cli.StudioRunner = lambda **kwargs: StudioRunner(  # type: ignore[assignment]
        worker_runner=fake,
        timeout_sec=30.0,
    )
    try:
        assert studio_cli.main(["health", "--offline"]) == 0
        health_payload = json.loads(capsys.readouterr().out)
        assert health_payload["ok"] is True
        assert health_payload["modes"] == [
            "single",
            "batch_independent",
            "multi_source",
            "short_from_long",
            "short_standalone",
        ]

        assert studio_cli.main(["health"]) == 0
        capsys.readouterr()

        assert studio_cli.main(["catalog-enum"]) == 0
        catalog = json.loads(capsys.readouterr().out)
        assert catalog["schema_version"] == 1
        assert catalog["tags_by_type"]["video"] == ["tech"]

        out = tmp_path / "cli_compare"
        assert (
            studio_cli.main(
                [
                    "compare-decup",
                    str(media["video"]),
                    "--output-dir",
                    str(out),
                ]
            )
            == 0
        )
        compare_payload = json.loads(capsys.readouterr().out)
        assert compare_payload["ok"] is True
        assert (out / "decup_comparison.json").is_file()
    finally:
        studio_cli.StudioRunner = original_cls


def test_root_recipes_channels_and_themes_migrated() -> None:
    root = Path(__file__).resolve().parents[3]
    channels = sorted((root / "channels").glob("*.json"))
    recipes = sorted((root / "recipes").glob("*.md"))
    themes = sorted((root / "themes").glob("*.json"))
    assert len(channels) == 8
    assert len(recipes) == 18
    assert "long_dynamic_ready_16x9" in {path.stem for path in recipes}
    assert {path.stem for path in themes} == {"bernardes_ai", "canal_principal"}
    for path in channels:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["decup_engine"] == "vf_cut"
        assert data["decup_profile"] in {"conservative", "balanced", "aggressive"}
    for path in recipes:
        text = path.read_text(encoding="utf-8")
        recipe = load_recipe_spec(path)
        assert recipe.slug == path.stem
        assert recipe.decup_profile in {
            "conservative",
            "balanced",
            "aggressive",
        }
        assert recipe.editorial_instructions_md
        assert recipe.schema_version == 1
        assert recipe.video_kind
        assert "vf-motion" not in text


def test_decup_verify_convergence_retries_safe_actions(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        verify_fail_attempts=1,
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "convergence_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
        )
    )
    assert report.ok is True, report.errors
    assert report.stages_completed == ["decup"]
    assert len(fake.decup_requests) == 2
    assert fake.decup_requests[0]["auto_approve_clean"] is False
    assert fake.decup_requests[1]["auto_approve_clean"] is True
    assert report.artifacts["decup"]["convergence_attempts"] == 2
    assert report.artifacts["decup"]["convergence_warnings"] == []


def test_decup_verify_convergence_exhaustion_reports_warnings(
    media_templates: dict[str, Path],
    tmp_path: Path,
) -> None:
    media = _copy_media(media_templates, tmp_path)
    fake = FakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
        verify_fail_attempts=5,
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "convergence_fail_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
            decup_fail_policy="strict_stop",
        )
    )
    assert report.ok is False
    assert len(fake.decup_requests) == 4
    assert report.stages_failed == ["decup"]
    assert report.errors[0]["code"] == "decup_needs_review"
    warnings = report.artifacts.get("decup_convergence_warnings")
    assert warnings
    assert any("verify_not_converged" in item for item in warnings)
    assert any(
        "dead_silences=1" in item and "heard_repetitions=1" in item
        for item in warnings
    )
    assert any(
        item.startswith("decup_convergence_warning:")
        for item in report.warnings
    )


@pytest.mark.parametrize(
    ("stagnated_flag", "repeat_signature"),
    [(False, True), (True, False)],
)
def test_decup_verify_convergence_stops_early_on_stagnation(
    media_templates: dict[str, Path],
    tmp_path: Path,
    stagnated_flag: bool,
    repeat_signature: bool,
) -> None:
    media = _copy_media(media_templates, tmp_path)

    class StagnatingFakeWorkerRunner(FakeWorkerRunner):
        def _handle_decup(
            self,
            binary: str,
            args: list[str],
        ) -> dict[str, Any]:
            del binary
            request_path = Path(self._arg(args, "--request-json"))
            request = json.loads(request_path.read_text(encoding="utf-8"))
            self.decup_requests.append(request)
            attempt = len(self.decup_requests)
            work_dir = Path(request["work_dir"])
            work_dir.mkdir(parents=True, exist_ok=True)
            plan_path = work_dir / "cut_plan.json"
            blocking = ["verify_not_passed", "dead_silences=1"]
            signature = (
                "same-signature"
                if repeat_signature
                else f"signature-{attempt}"
            )
            write_json_atomic(
                plan_path,
                {
                    "verify_passed": False,
                    "blocking_reasons": blocking,
                    "residual_repetitions": [],
                    "verify_summary": {
                        "plan_signature": signature,
                        "dead_silences_count": 1,
                        "dead_silences": [{}],
                        "heard_repetitions_count": 0,
                        "heard_repetitions": [],
                    },
                },
            )
            review_summary: dict[str, Any] = {
                "blocking_reasons": blocking,
            }
            if stagnated_flag and attempt >= 2:
                review_summary["stagnated"] = True
            return DecupResult(
                ok=True,
                engine=str(request["engine"]),  # type: ignore[arg-type]
                status="needs_review",
                job_state_path="",
                base_timeline_path="",
                edited_transcript_path="",
                aligned_words_path="",
                audio_envelope_path="",
                kdenlive_path="",
                metrics={},
                error_code="",
                blocking_reasons=blocking,
                plan_path=str(plan_path),
                review_summary=review_summary,
            ).model_dump(mode="json")

    fake = StagnatingFakeWorkerRunner(
        broll_asset=media["broll"],
        music_asset=media["music"],
        sfx_asset=media["sfx"],
    )
    studio = StudioRunner(worker_runner=fake, timeout_sec=30.0)
    out = tmp_path / "stagnation_out"
    report = studio.run(
        StudioRunSpec(
            mode="single",
            inputs=[str(media["video"])],
            output_dir=str(out),
            channel_profile="default",
            decup_engine="vf_cut",
            decup_profile="balanced",
            stages=["decup"],
            decup_fail_policy="strict_stop",
        )
    )
    assert report.ok is False
    assert report.stages_failed == ["decup"]
    assert report.errors[0]["code"] == "decup_needs_review"
    assert len(fake.decup_requests) == 2
    assert fake.decup_requests[0]["auto_approve_clean"] is False
    assert fake.decup_requests[1]["auto_approve_clean"] is True
    warnings = report.artifacts.get("decup_convergence_warnings")
    assert warnings
    assert any(
        "verify_not_converged:vf_cut:attempts=2:stagnated:" in item
        for item in warnings
    )
    assert any(
        item.startswith("decup_convergence_warning:")
        for item in report.warnings
    )
