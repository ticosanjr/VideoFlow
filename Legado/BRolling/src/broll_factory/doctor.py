"""Diagnóstico de ambiente (Windows/GPU/FFmpeg/Playwright/yt-dlp/SQLite)."""

from __future__ import annotations

import importlib.util
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, model_validator

from broll_factory.config import Settings
from broll_factory.media.ffmpeg import (
    EncoderUnavailableError,
    FfmpegNotFoundError,
    MediaProcessingError,
    list_ffmpeg_encoders,
    resolve_h264_encoder,
)

CheckStatus = Literal["ok", "warn", "fail"]
_TIMEOUT_SEC = 10


class CheckResult(BaseModel):
    """Resultado de uma verificação do ``doctor``."""

    name: str
    status: CheckStatus
    detail: str
    fix_hint: str = ""


class DoctorReport(BaseModel):
    """Relatório completo: ``ok`` somente se nenhum check for ``fail``."""

    ok: bool | None = None
    checks: list[CheckResult]

    @model_validator(mode="after")
    def _derive_ok(self) -> DoctorReport:
        if self.ok is None:
            self.ok = all(check.status != "fail" for check in self.checks)
        return self


def _run_capture(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=_TIMEOUT_SEC,
    )


def _check_python_version(settings: Settings) -> CheckResult:
    _ = settings
    version = sys.version_info
    detail = f"Python {version.major}.{version.minor}.{version.micro}"
    if version >= (3, 11):
        return CheckResult(name="python_version", status="ok", detail=detail)
    return CheckResult(
        name="python_version",
        status="fail",
        detail=detail,
        fix_hint="instale Python 3.11 ou superior",
    )


def _check_ffmpeg_and_ffprobe(settings: Settings) -> CheckResult:
    _ = settings
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    missing = [
        name
        for name, found in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe))
        if found is None
    ]
    if missing:
        return CheckResult(
            name="ffmpeg_and_ffprobe",
            status="fail",
            detail=f"ausente(s) no PATH: {', '.join(missing)}",
            fix_hint="instale o FFmpeg e garanta ffmpeg/ffprobe no PATH",
        )
    return CheckResult(
        name="ffmpeg_and_ffprobe",
        status="ok",
        detail=f"ffmpeg={ffmpeg}; ffprobe={ffprobe}",
    )


def _check_h264_nvenc(settings: Settings) -> CheckResult:
    try:
        if settings.video_encoder == "h264_nvenc":
            resolved = resolve_h264_encoder("h264_nvenc")
            return CheckResult(
                name="h264_nvenc",
                status="ok",
                detail=f"encoder ativo: {resolved} (encode real de 1 frame OK)",
            )
        resolved_auto = resolve_h264_encoder("auto")
    except EncoderUnavailableError as exc:
        return CheckResult(
            name="h264_nvenc",
            status="fail",
            detail=str(exc),
            fix_hint="atualize o driver NVIDIA ou use video_encoder=auto/libx264",
        )
    except FfmpegNotFoundError as exc:
        return CheckResult(
            name="h264_nvenc", status="fail", detail=str(exc), fix_hint=str(exc)
        )
    except Exception as exc:
        return CheckResult(
            name="h264_nvenc",
            status="warn",
            detail=f"não foi possível testar NVENC: {exc}",
        )
    if resolved_auto == "h264_nvenc":
        return CheckResult(
            name="h264_nvenc",
            status="ok",
            detail="encoder ativo: h264_nvenc (encode real de 1 frame OK)",
        )
    return CheckResult(
        name="h264_nvenc",
        status="warn",
        detail="NVENC indisponível; fallback libx264 (CPU) ativo",
        fix_hint="para GPU: driver NVIDIA atual + FFmpeg com suporte NVENC",
    )


def _check_alpha_encoders(settings: Settings) -> CheckResult:
    _ = settings
    try:
        listed = list_ffmpeg_encoders()
    except (FfmpegNotFoundError, MediaProcessingError) as exc:
        return CheckResult(
            name="alpha_encoders",
            status="fail",
            detail=f"falha ao listar encoders: {exc}",
            fix_hint="instale o FFmpeg completo (com libvpx e ProRes)",
        )
    required = ("prores_ks", "libvpx-vp9")
    missing = [name for name in required if name not in listed]
    if missing:
        return CheckResult(
            name="alpha_encoders",
            status="fail",
            detail=f"encoders alpha ausentes: {', '.join(missing)}",
            fix_hint="use um build completo do FFmpeg (libvpx + ProRes)",
        )
    return CheckResult(
        name="alpha_encoders",
        status="ok",
        detail="prores_ks e libvpx-vp9 disponíveis",
    )


