"""Phase 5 tests: Vault-only audio, peak-frame sync and cooldown."""

from __future__ import annotations

import json
import wave
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from vf_core.contracts import (
    AssetEntry,
    EditedSentence,
    EditedTranscript,
    EditedWord,
    JobState,
    StageManifest,
    VaultEnumCatalog,
    read_json_model,
    write_json_atomic,
)
from vf_core.envelope import BaseTimeline
from vf_core.kdenlive import (
    KdenliveAsset,
    KdenliveClipItem,
    KdenliveProfile,
    KdenliveTrackSpec,
)

from vf_audio import mcp_server, vault_adapter
from vf_audio.models import SfxPlacement
from vf_audio.pipeline import apply_audio_project
from vf_audio.providers import search_audio


def _tone_wav(
    path: Path,
    *,
    seconds: float = 1.2,
    sample_rate: int = 48000,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    t = np.arange(int(seconds * sample_rate), dtype=np.float64) / sample_rate
    signal = 0.4 * np.sin(2 * np.pi * 660 * t)
    pcm = (signal * 32767).astype("<i2")
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())
    return path


def _request_path(command: list[str]) -> Path:
    return Path(command[command.index("--request-json") + 1])


class FakeVaultRunner:
    def __init__(
        self,
        *,
        results: list[dict[str, Any]] | None = None,
        catalog: dict[str, Any] | None = None,
    ) -> None:
        self.results = results or []
        self.catalog = catalog
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    def __call__(self, command: list[str], **kwargs: Any) -> dict[str, Any]:
        subcommand = command[command.index("vf-vault") + 1]
        request: dict[str, Any] | None = None
        if "--request-json" in command:
            request = json.loads(_request_path(command).read_text(encoding="utf-8"))
        self.calls.append((subcommand, request))
        if subcommand == "query-json":
            results = list(self.results)
            return {
                "ok": True,
                "media_type": request.get("media_type") if request else "",
                "search_mode": "lexical",
                "count": len(results),
                "results": results,
                "items": results,
                "assets": results,
                "cooldown_relaxed": any(bool(item.get("cooldown_relaxed")) for item in results),
            }
        if subcommand == "catalog-enum":
            if self.catalog is not None:
                return dict(self.catalog)
            return VaultEnumCatalog(
                tags_by_type={
                    "video": [],
                    "image": [],
                    "sfx": [],
                    "music": [],
                },
                labels=[],
                audio_ids={"sfx": [], "music": []},
                updated_at_utc="2026-12-19T00:00:00+00:00",
            ).model_dump(mode="json")
        if subcommand == "record-use":
            ids = request.get("asset_ids", []) if request else []
            return {"ok": True, "recorded": ids, "missing": []}
        return {"ok": False, "error_code": "unknown"}


def _empty_catalog() -> dict[str, Any]:
    return VaultEnumCatalog(
        tags_by_type={"video": [], "image": [], "sfx": [], "music": []},
        labels=[],
        audio_ids={"sfx": [], "music": []},
        updated_at_utc="2026-12-19T00:00:00+00:00",
    ).model_dump(mode="json")


