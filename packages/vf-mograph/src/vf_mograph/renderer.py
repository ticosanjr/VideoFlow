"""Frame-by-frame alpha WebM rendering via the local system browser."""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image
from pydantic import ValidationError
from vf_core.browser import find_windows_browser
from vf_core.contracts import (
    AspectPreset,
    AssetTimingMeta,
    read_json_model,
    safe_area_for,
    write_json_atomic,
)
from vf_core.ffmpeg import (
    CoreMediaError,
    MediaProbe,
    find_ffmpeg,
    kill_process_tree,
    probe_media,
    probe_webm_has_alpha,
)
from vf_core.kdenlive import KdenliveCornersSpec
from vf_core.progress import TaskProgress, compute_task_timeout

from .models import (
    MotionGraphicSpec,
    MotionRenderError,
    MotionRenderManifest,
)


def aspect_preset_for_dimensions(width: int, height: int) -> AspectPreset:
    """Infer the canonical aspect preset from pixel dimensions."""
    if int(height) > int(width):
        return "portrait_9_16"
    if int(width) == int(height):
        return "square_1_1"
    return "landscape_16_9"


def _sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _valid_manifest_sidecar(path: Path) -> bool:
    try:
        manifest = read_json_model(path, MotionRenderManifest)
    except (OSError, ValueError, ValidationError):
        return False
    return manifest.timing is not None


def ensure_motion_asset_manifest(
    webm_path: Path | str,
    spec: MotionGraphicSpec | None = None,
    *,
    timing: AssetTimingMeta | dict[str, Any] | None = None,
    template_name: str = "",
    has_alpha: bool | None = None,
    duration_sec: float | None = None,
    width: int | None = None,
    height: int | None = None,
    aspect_preset: AspectPreset | None = None,
) -> Path:
    """Ensure a valid atomic ``<webm>.manifest.json`` exists for one asset."""
    webm = Path(webm_path).expanduser()
    if not webm.is_file():
        raise FileNotFoundError(f"motion asset not found: {webm}")
    sidecar = Path(f"{webm}.manifest.json")
    if sidecar.is_file() and _valid_manifest_sidecar(sidecar):
        return sidecar
    timing_model: AssetTimingMeta | None = None
    if isinstance(timing, AssetTimingMeta):
        timing_model = timing
    elif isinstance(timing, dict):
        try:
            timing_model = AssetTimingMeta.model_validate(timing)
        except ValidationError:
            timing_model = None
    resolved_aspect = aspect_preset
    content_hash = ""
    if timing_model is not None:
        resolved_aspect = resolved_aspect or timing_model.aspect
        content_hash = timing_model.content_hash
    if spec is not None:
        resolved_aspect = resolved_aspect or spec.aspect_preset
    duration_value = duration_sec
    width_value = width
    height_value = height
    if duration_value is None or width_value is None or height_value is None:
        if spec is not None and duration_value is None:
            duration_value = float(spec.duration_sec)
        if spec is not None and (width_value is None or height_value is None):
            width_value = int(spec.width) if width_value is None else width_value
            height_value = int(spec.height) if height_value is None else height_value
    if duration_value is None or width_value is None or height_value is None:
        probe = probe_media(webm)
        if duration_value is None:
            duration_value = float(probe.duration_sec or 0.0)
        if width_value is None:
            width_value = int(probe.width or 0)
        if height_value is None:
            height_value = int(probe.height or 0)
    resolved_aspect = resolved_aspect or aspect_preset_for_dimensions(
        int(width_value or 0),
        int(height_value or 0),
    )
    if timing_model is not None:
        resolved_timing = timing_model.model_copy(
            update={
                "aspect": resolved_aspect,
                "content_hash": timing_model.content_hash or content_hash,
                "has_alpha": bool(
                    timing_model.has_alpha
                    if has_alpha is None
                    else has_alpha
                ),
            }
        )
    else:
        if has_alpha is None:
            has_alpha = bool(probe_webm_has_alpha(webm))
        if not content_hash:
            content_hash = _sha256_path(webm)
        peak_frame_ms = 0
        if spec is not None:
            peak_frame_ms = int(spec.peak_frame_ms)
        if peak_frame_ms <= 0:
            peak_frame_ms = int(
                round(float(duration_value or 0.0) * 0.16 * 1000.0)
            )
        resolved_timing = AssetTimingMeta(
            duration_ms=int(round(float(duration_value or 0.0) * 1000.0)),
            peak_frame_ms=max(0, peak_frame_ms),
            aspect=resolved_aspect,
            has_alpha=bool(has_alpha),
            content_hash=content_hash,
        )
    template = template_name or (
        str(spec.template) if spec is not None and spec.template else ""
    )
    manifest = MotionRenderManifest(
        path=str(webm.resolve()),
        template=template,
        aspect_preset=resolved_aspect,
        safe_area=safe_area_for(resolved_aspect),
        alpha_format="webm",
        has_alpha=bool(resolved_timing.has_alpha),
        cache_hit=False,
        cache_key="",
        timing=resolved_timing,
    )
    write_json_atomic(sidecar, manifest)
    return sidecar