def _playwright_browsers_root() -> Path:
    env_root = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env_root:
        return Path(env_root).expanduser()
    if sys.platform.startswith("win"):
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "ms-playwright"
        return Path.home() / "AppData" / "Local" / "ms-playwright"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "ms-playwright"
    return Path.home() / ".cache" / "ms-playwright"


def _find_chromium_executable() -> Path | None:
    root = _playwright_browsers_root()
    if sys.platform.startswith("win"):
        relatives = ("chrome-win/chrome.exe", "chrome-win64/chrome.exe")
    elif sys.platform == "darwin":
        relatives = (
            "chrome-mac/Google Chrome for Testing.app/Contents/MacOS/"
            "Google Chrome for Testing",
        )
    else:
        relatives = ("chrome-linux/chrome", "chrome-linux/headless_shell")
    candidates: list[Path] = []
    for pattern in ("chromium-*", "chromium_headless_shell-*"):
        for install_dir in sorted(root.glob(pattern), reverse=True):
            for relative in relatives:
                candidate = install_dir / relative
                if candidate.exists():
                    candidates.append(candidate)
    return candidates[0] if candidates else None


def _check_playwright_chromium(settings: Settings) -> CheckResult:
    _ = settings
    if importlib.util.find_spec("playwright") is None:
        return CheckResult(
            name="playwright_chromium",
            status="fail",
            detail="pacote Playwright não instalado",
            fix_hint="pip install playwright && playwright install chromium",
        )
    executable = _find_chromium_executable()
    if executable is not None:
        return CheckResult(
            name="playwright_chromium", status="ok", detail=str(executable)
        )
    return CheckResult(
        name="playwright_chromium",
        status="fail",
        detail=f"executável Chromium ausente em {_playwright_browsers_root()}",
        fix_hint="execute: playwright install chromium",
    )


def _check_yt_dlp(settings: Settings) -> CheckResult:
    try:
        result = _run_capture([sys.executable, "-m", "yt_dlp", "--version"])
    except (OSError, subprocess.TimeoutExpired) as exc:
        return CheckResult(
            name="yt_dlp",
            status="fail",
            detail=f"falha ao executar yt-dlp: {exc}",
            fix_hint="pip install yt-dlp",
        )
    if result.returncode != 0:
        return CheckResult(
            name="yt_dlp",
            status="fail",
            detail=(
                f"yt-dlp --version exit {result.returncode}: "
                f"{result.stderr.strip()}"
            ),
            fix_hint="pip install yt-dlp",
        )
    version = result.stdout.strip() or result.stderr.strip()
    cookies_file = settings.ytdlp_cookies_file
    if cookies_file is not None:
        cookies_path = Path(cookies_file)
        if not cookies_path.exists():
            return CheckResult(
                name="yt_dlp",
                status="fail",
                detail=f"yt-dlp {version}; cookies ausente: {cookies_path}",
                fix_hint="exporte os cookies do navegador ou corrija YTDLP_COOKIES_FILE",
            )
        if not cookies_path.is_file():
            return CheckResult(
                name="yt_dlp",
                status="fail",
                detail=f"yt-dlp {version}; cookies não é arquivo: {cookies_path}",
                fix_hint="apointe YTDLP_COOKIES_FILE para um arquivo de cookies válido",
            )
        return CheckResult(
            name="yt_dlp",
            status="ok",
            detail=f"yt-dlp {version}; cookies: {cookies_path}",
        )
    return CheckResult(name="yt_dlp", status="ok", detail=f"yt-dlp {version}")


