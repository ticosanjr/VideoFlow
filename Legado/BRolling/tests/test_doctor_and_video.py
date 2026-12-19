"""Testes da Fase 1 v0.2: Settings novas, doctor, cookies e descoberta."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import ValidationError

import broll_factory.doctor as doctor_module
from broll_factory.config import Settings
from broll_factory.doctor import CheckResult, run_doctor
from broll_factory.extractors.video import (
    VideoExtractionError,
    download_video_section,
    search_youtube_urls,
)

# -- Settings ----------------------------------------------------------------


def test_settings_new_defaults(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    assert settings.ytdlp_cookies_file is None
    assert settings.ytdlp_cookies_from_browser is None
    assert settings.ytdlp_js_runtime is None
    assert settings.default_alpha_format == "mov"
    assert settings.min_search_score == pytest.approx(0.22)
    assert Settings(min_search_score=0.0).min_search_score == 0.0
    assert Settings(min_search_score=1.0).min_search_score == 1.0


def test_settings_cookies_mutually_exclusive() -> None:
    with pytest.raises(ValidationError):
        Settings(
            ytdlp_cookies_file=Path("cookies.txt"),
            ytdlp_cookies_from_browser="firefox",
        )


@pytest.mark.parametrize("score", [-0.1, 1.5])
def test_settings_min_search_score_range(score: float) -> None:
    with pytest.raises(ValidationError):
        Settings(min_search_score=score)


def test_settings_empty_cookies_file_is_none() -> None:
    assert Settings(ytdlp_cookies_file="").ytdlp_cookies_file is None  # type: ignore[arg-type]
    assert Settings(ytdlp_cookies_from_browser="  ").ytdlp_cookies_from_browser is None
    assert Settings(ytdlp_js_runtime="").ytdlp_js_runtime is None


# -- doctor ------------------------------------------------------------------


def _check_by_name(report_checks: list[CheckResult], name: str) -> CheckResult:
    for check in report_checks:
        if check.name == name:
            return check
    raise AssertionError(f"check não encontrado: {name}")


def test_run_doctor_structure_and_sqlite_warn(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    report = run_doctor(settings)
    names = [check.name for check in report.checks]
    assert names == [
        "python_version",
        "ffmpeg_and_ffprobe",
        "h264_nvenc",
        "alpha_encoders",
        "playwright_chromium",
        "yt_dlp",
        "torch_cuda",
        "sqlite_db",
        "network_security",
    ]
    assert all(check.status in ("ok", "warn", "fail") for check in report.checks)
    sqlite_check = _check_by_name(report.checks, "sqlite_db")
    assert sqlite_check.status == "warn"
    assert report.ok is all(check.status != "fail" for check in report.checks)


def test_run_doctor_cookies_missing_fails(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        ytdlp_cookies_file=tmp_path / "missing-cookies.txt",
    )
    check = doctor_module._check_yt_dlp(settings)
    assert check.status == "fail"
    assert "cookies" in check.detail.lower()

    report = run_doctor(settings)
    assert report.ok is False


def test_doctor_nvenc_explicit_unavailable_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from broll_factory.media.ffmpeg import EncoderUnavailableError

    def fake_resolve(_preference: str) -> str:
        raise EncoderUnavailableError("sem NVENC")

    monkeypatch.setattr(doctor_module, "resolve_h264_encoder", fake_resolve)
    settings = Settings(data_dir=tmp_path / "data", video_encoder="h264_nvenc")
    check = doctor_module._check_h264_nvenc(settings)
    assert check.status == "fail"


def test_doctor_nvenc_warn_when_only_libx264(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        doctor_module, "resolve_h264_encoder", lambda _pref: "libx264"
    )
    settings = Settings(data_dir=tmp_path / "data")
    check = doctor_module._check_h264_nvenc(settings)
    assert check.status == "warn"


def test_doctor_torch_missing_is_warn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "torch", None)
    settings = Settings(data_dir=tmp_path / "data")
    check = doctor_module._check_torch_cuda(settings)
    assert check.status == "warn"
    assert "[ai]" in check.fix_hint


def test_doctor_torch_cpu_only_with_gpu_is_warn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_torch = ModuleType("torch")

    class _FakeCuda:
        @staticmethod
        def is_available() -> bool:
            return False

    fake_torch.cuda = _FakeCuda()  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "torch", fake_torch)

    real_which = shutil.which

    def fake_which(name: str) -> str | None:
        if name == "nvidia-smi":
            return "/usr/bin/nvidia-smi"
        return real_which(name)

    monkeypatch.setattr(shutil, "which", fake_which)

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        _ = kwargs
        if cmd and str(cmd[0]).endswith("nvidia-smi"):
            return subprocess.CompletedProcess(
                args=cmd, returncode=0, stdout="GPU NVIDIA", stderr=""
            )
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout="", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    settings = Settings(data_dir=tmp_path / "data")
    check = doctor_module._check_torch_cuda(settings)
    assert check.status == "warn"
    assert "CUDA" in check.fix_hint


def test_doctor_sqlite_ok_when_initialized(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    assert settings.db_path is not None
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    import sqlite3

    conn = sqlite3.connect(str(settings.db_path))
    try:
        conn.execute("CREATE TABLE t (id INTEGER)")
        conn.commit()
    finally:
        conn.close()
    check = doctor_module._check_sqlite_db(settings)
    assert check.status == "ok"


# -- download_video_section com cookies ---------------------------------------


def test_download_video_section_cookies_args(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# cookies", encoding="utf-8")
    expected = tmp_path / "out.mp4"

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        expected.write_bytes(b"video")
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=f"{expected}\n", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    result = download_video_section(
        "https://youtube.com/watch?v=x",
        tmp_path / "dl",
        cookies_file=cookies,
        js_runtime="deno",
    )
    assert result == expected
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    assert "--cookies" in cmd and str(cookies) in cmd
    assert "--js-runtimes" in cmd and "deno" in cmd


def test_download_video_section_cookies_from_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    expected = tmp_path / "o.mp4"

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        expected.write_bytes(b"video")
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=f"{expected}\n", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    download_video_section(
        "https://youtube.com/watch?v=x",
        tmp_path / "dl",
        cookies_from_browser="firefox",
    )
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    assert "--cookies-from-browser" in cmd and "firefox" in cmd


def test_download_video_section_missing_cookies_file_not_called(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = {"value": False}

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        called["value"] = True
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="x", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(FileNotFoundError):
        download_video_section(
            "https://youtube.com/watch?v=x",
            tmp_path / "dl",
            cookies_file=tmp_path / "absent.txt",
        )
    assert called["value"] is False


def test_download_video_section_both_cookies_methods_rejected(tmp_path: Path) -> None:
    cookies = tmp_path / "cookies.txt"
    cookies.write_text("# c", encoding="utf-8")
    with pytest.raises(ValueError):
        download_video_section(
            "https://youtube.com/watch?v=x",
            tmp_path / "dl",
            cookies_file=cookies,
            cookies_from_browser="firefox",
        )


# -- search_youtube_urls ------------------------------------------------------


def _entry(**overrides: object) -> str:
    base: dict[str, object] = {
        "id": "abc123",
        "title": "Video",
        "duration": 300,
        "channel": "Canal",
    }
    base.update(overrides)
    return json.dumps(base)


def test_search_youtube_urls_parsing_and_duration_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}
    stdout = "\n".join(
        [
            _entry(id="short", duration=60),
            _entry(id="keep1", duration=300, title="Keep 1"),
            _entry(id="nodur", duration=None, title="Sem duração"),
            _entry(id="toolong", duration=8000),
        ]
    )

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["cmd"] = cmd
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=stdout, stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    results = search_youtube_urls(
        "broll cinematic", max_results=5, cookies_file=None, js_runtime="node"
    )
    cmd = captured["cmd"]
    assert isinstance(cmd, list)
    assert "--flat-playlist" in cmd and "--dump-json" in cmd
    assert cmd[-1] == "ytsearch5:broll cinematic"
    assert "--js-runtimes" in cmd and "node" in cmd
    urls = [video.url for video in results]
    assert urls == [
        "https://www.youtube.com/watch?v=keep1",
        "https://www.youtube.com/watch?v=nodur",
    ]
    assert results[0].duration_sec == 300.0
    assert results[0].channel == "Canal"
    _ = tmp_path


@pytest.mark.parametrize(
    ("query", "max_results"),
    [("", 5), ("   ", 5), ("x", 0), ("x", 26), ("x", 50)],
)
def test_search_youtube_urls_validation(
    query: str, max_results: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = {"value": False}

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        called["value"] = True
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ValueError):
        search_youtube_urls(query, max_results=max_results)
    assert called["value"] is False


def test_search_youtube_urls_malformed_line_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout="{not-json\n", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(VideoExtractionError):
        search_youtube_urls("query")