def safe_area_css(
    width: int,
    height: int,
    aspect_preset: AspectPreset | None = None,
) -> str:
    """Build the CSS variables block for the safe area of a render."""
    aspect = aspect_preset or aspect_preset_for_dimensions(width, height)
    area = safe_area_for(aspect)
    return (
        ":root{"
        f"--safe-top:{area.top_px}px;"
        f"--safe-bottom:{area.bottom_px}px;"
        f"--safe-left:{area.left_px}px;"
        f"--safe-right:{area.right_px}px;"
        f"--vf-bottom-safe:{max(72, area.bottom_px)}px;"
        "}"
    )


def inject_safe_area_html(
    html_content: str,
    width: int,
    height: int,
    aspect_preset: AspectPreset | None = None,
) -> str:
    """Inject safe-area CSS variables into a standalone HTML document."""
    style = f"<style>{safe_area_css(width, height, aspect_preset)}</style>"
    lowered = html_content.lower()
    head_index = lowered.find("</head>")
    if head_index >= 0:
        return html_content[:head_index] + style + html_content[head_index:]
    return style + html_content


def _png_frame_has_visible_pixels(frame: bytes) -> bool:
    """True when a rendered PNG frame has at least one alpha > 0 pixel."""
    try:
        with Image.open(io.BytesIO(frame)) as image:
            if image.width <= 0 or image.height <= 0:
                return False
            if "A" in image.getbands():
                _min_alpha, max_alpha = image.getchannel("A").getextrema()
                return int(max_alpha) > 0
            if image.mode == "P" and "transparency" in image.info:
                rgba = image.convert("RGBA")
                _min_alpha, max_alpha = rgba.getchannel("A").getextrema()
                return int(max_alpha) > 0
            return True
    except OSError:
        return False


