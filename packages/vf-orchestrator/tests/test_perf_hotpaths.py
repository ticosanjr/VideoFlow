"""Equivalence and determinism tests for Phase 5 performance hot paths."""

from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from vf_core.cli_bridge import WorkerBridgeError
from vf_orchestrator import runner as studio_runner
from vf_orchestrator.runner import StudioRunner


def test_broll_selection_precomputed_dedupes_identical_sha256_paths(
    tmp_path: Path,
) -> None:
    first = tmp_path / "first.mp4"
    second = tmp_path / "second.mp4"
    unique = tmp_path / "unique.mp4"
    first.write_bytes(b"identical-content")
    second.write_bytes(b"identical-content")
    unique.write_bytes(b"unique-content")
    candidate_first = {
        "candidate_id": "first-id",
        "asset_id": 10,
        "local_path": str(first),
        "kind": "video",
        "source_url": "https://example.com/first",
    }
    candidate_second = {
        "candidate_id": "second-id",
        "asset_id": 20,
        "local_path": str(second),
        "kind": "video",
        "source_url": "https://example.com/second",
    }
    candidate_unique = {
        "candidate_id": "unique-id",
        "asset_id": 30,
        "local_path": str(unique),
        "kind": "video",
        "source_url": "https://example.com/unique",
    }
    selection = studio_runner._BrollCandidateSelection()
    assert (
        selection.choose(
            [candidate_first, candidate_second, candidate_unique],
            expected_kind="video",
        )
        == candidate_first
    )
    assert (
        selection.choose(
            [candidate_second, candidate_unique],
            expected_kind="video",
        )
        == candidate_unique
    )
    assert selection.choose([candidate_second], expected_kind="video") is None
    identical_hash = hashlib.sha256(b"identical-content").hexdigest()
    unique_hash = hashlib.sha256(b"unique-content").hexdigest()
    hash_keys = {
        key
        for key in selection.used_source_keys
        if key.startswith("hash:")
    }
    assert hash_keys == {f"hash:{identical_hash}", f"hash:{unique_hash}"}

    pool_selection = studio_runner._BrollCandidateSelection()
    pool_selection.remember([candidate_first, candidate_second])
    assert len(pool_selection._pool) == 2
    pooled, kind, candidate_id, source_keys = pool_selection._pool[0]
    assert pooled == candidate_first
    assert kind == "video"
    assert candidate_id == "first-id"
    assert isinstance(source_keys, frozenset)
    assert any(key.startswith("hash:") for key in source_keys)
    assert (
        pool_selection.choose_from_pool(expected_kind="video")
        == candidate_first
    )
    assert pool_selection.choose_from_pool(expected_kind="video") is None


