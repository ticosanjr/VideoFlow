"""Phase 5 tests: Vault-first cascade, opt-in fallback and PiP metadata."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from PIL import Image
from vf_core.contracts import (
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

from vf_broll import vault_adapter
from vf_broll.models import BrollPlacement
from vf_broll.pipeline import apply_broll_project
from vf_broll.providers import search_broll


def _png(path: Path, width: int = 1920, height: int = 1080) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    yy, xx = np.mgrid[0:height, 0:width]
    pattern = (((xx // 16 + yy // 16) % 2) * 36 - 18).astype(np.int16)
    base = np.asarray((30, 120, 200), dtype=np.int16)
    array = np.clip(base[None, None, :] + pattern[:, :, None], 0, 255).astype(
        np.uint8
    )
    Image.fromarray(array, mode="RGB").save(path, format="PNG")
    return path


def _request_path(command: list[str]) -> Path:
    index = command.index("--request-json")
    return Path(command[index + 1])


class FakeVaultRunner:
    """Injected CLI runner reading request JSON while it is still alive."""

    def __init__(
        self,
        *,
        results: list[dict[str, Any]] | None = None,
        catalog: dict[str, Any] | None = None,
    ) -> None:
        self.results = results or []
        self.catalog = catalog
        self.calls: list[tuple[str, dict[str, Any] | None]] = []
        self.commands: list[list[str]] = []

    def __call__(self, command: list[str], **kwargs: Any) -> dict[str, Any]:
        self.commands.append(list(command))
        subcommand = command[command.index("vf-vault") + 1]
        request: dict[str, Any] | None = None
        if "--request-json" in command:
            request = json.loads(_request_path(command).read_text(encoding="utf-8"))
        self.calls.append((subcommand, request))
        if subcommand == "query-json":
            return {
                "ok": True,
                "media_type": request.get("media_type") if request else "",
                "search_mode": "lexical",
                "count": len(self.results),
                "results": list(self.results),
                "items": list(self.results),
                "assets": list(self.results),
                "cooldown_relaxed": False,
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


def _broll_job(tmp_path: Path) -> Path:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"vf-broll source")
    transcript = EditedTranscript(
        source_video=str(source.resolve()),
        width=640,
        height=360,
        fps_num=30,
        fps_den=1,
        edited_duration_sec=4.0,
        sentences=[
            EditedSentence(
                id=0,
                edited_start_sec=0.2,
                edited_end_sec=2.0,
                source_start_sec=0.2,
                source_end_sec=2.0,
                text="cidade à noite com carros",
                words=[
                    EditedWord(
                        word=word,
                        edited_start_sec=0.2 + index * 0.3,
                        edited_end_sec=0.2 + (index + 1) * 0.3,
                        source_start_sec=0.2 + index * 0.3,
                        source_end_sec=0.2 + (index + 1) * 0.3,
                    )
                    for index, word in enumerate("cidade à noite com carros".split())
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
        duration_frames=120,
        av_group_key="cut-1",
    )
    base = BaseTimeline(
        source_video=str(source.resolve()),
        edited_duration_sec=4.0,
        profile=KdenliveProfile(width=640, height=360, fps_num=30, fps_den=1),
        assets=[
            KdenliveAsset(
                asset_id="source",
                path=str(source.resolve()),
                kind="video",
                duration_frames=120,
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
    job = JobState(
        job_id="broll-phase5-job",
        project_dir=str(tmp_path),
        source_video=str(source.resolve()),
        base_video="",
        base_timeline_path=str(base_path.resolve()),
        edited_transcript_path=str(transcript_path.resolve()),
        completed_stages=["cut"],
        manifests={},
    )
    job_path = tmp_path / "job_state.json"
    write_json_atomic(job_path, job)
    return job_path


def test_vault_adapter_injects_runner_for_query_catalog_and_record() -> None:
    runner = FakeVaultRunner(
        results=[{"asset_id": 7, "media_type": "image"}],
        catalog=VaultEnumCatalog(
            tags_by_type={
                "video": ["tema:tech"],
                "image": ["tema:tech"],
                "sfx": [],
                "music": [],
            },
            labels=["featured"],
            audio_ids={"sfx": [], "music": []},
            updated_at_utc="2026-12-19T00:00:00+00:00",
        ).model_dump(mode="json"),
    )
    client = vault_adapter.VaultAdapter(
        runner=runner,
        data_dir="/tmp/vf-vault-test-data",
    )
    payload = client.query(
        "image",
        "cidade",
        required_tags=["tema:tech"],
        asset_ids=[7],
        recent_used_ids=[3],
        cooldown_window=3,
        min_score=0.22,
    )
    assert payload["ok"] is True
    subcommand, request = runner.calls[-1]
    assert subcommand == "query-json"
    assert request == {
        "media_type": "image",
        "query": "cidade",
        "required_tags": ["tema:tech"],
        "prefer_tags": [],
        "asset_ids": [7],
        "orientation": "any",
        "min_score": 0.22,
        "limit": 10,
        "exclude_ids": [],
        "recent_used_ids": [3],
        "cooldown_window": 3,
        "strict_enum": True,
        "no_embed": False,
    }
    catalog = client.catalog_enum()
    assert catalog.tags_by_type["image"] == ["tema:tech"]
    assert runner.calls[-1][0] == "catalog-enum"
    recorded = client.record_use([7])
    assert recorded["recorded"] == [7]
    assert runner.calls[-1] == ("record-use", {"asset_ids": [7]})


def test_search_broll_vault_first_uses_local_vault_without_http(
    tmp_path: Path,
) -> None:
    image = _png(tmp_path / "cidade.png")
    runner = FakeVaultRunner(
        results=[
            {
                "asset_id": 7,
                "file_path": str(image.resolve()),
                "media_type": "image",
                "title": "Cidade",
                "duration_ms": 0,
                "peak_frame_ms": 320,
                "tags": ["tema:tech"],
                "license": "local_curated",
                "score": 0.91,
            }
        ]
    )
    calls = {"http": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        vault_runner=runner,
    )
    assert warnings == []
    assert calls["http"] == 0
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.provider == "vf_vault"
    assert candidate.candidate_id == "vault-7"
    assert candidate.asset_id == 7
    assert candidate.peak_frame_ms == 320
    assert candidate.tags == ["tema:tech"]
    assert Path(candidate.local_path) == image.resolve()
    catalog = json.loads((tmp_path / "out" / "broll_catalog.json").read_text(encoding="utf-8"))
    assert catalog["vault-7"]["asset_id"] == 7
    assert catalog["vault-7"]["peak_frame_ms"] == 320


def test_search_broll_vault_first_fallback_is_opt_in(
    tmp_path: Path,
) -> None:
    image_bytes = tmp_path / "bytes.png"
    _png(image_bytes, 800, 600)
    raw_png = image_bytes.read_bytes()
    calls = {"http": 0, "api": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        if "api.openverse.org" in str(request.url):
            calls["api"] += 1
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "ov-1",
                            "title": "cidade online",
                            "license": "cc0",
                            "url": "https://cdn.test/cidade.png",
                            "foreign_landing_url": "https://ov.test/1",
                            "width": 800,
                            "height": 600,
                        }
                    ]
                },
            )
        return httpx.Response(200, content=raw_png)

    blocked_runner = FakeVaultRunner(results=[])
    blocked, blocked_warnings = search_broll(
        "cidade",
        tmp_path / "blocked",
        kind="image",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        allow_external_fallback=False,
        vault_runner=blocked_runner,
    )
    assert blocked == []
    assert calls["http"] == 0
    assert "gap_unfilled" in blocked_warnings

    allowed, allowed_warnings = search_broll(
        "cidade",
        tmp_path / "allowed",
        kind="image",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        allow_external_fallback=True,
        vault_runner=FakeVaultRunner(results=[]),
    )
    assert len(allowed) == 1
    assert allowed[0].provider == "openverse"
    assert "gap_unfilled" not in allowed_warnings
    assert calls["api"] >= 1
    assert calls["http"] >= 2


def test_search_broll_vault_only_never_calls_http(tmp_path: Path) -> None:
    calls = {"total": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["total"] += 1
        return httpx.Response(404)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "out",
        kind="image",
        limit=2,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_only",
        allow_external_fallback=True,
        vault_runner=FakeVaultRunner(results=[]),
    )
    assert candidates == []
    assert calls["total"] == 0
    assert "gap_unfilled" in warnings


def test_pip_metadata_and_asset_timing_propagate_to_manifest(
    tmp_path: Path,
) -> None:
    job_path = _broll_job(tmp_path)
    image = _png(tmp_path / "pip.png", 1280, 720)
    runner = FakeVaultRunner()
    placement = BrollPlacement(
        asset_id="pip_broll",
        local_path=str(image),
        kind="image",
        start_sec=0.5,
        end_sec=2.0,
        motion="zoom_in",
        provider="vf_vault",
        candidate_id="vault-42",
        vault_asset_id=42,
        peak_frame_ms=640,
        pip_narrator=True,
        pip_corner="top-right",
        tags=["tema:tech"],
    )
    assert placement.pip_corner == "top_right"
    result = apply_broll_project(
        output_dir=tmp_path / "apply",
        placements=[placement],
        job_state_path=job_path,
        vault_runner=runner,
    )
    assert result.placement_count == 1
    manifest = read_json_model(Path(result.manifest_path), StageManifest)
    asset = manifest.assets[0]
    assert asset.meta["pip_narrator"] is True
    assert asset.meta["pip_corner"] == "top_right"
    assert asset.meta["peak_frame_ms"] == 640
    assert asset.meta["vault_asset_id"] == 42
    assert asset.meta["tags"] == ["tema:tech"]
    timing = asset.meta["timing"]
    assert timing["duration_ms"] == 1500
    assert timing["peak_frame_ms"] == 640
    assert timing["aspect"] == "landscape_16_9"
    assert len(timing["content_hash"]) == 64
    assert manifest.meta["asset_timings"]["pip_broll"]["peak_frame_ms"] == 640
    assert manifest.meta["pip_assets"] == ["pip_broll"]
    kdenlive_text = Path(result.kdenlive_path).read_text(encoding="utf-8")
    assert "qtblend" in kdenlive_text
    assert runner.calls[-1] == ("record-use", {"asset_ids": [42]})


def test_search_broll_vault_asset_id_resolves_direct_without_http(
    tmp_path: Path,
) -> None:
    image = _png(tmp_path / "direto.png")
    runner = FakeVaultRunner(
        results=[
            {
                "asset_id": 7,
                "file_path": str(image.resolve()),
                "media_type": "image",
                "title": "Direto",
                "duration_ms": 0,
                "peak_frame_ms": 0,
                "tags": [],
                "license": "local_curated",
                "score": 0.01,
            }
        ]
    )
    calls = {"http": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        return httpx.Response(500)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "direct",
        kind="image",
        limit=5,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        allow_external_fallback=True,
        min_score=0.9,
        required_tags=["tema:inexistente"],
        vault_asset_ids=[7],
        vault_runner=runner,
    )
    assert len(candidates) == 1
    assert candidates[0].asset_id == 7
    assert candidates[0].local_path == str(image.resolve())
    assert calls["http"] == 0
    assert warnings == []
    assert "broll_vault_fallback_to_external" not in warnings
    assert len(runner.calls) == 1
    subcommand, request = runner.calls[0]
    assert subcommand == "query-json"
    assert request is not None
    assert request["media_type"] == "image"
    assert request["asset_ids"] == [7]
    assert request["required_tags"] == []
    assert request["min_score"] == 0.0
    assert request["orientation"] == "any"


def test_search_broll_vault_asset_id_missing_fails_closed(
    tmp_path: Path,
) -> None:
    calls = {"http": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["http"] += 1
        return httpx.Response(500)

    candidates, warnings = search_broll(
        "cidade",
        tmp_path / "missing",
        kind="image",
        limit=1,
        providers=["openverse"],
        transport=httpx.MockTransport(handler),
        source_mode="vault_first",
        allow_external_fallback=True,
        asset_ids=[999],
        vault_runner=FakeVaultRunner(results=[]),
    )
    assert candidates == []
    assert calls["http"] == 0
    assert "vault_asset_id_not_found:999" in warnings
    assert "broll_vault_fallback_to_external" not in warnings

    with pytest.raises(ValueError, match="vault_asset_id_not_found:999"):
        search_broll(
            "cidade",
            tmp_path / "missing_only",
            kind="image",
            limit=1,
            providers=["openverse"],
            transport=httpx.MockTransport(handler),
            source_mode="vault_only",
            asset_ids=[999],
            vault_runner=FakeVaultRunner(results=[]),
        )
    assert calls["http"] == 0


def test_apply_broll_real_vault_record_use_has_no_failed_warning(
    tmp_path: Path,
) -> None:
    root = Path(__file__).resolve().parents[3]
    data_dir = tmp_path / "vault-data"
    image = _png(tmp_path / "vault_real.png", 1280, 720)
    ingest_request = tmp_path / "ingest.json"
    ingest_request.write_text(
        json.dumps(
            {
                "file_path": str(image.resolve()),
                "media_type": "image",
                "source_type": "image",
                "title": "Vault Real",
                "duration_sec": 0.0,
                "tags": ["tema:tech"],
                "license": "local_curated",
            }
        ),
        encoding="utf-8",
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "vf_vault.cli",
            "ingest-json",
            "--data-dir",
            str(data_dir),
            "--request-json",
            str(ingest_request),
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    asset_id = int(json.loads(completed.stdout)["ingested"][0]["id"])
    job_path = _broll_job(tmp_path)
    placement = BrollPlacement(
        asset_id="vault_real",
        local_path=str(image),
        kind="image",
        start_sec=0.5,
        end_sec=2.0,
        motion="zoom_in",
        provider="vf_vault",
        candidate_id=f"vault-{asset_id}",
        vault_asset_id=asset_id,
    )

    result = apply_broll_project(
        output_dir=tmp_path / "apply_real",
        placements=[placement],
        job_state_path=job_path,
        vault_data_dir=data_dir,
    )

    assert result.placement_count == 1
    assert not any(
        warning.startswith("vault_record_use_failed")
        for warning in result.warnings
    )
    with sqlite3.connect(data_dir / "broll.db") as connection:
        row = connection.execute(
            "SELECT use_count FROM assets WHERE id = ?",
            (asset_id,),
        ).fetchone()
    assert row is not None and int(row[0]) == 1


def test_apply_broll_skips_local_and_zero_vault_ids_for_record_use(
    tmp_path: Path,
) -> None:
    job_path = _broll_job(tmp_path)
    local_image = _png(tmp_path / "local_candidate.png", 1280, 720)
    zero_image = _png(tmp_path / "vault_zero.png", 1280, 720)
    runner = FakeVaultRunner()
    placements = [
        BrollPlacement(
            asset_id="local_candidate",
            local_path=str(local_image),
            kind="image",
            start_sec=0.5,
            end_sec=1.7,
            provider="local",
            candidate_id="42",
        ),
        BrollPlacement(
            asset_id="local_with_positive_id",
            local_path=str(local_image),
            kind="image",
            start_sec=1.9,
            end_sec=3.0,
            provider="local",
            candidate_id="vault-88",
            vault_asset_id=88,
        ),
        BrollPlacement(
            asset_id="vf_vault_zero_id",
            local_path=str(zero_image),
            kind="image",
            start_sec=3.2,
            end_sec=3.9,
            provider="vf_vault",
            candidate_id="vault-77",
            vault_asset_id=0,
        ),
    ]

    result = apply_broll_project(
        output_dir=tmp_path / "skip_record",
        placements=placements,
        job_state_path=job_path,
        vault_runner=runner,
    )

    assert result.placement_count >= 3
    assert runner.calls == []
    assert not any(
        warning.startswith("vault_record_use_failed")
        for warning in result.warnings
    )


def test_apply_broll_records_vault_alias_with_env_data_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_path = _broll_job(tmp_path)
    image = _png(tmp_path / "vault_alias.png", 1280, 720)
    data_dir = (tmp_path / "env-vault-data").resolve()
    monkeypatch.setenv("VF_VAULT_DATA_DIR", str(data_dir))
    runner = FakeVaultRunner()
    placement = BrollPlacement(
        asset_id="vault_alias",
        local_path=str(image),
        kind="image",
        start_sec=0.5,
        end_sec=2.0,
        provider="vault",
        candidate_id="vault-55",
        vault_asset_id=55,
    )

    result = apply_broll_project(
        output_dir=tmp_path / "alias_record",
        placements=[placement],
        job_state_path=job_path,
        vault_runner=runner,
    )

    assert result.placement_count == 1
    assert runner.calls[-1] == ("record-use", {"asset_ids": [55]})
    command = runner.commands[-1]
    assert "--data-dir" in command
    assert command[command.index("--data-dir") + 1] == str(data_dir)
    assert not any(
        warning.startswith("vault_record_use_failed")
        for warning in result.warnings
    )