def _check_torch_cuda(settings: Settings) -> CheckResult:
    _ = settings
    try:
        import torch
    except ImportError:
        return CheckResult(
            name="torch_cuda",
            status="warn",
            detail="torch não instalado (embeddings SigLIP indisponíveis)",
            fix_hint="instale o extra: pip install \"broll-factory[ai]\"",
        )
    try:
        cuda_available = bool(torch.cuda.is_available())
    except Exception as exc:
        return CheckResult(
            name="torch_cuda",
            status="warn",
            detail=f"falha ao consultar CUDA do torch: {exc}",
        )
    if cuda_available:
        device_name = ""
        try:
            device_name = str(torch.cuda.get_device_name(0))
        except Exception:
            device_name = ""
        return CheckResult(
            name="torch_cuda",
            status="ok",
            detail=f"CUDA disponível ({device_name or 'GPU'})",
        )
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi is not None:
        try:
            smi = _run_capture([nvidia_smi])
            smi_ok = smi.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            smi_ok = False
        if smi_ok:
            return CheckResult(
                name="torch_cuda",
                status="warn",
                detail="torch CPU-only, mas GPU NVIDIA detectada via nvidia-smi",
                fix_hint=(
                    "instale o wheel PyTorch com CUDA (ex.: pip install torch "
                    "--index-url https://download.pytorch.org/whl/cu124)"
                ),
            )
    return CheckResult(
        name="torch_cuda",
        status="warn",
        detail="torch instalado sem CUDA (fallback CPU nos embeddings)",
        fix_hint="para GPU: instale o wheel PyTorch com CUDA",
    )


def _check_sqlite_db(settings: Settings) -> CheckResult:
    db_path = settings.db_path
    if db_path is None:
        return CheckResult(
            name="sqlite_db",
            status="warn",
            detail="db_path não configurado",
            fix_hint="rode: broll-factory init",
        )
    path = Path(db_path)
    if not path.exists():
        return CheckResult(
            name="sqlite_db",
            status="warn",
            detail=f"banco ainda não existe: {path}",
            fix_hint="rode: broll-factory init",
        )
    try:
        with closing(sqlite3.connect(str(path))) as conn:
            row = conn.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.Error as exc:
        return CheckResult(
            name="sqlite_db",
            status="fail",
            detail=f"falha ao abrir/verificar SQLite: {exc}",
            fix_hint="restaure um backup ou rode: broll-factory init",
        )
    value = str(row[0]) if row is not None and len(row) > 0 else ""
    if value == "ok":
        return CheckResult(name="sqlite_db", status="ok", detail=str(path))
    return CheckResult(
        name="sqlite_db",
        status="fail",
        detail=f"integrity_check retornou: {value or '<vazio>'}",
        fix_hint="restaure um backup do banco",
    )


def _check_network_security(settings: Settings) -> CheckResult:
    token_state = "configurado" if settings.api_token else "não configurado"
    if settings.api_host.strip() == "0.0.0.0" and not settings.api_token:
        return CheckResult(
            name="network_security",
            status="warn",
            detail=(
                "API exposta em todas as interfaces (0.0.0.0) sem token "
                f"(api_token {token_state})"
            ),
            fix_hint="defina API_TOKEN no .env para uso em LAN/Docker",
        )
    return CheckResult(
        name="network_security",
        status="ok",
        detail=f"host={settings.api_host}; api_token {token_state}",
    )


_CHECKS: tuple[tuple[str, Callable[[Settings], CheckResult]], ...] = (
    ("python_version", _check_python_version),
    ("ffmpeg_and_ffprobe", _check_ffmpeg_and_ffprobe),
    ("h264_nvenc", _check_h264_nvenc),
    ("alpha_encoders", _check_alpha_encoders),
    ("playwright_chromium", _check_playwright_chromium),
    ("yt_dlp", _check_yt_dlp),
    ("torch_cuda", _check_torch_cuda),
    ("sqlite_db", _check_sqlite_db),
    ("network_security", _check_network_security),
)


def run_doctor(settings: Settings) -> DoctorReport:
    """Executa todos os checks isoladamente, sem abortar em falha parcial."""
    checks: list[CheckResult] = []
    for expected_name, check_fn in _CHECKS:
        try:
            checks.append(check_fn(settings))
        except Exception as exc:
            checks.append(
                CheckResult(
                    name=expected_name,
                    status="fail",
                    detail=f"erro inesperado no check: {exc}",
                )
            )
    return DoctorReport(checks=checks)


__all__ = [
    "CheckResult",
    "CheckStatus",
    "DoctorReport",
    "run_doctor",
]