def test_broll_selection_pool_deduplicates_and_avoids_repeated_io(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    video = tmp_path / "pool.mp4"
    video.write_bytes(b"pool-content")
    candidate = {
        "candidate_id": "pool-id",
        "asset_id": 77,
        "local_path": str(video),
        "kind": "video",
        "source_url": "https://example.com/pool",
    }
    sha_calls: list[str] = []
    original_sha = studio_runner._sha256_file_cached

    def counting_sha(path: Path | str, cache: dict[str, str]) -> str:
        sha_calls.append(str(path))
        return original_sha(path, cache)

    resolve_calls: list[Path] = []
    original_resolve = Path.resolve

    def counting_resolve(
        self: Path,
        *args: Any,
        **kwargs: Any,
    ) -> Path:
        resolve_calls.append(self)
        return original_resolve(self, *args, **kwargs)

    monkeypatch.setattr(studio_runner, "_sha256_file_cached", counting_sha)
    monkeypatch.setattr(Path, "resolve", counting_resolve)
    selection = studio_runner._BrollCandidateSelection()
    for _ in range(20):
        selection.remember([candidate])
    assert len(selection._pool) == 1
    assert len(sha_calls) == 1
    assert resolve_calls == []

    stored = selection._pool[0]
    assert len(stored) == 4
    pooled, kind, candidate_id, source_keys = stored
    assert pooled == candidate
    assert kind == "video"
    assert candidate_id == "pool-id"
    assert {"id:pool-id", "asset:77", "url:https://example.com/pool"} <= source_keys
    assert any(key.startswith("path:") for key in source_keys)
    assert any(key.startswith("hash:") for key in source_keys)

    assert selection.choose([candidate], expected_kind="video") == candidate
    for _ in range(20):
        assert selection.choose([candidate], expected_kind="video") is None
    assert len(sha_calls) == 1
    assert resolve_calls == []

    identity_id, identity_keys = selection._identity(candidate)
    assert identity_id == "pool-id"
    assert isinstance(identity_keys, set)
    assert identity_keys == set(source_keys)


def test_broll_selection_dedupes_candidate_id_asset_path_url_and_kind(
    tmp_path: Path,
) -> None:
    files = []
    for name in ("a", "b", "c", "d", "e"):
        path = tmp_path / f"{name}.mp4"
        path.write_bytes(f"content-{name}".encode())
        files.append(path)

    id_selection = studio_runner._BrollCandidateSelection()
    id_candidates = [
        {"candidate_id": "same-id", "local_path": str(files[0])},
        {"candidate_id": "same-id", "local_path": str(files[1])},
    ]
    assert id_selection.choose(id_candidates) == id_candidates[0]
    assert id_selection.choose(id_candidates) is None

    asset_selection = studio_runner._BrollCandidateSelection()
    asset_candidates = [
        {"asset_id": 7, "local_path": str(files[0])},
        {"asset_id": 7, "local_path": str(files[1])},
    ]
    assert asset_selection.choose(asset_candidates) == asset_candidates[0]
    assert asset_selection.choose(asset_candidates) is None

    path_selection = studio_runner._BrollCandidateSelection()
    path_candidates = [
        {"candidate_id": "p1", "local_path": str(files[0])},
        {"candidate_id": "p2", "local_path": str(files[0])},
    ]
    assert path_selection.choose(path_candidates) == path_candidates[0]
    assert path_selection.choose(path_candidates) is None

    url_selection = studio_runner._BrollCandidateSelection()
    url_candidates = [
        {
            "candidate_id": "u1",
            "local_path": str(files[2]),
            "source_url": "https://example.com/shared",
        },
        {
            "candidate_id": "u2",
            "local_path": str(files[3]),
            "source_url": "https://example.com/shared",
        },
    ]
    assert url_selection.choose(url_candidates) == url_candidates[0]
    assert url_selection.choose(url_candidates) is None

    kind_selection = studio_runner._BrollCandidateSelection()
    video = {"candidate_id": "v", "local_path": str(files[0]), "kind": "video"}
    image = {"candidate_id": "i", "local_path": str(files[4]), "kind": "image"}
    assert kind_selection.choose([video, image], expected_kind="image") == image
    assert kind_selection.choose([video, image], expected_kind="video") == video
    assert kind_selection.choose([video, image], expected_kind="image") is None

    pool_kind = studio_runner._BrollCandidateSelection()
    auto_candidate = {
        "local_path": str(files[4]),
        "kind": "auto",
    }
    pool_kind.remember([auto_candidate], default_kind="any")
    assert (
        pool_kind.choose_from_pool(expected_kind="image")
        == auto_candidate
    )


def test_parallel_health_and_doctor_preserve_order_and_isolate_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in (
        "PEXELS_API_KEY",
        "PIXABAY_API_KEY",
        "UNSPLASH_ACCESS_KEY",
        "COVERR_API_KEY",
        "FREESOUND_API_KEY",
        "JAMENDO_CLIENT_ID",
    ):
        monkeypatch.delenv(key, raising=False)
    for key in list(studio_runner.os.environ):
        if key.startswith("VF_LLM_"):
            monkeypatch.delenv(key, raising=False)
    vault_project = tmp_path / "packages" / "vf-vault"
    (vault_project / "src" / "vf_vault").mkdir(parents=True)
    (vault_project / "pyproject.toml").write_text(
        "[project]\nname = 'vf-vault'\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(studio_runner, "load_workspace_env", lambda: [])
    monkeypatch.setattr(
        studio_runner,
        "user_env_path",
        lambda: tmp_path / "missing.env",
    )
    monkeypatch.setattr(
        studio_runner,
        "base_media_health",
        lambda: {
            "ok": True,
            "ffmpeg": "/usr/bin/ffmpeg",
            "ffprobe": "/usr/bin/ffprobe",
            "melt_path": "/usr/bin/melt",
            "melt_ok": True,
            "nvenc": {"available": True},
        },
    )
    monkeypatch.setattr(
        studio_runner,
        "_playwright_available",
        lambda: True,
    )

    lock = threading.Lock()
    active = 0
    max_active = 0

    def fake_worker(
        command: list[str],
        *,
        cwd: object = None,
        timeout_sec: float = 600.0,
        env_extra: object = None,
    ) -> dict[str, Any]:
        nonlocal active, max_active
        _ = (cwd, timeout_sec, env_extra)
        with lock:
            active += 1
            max_active = max(max_active, active)
        try:
            time.sleep(0.02)
            if "vf-decup" in command and "health" in command:
                raise WorkerBridgeError("decup_down", stderr_tail="boom")
            if "query-json" in command:
                request_index = command.index("--request-json") + 1
                request_payload = json.loads(
                    Path(command[request_index]).read_text(encoding="utf-8")
                )
                if request_payload.get("media_type") == "sfx":
                    raise WorkerBridgeError("sfx_query_failed")
                return {
                    "ok": True,
                    "results": [{"id": 1}, {"id": 2}],
                }
            if "catalog-enum" in command:
                return {
                    "tags_by_type": {},
                    "labels": [],
                    "audio_ids": {},
                    "updated_at_utc": "2026-01-01T00:00:00Z",
                }
            if "templates" in command:
                return {"templates": [{"slug": "template-1"}]}
            if "health" in command:
                return {
                    "ok": True,
                    "version": "1.0.0",
                    "details": {"ok": True},
                }
            return {"ok": True}
        finally:
            with lock:
                active -= 1

    studio = StudioRunner(
        workspace_root=tmp_path,
        worker_runner=fake_worker,
    )
    health = studio.health(include_workers=True)
    doctor = studio.doctor()
    assert max_active >= 2
    assert list(health["workers"]) == [
        "vf-cut",
        "vf-decup",
        "vf-vault",
        "vf-planner",
        "vf-mograph",
        "vf-broll",
        "vf-audio",
        "vf-captions",
        "vf-shorts",
    ]
    decup_health = health["workers"]["vf-decup"]
    assert decup_health["ok"] is False
    assert decup_health["error_code"] == "decup_down"
    assert all(
        payload["ok"] is True
        for name, payload in health["workers"].items()
        if name != "vf-decup"
    )
    assert health["ok"] is False

    assert list(doctor["decup_engines"]) == ["vf_cut", "vf_decup"]
    assert doctor["decup_engines"]["vf_cut"]["ok"] is True
    failed_engine = doctor["decup_engines"]["vf_decup"]
    assert failed_engine["ok"] is False
    assert failed_engine["details"]["error_code"] == "decup_down"
    counts = doctor["vault"]["approved_counts"]
    assert list(counts) == ["video", "image", "sfx", "music", "templates"]
    assert counts == {
        "video": 2,
        "image": 2,
        "sfx": 0,
        "music": 2,
        "templates": 1,
    }
    assert doctor["warnings"] == [
        "decup_engine_failed:vf_decup",
        "vault_count_failed:sfx",
    ]
    assert list(doctor["fix_hints"]) == [
        "decup_engine_failed:vf_decup",
        "vault_count_failed:sfx",
    ]
    assert doctor["fix_hints"]["decup_engine_failed:vf_decup"] == (
        studio_runner._DECUP_ENGINE_FIX_HINT
    )
    assert doctor["fix_hints"]["vault_count_failed:sfx"] == (
        studio_runner._VAULT_FIX_HINT
    )
    assert doctor["ok"] is False

    assert studio.health(include_workers=True) == health
    assert studio.doctor() == doctor
