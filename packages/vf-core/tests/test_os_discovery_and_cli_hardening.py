from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from vf_core import browser as browser_module
from vf_core import fonts as fonts_module
from vf_core import melt as melt_module
from vf_core.cli import main as cli_main
from vf_core.melt import render_kdenlive_mp4
from vf_core.progress import compute_task_timeout


def test_windows_discovery_ignores_empty_localappdata_cwd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "platform", "win32")
    for env_name in ("LOCALAPPDATA", "WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        monkeypatch.setenv(env_name, "")
    monkeypatch.delenv("VF_MELT_PATH", raising=False)

    font_file = tmp_path / "Microsoft" / "Windows" / "Fonts" / "trap.ttf"
    font_file.parent.mkdir(parents=True)
    font_file.write_bytes(b"font")
    edge = tmp_path / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.write_bytes(b"edge")
    melt = tmp_path / "Programs" / "kdenlive" / "bin" / "melt.exe"
    melt.parent.mkdir(parents=True)
    melt.write_bytes(b"melt")

    monkeypatch.setattr(browser_module.shutil, "which", lambda _name: None)
    monkeypatch.setattr(melt_module.shutil, "which", lambda _name: None)
    assert fonts_module._font_dirs() == []
    assert browser_module.find_windows_browser() is None
    assert melt_module.find_melt() is None
    assert font_file.is_file()
    assert edge.is_file()
    assert melt.is_file()

    local = tmp_path / "LocalAppData"
    local_edge = local / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    local_edge.parent.mkdir(parents=True)
    local_edge.write_bytes(b"edge")
    local_melt = local / "Programs" / "kdenlive" / "bin" / "melt.exe"
    local_melt.parent.mkdir(parents=True)
    local_melt.write_bytes(b"melt")
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    assert local / "Microsoft" / "Windows" / "Fonts" in fonts_module._font_dirs()
    assert browser_module.find_windows_browser() == local_edge
    assert melt_module.find_melt() == local_melt


@pytest.mark.parametrize(
    "timeout",
    [0.0, -1.0, float("nan"), float("inf"), float("-inf")],
)
def test_render_kdenlive_rejects_invalid_timeout(
    timeout: float,
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="invalid_melt_timeout"):
        render_kdenlive_mp4(
            tmp_path / "missing.kdenlive",
            tmp_path / "out.mp4",
            timeout=timeout,
        )


def test_compute_task_timeout_rejects_nonfinite_and_invalid_bounds() -> None:
    invalid_calls = [
        ((float("nan"),), {}),
        ((float("inf"),), {}),
        ((10.0,), {"base_sec": -1.0}),
        ((10.0,), {"base_sec": float("inf")}),
        ((10.0,), {"per_unit_sec": -0.1}),
        ((10.0,), {"per_unit_sec": float("nan")}),
        ((10.0,), {"max_sec": 0.0}),
        ((10.0,), {"max_sec": -5.0}),
        ((10.0,), {"max_sec": float("nan")}),
        ((10.0,), {"max_sec": float("inf")}),
    ]
    for args, kwargs in invalid_calls:
        with pytest.raises(ValueError, match="invalid_timeout_params"):
            compute_task_timeout(*args, **kwargs)
    assert compute_task_timeout(0) == 30.0
    assert compute_task_timeout(100) == 130.0
    assert compute_task_timeout(9999) == 300.0
    assert compute_task_timeout(-5) == 30.0


@pytest.mark.parametrize(
    "argv",
    [
        ["cache-prune", "--max-age-days", "-1"],
        ["cache-prune", "--max-total-gb", "nan"],
        ["qa-sheet", "project.kdenlive", "--max-frames", "0"],
        ["qa-sheet", "project.kdenlive", "--timeout", "-0.1"],
        ["qa-sheet", "project.kdenlive", "--timeout", "inf"],
        ["extract-thumbnails", "source.mp4", "out", "--count", "0"],
        ["locate-phrase", "source.mp4", "query", "--max-matches", "0"],
        ["locate-phrase", "source.mp4", "query", "--near-sec", "nan"],
        ["locate-phrase", "source.mp4", "query", "--near-sec", "-1"],
    ],
)
def test_cli_rejects_invalid_numeric_flags(
    argv: list[str],
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert cli_main(argv) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["error_code"] == "validation_error"
    assert payload["error"]