def _require_vp9_encoder(ffmpeg: str) -> None:
    completed = subprocess.run(
        [ffmpeg, "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=30,
    )
    combined = f"{completed.stdout}\n{completed.stderr}"
    if completed.returncode != 0 or "libvpx-vp9" not in combined:
        raise MotionRenderError(
            "vp9_encoder_missing",
            "libvpx-vp9 encoder is not available in this FFmpeg build",
        )


def perspective_preset_corners(
    preset: str,
    *,
    feather: float = 0.1,
) -> KdenliveCornersSpec:
    """Return fixed 2.5D corner presets (tilt_left / tilt_right)."""
    if preset == "tilt_left":
        return KdenliveCornersSpec(
            tl_x=0.12,
            tl_y=0.22,
            tr_x=0.88,
            tr_y=0.05,
            br_x=0.88,
            br_y=0.95,
            bl_x=0.12,
            bl_y=0.78,
            feather=feather,
        )
    if preset == "tilt_right":
        return KdenliveCornersSpec(
            tl_x=0.12,
            tl_y=0.05,
            tr_x=0.88,
            tr_y=0.22,
            br_x=0.88,
            br_y=0.78,
            bl_x=0.12,
            bl_y=0.95,
            feather=feather,
        )
    raise ValueError("unknown_perspective_preset")


def _webm_has_alpha(path: Path) -> bool:
    """Compatibility wrapper over ``vf_core.probe_webm_has_alpha``."""
    return probe_webm_has_alpha(path)


_kill_process_tree = kill_process_tree


def _render_budget(
    total_frames: int,
    timeout_sec: float | None,
) -> float:
    if timeout_sec is not None:
        return float(timeout_sec)
    return compute_task_timeout(
        total_frames,
        base_sec=30.0,
        per_unit_sec=0.5,
        max_sec=240.0,
    )


class _PersistentBrowserAdapter:
    """Adapt a persistent context to the browser calls renderers use.

    ``BrowserContext.new_page`` rejects the ``viewport`` kwarg that
    ``Browser.new_page`` accepts, so the viewport is applied with
    ``set_viewport_size`` right after page creation instead.
    """

    def __init__(self, context: Any) -> None:
        self._context = context

    def new_page(self, *, viewport: Any = None) -> Any:
        page = self._context.new_page()
        if viewport is not None:
            page.set_viewport_size(
                {
                    "width": int(viewport["width"]),
                    "height": int(viewport["height"]),
                }
            )
        return page

    def close(self) -> None:
        self._context.close()


def _launch_browser(
    playwright: object,
    executable: Path,
    *,
    user_data_dir: Path | None = None,
) -> object:
    chromium = playwright.chromium  # type: ignore[attr-defined]
    args = ["--no-sandbox", "--disable-gpu"]
    if user_data_dir is not None:
        # Playwright rejects --user-data-dir on launch(); a dedicated
        # temp profile must go through launch_persistent_context.
        context = chromium.launch_persistent_context(
            str(user_data_dir),
            executable_path=str(executable),
            headless=True,
            args=args,
        )
        return _PersistentBrowserAdapter(context)
    return chromium.launch(
        executable_path=str(executable),
        headless=True,
        args=args,
    )


def _has_running_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


class MotionBrowserSession:
    """One Playwright browser reused across multiple graphic renders.

    When entered from a thread with a running asyncio event loop
    (e.g. a FastMCP coroutine), launch, renders and close all run
    on a single dedicated worker thread -- the Playwright Sync API
    is not safe to drive from an event-loop thread. Without a
    running loop everything runs on the calling thread directly.
    """

    def __init__(self, *, browser_path: Path | None = None) -> None:
        self._browser_path = browser_path
        self._playwright_cm: Any = None
        self.browser: Any = None
        self._executor: ThreadPoolExecutor | None = None
        self._profile_dir: Path | None = None

    def _enter_sync(self) -> MotionBrowserSession:
        from playwright.sync_api import sync_playwright

        executable = self._browser_path or find_windows_browser()
        if executable is None:
            raise CoreMediaError(
                "local Edge/Chrome browser not found",
                code="browser_not_found",
            )
        self._playwright_cm = sync_playwright()
        playwright = self._playwright_cm.__enter__()
        self._profile_dir = Path(
            tempfile.mkdtemp(prefix="vf-motion-profile-")
        )
        try:
            self.browser = _launch_browser(
                playwright,
                executable,
                user_data_dir=self._profile_dir,
            )
        except BaseException:
            shutil.rmtree(self._profile_dir, ignore_errors=True)
            self._profile_dir = None
            raise
        return self

    def _exit_sync(self) -> None:
        self._close_browser_and_profile()

    def _close_browser_and_profile(self) -> None:
        try:
            if self.browser is not None:
                try:
                    self.browser.close()
                except Exception:
                    pass
                self.browser = None
        finally:
            if self._playwright_cm is not None:
                try:
                    self._playwright_cm.__exit__(None, None, None)
                except Exception:
                    pass
                self._playwright_cm = None
            if self._profile_dir is not None:
                shutil.rmtree(self._profile_dir, ignore_errors=True)
                self._profile_dir = None

    def _call_on_session_thread(self, func: Any, *args: Any, **kwargs: Any) -> Any:
        if self._executor is None:
            return func(*args, **kwargs)
        return self._executor.submit(func, *args, **kwargs).result()

    def __enter__(self) -> MotionBrowserSession:
        if not _has_running_loop():
            return self._enter_sync()
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="vf-motion-browser",
        )
        try:
            return self._executor.submit(self._enter_sync).result()
        except BaseException:
            self._executor.shutdown(wait=True)
            self._executor = None
            raise

    def __exit__(self, *_exc: Any) -> bool:
        executor = self._executor
        try:
            if executor is None:
                self._exit_sync()
            else:
                executor.submit(self._exit_sync).result()
        finally:
            if executor is not None:
                self._executor = None
                executor.shutdown(wait=True)
        return False


def render_html_alpha_webm(
    html_content: str,
    output_webm: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    duration_sec: float = 3.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
    browser: Any = None,
    aspect_preset: AspectPreset | None = None,
) -> MediaProbe:
    """Render via worker thread when called inside an event loop."""
    if isinstance(browser, MotionBrowserSession):
        return browser._call_on_session_thread(
            _render_html_alpha_webm_sync,
            html_content,
            output_webm,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
            browser=browser.browser,
            aspect_preset=aspect_preset,
        )
    if browser is not None:
        # A shared session browser must stay on its creating thread.
        return _render_html_alpha_webm_sync(
            html_content,
            output_webm,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
            browser=browser,
            aspect_preset=aspect_preset,
        )
    import asyncio

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _render_html_alpha_webm_sync(
            html_content,
            output_webm,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
            aspect_preset=aspect_preset,
        )
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(
            _render_html_alpha_webm_sync,
            html_content,
            output_webm,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
            aspect_preset=aspect_preset,
        ).result()