def _audio_job(tmp_path: Path) -> Path:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-audio source")
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=8.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.2,
                edited_end_sec=2.0,
                source_start_sec=0.2,
                source_end_sec=2.0,
                text="fala inicial do vídeo",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=0.2 + index * 0.4,
                        edited_end_sec=0.2 + (index + 1) * 0.4,
                        source_start_sec=0.2 + index * 0.4,
                        source_end_sec=0.2 + (index + 1) * 0.4,
                    )
                    for index, word in enumerate("fala inicial do vídeo".split())
                ],
            )
        ],
    )
    transcript_path = tmp_path / "edited_transcript.json"
    write_json_atomic(transcript_path, transcript)
    clip = KdenliveClipItem(
        asset_id="source",
        timeline_in_frame=0,
        source_in_frame=0,
        duration_frames=240,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source.resolve()),
        edited_duration_sec=8.0,
        profile=KdenliveProfile(width=640, height=360, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source.resolve()),
                kind="video",
                duration_frames=240,
                width=640,
                height=360,
                fps_num=30,
                fps_den=1,
            )
        ],
        tracks=[
            KdenliveTrackSpec(name="A1", kind="audio", clips=[clip]),
            KdenliveTrackSpec(name="V1", kind="video", clips=[clip]),
        ],
    )
    base_path = tmp_path / "base_timeline.json"
    write_json_atomic(base_path, base)
    job_path = tmp_path / "job_state.json"
    job = JobState(
        job_id="audio-phase5-job",
        project_dir=str(tmp_path),
        source_video=str(source.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    write_json_atomic(job_path, job)
    return job_path


def _add_visual_manifest(
    job_path: Path,
    *,
    stage: str,
    start_sec: float,
    end_sec: float,
    peak_frame_ms: int,
    asset_id: str = "visual_1",
) -> None:
    job = read_json_model(job_path, JobState)
    work = job_path.parent
    manifest = StageManifest(
        stage=stage,  # type: ignore[arg-type]
        base_video=job.source_video,
        assets=[
            AssetEntry(
                asset_id=asset_id,
                stage=stage,  # type: ignore[arg-type]
                kind="video",
                path=str((work / f"{asset_id}.webm").resolve()),
                start_sec=start_sec,
                end_sec=end_sec,
                duration_sec=end_sec - start_sec,
                z_hint=20,
                approved=True,
                meta={
                    "peak_frame_ms": peak_frame_ms,
                    "timing": {
                        "duration_ms": int(round((end_sec - start_sec) * 1000)),
                        "peak_frame_ms": peak_frame_ms,
                        "aspect": "landscape_16_9",
                        "has_alpha": True,
                        "content_hash": "",
                    },
                },
            )
        ],
        created_at_utc="2026-12-19T00:00:00+00:00",
    )
    manifest_path = work / "manifests" / f"{stage}.json"
    write_json_atomic(manifest_path, manifest)
    job = job.model_copy(
        update={
            "manifests": {
                **dict(job.manifests),
                stage: str(manifest_path.resolve()),
            }
        }
    )
    write_json_atomic(job_path, job)


def test_audio_vault_adapter_query_catalog_record_injected() -> None:
    runner = FakeVaultRunner(
        results=[{"asset_id": 5, "media_type": "sfx"}],
        catalog={
            "schema_version": 1,
            "tags_by_type": {
                "video": [],
                "image": [],
                "sfx": ["sfx:whoosh"],
                "music": [],
            },
            "labels": [],
            "audio_ids": {"sfx": ["5:Whoosh"], "music": []},
            "updated_at_utc": "2026-12-19T05:00:00+00:00",
        },
    )
    client = vault_adapter.VaultAdapter(
        runner=runner,
        data_dir="/tmp/vf-audio-vault-data",
    )
    result = client.query(
        "sfx",
        "whoosh",
        required_tags=["sfx:whoosh"],
        recent_used_ids=[1, 2],
        cooldown_window=3,
        limit=4,
    )
    assert result["ok"] is True
    subcommand, request = runner.calls[-1]
    assert subcommand == "query-json"
    assert request["media_type"] == "sfx"
    assert request["required_tags"] == ["sfx:whoosh"]
    assert request["recent_used_ids"] == [1, 2]
    assert request["cooldown_window"] == 3
    assert request["limit"] == 4
    catalog = client.catalog_enum()
    assert catalog.audio_ids["sfx"] == ["5:Whoosh"]
    assert runner.calls[-1][0] == "catalog-enum"
    assert client.record_use([5])["recorded"] == [5]
    assert runner.calls[-1] == ("record-use", {"asset_ids": [5]})


def test_search_audio_vault_only_never_uses_external(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tone = _tone_wav(tmp_path / "whoosh.wav")
    runner = FakeVaultRunner(
        results=[
            {
                "asset_id": 5,
                "file_path": str(tone.resolve()),
                "media_type": "sfx",
                "title": "Whoosh Curado",
                "creator": "Equipe",
                "license": "local_curated",
                "duration_ms": 1200,
                "peak_frame_ms": 120,
                "gain_jitter_db": 0.5,
                "tags": ["sfx:whoosh"],
                "score": 0.87,
                "cooldown_relaxed": True,
            }
        ]
    )
    calls = {"http": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        return httpx.Response(500)

    monkeypatch.setenv("FREESOUND_API_KEY", "unused")
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "out",
        kind="sfx",
        limit=1,
        providers=["freesound"],
        transport=httpx.MockTransport(handler),
        vault_runner=runner,
    )
    assert warnings == []
    assert calls["http"] == 0
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.provider == "vf_vault"
    assert candidate.candidate_id == "vault-5"
    assert candidate.asset_id == 5
    assert candidate.peak_frame_ms == 120
    assert candidate.gain_jitter_db == 0.5
    assert candidate.tags == ["sfx:whoosh"]
    assert candidate.cooldown_relaxed is True
    catalog = json.loads((tmp_path / "out" / "audio_catalog.json").read_text(encoding="utf-8"))
    entry = catalog["vault-5"]
    assert entry["asset_id"] == 5
    assert entry["peak_frame_ms"] == 120
    assert entry["gain_jitter_db"] == 0.5


def test_search_audio_vault_only_empty_is_structured_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"http": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        return httpx.Response(200)

    runner = FakeVaultRunner(results=[], catalog=_empty_catalog())

    def fake_worker_json(command: list[str], **kwargs: Any) -> dict[str, Any]:
        return runner(command, **kwargs)

    monkeypatch.setattr(vault_adapter, "run_worker_json", fake_worker_json)
    with pytest.raises(ValueError, match="vault_empty_no_fallback"):
        search_audio(
            "whoosh",
            tmp_path / "out",
            kind="sfx",
            providers=["openverse"],
            transport=httpx.MockTransport(handler),
        )
    assert calls["http"] == 0

    payload = mcp_server.audio_search_impl(
        query="whoosh",
        output_dir=str(tmp_path / "mcp"),
        kind="sfx",
        providers=["openverse"],
    )
    assert payload["ok"] is False
    assert payload["error_code"] == "vault_empty_no_fallback"
    assert payload["fix_hint"]
    assert calls["http"] == 0


def test_search_audio_vault_first_fallback_requires_opt_in(
    tmp_path: Path,
) -> None:
    tone = _tone_wav(tmp_path / "media" / "sfx" / "whoosh.wav")
    media = tmp_path / "media"
    blocked, blocked_warnings = search_audio(
        "whoosh",
        tmp_path / "blocked",
        kind="sfx",
        limit=1,
        local_audio_dir=media,
        providers=["local"],
        source_mode="vault_first",
        allow_external_fallback=False,
        vault_runner=FakeVaultRunner(results=[]),
    )
    assert blocked == []
    assert "vault_fallback_blocked" in blocked_warnings

    allowed, _warnings = search_audio(
        "whoosh",
        tmp_path / "allowed",
        kind="sfx",
        limit=1,
        local_audio_dir=media,
        providers=["local"],
        source_mode="vault_first",
        allow_external_fallback=True,
        vault_runner=FakeVaultRunner(results=[]),
    )
    assert len(allowed) == 1
    assert allowed[0].provider == "local"
    assert Path(allowed[0].local_path) == tone.resolve()


def test_sfx_peak_frame_sync_uses_visual_manifest_and_gain_jitter(
    tmp_path: Path,
) -> None:
    job_path = _audio_job(tmp_path)
    _add_visual_manifest(
        job_path,
        stage="broll",
        start_sec=2.0,
        end_sec=6.0,
        peak_frame_ms=640,
    )
    tone = _tone_wav(tmp_path / "tone.wav", seconds=1.2)
    output = tmp_path / "out"
    output.mkdir()
    (output / "audio_catalog.json").write_text(
        json.dumps(
            {
                "vault-7": {
                    "candidate_id": "vault-7",
                    "kind": "sfx",
                    "provider": "vf_vault",
                    "local_path": str(tone.resolve()),
                    "title": "Whoosh Vault",
                    "license": "local_curated",
                    "asset_id": 7,
                    "peak_frame_ms": 120,
                    "gain_jitter_db": 0.5,
                    "tags": ["sfx:whoosh"],
                }
            }
        ),
        encoding="utf-8",
    )
    runner = FakeVaultRunner()
    result = apply_audio_project(
        output_dir=output,
        job_state_path=job_path,
        sfx=[
            SfxPlacement(
                asset_id="whoosh_vault",
                candidate_id="vault-7",
                at_sec=2.0,
                category="whoosh",
            )
        ],
        normalize_dialogue=False,
        generate_review_html=False,
        vault_runner=runner,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.meta["peak_offset_sec"] is not None
    assert asset.meta["peak_frame_ms"] >= 0
    assert asset.start_sec == pytest.approx(2.0 + (0.640 - 0.120), abs=1e-6)
    assert asset.meta["aligned_start_sec"] == pytest.approx(asset.start_sec, abs=1e-6)
    assert asset.meta["visual_event_asset_id"] == "visual_1"
    assert asset.meta["visual_event_peak_frame_ms"] == 640
    assert asset.meta["sfx_peak_frame_ms"] == 120
    assert asset.meta["gain_db"] == pytest.approx(-17.5)
    assert asset.meta["timing"]["peak_frame_ms"] >= 0
    assert manifest.meta["asset_timings"]["whoosh_vault"]
    assert runner.calls[-1] == ("record-use", {"asset_ids": [7]})


def test_sfx_peak_alignment_clamps_negative_start_with_source_in(
    tmp_path: Path,
) -> None:
    job_path = _audio_job(tmp_path)
    _add_visual_manifest(
        job_path,
        stage="broll",
        start_sec=0.0,
        end_sec=4.0,
        peak_frame_ms=100,
    )
    tone = _tone_wav(tmp_path / "tone-clamp.wav", seconds=1.5)
    result = apply_audio_project(
        output_dir=tmp_path / "clamp",
        job_state_path=job_path,
        sfx=[
            SfxPlacement(
                asset_id="clamped",
                local_path=str(tone),
                at_sec=0.0,
                peak_frame_ms=600,
                category="whoosh",
                provider="local",
            )
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.start_sec == 0.0
    assert asset.meta["source_in_sec"] == pytest.approx(0.5, abs=1e-6)
    assert asset.meta["source_in_frame"] == 15
    assert asset.meta["alignment_source_in_adjust_sec"] == pytest.approx(0.5, abs=1e-6)
    assert asset.meta["aligned_start_sec"] == 0.0


def test_audio_vault_query_forwards_cooldown_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tone = _tone_wav(tmp_path / "whoosh2.wav")
    runner = FakeVaultRunner(
        results=[
            {
                "asset_id": 9,
                "file_path": str(tone.resolve()),
                "media_type": "sfx",
                "duration_ms": 1200,
                "peak_frame_ms": 80,
                "tags": ["sfx:whoosh"],
                "score": 0.9,
                "cooldown_relaxed": True,
            }
        ]
    )

    def fake_worker_json(command: list[str], **kwargs: Any) -> dict[str, Any]:
        return runner(command, **kwargs)

    monkeypatch.setattr(vault_adapter, "run_worker_json", fake_worker_json)
    candidates, warnings = search_audio(
        "whoosh",
        tmp_path / "cooldown",
        kind="sfx",
        limit=1,
        required_tags=["sfx:whoosh"],
        recent_used_ids=[2, 4, 6],
        cooldown_window=3,
        source_mode="vault_only",
    )
    assert warnings == []
    assert candidates[0].candidate_id == "vault-9"
    subcommand, request = runner.calls[-1]
    assert subcommand == "query-json"
    assert request is not None
    assert request["recent_used_ids"] == [2, 4, 6]
    assert request["cooldown_window"] == 3
    assert request["required_tags"] == ["sfx:whoosh"]


def test_vault_record_use_history_feeds_next_query(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "vault-data"
    data_dir.mkdir()
    runner = FakeVaultRunner()
    client = vault_adapter.VaultAdapter(runner=runner, data_dir=data_dir)
    client.record_use([7, 8], media_type="sfx")
    client.query("sfx", "whoosh")
    subcommand, request = runner.calls[-1]
    assert subcommand == "query-json"
    assert request is not None
    assert request["recent_used_ids"] == [7, 8]


def test_sfx_anti_collision_spaces_same_event_and_dedupes_duplicate(
    tmp_path: Path,
) -> None:
    from vf_core.kdenlive import validate_kdenlive_file

    (tmp_path / "spaced").mkdir()
    job_path = _audio_job(tmp_path / "spaced")
    job = read_json_model(job_path, JobState)
    work = job_path.parent
    manifest = StageManifest(
        stage="motion",
        base_video=job.source_video,
        assets=[
            AssetEntry(
                asset_id="lower_third",
                stage="motion",
                kind="video",
                path=str((work / "lower_third.webm").resolve()),
                start_sec=0.0,
                end_sec=0.4,
                duration_sec=0.4,
                z_hint=20,
                approved=True,
                meta={"peak_frame_ms": 150},
            ),
            AssetEntry(
                asset_id="next_visual",
                stage="motion",
                kind="video",
                path=str((work / "next_visual.webm").resolve()),
                start_sec=2.5,
                end_sec=3.5,
                duration_sec=1.0,
                z_hint=20,
                approved=True,
                meta={"peak_frame_ms": 500},
            ),
        ],
        created_at_utc="2026-12-19T00:00:00+00:00",
    )
    manifest_path = work / "manifests" / "motion.json"
    write_json_atomic(manifest_path, manifest)
    write_json_atomic(
        job_path,
        job.model_copy(
            update={
                "manifests": {
                    **dict(job.manifests),
                    "motion": str(manifest_path.resolve()),
                }
            }
        ),
    )
    tone = _tone_wav(tmp_path / "collision.wav", seconds=1.5)
    result = apply_audio_project(
        output_dir=tmp_path / "spaced_out",
        job_state_path=job_path,
        sfx=[
            SfxPlacement(
                asset_id=f"sfx_{index:02d}",
                local_path=str(tone),
                at_sec=0.15,
                max_duration_sec=0.5,
                category="click",
                peak_frame_ms=0,
                event_asset_id="lower_third",
                align_peak=True,
            )
            for index in (1, 2)
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    manifest_out = read_json_model(
        Path(result.manifest_path), StageManifest
    )
    sfx_assets = sorted(
        (
            asset
            for asset in manifest_out.assets
            if asset.kind == "sfx"
        ),
        key=lambda item: item.start_sec,
    )
    assert result.sfx_count == 2
    assert len(sfx_assets) == 2
    assert sfx_assets[0].start_sec == pytest.approx(0.15, abs=1e-6)
    assert (
        sfx_assets[1].start_sec
        >= sfx_assets[0].start_sec + 2.5 - 1e-6
    )
    assert sfx_assets[1].start_sec >= sfx_assets[0].end_sec
    report = validate_kdenlive_file(Path(result.kdenlive_path))
    assert report["ok"] is True
    assert report["audio_tracks"] <= 3

    (tmp_path / "plain").mkdir()
    plain_job = _audio_job(tmp_path / "plain")
    plain_result = apply_audio_project(
        output_dir=tmp_path / "plain_out",
        job_state_path=plain_job,
        sfx=[
            SfxPlacement(
                asset_id=f"dup_{index:02d}",
                local_path=str(tone),
                at_sec=0.5,
                max_duration_sec=0.5,
                category="click",
                sync_to_visual=False,
            )
            for index in (1, 2)
        ],
        normalize_dialogue=False,
        generate_review_html=False,
    )
    assert plain_result.sfx_count == 1
    assert "audio_sfx_collision_deduped" in plain_result.warnings
    plain_report = validate_kdenlive_file(
        Path(plain_result.kdenlive_path)
    )
    assert plain_report["ok"] is True
    assert plain_report["audio_tracks"] <= 3
