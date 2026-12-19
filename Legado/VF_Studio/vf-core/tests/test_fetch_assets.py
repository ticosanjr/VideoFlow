"""Opt-in asset fetcher: approved folders + matte weights."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SPEC = importlib.util.spec_from_file_location(
    "vf_studio_fetch_assets", _REPO_ROOT / "tools" / "fetch_assets.py"
)
assert _SPEC is not None and _SPEC.loader is not None
fetch_assets = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fetch_assets)


def test_init_approved_and_status(tmp_path: Path) -> None:
    root = tmp_path / "approved"
    payload = fetch_assets.init_approved(root)
    assert payload["ok"] is True
    for kind in ("sfx", "music", "broll"):
        assert (root / kind / "LEIA-ME.txt").is_file()
    (root / "sfx" / "whoosh.wav").write_bytes(b"x" * 10)
    status = fetch_assets.assets_status(root)
    assert status["approved_counts"]["sfx"] == 1
    assert status["approved_counts"]["broll"] == 0


def test_fetch_matte_downloads_atomically(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "u2net"
    monkeypatch.setenv("U2NET_HOME", str(home))

    def fake_get(url: str, dest: Path) -> None:
        assert url == fetch_assets.MATTE_URL
        dest.write_bytes(b"m" * 2_000_000)

    payload = fetch_assets.fetch_matte(http_get_fn=fake_get)
    assert payload["ok"] is True
    assert payload["status"] == "downloaded"
    cached = home / fetch_assets.MATTE_FILENAME
    assert cached.is_file()
    assert cached.stat().st_size == 2_000_000
    assert not list(home.glob(".*.tmp"))
    again = fetch_assets.fetch_matte(http_get_fn=fake_get)
    assert again["status"] == "already_cached"


def test_fetch_matte_rejects_tiny_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    home = tmp_path / "u2net_small"
    monkeypatch.setenv("U2NET_HOME", str(home))

    def fake_get(_url: str, dest: Path) -> None:
        dest.write_bytes(b"tiny")

    payload = fetch_assets.fetch_matte(http_get_fn=fake_get)
    assert payload["ok"] is False
    assert payload["error_code"] == "matte_download_invalid"
    assert not (home / fetch_assets.MATTE_FILENAME).is_file()


def test_status_never_downloads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("U2NET_HOME", str(tmp_path / "u2net"))
    status = fetch_assets.assets_status(tmp_path / "approved")
    assert status["matte"]["cached"] is False
    assert not (tmp_path / "u2net").exists()


def test_main_default_creates_folders_and_opens_once(
    tmp_path: Path,
) -> None:
    root = tmp_path / "approved"
    calls: list[Path] = []
    rc = fetch_assets.main(
        ["--approved-root", str(root)],
        open_dir_fn=lambda path: calls.append(path),
    )
    assert rc == 0
    for kind in ("sfx", "music", "broll"):
        assert (root / kind).is_dir()
    assert calls == [root]


def test_main_no_open_and_status_never_open(
    tmp_path: Path,
) -> None:
    root = tmp_path / "approved"
    calls: list[Path] = []
    open_fn = lambda path: calls.append(path)  # noqa: E731
    assert (
        fetch_assets.main(
            ["--approved-root", str(root), "--no-open"],
            open_dir_fn=open_fn,
        )
        == 0
    )
    assert calls == []
    assert (
        fetch_assets.main(
            ["--approved-root", str(root), "--status"],
            open_dir_fn=open_fn,
        )
        == 0
    )
    assert calls == []
    assert (
        fetch_assets.main(
            ["--approved-root", str(root), "--open-folder"],
            open_dir_fn=open_fn,
        )
        == 0
    )
    assert calls == [root]