def _render_html_alpha_webm_sync(
    html_content: str,
    output_webm: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    duration_sec: float = 3.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
    browser: Any = None,
    cancel_event: threading.Event | None = None,
    aspect_preset: AspectPreset | None = None,
) -> MediaProbe:
    """Render HTML frames to an atomic VP9 yuva420p WebM with real alpha."""
    browser_path: Path | None = None
    if browser is None:
        browser_path = find_windows_browser()
        if browser_path is None:
            raise CoreMediaError(
                "local Edge/Chrome browser not found",
                code="browser_not_found",
            )
    if width <= 0 or height <= 0 or fps <= 0 or duration_sec <= 0:
        raise ValueError("invalid_render_size")
    effective_fps = min(int(fps), 30)
    dest = Path(output_webm).expanduser()
    if dest.suffix.lower() != ".webm":
        dest = dest.with_suffix(".webm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f".{dest.stem}.{uuid4().hex}.tmp.webm"
    )
    total_frames = max(1, int(round(duration_sec * effective_fps)))
    budget = _render_budget(total_frames, timeout_sec)
    deadline = time.monotonic() + budget
    progress = TaskProgress(
        progress_dir if progress_dir is not None else dest.parent,
        "motion_render",
        total_frames,
    )
    progress.update(0, "motion_render_start")

    def _check_deadline() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise MotionRenderError("motion_render_cancelled")
        if time.monotonic() > deadline:
            raise TimeoutError("motion_render_timeout")

    ffmpeg = find_ffmpeg()
    _require_vp9_encoder(ffmpeg)
    page: Any = None
    page_errors: list[str] = []
    process: subprocess.Popen[bytes] | None = None
    profile_dir: Path | None = None
    stderr_file: Any = None
    stderr_path: Path | None = None
    try:
        from contextlib import nullcontext

        from playwright.sync_api import sync_playwright

        owns_browser = browser is None
        playwright_cm = (
            sync_playwright() if owns_browser else nullcontext()
        )
        with playwright_cm as playwright:
            if owns_browser:
                assert browser_path is not None
                profile_dir = Path(
                    tempfile.mkdtemp(prefix="vf-motion-profile-")
                )
                browser = _launch_browser(
                    playwright,
                    browser_path,
                    user_data_dir=profile_dir,
                )
            try:
                _check_deadline()
                page = browser.new_page(
                    viewport={"width": int(width), "height": int(height)}
                )
                page.set_default_timeout(15000)
                page_errors.clear()
                on_error = getattr(page, "on", None)
                if callable(on_error):
                    on_error(
                        "pageerror",
                        lambda err: page_errors.append(str(err)),
                    )
                page.set_content(
                    html_content,
                    wait_until="domcontentloaded",
                )
                if page_errors:
                    raise MotionRenderError(
                        "template_js_error",
                        page_errors[0],
                    )
                add_style_tag = getattr(page, "add_style_tag", None)
                if callable(add_style_tag):
                    add_style_tag(
                        content=safe_area_css(
                            width,
                            height,
                            aspect_preset,
                        )
                    )
                stderr_file = tempfile.NamedTemporaryFile(
                    mode="wb",
                    delete=False,
                    dir=dest.parent,
                    prefix=f".{dest.stem}.",
                    suffix=".stderr.log",
                )
                stderr_path = Path(stderr_file.name)
                process = subprocess.Popen(
                    [
                        ffmpeg,
                        "-y",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "png",
                        "-r",
                        str(int(effective_fps)),
                        "-i",
                        "-",
                        "-c:v",
                        "libvpx-vp9",
                        "-pix_fmt",
                        "yuva420p",
                        "-auto-alt-ref",
                        "0",
                        "-lag-in-frames",
                        "0",
                        "-row-mt",
                        "1",
                        "-cpu-used",
                        "4",
                        "-deadline",
                        "good",
                        "-b:v",
                        "0",
                        "-crf",
                        "24",
                        str(temporary),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=stderr_file,
                    start_new_session=True,
                )
                assert process.stdin is not None
                progress_step = min(
                    10, max(1, total_frames // 10)
                )
                last_progress_at = time.monotonic()
                visible_frame_found = False
                for frame in range(total_frames):
                    _check_deadline()
                    now = time.monotonic()
                    if frame % progress_step == 0 or (
                        now - last_progress_at >= 1.0
                    ):
                        progress.update(frame, f"frame {frame + 1}")
                        last_progress_at = now
                    page.evaluate(
                        "t => window.__vfSetTime(t)",
                        frame / float(effective_fps),
                    )
                    if page_errors:
                        raise MotionRenderError(
                            "template_js_error",
                            page_errors[0],
                        )
                    png = page.screenshot(
                        type="png",
                        omit_background=True,
                    )
                    if not visible_frame_found and _png_frame_has_visible_pixels(
                        bytes(png)
                    ):
                        visible_frame_found = True
                    process.stdin.write(png)
                if not visible_frame_found:
                    raise MotionRenderError(
                        "mograph_empty_overlay",
                        "rendered HTML produced no visible pixels "
                        "(alpha > 0); refusing empty alpha WebM",
                    )
                _check_deadline()
                progress.update(total_frames, "encoding webm")
                process.stdin.close()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("motion_render_timeout")
                try:
                    return_code = process.wait(timeout=remaining)
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError(
                        "motion_render_timeout"
                    ) from exc
                progress.done("motion_render_done")
                stderr_tail = b""
                if return_code != 0 and stderr_path is not None:
                    stderr_file.close()
                    stderr_tail = stderr_path.read_bytes()[-500:]
                if return_code != 0:
                    raise CoreMediaError(
                        "alpha webm encode failed: "
                        + stderr_tail.decode(
                            "utf-8", errors="replace"
                        )[-500:],
                        code="ffmpeg_failed",
                    )
            finally:
                if owns_browser:
                    try:
                        browser.close()
                    except Exception:
                        pass
        probe = probe_media(temporary)
        if not probe.has_video or not probe_webm_has_alpha(temporary):
            raise MotionRenderError(
                "alpha_channel_missing",
                "alpha webm encode failed alpha verification: "
                f"{temporary}",
            )
        temporary.replace(dest)
        rendered_probe = probe_media(dest)
        ensure_motion_asset_manifest(
            dest,
            duration_sec=float(duration_sec),
            width=int(width),
            height=int(height),
            aspect_preset=aspect_preset,
            has_alpha=True,
        )
        return rendered_probe
    finally:
        if page is not None:
            try:
                page.close()
            except Exception:
                pass
        _kill_process_tree(process)
        if stderr_file is not None:
            try:
                stderr_file.close()
            except Exception:
                pass
        if stderr_path is not None:
            stderr_path.unlink(missing_ok=True)
        if profile_dir is not None:
            shutil.rmtree(profile_dir, ignore_errors=True)
        temporary.unlink(missing_ok=True)


@dataclass
class HtmlBatchRenderJob:
    """One HTML graphic in a persistent-browser batch render."""

    html_content: str
    output_webm: Path
    asset_id: str = ""
    width: int = 1920
    height: int = 1080
    fps: int = 30
    duration_sec: float = 3.0
    aspect_preset: AspectPreset | None = None


def _emit_batch_progress(callback: Any, event: dict[str, Any]) -> None:
    if callback is None:
        return
    try:
        callback(event)
    except Exception:  # noqa: BLE001 - progress is best-effort
        pass


def _batch_sync(
    jobs: list[HtmlBatchRenderJob],
    shared_browser: Any,
    *,
    per_item_timeout_sec: float,
    cancel_event: threading.Event | None,
    progress_callback: Any,
) -> tuple[dict[str, MediaProbe], dict[str, BaseException]]:
    probes: dict[str, MediaProbe] = {}
    errors: dict[str, BaseException] = {}
    if not jobs:
        return probes, errors
    session: MotionBrowserSession | None = None
    browser = shared_browser
    if browser is None:
        session = MotionBrowserSession()
        session.__enter__()
        browser = session.browser
    rendered_by_signature: dict[str, tuple[Path, MediaProbe]] = {}
    try:
        for index, job in enumerate(jobs):
            key = job.asset_id or str(index)
            signature = hashlib.sha256(
                (
                    f"{int(job.width)}x{int(job.height)}|{int(job.fps)}|"
                    f"{float(job.duration_sec):.6f}|{job.aspect_preset}|"
                    f"{job.html_content}"
                ).encode()
            ).hexdigest()
            if cancel_event is not None and cancel_event.is_set():
                errors[key] = MotionRenderError(
                    "motion_render_cancelled"
                )
                _emit_batch_progress(
                    progress_callback,
                    {
                        "type": "item_error",
                        "index": index,
                        "asset_id": job.asset_id,
                        "error": "motion_render_cancelled",
                    },
                )
                continue
            _emit_batch_progress(
                progress_callback,
                {
                    "type": "item_started",
                    "index": index,
                    "asset_id": job.asset_id,
                    "output": str(job.output_webm),
                },
            )
            existing = rendered_by_signature.get(signature)
            if existing is not None:
                canonical_path, probe = existing
                try:
                    job.output_webm.parent.mkdir(
                        parents=True,
                        exist_ok=True,
                    )
                    if canonical_path.resolve() != job.output_webm.resolve():
                        shutil.copyfile(canonical_path, job.output_webm)
                    canonical_sidecar = Path(
                        f"{canonical_path}.manifest.json"
                    )
                    output_sidecar = Path(
                        f"{job.output_webm}.manifest.json"
                    )
                    if canonical_sidecar.is_file():
                        shutil.copyfile(canonical_sidecar, output_sidecar)
                    ensure_motion_asset_manifest(
                        job.output_webm,
                        duration_sec=float(job.duration_sec),
                        width=int(job.width),
                        height=int(job.height),
                        aspect_preset=job.aspect_preset,
                        has_alpha=True,
                    )
                    probes[key] = probe
                    _emit_batch_progress(
                        progress_callback,
                        {
                            "type": "item_done",
                            "index": index,
                            "asset_id": job.asset_id,
                            "elapsed_sec": 0.0,
                        },
                    )
                except BaseException as exc:  # noqa: BLE001 - per-item isolation
                    errors[key] = exc
                    _emit_batch_progress(
                        progress_callback,
                        {
                            "type": "item_error",
                            "index": index,
                            "asset_id": job.asset_id,
                            "error": str(exc),
                        },
                    )
                continue
            started = time.monotonic()
            try:
                probe = _render_html_alpha_webm_sync(
                    job.html_content,
                    job.output_webm,
                    width=int(job.width),
                    height=int(job.height),
                    fps=int(job.fps),
                    duration_sec=float(job.duration_sec),
                    timeout_sec=float(per_item_timeout_sec),
                    browser=browser,
                    cancel_event=cancel_event,
                    aspect_preset=job.aspect_preset,
                )
                probes[key] = probe
                rendered_by_signature[signature] = (job.output_webm, probe)
                _emit_batch_progress(
                    progress_callback,
                    {
                        "type": "item_done",
                        "index": index,
                        "asset_id": job.asset_id,
                        "elapsed_sec": round(
                            time.monotonic() - started, 3
                        ),
                    },
                )
            except BaseException as exc:  # noqa: BLE001 - per-item isolation
                errors[key] = exc
                _emit_batch_progress(
                    progress_callback,
                    {
                        "type": "item_error",
                        "index": index,
                        "asset_id": job.asset_id,
                        "error": str(exc),
                    },
                )
    finally:
        if session is not None:
            session.__exit__(None, None, None)
    return probes, errors


def render_html_alpha_webm_batch(
    jobs: list[HtmlBatchRenderJob],
    *,
    per_item_timeout_sec: float = 120.0,
    cancel_event: threading.Event | None = None,
    progress_callback: Any = None,
    browser: Any = None,
) -> tuple[dict[str, MediaProbe], dict[str, BaseException]]:
    """Render a batch reusing ONE Chromium for the whole lote.

    Returns ``(probes, errors)`` keyed by ``asset_id`` (or index).
    Honors ``per_item_timeout_sec`` and ``cancel_event`` per item;
    the shared browser must stay on its creating thread (pass a
    ``MotionBrowserSession`` to reuse an already-open browser).
    """
    if isinstance(browser, MotionBrowserSession):
        return browser._call_on_session_thread(
            _batch_sync,
            jobs,
            browser.browser,
            per_item_timeout_sec=per_item_timeout_sec,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )
    if browser is not None:
        return _batch_sync(
            jobs,
            browser,
            per_item_timeout_sec=per_item_timeout_sec,
            cancel_event=cancel_event,
            progress_callback=progress_callback,
        )
    if _has_running_loop():
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(
                _batch_sync,
                jobs,
                None,
                per_item_timeout_sec=per_item_timeout_sec,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
            ).result()
    return _batch_sync(
        jobs,
        None,
        per_item_timeout_sec=per_item_timeout_sec,
        cancel_event=cancel_event,
        progress_callback=progress_callback,
    )


def capture_web_scroll_mp4(
    url: str,
    output_mp4: Path,
    *,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    duration_sec: float = 5.0,
    scroll_speed_px_s: float = 120.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
) -> MediaProbe:
    """Capture scrolling via worker thread inside event loops."""
    import asyncio

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return _capture_web_scroll_mp4_sync(
            url,
            output_mp4,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            scroll_speed_px_s=scroll_speed_px_s,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
        )
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(
            _capture_web_scroll_mp4_sync,
            url,
            output_mp4,
            width=width,
            height=height,
            fps=fps,
            duration_sec=duration_sec,
            scroll_speed_px_s=scroll_speed_px_s,
            timeout_sec=timeout_sec,
            progress_dir=progress_dir,
        ).result()


def _capture_web_scroll_mp4_sync(
    url: str,
    output_mp4: Path,
    *,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    duration_sec: float = 5.0,
    scroll_speed_px_s: float = 120.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
) -> MediaProbe:
    """Capture a scrolling web page screenshot sequence to MP4."""
    browser_path = find_windows_browser()
    if browser_path is None:
        raise CoreMediaError(
            "local Edge/Chrome browser not found",
            code="browser_not_found",
        )
    if width <= 0 or height <= 0 or fps <= 0 or duration_sec <= 0:
        raise ValueError("invalid_render_size")
    dest = Path(output_mp4).expanduser()
    if dest.suffix.lower() != ".mp4":
        dest = dest.with_suffix(".mp4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = dest.with_name(
        f".{dest.stem}.{uuid4().hex}.tmp.mp4"
    )
    total_frames = max(1, int(round(duration_sec * fps)))
    budget = _render_budget(total_frames, timeout_sec)
    deadline = time.monotonic() + budget
    progress = TaskProgress(
        progress_dir if progress_dir is not None else dest.parent,
        "motion_capture",
        total_frames,
    )
    progress.update(0, "motion_capture_start")

    def _check_deadline() -> None:
        if time.monotonic() > deadline:
            raise TimeoutError("motion_render_timeout")

    ffmpeg = find_ffmpeg()
    process: subprocess.Popen[bytes] | None = None
    profile_dir = Path(tempfile.mkdtemp(prefix="vf-motion-profile-"))
    stderr_file: Any = None
    stderr_path: Path | None = None
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = _launch_browser(
                playwright,
                browser_path,
                user_data_dir=profile_dir,
            )
            try:
                _check_deadline()
                page = browser.new_page(
                    viewport={"width": int(width), "height": int(height)}
                )
                page.set_default_timeout(15000)
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
                stderr_file = tempfile.NamedTemporaryFile(
                    mode="wb",
                    delete=False,
                    dir=dest.parent,
                    prefix=f".{dest.stem}.",
                    suffix=".stderr.log",
                )
                stderr_path = Path(stderr_file.name)
                process = subprocess.Popen(
                    [
                        ffmpeg,
                        "-y",
                        "-f",
                        "image2pipe",
                        "-vcodec",
                        "png",
                        "-r",
                        str(int(fps)),
                        "-i",
                        "-",
                        "-c:v",
                        "libx264",
                        "-preset",
                        "ultrafast",
                        "-pix_fmt",
                        "yuv420p",
                        str(temporary),
                    ],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=stderr_file,
                    start_new_session=True,
                )
                assert process.stdin is not None
                for frame in range(total_frames):
                    _check_deadline()
                    progress.update(frame, f"frame {frame + 1}")
                    moment = frame / float(fps)
                    page.evaluate(
                        "y => window.scrollTo(0, y)",
                        float(scroll_speed_px_s) * moment,
                    )
                    png = page.screenshot(type="png")
                    process.stdin.write(png)
                _check_deadline()
                progress.update(total_frames, "encoding mp4")
                process.stdin.close()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("motion_render_timeout")
                try:
                    return_code = process.wait(timeout=remaining)
                except subprocess.TimeoutExpired as exc:
                    raise TimeoutError(
                        "motion_render_timeout"
                    ) from exc
                progress.done("motion_capture_done")
                stderr_tail = b""
                if return_code != 0 and stderr_path is not None:
                    stderr_file.close()
                    stderr_tail = stderr_path.read_bytes()[-500:]
                if return_code != 0:
                    raise CoreMediaError(
                        "web scroll encode failed: "
                        + stderr_tail.decode(
                            "utf-8", errors="replace"
                        )[-500:],
                        code="ffmpeg_failed",
                    )
            finally:
                try:
                    browser.close()
                except Exception:
                    pass
        probe = probe_media(temporary)
        if not probe.has_video:
            raise ValueError("invalid_scroll_mp4")
        temporary.replace(dest)
        return probe_media(dest)
    finally:
        _kill_process_tree(process)
        if stderr_file is not None:
            try:
                stderr_file.close()
            except Exception:
                pass
        if stderr_path is not None:
            stderr_path.unlink(missing_ok=True)
        shutil.rmtree(profile_dir, ignore_errors=True)
        temporary.unlink(missing_ok=True)


def _worker_main(argv: list[str]) -> int:
    """Render one graphic in an isolated subprocess (``--worker``)."""
    if len(argv) != 2 or argv[0] != "--worker":
        print(
            "usage: python -m vf_mograph.renderer --worker <job.json>",
            file=sys.stderr,
        )
        return 2
    spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    _render_html_alpha_webm_sync(
        str(spec["html_content"]),
        Path(str(spec["output_webm"])),
        width=int(spec["width"]),
        height=int(spec["height"]),
        fps=int(spec["fps"]),
        duration_sec=float(spec["duration_sec"]),
        timeout_sec=(
            float(spec["timeout_sec"])
            if spec.get("timeout_sec") is not None
            else None
        ),
        aspect_preset=spec.get("aspect_preset"),
    )
    return 0


def render_html_alpha_webm_isolated(
    html_content: str,
    output_webm: Path,
    *,
    width: int = 1920,
    height: int = 1080,
    fps: int = 30,
    duration_sec: float = 3.0,
    timeout_sec: float | None = None,
    progress_dir: Path | None = None,
    aspect_preset: AspectPreset | None = None,
) -> MediaProbe:
    """Render via a killable subprocess worker with a hard deadline.

    The worker owns its browser and FFmpeg child processes; on
    timeout the whole tree is killed via ``kill_process_tree`` so
    no Chromium/FFmpeg orphan survives.
    """
    if width <= 0 or height <= 0 or fps <= 0 or duration_sec <= 0:
        raise ValueError("invalid_render_size")
    dest = Path(output_webm).expanduser()
    if dest.suffix.lower() != ".webm":
        dest = dest.with_suffix(".webm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    effective_fps = min(int(fps), 30)
    total_frames = max(1, int(round(float(duration_sec) * effective_fps)))
    budget = (
        float(timeout_sec)
        if timeout_sec is not None
        else compute_task_timeout(
            total_frames,
            base_sec=40,
            per_unit_sec=0.6,
            max_sec=180,
        )
    )
    with tempfile.TemporaryDirectory(prefix="vf-motion-worker-") as raw:
        spec_path = Path(raw) / "job.json"
        stderr_path = Path(raw) / "worker.stderr.log"
        spec_path.write_text(
            json.dumps(
                {
                    "html_content": html_content,
                    "output_webm": str(dest),
                    "width": int(width),
                    "height": int(height),
                    "fps": int(fps),
                    "duration_sec": float(duration_sec),
                    "timeout_sec": budget,
                    "aspect_preset": aspect_preset,
                }
            ),
            encoding="utf-8",
        )
        with open(stderr_path, "wb") as stderr_file:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "vf_mograph.renderer",
                    "--worker",
                    str(spec_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=stderr_file,
                start_new_session=True,
            )
            try:
                return_code = process.wait(timeout=budget)
            except subprocess.TimeoutExpired as exc:
                kill_process_tree(process)
                raise TimeoutError("motion_render_timeout") from exc
        if return_code != 0:
            tail = stderr_path.read_bytes()[-2000:].decode(
                "utf-8", errors="replace"
            )
            if "motion_render_timeout" in tail:
                raise TimeoutError("motion_render_timeout")
            raise CoreMediaError(
                "motion_render_worker_failed: " + tail[-500:],
                code="motion_render_failed",
            )
    if not dest.is_file():
        raise CoreMediaError(
            "motion_render_worker_failed: output missing",
            code="motion_render_failed",
        )
    rendered_probe = probe_media(dest)
    ensure_motion_asset_manifest(
        dest,
        duration_sec=float(duration_sec),
        width=int(width),
        height=int(height),
        aspect_preset=aspect_preset,
        has_alpha=True,
    )
    return rendered_probe


if __name__ == "__main__":
    raise SystemExit(_worker_main(sys.argv[1:]))
