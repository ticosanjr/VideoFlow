"""Executa o Teste Completo Dual do VideoFlow Studio (vf-cut + vf-decup).

Fluxo fail-closed, 100% Kdenlive-first (zero ``melt``):
1. gera/reutiliza fixtures sintéticas + seed do Vault + golden reference;
2. executa decupagem + planejamento + mídia completa para ``vf_cut`` e
   ``vf_decup`` em pastas independentes;
3. constrói o comparativo Golden Set (JSON + HTML offline);
4. cria os Shorts derivado e standalone ``9:16``;
5. audita todos os efeitos no ``JobState``/manifests/XML e grava
   ``showcase_report.json`` + ``dashboard.html``.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import html
import inspect
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from collections.abc import Callable, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_THIS_DIR = Path(__file__).resolve().parent
if str(_THIS_DIR) not in sys.path:
    sys.path.insert(0, str(_THIS_DIR))

import generate_showcase_fixtures as fixtures  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RECIPE_SLUG = "teste_completo"
_MEDIA_EXTENSIONS = {".mp4", ".mkv", ".mov"}
_SKIP_USER_DIRS = {"showcase_out", "showcase_fixtures", "showcase_vault", "_vf_cache"}
_REQUIRED_CAMERA_FX: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "punch_in",
    "punch_out",
    "drift_pan",
    "jump_punch_in",
    "snap_zoom_in",
    "snap_zoom_out",
    "micro_drift",
    "drop_in",
    "drop_out",
    "pan_left",
    "pan_right",
    "drop_in_slow_zoom_out",
    "slow_zoom_in_drop_out",
)
_HIGH_RETENTION_TARGET_RANGE: tuple[float, float] = (4.0, 8.0)
_HIGH_RETENTION_MOGRAPH_SEQUENCE: tuple[str, ...] = (
    "lower_third",
    "stat_card",
    "metric_grid",
    "list_timeline",
    "comparison",
    "quote",
    "headline",
    "site_3d",
    "code_card",
    "chart_card",
    "chapter_title",
    "kpi_counter",
)
_HIGH_RETENTION_CAPTION_STYLES: tuple[str, ...] = (
    "editorial_gold",
    "minimal_clean",
    "viral_box",
    "studio_serif",
    "podcast_warm",
    "cyber_neon",
    "cinema_pill",
    "bold_impact",
    "crimson_alert",
    "mint_glass",
    "mono_terminal",
    "opus_punch",
)
_SHOWCASE_SHORT_CAPTION_PRESETS: dict[str, str] = {
    "short_derived_9x16": "emerald_dark",
    "short_standalone_9x16": "sunset_coral",
    "short_01": "ivory_editorial",
    "short_02": "lavender_night",
    "short_03": "obsidian_amber",
}
_STYLE_LONG_PROJECTS: tuple[dict[str, str], ...] = (
    {
        "key": "long_dark_full_broll",
        "published_name": "08_longo_dark_100_broll_16x9",
        "recipe_slug": "long_dark_full_broll",
        "caption_preset": "obsidian_amber",
        "pip_mode": "none",
    },
    {
        "key": "long_broll_narrator_overlay",
        "published_name": "09_longo_narrator_overlay_broll_16x9",
        "recipe_slug": "long_broll_narrator_overlay",
        "caption_preset": "royal_electric",
        "pip_mode": "always",
    },
    {
        "key": "long_dynamic_ready_16x9",
        "published_name": "10_longo_dinamico_pronto_16x9",
        "recipe_slug": "long_dynamic_ready_16x9",
        "caption_preset": "editorial_gold",
        "pip_mode": "auto",
    },
)


_MCP_PROBE_LATENCY_BUDGET_MS = 200.0
_MCP_PROBE_TIMED_CALLS = 5
_MCP_PROBE_CACHE: dict[str, dict[str, Any]] = {}
_MCP_PROBE_CACHE_LOCK = threading.Lock()


def _mcp_error_payload_valid(payload: object) -> bool:
    return (
        isinstance(payload, Mapping)
        and isinstance(payload.get("code"), str)
        and bool(str(payload.get("code") or "").strip())
        and isinstance(payload.get("message"), str)
        and bool(str(payload.get("message") or "").strip())
        and isinstance(payload.get("details"), Mapping)
    )


def _probe_mcp_servers(workspace: Path) -> dict[str, Any]:
    """Exercise every local MCP server over real stdio JSON-RPC frames.

    Uses one persistent ``McpSessionManager`` session per server for warm-up,
    valid call, invalid-params fail-closed check, recovery and latency samples.
    """
    from vf_core.mcp_protocol import (
        McpSessionManager,
        compute_mcp_latency_stats,
        decode_mcp_tool_result,
        default_mcp_server_specs,
    )

    errors: list[str] = []
    server_results: dict[str, dict[str, Any]] = {}
    all_latency_samples: list[float] = []
    handshake_samples: list[float] = []
    list_samples: list[float] = []
    with tempfile.TemporaryDirectory(prefix="vf-showcase-mcp-probe-") as temp_raw:
        temp_root = Path(temp_raw)
        cut_work = temp_root / "cut_work"
        decup_work = temp_root / "decup_work"
        for work in (cut_work, decup_work):
            work.mkdir(parents=True, exist_ok=True)
            (work / "transcript.json").write_text(
                '{"clips": []}\n',
                encoding="utf-8",
            )
        vault_cwd = temp_root / "vault_cwd"
        vault_cwd.mkdir(parents=True, exist_ok=True)
        vault_data = temp_root / "vault_data"
        cases: dict[str, tuple[str, dict[str, Any], dict[str, Any]]] = {
            "vf-cut": (
                "cut_transcript",
                {"work_dir": str(cut_work), "limit": 1},
                {},
            ),
            "vf-decup": (
                "cut_transcript",
                {"work_dir": str(decup_work), "limit": 1},
                {},
            ),
            "vf-mograph": ("motion_templates", {}, {}),
            "vf-broll": ("broll_health", {}, {}),
            "vf-audio": ("audio_health", {}, {}),
            "vf-captions": ("captions_presets", {}, {}),
            "vf-shorts": ("shorts_health", {}, {}),
            "vf-planner": ("planner_health", {}, {}),
            "vf-orchestrator": (
                "studio_health",
                {"include_workers": False},
                {"cwd": vault_cwd},
            ),
            "vf-vault": (
                "list_recipes",
                {},
                {"cwd": vault_cwd, "env": {"DATA_DIR": str(vault_data)}},
            ),
        }
        specs = default_mcp_server_specs(workspace)
        manager = McpSessionManager(specs=specs)
        try:
            for server_name, (tool_name, arguments, session_kwargs) in cases.items():
                entry: dict[str, Any] = {
                    "server": server_name,
                    "tool": tool_name,
                    "ok": False,
                    "stdout_clean": False,
                    "invalid_params_structured": False,
                    "session_reused": False,
                    "closed_cleanly": False,
                }
                session = manager.session(server_name, **session_kwargs)
                pid = 0
                close_started = 0.0
                close_returncode: int | None = None
                try:
                    started = time.perf_counter()
                    session.start()
                    handshake_elapsed = time.perf_counter() - started
                    handshake_samples.append(handshake_elapsed)
                    pid = session.pid
                    entry["pid"] = pid
                    entry["handshake_ms"] = round(handshake_elapsed * 1000.0, 3)
                    entry["server_info"] = dict(session.server_info)
                    list_started = time.perf_counter()
                    tools = session.list_tools()
                    list_elapsed = time.perf_counter() - list_started
                    list_samples.append(list_elapsed)
                    entry["tools_count"] = len(tools)
                    entry["tools_list_ms"] = round(list_elapsed * 1000.0, 3)

                    warmup = session.call_tool(
                        tool_name,
                        arguments,
                        timeout_sec=30.0,
                    )
                    warmup_payload = decode_mcp_tool_result(warmup)
                    warmup_ok = (
                        not bool(warmup.get("isError"))
                        and not (
                            isinstance(warmup_payload, Mapping)
                            and warmup_payload.get("ok") is False
                        )
                    )
                    entry["warmup_ok"] = warmup_ok
                    if not warmup_ok:
                        raise RuntimeError(
                            f"warmup_call_failed:{server_name}:{tool_name}"
                        )

                    invalid_arguments = {
                        **arguments,
                        "__vf_unexpected_parameter__": True,
                    }
                    invalid_result = session.call_tool(
                        tool_name,
                        invalid_arguments,
                        timeout_sec=15.0,
                    )
                    invalid_payload = decode_mcp_tool_result(invalid_result)
                    invalid_structured = bool(
                        invalid_result.get("isError")
                        and _mcp_error_payload_valid(invalid_payload)
                    )
                    entry["invalid_params_structured"] = invalid_structured
                    if invalid_structured:
                        entry["invalid_error_code"] = str(
                            invalid_payload.get("code") or ""
                        )
                    else:
                        raise RuntimeError(
                            f"invalid_params_not_structured:{server_name}:{tool_name}"
                        )

                    timed_samples: list[float] = []
                    for _ in range(_MCP_PROBE_TIMED_CALLS):
                        call_started = time.perf_counter()
                        result = session.call_tool(
                            tool_name,
                            arguments,
                            timeout_sec=30.0,
                        )
                        timed_samples.append(
                            time.perf_counter() - call_started
                        )
                        if bool(result.get("isError")):
                            raise RuntimeError(
                                f"post_error_call_failed:{server_name}:{tool_name}"
                            )
                    all_latency_samples.extend(timed_samples)
                    latency = compute_mcp_latency_stats(timed_samples)
                    entry["latency"] = latency
                    entry["latency_ok"] = bool(
                        latency["avg_ms"] < _MCP_PROBE_LATENCY_BUDGET_MS
                        and latency["p95_ms"] < _MCP_PROBE_LATENCY_BUDGET_MS
                    )
                    entry["session_reused"] = bool(pid and session.pid == pid)
                    entry["stdout_clean"] = not session.spurious_stdout
                    entry["ok"] = bool(
                        entry["tools_count"] > 0
                        and warmup_ok
                        and invalid_structured
                        and entry["session_reused"]
                        and entry["stdout_clean"]
                        and entry["latency_ok"]
                    )
                    if not entry["ok"]:
                        raise RuntimeError(
                            f"protocol_contract_failed:{server_name}:{tool_name}"
                        )
                except Exception as exc:  # noqa: BLE001 - per-server fail-closed
                    entry["error"] = f"{type(exc).__name__}: {exc}"
                    tail = session.stderr_text()[-500:]
                    if tail:
                        entry["stderr_tail"] = tail
                    errors.append(f"{server_name}:{exc}")
                finally:
                    entry["stdout_clean"] = not session.spurious_stdout
                    close_started = time.perf_counter()
                    try:
                        close_returncode = session.close()
                    except Exception as exc:  # noqa: BLE001 - cleanup fail-closed
                        entry["close_error"] = f"{type(exc).__name__}: {exc}"
                    close_elapsed = time.perf_counter() - close_started
                    entry["close_ms"] = round(close_elapsed * 1000.0, 3)
                    entry["close_returncode"] = close_returncode
                    entry["closed_cleanly"] = bool(
                        close_returncode == 0 and close_elapsed <= 3.0
                    )
                    if not entry["closed_cleanly"]:
                        errors.append(
                            f"{server_name}:unclean_shutdown:"
                            f"rc={close_returncode}:"
                            f"ms={round(close_elapsed * 1000.0, 1)}"
                        )
                    if not entry["stdout_clean"]:
                        errors.append(f"{server_name}:dirty_stdout")
                    server_results[server_name] = entry
        finally:
            manager.close()

    missing_servers = sorted(set(specs) - set(server_results))
    for name in missing_servers:
        errors.append(f"{name}:missing_probe")
    ok = bool(
        server_results
        and not errors
        and all(item.get("ok") for item in server_results.values())
        and all(item.get("closed_cleanly") for item in server_results.values())
    )
    return {
        "schema_version": 1,
        "ok": ok,
        "latency_budget_ms": _MCP_PROBE_LATENCY_BUDGET_MS,
        "servers": server_results,
        "latency": compute_mcp_latency_stats(all_latency_samples),
        "handshake": compute_mcp_latency_stats(handshake_samples),
        "tools_list": compute_mcp_latency_stats(list_samples),
        "all_stdout_clean": bool(
            server_results
            and all(item.get("stdout_clean") for item in server_results.values())
        ),
        "all_errors_structured": bool(
            server_results
            and all(
                item.get("invalid_params_structured")
                for item in server_results.values()
            )
        ),
        "all_processes_closed": bool(
            server_results
            and all(
                item.get("closed_cleanly")
                for item in server_results.values()
            )
        ),
        "errors": errors,
        "checked_at_utc": datetime.now(UTC).isoformat(),
    }


def _showcase_mcp_protocol_probe(workspace: Path) -> dict[str, Any]:
    key = f"{workspace.resolve()}|{Path(sys.executable).resolve()}"
    with _MCP_PROBE_CACHE_LOCK:
        cached = _MCP_PROBE_CACHE.get(key)
        if cached is not None:
            result = copy.deepcopy(cached)
            result["cached"] = True
            return result
        result = _probe_mcp_servers(workspace)
        result["cached"] = False
        _MCP_PROBE_CACHE[key] = copy.deepcopy(result)
        return result


def _showcase_short_caption_preset(short_name: str) -> str:
    return _SHOWCASE_SHORT_CAPTION_PRESETS.get(
        str(short_name or "").strip(),
        "opus_punch",
    )
_HIGH_RETENTION_CAPTION_SIZES: tuple[str, ...] = (
    "grande",
    "media",
    "pequena",
)
_HIGH_RETENTION_KEN_BURNS: tuple[str, ...] = (
    "zoom_in",
    "zoom_out",
    "pan_left",
    "pan_right",
    "tilt_up",
    "tilt_down",
    "diagonal_kb",
    "slide_in_right",
    "slide_in_bottom",
    "static",
)
_MIN_CAMERA_FX_SPACING_SEC = 2.5


def _max_camera_fx_windows(duration: float) -> int:
    return max(1, int((float(duration) - 6.0) // 6.0))
_MOGRAPH_READABLE_FLOORS: dict[str, float] = {
    "lower_third": 4.5,
    "kpi_counter": 4.5,
    "kinetic_title": 4.5,
    "callout_box": 5.5,
    "news_card": 5.5,
    "quote_card": 5.5,
    "bar_chart": 6.5,
    "line_chart": 6.5,
    "donut_chart": 6.5,
    "bullet_checklist": 6.5,
    "code_block": 6.5,
    "terminal_command": 5.5,
    "architecture_flow": 6.5,
    "prompt_card": 5.5,
    "comparison_table": 7.5,
    "timeline_steps": 7.5,
}
_MOGRAPH_WORD_SKIP_KEYS = frozenset({"accent_color", "color"})


def _mograph_param_word_count(value: Any) -> int:
    if isinstance(value, str):
        return sum(
            1 for token in value.split()
            if any(character.isalnum() for character in token)
        )
    if isinstance(value, Mapping):
        return sum(
            _mograph_param_word_count(item)
            for key, item in value.items()
            if str(key) not in _MOGRAPH_WORD_SKIP_KEYS
        )
    if isinstance(value, (list, tuple, set)):
        return sum(_mograph_param_word_count(item) for item in value)
    return 0


def _mograph_min_reading_sec(
    template: str,
    params: Mapping[str, Any] | None = None,
) -> float:
    """Mirror ``vf_mograph.templates.compute_min_readable_duration``."""
    floor = _MOGRAPH_READABLE_FLOORS.get(str(template), 4.5)
    words = _mograph_param_word_count(dict(params or {}))
    by_words = min(12.0, round(words / 2.5 + 1.8, 1))
    return max(floor, by_words)
_BROLL_API_ENV_KEYS: tuple[str, ...] = (
    "PEXELS_API_KEY",
    "PIXABAY_API_KEY",
    "UNSPLASH_ACCESS_KEY",
    "COVERR_API_KEY",
)
_API_BROLL_PROVIDER_NAMES: frozenset[str] = frozenset(
    {"pexels", "pixabay", "unsplash", "coverr"}
)
_VAULT_BROLL_PROVIDER_NAMES: frozenset[str] = frozenset(
    {"vf_vault", "vault", "local", "approved", "b_roll_source", ""}
)


_SHOWCASE_FIX_HINTS: dict[str, str] = {
    "worker_timeout": (
        "Aumente o timeout do estágio ou reduza o vídeo/particionamento."
    ),
    "worker_failed": (
        "Verifique o detalhe do worker no relatório e rode o comando isolado."
    ),
    "worker_launch_failed": (
        "Confira o ambiente uv/Python e os caminhos do workspace."
    ),
    "invalid_worker_response": (
        "Garanta que o worker imprima apenas JSON objetivo no stdout."
    ),
    "invalid_job_state": (
        "Gere/valide o JobState com caminhos existentes de base timeline e transcript."
    ),
    "multi_source_timeline_failed": (
        "Confira os inputs a_roll/b_roll_source e rode novamente a timeline multi-source."
    ),
    "final_validation_failed": (
        "Corrija os erros de validação do .kdenlive antes de republicar o showcase."
    ),
    "decup_needs_review": (
        "Revise a decupagem e aplique o review patch indicado no review_summary."
    ),
    "invalid_edited_duration": (
        "Regenere o transcript editado com duração maior que zero."
    ),
    "short_required_mograph_missing": (
        "Rode vf-mograph apply-stage no Short e garanta um mograph_manifest_path existente."
    ),
    "review_patch_not_found": (
        "Rode o showcase até NEEDS_REVIEW para gerar review_patch_template.json / "
        "review_discard_template.json ou informe --cut-review-patch/--decup-review-patch."
    ),
    "review_patch_failed": (
        "Corrija o arquivo de review patch e rode novamente com --resume-review."
    ),
    "file_not_found": "Informe um caminho existente e rode o showcase novamente.",
    "invalid_golden_reference": (
        "Corrija golden_reference.json conforme o schema GoldenReferenceSpec."
    ),
    "showcase_camera_fx_plan_invalid": (
        "Ajuste o plano explícito de Camera FX para cobrir o catálogo obrigatório."
    ),
}


def _default_fix_hint(code: str) -> str:
    cleaned = str(code or "").strip()
    if cleaned in _SHOWCASE_FIX_HINTS:
        return _SHOWCASE_FIX_HINTS[cleaned]
    return (
        "Consulte o erro no showcase_report.json e rode novamente o estágio "
        "com os caminhos corrigidos."
    )


def _structured_exception(
    exc: BaseException,
    *,
    stage: str = "",
    fallback_code: str = "",
) -> dict[str, str]:
    if isinstance(exc, ShowcaseError):
        code = exc.error_code
        message = exc.message
        fix_hint = exc.fix_hint
        exc_stage = exc.stage
    else:
        code = str(
            getattr(exc, "error_code", "")
            or getattr(exc, "code", "")
            or fallback_code
            or type(exc).__name__
        )
        message = str(
            getattr(exc, "message", "")
            or str(exc)
            or code
        )
        fix_hint = str(
            getattr(exc, "fix_hint", "")
            or _default_fix_hint(code)
        )
        exc_stage = str(getattr(exc, "stage", "") or "")
    if (not exc_stage or exc_stage == "showcase") and stage:
        exc_stage = stage
    resolved_stage = str(exc_stage or stage or "showcase").strip() or "showcase"
    return {
        "stage": resolved_stage,
        "error_code": code,
        "message": message,
        "fix_hint": fix_hint or _default_fix_hint(code),
    }


def _structured_error_text(prefix: str, structured: Mapping[str, Any]) -> str:
    return (
        f"{prefix}:{structured.get('error_code', '')}:"
        f"{structured.get('message', '')}"
    )


class ShowcaseError(RuntimeError):
    """Structured fail-closed showcase error."""

    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        stage: str = "",
        fix_hint: str = "",
        details: Mapping[str, Any] | None = None,
        review_summary: Mapping[str, Any] | None = None,
    ) -> None:
        self.code = str(code)
        self.error_code = self.code
        self.message = str(message or code)
        self.details = dict(details or {})
        raw_review = review_summary
        if raw_review is None:
            candidate = self.details.get("review_summary")
            if isinstance(candidate, Mapping):
                raw_review = candidate
        self.review_summary = (
            dict(raw_review) if isinstance(raw_review, Mapping) else {}
        )
        raw_stage = str(stage or self.details.get("stage") or "").strip()
        self.stage = raw_stage or "showcase"
        raw_hint = str(
            fix_hint
            or self.details.get("fix_hint")
            or ""
        ).strip()
        self.fix_hint = raw_hint or _default_fix_hint(self.code)
        super().__init__(f"{self.code}: {self.message}")

    def to_dict(self) -> dict[str, str]:
        return {
            "stage": self.stage,
            "error_code": self.error_code,
            "message": self.message,
            "fix_hint": self.fix_hint,
        }


def _write_json_atomic(path: Path, payload: Any) -> Path:
    return fixtures._write_json_atomic(path, payload)


def _write_text_atomic(path: Path, content: str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
    try:
        temporary.write_text(content, encoding="utf-8", newline="\n")
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def find_melt() -> Any:
    from vf_core.melt import find_melt as _find_melt

    return _find_melt()


def extract_thumbnail_candidates(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from vf_core.qa_sheet import (
        extract_thumbnail_candidates as _extract_thumbnail_candidates,
    )

    return _extract_thumbnail_candidates(*args, **kwargs)


def generate_qa_contact_sheet(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from vf_core.qa_sheet import (
        generate_qa_contact_sheet as _generate_qa_contact_sheet,
    )

    return _generate_qa_contact_sheet(*args, **kwargs)


def build_project_dashboard_html(
    output_dir: Path,
    *,
    job_state_path: Path | None = None,
) -> Path:
    from vf_core.workspace import (
        build_project_dashboard_html as _build_project_dashboard_html,
    )

    return _build_project_dashboard_html(
        output_dir,
        job_state_path=job_state_path,
    )


def build_youtube_upload_md(
    output_dir: Path,
    *,
    job_state_path: Path | None = None,
) -> Path:
    from vf_core.workspace import (
        build_youtube_upload_md as _build_youtube_upload_md,
    )

    return _build_youtube_upload_md(
        output_dir,
        job_state_path=job_state_path,
    )


def _structured_worker_runner(
    command: Sequence[str],
    *,
    cwd: Path | None = None,
    timeout_sec: float = 600.0,
    env_extra: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Preserve structured JSON error codes from ``vf-decupp protocol-run``.

    The CLI exits with code 1 for a failed ``DecupResult`` while still printing
    the structured JSON on stdout. Reading that JSON is required so the
    showcase can distinguish ``aligner_unavailable`` from real failures.
    """
    command_list = [str(part) for part in command]
    if (
        not any(
            token in {"vf-decup", "vf-decupp"}
            for token in command_list
        )
        or "protocol-run" not in command_list
    ):
        from vf_core.cli_bridge import run_worker_json

        return run_worker_json(
            command_list,
            cwd=Path(cwd) if cwd is not None else None,
            timeout_sec=float(timeout_sec),
            env_extra=dict(env_extra) if env_extra else None,
        )
    from vf_core.cli_bridge import WorkerBridgeError

    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8:replace"
    if env_extra:
        env.update({str(key): str(value) for key, value in env_extra.items()})
    try:
        completed = subprocess.run(
            command_list,
            cwd=str(cwd) if cwd is not None else None,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=float(timeout_sec),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raw_stderr = exc.stderr
        stderr_tail = (
            raw_stderr.decode("utf-8", errors="replace")
            if isinstance(raw_stderr, bytes)
            else str(raw_stderr or "")
        )[-2000:]
        raise WorkerBridgeError(
            "worker_timeout",
            returncode=None,
            stderr_tail=stderr_tail,
        ) from exc
    except OSError as exc:
        raise WorkerBridgeError(
            "worker_launch_failed",
            returncode=None,
            stderr_tail=str(exc),
        ) from exc
    stderr_tail = (completed.stderr or "")[-2000:]
    try:
        payload = json.loads(completed.stdout or "")
    except (json.JSONDecodeError, TypeError):
        payload = None
    if isinstance(payload, dict):
        if completed.returncode == 0:
            return payload
        if payload.get("ok") is False and str(
            payload.get("error_code") or ""
        ).strip():
            return payload
    if completed.returncode != 0:
        raise WorkerBridgeError(
            "worker_failed",
            returncode=completed.returncode,
            stderr_tail=stderr_tail,
        )
    raise WorkerBridgeError(
        "invalid_worker_json",
        returncode=completed.returncode,
        stderr_tail=stderr_tail,
    )


def _decup_failure(report: Any) -> tuple[str, str]:
    errors = list(getattr(report, "errors", []) or [])
    first = (
        errors[0]
        if errors and isinstance(errors[0], Mapping)
        else {}
    )
    code = str(first.get("code") or "decup_failed")
    message = str(first.get("message") or "decup stage failed")
    if code != "aligner_unavailable":
        details = " ".join(
            str(first.get(key) or "")
            for key in ("message", "stderr_tail")
        )
        if "aligner_unavailable" in details:
            code = "aligner_unavailable"
    return code, message


def _decup_failure_details(report: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    errors = list(getattr(report, "errors", []) or [])
    first = (
        errors[0]
        if errors and isinstance(errors[0], Mapping)
        else {}
    )
    details: dict[str, Any] = {}
    raw_details = first.get("details")
    if isinstance(raw_details, Mapping):
        details.update(dict(raw_details))
    for key in (
        "review_summary",
        "blocking_reasons",
        "plan_path",
        "verify_report_path",
        "verify_script_path",
        "dead_silences_count",
        "residual_repetitions_count",
        "heard_repetitions_count",
        "destructive_warnings_count",
        "top_pending_clips",
    ):
        if key in first and key not in details:
            details[key] = first[key]
    review: dict[str, Any] = {}
    raw_review = details.get("review_summary")
    if isinstance(raw_review, Mapping):
        review = dict(raw_review)
    elif any(
        key in details
        for key in (
            "blocking_reasons",
            "residual_repetitions_count",
            "heard_repetitions_count",
            "artifacts",
        )
    ):
        review = dict(details)
    return details, review


def _read_json_object_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return dict(payload) if isinstance(payload, Mapping) else {}


def _top_pending_clips_from_plan(
    plan_payload: Mapping[str, Any],
    limit: int = 5,
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add(clip_id: object, reason: str) -> None:
        if len(entries) >= limit or clip_id is None:
            return
        key = str(clip_id)
        if key in seen:
            return
        seen.add(key)
        entries.append({"clip_id": clip_id, "reason": reason})

    for item in plan_payload.get("residual_repetitions") or []:
        if not isinstance(item, Mapping):
            continue
        sentence_ids = item.get("sentence_ids")
        clip_id = (
            sentence_ids[0]
            if isinstance(sentence_ids, list) and sentence_ids
            else None
        )
        _add(clip_id, str(item.get("kind") or "residual_repetition"))
        if len(entries) >= limit:
            break
    for item in plan_payload.get("destructive_drop_warnings") or []:
        if not isinstance(item, Mapping):
            continue
        _add(
            item.get("clip_id"),
            str(item.get("reason") or "destructive_drop_unconfirmed"),
        )
        if len(entries) >= limit:
            break
    for item in plan_payload.get("pending_heard_repetitions") or []:
        if not isinstance(item, Mapping):
            continue
        clip_ids = item.get("clip_ids")
        clip_id = (
            clip_ids[0]
            if isinstance(clip_ids, list) and clip_ids
            else None
        )
        _add(clip_id, str(item.get("kind") or "verify_heard_repetition"))
        if len(entries) >= limit:
            break
    return entries[:limit]


def _review_summary_from_work_dir(work_dir: Path) -> dict[str, Any]:
    """Build the same actionable review_summary vf-cut emits for needs_review."""
    work = Path(work_dir).expanduser()
    plan_path_candidate = work / "cut_plan.json"
    verify_report_candidate = work / "verify_report.json"
    verify_script_candidate = work / "verify_script.md"
    plan = _read_json_object_safe(plan_path_candidate)
    verify = _read_json_object_safe(verify_report_candidate)
    raw_verify_summary = plan.get("verify_summary")
    verify_summary = (
        dict(raw_verify_summary)
        if isinstance(raw_verify_summary, Mapping)
        else {}
    )
    raw_blocking = plan.get("blocking_reasons")
    if isinstance(raw_blocking, list):
        blocking_reasons = [str(item) for item in raw_blocking if str(item)]
    else:
        explicit = verify.get("blocking_reasons") or verify_summary.get(
            "blocking_reasons"
        )
        blocking_reasons = (
            [str(item) for item in explicit if str(item)]
            if isinstance(explicit, list)
            else []
        )
    residual = plan.get("residual_repetitions")
    pending_heard = plan.get("pending_heard_repetitions")
    destructive = plan.get("destructive_drop_warnings")
    if isinstance(pending_heard, list):
        heard_count = len(pending_heard)
    else:
        raw_count = verify.get("heard_repetitions_count")
        if not isinstance(raw_count, (int, float)) or isinstance(raw_count, bool):
            raw_count = verify_summary.get("heard_repetitions_count")
        heard_count = (
            max(0, int(raw_count))
            if isinstance(raw_count, (int, float))
            and not isinstance(raw_count, bool)
            else len(verify.get("heard_repetitions") or [])
            if isinstance(verify.get("heard_repetitions"), list)
            else 0
        )
    plan_path = str(plan.get("plan_path") or "").strip()
    if not plan_path:
        plan_path = str(plan_path_candidate.resolve())
    verify_report_path = str(
        verify_summary.get("verify_report_path")
        or plan.get("verify_report_path")
        or verify.get("verify_report_path")
        or ""
    ).strip()
    if not verify_report_path:
        verify_report_path = str(verify_report_candidate.resolve())
    verify_script_path = str(
        verify_summary.get("verify_script_path")
        or plan.get("verify_script_path")
        or verify.get("verify_script_path")
        or ""
    ).strip()
    if not verify_script_path:
        verify_script_path = str(verify_script_candidate.resolve())
    dead_silences_count = verify.get("dead_silences_count")
    if not isinstance(dead_silences_count, (int, float)) or isinstance(
        dead_silences_count, bool
    ):
        dead_list = verify.get("dead_silences")
        dead_silences_count = len(dead_list) if isinstance(dead_list, list) else 0
    checklist = work / "review_checklist.md"
    review_checklist_path = str(
        plan.get("review_checklist_path")
        or work / "review_checklist.md"
    )
    if not str(plan.get("review_checklist_path") or "").strip():
        review_checklist_path = str(checklist.resolve())
    summary: dict[str, Any] = {
        "blocking_reasons": blocking_reasons,
        "residual_repetitions_count": (
            len(residual) if isinstance(residual, list) else 0
        ),
        "heard_repetitions_count": heard_count,
        "destructive_warnings_count": (
            len(destructive) if isinstance(destructive, list) else 0
        ),
        "dead_silences_count": max(0, int(dead_silences_count)),
        "top_pending_clips": _top_pending_clips_from_plan(plan),
        "artifacts": {
            "cut_plan_path": plan_path,
            "verify_report_path": verify_report_path,
            "verify_script_path": verify_script_path,
            "review_checklist_path": review_checklist_path,
        },
    }
    return summary


def _review_summary_from_exception(exc: BaseException) -> dict[str, Any]:
    direct = getattr(exc, "review_summary", None)
    if isinstance(direct, Mapping) and direct:
        return dict(direct)
    details = getattr(exc, "details", None)
    if isinstance(details, Mapping):
        nested = details.get("review_summary")
        if isinstance(nested, Mapping) and nested:
            return dict(nested)
        if any(
            key in details
            for key in (
                "blocking_reasons",
                "residual_repetitions_count",
                "heard_repetitions_count",
                "artifacts",
            )
        ):
            return dict(details)
    return {}


def _run_decup_with_fallback(
    *,
    studio: Any,
    decup_spec: Any,
    engine: str,
    allow_seed_fallback: bool,
    seed_fn: Callable[[], bool],
    resume: bool = False,
) -> tuple[Any, str]:
    """Run vf-decup natively first; seed only on aligner_unavailable."""
    report = (
        studio.run(decup_spec, resume=True)
        if resume
        else studio.run(decup_spec)
    )
    if getattr(report, "ok", False):
        return report, "native"
    code, message = _decup_failure(report)
    details, review = _decup_failure_details(report)
    if (
        engine == "vf_decup"
        and allow_seed_fallback
        and code == "aligner_unavailable"
    ):
        if seed_fn():
            retry = (
                studio.run(decup_spec, resume=True)
                if resume
                else studio.run(decup_spec)
            )
            if getattr(retry, "ok", False):
                return retry, "seeded_fallback_aligner_unavailable"
            retry_code, retry_message = _decup_failure(retry)
            retry_details, retry_review = _decup_failure_details(retry)
            raise ShowcaseError(
                retry_code,
                retry_message,
                stage="decup",
                details=retry_details,
                review_summary=retry_review,
            )
    raise ShowcaseError(
        code,
        message,
        stage="decup",
        details=details,
        review_summary=review,
    )


def _escape(value: Any) -> str:
    return html.escape(str(value), quote=True)


def _vault_env_extra(
    vault_data_dir: Path | str | None,
) -> dict[str, str]:
    env: dict[str, str] = {}
    raw_cache = os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
    if raw_cache:
        env["VF_STUDIO_CACHE_DIR"] = str(
            Path(raw_cache).expanduser().resolve()
        )
    max_ffmpeg = os.environ.get("VF_MAX_FFMPEG_WORKERS", "").strip()
    if max_ffmpeg:
        env["VF_MAX_FFMPEG_WORKERS"] = max_ffmpeg
    if vault_data_dir is not None and str(vault_data_dir).strip():
        resolved = Path(str(vault_data_dir)).expanduser().resolve()
        env["VF_VAULT_DATA_DIR"] = str(resolved)
    return env


_REVIEW_PATCH_TEMPLATES: dict[str, str] = {
    "vf_cut": "review_patch_template.json",
    "vf_decup": "review_discard_template.json",
}


def _normalize_review_patch_path(raw: Path | str | None) -> Path | None:
    if raw is None:
        return None
    cleaned = str(raw).strip()
    if not cleaned:
        return None
    if cleaned.startswith("@"):
        cleaned = cleaned[1:].strip()
    if not cleaned:
        return None
    path = Path(cleaned).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    else:
        path = path.resolve()
    return path


def _find_review_patch_template(
    showcase_out: Path,
    engine: str,
) -> Path | None:
    filename = _REVIEW_PATCH_TEMPLATES.get(engine, "")
    if not filename:
        return None
    engine_out = _engine_output_dir(showcase_out, engine)
    candidates = (
        engine_out / "_dados" / "intermediarios" / "decup_work" / filename,
        engine_out / "decup_work" / filename,
        showcase_out / "inputs" / engine / filename,
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _resolve_review_patches(
    *,
    showcase_out: Path,
    resume_review: bool,
    cut_review_patch: Path | str | None,
    decup_review_patch: Path | str | None,
) -> dict[str, Path | None]:
    resolved: dict[str, Path | None] = {
        "vf_cut": None,
        "vf_decup": None,
    }
    explicit = {
        "vf_cut": _normalize_review_patch_path(cut_review_patch),
        "vf_decup": _normalize_review_patch_path(decup_review_patch),
    }
    for engine, path in explicit.items():
        if path is None:
            continue
        if not path.is_file():
            raise ShowcaseError(
                "review_patch_not_found",
                f"Review patch explícito de {engine} não encontrado: {path}",
                stage="review",
            )
        resolved[engine] = path
    if resume_review:
        for engine in ("vf_cut", "vf_decup"):
            if resolved[engine] is None:
                resolved[engine] = _find_review_patch_template(
                    showcase_out,
                    engine,
                )
        if not any(path is not None for path in resolved.values()):
            raise ShowcaseError(
                "review_patch_not_found",
                "Nenhum review_patch_template.json/review_discard_template.json "
                "nem patch explícito foi encontrado para --resume-review.",
                stage="review",
                fix_hint=_SHOWCASE_FIX_HINTS["review_patch_not_found"],
            )
    return resolved


def _review_patch_work_dir(engine_out: Path) -> Path | None:
    for candidate in (
        engine_out / "_dados" / "intermediarios" / "decup_work",
        engine_out / "decup_work",
    ):
        if candidate.is_dir() and (candidate / "cut_plan.json").is_file():
            return candidate.resolve()
    return None


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _archive_showcase_review_patch(
    *,
    work_dir: Path,
    engine: str,
    patch_path: Path,
) -> tuple[str, str]:
    """Copy an applied patch atomically; never touch the original file."""
    if not patch_path.is_file():
        raise ShowcaseError(
            "review_patch_not_found",
            f"Review patch não encontrado: {patch_path}",
            stage="review",
            fix_hint=_SHOWCASE_FIX_HINTS["review_patch_not_found"],
        )
    data = patch_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    prefix = "review_patch" if engine == "vf_cut" else "review_discard"
    archive_dir = Path(work_dir) / "review_patches"
    archive_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    target = (
        archive_dir
        / f"{prefix}_{stamp}_{digest[:8]}.applied.json"
    )
    suffix = 2
    while target.exists():
        target = (
            archive_dir
            / f"{prefix}_{stamp}_{digest[:8]}_{suffix}.applied.json"
        )
        suffix += 1
    temporary = archive_dir / f".{target.name}.{uuid.uuid4().hex}.tmp"
    try:
        temporary.write_bytes(data)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)
    return str(target.resolve()), digest


def _decup_work_snapshot(work_dir: Path) -> dict[str, bytes | None]:
    snapshot: dict[str, bytes | None] = {}
    for name in ("cut_plan.json", "edited_transcript.json"):
        path = work_dir / name
        snapshot[name] = path.read_bytes() if path.is_file() else None
    return snapshot


def _restore_decup_work_snapshot(
    work_dir: Path,
    snapshot: Mapping[str, bytes | None],
) -> None:
    for name, data in snapshot.items():
        path = work_dir / name
        if data is None:
            path.unlink(missing_ok=True)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temporary.write_bytes(data)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def _decup_work_matches_exported_transcript(
    work_dir: Path,
    job_path: Path,
) -> bool:
    plan = _read_json_object_safe(work_dir / "cut_plan.json")
    plan_duration = plan.get("edited_duration_sec")
    transcript_path: Path | None = None
    loaded = _load_normalized_job_state(job_path)
    if loaded is not None:
        _job, paths = loaded
        transcript_path = paths.get("edited_transcript_path")
    durations: list[float] = []
    if isinstance(plan_duration, (int, float)) and not isinstance(
        plan_duration,
        bool,
    ):
        durations.append(float(plan_duration))
    if transcript_path is not None and transcript_path.is_file():
        transcript = _read_json_object_safe(transcript_path)
        raw_duration = transcript.get("edited_duration_sec")
        if isinstance(raw_duration, (int, float)) and not isinstance(
            raw_duration,
            bool,
        ):
            durations.append(float(raw_duration))
    if len(durations) < 2:
        return True
    return abs(durations[0] - durations[1]) <= 0.5


def _already_reviewed_engine_info(
    *,
    engine_out: Path,
    engine: str,
    engine_input: Path,
    patch_path: Path,
) -> dict[str, Any] | None:
    from vf_core.contracts import JobState, read_json_model
    from vf_core.video_cache import compute_video_fingerprint

    expected_fingerprint = ""
    try:
        if engine_input.is_file():
            expected_fingerprint = compute_video_fingerprint(engine_input)
    except Exception:  # noqa: BLE001 - fingerprint is best effort here
        expected_fingerprint = ""
    candidates: list[Path] = []
    state_dir = engine_out / "_dados" / "state"
    if state_dir.is_dir():
        candidates.extend(sorted(state_dir.glob("*_job_state.json")))
        candidates.append(state_dir / "job_state.json")
    candidates.extend(
        [engine_out / "job_state.json", engine_out / f"{engine_out.name}_job_state.json"]
    )
    seen: set[Path] = set()
    patch_sha = _sha256_file(patch_path) if patch_path.is_file() else ""
    for candidate in candidates:
        if not candidate.is_file():
            continue
        resolved_job = candidate.resolve()
        if resolved_job in seen:
            continue
        seen.add(resolved_job)
        try:
            job = read_json_model(resolved_job, JobState)
        except Exception:  # noqa: BLE001 - invalid candidate is skipped
            continue
        if _job_state_engine(job, resolved_job) != engine:
            continue
        if not _job_state_matches_source(
            resolved_job,
            job,
            engine_input,
            expected_fingerprint,
        ):
            continue
        plan_path = _plan_path_for_job_state(resolved_job)
        if plan_path is None:
            continue
        plan = _read_json_object_safe(plan_path)
        if not plan:
            continue
        status = str(plan.get("status") or "").strip().casefold()
        blocking = plan.get("blocking_reasons")
        plan_ok = (
            status
            not in {"needs_review", "needs_confirmation", "needs_cleanup"}
            and plan.get("verify_passed") is True
            and plan.get("export_blocked") is False
            and not (isinstance(blocking, list) and blocking)
        )
        existing_sha = str(plan.get("review_patch_sha256") or "").strip()
        sha_match = bool(patch_sha and existing_sha == patch_sha)
        if not (plan_ok or sha_match):
            continue
        if not _decup_work_matches_exported_transcript(
            plan_path.parent,
            resolved_job,
        ):
            continue
        raw_patch = str(plan.get("review_patch_path") or "").strip()
        resolved_patch = ""
        if raw_patch:
            patch_candidate = Path(raw_patch).expanduser()
            if not patch_candidate.is_absolute():
                patch_candidate = plan_path.parent / patch_candidate
            if patch_candidate.is_file():
                resolved_patch = str(patch_candidate.resolve())
        if not resolved_patch and patch_path.is_file():
            resolved_patch = str(patch_path.resolve())
        return {
            "job_state_path": str(resolved_job),
            "work_dir": str(plan_path.parent),
            "plan_path": str(plan_path),
            "review_patch_path": resolved_patch,
            "review_patch_sha256": existing_sha or patch_sha,
            "revision_action": "already_applied_skipped",
        }
    return None


def _apply_review_patch_for_engine(
    *,
    workspace: Path,
    engine: str,
    engine_out: Path,
    patch_path: Path,
) -> dict[str, Any]:
    work_dir = _review_patch_work_dir(engine_out)
    if work_dir is None:
        raise ShowcaseError(
            "review_patch_not_found",
            f"decup_work/cut_plan.json ausente para {engine}: "
            f"{engine_out / '_dados' / 'intermediarios' / 'decup_work'}",
            stage="review",
            fix_hint=_SHOWCASE_FIX_HINTS["review_patch_not_found"],
        )
    snapshot = _decup_work_snapshot(work_dir)
    if engine == "vf_cut":
        package = "vf-cut"
        binary = "vf-cut"
        args = [
            "plan",
            str(work_dir),
            "--review-patch",
            f"@{patch_path}",
            "--update-mode",
            "merge",
            "--no-inspect-long-gaps",
        ]
    else:
        package = "vf-decup"
        binary = "vf-decup"
        args = [
            "plan",
            str(work_dir),
            "--discard-ranges",
            f"@{patch_path}",
            "--update-mode",
            "merge",
            "--no-inspect-long-gaps",
        ]
    try:
        payload = _invoke_worker_json(
            workspace,
            package,
            binary,
            args,
            timeout=600.0,
        )
    except Exception:
        _restore_decup_work_snapshot(work_dir, snapshot)
        raise
    if payload.get("ok") is not True:
        _restore_decup_work_snapshot(work_dir, snapshot)
        code = str(
            payload.get("error_code")
            or payload.get("code")
            or "review_patch_failed"
        )
        message = str(
            payload.get("error")
            or payload.get("message")
            or code
        )
        raise ShowcaseError(
            code,
            message,
            stage="review",
            fix_hint=str(payload.get("fix_hint") or ""),
            details={"review_patch_path": str(patch_path)},
        )
    payload_patch_raw = str(payload.get("review_patch_path") or "").strip()
    payload_patch = (
        Path(payload_patch_raw).expanduser().resolve()
        if payload_patch_raw
        else None
    )
    review_archive_dir = (work_dir / "review_patches").resolve()
    reusable_archive = (
        engine == "vf_cut"
        and payload_patch is not None
        and payload_patch.is_file()
        and review_archive_dir in payload_patch.parents
    )
    if reusable_archive and payload_patch is not None:
        immutable_path = str(payload_patch)
        digest = str(payload.get("review_patch_sha256") or "") or _sha256_file(
            payload_patch
        )
        if payload.get("review_patch_sha256") != digest:
            payload["review_patch_sha256"] = digest
    else:
        immutable_path, digest = _archive_showcase_review_patch(
            work_dir=work_dir,
            engine=engine,
            patch_path=patch_path,
        )
    return {
        "engine": engine,
        "ok": True,
        "work_dir": str(work_dir),
        "review_patch_path": immutable_path,
        "review_patch_sha256": digest,
        "revision_origin": str(
            payload.get("revision_origin") or "review_patch"
        ),
        "revision_action": "applied",
        "applied_discard_ranges": (
            payload.get("applied_discard_ranges")
            if isinstance(payload.get("applied_discard_ranges"), list)
            else []
        ),
    }


def _run_worker_json(
    workspace: Path,
    package: str,
    binary: str,
    args: Sequence[str],
    *,
    timeout: float = 600.0,
    env_extra: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    command = [
        "uv",
        "run",
        "--project",
        str(workspace / "packages" / package),
        binary,
        *args,
    ]
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8:replace"
    if env_extra:
        env.update({str(key): str(value) for key, value in env_extra.items()})
    try:
        completed = subprocess.run(
            command,
            cwd=str(workspace),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ShowcaseError(
            "worker_timeout",
            f"{binary}: timeout após {timeout}s",
            stage="worker",
        ) from exc
    except OSError as exc:
        raise ShowcaseError(
            "worker_launch_failed",
            f"{binary}: {exc}",
            stage="worker",
        ) from exc
    payload: Any = None
    try:
        payload = fixtures._extract_json(completed.stdout)
    except fixtures.FixtureError:
        payload = None
    if isinstance(payload, dict):
        error_code = str(payload.get("error_code") or "").strip()
        if completed.returncode == 0:
            return payload
        if payload.get("ok") is False and error_code:
            payload.setdefault(
                "fix_hint",
                str(
                    payload.get("fix_hint")
                    or _default_fix_hint(error_code)
                ),
            )
            return payload
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise ShowcaseError(
            "worker_failed",
            f"{binary}: exit {completed.returncode}: {detail[-800:]}",
            stage=str(
                payload.get("stage") if isinstance(payload, dict) else ""
            ),
            fix_hint=str(
                payload.get("fix_hint") if isinstance(payload, dict) else ""
            ),
        )
    if not isinstance(payload, dict):
        raise ShowcaseError(
            "invalid_worker_response",
            f"{binary}: não é objeto",
            stage="worker",
        )
    return payload


def _invoke_worker_json(
    workspace: Path,
    package: str,
    binary: str,
    args: Sequence[str],
    *,
    timeout: float = 600.0,
    vault_data_dir: Path | str | None = None,
) -> dict[str, Any]:
    env_extra = _vault_env_extra(vault_data_dir)
    if not env_extra:
        return _run_worker_json(
            workspace,
            package,
            binary,
            args,
            timeout=timeout,
        )
    try:
        signature = inspect.signature(_run_worker_json)
    except (TypeError, ValueError):
        signature = None
    accepts_env_extra = signature is None or (
        "env_extra" in signature.parameters
        or any(
            parameter.kind == inspect.Parameter.VAR_KEYWORD
            for parameter in signature.parameters.values()
        )
    )
    if accepts_env_extra:
        return _run_worker_json(
            workspace,
            package,
            binary,
            args,
            timeout=timeout,
            env_extra=env_extra,
        )
    previous = {key: os.environ.get(key) for key in env_extra}
    os.environ.update(env_extra)
    try:
        return _run_worker_json(
            workspace,
            package,
            binary,
            args,
            timeout=timeout,
        )
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


_INPUT_HARDLINK_LOCK = threading.Lock()


def _hardlink_or_copy(source: Path, destination: Path) -> Path:
    """Hardlink an input once; fall back to a direct read-only source reference."""
    source_resolved = Path(source).expanduser().resolve()
    with _INPUT_HARDLINK_LOCK:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            try:
                if os.path.samefile(source_resolved, destination):
                    return destination.resolve()
            except OSError:
                pass
            destination.unlink()
        try:
            os.link(source_resolved, destination)
            return destination.resolve()
        except OSError:
            try:
                if destination.exists() and os.path.samefile(
                    source_resolved,
                    destination,
                ):
                    return destination.resolve()
            except OSError:
                pass
            destination.unlink(missing_ok=True)
            return source_resolved


def _probe_duration(video: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if ffprobe is None:
        return 0.0
    completed = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(video),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    try:
        return max(0.0, float(completed.stdout.strip()))
    except ValueError:
        return 0.0


def _read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def _find_user_video(target: Path) -> Path | None:
    if not target.is_dir():
        return None
    candidates: list[Path] = []
    for child in sorted(target.iterdir()):
        if child.name in _SKIP_USER_DIRS or child.name.startswith("_"):
            continue
        if child.is_file() and child.suffix.lower() in _MEDIA_EXTENSIONS:
            candidates.append(child)
    return candidates[0] if candidates else None


def _seed_vf_decup_work(
    *,
    vf_cut_work: Path,
    vf_decup_work: Path,
    vf_decup_video: Path,
) -> bool:
    """Create a valid vf_decup cached-analysis workdir from vf-cut output.

    This lets the real ``vf-decup`` planner/export run offline even when the
    optional MMS aligner extra is not installed in the showcase machine.
    """
    src = Path(vf_cut_work)
    required = (
        src / "media.json",
        src / "analysis.json",
        src / "analysis_16k.wav",
        src / "rms_10ms.npy",
        src / "transcript.json",
        src / "clips.json",
    )
    if not all(path.is_file() for path in required):
        return False
    dst = Path(vf_decup_work)
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for name in (
        "media.json",
        "analysis.json",
        "analysis_16k.wav",
        "rms_10ms.npy",
    ):
        shutil.copyfile(src / name, dst / name)
    shutil.copyfile(src / "rms_10ms.npy", dst / "hf_rms_10ms.npy")
    video = Path(vf_decup_video).resolve()
    stat = video.stat()
    transcript = _read_json(src / "transcript.json")
    media = _read_json(src / "media.json")
    media["path"] = str(video)
    media.setdefault("is_vfr", False)
    media.setdefault("r_frame_rate", "")
    media.setdefault("avg_frame_rate", "")
    _write_json_atomic(dst / "media.json", media)
    source_manifest = _read_json(src / "manifest.json")
    analysis = _read_json(src / "analysis.json")
    analysis.update(
        {
            "source_path": str(video),
            "source_size": stat.st_size,
            "source_mtime_ns": stat.st_mtime_ns,
            "wav_path": str((dst / "analysis_16k.wav").resolve()),
            "rms_path": str((dst / "rms_10ms.npy").resolve()),
            "hf_rms_path": str((dst / "hf_rms_10ms.npy").resolve()),
            "norm_version": "v6_mem_kweighted_16lufs",
            "version": "0.5.0",
        }
    )
    _write_json_atomic(dst / "analysis.json", analysis)

    def _fold(text: str) -> str:
        normalized = unicodedata.normalize("NFKD", str(text).casefold())
        return "".join(
            character
            for character in normalized
            if not unicodedata.combining(character)
        )

    import re

    clips_out: list[dict[str, Any]] = []
    word_nodes: list[dict[str, Any]] = []
    word_id = 0
    for clip in transcript.get("clips", []):
        if not isinstance(clip, dict):
            continue
        new_words: list[dict[str, Any]] = []
        for index, raw_word in enumerate(clip.get("words") or []):
            if not isinstance(raw_word, dict):
                continue
            raw_text = str(raw_word.get("text") or "")
            norm_text = "".join(re.findall(r"[a-z0-9]+", _fold(raw_text))) or "x"
            start = int(
                raw_word.get("start_sample") or clip.get("start_sample") or 0
            )
            end = max(
                start + 1,
                int(raw_word.get("end_sample") or start + 1),
            )
            probability = raw_word.get("probability", 1.0)
            new_words.append(
                {
                    "index": index,
                    "text": raw_text,
                    "start_sample": start,
                    "end_sample": end,
                    "probability": probability,
                    "low_confidence": bool(raw_word.get("low_confidence", False)),
                }
            )
            word_nodes.append(
                {
                    "word_id": word_id,
                    "clip_id": int(clip.get("clip_id") or 0),
                    "index_in_clip": index,
                    "text": raw_text,
                    "norm_text": norm_text,
                    "phonetic_start_sample": start,
                    "phonetic_end_sample": end,
                    "acoustic_start_sample": start,
                    "acoustic_end_sample": end,
                    "asr_prob": probability,
                    "align_score": 0.95,
                    "align_source": "whisper_fallback",
                    "is_sentence_end": bool(
                        re.search(r"[.!?][\"')\]]*$", raw_text.strip())
                    ),
                    "flags": [],
                    "dropped": False,
                    "drop_reason": None,
                }
            )
            word_id += 1
        clips_out.append(
            {
                "clip_id": int(clip.get("clip_id") or 0),
                "kind": str(clip.get("kind") or "speech"),
                "start_sample": int(clip.get("start_sample") or 0),
                "end_sample": int(clip.get("end_sample") or 1),
                "peak_db": float(clip.get("peak_db", -20.0) or -20.0),
                "text": str(clip.get("text") or ""),
                "flags": list(clip.get("flags") or []),
                "words": new_words,
                "retake_group": clip.get("retake_group"),
                "no_speech_prob": float(clip.get("no_speech_prob", 0.0) or 0.0),
                "vad_speech_prob": float(clip.get("vad_speech_prob", 1.0) or 1.0),
                "protected_left": False,
                "protected_right": False,
                "trimmed_left": False,
                "trimmed_right": False,
            }
        )
    graph = {
        "version": "0.5",
        "sample_rate": 48000,
        "duration_samples": int(
            round(float(transcript.get("duration_sec") or 0.0) * 48000)
        ),
        "noise_floor_db": -60.0,
        "hf_noise_floor_db": -70.0,
        "words": word_nodes,
        "clips": clips_out,
    }
    _write_json_atomic(dst / "word_graph.json", graph)
    transcript["norm_version"] = "v6_mem_kweighted_16lufs"
    transcript["aligner_error"] = None
    transcript["word_graph_path"] = str((dst / "word_graph.json").resolve())
    transcript["hotwords_used"] = source_manifest.get("hotwords_used")
    transcript["prompt_sha256"] = source_manifest.get(
        "prompt_sha256",
        hashlib.sha256(b"\0").hexdigest(),
    )
    _write_json_atomic(dst / "transcript.json", transcript)
    _write_json_atomic(dst / "clips.json", {"version": "3.3", "clips": clips_out})
    manifest = {
        "version": "0.5.0",
        "source_path": str(video),
        "source_mtime_ns": stat.st_mtime_ns,
        "source_size": stat.st_size,
        "language": "pt",
        "model_size": "large-v3",
        "model_used": "large-v3",
        "device": "cpu",
        "device_used": "cpu",
        "device_requested": "cpu",
        "cuda_fallback_reason": None,
        "compute_type": "int8",
        "analysis_json": str((dst / "analysis.json").resolve()),
        "min_silence_ms": 220,
        "silence_threshold_db": None,
        "non_speech_min_sec": 1.2,
        "non_speech_min_db": -24.0,
        "vad_threshold": 0.3,
        "asr_backend": "faster_whisper",
        "hotwords_used": source_manifest.get("hotwords_used"),
        "initial_prompt": source_manifest.get("initial_prompt", ""),
        "prompt_sha256": source_manifest.get(
            "prompt_sha256",
            hashlib.sha256(b"\0").hexdigest(),
        ),
        "norm_version": "v6_mem_kweighted_16lufs",
        "input_lufs": float(analysis.get("input_lufs", -16.0) or -16.0),
        "applied_gain_db": float(analysis.get("applied_gain_db", 0.0) or 0.0),
        "output_lufs": float(analysis.get("output_lufs", -16.0) or -16.0),
    }
    _write_json_atomic(dst / "manifest.json", manifest)
    return True


def _engine_output_dir(showcase_out: Path, engine: str) -> Path:
    return showcase_out / ("vf_cut" if engine == "vf_cut" else "vf_decup")


def _engine_inputs(
    workspace: Path,
    *,
    engine: str,
    a_roll: Path,
    b_roll_source: Path,
    stem: str,
    include_b_roll_source: bool = True,
) -> list[Any]:
    from vf_core.contracts import MediaInputSpec

    input_dir = workspace / "showcase_out" / "inputs" / engine
    engine_input = _hardlink_or_copy(
        a_roll,
        input_dir / f"{stem}_{engine}{a_roll.suffix or '.mp4'}",
    )
    inputs: list[Any] = [
        MediaInputSpec(
            path=str(engine_input),
            role="a_roll",
            label="a_roll",
        ),
    ]
    if include_b_roll_source:
        inputs.append(
            MediaInputSpec(
                path=str(b_roll_source.resolve()),
                role="b_roll_source",
                label="broll_pool",
                start_sec=0.0,
                end_sec=3.0,
            )
        )
    return inputs


def _obj_get(source: Any, key: str, default: Any = None) -> Any:
    if isinstance(source, Mapping):
        return source.get(key, default)
    return getattr(source, key, default)


def _as_float(value: Any, default: float = 0.0) -> float:
    if isinstance(value, bool) or value is None:
        return default
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if result == result else default


def _high_retention_sentences(transcript: Any) -> list[tuple[float, float, str]]:
    raw = _obj_get(transcript, "sentences", None)
    if raw is None and isinstance(transcript, Sequence) and not isinstance(
        transcript, (str, bytes)
    ):
        raw = transcript
    sentences: list[tuple[float, float, str]] = []
    for item in raw or []:
        start = _obj_get(item, "edited_start_sec", None)
        if start is None:
            start = _obj_get(item, "start_sec", _obj_get(item, "start", None))
        end = _obj_get(item, "edited_end_sec", None)
        if end is None:
            end = _obj_get(item, "end_sec", _obj_get(item, "end", None))
        if start is None or end is None:
            continue
        start_value = _as_float(start, -1.0)
        end_value = _as_float(end, -1.0)
        if start_value < 0.0 or end_value <= start_value:
            continue
        text = str(_obj_get(item, "text", "") or "").strip()
        if not text:
            words = _obj_get(item, "words", []) or []
            parts: list[str] = []
            for word in words:
                if isinstance(word, Mapping):
                    token = str(word.get("word") or word.get("text") or "")
                else:
                    token = str(getattr(word, "word", "") or "")
                if token.strip():
                    parts.append(token.strip())
            text = " ".join(parts)
        sentences.append((start_value, end_value, text))
    sentences.sort(key=lambda item: (item[0], item[1]))
    return sentences


def _high_retention_duration(transcript: Any, sentences: Sequence[Any]) -> float:
    raw = _obj_get(transcript, "edited_duration_sec", None)
    duration = _as_float(raw, 0.0)
    if duration <= 0:
        duration = _as_float(_obj_get(transcript, "duration_sec", 0.0), 0.0)
    if duration <= 0 and sentences:
        duration = max(float(item[1]) for item in sentences)
    return duration


def _short_text_excerpt(text: str, max_words: int = 4) -> str:
    tokens = [
        token.strip(".,;:!?()[]{}\"'")
        for token in re.split(r"\s+", str(text or "").strip())
    ]
    cleaned = [token for token in tokens if token]
    if not cleaned:
        return "VideoFlow"
    return " ".join(cleaned[: max(1, int(max_words))])[:48]


def _scene_window_windows(scene_map: Any, duration: float) -> list[tuple[float, float]]:
    segments = _obj_get(scene_map, "segments", []) if scene_map is not None else []
    windows: list[tuple[float, float]] = []
    for segment in segments or []:
        if not bool(_obj_get(segment, "is_screen_recording", False)):
            continue
        start = max(0.0, _as_float(_obj_get(segment, "start_sec", 0.0), 0.0))
        end = min(duration, _as_float(_obj_get(segment, "end_sec", 0.0), 0.0))
        if end > start:
            windows.append((start, end))
    return _merge_intervals(windows)


def _overlaps_windows(
    start: float,
    end: float,
    windows: Sequence[tuple[float, float]],
) -> bool:
    return any(
        start < win_end - 1e-9 and end > win_start + 1e-9
        for win_start, win_end in windows
    )


def _window_screen_overlap(
    start: float,
    end: float,
    windows: Sequence[tuple[float, float]],
) -> float:
    total = 0.0
    for win_start, win_end in windows:
        overlap = min(end, win_end) - max(start, win_start)
        if overlap > 0:
            total += overlap
    return total


def _default_vault_enum() -> Any:
    from vf_core.contracts import VaultEnumCatalog

    return VaultEnumCatalog.model_validate(
        {
            "schema_version": 1,
            "tags_by_type": {
                "video": ["tema:tech", "tipo:video", "orient:landscape"],
                "image": ["tema:tech", "tipo:image", "orient:landscape"],
                "sfx": ["sfx:whoosh", "sfx:pop", "sfx:click", "sfx:impact"],
                "music": ["music:tech", "music:ambient"],
            },
            "labels": [],
            "audio_ids": {
                "sfx": ["1:Pop", "2:Whoosh", "3:Click", "5:Impact"],
                "music": ["9:Tech Pulse", "10:Ambient Bed"],
            },
            "updated_at_utc": "2026-01-01T00:00:00+00:00",
        }
    )


def _enum_audio_records(
    vault_enum: Any,
    media_type: str,
) -> list[dict[str, Any]]:
    audio_ids = _obj_get(vault_enum, "audio_ids", {}) or {}
    raw_items = audio_ids.get(media_type) if isinstance(audio_ids, Mapping) else None
    records: list[dict[str, Any]] = []
    for raw in raw_items or []:
        text = str(raw).strip()
        id_part, _sep, title = text.partition(":")
        if not id_part.isdigit():
            continue
        asset_id = int(id_part)
        if asset_id <= 0:
            continue
        lowered = (title or "").casefold()
        category = (
            "pop"
            if "pop" in lowered
            else "impact"
            if "impact" in lowered or "hit" in lowered
            else "click"
            if "click" in lowered
            else "whoosh"
            if "whoosh" in lowered
            else "ambient"
        )
        records.append(
            {
                "id": asset_id,
                "asset_id": asset_id,
                "title": title or f"{media_type.title()} {asset_id}",
                "tags": [f"sfx:{category}"]
                if media_type == "sfx"
                else [f"music:{category}", "tipo:music"],
            }
        )
    return records


def _normalize_vault_records(raw: Any) -> list[dict[str, Any]]:
    if raw is None:
        return []
    if isinstance(raw, Mapping):
        return [dict(item) for item in [raw]]
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        return [dict(item) for item in raw if isinstance(item, Mapping)]
    return []


def _record_kind(item: Mapping[str, Any], default: str) -> str:
    raw = str(
        item.get("kind")
        or item.get("media_type")
        or item.get("type")
        or default
    ).strip().casefold()
    if raw in {"video", "image", "sfx", "music"}:
        return raw
    if "photo" in raw or "image" in raw:
        return "image"
    if "sound" in raw or raw == "hit":
        return "sfx"
    if "audio" in raw or "song" in raw:
        return "music"
    return default


def _normalize_asset_record(
    item: Any,
    *,
    media_type: str,
    fallback_index: int,
) -> dict[str, Any] | None:
    if not isinstance(item, Mapping):
        return None
    raw_id = item.get("id", item.get("asset_id", item.get("vault_asset_id")))
    try:
        asset_id = int(raw_id) if raw_id is not None and not isinstance(raw_id, bool) else 0
    except (TypeError, ValueError):
        asset_id = 0
    if asset_id <= 0:
        asset_id = fallback_index + 1
    if _record_kind(item, media_type) != media_type:
        return None
    tags = [
        str(tag)
        for tag in (item.get("tags") or [])
        if str(tag).strip()
    ]
    if str(item.get("required_tag") or "").strip():
        required = str(item["required_tag"]).strip()
        if required not in tags:
            tags.append(required)
    return {
        **dict(item),
        "id": asset_id,
        "asset_id": asset_id,
        "title": str(item.get("title") or f"{media_type.title()} {asset_id}"),
        "tags": tags,
        "required_tag": str(item.get("required_tag") or ""),
    }


def _pick_allowed_tag(
    record: Mapping[str, Any],
    vault_enum: Any,
    media_types: Sequence[str],
    fallback: str,
) -> str:
    tags_by_type = _obj_get(vault_enum, "tags_by_type", {}) or {}
    allowed: set[str] = set()
    for media_type in media_types:
        raw_tags = tags_by_type.get(media_type) if isinstance(tags_by_type, Mapping) else []
        allowed.update(str(tag) for tag in (raw_tags or []))
    explicit = str(record.get("required_tag") or "")
    if explicit and explicit in allowed:
        return explicit
    for tag in record.get("tags") or []:
        text = str(tag)
        if text in allowed:
            return text
    if fallback in allowed:
        return fallback
    return sorted(allowed)[0] if allowed else ""


def _collect_high_retention_vault_assets(
    vault_assets: Any,
    vault_info: Any,
    vault_enum: Any,
) -> dict[str, list[dict[str, Any]]]:
    source_maps = [item for item in (vault_assets, vault_info) if isinstance(item, Mapping)]
    extra_sequences = [
        item
        for item in (vault_assets, vault_info)
        if isinstance(item, Sequence) and not isinstance(item, (str, bytes))
    ]
    videos: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    sfx: list[dict[str, Any]] = []
    music: list[dict[str, Any]] = []
    for source in source_maps:
        for key, target, media_type in (
            ("videos", videos, "video"),
            ("images", images, "image"),
            ("sfx_items", sfx, "sfx"),
            ("music_items", music, "music"),
            ("music_beds", music, "music"),
        ):
            raw_value = source.get(key)
            for index, item in enumerate(_normalize_vault_records(raw_value)):
                normalized = _normalize_asset_record(
                    item,
                    media_type=media_type,
                    fallback_index=index,
                )
                if normalized is not None:
                    target.append(normalized)
        for key, target, media_type in (
            ("video", videos, "video"),
            ("image", images, "image"),
            ("music", music, "music"),
        ):
            raw_value = source.get(key)
            if isinstance(raw_value, Sequence) and not isinstance(raw_value, (str, bytes)):
                for index, item in enumerate(_normalize_vault_records(raw_value)):
                    normalized = _normalize_asset_record(
                        item,
                        media_type=media_type,
                        fallback_index=index,
                    )
                    if normalized is not None:
                        target.append(normalized)
            elif isinstance(raw_value, Mapping):
                normalized = _normalize_asset_record(
                    raw_value,
                    media_type=media_type,
                    fallback_index=0,
                )
                if normalized is not None:
                    target.append(normalized)
        sfx_map = source.get("sfx")
        if isinstance(sfx_map, Mapping):
            for index, item in enumerate(sfx_map.values()):
                normalized = _normalize_asset_record(
                    item,
                    media_type="sfx",
                    fallback_index=index,
                )
                if normalized is not None:
                    sfx.append(normalized)
    for sequence in extra_sequences:
        for index, item in enumerate(sequence):
            if not isinstance(item, Mapping):
                continue
            kind = _record_kind(item, "video")
            normalized = _normalize_asset_record(
                item,
                media_type=kind,
                fallback_index=index,
            )
            if normalized is None:
                continue
            {"video": videos, "image": images, "sfx": sfx, "music": music}[
                kind
            ].append(normalized)
    def _dedupe(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        seen: set[int] = set()
        for item in records:
            asset_id = int(item.get("id") or 0)
            if asset_id <= 0 or asset_id in seen:
                continue
            seen.add(asset_id)
            result.append(dict(item))
        return result
    videos = _dedupe(videos)
    images = _dedupe(images)
    sfx = _dedupe(sfx)
    music = _dedupe(music)
    enum_videos = _enum_audio_records(vault_enum, "video")
    enum_images = _enum_audio_records(vault_enum, "image")
    enum_sfx = _enum_audio_records(vault_enum, "sfx")
    enum_music = _enum_audio_records(vault_enum, "music")
    if enum_videos:
        videos = enum_videos
    if enum_images:
        images = enum_images
    if not sfx:
        sfx = enum_sfx
    if not music:
        music = enum_music
    if not videos and not enum_videos:
        videos = [
            {
                "id": 13,
                "asset_id": 13,
                "title": "Vault Video 1",
                "tags": ["tema:tech", "tipo:video"],
                "required_tag": "tema:tech",
            }
        ]
    if not images and not enum_images:
        images = [
            {
                "id": 23,
                "asset_id": 23,
                "title": "Vault Image 1",
                "tags": ["tema:tech", "tipo:image"],
                "required_tag": "tema:tech",
            }
        ]
    return {
        "videos": videos,
        "images": images,
        "sfx": sfx,
        "music": music,
    }


def _showcase_recipe_requires_real_dark_broll(recipe: Any) -> bool:
    if recipe is None:
        return False
    if bool(getattr(recipe, "hide_v1", False)):
        return True
    if (
        str(getattr(recipe, "video_kind", "") or "").strip().lower()
        == "dark_faceless"
    ):
        return True
    if (
        str(getattr(recipe, "broll_coverage_mode", "") or "").strip().lower()
        == "full_cover"
    ):
        return True
    target = getattr(recipe, "broll_coverage_target", None)
    try:
        if target is not None and float(target[0]) >= 0.99:
            return True
    except (TypeError, ValueError, IndexError):
        pass
    return False


def _seed_showcase_vault_diversity(
    *,
    workspace: Path,
    vault_data_dir: Path,
    vault_info: dict[str, Any],
    seed_count: int = 16,
) -> dict[str, Any]:
    """Seed distinct sliceable videos and editorial images into the local Vault.

    Fixtures ship compact base assets; long showcases need enough unique local
    media to fill every alternating B-roll slot without unnecessary external
    fallback. Assets are generated deterministically, ingested in one atomic
    Vault batch, and reflected back into ``vault_info`` for explicit plans.
    """
    import sqlite3

    data_dir = Path(vault_data_dir).expanduser()
    db_path = data_dir / "broll.db"
    if not db_path.is_file():
        return vault_info
    seed_dir = data_dir / "generated_broll"
    seed_dir.mkdir(parents=True, exist_ok=True)
    existing_paths: set[str] = set()
    try:
        with sqlite3.connect(
            f"file:{db_path.as_posix()}?mode=ro",
            uri=True,
        ) as connection:
            existing_paths = {
                str(Path(str(row[0])).expanduser())
                for row in connection.execute(
                    "SELECT file_path FROM assets"
                ).fetchall()
                if row and row[0]
            }
    except sqlite3.Error:
        existing_paths = set()
    ffmpeg = ""
    video_paths: list[Path] = []
    image_paths: list[Path] = []
    backgrounds = (
        "#0f172a",
        "#1e1b4b",
        "#052e16",
        "#3b0764",
        "#422006",
        "#172554",
        "#4a044e",
        "#0c4a6e",
    )
    accents = (
        "#38bdf8",
        "#f472b6",
        "#4ade80",
        "#c084fc",
        "#fbbf24",
        "#60a5fa",
        "#e879f9",
        "#2dd4bf",
    )
    shapes = ("circles", "bars", "grid")
    count = max(0, int(seed_count))
    for index in range(1, count + 1):
        image_path = seed_dir / f"seed_broll_photo_{index:02d}.png"
        if not image_path.is_file():
            try:
                fixtures._create_labeled_png(
                    image_path,
                    label=f"SEED PHOTO {index:02d}",
                    subtitle="Showcase editorial B-roll",
                    background=backgrounds[(index - 1) % len(backgrounds)],
                    accent=accents[(index - 1) % len(accents)],
                    shape=shapes[(index - 1) % len(shapes)],
                    width=1280,
                    height=720,
                )
            except Exception as exc:  # noqa: BLE001 - fallback to base seed
                raise ShowcaseError(
                    "vault_seed_image_failed",
                    f"{image_path.name}: {type(exc).__name__}: {exc}",
                    stage="fixtures",
                ) from exc
        image_paths.append(image_path)
        video_path = seed_dir / f"seed_broll_video_{index:02d}.mp4"
        if not video_path.is_file():
            if not ffmpeg:
                ffmpeg = fixtures._require_tool("ffmpeg")
            duration = 8.6 + ((index - 1) % 5) * 0.2
            completed = subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    (
                        "testsrc2=size=640x360:rate=15:"
                        f"duration={duration:.3f}"
                    ),
                    "-vf",
                    f"hue=h={((index - 1) * 23) % 360}:s=1",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-pix_fmt",
                    "yuv420p",
                    str(video_path),
                ],
                capture_output=True,
                check=False,
                timeout=60.0,
            )
            if completed.returncode != 0 or not video_path.is_file():
                raise ShowcaseError(
                    "vault_seed_video_failed",
                    f"{video_path.name}: {completed.stderr[-300:]!r}",
                    stage="fixtures",
                )
        video_paths.append(video_path)
    media_tags = [
        "orient:landscape",
        "tema:tech",
        "tema:editorial",
        "uso:broll",
        "tipo:synthetic",
    ]
    requests_payload: list[dict[str, Any]] = []
    for index, image_path in enumerate(image_paths, start=1):
        if str(image_path) in existing_paths:
            continue
        requests_payload.append(
            {
                "file_path": str(image_path.resolve()),
                "media_type": "image",
                "source_type": "synthetic",
                "status": "approved",
                "title": f"Showcase Seed Photo {index:02d}",
                "description": (
                    "editorial technology showcase photo b-roll "
                    "office computer studio data business desk laptop "
                    "notebook coffee code city nature person working modern"
                ),
                "creator": "VideoFlow Studio",
                "license": "local_curated",
                "width": 1280,
                "height": 720,
                "duration_sec": 5.0,
                "tags": [*media_tags, "tipo:image"],
            }
        )
    for index, video_path in enumerate(video_paths, start=1):
        if str(video_path) in existing_paths:
            continue
        requests_payload.append(
            {
                "file_path": str(video_path.resolve()),
                "media_type": "video",
                "source_type": "synthetic",
                "status": "approved",
                "title": f"Showcase Seed Video Sliceable {index:02d}",
                "description": (
                    "editorial technology showcase video b-roll "
                    "office computer studio data business desk laptop "
                    "notebook coffee code city nature person working modern"
                ),
                "creator": "VideoFlow Studio",
                "license": "local_curated",
                "width": 640,
                "height": 360,
                "duration_sec": 8.6,
                "tags": [*media_tags, "tipo:video"],
            }
        )
    if requests_payload:
        request_path = (
            Path(tempfile.gettempdir())
            / f"vf_showcase_vault_seed_{os.getpid()}.json"
        )
        try:
            _write_json_atomic(request_path, requests_payload)
            payload = _run_worker_json(
                workspace,
                "vf-vault",
                "vf-vault",
                [
                    "ingest-json",
                    "--data-dir",
                    str(data_dir),
                    "--request-json",
                    str(request_path),
                ],
                timeout=180.0,
            )
            if not isinstance(payload, Mapping) or payload.get("ok") is False:
                raise ShowcaseError(
                    "vault_seed_ingest_failed",
                    str(payload),
                    stage="fixtures",
                )
        finally:
            request_path.unlink(missing_ok=True)
    catalog = vault_info.get("catalog")
    if isinstance(catalog, Mapping) and isinstance(
        catalog.get("tags_by_type"), Mapping
    ):
        updated_catalog = json.loads(json.dumps(catalog))
        tags_by_type = updated_catalog.get("tags_by_type")
        if isinstance(tags_by_type, dict):
            for media_type in ("video", "image"):
                tags = list(tags_by_type.get(media_type) or [])
                for tag in media_tags:
                    if tag not in tags:
                        tags.append(tag)
                tags_by_type[media_type] = tags
        vault_info["catalog"] = updated_catalog
    try:
        with sqlite3.connect(
            f"file:{db_path.as_posix()}?mode=ro",
            uri=True,
        ) as connection:
            rows = connection.execute(
                "SELECT id, media_type, title, file_path FROM assets "
                "WHERE status = 'approved' "
                "AND media_type IN ('video', 'image') ORDER BY id"
            ).fetchall()
            tag_rows = connection.execute(
                "SELECT at.asset_id, t.name FROM asset_tags at "
                "JOIN tags t ON t.id = at.tag_id"
            ).fetchall()
    except sqlite3.Error:
        return vault_info
    tags_by_asset: dict[int, list[str]] = {}
    for asset_id, tag_name in tag_rows:
        tags_by_asset.setdefault(int(asset_id), []).append(str(tag_name))
    videos: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    for asset_id, media_type, title, file_path in rows:
        record = {
            "id": int(asset_id),
            "asset_id": int(asset_id),
            "title": str(title or f"Vault {media_type} {asset_id}"),
            "file_path": str(file_path or ""),
            "tags": tags_by_asset.get(int(asset_id), []),
            "required_tag": "orient:landscape",
        }
        if str(media_type) == "video":
            videos.append(record)
        elif str(media_type) == "image":
            images.append(record)
    if videos:
        vault_info["videos"] = videos
        vault_info["video"] = dict(videos[0])
    if images:
        vault_info["images"] = images
        vault_info["image"] = dict(images[0])
    return vault_info


def _normalize_api_brolls(raw: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    def _collect(value: Any, query_hint: str = "") -> None:
        if isinstance(value, Mapping):
            candidates = value.get("candidates")
            if isinstance(candidates, Sequence) and not isinstance(
                candidates, (str, bytes)
            ):
                query = str(value.get("query") or query_hint)
                for candidate in candidates:
                    _collect(candidate, query)
                return
            results = value.get("results")
            if isinstance(results, Sequence) and not isinstance(
                results, (str, bytes)
            ):
                for entry in results:
                    _collect(entry, query_hint)
                return
            normalized = dict(value)
            query = str(
                normalized.get("query")
                or normalized.get("title")
                or query_hint
                or ""
            ).strip()
            if not query:
                return
            normalized["query"] = query
            normalized["kind"] = _record_kind(normalized, "video")
            normalized["provider"] = str(
                normalized.get("provider") or "api"
            ).strip() or "api"
            items.append(normalized)
            return
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
            for entry in value:
                _collect(entry, query_hint)

    _collect(raw)
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        key = (
            str(item.get("candidate_id") or item.get("id") or item.get("title") or ""),
            str(item.get("query") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _api_candidate_source_key(candidate: Mapping[str, Any]) -> str:
    for key in (
        "candidate_id",
        "source_url",
        "download_url",
        "local_path",
    ):
        raw = str(candidate.get(key) or "").strip()
        if raw:
            return f"{key}:{raw}"
    return "query:" + str(
        candidate.get("query") or candidate.get("title") or ""
    ).strip()


def _select_distinct_source_candidate(
    pool: Sequence[dict[str, Any]],
    *,
    cursor: int,
    used_keys: set[str],
    reuse_counts: dict[str, int],
) -> tuple[dict[str, Any] | None, int, float]:
    if not pool:
        return None, cursor, 0.0
    size = len(pool)
    for offset in range(size):
        index = (cursor + offset) % size
        candidate = pool[index]
        key = _api_candidate_source_key(candidate)
        if key in used_keys:
            continue
        used_keys.add(key)
        return candidate, index + 1, 0.0
    index = cursor % size
    candidate = pool[index]
    key = _api_candidate_source_key(candidate)
    reuse_counts[key] = reuse_counts.get(key, 0) + 1
    return candidate, index + 1, 5.0 * float(reuse_counts[key])


def _evenly_spaced_items(
    items: Sequence[Any],
    count: int,
) -> list[Any]:
    ordered = list(items)
    if count <= 0 or not ordered:
        return []
    if count >= len(ordered):
        return ordered
    if count == 1:
        return [ordered[0]]
    selected: list[int] = []
    for index in range(count):
        position = int(round(index * (len(ordered) - 1) / (count - 1)))
        if position not in selected:
            selected.append(position)
    cursor = 0
    while len(selected) < count and cursor < len(ordered):
        if cursor not in selected:
            selected.append(cursor)
        cursor += 1
    return [ordered[index] for index in sorted(selected[:count])]


def _record_slice_capacity(record: Mapping[str, Any]) -> int:
    raw = record.get("duration_sec")
    try:
        duration = float(raw) if raw is not None else 0.0
    except (TypeError, ValueError):
        duration = 0.0
    if duration >= 10.0:
        return 4
    return 1


def _broll_pool_capacity(
    videos: Sequence[Mapping[str, Any]],
    images: Sequence[Mapping[str, Any]],
    api_pool: Sequence[Mapping[str, Any]],
) -> tuple[int, int]:
    vault_video_keys: set[str] = set()
    for item in videos:
        raw_id = item.get("id")
        if not raw_id:
            continue
        base = f"vault:{raw_id}"
        capacity = _record_slice_capacity(item)
        if capacity > 1:
            vault_video_keys.update(
                f"{base}#slice{index}" for index in range(capacity)
            )
        else:
            vault_video_keys.add(base)
    vault_image_keys = {
        f"vault:{item.get('id')}" for item in images if item.get("id")
    }
    api_video_keys: set[str] = set()
    api_image_keys: set[str] = set()
    for candidate in api_pool:
        kind = _record_kind(candidate, "video")
        key = _api_candidate_source_key(candidate)
        if kind == "video":
            capacity = _record_slice_capacity(candidate)
            if capacity > 1:
                api_video_keys.update(
                    f"{key}#slice{index}" for index in range(capacity)
                )
            else:
                api_video_keys.add(key)
        elif kind == "image":
            api_image_keys.add(key)
    return (
        len(vault_video_keys | api_video_keys),
        len(vault_image_keys | api_image_keys),
    )


def _mograph_context_params(
    template: str,
    excerpt_text: str,
    *,
    screenshot_path: str,
) -> dict[str, Any]:
    e2 = _short_text_excerpt(excerpt_text, 2)
    e3 = _short_text_excerpt(excerpt_text, 3)
    e4 = _short_text_excerpt(excerpt_text, 4)
    if template in {"lower_third", "lower_third_card"}:
        return {
            "title": "VideoFlow Studio",
            "subtitle": e3,
            "kicker": "VideoFlow",
            "position": "bottom_left",
            "alpha": True,
            "screen_zone": "bottom",
        }
    if template in {"stat", "stat_card"}:
        return {
            "label": e2,
            "value": 42,
            "prefix": "",
            "suffix": "",
            "delta_text": "",
            "subtitle": "",
            "source_label": "",
            "alpha": True,
        }
    if template in {"chart", "chart_card"}:
        return {
            "title": e2,
            "items": [
                {"label": "A", "value": 4},
                {"label": "B", "value": 9},
            ],
            "chart_orientation": "horizontal",
            "unit": "",
            "subtitle": "",
            "source_label": "",
            "alpha": True,
        }
    if template in {"metric_grid", "metric_grid_card"}:
        return {
            "title": e3,
            "items": [
                {"label": "A", "value": "42%", "detail": "", "highlighted": True},
                {"label": "B", "value": "58%", "detail": "", "highlighted": False},
            ],
            "columns": 2,
            "subtitle": "",
            "source_label": "",
            "alpha": True,
        }
    if template in {"list_timeline", "list_timeline_card"}:
        return {
            "title": e3,
            "items": [
                {"title": "A", "detail": "", "done": False},
                {"title": "B", "detail": "", "done": False},
            ],
            "layout": "numbered",
            "subtitle": "",
            "source_label": "",
            "alpha": True,
        }
    if template in {"comparison", "comparison_card"}:
        return {
            "title": e2,
            "left_title": "Antes",
            "right_title": "Depois",
            "items": [
                {
                    "label": "A",
                    "left_value": "x",
                    "right_value": "y",
                    "winner": "right",
                }
            ],
            "subtitle": "",
            "source_label": "",
            "alpha": True,
        }
    if template in {"quote", "quote_card"}:
        return {
            "quote": e4,
            "author": "VideoFlow",
            "context": "",
            "source_label": "",
            "alpha": True,
        }
    if template in {"headline", "headline_card"}:
        return {
            "source_name": "VideoFlow",
            "headline": e4,
            "subtitle": "",
            "alpha": True,
        }
    if template in {"code", "code_card"}:
        return {
            "code": f"# {e3}",
            "title": "VideoFlow",
            "language": "python",
            "output_text": "",
            "alpha": True,
        }
    if template == "chapter_title":
        return {
            "chapter_number": "01",
            "title": e3,
            "subtitle": "",
            "alpha": True,
        }
    if template == "site_3d":
        return {
            "screenshot_path": str(screenshot_path or ""),
            "title": e3,
            "url_label": "vf",
            "alpha": True,
        }
    if template in {"tweet", "tweet_card"}:
        return {
            "author_name": "VideoFlow",
            "author_handle": "vf",
            "text": e4,
            "alpha": True,
        }
    if template == "kpi_counter":
        return {
            "label": e2,
            "value_to": 42,
            "accent_color": "#FFD60A",
        }
    if template == "line_chart":
        return {
            "title": e2,
            "unit": "",
            "points": [
                {"label": "A", "value": 1},
                {"label": "B", "value": 3},
            ],
        }
    if template == "comparison_table":
        return {
            "title": e2,
            "left_header": "Antes",
            "right_header": "Depois",
            "rows": [{"criterion": "A", "left": "sim", "right": "nao"}],
        }
    if template == "timeline_steps":
        return {
            "heading": e2,
            "steps": [
                {"title": "A", "subtitle": ""},
                {"title": "B", "subtitle": ""},
            ],
        }
    if template == "bullet_checklist":
        return {"title": e2, "items": ["A", "B"]}
    if template == "code_block":
        return {"lines": [e3, "print('ok')"]}
    if template == "terminal_command":
        return {"command": f"echo {e2}"}
    if template == "architecture_flow":
        return {"nodes": [{"label": "A"}, {"label": "B"}]}
    if template == "prompt_card":
        return {"prompt": e4}
    if template == "news_card":
        return {"headline": e4, "source": "VideoFlow"}
    if template == "kinetic_title":
        return {"title": e3, "subtitle": ""}
    if template == "callout_box":
        return {"text": e4}
    if template in {"bar_chart"}:
        return {
            "title": e2,
            "bars": [{"label": "A", "value": 4}, {"label": "B", "value": 7}],
        }
    return {"title": e3, "alpha": True}


def _high_retention_pattern_cycle(count: int) -> list[float]:
    base_pattern = (
        0.0,
        0.35,
        0.70,
        0.15,
        0.55,
        0.90,
        0.25,
        0.45,
        0.80,
        0.05,
        0.60,
        0.30,
        0.75,
        0.10,
        0.50,
        0.85,
        0.20,
        0.65,
        0.40,
        0.95,
        0.28,
        0.58,
        0.12,
        0.48,
    )
    return [base_pattern[index % len(base_pattern)] for index in range(count)]


def _high_retention_schedule(
    *,
    duration: float,
    slot_count: int,
    sentences: Sequence[tuple[float, float, str]],
) -> list[float]:
    if slot_count <= 0:
        return []
    first_candidates = [
        start for start, _end, _text in sentences if 0.0 <= start <= 1.5
    ]
    start0 = round(
        min(1.5, max(0.15, first_candidates[0] if first_candidates else 0.4)),
        3,
    )
    if slot_count == 1:
        return [min(start0, max(0.0, duration - 0.5))]
    last_min_duration = 2.6
    max_span = max(0.0, duration - start0 - last_min_duration - 0.15)
    intervals_count = slot_count - 1
    max_avg = max_span / intervals_count
    center = min(6.5, max(4.0, min(max_avg * 0.98, 6.4)))
    if max_avg > 4.2:
        amplitude = min(2.0, max(0.18, (max_avg - 4.0) * 0.55))
        amplitude = min(amplitude, max(0.18, min(6.4 - center, center - 4.0)))
    else:
        amplitude = min(0.18, max(0.08, (max_avg - 4.0) * 0.8))
    factors = _high_retention_pattern_cycle(intervals_count)
    intervals = [
        min(8.0, max(4.0, center + (factor - 0.5) * 2.0 * amplitude))
        for factor in factors
    ]
    total = sum(intervals)
    if total > 0 and max_span > total:
        scale = min(1.5, max_span / total)
        intervals = [
            min(8.0, max(4.0, value * scale))
            for value in intervals
        ]
        total = sum(intervals)
    if total > max_span and max_span > 0:
        excess = total - max_span
        for _ in range(3):
            reducible = [index for index, value in enumerate(intervals) if value > 4.0]
            if not reducible or excess <= 1e-9:
                break
            share = excess / len(reducible)
            for index in reducible:
                reduction = min(share, intervals[index] - 4.0)
                intervals[index] -= reduction
                excess -= reduction
    sentence_starts = sorted({round(item[0], 6) for item in sentences})
    starts = [start0]
    for index, interval in enumerate(intervals):
        previous = starts[-1]
        desired = previous + interval
        remaining = slot_count - (index + 2)
        min_start = previous + 4.0
        max_start = duration - last_min_duration - 0.12 - remaining * 4.0
        max_allowed = min(previous + 8.0, max_start)
        candidate = desired
        if max_allowed >= min_start - 1e-9:
            nearby = [
                value
                for value in sentence_starts
                if min_start - 1e-6 <= value <= max_allowed + 1e-6
            ]
            if nearby:
                nearest = min(nearby, key=lambda value: (abs(value - desired), value))
                if abs(nearest - desired) <= 0.75:
                    candidate = nearest
            candidate = min(max(candidate, min_start), max_allowed)
        else:
            candidate = min(desired, max(0.0, duration - 0.2))
        starts.append(round(max(previous + 4.0, candidate), 3))
    return starts


def _high_retention_event_duration(
    *,
    kind: str,
    start: float,
    next_start: float | None,
    duration: float,
    recipe: Any,
    index: int,
) -> float:
    if kind == "broll":
        low, high = recipe.broll_duration_sec
        low_value = max(0.0, float(low))
        high_value = max(low_value, float(high))
        floor = min(high_value, max(low_value, 2.8))
        ceiling = min(high_value, 5.2)
        if ceiling < floor:
            ceiling = floor
        pattern = (2.85, 3.65, 4.45, 5.10, 3.15, 3.95, 4.75, 3.35)
        preferred = pattern[index % len(pattern)]
        desired = min(ceiling, max(floor, preferred))
        minimum = floor
    elif kind == "mograph":
        low, high = recipe.mograph_duration_sec
        desired = min(float(high), max(float(low), 3.2 + (index % 3) * 0.1))
        minimum = float(low)
    else:
        desired = min(5.0, max(2.8, 3.0 + (index % 4) * 0.15))
        minimum = 2.5
    available = (
        (next_start - start - 0.12)
        if next_start is not None
        else (duration - start - 0.08)
    )
    return round(max(minimum, min(desired, max(minimum, available))), 3)

def _high_retention_broll_windows(
    *,
    broll_slot_map: Mapping[int, str],
    starts: Sequence[float],
    duration: float,
    recipe: Any,
    screen_windows: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    windows: list[tuple[float, float]] = []
    broll_index = 0
    for slot_index in sorted(broll_slot_map):
        start = float(starts[slot_index])
        next_start = (
            float(starts[slot_index + 1])
            if slot_index + 1 < len(starts)
            else None
        )
        end = start + _high_retention_event_duration(
            kind="broll",
            start=start,
            next_start=next_start,
            duration=duration,
            recipe=recipe,
            index=broll_index,
        )
        end = min(end, duration)
        if screen_windows and _overlaps_windows(start, end, screen_windows):
            next_screen = min(
                (
                    screen_start
                    for screen_start, _screen_end in screen_windows
                    if screen_start > start + 1e-9
                ),
                default=None,
            )
            if next_screen is not None:
                end = min(end, next_screen - 0.02)
            if end - start < float(recipe.broll_duration_sec[0]):
                continue
        if end <= start:
            continue
        windows.append((start, end))
        broll_index += 1
    return windows


def _high_retention_mograph_window(
    *,
    template: str,
    start: float,
    next_start: float | None,
    duration: float,
    recipe: Any,
    index: int,
    sentence_excerpt: Callable[[float, float], str],
    screenshot_path: str,
) -> tuple[float, str, dict[str, Any]] | None:
    planned = _high_retention_event_duration(
        kind="mograph",
        start=start,
        next_start=next_start,
        duration=duration,
        recipe=recipe,
        index=index,
    )
    planned_end = min(duration, start + planned)
    if planned_end <= start:
        return None
    excerpt = sentence_excerpt(start, planned_end)
    params = _mograph_context_params(
        template,
        excerpt,
        screenshot_path=screenshot_path,
    )
    minimum = _mograph_min_reading_sec(template, params)
    maximum = float(recipe.mograph_duration_sec[1])
    minimum_target = (
        minimum + 0.05 if minimum + 0.05 <= maximum else minimum
    )
    target = min(maximum, max(planned, minimum_target))
    end = min(duration, start + target)
    if end <= start:
        return None
    return end, excerpt, params


def _select_high_retention_mograph_slots(
    *,
    candidates: Sequence[int],
    starts: Sequence[float],
    templates: Sequence[str],
    broll_windows: Sequence[tuple[float, float]],
    duration: float,
    recipe: Any,
    sentence_excerpt: Callable[[float, float], str],
    screenshot_path: str,
) -> list[int]:
    if not candidates or not templates or duration <= 0:
        return []
    ordered = sorted(candidates, key=lambda idx: float(starts[idx]))
    target_count = min(len(templates), len(ordered))
    chosen: list[tuple[int, float, float]] = []
    used: set[int] = set()

    def _planned_for(
        slot_index: int,
        template: str,
        index: int,
    ) -> tuple[float, float] | None:
        start = float(starts[slot_index])
        next_start = (
            float(starts[slot_index + 1])
            if slot_index + 1 < len(starts)
            else None
        )
        planned = _high_retention_mograph_window(
            template=template,
            start=start,
            next_start=next_start,
            duration=duration,
            recipe=recipe,
            index=index,
            sentence_excerpt=sentence_excerpt,
            screenshot_path=screenshot_path,
        )
        if planned is None:
            return None
        end = float(planned[0])
        if any(
            start < broll_end - 1e-9 and end > broll_start + 1e-9
            for broll_start, broll_end in broll_windows
        ):
            return None
        return start, end

    for bucket in range(target_count):
        target = ((bucket + 0.5) / max(1, target_count)) * float(duration)
        template = templates[bucket % len(templates)]
        best: tuple[int, float, float] | None = None
        best_score: tuple[float, float] | None = None
        for slot_index in ordered:
            if slot_index in used:
                continue
            window = _planned_for(slot_index, template, bucket)
            if window is None:
                continue
            start, end = window
            if any(
                start < other_end - 1e-9 and end > other_start + 1e-9
                for _other_idx, other_start, other_end in chosen
            ):
                continue
            score = (abs(start - target), start)
            if best_score is None or score < best_score:
                best_score = score
                best = (slot_index, start, end)
        if best is not None:
            used.add(best[0])
            chosen.append(best)
    if len(chosen) < target_count:
        for slot_index in ordered:
            if len(chosen) >= target_count:
                break
            if slot_index in used:
                continue
            template = templates[len(chosen) % len(templates)]
            window = _planned_for(slot_index, template, len(chosen))
            if window is None:
                continue
            start, end = window
            if any(
                start < other_end - 1e-9 and end > other_start + 1e-9
                for _other_idx, other_start, other_end in chosen
            ):
                continue
            used.add(slot_index)
            chosen.append((slot_index, start, end))
    chosen.sort(key=lambda item: item[1])
    return [slot_index for slot_index, _start, _end in chosen]

def _high_retention_windows(
    duration: float,
    screen_windows: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    windows: list[tuple[float, float]] = []
    cursor = 0.0
    while cursor < duration - 1e-6:
        end = min(duration, cursor + 45.0)
        if end - cursor <= 0.5:
            break
        screen_overlap = _window_screen_overlap(cursor, end, screen_windows)
        if (end - cursor) - screen_overlap > 0.5:
            windows.append((round(cursor, 4), round(end, 4)))
        cursor += 45.0
    return windows


def _configured_broll_api_keys() -> list[str]:
    return [
        key
        for key in _BROLL_API_ENV_KEYS
        if str(os.environ.get(key, "") or "").strip()
    ]


def build_api_broll_queries(
    transcript: Any,
    *,
    max_queries: int = 8,
) -> list[dict[str, Any]]:
    """Derive concrete b-roll queries from the edited transcript."""
    stopwords = frozenset(
        {
            "the",
            "and",
            "for",
            "with",
            "that",
            "this",
            "from",
            "uma",
            "para",
            "com",
            "que",
            "por",
            "mais",
            "como",
            "dos",
            "das",
            "nos",
            "nas",
            "sao",
            "esta",
            "este",
            "isso",
            "voce",
            "vamos",
            "sobre",
            "entre",
            "quando",
            "onde",
            "porque",
            "tambem",
            "muito",
            "pouco",
            "aqui",
            "ali",
        }
    )
    sentences = _high_retention_sentences(transcript)
    selected: list[tuple[float, float, str]] = []
    limit = max(1, int(max_queries))
    if sentences:
        if len(sentences) <= limit:
            selected = list(sentences)
        else:
            indexes = sorted(
                {
                    int(round(index * (len(sentences) - 1) / max(1, limit - 1)))
                    for index in range(limit)
                }
            )
            selected = [sentences[index] for index in indexes]
    from vf_broll.slot_selector import sanitize_search_query_en

    queries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for _start, _end, text in selected:
        tokens = re.findall(r"[A-Za-zÀ-ÿ0-9]+", text)
        words = [
            token
            for token in tokens
            if len(token) >= 3 and token.casefold() not in stopwords
        ]
        if not words:
            continue
        raw_query = " ".join(words[:3]).strip()[:80]
        query = sanitize_search_query_en(
            raw_query,
            fallback_index=len(queries),
        )
        key = query.casefold()
        if not key:
            continue
        if key in seen:
            variant_index = len(queries) + 1
            query = sanitize_search_query_en(
                f"{query} scene {variant_index}",
                fallback_index=variant_index,
            )
            key = query.casefold()
            if key in seen:
                continue
        seen.add(key)
        queries.append(
            {
                "query": query,
                "kind": "video" if len(queries) % 2 == 0 else "image",
                "limit": 8,
                "orientation": "landscape",
                "context_text": text[:200],
            }
        )
        if len(queries) >= limit:
            break
    if not queries:
        queries.append(
            {
                "query": sanitize_search_query_en(
                    "video editing technology b-roll",
                    fallback_index=0,
                ),
                "kind": "video",
                "limit": 8,
                "orientation": "landscape",
                "context_text": "",
            }
        )
    return queries


def _empty_api_broll_info(reason: str) -> dict[str, Any]:
    return {
        "ok": True,
        "used": False,
        "reason": reason,
        "keys": [],
        "queries": [],
        "candidates": [],
        "api_candidates": [],
        "providers": [],
        "warnings": [],
        "broll_sources_used": {"api": 0, "vault": 0},
    }


def search_showcase_api_brolls(
    *,
    workspace: Path,
    transcript: Any,
    output_dir: Path,
    vault_data_dir: Path | str | None = None,
    shared_cache_dir: Path | str | None = None,
    offline: bool = False,
    synthetic_only: bool = False,
    max_queries: int = 8,
) -> dict[str, Any]:
    """Run ``vf-broll search-batch`` for configured API providers."""
    if synthetic_only:
        return _empty_api_broll_info("synthetic_only")
    if offline:
        return _empty_api_broll_info("offline")
    keys = _configured_broll_api_keys()
    if not keys:
        return _empty_api_broll_info("no_api_keys")
    duration = _high_retention_duration(
        transcript,
        _high_retention_sentences(transcript),
    )
    eligible_windows = (
        _high_retention_windows(duration, []) if duration > 0 else []
    )
    query_target = max(
        max_queries,
        2 * len(eligible_windows) + 2,
    )
    queries = build_api_broll_queries(
        transcript,
        max_queries=query_target,
    )
    output = Path(output_dir).expanduser()
    output.mkdir(parents=True, exist_ok=True)
    queries_path = output / "broll_api_queries.json"
    _write_json_atomic(queries_path, queries)
    if shared_cache_dir is not None and str(shared_cache_dir).strip():
        cache_dir = Path(shared_cache_dir).expanduser()
    else:
        try:
            from vf_core.video_cache import resolve_shared_media_pool

            cache_dir = resolve_shared_media_pool("broll")
        except Exception:  # noqa: BLE001 - deterministic fallback
            cache_dir = Path.home() / ".vf-studio" / "pool" / "broll"
    args: list[str] = [
        "search-batch",
        "--queries-file",
        str(queries_path),
        "--output-dir",
        str(output),
        "--kind",
        "any",
        "--orientation",
        "landscape",
        "--limit",
        "8",
        "--source-mode",
        "vault_first",
        "--allow-external-fallback",
        "--shared-cache-dir",
        str(cache_dir),
    ]
    if vault_data_dir is not None and str(vault_data_dir).strip():
        args.extend(["--vault-data-dir", str(vault_data_dir)])
    info = _empty_api_broll_info("online")
    info["queries"] = queries
    info["keys"] = keys
    try:
        payload = _run_worker_json(
            workspace,
            "vf-broll",
            "vf-broll",
            args,
            timeout=600.0,
        )
    except Exception as exc:  # noqa: BLE001 - clean fallback to Vault
        code = str(
            getattr(exc, "error_code", "")
            or getattr(exc, "code", "")
            or type(exc).__name__
        )
        info["ok"] = False
        info["used"] = False
        info["reason"] = "search_failed"
        info["warnings"] = [f"broll_api_search_failed:{code}"]
        return info
    if not isinstance(payload, Mapping):
        info["ok"] = False
        info["used"] = False
        info["reason"] = "search_failed"
        info["warnings"] = ["broll_api_search_failed:invalid_payload"]
        return info
    warnings = [
        str(item)
        for item in (payload.get("warnings") or [])
        if str(item).strip()
    ] if isinstance(payload.get("warnings"), list) else []
    if payload.get("ok") is False:
        code = str(payload.get("error_code") or "broll_api_search_failed")
        info["ok"] = False
        info["used"] = False
        info["reason"] = "search_failed"
        info["warnings"] = [*warnings, f"broll_api_search_failed:{code}"]
        return info
    candidates: list[dict[str, Any]] = []
    api_candidates: list[dict[str, Any]] = []
    vault_candidates: list[dict[str, Any]] = []
    results = payload.get("results")
    for entry in results if isinstance(results, list) else []:
        if not isinstance(entry, Mapping):
            continue
        entry_query = str(entry.get("query") or "").strip()
        raw_candidates = entry.get("candidates")
        for raw in raw_candidates if isinstance(raw_candidates, list) else []:
            if not isinstance(raw, Mapping):
                continue
            candidate = dict(raw)
            if not str(candidate.get("query") or "").strip():
                candidate["query"] = entry_query
            provider = str(candidate.get("provider") or "").strip().casefold()
            candidate["provider"] = provider or "api"
            candidates.append(candidate)
            if provider in _VAULT_BROLL_PROVIDER_NAMES:
                vault_candidates.append(candidate)
            else:
                api_candidates.append(candidate)
    info.update(
        {
            "ok": True,
            "used": bool(candidates),
            "reason": "online" if candidates else "no_candidates",
            "candidates": candidates,
            "api_candidates": api_candidates,
            "providers": sorted(
                {
                    str(item.get("provider") or "")
                    for item in candidates
                    if str(item.get("provider") or "").strip()
                }
            ),
            "warnings": warnings,
            "broll_sources_used": {
                "api": len(api_candidates),
                "vault": len(vault_candidates),
            },
        }
    )
    if not candidates:
        info["warnings"] = [
            *warnings,
            "broll_api_no_candidates_fallback_vault",
        ]
    return info


def _shared_broll_queries_from_sources(
    *,
    fixture_result: Mapping[str, Any] | None = None,
    transcript: Any = None,
    max_queries: int = 8,
) -> list[dict[str, Any]]:
    """Build one shared query list covering video + full-cover reserve."""
    from vf_broll.slot_selector import sanitize_search_query_en

    base: list[dict[str, Any]] = []
    query_target = max(1, int(max_queries))
    if transcript is not None:
        duration = _high_retention_duration(
            transcript,
            _high_retention_sentences(transcript),
        )
        eligible_windows = (
            _high_retention_windows(duration, []) if duration > 0 else []
        )
        query_target = max(
            query_target,
            2 * len(eligible_windows) + 2,
        )
        base = build_api_broll_queries(
            transcript,
            max_queries=query_target,
        )
    if not base and isinstance(fixture_result, Mapping):
        seed_info = fixture_result.get("seed_plan")
        seed_path_raw = (
            str(seed_info.get("path") or "")
            if isinstance(seed_info, Mapping)
            else ""
        )
        seed_payload: Mapping[str, Any] = {}
        if seed_path_raw:
            seed_path = Path(seed_path_raw).expanduser()
            if seed_path.is_file():
                loaded = _read_json_object_safe(seed_path)
                if isinstance(loaded, Mapping):
                    seed_payload = loaded
        for item in seed_payload.get("brolls") or []:
            if not isinstance(item, Mapping):
                continue
            raw_query = str(item.get("query") or "").strip()
            if not raw_query:
                continue
            reason = str(item.get("reason") or "").casefold()
            kind = (
                "image"
                if any(
                    token in reason
                    for token in ("foto", "imagem", "image", "photo")
                )
                else "video"
            )
            query = sanitize_search_query_en(
                raw_query,
                fallback_index=len(base),
            )
            if any(
                str(existing.get("query") or "").casefold()
                == query.casefold()
                and str(existing.get("kind") or "") == kind
                for existing in base
            ):
                continue
            base.append(
                {
                    "query": query,
                    "kind": kind,
                    "limit": 8,
                    "orientation": "landscape",
                    "context_text": str(item.get("reason") or "")[:200],
                }
            )
            if len(base) >= query_target:
                break
    if not base:
        fallback_queries = (
            ("technology workspace computer", "video"),
            ("modern office team working", "image"),
            ("city street night lights", "video"),
            ("abstract data network", "image"),
        )
        for index, (raw_query, kind) in enumerate(fallback_queries):
            base.append(
                {
                    "query": sanitize_search_query_en(
                        raw_query,
                        fallback_index=index,
                    ),
                    "kind": kind,
                    "limit": 8,
                    "orientation": "landscape",
                    "context_text": "",
                }
            )
    reserve: list[dict[str, Any]] = []
    for item in base:
        if len(reserve) >= 2:
            break
        if str(item.get("kind") or "") != "video":
            continue
        reserve.append(
            {
                **item,
                "limit": max(14, int(item.get("limit") or 8)),
            }
        )
    fallback_video_queries = (
        "technology workspace computer",
        "city street night lights",
        "nature aerial landscape",
    )
    for raw in fallback_video_queries:
        if len(reserve) >= 2:
            break
        query = sanitize_search_query_en(raw, fallback_index=len(reserve))
        if any(
            str(item.get("query") or "").casefold() == query.casefold()
            for item in reserve
        ):
            continue
        reserve.append(
            {
                "query": query,
                "kind": "video",
                "limit": 14,
                "orientation": "landscape",
                "context_text": "",
            }
        )
    return [*base, *reserve]


def _shared_catalog_file_from_worker_payload(
    payload: Mapping[str, Any],
    shared_catalog_path: Path,
) -> bool:
    """Persist a usable shared catalog from worker payload if needed."""
    if shared_catalog_path.is_file() and shared_catalog_path.stat().st_size > 0:
        return True
    entries: dict[str, Any] = {}
    for entry in payload.get("results") or []:
        if not isinstance(entry, Mapping):
            continue
        entry_query = str(entry.get("query") or "").strip()
        for raw in entry.get("candidates") or []:
            if not isinstance(raw, Mapping):
                continue
            candidate = dict(raw)
            candidate_id = str(candidate.get("candidate_id") or "").strip()
            if not candidate_id:
                continue
            if not str(candidate.get("query") or "").strip() and entry_query:
                candidate["query"] = entry_query
            queries = candidate.get("queries")
            if not isinstance(queries, list):
                queries = []
            if entry_query and entry_query not in queries:
                queries.append(entry_query)
            candidate["queries"] = queries
            candidate["queries_matched"] = list(queries)
            entries[candidate_id] = candidate
    try:
        _write_json_atomic(shared_catalog_path, entries)
    except OSError:
        return False
    return True


def _api_broll_info_from_worker_payload(
    payload: Mapping[str, Any],
    *,
    queries: Sequence[Mapping[str, Any]],
    reason: str = "online",
) -> dict[str, Any]:
    warnings = [
        str(item)
        for item in (payload.get("warnings") or [])
        if str(item).strip()
    ] if isinstance(payload.get("warnings"), list) else []
    candidates: list[dict[str, Any]] = []
    api_candidates: list[dict[str, Any]] = []
    vault_candidates: list[dict[str, Any]] = []
    for entry in payload.get("results") or []:
        if not isinstance(entry, Mapping):
            continue
        entry_query = str(entry.get("query") or "").strip()
        raw_candidates = entry.get("candidates")
        for raw in raw_candidates if isinstance(raw_candidates, list) else []:
            if not isinstance(raw, Mapping):
                continue
            candidate = dict(raw)
            if not str(candidate.get("query") or "").strip():
                candidate["query"] = entry_query
            provider = str(candidate.get("provider") or "").strip().casefold()
            candidate["provider"] = provider or "api"
            candidates.append(candidate)
            if provider in _VAULT_BROLL_PROVIDER_NAMES:
                vault_candidates.append(candidate)
            else:
                api_candidates.append(candidate)
    info = _empty_api_broll_info(reason)
    resolved_reason = (
        reason
        if candidates or reason == "offline"
        else "no_candidates"
    )
    info.update(
        {
            "ok": True,
            "used": bool(candidates),
            "reason": resolved_reason,
            "queries": [dict(item) for item in queries],
            "candidates": candidates,
            "api_candidates": api_candidates,
            "providers": sorted(
                {
                    str(item.get("provider") or "")
                    for item in candidates
                    if str(item.get("provider") or "").strip()
                }
            ),
            "warnings": warnings,
            "broll_sources_used": {
                "api": len(api_candidates),
                "vault": len(vault_candidates),
            },
        }
    )
    if not candidates and reason == "online":
        info["warnings"] = [
            *warnings,
            "broll_api_no_candidates_fallback_vault",
        ]
    return info


def build_shared_broll_catalog(
    *,
    workspace: Path,
    showcase_out: Path,
    vault_data_dir: Path | str | None = None,
    shared_cache_dir: Path | str | None = None,
    queries: Sequence[Mapping[str, Any]] | None = None,
    transcript: Any = None,
    fixture_result: Mapping[str, Any] | None = None,
    offline: bool = False,
    synthetic_only: bool = False,
    timeout: float = 180.0,
) -> dict[str, Any]:
    """Execute exactly one ``vf-broll search-batch`` shared by all projects."""
    if synthetic_only:
        return {
            "ok": True,
            "used": False,
            "worker_called": False,
            "reason": "synthetic_only",
            "catalog_path": "",
            "queries": [],
            "warnings": [],
            "api_info": _empty_api_broll_info("synthetic_only"),
        }
    configured_keys = _configured_broll_api_keys()
    if not offline and not configured_keys:
        return {
            "ok": True,
            "used": False,
            "worker_called": False,
            "reason": "no_api_keys",
            "catalog_path": "",
            "queries": [],
            "warnings": [],
            "api_info": _empty_api_broll_info("no_api_keys"),
        }
    query_list = [
        dict(item)
        for item in (
            queries
            if queries is not None
            else _shared_broll_queries_from_sources(
                fixture_result=fixture_result,
                transcript=transcript,
            )
        )
        if isinstance(item, Mapping)
    ]
    cache_dir = (
        Path(str(shared_cache_dir)).expanduser()
        if shared_cache_dir is not None
        and str(shared_cache_dir).strip()
        else None
    )
    if cache_dir is None:
        try:
            from vf_core.video_cache import resolve_shared_media_pool

            cache_dir = resolve_shared_media_pool("broll")
        except Exception:  # noqa: BLE001 - deterministic fallback
            cache_dir = Path.home() / ".vf-studio" / "pool" / "broll"
    shared_dir = showcase_out / "_cache" / "shared_broll"
    shared_dir.mkdir(parents=True, exist_ok=True)
    shared_catalog_path = (
        showcase_out / "_cache" / "shared_broll_catalog.json"
    )
    queries_path = shared_dir / "broll_api_queries.json"
    _write_json_atomic(queries_path, query_list)
    args: list[str] = [
        "search-batch",
        "--queries-file",
        str(queries_path),
        "--output-dir",
        str(shared_dir),
        "--kind",
        "any",
        "--orientation",
        "landscape",
        "--limit",
        "8",
        "--source-mode",
        "vault_only" if offline else "vault_first",
        "--shared-cache-dir",
        str(cache_dir),
        "--shared-catalog",
        str(shared_catalog_path),
    ]
    if offline:
        args.append("--offline")
    else:
        args.append("--allow-external-fallback")
    if vault_data_dir is not None and str(vault_data_dir).strip():
        args.extend(["--vault-data-dir", str(vault_data_dir)])
    info = _empty_api_broll_info("offline" if offline else "online")
    info["queries"] = query_list
    info["keys"] = configured_keys
    try:
        payload = _run_worker_json(
            workspace,
            "vf-broll",
            "vf-broll",
            args,
            timeout=float(timeout),
        )
    except Exception as exc:  # noqa: BLE001 - clean fallback to Vault/pool
        code = str(
            getattr(exc, "error_code", "")
            or getattr(exc, "code", "")
            or type(exc).__name__
        )
        info["ok"] = False
        info["used"] = False
        info["reason"] = "search_failed"
        info["warnings"] = [f"broll_api_search_failed:{code}"]
        return {
            "ok": False,
            "used": False,
            "worker_called": True,
            "reason": "search_failed",
            "catalog_path": str(shared_catalog_path)
            if shared_catalog_path.is_file()
            else "",
            "queries": query_list,
            "warnings": list(info["warnings"]),
            "api_info": info,
        }
    if not isinstance(payload, Mapping):
        info["ok"] = False
        info["used"] = False
        info["reason"] = "search_failed"
        info["warnings"] = ["broll_api_search_failed:invalid_payload"]
        return {
            "ok": False,
            "used": False,
            "worker_called": True,
            "reason": "search_failed",
            "catalog_path": str(shared_catalog_path)
            if shared_catalog_path.is_file()
            else "",
            "queries": query_list,
            "warnings": list(info["warnings"]),
            "api_info": info,
        }
    if payload.get("ok") is False:
        code = str(payload.get("error_code") or "broll_api_search_failed")
        raw_warnings = payload.get("warnings")
        payload_warnings = (
            [str(item) for item in raw_warnings if str(item).strip()]
            if isinstance(raw_warnings, list)
            else []
        )
        info["ok"] = False
        info["used"] = False
        info["reason"] = "search_failed"
        info["warnings"] = [
            *payload_warnings,
            f"broll_api_search_failed:{code}",
        ]
        return {
            "ok": False,
            "used": False,
            "worker_called": True,
            "reason": "search_failed",
            "catalog_path": str(shared_catalog_path)
            if shared_catalog_path.is_file()
            else "",
            "queries": query_list,
            "warnings": list(info["warnings"]),
            "api_info": info,
        }
    staging_catalog = shared_dir / "broll_catalog.json"
    if (
        staging_catalog.is_file()
        and staging_catalog.resolve() != shared_catalog_path.resolve()
    ):
        try:
            shared_catalog_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(staging_catalog, shared_catalog_path)
        except OSError:
            pass
    _shared_catalog_file_from_worker_payload(
        payload,
        shared_catalog_path,
    )
    api_info = _api_broll_info_from_worker_payload(
        payload,
        queries=query_list,
        reason="offline" if offline else "online",
    )
    info.update(api_info)
    return {
        "ok": True if offline else bool(api_info.get("ok")),
        "used": bool(api_info.get("used")),
        "worker_called": True,
        "reason": str(api_info.get("reason") or ""),
        "catalog_path": str(shared_catalog_path)
        if shared_catalog_path.is_file()
        else "",
        "queries": query_list,
        "warnings": list(api_info.get("warnings") or []),
        "api_info": api_info,
    }


def _plan_bottom_mograph_windows(plan: Any) -> list[tuple[float, float]]:
    windows: list[tuple[float, float]] = []
    for item in getattr(plan, "mographs", ()) or ():
        template = str(getattr(item, "template", "") or "")
        params = getattr(item, "params", {}) or {}
        dock = str(getattr(item, "dock", "") or "").casefold()
        screen_zone = str(
            params.get("screen_zone") if isinstance(params, Mapping) else ""
        ).casefold()
        is_bottom = (
            screen_zone == "bottom"
            or dock == "bottom"
            or template in {"lower_third", "lower_third_card"}
        )
        if not is_bottom:
            continue
        start = _as_float(getattr(item, "start_sec", 0.0), 0.0)
        end = _as_float(getattr(item, "end_sec", 0.0), 0.0)
        if end > start:
            windows.append((start, end))
    return windows


def _seed_caption_collision_plan(
    engine_out: Path,
    plan: Any,
    transcript: Any,
) -> None:
    """Best-effort caption plan so motion_apply counts bottom collisions."""
    bottom_windows = _plan_bottom_mograph_windows(plan)
    if not bottom_windows:
        return
    target = (
        engine_out
        / "_dados"
        / "legendas"
        / "captions_plan.json"
    )
    if target.is_file():
        return
    chunks: list[dict[str, Any]] = []
    for start, end in bottom_windows:
        chunks.append(
            {
                "start_sec": round(start, 6),
                "end_sec": round(end, 6),
                "text": _short_text_excerpt(
                    next(
                        (
                            text
                            for sentence_start, sentence_end, text in (
                                _high_retention_sentences(transcript)
                            )
                            if sentence_start < end and sentence_end > start
                        ),
                        "",
                    ),
                    4,
                ),
            }
        )
        if len(chunks) >= 4:
            break
    if not chunks:
        return
    try:
        _write_json_atomic(target, {"chunks": chunks})
    except OSError:
        return


def _retention_plan_payload(
    engines: Mapping[str, Any],
    showcase_out: Path,
) -> tuple[dict[str, Any], str]:
    for engine in ("vf_cut", "vf_decup"):
        raw_summary = engines.get(engine)
        summary = raw_summary if isinstance(raw_summary, Mapping) else {}
        candidates: list[Path] = []
        raw_plan = str(summary.get("plan_path") or "").strip()
        if raw_plan:
            candidates.append(Path(raw_plan).expanduser())
        candidates.append(showcase_out / f"{engine}_edit_plan.json")
        for candidate in candidates:
            if not candidate.is_file():
                continue
            payload = _read_json_object_safe(candidate)
            if any(
                key in payload
                for key in ("brolls", "mographs", "camera_fx")
            ):
                return payload, str(candidate)
    return {}, ""


def _visual_gap_metrics(
    intervals: Sequence[tuple[float, float]],
    duration: float,
) -> tuple[float, float, float]:
    if duration <= 0.0:
        return 0.0, 0.0, 0.0
    clipped = sorted(
        (max(0.0, start), min(duration, end))
        for start, end in intervals
        if end > start and end > 0.0 and start < duration
    )
    merged: list[tuple[float, float]] = []
    for start, end in clipped:
        if merged and start <= merged[-1][1] + 1e-6:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    if not merged:
        return duration, 0.0, duration
    gaps: list[tuple[float, float, float]] = []
    cursor = 0.0
    for start, end in merged:
        if start - cursor > 1e-6:
            gaps.append((start - cursor, cursor, start))
        cursor = max(cursor, end)
    if duration - cursor > 1e-6:
        gaps.append((duration - cursor, cursor, duration))
    if not gaps:
        return 0.0, 0.0, 0.0
    gap, start, end = max(gaps, key=lambda item: (item[0], -item[1]))
    return gap, start, end


def compute_retention_pacing(
    *,
    showcase_out: Path,
    engines: Mapping[str, Any],
    recipe: Any = None,
    workspace: Path | None = None,
    offline: bool = False,
) -> dict[str, Any]:
    """Compute the retention_pacing report block from plans/artifacts."""
    from vf_core.profiles import load_channel_profile

    plan, plan_path = _retention_plan_payload(engines, showcase_out)
    broll_items = [
        item
        for item in (plan.get("brolls") or [])
        if isinstance(item, Mapping)
    ]
    mograph_items = [
        item
        for item in (plan.get("mographs") or [])
        if isinstance(item, Mapping)
    ]
    camera_items = [
        item
        for item in (plan.get("camera_fx") or [])
        if isinstance(item, Mapping)
    ]
    sfx_items = [
        item
        for item in (plan.get("sfx") or [])
        if isinstance(item, Mapping)
    ]
    event_starts: list[float] = []
    visual_intervals: list[tuple[float, float]] = []
    camera_durations: list[float] = []
    broll_video_count = 0
    broll_image_count = 0
    broll_windows: list[tuple[float, float, str]] = []
    for item in broll_items:
        start = _as_float(item.get("start_sec"), 0.0)
        end = _as_float(item.get("end_sec"), start + 2.5)
        reason = str(item.get("reason") or "").casefold()
        is_image = any(
            token in reason
            for token in ("foto", "imagem", "image", "photo")
        )
        kind = "image" if is_image else "video"
        if is_image:
            broll_image_count += 1
        else:
            broll_video_count += 1
        event_starts.append(start)
        broll_windows.append((start, end, kind))
        visual_intervals.append((start, end))
    for item in mograph_items:
        start = _as_float(item.get("start_sec"), 0.0)
        end = _as_float(item.get("end_sec"), start + 2.5)
        event_starts.append(start)
        visual_intervals.append((start, end))
    for item in camera_items:
        start = _as_float(item.get("start_sec"), 0.0)
        end = _as_float(item.get("end_sec"), start + 2.5)
        event_starts.append(start)
        visual_intervals.append((start, end))
        camera_durations.append(max(0.0, end - start))
    unique_starts = sorted({round(value, 3) for value in event_starts})
    intervals = [
        round(unique_starts[index + 1] - unique_starts[index], 3)
        for index in range(len(unique_starts) - 1)
    ]
    in_range = [
        value
        for value in intervals
        if _HIGH_RETENTION_TARGET_RANGE[0] - 1e-6
        <= value
        <= _HIGH_RETENTION_TARGET_RANGE[1] + 1e-6
    ]
    intervals_count = len(intervals)
    ratio = (
        round(len(in_range) / intervals_count, 6)
        if intervals_count
        else 0.0
    )
    variable_intervals = len({round(value, 3) for value in intervals}) > 1
    cadence_ok = bool(
        intervals_count >= 1
        and ratio >= 0.8
        and variable_intervals
    )
    duration = _as_float(plan.get("edited_duration_sec"), 0.0)
    if duration <= 0:
        duration = max(
            (
                _as_float(item.get("end_sec"), 0.0)
                for item in (*broll_items, *mograph_items, *camera_items)
            ),
            default=0.0,
        )
    max_visual_gap_sec, visual_gap_start, visual_gap_end = _visual_gap_metrics(
        visual_intervals,
        duration,
    )
    max_camera_fx_duration_sec = max(camera_durations, default=0.0)
    transcripts: list[Any] = []
    scene_map: Any = None
    for engine in ("vf_cut", "vf_decup"):
        raw_summary = engines.get(engine)
        summary = raw_summary if isinstance(raw_summary, Mapping) else {}
        transcript_raw = str(summary.get("edited_transcript_path") or "").strip()
        if transcript_raw:
            transcript_path = Path(transcript_raw).expanduser()
            if transcript_path.is_file():
                payload = _read_json_object_safe(transcript_path)
                if payload:
                    transcripts.append(payload)
        if scene_map is None:
            job_raw = str(summary.get("job_state_path") or "").strip()
            if job_raw:
                job_payload = _read_json_object_safe(Path(job_raw).expanduser())
                if job_payload.get("scene_map_path"):
                    try:
                        from vf_core.scene_map import load_scene_map

                        scene_map = load_scene_map(
                            Path(str(job_payload["scene_map_path"]))
                        )
                    except Exception:  # noqa: BLE001 - best-effort
                        scene_map = None
    screen_windows = _scene_window_windows(scene_map, duration) if duration > 0 else []
    eligible_windows = (
        _high_retention_windows(duration, screen_windows)
        if duration > 0
        else []
    )
    covered_windows = 0
    window_details: list[dict[str, Any]] = []
    for window_start, window_end in eligible_windows:
        has_video = any(
            kind == "video" and start < window_end and end > window_start
            for start, end, kind in broll_windows
        )
        has_image = any(
            kind == "image" and start < window_end and end > window_start
            for start, end, kind in broll_windows
        )
        covered = bool(has_video and has_image)
        if covered:
            covered_windows += 1
        window_details.append(
            {
                "start_sec": window_start,
                "end_sec": window_end,
                "has_video": has_video,
                "has_image": has_image,
                "covered": covered,
            }
        )
    sources_used = {"api": 0, "vault": 0}
    for engine in ("vf_cut", "vf_decup"):
        raw_summary = engines.get(engine)
        summary = raw_summary if isinstance(raw_summary, Mapping) else {}
        raw_sources = summary.get("broll_sources_used")
        if isinstance(raw_sources, Mapping):
            sources_used["api"] += int(raw_sources.get("api") or 0)
            sources_used["vault"] += int(raw_sources.get("vault") or 0)
    if sources_used["api"] == 0 and sources_used["vault"] == 0:
        for item in broll_items:
            reason = str(item.get("reason") or "").casefold()
            if (
                "api b-roll" in reason
                or "api_broll" in reason
                or "[api]" in reason
            ):
                sources_used["api"] += 1
            else:
                sources_used["vault"] += 1
    actual_collisions = 0
    for engine in ("vf_cut", "vf_decup"):
        engine_out = showcase_out / engine
        for result_path in (
            engine_out / "_dados" / "state" / "motion_apply_result.json",
            engine_out / "motion_apply_result.json",
        ):
            payload = _read_json_object_safe(result_path)
            value = payload.get("caption_collisions_avoided")
            numeric = int(value) if isinstance(value, (int, float)) and not isinstance(
                value, bool
            ) else 0
            actual_collisions = max(actual_collisions, numeric)
        caption_plan = _read_json_object_safe(
            engine_out / "_dados" / "legendas" / "captions_plan.json"
        )
        value = caption_plan.get("collision_shifts")
        numeric = int(value) if isinstance(value, (int, float)) and not isinstance(
            value, bool
        ) else 0
        actual_collisions = max(actual_collisions, numeric)
    plan_collisions = 0
    bottom_windows = [
        (
            _as_float(item.get("start_sec"), 0.0),
            _as_float(item.get("end_sec"), 0.0),
        )
        for item in mograph_items
        if str(item.get("params", {}).get("screen_zone") or "").casefold()
        == "bottom"
        or str(item.get("dock") or "").casefold() == "bottom"
        or str(item.get("template") or "")
        in {"lower_third", "lower_third_card"}
    ]
    sentence_windows = [
        (start, end)
        for transcript in transcripts
        for start, end, _text in _high_retention_sentences(transcript)
    ]
    if not sentence_windows and transcripts:
        sentences = [item for transcript in transcripts for item in (
            _high_retention_sentences(transcript)
        )]
        sentence_windows = [(s, e) for s, e, _t in sentences]
    for start, end in bottom_windows:
        if any(
            start < sentence_end and end > sentence_start
            for sentence_start, sentence_end in sentence_windows
        ) or not sentence_windows:
            plan_collisions += 1
    caption_collisions_avoided = max(actual_collisions, plan_collisions)
    expected_effects = [
        str(effect)
        for effect in (getattr(recipe, "allowed_camera_fx", ()) or ())
    ] if recipe is not None else list(_REQUIRED_CAMERA_FX)
    expected_effects = list(dict.fromkeys(expected_effects))
    used_effects = sorted(
        {
            str(item.get("effect") or "")
            for item in camera_items
            if str(item.get("effect") or "").strip()
        }
    )
    used_templates = sorted(
        {
            str(item.get("template") or "")
            for item in mograph_items
            if str(item.get("template") or "").strip()
        }
    )
    try:
        voice_polish = load_channel_profile(
            "bernardes_ai",
            search_from=workspace,
        ).voice_polish
    except Exception:  # noqa: BLE001 - report fallback
        voice_polish = "broadcast"
    return {
        "interval_sec": list(_HIGH_RETENTION_TARGET_RANGE),
        "target_interval_sec": list(_HIGH_RETENTION_TARGET_RANGE),
        "visual_events_count": len(event_starts),
        "visual_event_starts_sec": unique_starts,
        "intervals_count": intervals_count,
        "intervals_sec": intervals,
        "intervals_in_range_count": len(in_range),
        "intervals_in_range_ratio": ratio,
        "interval_min_sec": min(intervals) if intervals else 0.0,
        "interval_max_sec": max(intervals) if intervals else 0.0,
        "interval_avg_sec": (
            round(sum(intervals) / len(intervals), 3) if intervals else 0.0
        ),
        "variable_intervals": variable_intervals,
        "cadence_ok": cadence_ok,
        "broll_count": len(broll_items),
        "broll_video_count": broll_video_count,
        "broll_image_count": broll_image_count,
        "broll_sources_used": sources_used,
        "sfx_count": len(sfx_items),
        "mograph_count": len(mograph_items),
        "mograph_templates": used_templates,
        "mograph_distinct_count": len(used_templates),
        "mograph_distinct_ok": len(used_templates) >= 8
        if duration >= 60.0
        else True,
        "max_visual_gap_sec": round(max_visual_gap_sec, 3),
        "max_gap_between_visual_events_sec": round(max_visual_gap_sec, 3),
        "visual_gap_start_sec": round(visual_gap_start, 3),
        "visual_gap_end_sec": round(visual_gap_end, 3),
        "max_camera_fx_duration_sec": round(max_camera_fx_duration_sec, 3),
        "camera_fx_max_duration_sec": round(max_camera_fx_duration_sec, 3),
        "camera_fx_count": len(camera_items),
        "camera_fx_styles": used_effects,
        "camera_fx_styles_expected": expected_effects,
        "camera_fx_coverage_ok": set(expected_effects) <= set(used_effects)
        if expected_effects
        else True,
        "eligible_45s_windows": len(eligible_windows),
        "eligible_45s_windows_detail": window_details,
        "covered_45s_windows": covered_windows,
        "window_coverage_ok": covered_windows == len(eligible_windows),
        "caption_collisions_avoided": caption_collisions_avoided,
        "voice_polish": voice_polish,
        "offline": bool(offline),
        "plan_path": plan_path,
        "plan_duration_sec": round(duration, 6),
    }


def _engine_broll_sources_used(
    plan: Any,
    *,
    job_path: Path | None,
    job_payload: Mapping[str, Any],
    api_info: Mapping[str, Any] | None = None,
) -> dict[str, int]:
    counts = {"api": 0, "vault": 0}
    for item in getattr(plan, "brolls", ()) or ():
        reason = str(getattr(item, "reason", "") or "").casefold()
        if "api b-roll" in reason or "api_broll" in reason:
            counts["api"] += 1
        else:
            counts["vault"] += 1
    manifest_raw = ""
    manifests = job_payload.get("manifests")
    if isinstance(manifests, Mapping):
        manifest_raw = str(manifests.get("broll") or "").strip()
    manifest_payload: Mapping[str, Any] = {}
    if manifest_raw:
        manifest_path = Path(manifest_raw).expanduser()
        if not manifest_path.is_absolute() and job_path is not None:
            manifest_path = job_path.parent / manifest_path
        if manifest_path.is_file():
            manifest_payload = _read_json_object_safe(manifest_path)
    actual = {"api": 0, "vault": 0}
    raw_assets = manifest_payload.get("assets") if manifest_payload else None
    if isinstance(raw_assets, list):
        for raw in raw_assets:
            if not isinstance(raw, Mapping):
                continue
            provider = str(raw.get("provider") or "").strip().casefold()
            if provider in _VAULT_BROLL_PROVIDER_NAMES:
                actual["vault"] += 1
            else:
                actual["api"] += 1
    if actual["api"] + actual["vault"] > 0:
        return actual
    if isinstance(api_info, Mapping) and counts["api"] == 0:
        api_used = api_info.get("broll_sources_used")
        if isinstance(api_used, Mapping) and counts["vault"] == 0:
            raw_api = int(api_used.get("api") or 0)
            if raw_api > 0:
                counts["api"] = min(raw_api, len(getattr(plan, "brolls", ()) or ()))
    return counts



_SFX_CATEGORY_TAGS: dict[str, tuple[str, ...]] = {
    "whoosh": ("sfx:whoosh", "sfx:swoosh"),
    "swoosh": ("sfx:whoosh", "sfx:swoosh"),
    "click": ("sfx:click",),
    "pop": ("sfx:pop",),
    "hit": ("sfx:impact", "sfx:hit"),
}


def _record_matches_sfx_category(record: Mapping[str, Any], category: str) -> bool:
    desired = set(_SFX_CATEGORY_TAGS.get(category, ()))
    if not desired:
        return False
    tags = {
        str(tag).casefold()
        for tag in (record.get("tags") or [])
        if str(tag).strip()
    }
    required = str(record.get("required_tag") or "").strip().casefold()
    if required:
        tags.add(required)
    return bool(tags & desired)


def _sfx_category_variants(event: Mapping[str, Any], index: int) -> tuple[str, ...]:
    if str(event.get("kind") or "") == "broll":
        return ("whoosh", "swoosh")
    template = str(event.get("template") or "").casefold()
    if "kpi" in template or "callout" in template:
        return ("hit",)
    return ("click", "pop") if index % 2 == 0 else ("pop", "click")


def _sfx_record_category(record: Mapping[str, Any]) -> str:
    for category in ("whoosh", "click", "pop", "hit"):
        if _record_matches_sfx_category(record, category):
            return category
    return ""


def _select_sfx_record(
    records: Sequence[Mapping[str, Any]],
    categories: Sequence[str],
    *,
    recent_ids: Sequence[int],
    index: int,
) -> tuple[Mapping[str, Any], str]:
    blocked = set(int(value) for value in recent_ids)
    fallback: tuple[Mapping[str, Any], str] | None = None
    for category in categories:
        matches = [
            record
            for record in records
            if _record_matches_sfx_category(record, category)
        ]
        if not matches:
            continue
        available = [
            record
            for record in matches
            if int(record.get("id") or 0) not in blocked
        ]
        if available:
            chosen = available[index % len(available)]
            return chosen, _sfx_record_category(chosen) or category
        if fallback is None:
            fallback = (
                matches[index % len(matches)],
                _sfx_record_category(matches[index % len(matches)])
                or category,
            )
    available_all = [
        record
        for record in records
        if int(record.get("id") or 0) not in blocked
    ]
    if available_all:
        chosen = available_all[index % len(available_all)]
        return chosen, _sfx_record_category(chosen)
    if fallback is not None:
        return fallback
    pool = list(records)
    chosen = pool[index % len(pool)]
    return chosen, _sfx_record_category(chosen)

def _select_sfx_event_candidates(
    candidates: Sequence[Mapping[str, Any]],
    *,
    target_count: int,
    duration: float,
    min_gap_sec: float,
) -> list[dict[str, Any]]:
    ordered: list[dict[str, Any]] = []
    for raw in sorted(
        (dict(item) for item in candidates),
        key=lambda item: (
            float(item.get("at_sec") or 0.0),
            str(item.get("slot_id") or ""),
        ),
    ):
        moment = float(raw.get("at_sec") or 0.0)
        if ordered and abs(
            moment - float(ordered[-1].get("at_sec") or 0.0)
        ) < max(0.5, min_gap_sec) - 1e-9:
            continue
        ordered.append(raw)
    if not ordered or target_count <= 0:
        return []
    if len(ordered) <= target_count:
        chosen = list(ordered)
    else:
        picked: list[dict[str, Any]] = []
        used: set[int] = set()
        for bucket in range(target_count):
            center = (
                (bucket + 0.5) / max(1, target_count)
            ) * max(0.001, float(duration))
            best_idx: int | None = None
            best_score: float | None = None
            for index, item in enumerate(ordered):
                if index in used:
                    continue
                score = abs(float(item.get("at_sec") or 0.0) - center)
                if best_score is None or score < best_score:
                    best_score = score
                    best_idx = index
            if best_idx is not None:
                used.add(best_idx)
                picked.append(ordered[best_idx])
        picked.sort(
            key=lambda item: (
                float(item.get("at_sec") or 0.0),
                str(item.get("slot_id") or ""),
            )
        )
        chosen = picked
    selected: list[dict[str, Any]] = []
    for item in chosen:
        moment = float(item.get("at_sec") or 0.0)
        if selected and (
            moment - float(selected[-1].get("at_sec") or 0.0)
            < min_gap_sec - 1e-9
        ):
            continue
        selected.append(item)
    chosen = selected
    max_gap = 35.0
    for _ in range(len(ordered) + 1):
        points = (
            [0.0]
            + [float(item.get("at_sec") or 0.0) for item in chosen]
            + [max(float(duration), 0.0)]
        )
        gap_index = 0
        gap_value = 0.0
        for index in range(len(points) - 1):
            value = points[index + 1] - points[index]
            if value > gap_value:
                gap_value = value
                gap_index = index
        if gap_value <= max_gap + 1e-9:
            break
        low = points[gap_index]
        high = points[gap_index + 1]
        chosen_ids = {str(item.get("slot_id") or "") for item in chosen}
        midpoint = (low + high) / 2.0
        options = [
            item
            for item in ordered
            if str(item.get("slot_id") or "") not in chosen_ids
            and low < float(item.get("at_sec") or 0.0) < high
            and all(
                abs(
                    float(item.get("at_sec") or 0.0)
                    - float(other.get("at_sec") or 0.0)
                )
                >= min_gap_sec - 1e-9
                for other in chosen
            )
        ]
        if not options:
            break
        chosen.append(
            min(
                options,
                key=lambda item: (
                    abs(float(item.get("at_sec") or 0.0) - midpoint),
                    str(item.get("slot_id") or ""),
                ),
            )
        )
        chosen.sort(
            key=lambda item: (
                float(item.get("at_sec") or 0.0),
                str(item.get("slot_id") or ""),
            )
        )
    return chosen

def build_high_retention_showcase_plan(
    transcript: Any,
    scene_map: Any = None,
    vault_assets: Any = None,
    api_brolls: Any = None,
    *,
    duration: float | None = None,
    edited_duration_sec: float | None = None,
    recipe: Any = None,
    vault_enum: Any = None,
    vault_info: Mapping[str, Any] | None = None,
    screenshot_path: str = "",
    recipe_slug: str = RECIPE_SLUG,
    max_unique_mograph_cards: int = 18,
    caption_style_rotation: Sequence[str] | None = None,
    caption_size_rotation: Sequence[str] | None = None,
) -> Any:
    """Build a deterministic high-retention EditPlan from the transcript."""
    from vf_core.edit_plan import EditPlan, validate_edit_plan
    from vf_core.recipe_spec import load_recipe_spec

    sentences = _high_retention_sentences(transcript)
    if duration is None:
        duration = edited_duration_sec
    resolved_duration = _as_float(duration, 0.0)
    if resolved_duration <= 0:
        resolved_duration = _high_retention_duration(transcript, sentences)
    if resolved_duration < 5.3:
        raise ShowcaseError(
            "high_retention_duration_too_short",
            f"{resolved_duration:.3f}s",
        )
    if recipe is None:
        recipe = load_recipe_spec(ROOT / "recipes" / f"{recipe_slug}.md")
    if vault_enum is None:
        catalog_payload = None
        for source in (vault_assets, vault_info):
            if isinstance(source, Mapping) and isinstance(
                source.get("catalog"), Mapping
            ):
                catalog_payload = source.get("catalog")
                break
        if catalog_payload is not None:
            from vf_core.contracts import VaultEnumCatalog

            vault_enum = VaultEnumCatalog.model_validate(catalog_payload)
        else:
            vault_enum = _default_vault_enum()
    sentences = [
        (
            max(0.0, float(start)),
            min(float(resolved_duration), float(end)),
            str(text),
        )
        for start, end, text in sentences
        if float(start) < float(resolved_duration) and float(end) > 0.0
    ]
    sentences = [
        (start, end, text)
        for start, end, text in sentences
        if end > start
    ]
    if not sentences and resolved_duration > 0:
        cursor = 0.0
        while cursor < resolved_duration - 0.5:
            end = min(resolved_duration, cursor + 4.5)
            sentences.append(
                (cursor, end, f"Conteúdo do vídeo {int(cursor // 4.5) + 1}")
            )
            cursor = end
    assets = _collect_high_retention_vault_assets(
        vault_assets,
        vault_info,
        vault_enum,
    )
    videos = assets["videos"]
    images = assets["images"]
    sfx_records = assets["sfx"]
    music_records = assets["music"]
    api_pool = _normalize_api_brolls(api_brolls)
    screen_windows = _scene_window_windows(scene_map, resolved_duration)
    allowed_effects = [
        str(effect)
        for effect in (getattr(recipe, "allowed_camera_fx", ()) or ())
        if str(effect).strip()
    ]
    allowed_effects = list(dict.fromkeys(allowed_effects))
    allowed_templates = [
        str(template)
        for template in (
            getattr(recipe, "allowed_mograph_templates", ()) or ()
        )
        if str(template).strip()
    ]
    allow_site_3d = bool(getattr(recipe, "allow_site_3d", True))
    template_sequence = [
        template
        for template in _HIGH_RETENTION_MOGRAPH_SEQUENCE
        if template in allowed_templates
        and (template != "site_3d" or allow_site_3d)
    ]
    if len(template_sequence) < min(8, len(allowed_templates)):
        for template in allowed_templates:
            if template not in template_sequence and (
                template != "site_3d" or allow_site_3d
            ):
                template_sequence.append(template)
            if len(template_sequence) >= 8:
                break
    if not template_sequence:
        template_sequence = ["lower_third"]

    def _sentence_excerpt(start_sec: float, end_sec: float) -> str:
        for sentence_start, sentence_end, text in sentences:
            if sentence_start < end_sec and sentence_end > start_sec:
                excerpt = _short_text_excerpt(text, 8)
                if excerpt:
                    return excerpt
        return _short_text_excerpt(
            f"VideoFlow Studio {int(start_sec)}",
            4,
        )

    brolls_payload: list[dict[str, Any]] = []
    mographs_payload: list[dict[str, Any]] = []
    camera_payload: list[dict[str, Any]] = []

    if resolved_duration < 60.0:
        b_min, b_max = (
            float(recipe.broll_duration_sec[0]),
            float(recipe.broll_duration_sec[1]),
        )
        m_min, m_max = (
            float(recipe.mograph_duration_sec[0]),
            float(recipe.mograph_duration_sec[1]),
        )
        b_duration = min(
            b_max,
            max(b_min, min(resolved_duration * 0.34, 3.0)),
        )
        m_duration = min(
            m_max,
            max(m_min, min(resolved_duration * 0.34, 2.8)),
        )
        block_duration = max(b_duration, m_duration)
        block_gap = 0.1
        first_start = min(
            0.25,
            max(
                0.02,
                (
                    resolved_duration
                    - 2.0 * block_duration
                    - block_gap
                    - 0.02
                )
                * 0.4,
            ),
        )
        second_start = min(
            max(0.02, resolved_duration - block_duration - 0.02),
            max(
                first_start + block_duration + block_gap,
                resolved_duration * 0.54,
            ),
        )
        second_start = max(first_start + block_duration + 0.02, second_start)
        if str(getattr(recipe, "captions_mode", "smart")) == "smart":
            caption_spans: list[tuple[float, float]] = []
            for start_index in range(len(sentences)):
                span_start = float(sentences[start_index][0])
                for end_index in range(start_index, len(sentences)):
                    span_end = float(sentences[end_index][1])
                    if span_end - span_start > 8.5 + 1e-9:
                        break
                    if span_end - span_start >= 2.2 - 1e-9:
                        caption_spans.append((span_start, span_end))

            def _blocks_leave_caption_window(
                block_first: float,
                block_second: float,
            ) -> bool:
                blocks = [
                    (
                        max(0.0, float(start)),
                        min(
                            resolved_duration,
                            float(start) + block_duration,
                        ),
                    )
                    for start in (block_first, block_second)
                ]
                return any(
                    not any(
                        span_start < block_end
                        and span_end > block_start
                        for block_start, block_end in blocks
                    )
                    for span_start, span_end in caption_spans
                )

            early_second_start = min(
                max(0.02, resolved_duration - block_duration - 0.02),
                first_start + block_duration + block_gap,
            )
            candidates: list[tuple[float, float]] = [
                (first_start, second_start),
                (first_start, early_second_start),
            ]
            for span_start, span_end in caption_spans:
                after_start = span_end + 0.05
                candidates.append(
                    (
                        after_start,
                        after_start + block_duration + block_gap,
                    )
                )
                before_second = span_start - block_duration - 0.05
                candidates.append(
                    (
                        before_second - block_duration - block_gap,
                        before_second,
                    )
                )
                if (
                    first_start + block_duration + 0.05 <= span_start
                    and after_start + block_duration
                    <= resolved_duration - 0.02
                ):
                    candidates.append((first_start, after_start))
                if (
                    before_second >= 0.02
                    and after_start + block_duration
                    <= resolved_duration - 0.02
                ):
                    candidates.append((before_second, after_start))
            for cand_first, cand_second in candidates:
                if (
                    cand_first < 0.02 - 1e-9
                    or cand_second
                    < cand_first + block_duration + 0.02 - 1e-9
                    or cand_second + block_duration
                    > resolved_duration - 0.01
                ):
                    continue
                gap = cand_second - (cand_first + block_duration)
                if 0.25 - 1e-9 <= gap < 3.0 - 1e-9:
                    continue
                if not _blocks_leave_caption_window(
                    cand_first,
                    cand_second,
                ):
                    continue
                first_start = cand_first
                second_start = cand_second
                break
        broll_slots = [(first_start, "video"), (second_start, "image")]
        for index, (slot_start, kind) in enumerate(broll_slots):
            slot_end = min(resolved_duration, slot_start + b_duration)
            if slot_end - slot_start < b_min:
                slot_end = min(resolved_duration, slot_start + b_min)
            if slot_end <= slot_start:
                continue
            pool_records = videos if kind == "video" else images
            if not pool_records:
                kind = "image" if kind == "video" else "video"
                pool_records = videos if kind == "video" else images
            if not pool_records:
                continue
            record = pool_records[index % len(pool_records)]
            tag = _pick_allowed_tag(
                record,
                vault_enum,
                ("video", "image"),
                "tema:tech",
            )
            brolls_payload.append(
                {
                    "slot_id": f"broll_{index + 1:02d}",
                    "start_sec": round(slot_start, 3),
                    "end_sec": round(slot_end, 3),
                    "source": "vault_id",
                    "kind": kind,
                    "vault_asset_id": int(record.get("id") or 0),
                    "required_tags": [tag] if tag else [],
                    "query": _sentence_excerpt(slot_start, slot_end),
                    "motion": _HIGH_RETENTION_KEN_BURNS[
                        index % len(_HIGH_RETENTION_KEN_BURNS)
                    ],
                    "pip_narrator": True,
                    "pip_corner": "top_right" if index % 2 == 0 else "top_left",
                    "reason": (
                        f"Alta retenção B-roll {kind} "
                        f"{'foto' if kind == 'image' else 'vídeo'}"
                    ),
                }
            )
        mograph_templates = list(
            template_sequence[: min(2, len(template_sequence))]
        )
        if (
            "site_3d" in template_sequence
            and "site_3d" not in mograph_templates
        ):
            if len(mograph_templates) >= 2:
                mograph_templates[-1] = "site_3d"
            else:
                mograph_templates.append("site_3d")
        for index, template in enumerate(mograph_templates):
            base_start = min(
                first_start if index == 0 else second_start,
                max(0.0, resolved_duration - m_min),
            )
            duration_m = min(
                m_duration,
                max(m_min, resolved_duration - base_start),
            )
            end_m = min(resolved_duration, base_start + duration_m)
            excerpt = _sentence_excerpt(base_start, end_m)
            mographs_payload.append(
                {
                    "slot_id": f"mograph_{index + 1:02d}",
                    "start_sec": round(base_start, 3),
                    "end_sec": round(end_m, 3),
                    "template": template,
                    "params": _mograph_context_params(
                        template,
                        excerpt,
                        screenshot_path=screenshot_path,
                    ),
                    "dock": (
                        "bottom"
                        if template in {"lower_third", "lower_third_card"}
                        else "auto"
                    ),
                    "alpha": True,
                    "sync_sfx_tag": "sfx:whoosh" if index == 0 else "sfx:pop",
                    "reason": f"Alta retenção MoGraph {template}",
                }
            )
        camera_count = max(
            1,
            min(
                len(allowed_effects),
                _max_camera_fx_windows(resolved_duration),
                max(
                    1,
                    int(
                        round(
                            len(allowed_effects)
                            * resolved_duration
                            / 90.0
                        )
                    ),
                ),
            ),
        )
        camera_effects = (allowed_effects or list(_REQUIRED_CAMERA_FX))[
            :camera_count
        ]
        window_margin = 0.08
        camera_end_limit = max(
            window_margin + 0.05,
            resolved_duration - 0.5,
        )
        if len(camera_effects) == 1:
            per_camera = max(
                0.12,
                min(
                    1.5,
                    (resolved_duration - 0.2) / max(1, len(camera_effects)),
                ),
            )
            camera_windows = [
                (
                    window_margin,
                    min(
                        camera_end_limit,
                        window_margin + max(0.1, per_camera - 0.04),
                    ),
                )
            ]
        else:
            available = max(
                0.0,
                camera_end_limit - window_margin,
            )
            min_gap = _MIN_CAMERA_FX_SPACING_SEC
            per_camera = min(
                4.5,
                max(
                    0.5,
                    (
                        available
                        - min_gap * (len(camera_effects) - 1)
                    )
                    / len(camera_effects),
                ),
            )
            step = (
                (available - per_camera) / (len(camera_effects) - 1)
                if len(camera_effects) > 1
                else 0.0
            )
            camera_windows = [
                (
                    window_margin + index * step,
                    min(
                        camera_end_limit,
                        window_margin + index * step + per_camera,
                    ),
                )
                for index in range(len(camera_effects))
            ]
        for index, effect in enumerate(camera_effects):
            start, end = camera_windows[index]
            if end <= start:
                continue
            camera_payload.append(
                {
                    "slot_id": f"camera_{index + 1:02d}",
                    "start_sec": round(start, 3),
                    "end_sec": round(end, 3),
                    "effect": effect,
                    "intensity": 1.06,
                    "reason": f"Alta retenção camera_fx {effect}",
                }
            )
    else:
        eligible_windows = _high_retention_windows(
            resolved_duration,
            screen_windows,
        )
        video_capacity, image_capacity = _broll_pool_capacity(
            videos,
            images,
            api_pool,
        )
        total_broll_capacity = video_capacity + image_capacity
        max_broll_pairs = max(0, total_broll_capacity // 2)
        desired_broll_pairs = min(len(eligible_windows), max_broll_pairs)
        selected_broll_windows = _evenly_spaced_items(
            eligible_windows,
            desired_broll_pairs,
        )
        if desired_broll_pairs < len(eligible_windows):
            import warnings as _warnings

            _warnings.warn(
                "broll_pool_limited: "
                f"pairs={desired_broll_pairs}<windows={len(eligible_windows)} "
                f"videos={video_capacity} images={image_capacity}",
                RuntimeWarning,
                stacklevel=2,
            )
        broll_count = max(0, 2 * desired_broll_pairs)
        camera_count = (
            len(allowed_effects)
            if resolved_duration >= 90.0
            else max(
                1,
                min(
                    len(allowed_effects),
                    int(round(len(allowed_effects) * resolved_duration / 90.0)),
                ),
            )
        )
        camera_count = min(
            camera_count,
            _max_camera_fx_windows(resolved_duration),
        )
        mograph_target = (
            max(8, int(math.ceil(resolved_duration / 45.0)))
            if resolved_duration >= 60.0
            else 2
        )
        mograph_min = min(
            len(template_sequence),
            max(1, int(max_unique_mograph_cards)),
            mograph_target,
        )
        mograph_min = max(1, mograph_min)
        target_slots = max(
            1,
            int(round(resolved_duration / 5.4)) + 1,
        )
        min_required_disjoint = broll_count + camera_count + mograph_min
        max_slots_by_min_gap = (
            max(
                1,
                int(
                    (
                        resolved_duration
                        - 0.5
                        - 2.6
                        - 0.15
                    )
                    // 4.0
                )
                + 1,
            )
        )
        overlap_mograph = min_required_disjoint > max_slots_by_min_gap
        if overlap_mograph:
            slot_count = max(broll_count + camera_count, target_slots)
        else:
            slot_count = max(min_required_disjoint, target_slots)
        slot_count = min(slot_count, max_slots_by_min_gap)
        slot_count = max(slot_count, 1)
        starts = _high_retention_schedule(
            duration=resolved_duration,
            slot_count=slot_count,
            sentences=sentences,
        )
        slot_count = len(starts)
        broll_slot_map: dict[int, str] = {}
        remaining_indices = list(range(slot_count))
        broll_lookahead = 5.5

        def _pick_broll_slot(
            *,
            window_start: float,
            window_end: float,
            target: float,
        ) -> int | None:
            def _free(candidates: Sequence[int]) -> list[int]:
                return [
                    index
                    for index in candidates
                    if not _overlaps_windows(
                        starts[index],
                        starts[index] + broll_lookahead,
                        screen_windows,
                    )
                ]

            pool = _free(
                [
                    index
                    for index in remaining_indices
                    if window_start - 0.01 <= starts[index] < window_end - 0.01
                ]
            )
            if not pool:
                pool = _free(
                    [
                        index
                        for index in remaining_indices
                        if window_start - 1.0 <= starts[index] < window_end
                    ]
                )
            if not pool:
                pool = _free(remaining_indices)
            if not pool:
                return None
            return min(
                pool,
                key=lambda idx: (
                    abs(starts[idx] - target),
                    idx,
                ),
            )

        for window_start, window_end in selected_broll_windows:
            window_span = max(0.0, window_end - window_start)
            video_target = window_start + min(
                0.25,
                max(0.05, window_span * 0.02),
            )
            image_target = window_start + max(0.5, window_span * 0.56)
            pair_choices: list[tuple[int, str]] = []
            for kind, target in (
                ("video", video_target),
                ("image", image_target),
            ):
                chosen = _pick_broll_slot(
                    window_start=window_start,
                    window_end=window_end,
                    target=target,
                )
                if chosen is None:
                    break
                pair_choices.append((chosen, kind))
                remaining_indices.remove(chosen)
            if len(pair_choices) == 2:
                for chosen, kind in pair_choices:
                    broll_slot_map[chosen] = kind
            else:
                for chosen, _kind in pair_choices:
                    remaining_indices.append(chosen)
        while len(broll_slot_map) < broll_count and remaining_indices:
            free = [
                index
                for index in remaining_indices
                if not _overlaps_windows(
                    starts[index],
                    starts[index] + broll_lookahead,
                    screen_windows,
                )
            ]
            if not free:
                break
            chosen = free[len(broll_slot_map) % len(free)]
            broll_slot_map[chosen] = (
                "video" if len(broll_slot_map) % 2 == 0 else "image"
            )
            remaining_indices.remove(chosen)
        remaining_sorted = sorted(remaining_indices, key=lambda idx: starts[idx])
        mograph_templates = [
            template_sequence[index % len(template_sequence)]
            for index in range(mograph_min)
        ]
        broll_windows = _high_retention_broll_windows(
            broll_slot_map=broll_slot_map,
            starts=starts,
            duration=resolved_duration,
            recipe=recipe,
            screen_windows=screen_windows,
        )
        mograph_slots = _select_high_retention_mograph_slots(
            candidates=remaining_sorted,
            starts=starts,
            templates=mograph_templates,
            broll_windows=broll_windows,
            duration=resolved_duration,
            recipe=recipe,
            sentence_excerpt=_sentence_excerpt,
            screenshot_path=screenshot_path,
        )
        if len(mograph_slots) < mograph_min:
            missing = mograph_min - len(mograph_slots)
            used_mograph = set(mograph_slots)
            for missing_index in range(missing):
                target = (
                    (missing_index + 0.5) / max(1, missing)
                ) * resolved_duration
                available = [
                    idx
                    for idx in remaining_sorted
                    if idx not in used_mograph
                ]
                if not available:
                    break
                chosen = min(
                    available,
                    key=lambda idx: (abs(starts[idx] - target), starts[idx]),
                )
                mograph_slots.append(chosen)
                used_mograph.add(chosen)
            mograph_slots.sort(key=lambda idx: starts[idx])
        mograph_set = set(mograph_slots)
        if overlap_mograph:
            camera_slots = list(remaining_sorted)
        else:
            camera_slots = [
                slot_index
                for slot_index in remaining_sorted
                if slot_index not in mograph_set
            ]
            if len(camera_slots) < camera_count:
                for slot_index in remaining_sorted:
                    if slot_index in camera_slots:
                        continue
                    camera_slots.append(slot_index)
                    if len(camera_slots) >= camera_count:
                        break
                camera_slots.sort(key=lambda idx: starts[idx])
            camera_slots = sorted(camera_slots, key=lambda idx: starts[idx])
        if not overlap_mograph and camera_slots:
            swapped = False
            early_camera = [
                idx
                for idx in camera_slots
                if float(starts[idx]) < 8.0 - 1e-9
            ]
            for early in sorted(early_camera, key=lambda idx: starts[idx]):
                if early not in camera_slots:
                    continue
                swap_candidates = sorted(
                    mograph_slots,
                    key=lambda idx: (
                        0
                        if 8.0 - 1e-9 <= float(starts[idx]) <= 18.0 + 1e-9
                        else 1,
                        abs(float(starts[idx]) - 12.0),
                        float(starts[idx]),
                    ),
                )
                if not swap_candidates:
                    camera_slots.remove(early)
                    swapped = True
                    continue
                swap_slot = swap_candidates[0]
                mograph_slots = [
                    early if idx == swap_slot else idx
                    for idx in mograph_slots
                ]
                camera_slots.remove(early)
                camera_slots.append(swap_slot)
                swapped = True
            if swapped:
                camera_slots = sorted(
                    set(camera_slots),
                    key=lambda idx: starts[idx],
                )
                mograph_slots = sorted(
                    set(mograph_slots),
                    key=lambda idx: starts[idx],
                )
                mograph_set = set(mograph_slots)
        api_candidates_by_kind: dict[str, list[dict[str, Any]]] = {}
        for candidate in api_pool:
            candidate_kind = str(candidate.get("kind") or "").casefold()
            if candidate_kind in {"video", "image"}:
                api_candidates_by_kind.setdefault(candidate_kind, []).append(
                    candidate
                )
        api_used_by_kind: dict[str, int] = {}
        used_source_keys: set[str] = set()
        used_broll_queries: set[str] = set()
        broll_index = 0
        for slot_index in sorted(broll_slot_map):
            kind = broll_slot_map[slot_index]
            start = starts[slot_index]
            next_start = (
                starts[slot_index + 1]
                if slot_index + 1 < slot_count
                else None
            )
            end = start + _high_retention_event_duration(
                kind="broll",
                start=start,
                next_start=next_start,
                duration=resolved_duration,
                recipe=recipe,
                index=broll_index,
            )
            if end > resolved_duration:
                end = resolved_duration
            if screen_windows and _overlaps_windows(
                start, end, screen_windows
            ):
                next_screen = min(
                    (
                        screen_start
                        for screen_start, _screen_end in screen_windows
                        if screen_start > start + 1e-9
                    ),
                    default=None,
                )
                if next_screen is not None:
                    end = min(end, next_screen - 0.02)
                if end - start < float(recipe.broll_duration_sec[0]):
                    continue
            if end <= start:
                continue
            records = videos if kind == "video" else images
            kind_api_candidates = api_candidates_by_kind.get(kind, [])
            api_candidate: dict[str, Any] | None = None
            record: dict[str, Any] | None = None
            source_in_sec = 0.0
            unused_api = [
                candidate
                for candidate in kind_api_candidates
                if _api_candidate_source_key(candidate) not in used_source_keys
            ]
            if unused_api:
                cursor = api_used_by_kind.get(kind, 0)
                api_candidate = unused_api[cursor % len(unused_api)]
                api_used_by_kind[kind] = cursor + 1
                used_source_keys.add(
                    _api_candidate_source_key(api_candidate)
                )
            else:
                record = next(
                    (
                        item
                        for item in records
                        if f"vault:{item.get('id')}" not in used_source_keys
                    ),
                    None,
                )
            if api_candidate is None and record is None:
                complement_kind = "image" if kind == "video" else "video"
                complement_records = (
                    images if kind == "video" else videos
                )
                complement_api = [
                    candidate
                    for candidate in api_candidates_by_kind.get(
                        complement_kind,
                        [],
                    )
                    if _api_candidate_source_key(candidate)
                    not in used_source_keys
                ]
                if complement_api:
                    kind = complement_kind
                    cursor = api_used_by_kind.get(kind, 0)
                    api_candidate = complement_api[cursor % len(complement_api)]
                    api_used_by_kind[kind] = cursor + 1
                    used_source_keys.add(
                        _api_candidate_source_key(api_candidate)
                    )
                else:
                    record = next(
                        (
                            item
                            for item in complement_records
                            if f"vault:{item.get('id')}"
                            not in used_source_keys
                        ),
                        None,
                    )
                    if record is not None:
                        kind = complement_kind
            if api_candidate is None and record is None:
                continue
            if record is not None:
                used_source_keys.add(f"vault:{record.get('id')}")
            if api_candidate is not None:
                query = str(
                    api_candidate.get("query")
                    or api_candidate.get("title")
                    or _sentence_excerpt(start, end)
                ).strip()
                if not query:
                    query = _sentence_excerpt(start, end)
                if query.casefold() in used_broll_queries:
                    query = f"{query} scene {broll_index + 1}"
                used_broll_queries.add(query.casefold())
                provider = str(api_candidate.get("provider") or "api")
                if source_in_sec > 0.0:
                    raw_duration = _as_float(
                        api_candidate.get("duration_sec"),
                        0.0,
                    )
                    if raw_duration > 0.0:
                        source_in_sec = min(
                            source_in_sec,
                            max(0.0, raw_duration - (end - start)),
                        )
                    else:
                        source_in_sec = 0.0
                reason = (
                    f"API b-roll {provider} "
                    f"{'foto' if kind == 'image' else 'vídeo'} "
                    f"{query}"
                )
                if source_in_sec > 0.0:
                    reason += f" source_in_sec={source_in_sec:.3f}"
                payload = {
                    "slot_id": f"broll_{broll_index + 1:02d}",
                    "start_sec": round(start, 3),
                    "end_sec": round(end, 3),
                    "source": "vault_tags",
                    "kind": kind,
                    "vault_asset_id": None,
                    "required_tags": [],
                    "query": query,
                    "motion": _HIGH_RETENTION_KEN_BURNS[
                        broll_index % len(_HIGH_RETENTION_KEN_BURNS)
                    ],
                    "pip_narrator": broll_index % 3 != 0,
                    "pip_corner": (
                        "top_right" if broll_index % 2 == 0 else "top_left"
                    ),
                    "reason": reason,
                }
            else:
                tag = _pick_allowed_tag(
                    record,
                    vault_enum,
                    ("video", "image"),
                    "tema:tech",
                )
                payload = {
                    "slot_id": f"broll_{broll_index + 1:02d}",
                    "start_sec": round(start, 3),
                    "end_sec": round(end, 3),
                    "source": "vault_id",
                    "kind": kind,
                    "vault_asset_id": int(record.get("id") or 0) or None,
                    "required_tags": [tag] if tag else [],
                    "query": _sentence_excerpt(start, end),
                    "motion": _HIGH_RETENTION_KEN_BURNS[
                        broll_index % len(_HIGH_RETENTION_KEN_BURNS)
                    ],
                    "pip_narrator": broll_index % 3 != 0,
                    "pip_corner": (
                        "top_right" if broll_index % 2 == 0 else "top_left"
                    ),
                    "reason": (
                        f"Alta retenção B-roll "
                        f"{'foto' if kind == 'image' else 'vídeo'} "
                        f"{_sentence_excerpt(start, end)}"
                    ),
                }
            brolls_payload.append(payload)
            broll_index += 1
        mograph_index = 0
        for slot_index in mograph_slots[:mograph_min]:
            start = starts[slot_index]
            next_start = (
                starts[slot_index + 1]
                if slot_index + 1 < slot_count
                else None
            )
            template = mograph_templates[
                mograph_index % len(mograph_templates)
            ]
            planned = _high_retention_mograph_window(
                template=template,
                start=start,
                next_start=next_start,
                duration=resolved_duration,
                recipe=recipe,
                index=mograph_index,
                sentence_excerpt=_sentence_excerpt,
                screenshot_path=screenshot_path,
            )
            if planned is None:
                continue
            end, excerpt, params = planned
            mographs_payload.append(
                {
                    "slot_id": f"mograph_{mograph_index + 1:02d}",
                    "start_sec": round(start, 3),
                    "end_sec": round(end, 3),
                    "template": template,
                    "params": params,
                    "dock": (
                        "bottom"
                        if template in {"lower_third", "lower_third_card"}
                        else "auto"
                    ),
                    "alpha": True,
                    "sync_sfx_tag": "",
                    "reason": (
                        f"Alta retenção MoGraph {template} {excerpt}"
                    ),
                }
            )
            mograph_index += 1
        effects_pool = allowed_effects or list(_REQUIRED_CAMERA_FX)
        from vf_mograph.camera_fx import camera_fx_effect_sequence

        scheduled_effects = camera_fx_effect_sequence(
            effects_pool,
            max(1, len(camera_slots)),
            seed=int(round(resolved_duration * 1000.0)),
        )
        for camera_index, slot_index in enumerate(camera_slots):
            start = starts[slot_index]
            next_start = (
                starts[slot_index + 1]
                if slot_index + 1 < slot_count
                else None
            )
            end = start + _high_retention_event_duration(
                kind="camera",
                start=start,
                next_start=next_start,
                duration=resolved_duration,
                recipe=recipe,
                index=camera_index,
            )
            end = min(
                end,
                max(0.0, resolved_duration - 0.5),
                start + 5.0 - 0.05,
            )
            if camera_index + 1 < len(camera_slots):
                next_camera_start = float(starts[camera_slots[camera_index + 1]])
                max_end = (
                    next_camera_start - _MIN_CAMERA_FX_SPACING_SEC - 0.01
                )
                if max_end > start:
                    end = min(end, max_end)
            if end <= start:
                continue
            effect = scheduled_effects[camera_index]
            camera_payload.append(
                {
                    "slot_id": f"camera_{camera_index + 1:02d}",
                    "start_sec": round(start, 3),
                    "end_sec": round(end, 3),
                    "effect": effect,
                    "intensity": 1.06,
                    "reason": f"Alta retenção camera_fx {effect}",
                }
            )
    sfx_payload: list[dict[str, Any]] = []
    music_payload: list[dict[str, Any]] = []
    if getattr(recipe, "sfx_enabled", False):
        gap = max(
            0.0,
            _as_float(getattr(recipe, "sfx_min_gap_sec", 3.0), 3.0),
        )
        if resolved_duration >= 60.0:
            target_sfx_count = min(
                24,
                max(10, int(math.ceil(resolved_duration / 12.0))),
            )
            candidate_events: list[dict[str, Any]] = [
                {
                    "slot_id": str(item["slot_id"]),
                    "at_sec": round(float(item["start_sec"]) + 0.05, 3),
                    "kind": "broll",
                    "template": "",
                }
                for item in brolls_payload
            ]
            candidate_events.extend(
                {
                    "slot_id": str(item["slot_id"]),
                    "at_sec": round(float(item["start_sec"]) + 0.05, 3),
                    "kind": "mograph",
                    "template": str(item.get("template") or ""),
                }
                for item in mographs_payload
            )
            selected_events = _select_sfx_event_candidates(
                candidate_events,
                target_count=target_sfx_count,
                duration=resolved_duration,
                min_gap_sec=gap,
            )
            recent_sfx_ids: list[int] = []
            if selected_events and sfx_records:
                for index, event in enumerate(selected_events):
                    categories = _sfx_category_variants(event, index)
                    record, category = _select_sfx_record(
                        sfx_records,
                        categories,
                        recent_ids=recent_sfx_ids,
                        index=index,
                    )
                    recent_sfx_ids.append(int(record.get("id") or 0))
                    if len(recent_sfx_ids) > 3:
                        recent_sfx_ids = recent_sfx_ids[-3:]
                    tag = _pick_allowed_tag(
                        record,
                        vault_enum,
                        ("sfx",),
                        _SFX_CATEGORY_TAGS.get(category, ("sfx:whoosh",))[0],
                    )
                    event_slot = str(event["slot_id"])
                    label = (
                        "B-roll"
                        if event["kind"] == "broll"
                        else "MoGraph"
                    )
                    sfx_payload.append(
                        {
                            "slot_id": f"sfx_{index + 1:02d}",
                            "at_sec": float(event["at_sec"]),
                            "vault_asset_id": int(record.get("id") or 0),
                            "required_tags": [tag] if tag else [],
                            "linked_slot_id": event_slot,
                            "gain_db": -16.0,
                            "reason": (
                                f"Alta retenção SFX {category or 'generic'} "
                                f"entrada {label} {event_slot}"
                            ),
                        }
                    )
        else:
            max_events = max(1, int(resolved_duration // max(0.5, gap)))
            candidates_events = [
                (str(item["slot_id"]), float(item["start_sec"]), "MoGraph")
                for item in mographs_payload
            ]
            if len(candidates_events) < 2:
                candidates_events.extend(
                    (str(item["slot_id"]), float(item["start_sec"]), "B-roll")
                    for item in brolls_payload[:2]
                )
            step = max(
                1,
                len(candidates_events)
                // min(len(candidates_events), 8),
            )
            chosen_events = candidates_events[::step][: min(8, max_events)]
            target_events: list[dict[str, Any]] = []
            for slot_id, at_sec, label in chosen_events:
                target_events.append(
                    {
                        "slot_id": f"sfx_{slot_id}",
                        "at_sec": round(at_sec + 0.05, 3),
                        "linked_slot_id": slot_id,
                        "reason": f"Alta retenção SFX entrada {label} {slot_id}",
                        "gain_db": -16.0,
                    }
                )
            if target_events and sfx_records:
                raw_sfx = fixtures._sfx_slots_with_gap(
                    events=target_events,
                    sfx_records=sfx_records,
                    vault_enum=vault_enum,
                    recipe=recipe,
                    duration=resolved_duration,
                )
                for index, item in enumerate(raw_sfx):
                    payload = dict(item)
                    record = sfx_records[index % len(sfx_records)]
                    tag = _pick_allowed_tag(
                        record,
                        vault_enum,
                        ("sfx",),
                        "sfx:whoosh",
                    )
                    payload["required_tags"] = [tag] if tag else []
                    sfx_payload.append(payload)
    if getattr(recipe, "music_enabled", False) and music_records:
        raw_music = fixtures._music_slots(
            music_records=music_records,
            vault_enum=vault_enum,
            recipe=recipe,
            duration=resolved_duration,
            split_sec=resolved_duration * 0.5,
        )
        for item in raw_music:
            payload = dict(item)
            record = music_records[len(music_payload) % len(music_records)]
            tag = _pick_allowed_tag(
                record,
                vault_enum,
                ("music",),
                "music:tech",
            )
            payload["required_tags"] = [tag] if tag else []
            music_payload.append(payload)
    camera_payload = _guard_camera_fx_slots(
        camera_payload,
        resolved_duration,
    )
    plan_payload = {
        "schema_version": 1,
        "recipe_slug": recipe_slug,
        "aspect_preset": str(getattr(recipe, "aspect_preset", "landscape_16_9")),
        "edited_duration_sec": round(resolved_duration, 6),
        "brolls": brolls_payload,
        "mographs": mographs_payload,
        "camera_fx": camera_payload,
        "sfx": sfx_payload,
        "music": music_payload,
        "captions": {
            "enabled": str(getattr(recipe, "captions_mode", "smart")) != "off",
            "mode": str(getattr(recipe, "captions_mode", "smart")),
            "safe_area_enforced": True,
            "style_rotation": list(
                caption_style_rotation
                if caption_style_rotation is not None
                else _HIGH_RETENTION_CAPTION_STYLES
            ),
            "size_rotation": list(
                caption_size_rotation
                if caption_size_rotation is not None
                else _HIGH_RETENTION_CAPTION_SIZES
            ),
        },
    }
    plan = EditPlan.model_validate(plan_payload)
    violations = validate_edit_plan(
        plan,
        recipe,
        vault_enum,
        float(resolved_duration),
    )
    if violations:
        detail = "; ".join(
            f"{item.code}@{item.field_path}: {item.message}"
            for item in violations[:8]
        )
        raise ShowcaseError("high_retention_plan_invalid", detail)
    return plan


def _guard_camera_fx_slots(
    slots: Sequence[Mapping[str, Any]],
    duration: float,
) -> list[dict[str, Any]]:
    """Sort camera-fx windows and discard overlaps/out-of-bounds entries."""
    total = float(duration)
    if total <= 0.0:
        return []
    end_limit = total - 0.5 if total > 1.0 else total
    bounded_long = total >= 20.0
    gap = _MIN_CAMERA_FX_SPACING_SEC if bounded_long else 0.0
    ordered = sorted(
        (dict(item) for item in slots if isinstance(item, Mapping)),
        key=lambda item: (
            float(item.get("start_sec") or 0.0),
            str(item.get("slot_id") or ""),
        ),
    )
    kept: list[dict[str, Any]] = []
    for item in ordered:
        try:
            start = round(float(item.get("start_sec") or 0.0), 3)
            end = round(float(item.get("end_sec") or 0.0), 3)
        except (TypeError, ValueError):
            continue
        if start < -1e-9 or end <= start or end > end_limit + 1e-9:
            continue
        if kept:
            previous_end = float(kept[-1]["end_sec"])
            if start < previous_end + gap - 1e-9:
                continue
        item["start_sec"] = start
        item["end_sec"] = end
        kept.append(item)
    return kept


def _validate_showcase_plan_or_raise(
    plan: Any,
    *,
    recipe: Any,
    vault_enum: Any,
    duration: float,
    stage: str = "plan",
) -> Any:
    """Validate the explicit EditPlan fail-closed before dispatching engines."""
    from vf_core.edit_plan import validate_edit_plan

    violations = validate_edit_plan(
        plan,
        recipe,
        vault_enum,
        float(duration),
    )
    if not violations:
        return plan
    detail = "; ".join(
        f"{item.code}@{item.field_path}: {item.message}"
        for item in violations[:8]
    )
    camera_related = any(
        item.code.startswith("track_overlap_v1")
        or item.field_path.startswith("camera_fx")
        for item in violations
    )
    code = (
        "showcase_camera_fx_plan_invalid"
        if camera_related
        else "high_retention_plan_invalid"
    )
    raise ShowcaseError(code, detail, stage=stage)


def _camera_fx_catalog_slots(
    duration: float,
    allowed_effects: Sequence[str],
    *,
    blocked_windows: Sequence[tuple[float, float]] = (),
) -> list[dict[str, Any]]:
    """Build bounded, spread Camera FX windows covering the required catalog."""
    allowed = {str(effect) for effect in allowed_effects}
    effects = [effect for effect in _REQUIRED_CAMERA_FX if effect in allowed]
    if not effects:
        return []
    total = float(duration)
    if total <= 0.0:
        return []
    bounded_long = total >= 20.0
    if bounded_long:
        effects = effects[: max(1, _max_camera_fx_windows(total))]
    cap = min(5.5, max(2.5, total * 0.04))
    margin = min(0.10, total * 0.02)
    end_limit = total - 0.5 if total > 1.0 else total
    if end_limit <= margin:
        end_limit = total
    if bounded_long:
        base_gap = _MIN_CAMERA_FX_SPACING_SEC
        gap = base_gap + 0.001
    else:
        base_gap = 0.02
        gap = base_gap
    intervals = (
        _subtract_intervals(margin, end_limit, blocked_windows)
        if blocked_windows
        else [(margin, end_limit)]
    )
    intervals = [
        (start, end)
        for start, end in intervals
        if end - start > 0.0
    ]
    if not intervals:
        return []
    min_slot = 0.55 if 9.0 <= total < 20.0 else 0.05
    total_free = sum(end - start for start, end in intervals)
    count = len(effects)
    while (
        count > 0
        and total_free + 1e-9
        < count * min_slot + gap * (count - 1)
    ):
        count -= 1
    if count <= 0:
        return []
    effects = effects[:count]

    def _capacities(slot_duration: float) -> list[int]:
        return [
            max(
                0,
                int(
                    (end - start + gap)
                    / (slot_duration + gap)
                    + 1e-9
                ),
            )
            for start, end in intervals
        ]

    def _slot_duration(active_count: int) -> float:
        return min(
            cap,
            max(
                min_slot,
                (
                    total_free
                    - gap * (active_count - 1)
                )
                / active_count,
            ),
        )

    per = _slot_duration(len(effects))
    capacities = _capacities(per)
    for _attempt in range(4):
        if sum(capacities) >= len(effects):
            break
        effects = effects[: max(0, sum(capacities))]
        if not effects:
            return []
        per = _slot_duration(len(effects))
        capacities = _capacities(per)
    if sum(capacities) < len(effects):
        effects = effects[: max(0, sum(capacities))]
    if not effects:
        return []
    per = _slot_duration(len(effects))
    target_count = len(effects)
    lengths = [end - start for start, end in intervals]
    allocations = [0] * len(intervals)
    for index, length in enumerate(lengths):
        quota = (
            target_count * length / total_free
            if total_free > 0.0
            else 0.0
        )
        allocations[index] = min(
            capacities[index],
            int(quota + 1e-9),
        )
    remaining = target_count - sum(allocations)
    while remaining > 0:
        candidates = [
            index
            for index in range(len(intervals))
            if allocations[index] < capacities[index]
        ]
        if not candidates:
            break
        chosen = max(
            candidates,
            key=lambda index: (
                (
                    target_count * lengths[index] / total_free
                    if total_free > 0.0
                    else 0.0
                )
                % 1,
                lengths[index],
                -index,
            ),
        )
        allocations[chosen] += 1
        remaining -= 1
    slots: list[dict[str, Any]] = []
    previous_end: float | None = None
    for (start_i, end_i), length, allocated in zip(
        intervals,
        lengths,
        allocations,
        strict=False,
    ):
        if allocated <= 0 or len(slots) >= len(effects):
            continue
        used = allocated * per + (allocated - 1) * gap
        slack = max(0.0, length - used)
        extra = slack / (allocated + 1)
        cursor = start_i + extra
        if previous_end is not None:
            cursor = max(cursor, previous_end + gap)
        for _ in range(allocated):
            if len(slots) >= len(effects):
                break
            if cursor + per > end_i + 1e-9:
                available = end_i - cursor
                if available < min_slot - 1e-9:
                    break
                slot_duration = min(per, available)
            else:
                slot_duration = per
            start = round(cursor, 3)
            end = round(cursor + slot_duration, 3)
            if previous_end is not None and start < previous_end + gap - 1e-9:
                start = round(previous_end + gap, 3)
                end = round(start + slot_duration, 3)
            if end > end_i + 1e-9:
                end = round(end_i, 3)
            if (
                end <= start
                or start < start_i - 1e-9
                or (
                    previous_end is not None
                    and start < previous_end + base_gap - 1e-9
                )
            ):
                break
            effect = effects[len(slots)]
            slots.append(
                {
                    "slot_id": f"fx_full_{len(slots) + 1:02d}",
                    "start_sec": start,
                    "end_sec": end,
                    "effect": effect,
                    "intensity": 1.06,
                    "reason": f"catalogo showcase {effect}",
                }
            )
            previous_end = end
            cursor = end + gap + extra
    return _guard_camera_fx_slots(slots, total)


_ACT34_BROLL_SLOTS = frozenset(
    {
        "b_video_1",
        "b_photo_1",
        "b_photo_2",
        "b_video_2_pip",
        "b_photo_3_pip",
    }
)


def _plan_sfx_records(
    vault_info: Mapping[str, Any] | None,
    vault_enum: Any,
) -> list[dict[str, Any]]:
    if isinstance(vault_info, Mapping):
        try:
            records = fixtures._vault_sfx_records(dict(vault_info))
        except Exception:  # noqa: BLE001 - fallback below
            records = []
        if records:
            return [dict(item) for item in records]
    audio_ids = getattr(vault_enum, "audio_ids", None)
    raw_ids = (
        audio_ids.get("sfx")
        if isinstance(audio_ids, Mapping)
        else None
    )
    records = []
    for raw in raw_ids or []:
        text = str(raw).strip()
        id_part, _sep, title = text.partition(":")
        if not id_part.isdigit():
            continue
        lowered = title.casefold()
        category = (
            "pop"
            if "pop" in lowered
            else "impact"
            if "impact" in lowered
            else "click"
            if "click" in lowered
            else "whoosh"
        )
        records.append(
            {
                "asset_id": int(id_part),
                "title": title or f"SFX {id_part}",
                "tags": [f"sfx:{category}"],
            }
        )
    return records


def _merge_intervals(
    intervals: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    ordered = sorted(
        (max(0.0, float(start)), max(0.0, float(end)))
        for start, end in intervals
        if float(end) > float(start)
    )
    merged: list[tuple[float, float]] = []
    for start, end in ordered:
        if not merged or start > merged[-1][1] + 1e-9:
            merged.append((start, end))
            continue
        previous_start, previous_end = merged[-1]
        merged[-1] = (previous_start, max(previous_end, end))
    return merged


def _subtract_intervals(
    start: float,
    end: float,
    blockers: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    if end <= start:
        return []
    free: list[tuple[float, float]] = []
    cursor = float(start)
    for block_start, block_end in _merge_intervals(blockers):
        if block_end <= start or block_start >= end:
            continue
        clipped_start = max(block_start, start)
        clipped_end = min(block_end, end)
        if clipped_start > cursor + 1e-9:
            free.append((cursor, clipped_start))
        cursor = max(cursor, clipped_end)
        if cursor >= end:
            break
    if cursor < end - 1e-9:
        free.append((cursor, end))
    return free


def _scene_map_screen_windows(
    scene_map: Any,
    duration: float,
) -> list[tuple[float, float]]:
    windows: list[tuple[float, float]] = []
    for segment in getattr(scene_map, "segments", ()) or ():
        if not bool(getattr(segment, "is_screen_recording", False)):
            continue
        start = max(0.0, float(getattr(segment, "start_sec", 0.0)))
        end = min(float(duration), float(getattr(segment, "end_sec", 0.0)))
        if end > start:
            windows.append((start, end))
    return _merge_intervals(windows)


def _scene_map_screen_recording_ratio(
    scene_map_path: Path | None,
    duration: float,
) -> float:
    if scene_map_path is None:
        return 0.0
    path = Path(scene_map_path).expanduser()
    if not path.is_file():
        return 0.0
    try:
        from vf_core.scene_map import load_scene_map

        scene_map = load_scene_map(path)
    except (OSError, ValueError):
        return 0.0
    if scene_map is None:
        return 0.0
    total = float(duration)
    if not math.isfinite(total) or total <= 0.0:
        total = max(
            (
                float(getattr(segment, "end_sec", 0.0) or 0.0)
                for segment in (getattr(scene_map, "segments", ()) or ())
            ),
            default=0.0,
        )
    if not math.isfinite(total) or total <= 0.0:
        return 0.0
    windows = _scene_map_screen_windows(scene_map, total)
    covered = sum(max(0.0, end - start) for start, end in windows)
    return min(1.0, max(0.0, covered / total))


def _strip_synthetic_broll_vault_ids(
    plan: Any,
    *,
    vault_enum: Any,
) -> Any:
    """Real Dark plans use semantic queries instead of fixture Vault IDs."""
    from vf_core.edit_plan import BrollIntent

    allowed_tags: set[str] = set()
    tags_by_type = getattr(vault_enum, "tags_by_type", {}) or {}
    if isinstance(tags_by_type, Mapping):
        for media_type in ("video", "image"):
            raw_tags = tags_by_type.get(media_type) or []
            allowed_tags.update(str(tag) for tag in raw_tags)
    updated: list[Any] = []
    for intent in getattr(plan, "brolls", ()) or ():
        if getattr(intent, "vault_asset_id", None) is None:
            updated.append(intent)
            continue
        payload = intent.model_dump(mode="json")
        payload["source"] = "vault_tags"
        payload["vault_asset_id"] = None
        payload["required_tags"] = [
            str(tag)
            for tag in getattr(intent, "required_tags", ()) or ()
            if str(tag) in allowed_tags
        ]
        query = str(getattr(intent, "query", "") or "").strip()
        if not query:
            query = (
                f"{getattr(intent, 'slot_id', '') or 'broll'} "
                "b-roll real"
            ).strip()
        payload["query"] = query
        updated.append(BrollIntent.model_validate(payload))
    if not updated:
        return plan
    return plan.model_copy(update={"brolls": updated})


def _fit_plan_brolls_to_scene_map(
    plan: Any,
    scene_map: Any,
    *,
    duration: float | None = None,
) -> Any:
    """Move explicit-plan B-roll slots into non-screen_recording windows."""
    if scene_map is None:
        return plan
    total = float(
        duration
        if duration is not None and float(duration) > 0
        else getattr(plan, "edited_duration_sec", 0.0)
    )
    if total <= 0:
        return plan
    screen_windows = _scene_map_screen_windows(scene_map, total)
    if not screen_windows:
        return plan
    free_windows = _subtract_intervals(0.0, total, screen_windows)
    brolls = list(getattr(plan, "brolls", ()) or ())
    if not brolls or not free_windows:
        return plan
    mograph_windows = [
        (float(item.start_sec), float(item.end_sec))
        for item in (getattr(plan, "mographs", ()) or ())
        if float(item.end_sec) > float(item.start_sec)
    ]
    camera_windows = [
        (float(item.start_sec), float(item.end_sec))
        for item in (getattr(plan, "camera_fx", ()) or ())
        if float(item.end_sec) > float(item.start_sec)
    ]

    def _overlaps_screen(start: float, end: float) -> bool:
        return any(
            start < screen_end - 1e-9 and end > screen_start + 1e-9
            for screen_start, screen_end in screen_windows
        )

    fixed_windows = [*mograph_windows, *camera_windows]
    overlapping_indexes: list[int] = []
    for index, broll in enumerate(brolls):
        start = float(broll.start_sec)
        end = float(broll.end_sec)
        if _overlaps_screen(start, end):
            overlapping_indexes.append(index)
        else:
            fixed_windows.append((start, end))
    if not overlapping_indexes:
        return plan
    blockers = list(fixed_windows)
    adjusted: dict[int, Any] = {}
    for index in overlapping_indexes:
        broll = brolls[index]
        start = float(broll.start_sec)
        end = float(broll.end_sec)
        span = max(0.0, end - start)
        if span <= 0:
            blockers.append((start, end))
            continue
        available = _subtract_intervals(0.0, total, [*screen_windows, *blockers])
        best_start: float | None = None
        best_distance: float | None = None
        for gap_start, gap_end in available:
            if gap_end - gap_start < span - 1e-9:
                continue
            candidate_start = max(
                gap_start,
                min(max(start, gap_start), gap_end - span),
            )
            distance = abs(candidate_start - start)
            if (
                best_distance is None
                or distance < best_distance - 1e-9
                or (
                    abs(distance - best_distance) <= 1e-9
                    and best_start is not None
                    and candidate_start < best_start
                )
            ):
                best_start = candidate_start
                best_distance = distance
        if best_start is None:
            blockers.append((start, end))
            continue
        new_start = round(best_start, 6)
        new_end = round(min(total, best_start + span), 6)
        if new_end <= new_start:
            blockers.append((start, end))
            continue
        adjusted[index] = broll.model_copy(
            update={"start_sec": new_start, "end_sec": new_end}
        )
        blockers.append((new_start, new_end))
    if not adjusted:
        return plan
    updated_brolls = [
        adjusted.get(index, broll) for index, broll in enumerate(brolls)
    ]
    return plan.model_copy(update={"brolls": updated_brolls})


def _fit_dynamic_plan_to_scene_map(
    plan: Any,
    scene_map: Any,
    *,
    duration: float,
    recipe: Any,
) -> Any:
    """Keep dynamic B-roll blocks off screen_recording windows.

    Overlapping B-roll intents are converted into V1 camera_fx windows
    (A-roll) so the dynamic format keeps visual change without covering a
    screen recording, eliminating ``broll_over_screen_recording``.
    """
    from vf_core.edit_plan import CameraFxIntent

    total = float(
        duration
        if duration > 0
        else getattr(plan, "edited_duration_sec", 0.0)
    )
    if scene_map is None or total <= 0:
        return plan
    screen_windows = _scene_map_screen_windows(scene_map, total)
    if not screen_windows:
        return plan
    brolls = list(getattr(plan, "brolls", ()) or ())
    if not brolls:
        return plan
    kept: list[Any] = []
    converted: list[Any] = []
    for broll in brolls:
        overlaps = any(
            float(broll.start_sec) < screen_end - 1e-9
            and float(broll.end_sec) > screen_start + 1e-9
            for screen_start, screen_end in screen_windows
        )
        if overlaps:
            converted.append(broll)
        else:
            kept.append(broll)
    if not converted:
        return plan
    allowed_effects = [
        str(effect)
        for effect in (getattr(recipe, "allowed_camera_fx", ()) or ())
        if str(effect).strip()
    ]
    if not allowed_effects:
        return _fit_plan_brolls_to_scene_map(
            plan,
            scene_map,
            duration=total,
        )
    existing_cameras = list(getattr(plan, "camera_fx", ()) or ())
    new_cameras = list(existing_cameras)
    for index, broll in enumerate(converted):
        effect = allowed_effects[
            (len(existing_cameras) + index) % len(allowed_effects)
        ]
        new_cameras.append(
            CameraFxIntent(
                slot_id=f"fx_{getattr(broll, 'slot_id', index)}"[:64],
                start_sec=float(broll.start_sec),
                end_sec=float(broll.end_sec),
                effect=effect,
                reason=(
                    "A-roll FX preservado fora de screen_recording "
                    f"({getattr(broll, 'slot_id', index)})"
                ),
            )
        )
    return plan.model_copy(
        update={
            "brolls": kept,
            "camera_fx": new_cameras,
        }
    )


def _ensure_showcase_scene_map(
    engine_out: Path,
    job_path: Path,
    job: Any,
) -> Any:
    """Load or build scene_map.json before creating the explicit plan."""
    from vf_core.contracts import JobState, read_json_model, write_json_atomic
    from vf_core.envelope import BaseTimeline
    from vf_core.scene_map import build_scene_map_cached, load_scene_map
    from vf_core.workspace import ensure_project_layout, resolve_shared_cache_dir

    if job is not None:
        try:
            existing = load_scene_map(job)
        except Exception:  # noqa: BLE001 - fall through to rebuild
            existing = None
        if existing is not None:
            return existing
    raw_base = str(getattr(job, "base_timeline_path", "") or "").strip()
    if not raw_base:
        return None
    base_path = Path(raw_base).expanduser()
    if not base_path.is_absolute():
        base_path = job_path.parent / base_path
    if not base_path.is_file():
        return None
    try:
        base = read_json_model(base_path, BaseTimeline)
    except (OSError, ValueError):
        return None
    layout = ensure_project_layout(engine_out)
    scene_path = layout.state_dir / "scene_map.json"
    try:
        from vf_core.ffmpeg import CoreMediaError
        from vf_core.video_cache import compute_video_fingerprint

        source_fingerprint = str(
            getattr(job, "video_fingerprint", "") or ""
        ).strip()
        if not source_fingerprint:
            source_candidate = Path(str(base.source_video or "")).expanduser()
            if source_candidate.is_file():
                try:
                    source_fingerprint = compute_video_fingerprint(
                        source_candidate
                    )
                except OSError:
                    source_fingerprint = ""
        scene_cache_dir = (
            resolve_shared_cache_dir(engine_out) / "scene_maps"
        )
        scene_map = build_scene_map_cached(
            base,
            scene_path,
            cache_dir=scene_cache_dir,
            source_fingerprint=source_fingerprint,
        )
    except (CoreMediaError, OSError, ValueError):
        return None
    try:
        current_job = (
            job
            if isinstance(job, JobState)
            else read_json_model(job_path, JobState)
        )
        updated = current_job.model_copy(
            update={"scene_map_path": str(scene_path.resolve())}
        )
        write_json_atomic(job_path, updated)
    except (OSError, ValueError):
        pass
    return scene_map


def _augment_plan_with_broll_sfx(
    plan: Any,
    *,
    duration: float,
    recipe: Any,
    vault_enum: Any,
    vault_info: Mapping[str, Any] | None = None,
) -> Any:
    """Add synchronized SFX at Act 3/4 B-roll entrances (long plans)."""
    if float(duration) < 15.0 and vault_info is None:
        return plan
    brolls = list(getattr(plan, "brolls", ()) or ())
    if not brolls:
        return plan
    target_brolls = [
        broll
        for broll in brolls
        if str(broll.slot_id) in _ACT34_BROLL_SLOTS
        or "ato 3" in str(broll.reason or "").casefold()
        or "ato 4" in str(broll.reason or "").casefold()
    ]
    if not target_brolls and float(duration) > 15.0:
        target_brolls = brolls
    existing_links = {
        str(item.linked_slot_id)
        for item in (getattr(plan, "sfx", ()) or ())
        if str(item.linked_slot_id)
    }
    new_brolls = [
        broll
        for broll in target_brolls
        if str(broll.slot_id) not in existing_links
    ]
    if not new_brolls:
        return plan
    events: list[dict[str, Any]] = [
        {
            "slot_id": str(item.slot_id),
            "at_sec": float(item.at_sec),
            "linked_slot_id": str(item.linked_slot_id or item.slot_id),
            "reason": str(item.reason or ""),
            "gain_db": float(item.gain_db),
        }
        for item in (getattr(plan, "sfx", ()) or ())
    ]
    events.extend(
        {
            "slot_id": f"broll_{broll.slot_id}",
            "at_sec": round(float(broll.start_sec) + 0.05, 6),
            "linked_slot_id": str(broll.slot_id),
            "reason": (
                f"Entrada do B-roll {broll.slot_id} "
                f"({broll.reason or 'Ato 3/4'})"
            ),
            "gain_db": -16.0,
        }
        for broll in new_brolls
    )
    gap = float(getattr(recipe, "sfx_min_gap_sec", 3.0) or 3.0)
    if len(events) > 1 and (len(events) - 1) * gap > float(duration) - 0.1:
        return plan
    records = _plan_sfx_records(vault_info, vault_enum)
    if not records:
        return plan
    raw_slots = fixtures._sfx_slots_with_gap(
        events=sorted(
            events,
            key=lambda item: (float(item["at_sec"]), str(item["slot_id"])),
        ),
        sfx_records=records,
        vault_enum=vault_enum,
        recipe=recipe,
        duration=float(duration),
    )
    if not raw_slots:
        return plan
    from vf_core.edit_plan import SfxIntent, validate_edit_plan

    candidate = plan.model_copy(
        update={
            "sfx": [
                SfxIntent.model_validate(item) for item in raw_slots
            ]
        }
    )
    if validate_edit_plan(
        candidate,
        recipe,
        vault_enum,
        float(duration),
    ):
        return plan
    return candidate


def _ensure_full_showcase_plan(
    plan: Any,
    *,
    duration: float,
    recipe: Any,
    vault_enum: Any,
    vault_info: Mapping[str, Any] | None = None,
) -> Any:
    """Validate/replace Camera FX slots so every required effect is present."""
    from vf_core.edit_plan import CameraFxIntent, validate_edit_plan

    try:
        ensured = fixtures.ensure_full_showcase_plan(
            plan,
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
        )
    except fixtures.FixtureError:
        ensured = plan
    raw_existing = [
        item.model_dump(mode="json") for item in ensured.camera_fx
    ]
    guarded_existing = _guard_camera_fx_slots(raw_existing, duration)
    if guarded_existing != raw_existing:
        ensured = ensured.model_copy(
            update={
                "camera_fx": [
                    CameraFxIntent.model_validate(item)
                    for item in guarded_existing
                ]
            }
        )
    required_effects = [
        str(effect)
        for effect in (getattr(recipe, "allowed_camera_fx", ()) or ())
        if str(effect).strip()
    ]
    existing_effects = {
        str(item.effect) for item in ensured.camera_fx
    }
    if required_effects and not set(required_effects) <= existing_effects:
        blocked = [
            (float(item.start_sec), float(item.end_sec))
            for item in ensured.brolls
            if not item.pip_narrator
        ]
        slots = _camera_fx_catalog_slots(
            duration,
            required_effects,
            blocked_windows=blocked,
        )
        slots = _guard_camera_fx_slots(slots, duration)
        candidate = ensured.model_copy(
            update={
                "camera_fx": [
                    CameraFxIntent.model_validate(item) for item in slots
                ]
            }
        )
        violations = validate_edit_plan(
            candidate,
            recipe,
            vault_enum,
            float(duration),
        )
        if violations:
            detail = "; ".join(
                f"{item.code}@{item.field_path}: {item.message}"
                for item in violations[:8]
            )
            raise ShowcaseError(
                "showcase_camera_fx_plan_invalid",
                detail,
            )
        ensured = candidate
    ensured = _augment_plan_with_broll_sfx(
        ensured,
        duration=duration,
        recipe=recipe,
        vault_enum=vault_enum,
        vault_info=vault_info,
    )
    return _validate_showcase_plan_or_raise(
        ensured,
        recipe=recipe,
        vault_enum=vault_enum,
        duration=duration,
        stage="plan",
    )


_JOB_CACHE_FILE_NAMES: dict[str, str] = {
    "base_timeline_path": "base_timeline.json",
    "edited_transcript_path": "edited_transcript.json",
    "source_transcript_path": "source_transcript.json",
    "audio_envelope_path": "audio_envelope.json",
    "scene_map_path": "scene_map.json",
    "cut_aligned_words_path": "aligned_words.json",
}


def _job_state_asset_path(
    job_path: Path,
    job: Any,
    field: str,
) -> Path | None:
    raw = str(getattr(job, field, "") or "").strip()
    if not raw:
        return None
    try:
        from vf_core.workspace import resolve_project_root

        project_root = resolve_project_root(job_path)
    except Exception:  # noqa: BLE001 - path resolution is fail-closed below
        project_root = Path(job_path).parent
    bases: list[Path] = [Path(job_path).parent, project_root]
    raw_project = str(getattr(job, "project_dir", "") or "").strip()
    if raw_project:
        bases.append(Path(raw_project).expanduser())
    candidate = Path(raw).expanduser()
    if candidate.is_absolute():
        if candidate.is_file():
            return candidate.resolve()
    else:
        for base in bases:
            resolved = base / candidate
            if resolved.is_file():
                return resolved.resolve()
    fallback_name = _JOB_CACHE_FILE_NAMES.get(field)
    if fallback_name:
        for base in bases:
            fallback = base / fallback_name
            if fallback.is_file():
                return fallback.resolve()
    return None


def _load_normalized_job_state(
    job_path: Path,
) -> tuple[Any, dict[str, Path | None]] | None:
    from vf_core.contracts import JobState, read_json_model

    try:
        job = read_json_model(Path(job_path), JobState)
    except Exception:  # noqa: BLE001 - invalid candidate is skipped
        return None
    paths: dict[str, Path | None] = {
        field: _job_state_asset_path(Path(job_path), job, field)
        for field in _JOB_CACHE_FILE_NAMES
    }
    base_path = paths.get("base_timeline_path")
    transcript_path = paths.get("edited_transcript_path")
    if not base_path or not transcript_path:
        return None
    return job, paths


def _install_pre_revised_job_state(
    *,
    source_path: Path,
    engine_out: Path,
    engine: str,
    stem: str,
    inputs: Sequence[Any],
) -> Path:
    """Copy a pre-reviewed decup JobState into engine output using the official layout."""
    from vf_core.contracts import (
        read_json_model,
        safe_area_for,
        write_json_atomic,
    )
    from vf_core.envelope import BaseTimeline
    from vf_core.multi_source import attach_auxiliary_inputs
    from vf_core.workspace import ensure_project_layout

    layout = ensure_project_layout(engine_out)
    source_resolved = Path(source_path).expanduser().resolve()
    loaded = _load_normalized_job_state(source_resolved)
    if loaded is None:
        raise ShowcaseError(
            "invalid_job_state",
            f"JobState inválido ou incompleto em {source_path}",
            stage="decup",
        )
    job, asset_paths = loaded
    transcript_path = asset_paths.get("edited_transcript_path")
    base_path = asset_paths.get("base_timeline_path")
    if transcript_path is None or not transcript_path.is_file():
        raise ShowcaseError(
            "invalid_job_state",
            f"JobState sem edited_transcript_path válido: {source_path}",
            stage="decup",
        )
    base: BaseTimeline | None = None
    if base_path is not None and base_path.is_file():
        try:
            base = read_json_model(base_path, BaseTimeline)
        except Exception:  # noqa: BLE001 - fail-closed below
            base = None
    if base is None:
        raise ShowcaseError(
            "invalid_job_state",
            f"JobState sem base_timeline_path válido: {source_path}",
            stage="decup",
        )
    profile = base.profile
    try:
        timeline, consolidated_inputs = attach_auxiliary_inputs(
            base,
            list(inputs),
            profile,
            return_inputs=True,
        )
    except Exception as exc:  # noqa: BLE001 - fail-closed multi-source
        raise ShowcaseError(
            "multi_source_timeline_failed",
            str(exc),
            stage="decup",
        ) from exc
    if not timeline.multi_source or not timeline.multi_source_mode:
        timeline = timeline.model_copy(
            update={
                "multi_source": True,
                "multi_source_mode": (
                    timeline.multi_source_mode
                    or "multi_source_single_project"
                ),
            }
        )
    engine_stem = f"{stem}_{engine}"
    timeline_path = layout.state_dir / f"{engine_stem}_base_timeline.json"
    write_json_atomic(timeline_path, timeline)
    completed = ["cut", "decup"]
    optional_updates: dict[str, Any] = {}
    for field in (
        "source_transcript_path",
        "audio_envelope_path",
        "scene_map_path",
        "cut_aligned_words_path",
    ):
        resolved_file = asset_paths.get(field)
        if resolved_file is not None and resolved_file.is_file():
            optional_updates[field] = str(resolved_file.resolve())
    updated = job.model_copy(
        update={
            "project_dir": str(engine_out.resolve()),
            "layout_version": 2,
            "decup_engine": engine,
            "aspect_preset": "landscape_16_9",
            "safe_area": safe_area_for("landscape_16_9"),
            "inputs": consolidated_inputs,
            "source_video": timeline.source_video,
            "base_video": timeline.source_video,
            "base_timeline_path": str(timeline_path.resolve()),
            "edited_transcript_path": str(transcript_path.resolve()),
            "completed_stages": completed,
            "skipped_stages": [],
            "stale_stages": [],
            "manifests": {},
            "kdenlive_path": "",
            **optional_updates,
        }
    )
    canonical = layout.state_dir / f"{engine_stem}_job_state.json"
    write_json_atomic(canonical, updated)
    for legacy_name in (
        f"{stem}_base_timeline.json",
        f"{stem}_job_state.json",
    ):
        legacy_path = layout.state_dir / legacy_name
        if legacy_path != timeline_path and legacy_path != canonical:
            legacy_path.unlink(missing_ok=True)
    (layout.state_dir / "studio_state.json").unlink(missing_ok=True)
    return canonical.resolve()


def _ensure_engine_job_inputs(
    job_path: Path,
    inputs: Sequence[Any],
) -> None:
    """Persist consolidated inputs and ``multi_source`` timeline flags."""
    from vf_core.contracts import JobState, MediaInputSpec, read_json_model, write_json_atomic
    from vf_core.envelope import BaseTimeline
    from vf_core.multi_source import merge_media_inputs

    if not job_path.is_file():
        return
    try:
        job = read_json_model(job_path, JobState)
    except (OSError, ValueError):
        return
    normalized = [
        item
        if isinstance(item, MediaInputSpec)
        else MediaInputSpec.model_validate(item)
        for item in inputs
    ]
    merged = merge_media_inputs(job.inputs, normalized)
    updates: dict[str, Any] = {}
    if merged != job.inputs:
        updates["inputs"] = merged
    if job.base_timeline_path:
        base_path = Path(job.base_timeline_path).expanduser()
        if not base_path.is_absolute():
            base_path = job_path.parent / base_path
        if base_path.is_file():
            try:
                base = read_json_model(base_path, BaseTimeline)
            except (OSError, ValueError):
                base = None
            if base is not None and any(
                spec.role == "b_roll_source" for spec in merged
            ):
                base_updates: dict[str, Any] = {}
                roles = list(base.input_roles)
                for spec in merged:
                    if spec.role not in roles:
                        roles.append(spec.role)
                if roles != base.input_roles:
                    base_updates["input_roles"] = roles
                if not base.multi_source:
                    base_updates["multi_source"] = True
                if not base.multi_source_mode:
                    base_updates["multi_source_mode"] = (
                        "multi_source_single_project"
                    )
                if base_updates:
                    write_json_atomic(
                        base_path,
                        base.model_copy(update=base_updates),
                    )
    if updates:
        write_json_atomic(job_path, job.model_copy(update=updates))


def _long_engine_dimensions(
    job_path: Path,
    job: Any,
    transcript: Mapping[str, Any],
) -> tuple[int, int]:
    base_path = _job_state_asset_path(job_path, job, "base_timeline_path")
    if base_path is not None and base_path.is_file():
        payload = _read_json_object_safe(base_path)
        profile = payload.get("profile")
        if isinstance(profile, Mapping):
            try:
                width = int(profile.get("width") or 0)
                height = int(profile.get("height") or 0)
            except (TypeError, ValueError):
                width = height = 0
            if width > 0 and height > 0:
                return width, height
    try:
        width = int(transcript.get("width") or 0)
        height = int(transcript.get("height") or 0)
    except (TypeError, ValueError):
        width = height = 0
    return width, height


def _validate_long_engine_output(
    *,
    engine: str,
    width: int,
    height: int,
    edited_duration_sec: float,
    source_duration_sec: float,
    synthetic_fixture: bool = False,
) -> None:
    if width > 0 and height > 0 and width <= height:
        raise ShowcaseError(
            "long_output_orientation_invalid",
            f"{engine}: saída longa {width}x{height} não é 16:9",
            stage="decup",
        )
    source_duration = max(0.0, float(source_duration_sec))
    if synthetic_fixture and source_duration < 60.0:
        minimum_duration = max(1.0, source_duration * 0.25)
    else:
        minimum_duration = max(60.0, source_duration * 0.25)
    if float(edited_duration_sec) < minimum_duration - 1e-6:
        raise ShowcaseError(
            "long_output_duration_too_short",
            (
                f"{engine}: edited_duration_sec={float(edited_duration_sec):.3f}s "
                f"< mínimo {minimum_duration:.3f}s"
            ),
            stage="decup",
        )


def _duplicate_long_broll_resources(
    job: Any,
    job_path: Path,
) -> list[str]:
    """Return duplicate V2 B-Roll resources declared in the broll manifest."""
    raw_manifest = str((getattr(job, "manifests", {}) or {}).get("broll") or "")
    if not raw_manifest.strip():
        return []
    manifest_path = Path(raw_manifest).expanduser()
    if not manifest_path.is_absolute():
        candidates = [
            job_path.parent / manifest_path,
            Path(str(getattr(job, "project_dir", "") or "")).expanduser()
            / manifest_path,
        ]
        manifest_path = next(
            (candidate for candidate in candidates if candidate.is_file()),
            candidates[0],
        )
    if not manifest_path.is_file():
        return []
    payload = _read_json_object_safe(manifest_path)
    assets = payload.get("assets")
    if not isinstance(assets, list):
        return []
    counts: dict[str, int] = {}
    for asset in assets:
        if not isinstance(asset, Mapping) or asset.get("approved") is False:
            continue
        meta = asset.get("meta")
        meta_map = meta if isinstance(meta, Mapping) else {}
        keys: list[str] = []
        candidate_id = str(meta_map.get("candidate_id") or "").strip()
        if candidate_id:
            keys.append(f"candidate:{candidate_id}")
        raw_path = str(asset.get("path") or "").strip()
        if raw_path:
            path = Path(raw_path).expanduser()
            if not path.is_absolute():
                path = manifest_path.parent / path
            try:
                keys.append(
                    "path:"
                    + str(path.resolve())
                )
            except OSError:
                keys.append("path:" + str(path))
        if not keys:
            keys.append(f"asset:{asset.get('asset_id') or ''}")
        for key in keys:
            counts[key] = counts.get(key, 0) + 1
    return sorted(key for key, count in counts.items() if count > 1)


def _run_engine(
    *,
    workspace: Path,
    showcase_out: Path,
    engine: str,
    a_roll: Path,
    b_roll_source: Path,
    stem: str,
    vault_data_dir: Path,
    vault_info: dict[str, Any],
    recipe_path: Path,
    recipe: Any,
    vault_enum: Any,
    llm_configured: bool,
    screenshot_path: str,
    seed_decup_from_cut: bool = False,
    auto_approve_clean: bool = False,
    pre_revised_job_state: Path | None = None,
    decup_cache_dir: Path | str | None = None,
    broll_shared_cache_dir: Path | str | None = None,
    prepared_media_cache_dir: Path | str | None = None,
    no_broll_source: bool = False,
    resume_review: bool = False,
    review_patch: Path | None = None,
    offline: bool = False,
    synthetic_only: bool = False,
    synthetic_fixture: bool = False,
    allow_synthetic_broll: bool = False,
    style_entry: Mapping[str, str] | None = None,
    vf_cut_job_path: Path | None = None,
    shared_broll_catalog_path: str = "",
    shared_broll_context: dict[str, Any] | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    from vf_core.contracts import JobState, read_json_model
    from vf_core.validator import validate_final_project

    if style_entry is not None:
        if vf_cut_job_path is None:
            raise ShowcaseError(
                "style_source_missing",
                "vf_cut_job_path é obrigatório para projetos de estilo",
                stage=str(style_entry.get("key") or "style"),
            )
        style_result = _run_style_long_project(
            workspace=workspace,
            showcase_out=showcase_out,
            spec_entry=style_entry,
            vf_cut_job_path=vf_cut_job_path,
            a_roll=a_roll,
            b_roll_source=b_roll_source,
            stem=stem,
            vault_data_dir=vault_data_dir,
            vault_info=vault_info,
            vault_enum=vault_enum,
            screenshot_path=screenshot_path,
            no_broll_source=no_broll_source,
            broll_shared_cache_dir=broll_shared_cache_dir,
            prepared_media_cache_dir=prepared_media_cache_dir,
            offline=offline,
            synthetic_only=synthetic_only,
            allow_synthetic_broll=allow_synthetic_broll,
            shared_broll_catalog_path=shared_broll_catalog_path,
            shared_broll_context=shared_broll_context,
            resume=bool(resume),
        )
        return {
            **style_result,
            "engine": str(style_entry.get("key") or ""),
            "status": "completed",
        }

    fixture_root = showcase_out.parent
    engine_out = _engine_output_dir(showcase_out, engine)
    engine_out.mkdir(parents=True, exist_ok=True)
    dark_real_broll = bool(
        _showcase_recipe_requires_real_dark_broll(recipe)
        and not allow_synthetic_broll
    )
    include_broll_source = bool(
        not no_broll_source and not dark_real_broll
    )
    inputs = _engine_inputs(
        fixture_root,
        engine=engine,
        a_roll=a_roll,
        b_roll_source=b_roll_source,
        stem=stem,
        include_b_roll_source=include_broll_source,
    )
    engine_input = Path(inputs[0].path)
    if llm_configured:
        from vf_core.env import load_workspace_env

        load_workspace_env()

    from vf_orchestrator import runner as runner_module
    from vf_orchestrator.models import StudioRunSpec

    StudioRunner = runner_module.StudioRunner
    studio = StudioRunner(workspace_root=workspace, timeout_sec=600.0)
    _default_worker = getattr(
        runner_module,
        "_default_worker_runner",
        None,
    )
    _original_bridge = getattr(
        runner_module,
        "_ORIGINAL_RUN_WORKER_JSON",
        None,
    )
    if (
        _default_worker is not None
        and getattr(studio, "worker_runner", None) is _default_worker
        and getattr(runner_module, "run_worker_json", None) is _original_bridge
    ):
        studio.worker_runner = _structured_worker_runner
    shared_cache_value = ""
    if decup_cache_dir is not None and str(decup_cache_dir).strip():
        shared_cache_value = str(
            Path(str(decup_cache_dir)).expanduser().resolve()
        )
    else:
        shared_cache_value = str(
            os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
            or os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        )
    base_kwargs: dict[str, Any] = {
        "mode": "single" if not include_broll_source else "multi_source",
        "inputs": inputs,
        "output_dir": str(engine_out),
        "shared_cache_dir": shared_cache_value,
        "channel_profile": "bernardes_ai",
        "recipe_slug": str(recipe_path),
        "decup_engine": engine,
        "decup_profile": "balanced",
        "aspect_preset": "landscape_16_9",
        "vault_data_dir": str(vault_data_dir),
        "use_cache": True,
        "auto_approve_clean": bool(auto_approve_clean),
        "decup_fail_policy": "best_effort_continue",
        "decup_max_attempts": 4,
        "allow_external_fallback": not (bool(offline) or bool(synthetic_only)),
        "allow_synthetic_broll": bool(allow_synthetic_broll),
        "offline": bool(offline),
        "shared_broll_catalog_path": str(shared_broll_catalog_path or ""),
    }
    installed_pre_revised: Path | None = None
    existing_resume_job = (
        _resume_find_job_state(
            engine_out,
            preferred_names=(
                f"{stem}_{engine}_job_state.json",
                f"{stem}_job_state.json",
                "job_state.json",
            ),
        )
        if resume
        else None
    )
    if pre_revised_job_state is not None and existing_resume_job is None:
        installed_pre_revised = _install_pre_revised_job_state(
            source_path=pre_revised_job_state,
            engine_out=engine_out,
            engine=engine,
            stem=stem,
            inputs=inputs,
        )
    decup_spec = StudioRunSpec(
        **base_kwargs,
        stages=["decup"],
        planner_mode="off",
    )

    def _seed_fallback() -> bool:
        vf_cut_work = (
            _engine_output_dir(showcase_out, "vf_cut")
            / "_dados"
            / "intermediarios"
            / "decup_work"
        )
        vf_decup_work = (
            engine_out / "_dados" / "intermediarios" / "decup_work"
        )
        return _seed_vf_decup_work(
            vf_cut_work=vf_cut_work,
            vf_decup_work=vf_decup_work,
            vf_decup_video=engine_input,
        )

    decup_work_dir = engine_out / "_dados" / "intermediarios" / "decup_work"
    review_patch_info: dict[str, Any] | None = None
    resolved_review_patch = (
        Path(review_patch).expanduser().resolve()
        if review_patch is not None
        else None
    )
    already_reviewed: dict[str, Any] | None = None
    if resume_review and resolved_review_patch is not None:
        already_reviewed = _already_reviewed_engine_info(
            engine_out=engine_out,
            engine=engine,
            engine_input=engine_input,
            patch_path=resolved_review_patch,
        )
    if already_reviewed is not None:
        review_patch_info = {
            "engine": engine,
            "ok": True,
            **already_reviewed,
        }
    elif resolved_review_patch is not None:
        review_patch_info = _apply_review_patch_for_engine(
            workspace=workspace,
            engine=engine,
            engine_out=engine_out,
            patch_path=resolved_review_patch,
        )
    try:
        decup_report, execution_mode = _run_decup_with_fallback(
            studio=studio,
            decup_spec=decup_spec,
            engine=engine,
            allow_seed_fallback=bool(seed_decup_from_cut),
            seed_fn=_seed_fallback,
            resume=bool(resume),
        )
    except ShowcaseError as exc:
        if exc.code == "decup_needs_review" and not exc.review_summary:
            derived_review = _review_summary_from_work_dir(decup_work_dir)
            exc.review_summary = derived_review
            exc.details["review_summary"] = derived_review
        raise
    if installed_pre_revised is not None:
        execution_mode = "pre_revised"
    decup_cache_hit = bool(getattr(decup_report, "cache_hit", False))
    decup_origin = (
        "pre_revised"
        if installed_pre_revised is not None
        else ("cache" if decup_cache_hit else "native")
    )
    job_path = Path(decup_report.job_state_path)
    _ensure_engine_job_inputs(job_path, inputs)
    job = read_json_model(job_path, JobState)
    _plan_candidate = _plan_path_for_job_state(job_path)
    _plan_verify = (
        _read_json_object_safe(_plan_candidate)
        if _plan_candidate is not None
        else {}
    )
    _raw_verify = _plan_verify.get("verify_passed")
    _verify_ok = _raw_verify is True
    _decup_report_artifacts = (
        decup_report.artifacts
        if isinstance(getattr(decup_report, "artifacts", None), Mapping)
        else {}
    )
    _decup_stage_artifacts = (
        _decup_report_artifacts.get("decup")
        if isinstance(_decup_report_artifacts.get("decup"), Mapping)
        else {}
    )
    _decup_best_effort = bool(
        _decup_stage_artifacts.get("best_effort_export") is True
    )
    _decup_best_effort_warning = str(
        _decup_stage_artifacts.get("best_effort_warning") or ""
    )
    if _raw_verify is False and not _decup_best_effort:
        _work_dir = (
            _plan_candidate.parent
            if _plan_candidate is not None
            else decup_work_dir
        )
        try:
            converged_result, convergence_warnings, convergence_attempts = (
                studio._run_decup_protocol_convergence(
                    engine=engine,  # type: ignore[arg-type]
                    video_path=engine_input,
                    work_dir=_work_dir,
                    output_dir=engine_out,
                    decup_profile="balanced",
                    aspect_preset="landscape_16_9",
                    glossary=[],
                    auto_approve_clean=True,
                    request_name="showcase_converge",
                    max_attempts=4,
                )
            )
        except Exception as exc:  # noqa: BLE001 - fail closed on convergence
            raise ShowcaseError(
                "verify_not_converged",
                f"{type(exc).__name__}: {exc}",
                stage="decup",
            ) from exc
        if (
            not converged_result.ok
            or converged_result.status != "completed"
        ):
            detail = "; ".join(
                convergence_warnings
                or converged_result.blocking_reasons
                or ["verify_passed_false"]
            )
            if getattr(converged_result, "status", "") != "needs_review":
                raise ShowcaseError(
                    "verify_not_converged",
                    detail,
                    stage="decup",
                    details={
                        "convergence_warnings": list(convergence_warnings),
                        "attempts": convergence_attempts,
                    },
                )
            try:
                converged_result, best_effort_warning = (
                    studio._run_best_effort_decup_export(
                        engine=engine,  # type: ignore[arg-type]
                        video_path=engine_input,
                        work_dir=_work_dir,
                        output_dir=engine_out,
                        decup_profile="balanced",
                        aspect_preset="landscape_16_9",
                        glossary=[],
                        request_name="showcase_best_effort",
                    )
                )
            except Exception as exc:  # noqa: BLE001 - fail closed export
                raise ShowcaseError(
                    "decup_export_missing_artifacts",
                    f"{type(exc).__name__}: {exc}",
                    stage="decup",
                ) from exc
            _decup_best_effort = True
            _decup_best_effort_warning = best_effort_warning
            decup_report = decup_report.model_copy(
                update={
                    "warnings": [
                        *list(getattr(decup_report, "warnings", []) or []),
                        best_effort_warning,
                    ]
                }
            )
            if converged_result.job_state_path:
                job_path = Path(converged_result.job_state_path)
                _ensure_engine_job_inputs(job_path, inputs)
                job = read_json_model(job_path, JobState)
        if _raw_verify is False and not _decup_best_effort:
            decup_report = decup_report.model_copy(
                update={
                    "artifacts": {
                        **dict(decup_report.artifacts or {}),
                        "decup_convergence_warnings": list(
                            convergence_warnings
                        ),
                        "decup_convergence_attempts": convergence_attempts,
                    }
                }
            )
            if converged_result.job_state_path:
                job_path = Path(converged_result.job_state_path)
                _ensure_engine_job_inputs(job_path, inputs)
                job = read_json_model(job_path, JobState)
            _verify_ok = True
    elif _raw_verify is False and _decup_best_effort:
        if not _decup_best_effort_warning:
            _decup_best_effort_warning = (
                f"decup_best_effort_continued:{engine}:decup_needs_review"
            )
    elif _raw_verify is None:
        _verify_ok = True
    transcript_path = Path(job.edited_transcript_path)
    transcript = _read_json(transcript_path)
    duration = float(transcript.get("edited_duration_sec") or 0.0)
    if duration <= 0.0:
        raise ShowcaseError(
            "invalid_edited_duration",
            f"{duration}",
            stage="decup",
        )
    width, height = _long_engine_dimensions(job_path, job, transcript)
    _validate_long_engine_output(
        engine=engine,
        width=width,
        height=height,
        edited_duration_sec=duration,
        source_duration_sec=_probe_duration(a_roll),
        synthetic_fixture=bool(
            synthetic_fixture or synthetic_only
        ),
    )
    scene_map = _ensure_showcase_scene_map(engine_out, job_path, job)
    plan_path: Path | None = None
    planner_mode = "llm_api" if llm_configured else "explicit_plan"
    api_broll_info: dict[str, Any] = _empty_api_broll_info("not_configured")
    plan: Any = None
    if not llm_configured:
        shared_used = False
        if isinstance(shared_broll_context, dict):
            if shared_broll_context.get("built") is not True:
                built_shared = build_shared_broll_catalog(
                    workspace=workspace,
                    showcase_out=showcase_out,
                    vault_data_dir=vault_data_dir,
                    shared_cache_dir=broll_shared_cache_dir,
                    transcript=transcript,
                    offline=bool(offline),
                    synthetic_only=bool(synthetic_only),
                )
                shared_broll_context.update(built_shared)
                shared_broll_context["built"] = True
            context_catalog = str(
                shared_broll_context.get("catalog_path") or ""
            )
            if context_catalog:
                shared_broll_catalog_path = context_catalog
                base_kwargs["shared_broll_catalog_path"] = context_catalog
            context_api_info = shared_broll_context.get("api_info")
            if isinstance(context_api_info, Mapping):
                api_broll_info = dict(context_api_info)
                shared_used = True
        if not shared_used:
            api_broll_info = search_showcase_api_brolls(
                workspace=workspace,
                transcript=transcript,
                output_dir=engine_out,
                vault_data_dir=vault_data_dir,
                shared_cache_dir=broll_shared_cache_dir,
                offline=bool(offline),
                synthetic_only=bool(synthetic_only),
            )
        raw_api_candidates = api_broll_info.get("api_candidates")
        if not isinstance(raw_api_candidates, list):
            raw_api_candidates = api_broll_info.get("candidates")
        api_candidates = (
            raw_api_candidates
            if isinstance(raw_api_candidates, list)
            else []
        )
        plan = build_high_retention_showcase_plan(
            transcript,
            scene_map,
            vault_info,
            api_candidates,
            duration=duration,
            recipe=recipe,
            vault_enum=vault_enum,
            recipe_slug=RECIPE_SLUG,
            screenshot_path=screenshot_path,
        )
        if scene_map is not None:
            plan = _fit_plan_brolls_to_scene_map(
                plan,
                scene_map,
                duration=duration,
            )
        required_effects = [
            str(effect)
            for effect in (getattr(recipe, "allowed_camera_fx", ()) or ())
            if str(effect).strip()
        ]
        present_effects = {
            str(item.effect) for item in getattr(plan, "camera_fx", ()) or ()
        }
        if required_effects and not set(required_effects) <= present_effects:
            from vf_core.edit_plan import CameraFxIntent, validate_edit_plan

            slots = _camera_fx_catalog_slots(
                duration,
                required_effects,
                blocked_windows=[
                    (float(item.start_sec), float(item.end_sec))
                    for item in getattr(plan, "brolls", ()) or ()
                    if not bool(
                        getattr(item, "pip_narrator", False)
                    )
                ],
            )
            candidate = plan.model_copy(
                update={
                    "camera_fx": [
                        CameraFxIntent.model_validate(slot) for slot in slots
                    ]
                }
            )
            violations = validate_edit_plan(
                candidate,
                recipe,
                vault_enum,
                float(duration),
            )
            if violations:
                detail = "; ".join(
                    f"{item.code}@{item.field_path}: {item.message}"
                    for item in violations[:8]
                )
                raise ShowcaseError(
                    "showcase_camera_fx_plan_invalid",
                    detail,
                    stage="plan",
                )
            plan = candidate
        plan = _validate_showcase_plan_or_raise(
            plan,
            recipe=recipe,
            vault_enum=vault_enum,
            duration=duration,
            stage="plan",
        )
        plan_path = showcase_out / f"{engine}_edit_plan.json"
        _write_json_atomic(plan_path, plan.model_dump(mode="json"))
        _seed_caption_collision_plan(
            engine_out,
            plan,
            transcript,
        )
    media_shared_cache_value = str(
        prepared_media_cache_dir
        or broll_shared_cache_dir
        or shared_cache_value
        or ""
    ).strip()
    if media_shared_cache_value:
        media_shared_cache_value = str(
            Path(media_shared_cache_value).expanduser().resolve()
        )
    base_kwargs["shared_broll_catalog_path"] = str(
        shared_broll_catalog_path or ""
    )
    rest_spec = StudioRunSpec(
        **{
            **base_kwargs,
            "shared_cache_dir": media_shared_cache_value,
        },
        stages=["plan", "broll", "mograph", "audio", "captions", "finalize"],
        planner_mode=planner_mode,
        edit_plan_path=str(plan_path) if plan_path is not None else "",
        reuse_plan=False,
    )
    rest_report = (
        studio.run(rest_spec, resume=True)
        if resume
        else studio.run(rest_spec)
    )
    if not rest_report.ok:
        errors = list(rest_report.errors)
        first = errors[0] if errors else {}
        raise ShowcaseError(
            str(first.get("code") or "pipeline_failed"),
            str(first.get("message") or "media stages failed"),
            stage=str(first.get("stage") or "pipeline"),
            fix_hint=str(first.get("fix_hint") or ""),
        )
    job_path = Path(rest_report.job_state_path or job_path)
    _ensure_engine_job_inputs(job_path, inputs)
    job = read_json_model(job_path, JobState)
    duplicate_broll_resources = _duplicate_long_broll_resources(
        job,
        job_path,
    )
    if duplicate_broll_resources:
        raise ShowcaseError(
            "broll_duplicate_resources",
            (
                f"{engine}: recursos B-roll repetidos em V2: "
                + ", ".join(duplicate_broll_resources[:8])
            ),
            stage="broll",
        )
    final_path = (
        Path(rest_report.final_kdenlive_path)
        if rest_report.final_kdenlive_path
        else engine_out / f"{stem}_{engine}_final.kdenlive"
    )
    validation = validate_final_project(
        final_path,
        job_path,
        output_dir=engine_out,
        require_zero_mp4=True,
        write_reports=True,
        strict_editorial=False,
    )
    rest_report.validation = validation
    if not rest_report.output_dir:
        rest_report.output_dir = str(engine_out.resolve())
    try:
        runner_module.refresh_run_summary(rest_report)
    except OSError:
        pass
    if validation.get("ok") is not True:
        raise ShowcaseError(
            "final_validation_failed",
            "; ".join(str(item) for item in validation.get("errors") or []),
            stage="validation",
        )
    editorial_duplicate_broll = list(
        (
            (validation.get("editorial_checks") or {}).get(
                "broll_duplicate_sources"
            )
            if isinstance(validation.get("editorial_checks"), Mapping)
            else []
        )
        or []
    )
    if editorial_duplicate_broll:
        raise ShowcaseError(
            "broll_duplicate_resources",
            (
                f"{engine}: validator detectou recursos B-roll repetidos: "
                + ", ".join(str(item) for item in editorial_duplicate_broll[:8])
            ),
            stage="broll",
        )
    transcript_doc = _read_json(Path(job.edited_transcript_path))
    words_kept = 0
    for sentence in transcript_doc.get("sentences") or []:
        if isinstance(sentence, dict):
            words_kept += len(sentence.get("words") or [])
    broll_sources_used = _engine_broll_sources_used(
        plan,
        job_path=job_path,
        job_payload=job.model_dump(mode="json"),
        api_info=api_broll_info,
    )
    real_plan_path = _plan_path_for_job_state(job_path)
    real_plan_payload = (
        _read_json_object_safe(real_plan_path)
        if real_plan_path is not None
        else {}
    )
    raw_verify_passed = real_plan_payload.get("verify_passed")
    if not isinstance(raw_verify_passed, bool):
        verify_summary_raw = real_plan_payload.get("verify_summary")
        raw_verify_passed = (
            verify_summary_raw.get("verify_passed")
            if isinstance(verify_summary_raw, Mapping)
            else None
        )
    real_verify_passed = raw_verify_passed is True
    return {
        "ok": True,
        "engine": engine,
        "status": "completed",
        "execution_mode": execution_mode,
        "decup_execution_mode": execution_mode,
        "decup_origin": decup_origin,
        "cache_hit": decup_cache_hit,
        "decup_cache_hit": decup_cache_hit,
        "pre_revised_job_state": (
            str(installed_pre_revised) if installed_pre_revised is not None else ""
        ),
        "output_dir": str(engine_out.resolve()),
        "job_state_path": str(job_path.resolve()),
        "base_timeline_path": str(job.base_timeline_path or ""),
        "edited_transcript_path": str(job.edited_transcript_path or ""),
        "aligned_words_path": str(job.cut_aligned_words_path or ""),
        "audio_envelope_path": str(job.audio_envelope_path or ""),
        "kdenlive_path": str(final_path.resolve()),
        "edited_duration_sec": round(duration, 6),
        "clip_count": len(transcript_doc.get("sentences") or []),
        "words_kept": words_kept,
        "elapsed_sec": round(
            float(decup_report.elapsed_sec) + float(rest_report.elapsed_sec),
            3,
        ),
        "kdenlive_valid": True,
        "verify_passed": bool(real_verify_passed),
        "verify_converged": bool(_verify_ok if _raw_verify is not False else real_verify_passed),
        "decup_best_effort_export": bool(_decup_best_effort),
        "decup_best_effort_warning": _decup_best_effort_warning,
        "warnings": (
            [_decup_best_effort_warning]
            if _decup_best_effort_warning
            else []
        ),
        "decup_convergence_warnings": list(
            (decup_report.artifacts or {}).get(
                "decup_convergence_warnings", []
            )
        )
        if isinstance(decup_report.artifacts, Mapping)
        else [],
        "cut_plan_path": str(real_plan_path or ""),
        "metrics": {
            "edited_duration_sec": round(duration, 6),
            "segment_count": len(transcript_doc.get("sentences") or []),
            "kept_word_count": words_kept,
            "kdenlive_valid": 1,
            "elapsed_sec": round(
                float(decup_report.elapsed_sec) + float(rest_report.elapsed_sec),
                3,
            ),
        },
        "validation": validation,
        "planner_mode_used": planner_mode,
        "broll_sources_used": broll_sources_used,
        "api_brolls": api_broll_info,
        "plan_path": str(
            plan_path.resolve()
            if plan_path is not None
            else (job_path.parent / "edit_plan.json")
        ),
        "review_patch": review_patch_info or {},
        "review_patch_path": (
            str(review_patch_info.get("review_patch_path") or "")
            if isinstance(review_patch_info, Mapping)
            else ""
        ),
        "review_patch_sha256": (
            str(review_patch_info.get("review_patch_sha256") or "")
            if isinstance(review_patch_info, Mapping)
            else ""
        ),
        "revision_action": (
            str(review_patch_info.get("revision_action") or "")
            if isinstance(review_patch_info, Mapping)
            else ""
        ),
        "decup_report": decup_report.model_dump(mode="json"),
        "pipeline_report": rest_report.model_dump(mode="json"),
    }


def _resolve_relative(path_raw: str, base: Path) -> Path:
    path = Path(str(path_raw)).expanduser()
    return path if path.is_absolute() else base / path


def _count_v3_pip_entries(xml_text: str) -> int:
    """Count final Kdenlive entries carrying PiP crop+qtblend filters."""
    if not str(xml_text or "").strip():
        return 0
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return 0
    count = 0
    for entry in root.iter("entry"):
        services = {
            str(prop.text or "").strip()
            for flt in entry.findall("filter")
            for prop in flt.findall("property")
            if prop.attrib.get("name") == "mlt_service"
        }
        if "avfilter.crop" in services and "qtblend" in services:
            count += 1
    return count


def _audit_engine_effects(
    *,
    engine: str,
    summary: dict[str, Any],
    plan_path: Path,
    b_roll_source: Path | None = None,
    include_b_roll_source: bool = True,
) -> dict[str, Any]:
    from vf_core.contracts import JobState, StageManifest, read_json_model
    from vf_core.envelope import BaseTimeline

    if summary.get("ok") is not True:
        return {"engine": engine, "ok": False, "error_code": summary.get("error_code", "")}
    job_path = Path(summary["job_state_path"])
    job = read_json_model(job_path, JobState)
    base: BaseTimeline | None = None
    if job.base_timeline_path:
        base_path = _resolve_relative(job.base_timeline_path, job_path.parent)
        if base_path.is_file():
            try:
                base = read_json_model(base_path, BaseTimeline)
            except (OSError, ValueError):
                base = None
    manifests: dict[str, StageManifest] = {}
    for key, raw in job.manifests.items():
        manifest_path = _resolve_relative(str(raw), job_path.parent)
        if not manifest_path.is_file():
            continue
        try:
            manifests[key] = read_json_model(manifest_path, StageManifest)
        except (OSError, ValueError):
            continue
    broll = manifests.get("broll")
    motion = manifests.get("motion")
    audio = manifests.get("audio")
    captions = manifests.get("captions")
    broll_assets = [a for a in (broll.assets if broll else []) if a.approved]
    motion_assets = [a for a in (motion.assets if motion else []) if a.approved]
    audio_assets = [a for a in (audio.assets if audio else []) if a.approved]
    caption_assets = [a for a in (captions.assets if captions else []) if a.approved]
    plan: dict[str, Any] = {}
    if plan_path.is_file():
        try:
            plan = _read_json(plan_path)
        except (OSError, ValueError):
            plan = {}
    plan_templates = {
        str(item.get("template") or "")
        for item in plan.get("mographs") or []
        if isinstance(item, dict)
    }
    plan_camera_effects = {
        str(item.get("effect") or "").strip()
        for item in plan.get("camera_fx") or []
        if isinstance(item, Mapping) and str(item.get("effect") or "").strip()
    }
    motion_meta = motion.meta if motion and isinstance(motion.meta, dict) else {}
    audio_meta = audio.meta if audio and isinstance(audio.meta, dict) else {}
    xml_text = ""
    final_path = Path(str(summary.get("kdenlive_path") or ""))
    if final_path.is_file():
        try:
            xml_text = final_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            xml_text = ""
    has_alpha_motion = [
        asset
        for asset in motion_assets
        if asset.kind == "video"
        and (
            bool((asset.meta or {}).get("has_alpha"))
            or str(asset.path).lower().endswith(".webm")
        )
    ]
    broll_videos = [a for a in broll_assets if a.kind == "video"]
    broll_images = [a for a in broll_assets if a.kind == "image"]
    broll_ken_burns = [
        asset
        for asset in broll_images
        if bool((asset.meta or {}).get("transform_keyframes"))
        or str((asset.meta or {}).get("motion") or "").strip()
        not in {"", "static"}
    ]
    pip_assets = [
        asset
        for asset in broll_assets
        if bool((asset.meta or {}).get("narrator_pip"))
        or bool((asset.meta or {}).get("pip_narrator"))
    ]
    input_roles = [str(item.role) for item in job.inputs]
    base_has_pool = False
    if base is not None and b_roll_source is not None:
        for asset in base.assets:
            try:
                if Path(asset.path).resolve() == b_roll_source.resolve():
                    base_has_pool = True
                    break
            except OSError:
                continue
    audio_sfx = [a for a in audio_assets if a.kind == "sfx"]
    audio_music = [a for a in audio_assets if a.kind == "music"]
    sfx_aligned = [
        item
        for item in audio_sfx
        if any(
            key in (item.meta or {})
            for key in (
                "visual_event_asset_id",
                "peak_frame_ms",
                "aligned_start_sec",
                "timing",
            )
        )
    ]
    captions_ok = any(
        item.kind == "subtitle"
        and str(item.path).lower().endswith(".ass")
        and Path(item.path).is_file()
        for item in caption_assets
    )
    dialogue_meta = any(
        key in audio_meta
        for key in (
            "dialogue_mode_used",
            "measured_lufs",
            "target_reached",
            "dialogue_gain_db",
        )
    )
    camera_meta = motion_meta.get("v1_camera_fx")
    camera_meta_effects: set[str] = set()
    if isinstance(camera_meta, list):
        for entry in camera_meta:
            if isinstance(entry, Mapping):
                effect = str(entry.get("effect") or "").strip()
            else:
                effect = str(entry or "").strip()
            if effect:
                camera_meta_effects.add(effect)
    v3_pip_entries = _count_v3_pip_entries(xml_text)
    multi_source_check: bool | str = (
        (
            "b_roll_source" in input_roles
            and ((base is not None and base.multi_source) or base_has_pool)
        )
        if include_b_roll_source and b_roll_source is not None
        else "not_applicable"
    )
    checks: dict[str, Any] = {
        "camera_fx_v1": bool(camera_meta_effects),
        **{
            f"camera_fx_{effect}": (
                effect in camera_meta_effects
                and effect in plan_camera_effects
            )
            for effect in _REQUIRED_CAMERA_FX
        },
        "broll_video": bool(broll_videos),
        "broll_image_ken_burns": bool(broll_images) and bool(broll_ken_burns),
        "narrator_pip_v3": bool(pip_assets),
        "pip_v3_synthesized": v3_pip_entries >= 1,
        "multi_source_b_roll_source": multi_source_check,
        "mograph_webm_alpha": len(has_alpha_motion) >= 1,
        "mograph_cards": bool(
            plan_templates.intersection({"lower_third", "kpi_counter"})
        )
        and len(has_alpha_motion) >= 1,
        "mograph_site_3d": bool(
            "site_3d" in plan_templates and has_alpha_motion
        ),
        "audio_dialogue_normalized": dialogue_meta,
        "audio_music_ducked": bool(audio_music),
        "audio_sfx_peak_synced": len(audio_sfx) >= 2 and bool(sfx_aligned),
        "captions_ass_safe_area": captions_ok and "avfilter.subtitles" in xml_text,
    }
    not_applicable_checks = [
        key
        for key, value in checks.items()
        if value == "not_applicable"
    ]
    return {
        "engine": engine,
        "ok": all(
            value is True or value == "not_applicable"
            for value in checks.values()
        ),
        "checks": {
            key: (
                "not_applicable"
                if value == "not_applicable"
                else bool(value)
            )
            for key, value in checks.items()
        },
        "not_applicable_checks": not_applicable_checks,
        "camera_fx_effects": sorted(camera_meta_effects),
        "plan_camera_fx_effects": sorted(plan_camera_effects),
        "counts": {
            "broll_video": len(broll_videos),
            "broll_image": len(broll_images),
            "broll_image_ken_burns": len(broll_ken_burns),
            "motion_alpha": len(has_alpha_motion),
            "pip_v3_synthesized": v3_pip_entries,
            "audio_music": len(audio_music),
            "audio_sfx": len(audio_sfx),
            "audio_sfx_aligned": len(sfx_aligned),
            "captions": len(caption_assets),
        },
    }


def _comparison_artifact_path(
    raw: object,
    summary: Mapping[str, Any],
    showcase_out: Path,
) -> Path | None:
    text = str(raw or "").strip()
    if not text:
        return None
    path = Path(text).expanduser()
    if path.is_absolute():
        return path.resolve() if path.is_file() else None
    bases: list[Path] = [Path(showcase_out)]
    for key in ("output_dir", "project_dir"):
        raw_dir = str(summary.get(key) or "").strip()
        if raw_dir:
            bases.insert(0, Path(raw_dir).expanduser())
    bases.append(Path.cwd())
    for base in bases:
        candidate = base / path
        if candidate.is_file():
            return candidate.resolve()
    return None


def _comparison_artifact_duration(path: Path) -> float | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(payload, Mapping):
        return None
    raw = payload.get("edited_duration_sec")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    duration = float(raw)
    if not math.isfinite(duration) or duration <= 0.0:
        return None
    return duration


def _comparison_kdenlive_ok(path: Path) -> bool:
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError):
        return False
    return str(root.tag or "").split("}")[-1].casefold() == "mlt"


def _comparison_engine_structural_errors(
    engine: str,
    summary: object,
    showcase_out: Path,
) -> list[str]:
    if not isinstance(summary, Mapping):
        return [f"{engine}:engine_summary_missing"]
    errors: list[str] = []
    if summary.get("ok") is not True:
        errors.append(f"{engine}:engine_not_ok")
    status = str(summary.get("status") or "").strip().casefold()
    if status in {"failed", "error", "aborted"}:
        errors.append(f"{engine}:engine_status={status}")
    validation = summary.get("validation")
    if isinstance(validation, Mapping) and validation.get("ok") is not True:
        errors.append(f"{engine}:validation_ok=False")
    if summary.get("kdenlive_valid") is False:
        errors.append(f"{engine}:kdenlive_invalid")
    raw_duration = summary.get("edited_duration_sec")
    if raw_duration is not None:
        if (
            isinstance(raw_duration, bool)
            or not isinstance(raw_duration, (int, float))
            or not math.isfinite(float(raw_duration))
            or float(raw_duration) <= 0.0
        ):
            errors.append(f"{engine}:edited_duration_sec<=0")
    for key, label in (
        ("kdenlive_path", "kdenlive"),
        ("base_timeline_path", "base_timeline"),
        ("edited_transcript_path", "edited_transcript"),
    ):
        path = _comparison_artifact_path(
            summary.get(key),
            summary,
            showcase_out,
        )
        if path is None:
            errors.append(f"{engine}:{label}_missing")
            continue
        if label == "kdenlive":
            if not _comparison_kdenlive_ok(path):
                errors.append(f"{engine}:kdenlive_invalid")
        elif _comparison_artifact_duration(path) is None:
            errors.append(f"{engine}:{label}_invalid")
    return list(dict.fromkeys(errors))


def _comparison_engine_best_effort(summary: object) -> bool:
    if not isinstance(summary, Mapping):
        return False
    if summary.get("decup_best_effort_export") is True:
        return True
    if summary.get("best_effort_export") is True:
        return True
    warning = str(summary.get("decup_best_effort_warning") or "")
    if "decup_best_effort_continued" in warning:
        return True
    status = str(summary.get("convergence_status") or "").casefold()
    return status.startswith("best_effort")


def _build_comparison(
    *,
    showcase_out: Path,
    engines: dict[str, dict[str, Any]],
    golden_model: Any,
    golden_mode: str,
    video_name: str,
    source_duration: float,
) -> tuple[dict[str, Any], Path, Path]:
    from vf_core.golden_benchmark import (
        build_decup_comparison,
        render_decup_comparison_html,
    )

    report = build_decup_comparison(
        engines=engines,
        profile="balanced",
        golden=golden_model,
        golden_mode=golden_mode,
        video_name=video_name,
        source_duration_sec=source_duration or None,
        output_dir=showcase_out,
    )
    execution_modes: dict[str, str] = {}
    execution_notes: dict[str, str] = {}
    for engine_name in ("vf_cut", "vf_decup"):
        raw_summary = engines.get(engine_name)
        summary = raw_summary if isinstance(raw_summary, Mapping) else {}
        mode = str(
            summary.get("execution_mode")
            or summary.get("decup_execution_mode")
            or "native"
        )
        execution_modes[engine_name] = mode
        execution_notes[engine_name] = mode
    report = report.model_copy(
        update={"execution_notes": execution_notes}
    )
    verify_converged = all(
        (engines.get(name) or {}).get("verify_passed") is not False
        for name in ("vf_cut", "vf_decup")
    )
    comparison_errors: list[str] = []
    for engine_name in ("vf_cut", "vf_decup"):
        comparison_errors.extend(
            _comparison_engine_structural_errors(
                engine_name,
                engines.get(engine_name),
                showcase_out,
            )
        )
    degraded_engines = [
        engine_name
        for engine_name in ("vf_cut", "vf_decup")
        if _comparison_engine_best_effort(engines.get(engine_name))
    ]
    html_path = render_decup_comparison_html(
        report,
        showcase_out / "decup_comparison.html",
        video_stem=Path(video_name).stem or "showcase",
    )
    json_path = showcase_out / "decup_comparison.json"
    payload: dict[str, Any] = {
        "schema_version": 1,
        "ok": not comparison_errors,
        "errors": list(comparison_errors),
        "comparison_errors": list(comparison_errors),
        "degraded_engines": list(degraded_engines),
        "pipeline_ok": bool(report.pipeline_ok),
        "all_gates_passed": bool(report.all_gates_passed),
        "video": video_name,
        "output_dir": str(showcase_out.resolve()),
        "decup_profile": "balanced",
        "channel_profile": "bernardes_ai",
        "aspect_preset": "landscape_16_9",
        "engines": engines,
        "cut": engines.get("vf_cut"),
        "decup": engines.get("vf_decup"),
        "comparison": report.comparison,
        "results": [engines.get("vf_cut"), engines.get("vf_decup")],
        "outputs": {"vf_cut": "vf_cut", "vf_decup": "vf_decup"},
        "comparison_path": str(json_path.resolve()),
        "comparison_html_path": str(html_path.resolve()),
        "execution_notes": dict(report.execution_notes),
        "decup_execution_modes": dict(execution_modes),
        "decup_execution_mode": execution_modes.get("vf_decup", "native"),
        "golden_mode": report.golden_mode,
        "reference_mode": report.reference_mode,
        "golden_reference_path": report.golden_reference_path,
        "golden_reference": (
            report.golden.model_dump(mode="json")
            if report.golden is not None
            else None
        ),
        "golden_metrics": {
            key: value.model_dump(mode="json")
            for key, value in report.engines.items()
        },
        "winner": report.winner,
        "winner_suggested": report.winner,
        "composite_status": report.composite_status,
        "golden_passed": dict(report.golden_passed),
        "golden_failure_reasons": {
            engine_name: (
                []
                if metric.passed
                else [str(item) for item in metric.failure_reasons]
            )
            for engine_name, metric in report.engines.items()
        },
        "decup_origin": {
            engine_name: _decup_origin_for_summary(
                engines.get(engine_name) or {}
            )
            for engine_name in ("vf_cut", "vf_decup")
        },
        "verify_passed": {
            engine_name: bool(
                (engines.get(engine_name) or {}).get("verify_passed")
                is True
            )
            for engine_name in ("vf_cut", "vf_decup")
        },
        "verify_converged": bool(verify_converged),
        "word_diff": report.word_diff,
        "word_diff_total": report.word_diff_total,
        "warnings": report.warnings,
        "benchmark": report.model_dump(mode="json"),
    }
    _write_json_atomic(json_path, payload)
    report_payload = report.model_dump(mode="json")
    report_payload["degraded_engines"] = list(degraded_engines)
    report_payload["comparison_errors"] = list(comparison_errors)
    return report_payload, html_path, json_path


def _discover_applied_broll_paths(job_path: Path) -> list[str]:
    try:
        from vf_core.contracts import JobState, StageManifest, read_json_model

        job = read_json_model(job_path, JobState)
        raw_manifest = (job.manifests or {}).get("broll")
        if not raw_manifest:
            return []
        manifest_path = Path(str(raw_manifest)).expanduser()
        if not manifest_path.is_absolute():
            candidates = [
                job_path.parent / manifest_path,
                Path(str(job.project_dir or "")).expanduser() / manifest_path,
            ]
            manifest_path = next(
                (candidate for candidate in candidates if candidate.is_file()),
                candidates[0],
            )
        if not manifest_path.is_file():
            return []
        manifest = read_json_model(manifest_path, StageManifest)
    except Exception:  # noqa: BLE001 - fixture fallback handles absence
        return []
    found: list[str] = []
    raw_applied = (manifest.meta or {}).get("applied_video_paths")
    if isinstance(raw_applied, list):
        for raw in raw_applied:
            path = Path(str(raw)).expanduser()
            if not path.is_absolute():
                path = manifest_path.parent / path
            if path.is_file() and str(path.resolve()) not in found:
                found.append(str(path.resolve()))
    for asset in manifest.assets:
        if not asset.approved or asset.kind not in {"video", "image"}:
            continue
        path = Path(str(asset.path)).expanduser()
        if not path.is_absolute():
            path = manifest_path.parent / path
        if path.is_file() and str(path.resolve()) not in found:
            found.append(str(path.resolve()))
    return found


def _showcase_bottom_media_paths(
    vf_cut_job_path: Path,
    shorts_media: Mapping[str, Any],
    fallback: Path,
) -> list[str]:
    discovered: list[str] = []
    seen: set[str] = set()

    def _append(raw: Path | str) -> None:
        path = Path(str(raw)).expanduser()
        if not path.is_file():
            return
        resolved = str(path.resolve())
        if resolved in seen:
            return
        seen.add(resolved)
        discovered.append(resolved)

    for raw in _discover_applied_broll_paths(vf_cut_job_path):
        _append(raw)
    for key in ("vault_clips", "broll_photos", "vault_images"):
        raw_clips = shorts_media.get(key)
        if isinstance(raw_clips, (list, tuple)):
            for raw in raw_clips:
                _append(raw)
        elif isinstance(raw_clips, (str, Path)) and str(raw_clips).strip():
            _append(raw_clips)
    if not discovered and fallback.is_file():
        _append(fallback)
    return discovered[:8]


def _short_audio_media_files(
    shorts_media: Mapping[str, Any],
) -> tuple[list[Path], list[Path]]:
    def _collect(raw: Any) -> None:
        if isinstance(raw, (list, tuple)):
            for item in raw:
                _collect(item)
            return
        if isinstance(raw, (str, Path)) and str(raw).strip():
            candidate = Path(str(raw)).expanduser()
            if not candidate.is_absolute():
                candidate = Path.cwd() / candidate
            if candidate.is_file():
                resolved = candidate.resolve()
                if resolved not in collected:
                    collected.append(resolved)

    collected: list[Path] = []
    for key in ("music_files", "music_01", "music_02", "music_tech", "music_ambient"):
        _collect(shorts_media.get(key))
    music_files = list(collected)
    collected = []
    for key in ("sfx_files",):
        _collect(shorts_media.get(key))
    for spec in fixtures.SFX_SPECS:
        _collect(shorts_media.get(str(spec["key"])))
    return music_files, list(collected)


def _short_state_duration_seconds(
    job_state_path: Path,
    job_payload: Mapping[str, Any],
    *,
    fallback: float,
) -> float:
    transcript_raw = str(job_payload.get("edited_transcript_path") or "").strip()
    if transcript_raw:
        transcript_path = Path(transcript_raw).expanduser()
        if not transcript_path.is_absolute():
            transcript_path = job_state_path.parent / transcript_path
        if transcript_path.is_file():
            try:
                payload = _read_json(transcript_path)
            except (OSError, ValueError):
                payload = {}
            raw_duration = payload.get("edited_duration_sec")
            if isinstance(raw_duration, (int, float)) and not isinstance(
                raw_duration, bool
            ):
                if float(raw_duration) > 0:
                    return float(raw_duration)
    base_raw = str(job_payload.get("base_timeline_path") or "").strip()
    if base_raw:
        base_path = Path(base_raw).expanduser()
        if not base_path.is_absolute():
            base_path = job_state_path.parent / base_path
        if base_path.is_file():
            try:
                payload = _read_json(base_path)
            except (OSError, ValueError):
                payload = {}
            raw_duration = payload.get("edited_duration_sec")
            if isinstance(raw_duration, (int, float)) and not isinstance(
                raw_duration, bool
            ):
                if float(raw_duration) > 0:
                    return float(raw_duration)
    reported = job_payload.get("duration_sec")
    if isinstance(reported, (int, float)) and not isinstance(reported, bool):
        if float(reported) > 0:
            return float(reported)
    return max(0.2, float(fallback))



_SHORT_CTA_PHRASES = (
    "se inscreve",
    "se inscreva",
    "membro do canal",
    "comenta aqui",
    "deixa o like",
    "deixa seu like",
    "assista ao video completo",
)
_SHORT_NUMBER_RE = re.compile(
    r"(?<![A-Za-zÀ-ÿ])(\d+(?:[.,]\d+)?)(?:\s*(%|x|k|mil|m))?(?![A-Za-zÀ-ÿ])",
    re.IGNORECASE,
)


def _short_fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(text or "").casefold())
    return "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )


def _short_badge(short_name: str) -> str:
    mapping = {
        "short_derived_9x16": "Derivado",
        "short_standalone_9x16": "Standalone",
        "short_01": "Short 01",
        "short_02": "Short 02",
        "short_03": "Short 03",
    }
    if short_name in mapping:
        return mapping[short_name]
    cleaned = str(short_name or "short").replace("_", " ").strip()
    return cleaned.title()[:24] or "Short"


def _short_slug_label(short_name: str) -> str:
    mapping = {
        "short_derived_9x16": "Derivado do longo",
        "short_standalone_9x16": "Vertical independente",
        "short_01": "Destaque 01",
        "short_02": "Destaque 02",
        "short_03": "Destaque 03",
    }
    if short_name in mapping:
        return mapping[short_name]
    cleaned = str(short_name or "short").replace("_", " ").strip()
    return cleaned.title() or "Short"


def _short_phrase(
    text: str,
    *,
    max_chars: int = 48,
    fallback: str = "",
) -> str:
    normalized = " ".join(str(text or "").split()).strip(
        " .,;:!?-–—"
    )
    if not normalized:
        return fallback
    if len(normalized) > max_chars:
        cut = normalized[:max_chars]
        boundary = cut.rfind(" ")
        if boundary > max_chars // 3:
            cut = cut[:boundary]
        normalized = cut.rstrip(" .,;:!?-–—")
    for index, character in enumerate(normalized):
        if character.isalpha():
            if character.islower():
                normalized = (
                    normalized[:index]
                    + character.upper()
                    + normalized[index + 1 :]
                )
            break
    return normalized or fallback


def _short_has_cta(text: str) -> bool:
    folded = _short_fold(text)
    return any(phrase in folded for phrase in _SHORT_CTA_PHRASES)


def _load_short_transcript_sentences(
    job_state_path: Path,
    job_payload: Mapping[str, Any],
    project_dir: Path,
    short_name: str,
) -> list[str]:
    candidates: list[Path] = []
    raw = str(job_payload.get("edited_transcript_path") or "").strip()
    if raw:
        raw_path = Path(raw).expanduser()
        if raw_path.is_absolute():
            candidates.append(raw_path)
        else:
            candidates.extend(
                [
                    job_state_path.parent / raw_path,
                    project_dir / raw_path,
                    project_dir / "_dados" / "state" / raw_path,
                ]
            )
    slug = _short_state_slug(short_name)
    candidates.extend(
        [
            project_dir / "_dados" / "state" / f"{slug}_edited_transcript.json",
            job_state_path.parent / f"{slug}_edited_transcript.json",
            project_dir / "edited_transcript.json",
        ]
    )
    payload: Mapping[str, Any] = {}
    for candidate in candidates:
        if not candidate.is_file():
            continue
        loaded = _read_json_object_safe(candidate)
        if loaded:
            payload = loaded
            break
    raw_sentences = payload.get("sentences")
    if not isinstance(raw_sentences, list):
        return []
    ordered: list[tuple[float, int, str]] = []
    for index, item in enumerate(raw_sentences):
        if not isinstance(item, Mapping):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            words = item.get("words")
            if isinstance(words, list):
                text = " ".join(
                    str(word.get("word") or word.get("text") or "").strip()
                    for word in words
                    if isinstance(word, Mapping)
                ).strip()
        if not text:
            continue
        raw_start = item.get(
            "edited_start_sec",
            item.get("start_sec", item.get("start", 0.0)),
        )
        try:
            start = float(raw_start)
        except (TypeError, ValueError):
            start = 0.0
        ordered.append((start, index, text))
    ordered.sort(key=lambda entry: (entry[0], entry[1]))
    return [text for _start, _index, text in ordered]


def _short_mograph_content(
    *,
    short_name: str,
    sentences: Sequence[str],
) -> dict[str, Any]:
    digest = hashlib.sha256(short_name.encode("utf-8")).digest()
    label = _short_slug_label(short_name)
    badge = _short_badge(short_name)
    clean_sentences = [
        " ".join(str(sentence).split()).strip()
        for sentence in sentences
        if str(sentence or "").strip()
        and not _short_has_cta(str(sentence))
    ]
    clean_sentences = [sentence for sentence in clean_sentences if sentence]
    title_fallback = f"{label} em foco"
    title = _short_phrase(
        clean_sentences[0] if clean_sentences else "",
        max_chars=44,
        fallback=title_fallback,
    )
    callout_source = ""
    for sentence in reversed(clean_sentences[1:]):
        if sentence != title:
            callout_source = sentence
            break
    if not callout_source and clean_sentences:
        callout_source = clean_sentences[0]
    callout_fallback = f"Veja {label} agora"
    callout_text = _short_phrase(
        callout_source,
        max_chars=56,
        fallback=callout_fallback,
    )
    if callout_text.casefold() == title.casefold():
        callout_text = callout_fallback
    metric_label = ""
    metric_value: int | float = 0
    metric_suffix = ""
    for sentence in clean_sentences:
        match = _SHORT_NUMBER_RE.search(sentence)
        if match is None:
            continue
        raw_number = match.group(1).replace(",", ".")
        try:
            number = float(raw_number)
        except ValueError:
            continue
        if not math.isfinite(number):
            continue
        suffix = (match.group(2) or "").strip()
        if suffix.casefold() in {"k", "mil"}:
            number *= 1000.0
        elif suffix.casefold() == "m":
            number *= 1_000_000.0
        if suffix == "%":
            metric_suffix = "%"
        elif suffix.casefold() in {"x"}:
            metric_suffix = "x"
        metric_value = int(number) if float(number).is_integer() else round(number, 2)
        metric_label = _short_phrase(
            sentence,
            max_chars=44,
            fallback=label,
        )
        break
    if not metric_label:
        candidates = [
            sentence
            for sentence in clean_sentences
            if sentence.casefold() != title.casefold()
        ] or clean_sentences
        impactful = (
            max(
                candidates,
                key=lambda item: (
                    item.count("!"),
                    item.count("?"),
                    len(item.split()),
                    len(item),
                ),
            )
            if candidates
            else ""
        )
        metric_label = _short_phrase(
            impactful,
            max_chars=44,
            fallback=f"Impacto {label}",
        )
        metric_value = 10 + int.from_bytes(digest[:2], "big") % 90
        metric_suffix = "%"
    return {
        "title": title,
        "callout": callout_text,
        "metric_label": metric_label,
        "metric_value": metric_value,
        "metric_suffix": metric_suffix,
        "badge": badge,
    }


def _showcase_short_mograph_specs(
    *,
    short_name: str,
    duration: float,
    profile: Any,
    sentences: Sequence[str] = (),
) -> list[dict[str, Any]]:
    content = _short_mograph_content(
        short_name=short_name,
        sentences=sentences,
    )
    title = str(content["title"])
    callout_text = str(content["callout"])
    metric_label = str(content["metric_label"])
    metric_value = content["metric_value"]
    metric_suffix = str(content["metric_suffix"])
    badge = str(content["badge"])
    start_sec = min(0.15, max(0.0, duration * 0.1))
    end_sec = min(
        max(start_sec + 0.2, duration - 0.05),
        start_sec + min(3.0, max(0.4, duration * 0.5)),
    )
    if end_sec <= start_sec:
        end_sec = start_sec + 0.2
    specs: list[dict[str, Any]] = [
        {
            "key": "lower_third",
            "render_template": "lower_third",
            "template": "lower_third",
            "asset_id": f"{short_name}_lower_third",
            "render_params": {
                "name": title,
                "role": profile.name,
                "title": title,
                "subtitle": profile.name,
                "kicker": badge,
                "position": "bottom_left",
            },
            "params": {
                "name": title,
                "role": profile.name,
                "title": title,
                "subtitle": profile.name,
                "kicker": badge,
                "position": "bottom_left",
            },
            "start_sec": start_sec,
            "end_sec": end_sec,
            "dock": "auto",
        }
    ]
    if duration < 20.0:
        return specs
    middle_start = max(
        end_sec + 0.4,
        min(duration - 2.0, duration * 0.40),
    )
    middle_length = min(3.0, max(1.6, duration * 0.10))
    middle_end = min(duration - 0.6, middle_start + middle_length)
    if middle_end <= middle_start + 0.2:
        middle_start = max(end_sec, min(duration - 1.0, duration * 0.5))
        middle_end = min(duration - 0.05, middle_start + 2.0)
    specs.append(
        {
            "key": "stat_card",
            "render_template": "stat",
            "template": "kpi_counter",
            "asset_id": f"{short_name}_stat_card",
            "render_params": {
                "label": metric_label,
                "value": metric_value,
                "suffix": metric_suffix,
                "subtitle": title,
                "alpha": True,
            },
            "params": {
                "value_to": metric_value,
                "label": metric_label,
                "suffix": metric_suffix,
                "accent_color": "#FFD60A",
            },
            "start_sec": round(middle_start, 3),
            "end_sec": round(middle_end, 3),
            "dock": "auto",
        }
    )
    close_length = min(2.8, max(1.6, duration * 0.09))
    close_start = max(middle_end + 0.5, duration - close_length - 0.6)
    close_end = min(duration - 0.05, close_start + close_length)
    if close_end <= close_start + 0.2:
        close_start = max(middle_end, duration - 1.5)
        close_end = duration
    specs.append(
        {
            "key": "callout_box",
            "render_template": "callout_box",
            "template": "callout_box",
            "asset_id": f"{short_name}_callout_box",
            "render_params": {
                "text": callout_text,
                "badge": badge,
                "position": "bottom_center",
            },
            "params": {
                "text": callout_text,
                "badge": badge,
                "position": "bottom_center",
            },
            "start_sec": round(close_start, 3),
            "end_sec": round(close_end, 3),
            "dock": "auto",
        }
    )
    return specs


def _short_camera_fx_items(
    *,
    short_name: str,
    duration: float,
    recipe: Any = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if short_name == "short_standalone_9x16":
        fx_end = round(min(float(duration), 3.0), 3)
        if fx_end > 0.05:
            items.append(
                {
                    "asset_id": f"{short_name}_camera_fx_zoom_in",
                    "kind": "camera_fx",
                    "effect": "zoom_in",
                    "start_sec": 0.0,
                    "end_sec": fx_end,
                    "approved": True,
                    "aspect_preset": "portrait_9_16",
                    "provider": "vf-mograph",
                    "creator": "vf-mograph",
                    "license": "generated",
                }
            )
        return items
    if short_name != "short_01" or duration < 20.0:
        return items
    target_count = min(4, _max_camera_fx_windows(duration))
    if target_count <= 0:
        return items
    allowed = [
        str(effect)
        for effect in (getattr(recipe, "allowed_camera_fx", ()) or ())
        if str(effect).strip()
    ]
    preferred = [
        effect
        for effect in ("zoom_in", "zoom_out", "pan_left", "pan_right")
        if not allowed or effect in allowed
    ]
    if len(preferred) < 4:
        pool = allowed or [
            "zoom_in",
            "zoom_out",
            "pan_left",
            "pan_right",
        ]
        for effect in pool:
            if effect not in preferred:
                preferred.append(effect)
            if len(preferred) >= 4:
                break
    while len(preferred) < 4:
        preferred.append(preferred[len(preferred) % max(1, len(preferred))])
    effects = preferred[:target_count]
    margin = min(0.5, max(0.05, float(duration) * 0.005))
    clip_duration = min(4.5, max(3.0, float(duration) * 0.09))
    available = max(0.0, float(duration) - 2.0 * margin)
    if available < target_count * clip_duration:
        clip_duration = max(0.5, available / max(1, target_count))
    if target_count > 1:
        gap = max(
            _MIN_CAMERA_FX_SPACING_SEC,
            (available - target_count * clip_duration)
            / (target_count - 1),
        )
    else:
        gap = 0.0
    cursor = margin
    for index, effect in enumerate(effects, start=1):
        start = round(cursor, 3)
        end = round(min(float(duration) - 0.05, cursor + clip_duration), 3)
        if end - start >= 3.0 - 1e-6:
            items.append(
                {
                    "asset_id": (
                        f"{short_name}_camera_fx_{index}_{effect}"
                    ),
                    "kind": "camera_fx",
                    "effect": effect,
                    "start_sec": start,
                    "end_sec": end,
                    "approved": True,
                    "aspect_preset": "portrait_9_16",
                    "provider": "vf-mograph",
                    "creator": "vf-mograph",
                    "license": "generated",
                }
            )
        cursor = end + gap
    return items


def _short_state_slug(short_name: str) -> str:
    slug = str(short_name or "").strip() or "short"
    return slug if slug.startswith("short_") else f"short_{slug}"


def _enrich_showcase_short(
    *,
    workspace: Path,
    short_name: str,
    job_state_path: Path,
    payload: Mapping[str, Any] | None = None,
    shorts_media: Mapping[str, Any] | None = None,
    vault_data_dir: Path | str | None = None,
    recipe: Any = None,
    fallback_duration: float = 8.0,
    fallback_source_video: str = "",
    sfx_rotation_index: int | None = None,
    shared_cache_dir: Path | str | None = None,
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Attach 9:16 MoGraph, captions and ducked Vault audio to one Short."""
    from vf_core.contracts import safe_area_for
    from vf_core.profiles import load_channel_profile
    from vf_core.workspace import ensure_project_layout

    errors: list[str] = []
    warnings: list[str] = []
    info: dict[str, Any] = {
        "mograph_manifest_path": "",
        "error_details": [],
    }
    structured_errors: list[dict[str, str]] = []
    info["error_details"] = structured_errors

    def _push_error(
        prefix: str,
        *,
        stage: str,
        error_code: str,
        message: str,
        fix_hint: str = "",
    ) -> dict[str, str]:
        structured = {
            "stage": stage,
            "error_code": error_code,
            "message": message,
            "fix_hint": fix_hint or _default_fix_hint(error_code),
        }
        structured_errors.append(structured)
        errors.append(_structured_error_text(prefix, structured))
        return structured

    if vault_data_dir is not None and str(vault_data_dir).strip():
        vault_data_dir = Path(str(vault_data_dir)).expanduser().resolve()
    payload_map = payload if isinstance(payload, Mapping) else {}
    try:
        raw_job = _read_json(job_state_path)
    except (OSError, ValueError):
        raw_job = {}
    job_payload: Mapping[str, Any] = (
        raw_job if isinstance(raw_job, Mapping) else {}
    )
    project_dir_raw = (
        str(job_payload.get("project_dir") or "").strip()
        or str(payload_map.get("output_dir") or "").strip()
    )
    if project_dir_raw:
        project_dir = Path(project_dir_raw).expanduser()
        if not project_dir.is_absolute():
            project_dir = Path.cwd() / project_dir
    else:
        state_parent = job_state_path.parent
        if (
            state_parent.name == "state"
            and state_parent.parent.name == "_dados"
        ):
            project_dir = state_parent.parent.parent
        else:
            project_dir = state_parent
    project_dir = project_dir.resolve()
    layout = ensure_project_layout(project_dir)
    duration = _short_state_duration_seconds(
        job_state_path,
        job_payload,
        fallback=fallback_duration,
    )
    source_video = (
        str(job_payload.get("source_video") or "").strip()
        or str(fallback_source_video or "").strip()
    )
    profile_name = str(
        job_payload.get("channel_profile") or "bernardes_ai"
    ).strip() or "bernardes_ai"
    try:
        profile = load_channel_profile(
            profile_name,
            search_from=workspace,
        )
    except ValueError:
        profile = load_channel_profile(
            "bernardes_ai",
            search_from=workspace,
        )

    def _payload_warnings(payload: Mapping[str, Any]) -> list[str]:
        raw = payload.get("warnings")
        if not isinstance(raw, list):
            return []
        return [
            str(item)
            for item in raw
            if isinstance(item, (str, int, float))
        ]

    resolved_shared_cache = (
        str(shared_cache_dir).strip()
        if shared_cache_dir is not None and str(shared_cache_dir).strip()
        else (
            os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
            or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
        )
    )
    mograph_enabled = (
        True if recipe is None else bool(getattr(recipe, "mograph_enabled", True))
    )
    info["mograph_required"] = bool(mograph_enabled)
    short_state_slug = _short_state_slug(short_name)
    mograph_asset_id = f"{short_name}_lower_third"
    if mograph_enabled:
        short_transcript_sentences = _load_short_transcript_sentences(
            job_state_path,
            job_payload,
            project_dir,
            short_name,
        )
        mograph_specs = _showcase_short_mograph_specs(
            short_name=short_name,
            duration=duration,
            profile=profile,
            sentences=short_transcript_sentences,
        )
        rendered_mographs: list[dict[str, Any]] = []
        mograph_failed = False
        for spec in mograph_specs:
            template = str(spec["template"])
            asset_id = str(spec["asset_id"])
            start_sec = float(spec["start_sec"])
            end_sec = float(spec["end_sec"])
            if end_sec <= start_sec:
                end_sec = start_sec + 0.2
            mograph_duration = round(max(0.2, end_sec - start_sec), 3)
            webm_path = layout.motion_dir / f"{short_name}_{spec['key']}.webm"
            webm_path.parent.mkdir(parents=True, exist_ok=True)
            render_args = [
                "render-template",
                "--template",
                str(spec["render_template"]),
                "--params",
                json.dumps(spec["render_params"], ensure_ascii=False),
                "--out",
                str(webm_path),
                "--aspect-preset",
                "portrait_9_16",
                "--duration",
                str(mograph_duration),
                "--theme",
                profile.theme,
            ]
            try:
                render_payload = _invoke_worker_json(
                    workspace,
                    "vf-mograph",
                    "vf-mograph",
                    render_args,
                    timeout=300.0,
                    vault_data_dir=vault_data_dir,
                )
            except Exception as exc:  # noqa: BLE001 - fail-closed report
                rendered_payload = _structured_exception(
                    exc,
                    stage="short_mograph_render",
                )
                render_payload = {
                    "ok": False,
                    "error_code": rendered_payload["error_code"],
                    "message": rendered_payload["message"],
                    "fix_hint": rendered_payload["fix_hint"],
                    "stage": rendered_payload["stage"],
                }
            warnings.extend(_payload_warnings(render_payload))
            if (
                render_payload.get("ok") is True
                and render_payload.get("has_alpha") is False
            ):
                info["mograph_error"] = _push_error(
                    f"short_{short_name}_mograph_alpha_missing",
                    stage="short_mograph_render",
                    error_code="mograph_alpha_missing",
                    message="WebM de MoGraph sem alpha VP9 real",
                )
                mograph_failed = True
                break
            if render_payload.get("ok") is not True:
                code = str(
                    render_payload.get("error_code")
                    or render_payload.get("error")
                    or "render_failed"
                )
                message = str(
                    render_payload.get("message")
                    or render_payload.get("error")
                    or code
                )
                info["mograph_error"] = _push_error(
                    f"short_{short_name}_mograph_failed",
                    stage=str(
                        render_payload.get("stage")
                        or "short_mograph_render"
                    ),
                    error_code=code,
                    message=message,
                    fix_hint=str(render_payload.get("fix_hint") or ""),
                )
                mograph_failed = True
                break
            raw_path = str(
                render_payload.get("path")
                or render_payload.get("output_path")
                or webm_path
            )
            resolved_webm = Path(raw_path).expanduser()
            if not resolved_webm.is_absolute():
                resolved_webm = project_dir / resolved_webm
            if (
                render_payload.get("has_alpha") is not True
                and resolved_webm.suffix.lower() == ".webm"
                and resolved_webm.is_file()
            ):
                from vf_core.ffmpeg import probe_webm_has_alpha

                if not probe_webm_has_alpha(resolved_webm):
                    info["mograph_error"] = _push_error(
                        f"short_{short_name}_mograph_alpha_missing",
                        stage="short_mograph_render",
                        error_code="mograph_alpha_missing",
                        message="WebM de MoGraph sem alpha VP9 real",
                    )
                    mograph_failed = True
                    break
            rendered_mographs.append(
                {
                    "asset_id": asset_id,
                    "kind": "graphic",
                    "template": template,
                    "params": spec["params"],
                    "local_path": str(resolved_webm.resolve()),
                    "start_sec": round(start_sec, 3),
                    "end_sec": round(end_sec, 3),
                    "approved": True,
                    "aspect_preset": "portrait_9_16",
                    "safe_area": safe_area_for(
                        "portrait_9_16"
                    ).model_dump(mode="json"),
                    "dock": str(spec.get("dock") or "auto"),
                    "enforce_reading_time": False,
                    "provider": "vf-mograph",
                    "creator": "vf-mograph",
                    "license": "generated",
                }
            )
        if not mograph_failed and rendered_mographs:
            items_path = (
                layout.state_dir
                / f"{short_state_slug}_motion_items.json"
            )
            items_path.parent.mkdir(parents=True, exist_ok=True)
            motion_items = list(rendered_mographs)
            motion_items.extend(
                _short_camera_fx_items(
                    short_name=short_name,
                    duration=duration,
                    recipe=recipe,
                )
            )
            _write_json_atomic(items_path, motion_items)
            apply_args = [
                "apply-stage",
                "--output-dir",
                str(project_dir),
                "--job-state",
                str(job_state_path),
                "--items",
                str(items_path),
                "--fallback-matte-error",
            ]
            if source_video:
                apply_args.extend(["--video", source_video])
            if resolved_shared_cache:
                apply_args.extend(
                    [
                        "--shared-cache-dir",
                        str(
                            Path(resolved_shared_cache)
                            .expanduser()
                            .resolve()
                        ),
                    ]
                )
            try:
                apply_payload = _invoke_worker_json(
                    workspace,
                    "vf-mograph",
                    "vf-mograph",
                    apply_args,
                    timeout=300.0,
                    vault_data_dir=vault_data_dir,
                )
            except Exception as exc:  # noqa: BLE001 - fail-closed report
                structured_exc = _structured_exception(
                    exc,
                    stage="short_mograph_apply",
                )
                apply_payload = {
                    "ok": False,
                    "error_code": structured_exc["error_code"],
                    "message": structured_exc["message"],
                    "fix_hint": structured_exc["fix_hint"],
                    "stage": structured_exc["stage"],
                }
            warnings.extend(_payload_warnings(apply_payload))
            if apply_payload.get("ok") is not True:
                code = str(
                    apply_payload.get("error_code")
                    or apply_payload.get("error")
                    or "apply_failed"
                )
                message = str(
                    apply_payload.get("message")
                    or apply_payload.get("error")
                    or code
                )
                info["mograph_error"] = _push_error(
                    f"short_{short_name}_mograph_apply_failed",
                    stage=str(
                        apply_payload.get("stage")
                        or "short_mograph_apply"
                    ),
                    error_code=code,
                    message=message,
                    fix_hint=str(apply_payload.get("fix_hint") or ""),
                )
            info["mograph_webm_path"] = str(
                rendered_mographs[0]["local_path"]
            )
            info["mograph_webm_paths"] = [
                str(item["local_path"]) for item in rendered_mographs
            ]
            info["mograph_manifest_path"] = str(
                apply_payload.get("manifest_path") or ""
            )
            info["mograph_templates"] = [
                str(item["template"]) for item in rendered_mographs
            ]

    captions_enabled = (
        True
        if recipe is None
        else str(getattr(recipe, "captions_mode", "smart")) != "off"
    )
    short_caption_preset = _showcase_short_caption_preset(short_name)
    info["caption_preset"] = short_caption_preset
    if captions_enabled:
        captions_args = [
            "generate",
            "--output-dir",
            str(project_dir),
            "--job-state",
            str(job_state_path),
            "--preset",
            short_caption_preset,
            "--mode",
            "full",
            "--align-words",
            "auto",
            "--caption-size",
            "grande",
            "--caption-position",
            "lower_third",
            "--channel-profile",
            profile.name,
            "--theme",
            profile.theme,
        ]
        try:
            captions_payload = _invoke_worker_json(
                workspace,
                "vf-captions",
                "vf-captions",
                captions_args,
                timeout=300.0,
                vault_data_dir=vault_data_dir,
            )
        except Exception as exc:  # noqa: BLE001 - fail-closed report
            structured_exc = _structured_exception(
                exc,
                stage="short_captions",
            )
            captions_payload = {
                "ok": False,
                "error_code": structured_exc["error_code"],
                "message": structured_exc["message"],
                "fix_hint": structured_exc["fix_hint"],
                "stage": structured_exc["stage"],
            }
        warnings.extend(_payload_warnings(captions_payload))
        if captions_payload.get("ok") is not True:
            code = str(
                captions_payload.get("error_code")
                or captions_payload.get("error")
                or "captions_failed"
            )
            message = str(
                captions_payload.get("message")
                or captions_payload.get("error")
                or code
            )
            _push_error(
                f"short_{short_name}_captions_failed",
                stage=str(
                    captions_payload.get("stage") or "short_captions"
                ),
                error_code=code,
                message=message,
                fix_hint=str(captions_payload.get("fix_hint") or ""),
            )
        else:
            info["captions_ass_path"] = str(
                captions_payload.get("ass_path") or ""
            )
            info["captions_manifest_path"] = str(
                captions_payload.get("manifest_path") or ""
            )

    music_files, sfx_files = _short_audio_media_files(
        shorts_media if isinstance(shorts_media, Mapping) else {}
    )
    music_enabled = (
        True if recipe is None else bool(getattr(recipe, "music_enabled", True))
    )
    sfx_enabled = (
        True if recipe is None else bool(getattr(recipe, "sfx_enabled", True))
    )
    music_placements: list[dict[str, Any]] = []
    if music_enabled and music_files:
        music_path = music_files[0]
        music_placements.append(
            {
                "asset_id": f"{short_name}_music",
                "local_path": str(music_path),
                "start_sec": 0.0,
                "end_sec": round(max(0.2, duration), 3),
                "loop": False,
                "base_gain_db": -18.0,
                "duck_gain_db": -28.0,
                "fade_in_sec": 1.0,
                "fade_out_sec": 1.5,
                "approved": True,
                "title": music_path.stem,
                "provider": "local",
                "license": "local_curated",
            }
        )
    sfx_placements: list[dict[str, Any]] = []
    if sfx_enabled and sfx_files:
        if sfx_rotation_index is None:
            _sfx_offset = sum(ord(ch) for ch in short_name) % len(sfx_files)
        else:
            _sfx_offset = (max(0, int(sfx_rotation_index)) * 2) % len(sfx_files)
        _rotated_sfx = (
            [*sfx_files[_sfx_offset:], *sfx_files[:_sfx_offset]]
            if _sfx_offset
            else list(sfx_files)
        )
        if duration >= 20.0:
            _sfx_count = min(
                6,
                max(4, int(round(duration / 7.0))),
            )
            _sfx_interval = min(
                8.0,
                max(6.0, duration / max(1, _sfx_count)),
            )
            _sfx_start = min(0.6, max(0.1, duration * 0.05))
            _sfx_times = [
                min(
                    duration - 0.1,
                    _sfx_start + index * _sfx_interval,
                )
                for index in range(_sfx_count)
            ]
            _sfx_entries = [
                (
                    _rotated_sfx[index % len(_rotated_sfx)],
                    at_sec,
                    index,
                )
                for index, at_sec in enumerate(_sfx_times)
            ]
        else:
            _sfx_entries = []
            _previous_sfx_at: float | None = None
            for index, sfx_path in enumerate(_rotated_sfx[:2]):
                fraction = 0.08 if index == 0 else 0.68
                at_sec = min(
                    max(0.1, duration * fraction),
                    max(0.0, duration - 0.1),
                )
                if _previous_sfx_at is not None:
                    at_sec = max(at_sec, _previous_sfx_at + 1.5)
                    if at_sec >= duration - 0.05:
                        continue
                if duration - at_sec < 0.1:
                    continue
                _previous_sfx_at = at_sec
                _sfx_entries.append((sfx_path, at_sec, index))
        for sfx_path, at_sec, index in _sfx_entries:
            if duration - at_sec < 0.1:
                continue
            max_duration = round(
                min(1.0, max(0.1, duration - at_sec)),
                3,
            )
            stem = sfx_path.stem.casefold()
            if "pop" in stem:
                category = "pop"
            elif "click" in stem:
                category = "click"
            elif "hit" in stem or "impact" in stem:
                category = "hit"
            elif "whoosh" in stem or "swoosh" in stem:
                category = "whoosh"
            else:
                category = ("whoosh", "click", "pop", "hit")[index % 4]
            uses_mograph_event = bool(index == 0 and mograph_enabled)
            placement: dict[str, Any] = {
                "asset_id": f"{short_name}_sfx_{index + 1:02d}",
                "local_path": str(sfx_path),
                "at_sec": round(at_sec, 3),
                "max_duration_sec": max_duration,
                "category": category,
                "gain_db": -18.0,
                "align_peak": True,
                "sync_to_visual": uses_mograph_event,
                "reason": "short_peak_sync",
                "title": sfx_path.stem,
                "provider": "local",
                "license": "local_curated",
                "approved": True,
                "peak_frame_ms": 250,
            }
            if uses_mograph_event:
                placement["event_asset_id"] = mograph_asset_id
            sfx_placements.append(placement)
    music_json_path: Path | None = None
    if music_placements:
        music_json_path = (
            layout.state_dir / f"{short_state_slug}_music.json"
        )
        music_json_path.parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(music_json_path, music_placements)
    sfx_json_path: Path | None = None
    if sfx_placements:
        sfx_json_path = layout.state_dir / f"{short_state_slug}_sfx.json"
        sfx_json_path.parent.mkdir(parents=True, exist_ok=True)
        _write_json_atomic(sfx_json_path, sfx_placements)
    audio_args = [
        "apply",
        "--output-dir",
        str(project_dir),
        "--job-state",
        str(job_state_path),
        "--normalize-dialogue",
        "--dialogue-mode",
        "normalized_wav",
        "--target-lufs",
        "-16.0",
        "--voice-polish",
        profile.voice_polish,
        "--ducking-mode",
        "tight_adaptive",
        "--review",
    ]
    if source_video:
        audio_args.extend(["--video", source_video])
    if music_json_path is not None:
        audio_args.extend(["--music", str(music_json_path)])
    if sfx_json_path is not None:
        audio_args.extend(["--sfx", str(sfx_json_path)])
    from vf_core.video_cache import resolve_shared_media_pool

    audio_args.extend(
        [
            "--shared-cache-dir",
            str(
                Path(resolved_shared_cache).expanduser().resolve()
                if resolved_shared_cache
                else resolve_shared_media_pool("audio")
            ),
        ]
    )
    if vault_data_dir is not None and str(vault_data_dir).strip():
        audio_args.extend(["--vault-data-dir", str(vault_data_dir)])
    try:
        audio_payload = _invoke_worker_json(
            workspace,
            "vf-audio",
            "vf-audio",
            audio_args,
            timeout=300.0,
            vault_data_dir=vault_data_dir,
        )
    except Exception as exc:  # noqa: BLE001 - fail-closed report
        structured_exc = _structured_exception(
            exc,
            stage="short_audio",
        )
        audio_payload = {
            "ok": False,
            "error_code": structured_exc["error_code"],
            "message": structured_exc["message"],
            "fix_hint": structured_exc["fix_hint"],
            "stage": structured_exc["stage"],
        }
    warnings.extend(_payload_warnings(audio_payload))
    if audio_payload.get("ok") is not True:
        code = str(
            audio_payload.get("error_code")
            or audio_payload.get("error")
            or "audio_failed"
        )
        message = str(
            audio_payload.get("message")
            or audio_payload.get("error")
            or code
        )
        _push_error(
            f"short_{short_name}_audio_failed",
            stage=str(audio_payload.get("stage") or "short_audio"),
            error_code=code,
            message=message,
            fix_hint=str(audio_payload.get("fix_hint") or ""),
        )
    else:
        info["audio_manifest_path"] = str(
            audio_payload.get("manifest_path") or ""
        )
        info["dialogue_wav_path"] = str(
            audio_payload.get("dialogue_wav_path") or ""
        )
        info["music_count"] = int(audio_payload.get("music_count") or 0)
        info["sfx_count"] = int(audio_payload.get("sfx_count") or 0)
    info["project_dir"] = str(project_dir)
    info["duration_sec"] = round(duration, 3)
    return info, errors, warnings



def _load_short_source_sentences(
    job_state_path: Path,
    fallback_duration: float,
) -> tuple[float, list[tuple[float, float, str]]]:
    duration = max(0.2, float(fallback_duration or 0.0))
    job = _read_json_object_safe(job_state_path)
    raw_path = str(job.get("edited_transcript_path") or "").strip()
    if not raw_path:
        return duration, []
    transcript_path = Path(raw_path).expanduser()
    if not transcript_path.is_absolute():
        transcript_path = job_state_path.parent / transcript_path
    if not transcript_path.is_file():
        return duration, []
    payload = _read_json_object_safe(transcript_path)
    if not payload:
        return duration, []
    raw_duration = payload.get("edited_duration_sec")
    if isinstance(raw_duration, (int, float)) and not isinstance(raw_duration, bool):
        if float(raw_duration) > 0:
            duration = float(raw_duration)
    sentences: list[tuple[float, float, str]] = []
    raw_sentences = payload.get("sentences")
    if isinstance(raw_sentences, list):
        for item in raw_sentences:
            if not isinstance(item, Mapping):
                continue
            start = item.get(
                "edited_start_sec",
                item.get("start_sec", item.get("start")),
            )
            end = item.get(
                "edited_end_sec",
                item.get("end_sec", item.get("end")),
            )
            if isinstance(start, bool) or isinstance(end, bool):
                continue
            if not isinstance(start, (int, float)) or not isinstance(
                end, (int, float)
            ):
                continue
            if float(end) <= float(start) or float(start) < 0.0:
                continue
            sentences.append(
                (float(start), float(end), str(item.get("text") or ""))
            )
    sentences.sort(key=lambda item: (item[0], item[1]))
    return duration, sentences


def _short_window_candidates(
    duration: float,
    sentences: Sequence[tuple[float, float, str]],
    *,
    min_len: float,
    max_len: float,
    target_len: float | None = None,
) -> list[tuple[float, float]]:
    target = min(max_len, max(min_len, float(target_len or min_len)))
    candidates: list[tuple[float, float]] = []
    seen: set[tuple[float, float]] = set()
    for index, (start, _end, _text) in enumerate(sentences):
        if start >= duration:
            break
        chosen_end: float | None = None
        best_diff: float | None = None
        for _s, end, _t in sentences[index:]:
            span = end - start
            if span > max_len:
                break
            if span < min_len:
                continue
            diff = abs(span - target)
            if best_diff is None or diff < best_diff - 1e-9:
                best_diff = diff
                chosen_end = end
        if chosen_end is None:
            continue
        key = (round(start, 3), round(min(duration, chosen_end), 3))
        if key[1] <= key[0] or key in seen:
            continue
        seen.add(key)
        candidates.append(key)
    if not candidates:
        length = min(duration, max(1.0, target))
        cursor = 0.0
        while cursor + length <= duration + 1e-6:
            key = (round(cursor, 3), round(min(duration, cursor + length), 3))
            if key not in seen:
                seen.add(key)
                candidates.append(key)
            cursor += 5.0
    if not candidates:
        candidates.append((0.0, round(duration, 3)))
    return candidates


def _short_pair_overlap_ratio(
    left: tuple[float, float],
    right: tuple[float, float],
) -> float:
    overlap = max(0.0, min(left[1], right[1]) - max(left[0], right[0]))
    shorter = max(
        1e-9,
        min(left[1] - left[0], right[1] - right[0]),
    )
    return overlap / shorter


def _pick_showcase_short_window(
    duration: float,
    sentences: Sequence[tuple[float, float, str]],
    *,
    index: int,
    total: int,
    exclude_windows: Sequence[tuple[float, float]] = (),
) -> tuple[float, float] | None:
    if duration < 60.0:
        return None
    desired_len = min(40.0, max(30.0, duration * 0.10))
    min_len = min(desired_len, max(20.0, desired_len * 0.75))
    max_len = min(55.0, desired_len + 8.0)
    candidates = _short_window_candidates(
        duration,
        sentences,
        min_len=min_len,
        max_len=max_len,
        target_len=desired_len,
    )
    anchors = (0.12, 0.37, 0.62, 0.87)
    anchor = anchors[index % len(anchors)]
    desired_start = max(
        0.0,
        min(
            max(0.0, duration - desired_len),
            duration * anchor - desired_len / 2.0,
        ),
    )

    def _overlap_seconds(
        window: tuple[float, float],
        excluded: tuple[float, float],
    ) -> float:
        return max(
            0.0,
            min(window[1], excluded[1]) - max(window[0], excluded[0]),
        )

    def _separated(window: tuple[float, float]) -> bool:
        for excluded in exclude_windows:
            if _overlap_seconds(window, excluded) > 1e-9:
                return False
            if (
                window[1] <= excluded[0]
                and excluded[0] - window[1] < 10.0
            ):
                return False
            if (
                excluded[1] <= window[0]
                and window[0] - excluded[1] < 10.0
            ):
                return False
        return True

    strict = [candidate for candidate in candidates if _separated(candidate)]
    pool = strict or [
        candidate
        for candidate in candidates
        if all(
            _overlap_seconds(candidate, excluded) <= 1e-9
            for excluded in exclude_windows
        )
    ]
    if not pool:
        return None

    def _score(candidate: tuple[float, float]) -> tuple[float, float, float]:
        max_overlap = max(
            (
                _short_pair_overlap_ratio(candidate, excluded)
                for excluded in exclude_windows
            ),
            default=0.0,
        )
        return (
            round(max_overlap, 6),
            abs(candidate[0] - desired_start)
            + abs((candidate[1] - candidate[0]) - desired_len) * 0.25,
            candidate[0],
        )

    chosen = min(pool, key=_score)
    return round(chosen[0], 3), round(chosen[1], 3)


def _ensure_isolated_short_output(
    *,
    showcase_out: Path,
    output_root: Path,
    short_name: str,
    vf_cut_job_path: Path,
) -> None:
    resolved_output = Path(output_root).expanduser().resolve()
    vf_cut_root = _engine_output_dir(showcase_out, "vf_cut").expanduser().resolve()
    job_path = Path(vf_cut_job_path).expanduser().resolve()
    if (
        resolved_output == vf_cut_root
        or vf_cut_root in resolved_output.parents
        or resolved_output == job_path
    ):
        raise ShowcaseError(
            "short_output_collides_with_long_engine",
            (
                f"Short {short_name} output_dir={resolved_output} "
                f"colide com vf_cut/{vf_cut_root}"
            ),
            stage="shorts",
        )


def _mlt_timecode_to_frames(
    value: str,
    fps_num: int,
    fps_den: int,
) -> int:
    match = re.fullmatch(
        r"(\d+):(\d+):(\d+)(?:\.(\d+))?",
        str(value or "").strip(),
    )
    if match is None:
        return 0
    hours, minutes, seconds = (int(match.group(index)) for index in (1, 2, 3))
    fraction = match.group(4) or "0"
    total_seconds = (
        hours * 3600
        + minutes * 60
        + seconds
        + int(fraction) / (10 ** len(fraction))
    )
    return int(round(total_seconds * fps_num / max(1, fps_den)))


def _xml_property_text(element: ET.Element, name: str) -> str:
    prop = element.find(f"property[@name='{name}']")
    return str(prop.text or "") if prop is not None else ""


def _xml_filter_props(filter_element: ET.Element) -> dict[str, str]:
    return {
        str(prop.get("name") or ""): str(prop.text or "")
        for prop in filter_element.findall("property")
    }


def _xml_entry_services(entry: ET.Element) -> dict[str, dict[str, str]]:
    services: dict[str, dict[str, str]] = {}
    for item in entry.findall("filter"):
        props = _xml_filter_props(item)
        key = str(
            props.get("kdenlive_id") or props.get("mlt_service") or ""
        ).strip()
        if key:
            services[key] = props
    return services


def _xml_playlist_stats(
    playlist: ET.Element,
    *,
    fps_num: int,
    fps_den: int,
) -> dict[str, Any]:
    covered_frames = 0
    blanks_between_entries: list[int] = []
    all_blanks: list[int] = []
    entries: list[ET.Element] = []
    pending_blank_frames = 0
    seen_entry = False
    for child in list(playlist):
        if child.tag == "blank":
            frames = _mlt_timecode_to_frames(
                str(child.get("length") or ""),
                fps_num,
                fps_den,
            )
            if frames <= 0:
                continue
            all_blanks.append(frames)
            pending_blank_frames += frames
            continue
        if child.tag != "entry":
            continue
        if seen_entry and pending_blank_frames > 0:
            blanks_between_entries.append(pending_blank_frames)
        pending_blank_frames = 0
        seen_entry = True
        in_frame = _mlt_timecode_to_frames(
            str(child.get("in") or ""),
            fps_num,
            fps_den,
        )
        out_frame = _mlt_timecode_to_frames(
            str(child.get("out") or ""),
            fps_num,
            fps_den,
        )
        covered_frames += max(0, out_frame - in_frame + 1)
        entries.append(child)
    return {
        "entries": entries,
        "entry_count": len(entries),
        "covered_frames": covered_frames,
        "internal_blanks": blanks_between_entries,
        "all_blanks": all_blanks,
    }


def _style_face_box_from_job(job_state_path: Path | None) -> list[float] | None:
    if job_state_path is None or not job_state_path.is_file():
        return None
    try:
        job = json.loads(job_state_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(job, dict):
        return None
    raw_manifest = str((job.get("manifests") or {}).get("broll") or "").strip()
    if not raw_manifest:
        return None
    manifest_path = Path(raw_manifest).expanduser()
    if not manifest_path.is_absolute():
        manifest_path = job_state_path.parent / manifest_path
    if not manifest_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    for asset in manifest.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        meta = asset.get("meta") if isinstance(asset.get("meta"), dict) else {}
        raw_box = meta.get("pip_face_box") or meta.get("face_box")
        if (
            isinstance(raw_box, list)
            and len(raw_box) == 4
        ):
            try:
                return [float(value) for value in raw_box]
            except (TypeError, ValueError):
                continue
    return None


def _audit_style_long_project(
    kdenlive_path: Path | str,
    *,
    key: str,
    caption_preset: str = "",
    pip_mode: str = "",
    job_state_path: Path | None = None,
    dynamic_plan_path: Path | None = None,
) -> dict[str, Any]:
    """Deterministic contract audit for 08/09 style long projects."""
    from vf_core.kdenlive import validate_kdenlive_file

    path = Path(str(kdenlive_path or "")).expanduser()
    issues: list[str] = []
    if not path.is_file():
        return {
            "ok": False,
            "issues": ["kdenlive_missing"],
            "metrics": {},
        }
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, OSError) as exc:
        return {
            "ok": False,
            "issues": [f"invalid_xml:{type(exc).__name__}"],
            "metrics": {},
        }
    profile_el = root.find("profile")
    try:
        fps_num = int(profile_el.get("frame_rate_num") or 30) if profile_el is not None else 30
        fps_den = int(profile_el.get("frame_rate_den") or 1) if profile_el is not None else 1
        canvas_w = int(profile_el.get("width") or 1920) if profile_el is not None else 1920
        canvas_h = int(profile_el.get("height") or 1080) if profile_el is not None else 1080
    except ValueError:
        fps_num, fps_den, canvas_w, canvas_h = 30, 1, 1920, 1080
    try:
        kdenlive_report = validate_kdenlive_file(path)
    except (ValueError, OSError, ET.ParseError) as exc:
        kdenlive_report = {"ok": False, "errors": [str(exc)]}
        issues.append(f"validate_kdenlive_file_failed:{exc}")
    total_frames = int(kdenlive_report.get("total_frames") or 0)
    from vf_core.kdenlive import validate_no_black_bars_and_motion

    bars_issues = validate_no_black_bars_and_motion(root)
    issues.extend(bars_issues)

    playlists = {
        str(playlist.get("id") or ""): playlist
        for playlist in root.findall("playlist")
    }
    tracks: dict[str, dict[str, ET.Element]] = {}
    for tractor in root.findall("tractor"):
        if _xml_property_text(tractor, "kdenlive:projectTractor") == "1":
            continue
        name = _xml_property_text(tractor, "kdenlive:track_name").strip()
        if not name:
            continue
        track_el = tractor.find("track")
        if track_el is None:
            continue
        playlist = playlists.get(str(track_el.get("producer") or ""))
        if playlist is not None:
            tracks[name] = {"tractor": tractor, "playlist": playlist}

    def _track(name: str) -> dict[str, Any] | None:
        bucket = tracks.get(name)
        if bucket is None:
            return None
        stats = _xml_playlist_stats(
            bucket["playlist"],
            fps_num=fps_num,
            fps_den=fps_den,
        )
        stats["tractor"] = bucket["tractor"]
        stats["hide"] = _xml_property_text(bucket["tractor"], "kdenlive:hide") == "1"
        return stats

    def _pct(stats: dict[str, Any] | None) -> float:
        if stats is None or total_frames <= 0:
            return 0.0
        return max(0.0, min(100.0, stats["covered_frames"] / total_frames * 100.0))

    def _track_any(*names: str) -> dict[str, Any] | None:
        for name in names:
            stats = _track(name)
            if stats is not None:
                return stats
        return None

    is_dynamic = str(key or "") == "long_dynamic_ready_16x9"
    v1 = _track("V1 Principal")
    v2 = _track("V2 B-Roll")
    v3 = _track_any("V4 Motion", "V3 Motion")
    v4 = _track_any("V3 PiP", "V4 PiP")
    a1 = _track("A1 Voz")
    a2 = _track("A2 SFX")
    a3 = _track("A3 Música")
    metrics: dict[str, Any] = {
        "total_frames": total_frames,
        "v1_present": v1 is not None,
        "v1_hidden": bool(v1 and v1.get("hide")),
        "v1_entry_count": int(v1["entry_count"]) if v1 else 0,
        "v2_entry_count": int(v2["entry_count"]) if v2 else 0,
        "v2_coverage_pct": round(_pct(v2), 3),
        "v2_internal_blanks": list(v2["internal_blanks"]) if v2 else [],
        "v4_present": v4 is not None,
        "v4_entry_count": int(v4["entry_count"]) if v4 else 0,
        "v4_coverage_pct": round(_pct(v4), 3),
        "v4_internal_blanks": list(v4["internal_blanks"]) if v4 else [],
        "v3_entry_count": int(v3["entry_count"]) if v3 else 0,
        "a1_entry_count": int(a1["entry_count"]) if a1 else 0,
        "a2_entry_count": int(a2["entry_count"]) if a2 else 0,
        "a3_entry_count": int(a3["entry_count"]) if a3 else 0,
        "black_bar_issues": list(bars_issues),
        "captions_preset_ok": False,
        "ken_burns_entries": 0,
        "v4_crop_entries": 0,
        "v4_drawbox_entries": 0,
        "v4_top_corner_entries": 0,
        "v4_face_centered": False,
    }
    if kdenlive_report.get("ok") is not True:
        issues.append("kdenlive_report_not_ok")
    dynamic_metrics: dict[str, Any] = {}
    if is_dynamic and dynamic_plan_path is not None:
        plan_candidate = Path(str(dynamic_plan_path)).expanduser()
        if plan_candidate.is_file():
            try:
                plan_payload = _read_json_object_safe(plan_candidate)
            except (OSError, ValueError):
                plan_payload = {}
            dynamic_metrics = dict(plan_payload.get("metrics") or {})
            blocks_raw = plan_payload.get("blocks")
            if isinstance(blocks_raw, list) and blocks_raw:
                from vf_core.dynamic_visual import (
                    DynamicVisualBlock,
                    validate_dynamic_visual_blocks,
                )

                try:
                    blocks_value = [
                        DynamicVisualBlock(**dict(item))
                        for item in blocks_raw
                        if isinstance(item, Mapping)
                    ]
                except TypeError:
                    blocks_value = []
                if blocks_value:
                    try:
                        duration_value = float(
                            plan_payload.get("total_duration_sec")
                            or (total_frames / max(fps_num / fps_den, 1e-9))
                        )
                    except (TypeError, ValueError):
                        duration_value = 0.0
                    issues.extend(
                        f"dynamic_plan:{item}"
                        for item in validate_dynamic_visual_blocks(
                            blocks_value,
                            duration_value,
                        )
                    )
            metrics["dynamic_plan"] = dynamic_metrics
            metrics["dynamic_plan_issues"] = [
                item for item in issues if item.startswith("dynamic_plan:")
            ]

    ken_burns = 0
    if v2 is not None:
        for entry in v2["entries"]:
            services = _xml_entry_services(entry)
            qtblend = services.get("qtblend")
            if qtblend and str(qtblend.get("rect") or "").strip():
                ken_burns += 1
        metrics["ken_burns_entries"] = ken_burns

    if not is_dynamic:
        if v2 is None:
            issues.append("v2_broll_missing")
        else:
            if _pct(v2) < 99.0:
                issues.append(f"v2_coverage_below_99:{_pct(v2):.2f}")
            if v2["internal_blanks"]:
                issues.append("v2_internal_blank")
            if ken_burns != v2["entry_count"] or ken_burns == 0:
                issues.append(
                    f"v2_ken_burns_incomplete:{ken_burns}/{v2['entry_count']}"
                )
        if v3 is None or int(v3["entry_count"]) == 0:
            issues.append("v3_motion_missing")
    else:
        broll_count = (
            int(dynamic_metrics.get("broll_count") or 0)
            if dynamic_metrics
            else (int(v2["entry_count"]) if v2 else 0)
        )
        if broll_count > 0:
            if v2 is None or int(v2["entry_count"]) == 0:
                issues.append("v2_broll_missing")
            elif ken_burns != v2["entry_count"]:
                issues.append(
                    f"v2_ken_burns_incomplete:{ken_burns}/{v2['entry_count']}"
                )
        mograph_count = (
            int(dynamic_metrics.get("mograph_count") or 0)
            if dynamic_metrics
            else (int(v3["entry_count"]) if v3 else 0)
        )
        if mograph_count > 0 and (
            v3 is None or int(v3["entry_count"]) == 0
        ):
            issues.append("v3_motion_missing")
        if v1 is None:
            issues.append("v1_missing")
        elif dynamic_metrics:
            modality_counts = dynamic_metrics.get("modality_counts")
            modality_map = (
                dict(modality_counts)
                if isinstance(modality_counts, Mapping)
                else {}
            )
            a_roll_count = int(modality_map.get("a_roll_fx") or 0)
            if a_roll_count > 0 and int(v1["entry_count"]) == 0:
                issues.append("v1_aroll_fx_missing")
            pip_count = int(dynamic_metrics.get("pip_count") or 0)
            if pip_count > 0 and (
                v4 is None or int(v4["entry_count"]) == 0
            ):
                issues.append("v4_pip_missing")
            duration_sec = float(
                dynamic_metrics.get("total_duration_sec") or 0.0
            )
            if duration_sec >= 60.0:
                if not bool(dynamic_metrics.get("has_all_modalities")):
                    issues.append("dynamic_missing_modalities")
                if (
                    float(dynamic_metrics.get("duration_stdev_sec") or 0.0)
                    < 0.85 - 1e-3
                ):
                    issues.append("dynamic_duration_not_varied")
                spacings = dynamic_metrics.get("mograph_spacings")
                if isinstance(spacings, list) and len(spacings) >= 2:
                    if (
                        float(
                            dynamic_metrics.get(
                                "mograph_spacing_stdev_sec"
                            )
                            or 0.0
                        )
                        < 3.0 - 1e-3
                    ):
                        issues.append("dynamic_mograph_spacing_not_varied")
    for label, stats in (
        ("a1", a1),
        ("a2", a2),
        ("a3", a3),
    ):
        if stats is None or int(stats["entry_count"]) == 0:
            issues.append(f"{label}_missing")

    is_dark = pip_mode == "none"
    is_overlay = pip_mode == "always"
    if is_dark and not is_dynamic:
        if v1 is None or not bool(v1.get("hide")) or int(v1["entry_count"]) != 0:
            issues.append("v1_not_hidden")
        if v4 is not None and int(v4["entry_count"]) > 0:
            issues.append("v4_pip_present_in_dark_style")
    if is_overlay and not is_dynamic:
        if v4 is None:
            issues.append("v4_pip_missing")
        else:
            if _pct(v4) < 99.0:
                issues.append(f"v4_coverage_below_99:{_pct(v4):.2f}")
            if v4["internal_blanks"]:
                issues.append("v4_internal_blank")
            face_box = _style_face_box_from_job(job_state_path)
            crop_ok = 0
            drawbox_ok = 0
            top_corner_ok = 0
            centered_ok = False
            for entry in v4["entries"]:
                services = _xml_entry_services(entry)
                crop = services.get("avfilter.crop")
                drawbox = services.get("avfilter.drawbox")
                if crop:
                    crop_ok += 1
                    try:
                        crop_x = float(crop.get("av.x") or 0.0)
                        crop_w = float(crop.get("av.w") or 0.0)
                        if (
                            face_box is not None
                            and crop_w > 0
                        ):
                            center_x = (crop_x + crop_w / 2.0) / float(canvas_w)
                            if abs(center_x - face_box[0]) <= 0.18:
                                centered_ok = True
                    except (TypeError, ValueError):
                        pass
                if drawbox and str(drawbox.get("av.color") or "").strip():
                    try:
                        if float(drawbox.get("av.t") or 0) > 0:
                            drawbox_ok += 1
                    except (TypeError, ValueError):
                        pass
                qtblend = services.get("qtblend")
                if qtblend:
                    rect_text = str(qtblend.get("rect") or "")
                    for sample in rect_text.split(";"):
                        if "=" not in sample:
                            continue
                        tokens = sample.split("=", 1)[1].split()
                        if len(tokens) < 5:
                            continue
                        try:
                            x, y, w, _h = (float(value) for value in tokens[:4])
                        except ValueError:
                            continue
                        if (
                            y <= float(canvas_h) * 0.30
                            and (
                                x <= float(canvas_w) * 0.35
                                or x + w >= float(canvas_w) * 0.65
                            )
                        ):
                            top_corner_ok += 1
                        break
            metrics["v4_crop_entries"] = crop_ok
            metrics["v4_drawbox_entries"] = drawbox_ok
            metrics["v4_top_corner_entries"] = top_corner_ok
            metrics["v4_face_centered"] = centered_ok
            if crop_ok != int(v4["entry_count"]) or crop_ok == 0:
                issues.append("v4_crop_missing")
            if drawbox_ok != int(v4["entry_count"]) or drawbox_ok == 0:
                issues.append("v4_drawbox_missing")
            if top_corner_ok != int(v4["entry_count"]) or top_corner_ok == 0:
                issues.append("v4_not_in_top_safe_corner")
            if face_box is not None and not centered_ok:
                issues.append("v4_face_not_centered")

    if caption_preset:
        sidecar = path.with_name(f"{path.name}.ass")
        preset_ok = False
        if sidecar.is_file():
            try:
                ass_text = sidecar.read_text(encoding="utf-8-sig", errors="replace")
                preset_ok = re.search(
                    rf"(?m)^Style:\s*{re.escape(caption_preset)}(?:,|_)",
                    ass_text,
                ) is not None
            except OSError:
                preset_ok = False
        metrics["captions_preset_ok"] = preset_ok
        if not preset_ok:
            issues.append(f"captions_preset_mismatch:{caption_preset}")
    return {
        "ok": not issues,
        "issues": issues,
        "metrics": metrics,
    }


def _run_style_long_project(
    *,
    workspace: Path,
    showcase_out: Path,
    spec_entry: Mapping[str, str],
    vf_cut_job_path: Path,
    a_roll: Path,
    b_roll_source: Path,
    stem: str,
    vault_data_dir: Path,
    vault_info: dict[str, Any],
    vault_enum: Any,
    screenshot_path: str,
    no_broll_source: bool = False,
    broll_shared_cache_dir: Path | str | None = None,
    prepared_media_cache_dir: Path | str | None = None,
    offline: bool = False,
    synthetic_only: bool = False,
    allow_synthetic_broll: bool = False,
    shared_broll_catalog_path: str = "",
    shared_broll_context: dict[str, Any] | None = None,
    resume: bool = False,
) -> dict[str, Any]:
    from vf_orchestrator import runner as runner_module
    from vf_orchestrator.models import StudioRunSpec

    from vf_core.contracts import JobState, read_json_model, write_json_atomic
    from vf_core.recipe_spec import load_recipe_spec
    from vf_core.validator import validate_final_project

    key = str(spec_entry["key"])
    published_name = str(spec_entry["published_name"])
    recipe_slug = str(spec_entry["recipe_slug"])
    recipe_path = workspace / "recipes" / f"{recipe_slug}.md"
    recipe = load_recipe_spec(recipe_path)
    out_dir = showcase_out / key
    existing_resume_job = (
        _resume_find_job_state(
            out_dir,
            preferred_names=(
                f"{stem}_vf_cut_job_state.json",
                f"{stem}_{key}_job_state.json",
                f"{stem}_job_state.json",
            ),
        )
        if resume
        else None
    )
    if out_dir.exists() and not resume:
        shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    dark_real_broll = bool(
        _showcase_recipe_requires_real_dark_broll(recipe)
        and not allow_synthetic_broll
    )
    include_broll_source = bool(
        not no_broll_source and not dark_real_broll
    )
    inputs = _engine_inputs(
        showcase_out.parent,
        engine="vf_cut",
        a_roll=a_roll,
        b_roll_source=b_roll_source,
        stem=stem,
        include_b_roll_source=include_broll_source,
    )
    if existing_resume_job is not None:
        job_path = existing_resume_job[0]
    else:
        job_path = _install_pre_revised_job_state(
            source_path=vf_cut_job_path,
            engine_out=out_dir,
            engine="vf_cut",
            stem=stem,
            inputs=inputs,
        )
    job = read_json_model(job_path, JobState)
    desired_hide = bool(recipe.hide_v1)
    if bool(job.hide_v1) != desired_hide:
        job = job.model_copy(update={"hide_v1": desired_hide})
        write_json_atomic(job_path, job)
    _ensure_showcase_scene_map(out_dir, job_path, job)
    try:
        from vf_core.scene_map import load_scene_map

        job = read_json_model(job_path, JobState)
        style_scene_map = load_scene_map(job)
    except (OSError, ValueError):
        style_scene_map = None
    transcript_path = Path(str(job.edited_transcript_path or "")).expanduser()
    transcript = _read_json(transcript_path)
    duration = float(transcript.get("edited_duration_sec") or 0.0)
    if duration <= 0.0:
        raise ShowcaseError(
            "invalid_edited_duration",
            f"{duration}",
            stage=key,
        )
    speech_segments: list[dict[str, Any]] = []
    for sentence in transcript.get("sentences") or []:
        if not isinstance(sentence, Mapping):
            continue
        try:
            start_sec = float(
                sentence.get("edited_start_sec")
                or sentence.get("start_sec")
                or 0.0
            )
            end_sec = float(
                sentence.get("edited_end_sec")
                or sentence.get("end_sec")
                or start_sec
            )
        except (TypeError, ValueError):
            continue
        if end_sec <= start_sec:
            continue
        speech_segments.append(
            {
                "start_sec": start_sec,
                "end_sec": end_sec,
                "text": str(sentence.get("text") or ""),
            }
        )
    dynamic_blocks: list[Any] | None = None
    dynamic_plan_path: Path | None = None
    dynamic_plan_payload: dict[str, Any] = {}
    if recipe.slug == "long_dynamic_ready_16x9":
        from vf_core.dynamic_visual import (
            DYNAMIC_FORMAT_ID,
            dynamic_visual_metrics,
            plan_dynamic_visual_blocks,
            validate_dynamic_visual_blocks,
        )

        dynamic_blocks = plan_dynamic_visual_blocks(
            duration,
            speech_segments,
            seed=42,
        )
        dynamic_issues = validate_dynamic_visual_blocks(
            dynamic_blocks,
            duration,
        )
        if dynamic_issues:
            raise ShowcaseError(
                "long_dynamic_plan_invalid",
                "; ".join(dynamic_issues[:8]),
                stage=key,
            )
        dynamic_metrics = dynamic_visual_metrics(dynamic_blocks, duration)
        dynamic_plan_path = showcase_out / f"{key}_dynamic_blocks.json"
        dynamic_plan_payload = {
            "format_id": DYNAMIC_FORMAT_ID,
            "published_name": published_name,
            "seed": 42,
            "total_duration_sec": round(duration, 6),
            "blocks": [dict(block.__dict__) for block in dynamic_blocks],
            "metrics": dynamic_metrics,
            "issues": list(dynamic_issues),
        }
        _write_json_atomic(dynamic_plan_path, dynamic_plan_payload)
    plan = fixtures.build_showcase_edit_plan(
        edited_duration_sec=duration,
        recipe=recipe,
        vault_enum=vault_enum,
        vault_info=vault_info,
        recipe_slug=recipe.slug,
        screenshot_path=screenshot_path,
        speech_segments=speech_segments,
        dynamic_blocks=dynamic_blocks,
    )
    if dark_real_broll:
        plan = _strip_synthetic_broll_vault_ids(
            plan,
            vault_enum=vault_enum,
        )
    if recipe.slug == "long_dynamic_ready_16x9" and style_scene_map is not None:
        plan = _fit_dynamic_plan_to_scene_map(
            plan,
            style_scene_map,
            duration=duration,
            recipe=recipe,
        )
    plan = _validate_showcase_plan_or_raise(
        plan,
        recipe=recipe,
        vault_enum=vault_enum,
        duration=duration,
        stage=key,
    )
    plan_path = showcase_out / f"{key}_edit_plan.json"
    _write_json_atomic(plan_path, plan.model_dump(mode="json"))
    studio = runner_module.StudioRunner(
        workspace_root=workspace,
        timeout_sec=600.0,
    )
    _default_worker = getattr(
        runner_module,
        "_default_worker_runner",
        None,
    )
    _original_bridge = getattr(
        runner_module,
        "_ORIGINAL_RUN_WORKER_JSON",
        None,
    )
    if (
        _default_worker is not None
        and getattr(studio, "worker_runner", None) is _default_worker
        and getattr(runner_module, "run_worker_json", None) is _original_bridge
    ):
        studio.worker_runner = _structured_worker_runner
    run_spec = StudioRunSpec(
        mode="single" if not include_broll_source else "multi_source",
        inputs=inputs,
        output_dir=str(out_dir),
        channel_profile="bernardes_ai",
        recipe_slug=str(recipe_path),
        decup_engine="vf_cut",
        decup_profile="balanced",
        decup_fail_policy="best_effort_continue",
        decup_max_attempts=4,
        shared_cache_dir=str(
            prepared_media_cache_dir
            or broll_shared_cache_dir
            or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
            or os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
            or os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
        ),
        aspect_preset="landscape_16_9",
        vault_data_dir=str(vault_data_dir),
        use_cache=True,
        allow_external_fallback=not (bool(offline) or bool(synthetic_only)),
        allow_synthetic_broll=bool(allow_synthetic_broll),
        offline=bool(offline),
        shared_broll_catalog_path=str(shared_broll_catalog_path or ""),
        stages=["plan", "broll", "mograph", "audio", "captions", "finalize"],
        planner_mode="explicit_plan",
        edit_plan_path=str(plan_path),
        reuse_plan=False,
        broll_allow_source_reuse=True,
    )
    report = (
        studio.run(run_spec, resume=True)
        if resume
        else studio.run(run_spec)
    )
    if not report.ok:
        errors = list(report.errors)
        first = errors[0] if errors else {}
        raise ShowcaseError(
            str(first.get("code") or "style_project_failed"),
            str(first.get("message") or f"{key} pipeline failed"),
            stage=str(first.get("stage") or key),
            fix_hint=str(first.get("fix_hint") or ""),
        )
    job_path = Path(report.job_state_path or job_path)
    job = read_json_model(job_path, JobState)
    final_path = (
        Path(report.final_kdenlive_path)
        if report.final_kdenlive_path
        else out_dir / f"{stem}_{key}_final.kdenlive"
    )
    validation = validate_final_project(
        final_path,
        job_path,
        output_dir=out_dir,
        require_zero_mp4=True,
        write_reports=True,
        strict_editorial=False,
    )
    report.validation = validation
    if not report.output_dir:
        report.output_dir = str(out_dir.resolve())
    try:
        runner_module.refresh_run_summary(report)
    except OSError:
        pass
    if validation.get("ok") is not True:
        raise ShowcaseError(
            "final_validation_failed",
            "; ".join(str(item) for item in validation.get("errors") or []),
            stage=key,
        )
    audit = _audit_style_long_project(
        final_path,
        key=key,
        caption_preset=str(getattr(recipe, "caption_preset", "") or ""),
        pip_mode=str(getattr(recipe, "pip_mode", "auto") or "auto"),
        job_state_path=job_path,
        dynamic_plan_path=dynamic_plan_path,
    )
    if audit.get("ok") is not True:
        raise ShowcaseError(
            "style_long_contract_failed",
            "; ".join(str(item) for item in audit.get("issues") or []),
            stage=key,
        )
    return {
        "ok": True,
        "key": key,
        "published_name": published_name,
        "recipe_slug": recipe_slug,
        "caption_preset": str(getattr(recipe, "caption_preset", "") or ""),
        "pip_mode": str(getattr(recipe, "pip_mode", "auto") or "auto"),
        "hide_v1": bool(recipe.hide_v1),
        "output_dir": str(out_dir.resolve()),
        "job_state_path": str(job_path.resolve()),
        "kdenlive_path": str(final_path.resolve()),
        "plan_path": str(plan_path.resolve()),
        "dynamic_plan_path": (
            str(dynamic_plan_path.resolve())
            if dynamic_plan_path is not None
            else ""
        ),
        "dynamic_validation": (
            dynamic_plan_payload.get("metrics", {})
            if dynamic_plan_payload
            else {}
        ),
        "edited_duration_sec": round(duration, 6),
        "validation": validation,
        "contract_audit": audit,
        "warnings": list(report.warnings),
        "pipeline_report": report.model_dump(mode="json"),
    }


def _create_style_long_projects(
    *,
    workspace: Path,
    showcase_out: Path,
    engines: Mapping[str, Mapping[str, Any]],
    a_roll: Path,
    b_roll_source: Path,
    stem: str,
    vault_data_dir: Path,
    vault_info: dict[str, Any],
    vault_enum: Any,
    screenshot_path: str,
    no_broll_source: bool = False,
    broll_shared_cache_dir: Path | str | None = None,
    prepared_media_cache_dir: Path | str | None = None,
    offline: bool = False,
    synthetic_only: bool = False,
    auto_approve_clean: bool = False,
    allow_synthetic_broll: bool = False,
    shared_broll_catalog_path: str = "",
    shared_broll_context: dict[str, Any] | None = None,
    resume: bool = False,
) -> tuple[dict[str, dict[str, Any]], list[str], list[dict[str, Any]]]:
    vf_cut = engines.get("vf_cut") or {}
    raw_job = str(vf_cut.get("job_state_path") or "").strip()
    if vf_cut.get("ok") is not True or not raw_job:
        return {}, [], []
    source_job = Path(raw_job).expanduser()
    if not source_job.is_file():
        return {}, [], []
    projects: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    details: list[dict[str, Any]] = []
    from vf_core.parallel import run_parallel_ordered
    from vf_core.recipe_spec import load_recipe_spec

    def _run_style_entry(
        entry: Mapping[str, str],
    ) -> tuple[
        str,
        dict[str, Any],
        str,
        dict[str, Any] | None,
    ]:
        key = str(entry["key"])
        recipe_slug = str(entry["recipe_slug"])
        try:
            if resume:
                resumed = _resume_style_payload(
                    workspace=workspace,
                    showcase_out=showcase_out,
                    entry=entry,
                    stem=stem,
                )
                if resumed is not None:
                    return key, resumed, "", None
            recipe_path = workspace / "recipes" / f"{recipe_slug}.md"
            summary = _run_engine(
                workspace=workspace,
                showcase_out=showcase_out,
                engine=key,
                a_roll=a_roll,
                b_roll_source=b_roll_source,
                stem=stem,
                vault_data_dir=vault_data_dir,
                vault_info=vault_info,
                recipe_path=recipe_path,
                recipe=load_recipe_spec(recipe_path),
                vault_enum=vault_enum,
                llm_configured=False,
                screenshot_path=screenshot_path,
                auto_approve_clean=bool(auto_approve_clean),
                broll_shared_cache_dir=broll_shared_cache_dir,
                prepared_media_cache_dir=prepared_media_cache_dir,
                no_broll_source=bool(no_broll_source),
                offline=bool(offline),
                synthetic_only=bool(synthetic_only),
                allow_synthetic_broll=allow_synthetic_broll,
                style_entry=entry,
                vf_cut_job_path=source_job,
                shared_broll_catalog_path=shared_broll_catalog_path,
                shared_broll_context=shared_broll_context,
                resume=bool(resume),
            )
            if summary.get("ok") is not True:
                raise ShowcaseError(
                    str(summary.get("error_code") or "style_project_failed"),
                    str(summary.get("message") or f"{key} pipeline failed"),
                    stage=str(summary.get("stage") or key),
                )
            kdenlive_raw = str(summary.get("kdenlive_path") or "").strip()
            if not kdenlive_raw or not Path(kdenlive_raw).is_file():
                raise ShowcaseError(
                    "style_kdenlive_missing",
                    kdenlive_raw or key,
                    stage=key,
                )
            return (
                key,
                {
                    **summary,
                    "ok": True,
                    "key": key,
                    "published_name": str(entry["published_name"]),
                    "recipe_slug": recipe_slug,
                    "caption_preset": str(
                        summary.get("caption_preset")
                        or entry.get("caption_preset")
                        or ""
                    ),
                    "pip_mode": str(
                        summary.get("pip_mode")
                        or entry.get("pip_mode")
                        or "auto"
                    ),
                    "kdenlive_path": kdenlive_raw,
                    "job_state_path": str(
                        summary.get("job_state_path") or ""
                    ),
                },
                "",
                None,
            )
        except Exception as exc:  # noqa: BLE001 - per-style isolation
            structured = _structured_exception(exc, stage=key)
            return (
                key,
                {
                    "ok": False,
                    "key": key,
                    "published_name": str(entry["published_name"]),
                    "recipe_slug": str(entry["recipe_slug"]),
                    "caption_preset": str(entry["caption_preset"]),
                    "pip_mode": str(entry["pip_mode"]),
                    "error_code": structured["error_code"],
                    "message": structured["message"],
                    "kdenlive_path": "",
                    "job_state_path": "",
                },
                _structured_error_text(f"style:{key}", structured),
                dict(structured),
            )

    with _ffmpeg_workers_scope(2):
        style_results = run_parallel_ordered(
            list(_STYLE_LONG_PROJECTS),
            _run_style_entry,
            limit=2,
        )
    for key, project_entry, error_text, detail in style_results:
        projects[key] = project_entry
        if error_text:
            errors.append(error_text)
        if detail is not None:
            details.append(detail)
    return projects, errors, details


def _create_shorts(
    *,
    workspace: Path,
    showcase_out: Path,
    shorts_media: dict[str, Any],
    vf_cut_job_path: Path,
    vf_cut_duration: float,
    b_roll_source: Path,
    vf_cut_kdenlive_path: str = "",
    vault_data_dir: Path | str | None = None,
    recipe: Any = None,
    shared_cache_dir: Path | str | None = None,
    resume: bool = False,
) -> tuple[dict[str, str], list[str]]:
    from vf_core.envelope import compile_envelope_kdenlive
    from vf_core.parallel import run_parallel_ordered

    shorts_dir = showcase_out / "shorts"
    projects_dir = shorts_dir / "_projects"
    projects_dir.mkdir(parents=True, exist_ok=True)
    existing_shorts_meta: dict[str, Any] = {}
    if resume:
        loaded_meta = _resume_load_json(shorts_dir / "shorts_meta.json")
        if loaded_meta is not None:
            existing_shorts_meta = loaded_meta
    meta: dict[str, Any] = {
        "jobs": {},
        "warnings": [],
        "effects": {},
        "errors": [],
        "error_details": [],
    }
    resolved_shared_cache = (
        str(shared_cache_dir).strip()
        if shared_cache_dir is not None and str(shared_cache_dir).strip()
        else (
            os.environ.get("VF_SHARED_CACHE_DIR", "").strip()
            or os.environ.get("VF_STUDIO_CACHE_DIR", "").strip()
        )
    )

    def _append_shared_cache_arg(command: list[str]) -> None:
        if resolved_shared_cache:
            command.extend(
                [
                    "--shared-cache-dir",
                    str(Path(resolved_shared_cache).expanduser().resolve()),
                ]
            )

    def _payload_warnings(payload: Mapping[str, Any]) -> list[str]:
        raw = payload.get("warnings")
        if not isinstance(raw, list):
            return []
        return [str(item) for item in raw if isinstance(item, (str, int, float))]

    bottom_paths = _showcase_bottom_media_paths(
        vf_cut_job_path,
        shorts_media,
        b_roll_source,
    )
    scene_map_candidates = [
        _engine_output_dir(showcase_out, "vf_cut")
        / "_dados"
        / "state"
        / "scene_map.json",
        Path(vf_cut_job_path).expanduser().resolve().parent
        / "scene_map.json",
    ]
    parent_scene_map_path = next(
        (
            candidate.resolve()
            for candidate in scene_map_candidates
            if candidate.is_file()
        ),
        None,
    )
    short_03_has_screen = (
        _scene_map_screen_recording_ratio(
            parent_scene_map_path,
            float(vf_cut_duration or 0.0),
        )
        > 0.10
    )
    short_03_layout = (
        "screen_speaker_split"
        if short_03_has_screen
        else "broll_with_face_pip"
    )

    def _append_scene_map_arg(command: list[str]) -> None:
        if parent_scene_map_path is not None:
            command.extend(
                ["--scene-map-path", str(parent_scene_map_path)]
            )

    short_source_duration, short_source_sentences = (
        _load_short_source_sentences(vf_cut_job_path, vf_cut_duration)
    )
    selected_short_windows: list[tuple[float, float]] = []
    short_windows: dict[int, tuple[float, float] | None] = {}
    for window_index in (0, 1, 2, 3):
        window = _pick_showcase_short_window(
            short_source_duration,
            short_source_sentences,
            index=window_index,
            total=4,
            exclude_windows=selected_short_windows,
        )
        short_windows[window_index] = window
        if window is not None:
            selected_short_windows.append(window)

    short_vertical_path = str(
        shorts_media.get("short_vertical") or b_roll_source
    )
    short_transcript_raw = str(shorts_media.get("short_transcript") or "")

    def _empty_result(key: str) -> dict[str, Any]:
        return {
            "key": key,
            "warnings": [],
            "errors": [],
            "job": "",
            "effect": None,
            "output": "",
        }

    def _create_derived_task() -> dict[str, Any]:
        key = "derived"
        result = _empty_result(key)
        derived_command = [
            "create",
            "--output-dir",
            str(projects_dir),
            "--job-state",
            str(vf_cut_job_path),
            "--source-mode",
            "from_long_job",
            "--layout",
            "broll_with_face_pip",
            "--short-name",
            "short_derived_9x16",
            "--no-track-face",
        ]
        _append_scene_map_arg(derived_command)
        _append_shared_cache_arg(derived_command)
        if len(bottom_paths) >= 2:
            derived_command.extend(
                ["--bottom-media-paths", ",".join(bottom_paths)]
            )
        else:
            derived_command.extend(
                ["--bottom-media", str(b_roll_source)]
            )
        derived_window = short_windows.get(0)
        if derived_window is not None:
            derived_command.extend(
                [
                    "--start",
                    f"{derived_window[0]:.3f}",
                    "--end",
                    f"{derived_window[1]:.3f}",
                ]
            )
        _ensure_isolated_short_output(
            showcase_out=showcase_out,
            output_root=projects_dir,
            short_name="short_derived_9x16",
            vf_cut_job_path=vf_cut_job_path,
        )
        derived = _invoke_worker_json(
            workspace,
            "vf-shorts",
            "vf-shorts",
            derived_command,
            timeout=300.0,
            vault_data_dir=vault_data_dir,
        )
        result["warnings"].extend(_payload_warnings(derived))
        if derived.get("ok") is not True:
            result["errors"].append(
                "short_derived_failed:"
                + str(
                    derived.get("error_code")
                    or derived.get("error")
                    or "unknown"
                )
            )
            return result
        nested_job = Path(str(derived.get("job_state_path") or ""))
        target = shorts_dir / "short_derived_9x16.kdenlive"
        if not nested_job.is_file():
            result["errors"].append("short_derived_job_state_missing")
            return result
        result["job"] = str(nested_job.resolve())
        derived_info, derived_errors, derived_warnings = (
            _enrich_showcase_short(
                workspace=workspace,
                short_name="short_derived_9x16",
                job_state_path=nested_job,
                payload=derived,
                shorts_media=shorts_media,
                vault_data_dir=vault_data_dir,
                recipe=recipe,
                fallback_duration=min(
                    60.0,
                    max(0.2, float(vf_cut_duration or 9.0)),
                ),
                fallback_source_video=str(b_roll_source),
                sfx_rotation_index=0,
                shared_cache_dir=shared_cache_dir,
            )
        )
        derived_info.update(_short_tracking_fields(derived))
        result["warnings"].extend(derived_warnings)
        result["errors"].extend(derived_errors)
        result["effect"] = derived_info
        try:
            compile_envelope_kdenlive(nested_job, target)
            result["output"] = str(target.resolve())
        except Exception as exc:  # noqa: BLE001 - fail-closed report
            result["errors"].append(
                f"short_derived_compile_failed:{type(exc).__name__}"
            )
        return result

    def _create_standalone_task() -> dict[str, Any]:
        key = "standalone"
        result = _empty_result(key)
        standalone_command = [
            "create",
            "--output-dir",
            str(projects_dir),
            "--video",
            short_vertical_path,
        ]
        if short_transcript_raw.strip():
            standalone_command.extend(
                ["--transcript", short_transcript_raw]
            )
        standalone_command.extend(
            [
                "--source-mode",
                "standalone_vertical",
                "--layout",
                "full_face",
                "--short-name",
                "short_standalone_9x16",
                "--no-track-face",
            ]
        )
        _append_shared_cache_arg(standalone_command)
        _ensure_isolated_short_output(
            showcase_out=showcase_out,
            output_root=projects_dir,
            short_name="short_standalone_9x16",
            vf_cut_job_path=vf_cut_job_path,
        )
        standalone = _invoke_worker_json(
            workspace,
            "vf-shorts",
            "vf-shorts",
            standalone_command,
            timeout=300.0,
            vault_data_dir=vault_data_dir,
        )
        result["warnings"].extend(_payload_warnings(standalone))
        if standalone.get("ok") is not True:
            result["errors"].append(
                "short_standalone_failed:"
                + str(
                    standalone.get("error_code")
                    or standalone.get("error")
                    or "unknown"
                )
            )
            return result
        nested_job = Path(str(standalone.get("job_state_path") or ""))
        target = shorts_dir / "short_standalone_9x16.kdenlive"
        if not nested_job.is_file():
            result["errors"].append("short_standalone_job_state_missing")
            return result
        result["job"] = str(nested_job.resolve())
        standalone_fallback_duration = 8.0
        if short_transcript_raw.strip():
            transcript_candidate = Path(short_transcript_raw).expanduser()
            if not transcript_candidate.is_absolute():
                transcript_candidate = Path.cwd() / transcript_candidate
            if transcript_candidate.is_file():
                try:
                    transcript_payload = _read_json(transcript_candidate)
                except (OSError, ValueError):
                    transcript_payload = {}
                raw_duration = transcript_payload.get("edited_duration_sec")
                if isinstance(raw_duration, (int, float)) and not isinstance(
                    raw_duration, bool
                ):
                    if float(raw_duration) > 0:
                        standalone_fallback_duration = float(raw_duration)
        standalone_info, standalone_errors, standalone_warnings = (
            _enrich_showcase_short(
                workspace=workspace,
                short_name="short_standalone_9x16",
                job_state_path=nested_job,
                payload=standalone,
                shorts_media=shorts_media,
                vault_data_dir=vault_data_dir,
                recipe=recipe,
                fallback_duration=standalone_fallback_duration,
                fallback_source_video=short_vertical_path,
                sfx_rotation_index=1,
                shared_cache_dir=shared_cache_dir,
            )
        )
        standalone_info.update(_short_tracking_fields(standalone))
        result["warnings"].extend(standalone_warnings)
        result["errors"].extend(standalone_errors)
        result["effect"] = standalone_info
        try:
            compile_envelope_kdenlive(nested_job, target)
            result["output"] = str(target.resolve())
        except Exception as exc:  # noqa: BLE001 - fail-closed report
            result["errors"].append(
                f"short_standalone_compile_failed:{type(exc).__name__}"
            )
        return result

    def _create_legacy_task(
        spec_item: tuple[str, str, int, int],
    ) -> dict[str, Any]:
        short_name, legacy_layout, legacy_index, window_index = spec_item
        result = _empty_result(short_name)
        legacy_command = [
            "create",
            "--output-dir",
            str(projects_dir),
            "--job-state",
            str(vf_cut_job_path),
            "--source-mode",
            "from_long_job",
            "--layout",
            legacy_layout,
            "--short-name",
            short_name,
            "--no-track-face",
        ]
        _append_scene_map_arg(legacy_command)
        _append_shared_cache_arg(legacy_command)
        if legacy_layout == "split_screen" and len(bottom_paths) >= 6:
            legacy_command.extend(
                ["--bottom-media-paths", ",".join(bottom_paths)]
            )
        elif legacy_layout == "broll_with_face_pip":
            if len(bottom_paths) >= 2:
                legacy_command.extend(
                    ["--bottom-media-paths", ",".join(bottom_paths)]
                )
            elif bottom_paths:
                legacy_command.extend(
                    ["--bottom-media", str(bottom_paths[0])]
                )
            else:
                legacy_command.extend(
                    ["--bottom-media", str(b_roll_source)]
                )
        legacy_window = short_windows.get(window_index)
        if legacy_window is not None:
            legacy_command.extend(
                [
                    "--start",
                    f"{legacy_window[0]:.3f}",
                    "--end",
                    f"{legacy_window[1]:.3f}",
                ]
            )
        _ensure_isolated_short_output(
            showcase_out=showcase_out,
            output_root=projects_dir,
            short_name=short_name,
            vf_cut_job_path=vf_cut_job_path,
        )
        legacy_payload = _invoke_worker_json(
            workspace,
            "vf-shorts",
            "vf-shorts",
            legacy_command,
            timeout=300.0,
            vault_data_dir=vault_data_dir,
        )
        result["warnings"].extend(_payload_warnings(legacy_payload))
        if legacy_payload.get("ok") is not True:
            result["errors"].append(
                f"{short_name}_failed:"
                + str(
                    legacy_payload.get("error_code")
                    or legacy_payload.get("error")
                    or "unknown"
                )
            )
            return result
        nested_job = Path(str(legacy_payload.get("job_state_path") or ""))
        target = showcase_out / short_name / f"{short_name}.kdenlive"
        if not nested_job.is_file():
            result["errors"].append(f"{short_name}_job_state_missing")
            return result
        result["job"] = str(nested_job.resolve())
        legacy_info, legacy_errors, legacy_warnings = (
            _enrich_showcase_short(
                workspace=workspace,
                short_name=short_name,
                job_state_path=nested_job,
                payload=legacy_payload,
                shorts_media=shorts_media,
                vault_data_dir=vault_data_dir,
                recipe=recipe,
                fallback_duration=min(
                    60.0,
                    max(0.2, float(vf_cut_duration or 9.0)),
                ),
                fallback_source_video=str(b_roll_source),
                sfx_rotation_index=legacy_index,
                shared_cache_dir=shared_cache_dir,
            )
        )
        legacy_info.update(_short_tracking_fields(legacy_payload))
        result["warnings"].extend(legacy_warnings)
        result["errors"].extend(legacy_errors)
        result["effect"] = legacy_info
        try:
            compile_envelope_kdenlive(nested_job, target)
            result["output"] = str(target.resolve())
        except Exception as exc:  # noqa: BLE001 - fail-closed report
            result["errors"].append(
                f"{short_name}_compile_failed:{type(exc).__name__}"
            )
        return result

    # Legacy superset: three distinct 9:16 Shorts (full_face,
    # split_screen with auto Vault/broll bottom media, and short_03 using
    # screen_speaker_split only with real screen-recorded scene segments).
    legacy_specs: tuple[tuple[str, str, int, int], ...] = (
        ("short_01", "full_face", 2, 1),
        ("short_02", "split_screen", 3, 2),
        ("short_03", short_03_layout, 4, 3),
    )
    tasks: list[tuple[str, Any]] = [
        ("derived", _create_derived_task),
        ("standalone", _create_standalone_task),
        *(
            (item[0], lambda item=item: _create_legacy_task(item))
            for item in legacy_specs
        ),
    ]

    def _run_shorts_task(
        item: tuple[str, Any],
    ) -> dict[str, Any]:
        key, task = item
        try:
            if resume:
                resumed = _resume_short_result(
                    showcase_out=showcase_out,
                    key=key,
                    shorts_meta=existing_shorts_meta,
                    recipe=recipe,
                )
                if resumed is not None:
                    return resumed
            return task()
        except Exception as exc:  # noqa: BLE001 - isolate one Short
            structured = _structured_exception(exc, stage="shorts")
            result = _empty_result(key)
            result["errors"].append(
                _structured_error_text(key, structured)
            )
            result["error_details"] = [dict(structured)]
            return result

    with _ffmpeg_workers_scope(2):
        results = run_parallel_ordered(
            tasks,
            _run_shorts_task,
            limit=2,
        )
    outputs: dict[str, str] = {}
    errors: list[str] = []
    for result in results:
        key = str(result["key"])
        meta["warnings"].extend(result.get("warnings") or [])
        errors.extend(result.get("errors") or [])
        for detail in result.get("error_details") or []:
            if isinstance(detail, Mapping):
                meta["error_details"].append(dict(detail))
        if result.get("job"):
            meta["jobs"][key] = str(result["job"])
        effect = result.get("effect")
        if isinstance(effect, Mapping):
            meta["effects"][key] = dict(effect)
        if result.get("output"):
            outputs[key] = str(result["output"])
    meta["errors"] = list(errors)
    meta["error_details"] = [
        dict(entry)
        for effect in (meta.get("effects") or {}).values()
        if isinstance(effect, Mapping)
        for entry in (effect.get("error_details") or [])
        if isinstance(entry, Mapping)
    ]
    _write_json_atomic(shorts_dir / "shorts_meta.json", meta)
    return outputs, errors


_PUBLISHED_KENLIVE_NAMES: tuple[tuple[str, str], ...] = (
    ("01_longo_vf_cut_completo_16x9", "vf_cut"),
    ("02_longo_vf_decup_completo_16x9", "vf_decup"),
    ("03_short_derivado_longo_9x16", "derived"),
    ("04_short_standalone_9x16", "standalone"),
)
_LEGACY_PUBLISHED_KENLIVE_NAMES: tuple[tuple[str, str], ...] = (
    ("05_short_01_full_face_9x16", "short_01"),
    ("06_short_02_split_screen_9x16", "short_02"),
    ("07_short_03_screen_speaker_split_9x16", "short_03"),
)
_TRANSIENT_OUTPUT_DIRS: tuple[str, ...] = (
    "vf_cut",
    "vf_decup",
    "inputs",
    "shorts",
    "kdenlive",
    "long_dark_full_broll",
    "long_broll_narrator_overlay",
    "long_dynamic_ready_16x9",
)
_TRANSIENT_OUTPUT_FILES: tuple[str, ...] = (
    "decup_comparison.html",
    "decup_comparison.json",
    "dashboard.html",
    "showcase_report.json",
    "timings.json",
    "golden_reference.json",
    "showcase_edit_plan_seed.json",
    "vf_cut_edit_plan.json",
    "vf_decup_edit_plan.json",
)


_SHOWCASE_LOCK_ATTEMPTS = 3
_SHOWCASE_LOCK_RETRY_DELAY_SEC = 0.05
_SHOWCASE_MIN_FREE_GB_REAL = 60.0
_SHOWCASE_MIN_FREE_GB_SYNTHETIC = 2.0
_SHOWCASE_PRESERVED_NAMES = frozenset({"_cache", "_decup_cache"})


def _validate_min_free_gb(value: Any) -> float:
    if isinstance(value, bool):
        raise ValueError("min_free_gb deve ser um numero finito >= 0")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("min_free_gb deve ser um numero finito >= 0") from exc
    if not math.isfinite(parsed) or parsed < 0.0:
        raise ValueError("min_free_gb deve ser um numero finito >= 0")
    return parsed


def _parse_min_free_gb_arg(raw: str) -> float:
    try:
        return _validate_min_free_gb(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _disk_free_gb(path: Path) -> float:
    usage = shutil.disk_usage(path)
    raw_free = getattr(usage, "free", None)
    if raw_free is None:
        raw_free = usage[2]
    return float(raw_free) / (1024.0**3)


def _ensure_min_free_space(path: Path, min_free_gb: float) -> float:
    required = _validate_min_free_gb(min_free_gb)
    try:
        free_gb = _disk_free_gb(path)
    except OSError as exc:
        raise ShowcaseError(
            "insufficient_disk_space",
            f"disk_usage failed for {path}: {type(exc).__name__}: {exc}",
            stage="preflight",
            details={"free_gb": 0.0, "required_gb": required, "path": str(path)},
        ) from exc
    if free_gb + 1e-9 < required:
        raise ShowcaseError(
            "insufficient_disk_space",
            (
                f"free_gb={free_gb:.3f} < required_gb={required:.3f} "
                f"em {path}"
            ),
            stage="preflight",
            details={
                "free_gb": round(free_gb, 3),
                "required_gb": required,
                "path": str(path),
            },
        )
    return round(free_gb, 3)


def _check_showcase_dir_lock(showcase_out: Path) -> None:
    """Probe showcase_out writability with short retries (Windows locks)."""
    out = Path(showcase_out).expanduser().resolve()
    last_error: OSError | None = None
    for attempt in range(1, _SHOWCASE_LOCK_ATTEMPTS + 1):
        probe = out / f".vf_showcase_lock_probe_{os.getpid()}_{uuid.uuid4().hex}"
        renamed = out / f".vf_showcase_lock_renamed_{os.getpid()}_{uuid.uuid4().hex}"
        try:
            out.mkdir(parents=True, exist_ok=True)
            with probe.open("w", encoding="utf-8") as handle:
                handle.write("probe")
            os.replace(probe, renamed)
            renamed.unlink(missing_ok=True)
            existing = out / "showcase_report.json"
            if existing.is_file():
                with existing.open("r+b"):
                    pass
            return
        except OSError as exc:
            last_error = exc
            is_lock_error = isinstance(exc, PermissionError) or int(
                getattr(exc, "winerror", 0) or 0
            ) in {32, 33}
            for temp in (probe, renamed):
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass
            if not is_lock_error:
                raise
            if attempt < _SHOWCASE_LOCK_ATTEMPTS:
                time.sleep(_SHOWCASE_LOCK_RETRY_DELAY_SEC)
    raise ShowcaseError(
        "showcase_dir_locked",
        (
            f"showcase_out bloqueado por outro processo: {out} "
            f"({type(last_error).__name__}: {last_error})"
        ),
        stage="preflight",
        details={
            "path": str(out),
            "attempts": _SHOWCASE_LOCK_ATTEMPTS,
            "reason": str(last_error or ""),
        },
    )


def _is_valid_showcase_subproject(path: Path) -> bool:
    candidates = [path / "run_summary.json"]
    try:
        candidates.extend(sorted(path.glob("*/run_summary.json")))
        candidates.extend(sorted(path.glob("_projects/*/run_summary.json")))
    except OSError:
        pass
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            payload = json.loads(candidate.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if payload.get("ok") is True:
            return True
    return False


@contextmanager
def _ffmpeg_workers_scope(limit: int = 2):
    """Bound per-worker FFmpeg concurrency during styles and Shorts."""
    previous = os.environ.get("VF_MAX_FFMPEG_WORKERS")
    os.environ["VF_MAX_FFMPEG_WORKERS"] = str(max(1, int(limit)))
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("VF_MAX_FFMPEG_WORKERS", None)
        else:
            os.environ["VF_MAX_FFMPEG_WORKERS"] = previous


def _resume_nonempty_file(
    raw: object,
    *,
    base: Path | None = None,
) -> Path | None:
    if raw is None:
        return None
    if isinstance(raw, Path):
        candidate = raw.expanduser()
    else:
        text = str(raw).strip()
        if not text:
            return None
        candidate = Path(text).expanduser()
    if not candidate.is_absolute() and base is not None:
        candidate = base / candidate
    try:
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate.resolve()
    except OSError:
        return None
    return None


def _resume_resolve_job_reference(
    raw: object,
    *,
    job_path: Path,
    project_dir: Path | None = None,
) -> Path | None:
    text = str(raw or "").strip()
    if not text:
        return None
    bases: list[Path] = [job_path.parent]
    if project_dir is not None:
        bases.extend(
            [
                project_dir,
                project_dir / "_dados",
                project_dir / "_dados" / "state",
            ]
        )
    bases.extend([Path.cwd(), job_path.parent.parent])
    candidate = Path(text).expanduser()
    if candidate.is_absolute():
        return _resume_nonempty_file(candidate)
    for base in bases:
        resolved = _resume_nonempty_file(candidate, base=base)
        if resolved is not None:
            return resolved
    return None


def _resume_load_json(path: Path) -> dict[str, Any] | None:
    if _resume_nonempty_file(path) is None:
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return dict(payload) if isinstance(payload, Mapping) else None


def _resume_find_job_state(
    project_dir: Path,
    *,
    preferred_names: Sequence[str] = (),
) -> tuple[Path, dict[str, Any]] | None:
    state_dir = project_dir / "_dados" / "state"
    candidates: list[Path] = []
    for name in preferred_names:
        candidates.append(state_dir / name)
    if state_dir.is_dir():
        candidates.extend(
            sorted(state_dir.glob("*job_state.json"))
        )
        candidates.append(state_dir / "job_state.json")
    candidates.append(project_dir / "job_state.json")
    seen: set[Path] = set()
    for candidate in candidates:
        resolved = _resume_nonempty_file(candidate)
        if resolved is None or resolved in seen:
            continue
        seen.add(resolved)
        payload = _resume_load_json(resolved)
        if payload is not None:
            return resolved, payload
    return None


def _resume_job_references_valid(
    job_path: Path,
    job_payload: Mapping[str, Any],
) -> bool:
    project_raw = str(job_payload.get("project_dir") or "").strip()
    project_dir = (
        Path(project_raw).expanduser()
        if project_raw
        else job_path.parent
    )
    if not project_dir.is_absolute():
        project_dir = job_path.parent / project_dir
    for field in (
        "base_timeline_path",
        "edited_transcript_path",
        "audio_envelope_path",
        "cut_aligned_words_path",
        "kdenlive_path",
    ):
        raw = str(job_payload.get(field) or "").strip()
        if raw and _resume_resolve_job_reference(
            raw,
            job_path=job_path,
            project_dir=project_dir,
        ) is None:
            return False
    manifests = job_payload.get("manifests")
    if isinstance(manifests, Mapping):
        for raw in manifests.values():
            if not str(raw or "").strip():
                continue
            manifest_path = _resume_resolve_job_reference(
                raw,
                job_path=job_path,
                project_dir=project_dir,
            )
            if manifest_path is None:
                return False
            manifest_payload = _resume_load_json(manifest_path)
            if manifest_payload is None:
                return False
            raw_assets = manifest_payload.get("assets")
            if not isinstance(raw_assets, list):
                continue
            for asset in raw_assets:
                if not isinstance(asset, Mapping):
                    continue
                if asset.get("approved") is False:
                    continue
                asset_raw = str(asset.get("path") or "").strip()
                if not asset_raw:
                    continue
                if _resume_resolve_job_reference(
                    asset_raw,
                    job_path=job_path,
                    project_dir=project_dir,
                ) is None:
                    return False
    return True


def _resume_load_run_summary(
    project_dir: Path,
    *,
    require_kdenlive: bool = True,
) -> tuple[dict[str, Any], Path | None] | None:
    summary_path = project_dir / "run_summary.json"
    payload = _resume_load_json(summary_path)
    if payload is None or payload.get("ok") is not True:
        return None
    if payload.get("validation_ok") is False:
        return None
    artifacts = (
        payload.get("artifacts")
        if isinstance(payload.get("artifacts"), Mapping)
        else {}
    )
    combined = dict(artifacts)
    for key in ("kdenlive_path", "manifest_path", "job_state_path"):
        if key in payload and key not in combined:
            combined[key] = payload.get(key)
    kdenlive = _resume_nonempty_file(
        combined.get("kdenlive_path"),
        base=project_dir,
    )
    if require_kdenlive and kdenlive is None:
        return None
    if (
        combined.get("kdenlive_path") not in (None, "")
        and kdenlive is None
    ):
        return None
    for key in ("manifest_path", "job_state_path"):
        if key not in combined:
            continue
        if _resume_nonempty_file(
            combined.get(key),
            base=project_dir,
        ) is None:
            return None
    return payload, kdenlive


def _resume_plan_payload_for_job(job_path: Path) -> tuple[Path | None, dict[str, Any]]:
    # Prefer the real EditPlan persisted by the runner (brolls/mographs/
    # camera_fx); the decup cut_plan.json has different semantics.
    for candidate in (
        job_path.parent / "edit_plan.json",
        job_path.parent.parent.parent / "state" / "edit_plan.json",
    ):
        if _resume_nonempty_file(candidate) is not None:
            resolved = candidate.resolve()
            return resolved, _read_json_object_safe(resolved)
    plan_path = _plan_path_for_job_state(job_path)
    if plan_path is None:
        return None, {}
    return plan_path, _read_json_object_safe(plan_path)


def _resume_transcript_info(
    job_path: Path,
    job_payload: Mapping[str, Any],
) -> tuple[float, int, int, Path | None]:
    project_raw = str(job_payload.get("project_dir") or "").strip()
    project_dir = (
        Path(project_raw).expanduser()
        if project_raw
        else job_path.parent
    )
    if not project_dir.is_absolute():
        project_dir = job_path.parent / project_dir
    transcript_path = _resume_resolve_job_reference(
        job_payload.get("edited_transcript_path"),
        job_path=job_path,
        project_dir=project_dir,
    )
    duration = 0.0
    clip_count = 0
    words_kept = 0
    if transcript_path is not None:
        payload = _resume_load_json(transcript_path) or {}
        raw_duration = payload.get("edited_duration_sec")
        if (
            isinstance(raw_duration, (int, float))
            and not isinstance(raw_duration, bool)
            and float(raw_duration) > 0
        ):
            duration = float(raw_duration)
        raw_sentences = payload.get("sentences")
        if isinstance(raw_sentences, list):
            clip_count = len(raw_sentences)
            for sentence in raw_sentences:
                if isinstance(sentence, Mapping):
                    raw_words = sentence.get("words")
                    if isinstance(raw_words, list):
                        words_kept += len(raw_words)
    if duration <= 0.0:
        base_path = _resume_resolve_job_reference(
            job_payload.get("base_timeline_path"),
            job_path=job_path,
            project_dir=project_dir,
        )
        if base_path is not None:
            base_payload = _resume_load_json(base_path) or {}
            raw_duration = base_payload.get("edited_duration_sec")
            if (
                isinstance(raw_duration, (int, float))
                and not isinstance(raw_duration, bool)
                and float(raw_duration) > 0
            ):
                duration = float(raw_duration)
    return duration, clip_count, words_kept, transcript_path


def _resume_validation_payload(
    project_dir: Path,
    fallback_ok: bool = True,
) -> dict[str, Any]:
    report_path = (
        project_dir / "_dados" / "relatorios" / "final_validation_report.json"
    )
    payload = _resume_load_json(report_path)
    if payload is not None and "ok" in payload:
        return payload
    return {"ok": bool(fallback_ok), "errors": [], "warnings": []}


def _resume_summary_warnings(payload: Mapping[str, Any]) -> list[str]:
    raw = payload.get("warnings")
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if str(item or "").strip()]


def _resume_engine_summary(
    *,
    showcase_out: Path,
    engine: str,
    stem: str,
) -> dict[str, Any] | None:
    engine_out = _engine_output_dir(showcase_out, engine)
    loaded_summary = _resume_load_run_summary(engine_out)
    if loaded_summary is None:
        return None
    summary_payload, kdenlive_path = loaded_summary
    loaded_job = _resume_find_job_state(
        engine_out,
        preferred_names=(
            f"{stem}_{engine}_job_state.json",
            f"{stem}_job_state.json",
            "job_state.json",
        ),
    )
    if loaded_job is None:
        return None
    job_path, job_payload = loaded_job
    if not _resume_job_references_valid(job_path, job_payload):
        return None
    if kdenlive_path is None:
        kdenlive_path = _resume_resolve_job_reference(
            job_payload.get("kdenlive_path"),
            job_path=job_path,
            project_dir=engine_out,
        )
    if kdenlive_path is None or not _comparison_kdenlive_ok(kdenlive_path):
        return None
    edit_plan_path, plan_payload = _resume_plan_payload_for_job(job_path)
    cut_plan_candidate = _plan_path_for_job_state(job_path)
    showcase_plan = showcase_out / f"{engine}_edit_plan.json"
    plan_path = (
        showcase_plan.resolve()
        if _resume_nonempty_file(showcase_plan) is not None
        else edit_plan_path
    )
    duration, clip_count, words_kept, transcript_path = (
        _resume_transcript_info(job_path, job_payload)
    )
    if duration <= 0.0:
        raw_duration = plan_payload.get("edited_duration_sec")
        if not isinstance(raw_duration, (int, float)) or isinstance(
            raw_duration, bool
        ):
            raw_duration = job_payload.get("duration_sec")
        if isinstance(raw_duration, (int, float)) and not isinstance(
            raw_duration, bool
        ):
            duration = max(0.0, float(raw_duration))
    if duration <= 0.0:
        return None
    raw_verify = plan_payload.get("verify_passed")
    if not isinstance(raw_verify, bool):
        verify_summary = plan_payload.get("verify_summary")
        raw_verify = (
            verify_summary.get("verify_passed")
            if isinstance(verify_summary, Mapping)
            else None
        )
    verify_passed = raw_verify if isinstance(raw_verify, bool) else True
    validation = _resume_validation_payload(engine_out)
    if validation.get("ok") is not True:
        return None
    project_raw = str(job_payload.get("project_dir") or "").strip()
    job_project_dir = (
        Path(project_raw).expanduser()
        if project_raw
        else engine_out
    )
    if not job_project_dir.is_absolute():
        job_project_dir = job_path.parent / job_project_dir
    base_timeline_path = _resume_resolve_job_reference(
        job_payload.get("base_timeline_path"),
        job_path=job_path,
        project_dir=job_project_dir,
    )
    edited_transcript_path = transcript_path or _resume_resolve_job_reference(
        job_payload.get("edited_transcript_path"),
        job_path=job_path,
        project_dir=job_project_dir,
    )
    warnings = _resume_summary_warnings(summary_payload)
    elapsed = 0.0
    timings = summary_payload.get("timings_sec")
    if isinstance(timings, Mapping):
        try:
            elapsed = round(float(timings.get("total") or 0.0), 3)
        except (TypeError, ValueError):
            elapsed = 0.0
    return {
        "ok": True,
        "engine": engine,
        "status": "completed",
        "resumed": True,
        "resume_source": "run_summary",
        "execution_mode": "cache",
        "decup_execution_mode": "cache",
        "decup_origin": "cache",
        "cache_hit": True,
        "decup_cache_hit": True,
        "pre_revised_job_state": "",
        "output_dir": str(engine_out.resolve()),
        "job_state_path": str(job_path.resolve()),
        "base_timeline_path": (
            str(base_timeline_path.resolve())
            if base_timeline_path is not None
            else str(job_payload.get("base_timeline_path") or "")
        ),
        "edited_transcript_path": (
            str(edited_transcript_path.resolve())
            if edited_transcript_path is not None
            else str(job_payload.get("edited_transcript_path") or "")
        ),
        "aligned_words_path": str(
            job_payload.get("cut_aligned_words_path") or ""
        ),
        "audio_envelope_path": str(
            job_payload.get("audio_envelope_path") or ""
        ),
        "kdenlive_path": str(kdenlive_path.resolve()),
        "edited_duration_sec": round(duration, 6),
        "clip_count": clip_count,
        "words_kept": words_kept,
        "elapsed_sec": elapsed,
        "kdenlive_valid": True,
        "verify_passed": bool(verify_passed),
        "verify_converged": bool(verify_passed),
        "decup_best_effort_export": False,
        "decup_best_effort_warning": "",
        "warnings": warnings,
        "decup_convergence_warnings": [],
        "cut_plan_path": str(cut_plan_candidate or ""),
        "metrics": {
            "edited_duration_sec": round(duration, 6),
            "segment_count": clip_count,
            "kept_word_count": words_kept,
            "kdenlive_valid": 1,
            "elapsed_sec": elapsed,
        },
        "validation": validation,
        "planner_mode_used": str(summary_payload.get("mode") or "explicit_plan"),
        "broll_sources_used": {"api": 0, "vault": 0},
        "api_brolls": {},
        "plan_path": str(plan_path.resolve()) if plan_path else "",
        "review_patch": {},
        "review_patch_path": "",
        "review_patch_sha256": "",
        "revision_action": "",
        "decup_report": {
            "ok": True,
            "engine": engine,
            "status": "completed",
            "job_state_path": str(job_path.resolve()),
            "execution_mode": "cache",
            "resumed": True,
        },
        "pipeline_report": {
            "ok": True,
            "resumed": True,
            "stages_skipped": [],
            "stages_reused_from_previous_run": [
                "decup",
                "plan",
                "broll",
                "mograph",
                "audio",
                "captions",
                "finalize",
            ],
            "warnings": warnings,
            "artifacts": {},
        },
        "stages_reused_from_previous_run": [
            "decup",
            "plan",
            "broll",
            "mograph",
            "audio",
            "captions",
            "finalize",
        ],
    }


def _resume_style_payload(
    *,
    workspace: Path,
    showcase_out: Path,
    entry: Mapping[str, str],
    stem: str,
) -> dict[str, Any] | None:
    from vf_core.recipe_spec import load_recipe_spec

    key = str(entry["key"])
    out_dir = showcase_out / key
    loaded_summary = _resume_load_run_summary(out_dir)
    if loaded_summary is None:
        return None
    summary_payload, kdenlive_path = loaded_summary
    loaded_job = _resume_find_job_state(
        out_dir,
        preferred_names=(
            f"{stem}_vf_cut_job_state.json",
            f"{stem}_{key}_job_state.json",
            f"{stem}_job_state.json",
        ),
    )
    if loaded_job is None:
        return None
    job_path, job_payload = loaded_job
    if not _resume_job_references_valid(job_path, job_payload):
        return None
    if kdenlive_path is None:
        kdenlive_path = _resume_resolve_job_reference(
            job_payload.get("kdenlive_path"),
            job_path=job_path,
            project_dir=out_dir,
        )
    if kdenlive_path is None or not _comparison_kdenlive_ok(kdenlive_path):
        return None
    duration, _clip_count, _words, _transcript = _resume_transcript_info(
        job_path,
        job_payload,
    )
    plan_candidate = showcase_out / f"{key}_edit_plan.json"
    plan_payload: dict[str, Any] = {}
    if _resume_nonempty_file(plan_candidate) is not None:
        plan_payload = _read_json_object_safe(plan_candidate)
    if duration <= 0.0:
        raw_duration = plan_payload.get("edited_duration_sec")
        if not isinstance(raw_duration, (int, float)) or isinstance(
            raw_duration, bool
        ):
            raw_duration = job_payload.get("duration_sec")
        if isinstance(raw_duration, (int, float)) and not isinstance(
            raw_duration, bool
        ):
            duration = max(0.0, float(raw_duration))
    if duration <= 0.0:
        return None
    validation = _resume_validation_payload(out_dir)
    if validation.get("ok") is not True:
        return None
    recipe_slug = str(entry["recipe_slug"])
    recipe_path = workspace / "recipes" / f"{recipe_slug}.md"
    recipe = None
    try:
        recipe = load_recipe_spec(recipe_path)
    except Exception:  # noqa: BLE001 - payload still uses entry defaults
        recipe = None
    plan_path = plan_candidate
    if _resume_nonempty_file(plan_path) is None:
        plan_path, _plan_payload = _resume_plan_payload_for_job(job_path)
    dynamic_plan_path = showcase_out / f"{key}_dynamic_blocks.json"
    warnings = _resume_summary_warnings(summary_payload)
    return {
        "ok": True,
        "key": key,
        "published_name": str(entry["published_name"]),
        "recipe_slug": recipe_slug,
        "caption_preset": str(
            getattr(recipe, "caption_preset", "")
            or entry.get("caption_preset")
            or ""
        ),
        "pip_mode": str(
            getattr(recipe, "pip_mode", "")
            or entry.get("pip_mode")
            or "auto"
        ),
        "hide_v1": bool(getattr(recipe, "hide_v1", False)),
        "resumed": True,
        "resume_source": "run_summary",
        "output_dir": str(out_dir.resolve()),
        "job_state_path": str(job_path.resolve()),
        "kdenlive_path": str(kdenlive_path.resolve()),
        "plan_path": (
            str(plan_path.resolve()) if plan_path is not None else ""
        ),
        "dynamic_plan_path": (
            str(dynamic_plan_path.resolve())
            if _resume_nonempty_file(dynamic_plan_path) is not None
            else ""
        ),
        "dynamic_validation": {},
        "edited_duration_sec": round(duration, 6),
        "validation": validation,
        "contract_audit": {"ok": True, "resumed": True, "issues": []},
        "warnings": warnings,
        "engine": key,
        "status": "completed",
        "pipeline_report": {
            "ok": True,
            "resumed": True,
            "stages_skipped": [],
            "stages_reused_from_previous_run": [
                "plan",
                "broll",
                "mograph",
                "audio",
                "captions",
                "finalize",
            ],
            "warnings": warnings,
            "artifacts": {},
        },
        "stages_reused_from_previous_run": [
            "plan",
            "broll",
            "mograph",
            "audio",
            "captions",
            "finalize",
        ],
    }


def _short_published_kdenlive_path(
    showcase_out: Path,
    key: str,
) -> Path:
    if key == "derived":
        return showcase_out / "shorts" / "short_derived_9x16.kdenlive"
    if key == "standalone":
        return showcase_out / "shorts" / "short_standalone_9x16.kdenlive"
    return showcase_out / key / f"{key}.kdenlive"


def _resume_short_result(
    *,
    showcase_out: Path,
    key: str,
    shorts_meta: Mapping[str, Any] | None,
    recipe: Any = None,
) -> dict[str, Any] | None:
    if not isinstance(shorts_meta, Mapping):
        return None
    raw_effects = shorts_meta.get("effects")
    raw_jobs = shorts_meta.get("jobs")
    effects = raw_effects if isinstance(raw_effects, Mapping) else {}
    jobs = raw_jobs if isinstance(raw_jobs, Mapping) else {}
    effect = effects.get(key)
    if not isinstance(effect, Mapping):
        return None
    if effect.get("error_details") or effect.get("mograph_error"):
        return None
    job_raw = jobs.get(key) or effect.get("job_state_path")
    job_path = _resume_nonempty_file(job_raw, base=showcase_out)
    if job_path is None:
        return None
    job_payload = _resume_load_json(job_path)
    if job_payload is None:
        return None
    completed = job_payload.get("completed_stages")
    completed_ok = isinstance(completed, list) and any(
        str(stage) == "shorts" for stage in completed
    )
    if not completed_ok and job_payload.get("ok") is not True:
        return None
    if not _resume_job_references_valid(job_path, job_payload):
        return None
    project_raw = str(
        effect.get("project_dir") or job_payload.get("project_dir") or ""
    ).strip()
    project_dir = (
        Path(project_raw).expanduser()
        if project_raw
        else job_path.parent
    )
    if not project_dir.is_absolute():
        project_dir = showcase_out / project_dir
    if not completed_ok:
        summary_state = _resume_load_run_summary(
            project_dir,
            require_kdenlive=False,
        )
        if summary_state is None:
            return None
    candidate_output = _short_published_kdenlive_path(showcase_out, key)
    output_path = _resume_nonempty_file(candidate_output)
    if output_path is None:
        output_path = _resume_nonempty_file(
            job_payload.get("kdenlive_path"),
            base=project_dir,
        )
    if output_path is None:
        return None
    for field in (
        "mograph_manifest_path",
        "captions_manifest_path",
        "audio_manifest_path",
    ):
        raw = str(effect.get(field) or "").strip()
        if not raw:
            continue
        if _resume_resolve_job_reference(
            raw,
            job_path=job_path,
            project_dir=project_dir,
        ) is None:
            return None
    if _short_requires_mograph(key, recipe):
        raw_manifest = str(
            effect.get("mograph_manifest_path") or ""
        ).strip()
        if not raw_manifest or _resume_resolve_job_reference(
            raw_manifest,
            job_path=job_path,
            project_dir=project_dir,
        ) is None:
            return None
    return {
        "key": key,
        "warnings": [],
        "errors": [],
        "job": str(job_path.resolve()),
        "effect": {**dict(effect), "resumed": True},
        "output": str(output_path.resolve()),
    }


def _dir_has_resumable_job(path: Path) -> bool:
    if not path.is_dir():
        return False
    try:
        for pattern in ("job_state.json", "*_job_state.json"):
            if any(
                candidate.is_file()
                for candidate in path.rglob(pattern)
            ):
                return True
    except OSError:
        return False
    return False


def _path_is_vf_pool(path: Path) -> bool:
    try:
        pool = (Path.home() / ".vf-studio" / "pool").resolve()
        resolved = path.resolve()
        return resolved == pool or pool in resolved.parents or resolved in pool.parents
    except OSError:
        return False


def _clean_showcase_transients(
    out_dir: Path | str,
    *,
    resume: bool = False,
    preserve_dirs: Sequence[str] = (),
    protected_paths: Sequence[Path | str] = (),
) -> None:
    """Safe pre-run cleanup: only old outputs, never caches/pool/valid projects."""
    out = Path(out_dir).expanduser().resolve()
    if not out.is_dir() or _path_is_vf_pool(out):
        return
    preserved = {
        str(name)
        for name in preserve_dirs
        if str(name).strip()
    } | set(_SHOWCASE_PRESERVED_NAMES)
    protected: list[Path] = []
    for raw in protected_paths:
        if raw is None or not str(raw).strip():
            continue
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = (Path.cwd() / candidate).resolve()
        else:
            candidate = candidate.resolve()
        protected.append(candidate)
        try:
            relative = candidate.relative_to(out)
        except ValueError:
            continue
        if relative.parts:
            preserved.add(relative.parts[0])
    if any(
        candidate == out or candidate in out.parents
        for candidate in protected
    ):
        return
    protected_markers = (("decup_work", True),)
    for pattern, want_dir in protected_markers:
        try:
            matches = out.rglob(pattern)
            for candidate in matches:
                if want_dir != candidate.is_dir():
                    continue
                if not want_dir and not candidate.is_file():
                    continue
                try:
                    relative = candidate.relative_to(out)
                except ValueError:
                    continue
                if relative.parts:
                    preserved.add(relative.parts[0])
        except OSError:
            continue
    transient_dirs = set(_TRANSIENT_OUTPUT_DIRS)
    for child in list(out.iterdir()):
        name = child.name
        if name in preserved or name.startswith("_"):
            continue
        if _path_is_vf_pool(child):
            continue
        if child.is_dir():
            if resume and (
                name == "inputs"
                or _is_valid_showcase_subproject(child)
                or _dir_has_resumable_job(child)
            ):
                continue
            if name in transient_dirs or name.startswith("long_"):
                shutil.rmtree(child, ignore_errors=True)
            continue
        if child.is_file() and child.suffix.lower() in {".json", ".html"}:
            child.unlink(missing_ok=True)


def _preflight_showcase_environment(
    root: Path,
    *,
    min_free_gb: float,
) -> dict[str, Any]:
    """Blocking disk/ffmpeg/ffprobe/fonts preflight for showcase runs."""
    from vf_core import ffmpeg as _ffmpeg_core
    from vf_core import fonts as _fonts_core

    free_gb = _ensure_min_free_space(root, min_free_gb)
    ffmpeg_path = ""
    ffprobe_path = ""
    try:
        ffmpeg_path = str(_ffmpeg_core.find_ffmpeg() or "")
    except Exception:  # noqa: BLE001 - missing ffmpeg is a preflight failure
        ffmpeg_path = ""
    try:
        ffprobe_path = str(_ffmpeg_core.find_ffprobe() or "")
    except Exception:  # noqa: BLE001 - missing ffprobe is a preflight failure
        ffprobe_path = ""
    if not ffmpeg_path:
        raise ShowcaseError(
            "ffmpeg_not_found",
            "ffmpeg nao encontrado no PATH",
            stage="preflight",
        )
    if not ffprobe_path:
        raise ShowcaseError(
            "ffprobe_not_found",
            "ffprobe nao encontrado no PATH",
            stage="preflight",
        )
    fonts_ok = False
    try:
        discovered = _fonts_core._discover_font_files()
        fonts_ok = any(
            name.casefold() in discovered
            for name in _fonts_core._DEFAULT_FONT_NAMES
        )
    except Exception:  # noqa: BLE001 - fail-closed font discovery
        fonts_ok = False
    if not fonts_ok:
        raise ShowcaseError(
            "font_not_found",
            "nenhuma fonte TrueType utilizavel encontrada no sistema",
            stage="preflight",
        )
    return {
        "ok": True,
        "free_gb": free_gb,
        "required_gb": float(min_free_gb),
        "ffmpeg": ffmpeg_path,
        "ffprobe": ffprobe_path,
    }


def _prepare_showcase_out(
    showcase_out: Path,
    *,
    keep_out: bool,
    decup_cache_dir: Path | None,
    preserve_dirs: Sequence[str] = (),
    protected_paths: Sequence[Path | str] = (),
) -> None:
    """Clean output preserving user artifacts and protected job/cache paths."""
    out = Path(showcase_out).expanduser().resolve()
    preserved = {str(name) for name in preserve_dirs if str(name).strip()}
    protected: list[Path] = []
    for raw in (
        *protected_paths,
        *([decup_cache_dir] if decup_cache_dir is not None else []),
    ):
        if raw is None or not str(raw).strip():
            continue
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = (Path.cwd() / candidate).resolve()
        else:
            candidate = candidate.resolve()
        protected.append(candidate)

    for protected_path in protected:
        try:
            relative = protected_path.relative_to(out)
        except ValueError:
            continue
        if relative.parts:
            preserved.add(relative.parts[0])

    preserve_cache_name = ""
    if decup_cache_dir is not None:
        try:
            relative_cache = Path(decup_cache_dir).resolve().relative_to(out)
            if len(relative_cache.parts) == 1:
                preserve_cache_name = relative_cache.name
                preserved.add(preserve_cache_name)
        except ValueError:
            preserve_cache_name = ""

    out.mkdir(parents=True, exist_ok=True)
    protected.extend(
        candidate.resolve()
        for candidate in out.rglob("decup_work")
        if candidate.is_dir()
    )
    for pattern in ("job_state.json", "*_job_state.json"):
        for candidate in out.rglob(pattern):
            if candidate.is_file():
                protected.append(candidate.resolve())
    for protected_path in protected:
        try:
            relative = protected_path.relative_to(out)
        except ValueError:
            continue
        if relative.parts:
            preserved.add(relative.parts[0])

    def _is_protected_ancestor(candidate: Path) -> bool:
        resolved = candidate.resolve()
        return any(
            resolved == protected_path or resolved in protected_path.parents
            for protected_path in protected
        )

    # A protected path equal to or above showcase_out means the whole
    # tree is inside a protected area; do not delete anything.
    if any(
        protected_path == out or protected_path in out.parents
        for protected_path in protected
    ):
        return

    def _clear_orphan_manual_patches() -> None:
        for candidate in out.rglob("manual_patch_*.json"):
            if not candidate.is_file():
                continue
            if candidate.name in preserved or _is_protected_ancestor(candidate):
                continue
            candidate.unlink(missing_ok=True)

    if not keep_out:
        for child in list(out.iterdir()):
            if child.name in preserved or _is_protected_ancestor(child):
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink(missing_ok=True)
        _clear_orphan_manual_patches()
        return

    for name in _TRANSIENT_OUTPUT_DIRS:
        if name in preserved:
            continue
        target = out / name
        if _is_protected_ancestor(target):
            continue
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    for name in _TRANSIENT_OUTPUT_FILES:
        target = out / name
        if target.name in preserved or _is_protected_ancestor(target):
            continue
        target.unlink(missing_ok=True)
    _clear_orphan_manual_patches()


def _job_state_engine_hint(path: Path) -> str:
    text = str(Path(path)).replace("\\", "/").casefold()
    if "engine_vf_decup" in text or "/vf_decup/" in text or "/vf-decoup/" in text:
        return "vf_decup"
    if "engine_vf_cut" in text or "/vf_cut/" in text:
        return "vf_cut"
    return ""


def _job_state_engine(job: Any, path: Path) -> str:
    hint = _job_state_engine_hint(path)
    raw_engine = str(getattr(job, "decup_engine", "") or "").strip()
    if hint:
        if raw_engine in {"vf_cut", "vf_decup"}:
            if raw_engine == hint:
                return hint
            if hint == "vf_decup" and raw_engine == "vf_cut":
                return hint
            return raw_engine
        return hint
    if raw_engine in {"vf_cut", "vf_decup"}:
        return raw_engine
    return "vf_cut"


def _job_state_matches_source(
    job_path: Path,
    job: Any,
    a_roll: Path,
    expected_fingerprint: str,
) -> bool:
    raw_fingerprint = str(getattr(job, "video_fingerprint", "") or "").strip()
    if raw_fingerprint:
        if not expected_fingerprint:
            return False
        return raw_fingerprint == expected_fingerprint
    raw_source = str(getattr(job, "source_video", "") or "").strip()
    if not raw_source:
        return True
    candidate = Path(raw_source).expanduser()
    candidates: list[Path] = [candidate]
    if not candidate.is_absolute():
        try:
            from vf_core.workspace import resolve_project_root

            project_root = resolve_project_root(job_path)
        except Exception:  # noqa: BLE001 - best effort path lookup
            project_root = Path(job_path).parent
        candidates = [
            project_root / candidate,
            Path(job_path).parent / candidate,
        ]
    for resolved in candidates:
        if not resolved.is_file():
            continue
        try:
            if resolved.resolve() == a_roll.resolve():
                return True
            if expected_fingerprint:
                from vf_core.video_cache import compute_video_fingerprint

                if compute_video_fingerprint(resolved) == expected_fingerprint:
                    return True
        except OSError:
            continue
        return False
    # Legacy/manual job state without fingerprint or live source path:
    # there is nothing left to compare safely beyond the valid JobState.
    return True


def _plan_path_for_job_state(job_path: Path) -> Path | None:
    direct = Path(job_path).parent / "cut_plan.json"
    if direct.is_file():
        return direct.resolve()
    try:
        from vf_core.workspace import resolve_project_root

        project_root = resolve_project_root(job_path)
    except Exception:  # noqa: BLE001 - best effort lookup
        project_root = Path(job_path).parent
    candidates = [
        project_root / "_dados" / "intermediarios" / "decup_work" / "cut_plan.json",
        project_root / "decup_work" / "cut_plan.json",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _job_state_is_reviewed(job_path: Path) -> bool:
    plan_path = _plan_path_for_job_state(job_path)
    if plan_path is None:
        return True
    plan = _read_json_object_safe(plan_path)
    if not plan:
        return True
    status = str(plan.get("status") or "").strip().casefold()
    if status in {"needs_review", "needs_confirmation", "needs_cleanup"}:
        return False
    if plan.get("verify_passed") is False:
        return False
    if plan.get("repetition_gate_passed") is False:
        return False
    if plan.get("best_effort_export") is True:
        return False
    if plan.get("export_blocked") is True:
        return False
    blocking = plan.get("blocking_reasons")
    if isinstance(blocking, list) and blocking:
        return False
    return True


def _auto_detect_revised_job_state(
    *,
    roots: Sequence[Path],
    engine: str,
    a_roll: Path,
    expected_fingerprint: str,
) -> Path | None:
    candidates: dict[Path, tuple[int, int]] = {}
    for root in roots:
        if root is None or not Path(root).is_dir():
            continue
        root_path = Path(root).resolve()
        for pattern in ("job_state.json", "*_job_state.json"):
            for candidate in root_path.rglob(pattern):
                if not candidate.is_file():
                    continue
                resolved = candidate.resolve()
                try:
                    mtime_ns = resolved.stat().st_mtime_ns
                except OSError:
                    continue
                path_text = str(resolved).replace("\\", "/").casefold()
                priority = 2
                if "/_dados/state/" in path_text:
                    priority = 0
                elif resolved.name.endswith("_job_state.json"):
                    priority = 1
                key = (-mtime_ns, priority, path_text)
                previous = candidates.get(resolved)
                if previous is None or key < previous:
                    candidates[resolved] = key
    for candidate in sorted(candidates, key=lambda item: candidates[item]):
        loaded = _load_normalized_job_state(candidate)
        if loaded is None:
            continue
        job, _paths = loaded
        if _job_state_engine(job, candidate) != engine:
            continue
        if not _job_state_matches_source(
            candidate,
            job,
            a_roll,
            expected_fingerprint,
        ):
            continue
        if not _job_state_is_reviewed(candidate):
            continue
        return candidate
    return None


def _manual_decisions_for_engine(
    *,
    engine: str,
    summary: Mapping[str, Any],
    showcase_out: Path,
    origin: str,
    source_job_state: Path | None = None,
) -> dict[str, Any]:
    plan_candidates: list[Path] = []

    def _add_exported_plan_candidates(job_ref: Path | str | None) -> None:
        if job_ref is None or not str(job_ref).strip():
            return
        job_path = Path(str(job_ref)).expanduser()
        if not job_path.is_absolute():
            job_path = (Path.cwd() / job_path).resolve()
        if not job_path.exists():
            return
        direct_plan = _plan_path_for_job_state(job_path)
        if direct_plan is not None:
            plan_candidates.append(direct_plan)
        try:
            from vf_core.workspace import resolve_project_root

            project_root = resolve_project_root(job_path)
        except Exception:  # noqa: BLE001 - best effort lookup
            project_root = job_path.parent
        plan_candidates.extend(
            [
                job_path.parent / "decup_work" / "cut_plan.json",
                project_root
                / "_dados"
                / "intermediarios"
                / "decup_work"
                / "cut_plan.json",
                project_root / "decup_work" / "cut_plan.json",
            ]
        )

    _add_exported_plan_candidates(summary.get("job_state_path"))
    _add_exported_plan_candidates(source_job_state)
    for raw in (
        summary.get("cut_plan_path"),
        summary.get("review_plan_path"),
    ):
        if isinstance(raw, str) and raw.strip():
            plan_candidates.append(Path(raw).expanduser())
    review = summary.get("review_summary")
    if isinstance(review, Mapping):
        artifacts = review.get("artifacts")
        if isinstance(artifacts, Mapping):
            raw_plan = artifacts.get("cut_plan_path")
            if isinstance(raw_plan, str) and raw_plan.strip():
                plan_candidates.append(Path(raw_plan).expanduser())
    raw_output_dir = str(summary.get("output_dir") or "").strip()
    if raw_output_dir:
        plan_candidates.append(
            Path(raw_output_dir)
            / "_dados"
            / "intermediarios"
            / "decup_work"
            / "cut_plan.json"
        )
    plan_candidates.append(
        _engine_output_dir(showcase_out, engine)
        / "_dados"
        / "intermediarios"
        / "decup_work"
        / "cut_plan.json"
    )
    if source_job_state is not None:
        source = Path(source_job_state).expanduser()
        plan_candidates.append(source.parent / "cut_plan.json")
    plan: dict[str, Any] = {}
    plan_path: Path | None = None
    for candidate in plan_candidates:
        if candidate.is_file():
            plan = _read_json_object_safe(candidate)
            plan_path = candidate.resolve()
            break
    dropped = plan.get("dropped_clip_ids")
    trims = plan.get("applied_trims")
    confirm_drop = plan.get("confirm_drop_clip_ids")
    confirm_verify = plan.get("confirm_verify_clip_ids")
    raw_applied_ranges = plan.get("applied_discard_ranges")
    applied_discard_ranges = (
        [
            dict(item)
            for item in raw_applied_ranges
            if isinstance(item, Mapping)
        ]
        if isinstance(raw_applied_ranges, list)
        else []
    )
    raw_ranges = plan.get("discard_ranges")
    if isinstance(raw_applied_ranges, list):
        discard_ranges_count = len(raw_applied_ranges)
    elif isinstance(raw_ranges, list):
        discard_ranges_count = len(raw_ranges)
    else:
        removed = plan.get("removed_segments")
        discard_ranges_count = (
            sum(
                1
                for item in removed
                if isinstance(item, Mapping)
                and str(item.get("reason") or "") == "range"
            )
            if isinstance(removed, list)
            else 0
        )
    raw_patch = (
        summary.get("review_patch_path")
        or plan.get("review_patch_path")
        or plan.get("applied_review_patch_path")
        or plan.get("review_patch")
        or ""
    )
    review_patch_path = ""
    if isinstance(raw_patch, str) and raw_patch.strip():
        patch_candidate = Path(raw_patch).expanduser()
        if not patch_candidate.is_absolute():
            if plan_path is not None:
                candidate = plan_path.parent / patch_candidate
                if candidate.exists():
                    patch_candidate = candidate
            if not patch_candidate.is_absolute():
                patch_candidate = patch_candidate.resolve()
        review_patch_path = str(patch_candidate)
    raw_patch_sha = str(
        summary.get("review_patch_sha256")
        or plan.get("review_patch_sha256")
        or ""
    ).strip()
    if not raw_patch_sha and review_patch_path:
        patch_file = Path(review_patch_path)
        if patch_file.is_file():
            raw_patch_sha = _sha256_file(patch_file)
    return {
        "origin": str(origin or "native"),
        "dropped_clips_count": len(dropped) if isinstance(dropped, list) else 0,
        "trimmed_clips_count": len(trims) if isinstance(trims, list) else 0,
        "confirmed_drop_count": (
            len(confirm_drop) if isinstance(confirm_drop, list) else 0
        ),
        "confirmed_verify_count": (
            len(confirm_verify) if isinstance(confirm_verify, list) else 0
        ),
        "discard_ranges_count": discard_ranges_count,
        "review_patch_path": review_patch_path,
        "review_patch_sha256": raw_patch_sha,
        "applied_discard_ranges": applied_discard_ranges,
    }


_STAGE_SUMMARY_KEYS: tuple[str, ...] = (
    "audio",
    "broll",
    "mograph",
    "captions",
)
_STAGE_ORDER_KEYS: tuple[str, ...] = (
    "decup",
    "plan",
    "broll",
    "mograph",
    "audio",
    "captions",
    "shorts",
    "finalize",
)


def _stage_order(name: str) -> tuple[int, str]:
    try:
        return (_STAGE_ORDER_KEYS.index(name), name)
    except ValueError:
        return (len(_STAGE_ORDER_KEYS), name)


def _disabled_stages_from_warnings(
    warnings: Sequence[Any],
) -> set[str]:
    disabled: set[str] = set()
    for raw in warnings:
        text = str(raw or "").casefold()
        if not text:
            continue
        for stage in ("broll", "mograph", "audio", "captions"):
            if (
                f"{stage}_disabled_by_recipe" in text
                or f"{stage}_disabled_by_profile" in text
            ):
                disabled.add(stage)
    return disabled


def _job_payload_from_summary(summary: Mapping[str, Any]) -> dict[str, Any]:
    raw_job = str(summary.get("job_state_path") or "").strip()
    if not raw_job:
        return {}
    return _read_json_object_safe(Path(raw_job))


def _job_manifest_paths(job_payload: Mapping[str, Any]) -> dict[str, str]:
    raw = job_payload.get("manifests")
    if not isinstance(raw, Mapping):
        return {}
    return {
        str(key): str(value)
        for key, value in raw.items()
        if str(value or "").strip()
    }


def _build_stage_transparency(
    engines: Mapping[str, Mapping[str, Any]],
) -> tuple[dict[str, Any], list[str], list[str]]:
    stages_summary: dict[str, Any] = {
        stage: {} for stage in _STAGE_SUMMARY_KEYS
    }
    disabled_all: set[str] = set()
    reused_all: set[str] = set()
    for engine in ("vf_cut", "vf_decup"):
        raw_summary = engines.get(engine)
        summary = raw_summary if isinstance(raw_summary, Mapping) else {}
        raw_pipeline = summary.get("pipeline_report")
        pipeline = (
            raw_pipeline if isinstance(raw_pipeline, Mapping) else {}
        )
        raw_skipped: list[str] = []
        for source in (
            pipeline.get("stages_skipped"),
            summary.get("stages_skipped"),
        ):
            if isinstance(source, list):
                for item in source:
                    text = str(item or "").strip()
                    if text and text not in raw_skipped:
                        raw_skipped.append(text)
        explicit_reused: set[str] = set()
        for source in (
            pipeline.get("stages_reused_from_previous_run"),
            summary.get("stages_reused_from_previous_run"),
        ):
            if isinstance(source, list):
                explicit_reused.update(
                    str(item).strip()
                    for item in source
                    if str(item or "").strip()
                )
        warnings: list[Any] = []
        for source in (
            pipeline.get("warnings"),
            summary.get("warnings"),
        ):
            if isinstance(source, list):
                warnings.extend(source)
        job_payload = _job_payload_from_summary(summary)
        job_skipped = {
            str(item).strip()
            for item in (job_payload.get("skipped_stages") or [])
            if str(item or "").strip()
        } if isinstance(job_payload.get("skipped_stages"), list) else set()
        disabled = set(_disabled_stages_from_warnings(warnings))
        disabled.update(job_skipped.intersection(raw_skipped))
        reused = (set(raw_skipped) - disabled) | explicit_reused
        disabled -= explicit_reused
        disabled_all.update(disabled)
        reused_all.update(reused)
        raw_artifacts = pipeline.get("artifacts")
        artifacts = (
            raw_artifacts if isinstance(raw_artifacts, Mapping) else {}
        )
        manifest_paths = _job_manifest_paths(job_payload)
        manifest_keys = {
            "broll": "broll",
            "mograph": "motion",
            "audio": "audio",
            "captions": "captions",
        }
        for stage in _STAGE_SUMMARY_KEYS:
            raw_entry = artifacts.get(stage)
            entry = dict(raw_entry) if isinstance(raw_entry, Mapping) else {}
            entry["engine"] = engine
            if stage in reused:
                entry["status"] = (
                    entry.get("status") or "reused_from_previous_run"
                )
                entry["reused_from_previous_run"] = True
            elif stage in disabled:
                entry["status"] = "skipped"
                entry["skipped"] = True
            else:
                entry.setdefault(
                    "status",
                    "completed"
                    if summary.get("ok") is True
                    else "failed",
                )
            if not entry.get("manifest_path"):
                manifest_path = manifest_paths.get(
                    manifest_keys[stage], ""
                )
                if manifest_path:
                    entry["manifest_path"] = manifest_path
            stages_summary[stage][engine] = entry
    reused_sorted = sorted(reused_all, key=_stage_order)
    skipped_sorted = sorted(disabled_all - reused_all, key=_stage_order)
    return stages_summary, skipped_sorted, reused_sorted


def _discover_input_copies(
    showcase_out: Path,
    source_path: Path | None = None,
) -> list[str]:
    """List real duplicate copies under inputs/ (hardlinks to source excluded)."""
    root = showcase_out / "inputs"
    if not root.is_dir():
        return []
    copies: list[str] = []
    for candidate in sorted(root.rglob("*.mp4")):
        if not candidate.is_file():
            continue
        if source_path is not None and source_path.is_file():
            try:
                if os.path.samefile(candidate, source_path):
                    continue
            except OSError:
                pass
        try:
            copies.append(candidate.relative_to(showcase_out).as_posix())
        except ValueError:
            copies.append(str(candidate))
    return copies


def _short_tracking_fields(payload: Mapping[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for key in (
        "tracking_method",
        "tracking_mode",
        "tracking_reason",
        "segment_tracking",
        "speaker_cx_median",
        "speaker_x_hint",
        "face_points",
    ):
        value = payload.get(key)
        if value is not None and value != "":
            fields[key] = value
    return fields


def _shorts_tracking_summary(
    shorts_meta: Mapping[str, Any],
    short_jobs: Mapping[str, Any],
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    raw_effects = shorts_meta.get("effects")
    effects = raw_effects if isinstance(raw_effects, Mapping) else {}
    keys = [
        "derived",
        "standalone",
        "short_01",
        "short_02",
        "short_03",
    ]
    for key in effects:
        if str(key) not in keys:
            keys.append(str(key))
    tracking_keys = (
        "tracking_method",
        "tracking_mode",
        "tracking_reason",
        "segment_tracking",
        "speaker_cx_median",
        "speaker_x_hint",
        "face_points",
    )
    for key in keys:
        entry: dict[str, Any] = {}
        info = effects.get(key)
        if isinstance(info, Mapping):
            for field in tracking_keys:
                if field in info and info[field] is not None:
                    entry[field] = info[field]
        if not entry:
            raw_job = str(short_jobs.get(key) or "").strip()
            if raw_job:
                job_payload = _read_json_object_safe(Path(raw_job))
                raw_manifest = _job_manifest_paths(job_payload).get("shorts")
                if raw_manifest:
                    manifest_path = Path(raw_manifest).expanduser()
                    if not manifest_path.is_absolute():
                        job_parent = Path(raw_job).parent
                        candidates = [
                            job_parent / manifest_path,
                            Path(
                                str(job_payload.get("project_dir") or "")
                            ).expanduser()
                            / manifest_path,
                        ]
                        manifest_path = next(
                            (
                                candidate
                                for candidate in candidates
                                if candidate.is_file()
                            ),
                            manifest_path,
                        )
                    manifest_payload = _read_json_object_safe(
                        manifest_path
                    )
                    raw_meta = manifest_payload.get("meta")
                    if isinstance(raw_meta, Mapping):
                        for field in tracking_keys:
                            if (
                                field in raw_meta
                                and raw_meta[field] is not None
                            ):
                                entry[field] = raw_meta[field]
        if entry:
            summary[key] = entry
    return summary


def _review_checklist_path_from_summary(
    review_summary: Mapping[str, Any],
    *,
    showcase_out: Path,
    engine: str,
) -> str:
    artifacts = review_summary.get("artifacts")
    if isinstance(artifacts, Mapping):
        raw = artifacts.get("review_checklist_path")
        if isinstance(raw, str) and raw.strip():
            return str(Path(raw).expanduser())
    candidate = (
        _engine_output_dir(showcase_out, engine)
        / "_dados"
        / "intermediarios"
        / "decup_work"
        / "review_checklist.md"
    )
    return str(candidate.resolve())


def _finalize_needs_review_report(
    *,
    showcase_out: Path,
    engines: Mapping[str, dict[str, Any]],
    decup_origin: Mapping[str, str],
    decup_needs_review_state: Mapping[str, Any],
    errors: list[str],
    warnings: list[str],
    golden_mode: str,
    reference_mode: str,
    planner_mode_used: str,
    execution_modes: Mapping[str, str],
    cache: Mapping[str, Any],
    manual_decisions: Mapping[str, Any],
    error_details: Sequence[Mapping[str, Any]] | None = None,
    stages_summary: Mapping[str, Any] | None = None,
    stages_skipped: Sequence[str] | None = None,
    stages_reused_from_previous_run: Sequence[str] | None = None,
    input_copies: Sequence[str] | None = None,
    pending_engines: Sequence[str] | None = None,
    pending_review_states: Mapping[str, Any] | None = None,
    retention_pacing: Mapping[str, Any] | None = None,
    allow_golden_alert: bool = False,
) -> dict[str, Any]:
    review_summary = (
        dict(decup_needs_review_state.get("review_summary") or {})
        if isinstance(decup_needs_review_state, Mapping)
        else {}
    )
    engine = str(
        (decup_needs_review_state or {}).get("engine")
        or next(iter(engines), "vf_cut")
    )
    review_checklist_path = _review_checklist_path_from_summary(
        review_summary,
        showcase_out=showcase_out,
        engine=engine,
    )
    blocking_reasons = review_summary.get("blocking_reasons")
    state_map = (
        dict(pending_review_states)
        if isinstance(pending_review_states, Mapping)
        else {engine: dict(decup_needs_review_state or {})}
    )
    pending_names = [
        str(name)
        for name in (
            pending_engines
            if pending_engines is not None
            else list(state_map)
        )
        if str(name).strip()
    ]
    report: dict[str, Any] = {
        "schema_version": 1,
        "ok": False,
        "ok_with_golden_alert": False,
        "pipeline_ok": False,
        "composite_status": "NEEDS_REVIEW",
        "stage_aborted": "decup",
        "all_gates_passed": False,
        "allow_golden_alert": bool(allow_golden_alert),
        "retention_pacing": dict(retention_pacing or {}),
        "voice_polish": str(
            (retention_pacing or {}).get("voice_polish") or ""
        ),
        "broll_sources_used": dict(
            (retention_pacing or {}).get("broll_sources_used") or {}
        ),
        "offline": bool((retention_pacing or {}).get("offline")),
        "golden_passed": {},
        "golden_failure_reasons": {},
        "golden_mode": golden_mode,
        "reference_mode": reference_mode,
        "review_summary": review_summary,
        "review_checklist_path": review_checklist_path,
        "pending_engines": pending_names,
        "review_summaries": {
            str(name): dict(
                (state_map.get(name) or {}).get("review_summary") or {}
            )
            for name in pending_names
        },
        "review_checklists": {
            str(name): _review_checklist_path_from_summary(
                (state_map.get(name) or {}).get("review_summary") or {},
                showcase_out=showcase_out,
                engine=str(name),
            )
            for name in pending_names
        },
        "blocking_reasons": (
            [str(item) for item in blocking_reasons if str(item)]
            if isinstance(blocking_reasons, list)
            else []
        ),
        "decup_needs_review": {
            **dict(decup_needs_review_state),
            "pending_engines": pending_names,
        },
        "decup_origin": dict(decup_origin),
        "manual_decisions": dict(manual_decisions),
        "stages_summary": {
            "audio": {},
            "broll": {},
            "mograph": {},
            "captions": {},
            **dict(stages_summary or {}),
        },
        "stages_skipped": list(stages_skipped or []),
        "stages_reused_from_previous_run": list(
            stages_reused_from_previous_run or []
        ),
        "input_copies": list(input_copies or []),
        "shorts_tracking_summary": {},
        "planner_mode_used": planner_mode_used,
        "melt_executed": False,
        "melt_available": find_melt() is not None,
        "missing_effects": [],
        "camera_fx_catalog": list(_REQUIRED_CAMERA_FX),
        "engines_validated": [],
        "execution_notes": dict(execution_modes),
        "decup_execution_modes": dict(execution_modes),
        "decup_execution_mode": dict(execution_modes).get(
            "vf_decup",
            "native",
        ),
        "cache": dict(cache),
        "effects": {},
        "engines": {
            str(key): dict(value)
            for key, value in engines.items()
        },
        "shorts": {},
        "shorts_validation": {},
        "long_validation": {},
        "validation": {},
        "warnings": sorted(dict.fromkeys(str(item) for item in warnings)),
        "errors": list(errors),
        "error_details": [
            dict(item) for item in (error_details or [])
        ],
        "outputs": {
            "showcase_report": str(
                (showcase_out / "showcase_report.json").resolve()
            ),
            "dashboard": str(
                (showcase_out / "dashboard.html").resolve()
            ),
        },
        "scenario": {
            "dir": str(showcase_out.parent),
            "decup_cache_dir": str(cache.get("dir") or ""),
            "decup_cache_mode": str(cache.get("mode") or ""),
            "decup_cache_enabled": True,
        },
    }
    legacy_dashboard = _write_legacy_dashboard(showcase_out, report, None)
    dashboard = _write_dashboard(showcase_out, report)
    report["dashboard_path"] = str(dashboard.resolve())
    report["dashboard_legacy_path"] = str(legacy_dashboard.resolve())
    report["outputs"]["dashboard"] = report["dashboard_path"]
    report["outputs"]["dashboard_legacy"] = report["dashboard_legacy_path"]
    report["outputs"]["legacy_dashboard"] = report["dashboard_legacy_path"]
    _write_json_atomic(showcase_out / "showcase_report.json", report)
    return report


def _retarget_kdenlive_subtitles(kdenlive_path: Path, sidecar_path: Path) -> None:
    """Point subtitle metadata of a published copy to its copied `.ass` sidecar."""
    try:
        root = ET.parse(kdenlive_path).getroot()
    except (ET.ParseError, OSError):
        return
    sidecar_abs = sidecar_path.resolve().as_posix()
    changed = False
    for prop in root.iter("property"):
        name = prop.attrib.get("name")
        if name == "kdenlive:sequenceproperties.subtitlesList" and prop.text:
            try:
                items = json.loads(prop.text)
            except (TypeError, ValueError):
                continue
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and item.get("file"):
                        if str(item["file"]) != sidecar_abs:
                            item["file"] = sidecar_abs
                            changed = True
                if changed:
                    prop.text = json.dumps(items, ensure_ascii=False)
        elif (
            name == "av.filename"
            and prop.text
            and str(prop.text).strip().lower().endswith(".ass")
            and str(prop.text).strip() != sidecar_abs
        ):
            prop.text = sidecar_abs
            changed = True
    if changed:
        content = (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            + ET.tostring(root, encoding="unicode")
        )
        _write_text_atomic(kdenlive_path, content)


def _publish_kdenlive_dir(
    showcase_out: Path,
    *,
    engines: Mapping[str, Mapping[str, Any]],
    shorts: Mapping[str, Any],
    style_projects: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[Path, dict[str, str], list[str]]:
    """Copy the ten final `.kdenlive` projects (+ `.ass` sidecars) centrally."""
    from vf_core.workspace import copy_kdenlive_with_sidecar

    dest_dir = showcase_out / "kdenlive"
    dest_dir.mkdir(parents=True, exist_ok=True)
    sources: dict[str, str] = {
        "vf_cut": str((engines.get("vf_cut") or {}).get("kdenlive_path") or ""),
        "vf_decup": str((engines.get("vf_decup") or {}).get("kdenlive_path") or ""),
        "derived": str(shorts.get("derived") or ""),
        "standalone": str(shorts.get("standalone") or ""),
        "short_01": str(shorts.get("short_01") or ""),
        "short_02": str(shorts.get("short_02") or ""),
        "short_03": str(shorts.get("short_03") or ""),
    }
    for entry in _STYLE_LONG_PROJECTS:
        key = str(entry["key"])
        style_info = (
            style_projects.get(key)
            if isinstance(style_projects, Mapping)
            else None
        )
        sources[key] = str(
            (style_info or {}).get("kdenlive_path") or ""
        )
    style_names = tuple(
        (str(entry["published_name"]), str(entry["key"]))
        for entry in _STYLE_LONG_PROJECTS
    )
    copies: dict[str, str] = {}
    missing: list[str] = []
    optional_legacy = {
        key for _name, key in _LEGACY_PUBLISHED_KENLIVE_NAMES
    }
    for name, key in (
        *_PUBLISHED_KENLIVE_NAMES,
        *_LEGACY_PUBLISHED_KENLIVE_NAMES,
        *style_names,
    ):
        raw_source = sources.get(key, "")
        target = dest_dir / f"{name}.kdenlive"
        source = Path(raw_source).expanduser() if raw_source else None
        if source is None or not source.is_file():
            if key not in optional_legacy:
                missing.append(name)
            continue
        source = source.resolve()
        if source == target.resolve():
            copies[name] = str(target.resolve())
            continue
        copy_kdenlive_with_sidecar(source, target)
        sidecar = target.with_name(f"{target.name}.ass")
        if sidecar.is_file():
            _retarget_kdenlive_subtitles(target, sidecar)
        copies[name] = str(target.resolve())
    return dest_dir.resolve(), copies, missing


_WARNING_PREFIXES: tuple[str, ...] = (
    "decup",
    "broll",
    "mograph",
    "audio",
    "captions",
    "shorts",
    "validation",
    "finalize",
    "pipeline",
)


def _warning_stage_from_path(path: Sequence[str]) -> str:
    for raw_part in reversed(path):
        part = str(raw_part).casefold()
        if (
            part in {"decup", "decup_report"}
            or part.startswith("decup_")
            or part.startswith("decup:")
        ):
            return "decup"
        if part in {"broll", "b_roll", "b-roll"} or part.startswith("broll_"):
            return "broll"
        if part in {"mograph", "motion", "motion_report"} or part.startswith(
            ("mograph_", "motion_")
        ):
            return "mograph"
        if part in {"audio"} or part.startswith("audio_"):
            return "audio"
        if part in {"captions", "caption"} or part.startswith("caption"):
            return "captions"
        if part in {"shorts", "short_warnings", "short_worker_warnings"} or part.startswith(
            "short_"
        ):
            return "shorts"
        if part in {"validation", "shorts_validation", "long_validation", "engine_validation"}:
            return "validation"
    return ""


def _warning_stage_from_text(text: str) -> str:
    lower = str(text or "").casefold()
    if any(
        token in lower
        for token in (
            "broll",
            "b_roll",
            "b-roll",
            "vault_record_use_failed",
            "vault_unavailable",
            "gap_unfilled",
            "approved_broll_dir",
            "broll_image_upscaled",
        )
    ):
        return "broll"
    if any(
        token in lower
        for token in (
            "mograph",
            "motion",
            "camera_fx",
            "webm",
            "matte",
            "graphic",
        )
    ):
        return "mograph"
    if any(
        token in lower
        for token in (
            "audio",
            "dialogue",
            "music",
            "sfx",
            "ducking",
            "lufs",
            "voice",
        )
    ):
        return "audio"
    if any(
        token in lower
        for token in (
            "caption",
            "subtitle",
            "ass_sidecar",
            "karaoke",
            "tail_linger",
        )
    ):
        return "captions"
    if any(
        token in lower
        for token in (
            "short_",
            "shorts",
            "face_track",
            "face_not_detected",
            "letterbox",
            "double_crop",
            "screen_speaker",
        )
    ):
        return "shorts"
    if any(
        token in lower
        for token in (
            "decup",
            "aligner",
            "transcript",
            "retake",
            "silence",
            "vad_",
            "asr_",
            "whisper",
        )
    ):
        return "decup"
    if any(
        token in lower
        for token in (
            "validation",
            "kdenlive",
            "manifest",
            "attribution",
        )
    ):
        return "validation"
    return "pipeline"


def _normalize_showcase_warning(text: str) -> str:
    from vf_orchestrator.runner import _normalize_prefixed_warning

    return _normalize_prefixed_warning(str(text or ""))


def _dedupe_showcase_warnings(values: Sequence[Any]) -> list[str]:
    from vf_orchestrator.runner import _dedupe_prefixed_warnings

    return _dedupe_prefixed_warnings(values)


def _prefix_warning(text: str, stage_hint: str = "") -> str:
    cleaned = str(text or "").strip()
    if not cleaned:
        return ""
    if cleaned.startswith(
        ("decup_convergence_warning:", "decup_best_effort_continued:")
    ):
        return cleaned
    lowered = cleaned.casefold()
    for prefix in _WARNING_PREFIXES:
        if lowered.startswith(f"{prefix}:"):
            return cleaned
    if lowered.startswith("motion:"):
        return f"mograph:{cleaned.split(':', 1)[1].strip()}"
    stage = str(stage_hint or "").strip().casefold()
    if stage in {"motion", "motion_report"}:
        stage = "mograph"
    elif stage == "cut":
        stage = "decup"
    if stage not in _WARNING_PREFIXES:
        stage = _warning_stage_from_text(cleaned)
    return f"{stage}:{cleaned}"


def _collect_nested_warnings(report: Mapping[str, Any]) -> list[str]:
    """Collect ordered, deduplicated top-level + nested stage-prefixed warnings."""
    collected: list[str] = []

    def _walk(node: Any, path: tuple[str, ...]) -> None:
        if isinstance(node, Mapping):
            for raw_key, value in node.items():
                key = str(raw_key)
                if key == "warnings" and isinstance(value, (list, tuple)):
                    is_root = not path
                    stage_hint = _warning_stage_from_path(path)
                    for item in value:
                        if not isinstance(item, str):
                            continue
                        text = item.strip()
                        if not text:
                            continue
                        prefixed = (
                            text if is_root else _prefix_warning(text, stage_hint)
                        )
                        normalized = _normalize_showcase_warning(prefixed)
                        if normalized:
                            collected.append(normalized)
                    continue
                if isinstance(value, (Mapping, list, tuple)):
                    _walk(value, (*path, key))
        elif isinstance(node, (list, tuple)):
            for item in node:
                if isinstance(item, (Mapping, list, tuple)):
                    _walk(item, path)

    _walk(report, ())
    return sorted(dict.fromkeys(_dedupe_showcase_warnings(collected)))


def _validate_published_project(
    kdenlive_path: Path | str,
    job_state_path: Path | str,
    output_dir: Path,
) -> dict[str, Any]:
    from vf_core.validator import validate_final_project

    project = Path(str(kdenlive_path or "")).expanduser()
    job = Path(str(job_state_path or "")).expanduser()
    if not str(kdenlive_path or "").strip() or not project.is_file():
        return {
            "ok": False,
            "errors": ["kdenlive_missing"],
            "warnings": [],
            "editorial_checks": {},
        }
    if not str(job_state_path or "").strip() or not job.is_file():
        return {
            "ok": False,
            "errors": ["job_state_missing"],
            "warnings": [],
            "editorial_checks": {},
        }
    try:
        return validate_final_project(
            project,
            job,
            output_dir=output_dir,
            require_zero_mp4=True,
            write_reports=False,
            strict_editorial=False,
        )
    except Exception as exc:  # noqa: BLE001 - fail-closed validation
        return {
            "ok": False,
            "errors": [f"validation_exception:{type(exc).__name__}:{exc}"],
            "warnings": [],
            "editorial_checks": {},
        }


def _short_requires_mograph(key: str, recipe: Any = None) -> bool:
    if key not in {"derived", "standalone"}:
        return False
    if recipe is not None and hasattr(recipe, "mograph_enabled"):
        if not bool(recipe.mograph_enabled):
            return False
    return True


def _short_manifest_exists(
    raw_path: str,
    short_meta: Mapping[str, Any] | None,
) -> bool:
    cleaned = str(raw_path or "").strip()
    if not cleaned:
        return False
    candidate = Path(cleaned).expanduser()
    if not candidate.is_absolute():
        base_raw = str((short_meta or {}).get("project_dir") or "").strip()
        if base_raw:
            candidate = Path(base_raw).expanduser() / candidate
    return candidate.is_file()


def _apply_short_validation_gate(
    result: dict[str, Any],
    *,
    key: str,
    short_meta: Mapping[str, Any] | None,
    recipe: Any = None,
) -> dict[str, Any]:
    require_mograph = _short_requires_mograph(key, recipe)
    result["require_mograph"] = require_mograph
    if not require_mograph:
        result["mograph_manifest_path"] = ""
        return result
    meta = short_meta if isinstance(short_meta, Mapping) else {}
    raw_manifest = str(meta.get("mograph_manifest_path") or "").strip()
    result["mograph_manifest_path"] = raw_manifest
    if _short_manifest_exists(raw_manifest, meta):
        return result
    raw_error = meta.get("mograph_error")
    error_payload = raw_error if isinstance(raw_error, Mapping) else {}
    error_code = str(
        error_payload.get("error_code")
        or "short_required_mograph_missing"
    )
    message = str(
        error_payload.get("message")
        or f"MoGraph obrigatório ausente no Short {key}"
    )
    fix_hint = str(
        error_payload.get("fix_hint")
        or _default_fix_hint("short_required_mograph_missing")
    )
    existing = [
        str(item)
        for item in (result.get("errors") or [])
        if str(item).strip()
    ]
    result["ok"] = False
    result["errors"] = [
        "short_required_mograph_missing",
        *[
            item
            for item in existing
            if item != "short_required_mograph_missing"
        ],
    ]
    result["error_code"] = error_code
    result["message"] = message
    result["fix_hint"] = fix_hint
    result["stage"] = str(
        error_payload.get("stage") or "shorts_validation"
    )
    return result


def _decup_origin_for_summary(summary: Any) -> str:
    if not isinstance(summary, Mapping):
        return "native"
    explicit = str(summary.get("decup_origin") or "").strip()
    if explicit in {"native", "cache", "pre_revised"}:
        return explicit
    raw_mode = str(
        summary.get("execution_mode")
        or summary.get("decup_execution_mode")
        or ""
    ).strip()
    if raw_mode == "pre_revised" or str(
        summary.get("pre_revised_job_state") or ""
    ).strip():
        return "pre_revised"
    if (
        summary.get("cache_hit") is True
        or summary.get("decup_cache_hit") is True
        or raw_mode == "cache"
    ):
        return "cache"
    return "native"


def _dashboard_status_banner(report: Mapping[str, Any]) -> str:
    status = str(
        report.get("composite_status")
        or ("PASS" if report.get("ok") else "FAIL")
    )
    alert_html = ""
    if (
        report.get("allow_golden_alert") is True
        and status == "PASS_COM_ALERTA_GOLDEN"
    ):
        alert_html = (
            "<p><strong>Alerta Golden:</strong> PASS_COM_ALERTA_GOLDEN "
            "permitido explicitamente por --allow-golden-alert "
            "(all_gates_passed=false).</p>"
        )
    css = {
        "PASS": "pass",
        "PASS_COM_ALERTA_GOLDEN": "warn",
        "NEEDS_REVIEW": "warn",
        "FAIL": "fail",
    }.get(status, "fail")
    reasons_map = report.get("golden_failure_reasons")
    reason_items: list[str] = []
    if isinstance(reasons_map, Mapping):
        for engine in ("vf_cut", "vf_decup"):
            raw = reasons_map.get(engine)
            if isinstance(raw, (list, tuple)):
                for reason in raw:
                    if str(reason).strip():
                        reason_items.append(
                            f"<li><strong>{_escape(engine)}</strong>: "
                            f"{_escape(reason)}</li>"
                        )
    reasons_html = (
        f"<ul>{''.join(reason_items)}</ul>"
        if reason_items
        else ""
    )
    origins = report.get("decup_origin")
    origin_text = (
        json.dumps(dict(origins), ensure_ascii=False, sort_keys=True)
        if isinstance(origins, Mapping)
        else str(origins or "")
    )
    golden_reasons_json = json.dumps(
        dict(reasons_map) if isinstance(reasons_map, Mapping) else {},
        ensure_ascii=False,
        sort_keys=True,
    )
    review_checklist_path = str(report.get("review_checklist_path") or "")
    stage_aborted = str(report.get("stage_aborted") or "")
    review = report.get("review_summary")
    review_html = ""
    if isinstance(review, Mapping) and review:
        review_html = (
            "<details open><summary>review_summary</summary><pre>"
            f"{_escape(json.dumps(dict(review), ensure_ascii=False, indent=2, sort_keys=True))}"
            "</pre></details>"
        )
    checklist_html = (
        f"<p><strong>review_checklist_path:</strong> "
        f"{_escape(review_checklist_path)}</p>"
        if review_checklist_path
        else ""
    )
    aborted_html = (
        f"<p><strong>stage_aborted:</strong> {_escape(stage_aborted)}</p>"
        if stage_aborted
        else ""
    )
    transparency_html_parts: list[str] = []
    for key in (
        "stages_summary",
        "stages_skipped",
        "stages_reused_from_previous_run",
        "manual_decisions",
        "input_copies",
        "shorts_tracking_summary",
        "retention_pacing",
    ):
        value = report.get(key)
        if value is None:
            continue
        rendered_value = _escape(
            json.dumps(
                value,
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            )
        )
        transparency_html_parts.append(
            f"<p><strong>{_escape(key)}:</strong> "
            f"<code>{rendered_value}</code></p>"
        )
    transparency_html = (
        f"<section class=\"transparency\">{''.join(transparency_html_parts)}</section>"
        if transparency_html_parts
        else ""
    )
    return (
        f'<section class="composite-banner {css}" '
        f'data-composite-status="{_escape(status)}" '
        f'data-stage-aborted="{_escape(stage_aborted)}">'
        f"<p><strong>Status composto:</strong> "
        f'<span class="composite-status {css}">{_escape(status)}</span></p>'
        f"<p><strong>composite_status:</strong> {_escape(status)} · "
        f"<strong>ok:</strong> {_escape(report.get('ok'))} · "
        f"<strong>ok_with_golden_alert:</strong> "
        f"{_escape(report.get('ok_with_golden_alert'))} · "
        f"<strong>pipeline_ok:</strong> "
        f"{_escape(report.get('pipeline_ok'))} · "
        f"<strong>all_gates_passed:</strong> "
        f"{_escape(report.get('all_gates_passed'))}</p>"
        f"<p><strong>golden_failure_reasons:</strong> "
        f"<code>{_escape(golden_reasons_json)}</code></p>"
        f"{alert_html}{aborted_html}{checklist_html}"
        f"<p><strong>decup_origin:</strong> {_escape(origin_text)} · "
        f"<strong>planner_mode_used:</strong> "
        f"{_escape(report.get('planner_mode_used') or 'explicit_plan')} · "
        f"<strong>melt_executed:</strong> "
        f"{_escape(report.get('melt_executed'))}</p>"
        f"{reasons_html}{review_html}{transparency_html}</section>\n"
    )


def _write_dashboard(
    showcase_out: Path,
    report: dict[str, Any],
) -> Path:
    target = showcase_out / "dashboard.html"
    links: list[tuple[str, str]] = [
        ("Relatório do showcase", "showcase_report.json"),
        ("Comparativo Golden Set", "decup_comparison.html"),
    ]
    outputs = report.get("outputs")
    outputs_map = outputs if isinstance(outputs, Mapping) else {}
    for key, label in (
        ("dashboard_legacy", "Dashboard legado"),
        ("youtube_upload", "YOUTUBE_UPLOAD.md"),
        ("credits", "CREDITS.md"),
        ("final_validation_report", "final_validation_report.json"),
        ("thumbnails_sheet", "thumbnails_sheet.png"),
        ("qa_contact_sheet", "qa_contact_sheet.png"),
        ("review_broll", "review_broll.html"),
        ("review_audio", "review_audio.html"),
        ("review_motion", "review_motion.html"),
        ("motion_apply_result", "motion_apply_result.json"),
    ):
        path_value = str(outputs_map.get(key) or "")
        if not path_value:
            continue
        try:
            href = os.path.relpath(path_value, showcase_out)
        except ValueError:
            href = Path(path_value).as_uri()
        links.append((label, href))
    for key, label in (
        ("vf_cut_final", "Edição vf-cut"),
        ("vf_decup_final", "Edição vf_decup"),
    ):
        path_value = str(outputs_map.get(key) or "")
        if path_value:
            try:
                href = os.path.relpath(path_value, showcase_out)
            except ValueError:
                href = Path(path_value).as_uri()
            links.append((label, href))
    for key, label in (
        ("short_derived", "Short derivado 9:16"),
        ("short_standalone", "Short standalone 9:16"),
        ("short_01", "Short legado short_01 full_face"),
        ("short_02", "Short legado short_02 split_screen"),
        ("short_03", "Short legado short_03 screen_speaker_split"),
    ):
        path_value = str((report.get("shorts") or {}).get(key) or "")
        if path_value:
            try:
                href = os.path.relpath(path_value, showcase_out)
            except ValueError:
                href = Path(path_value).as_uri()
            links.append((label, href))
    kdenlive_files = outputs_map.get("kdenlive_files")
    if isinstance(kdenlive_files, Mapping):
        for name, raw_path in sorted(kdenlive_files.items()):
            path_value = str(raw_path or "")
            if not path_value:
                continue
            try:
                href = os.path.relpath(path_value, showcase_out)
            except ValueError:
                href = Path(path_value).as_uri()
            links.append((str(name), href))
    items = "".join(
        f'<li><a href="{_escape(href)}">{_escape(label)}</a></li>'
        for label, href in links
    )
    banner = _dashboard_status_banner(report)
    composite_label = str(
        report.get("composite_status")
        or ("PASS" if report.get("ok") else "FAIL")
    )
    content = (
        "<!doctype html>\n<html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
        "<title>VideoFlow 1.0.21 — Showcase Dual</title>"
        "<style>body{font-family:system-ui,sans-serif;margin:24px;"
        "background:#0f172a;color:#f8fafc;}a{color:#38bdf8;}"
        "ul{line-height:1.9;}.composite-banner{padding:12px 16px;"
        "border-radius:10px;margin:0 0 14px;color:#0f172a;}"
        ".composite-banner.pass{background:#dcfce7;}"
        ".composite-banner.warn{background:#fef3c7;}"
        ".composite-banner.fail{background:#fee2e2;}pre{white-space:pre-wrap;}"
        "</style></head><body>"
        f"{banner}"
        "<h1>VideoFlow 1.0.21 — Showcase Dual</h1>"
        f"<p>Status composto: <strong>{_escape(composite_label)}</strong>"
        f" · melt_executed: {_escape(report.get('melt_executed'))}"
        f" · missing_effects: {_escape(report.get('missing_effects'))}</p>"
        f"<ul>{items}</ul></body></html>\n"
    )
    return _write_text_atomic(target, content)


def _write_legacy_dashboard(
    showcase_out: Path,
    report: Mapping[str, Any],
    primary_job_path: Path | None,
) -> Path:
    reports_dir = showcase_out / "_dados" / "relatorios"
    reports_dir.mkdir(parents=True, exist_ok=True)
    legacy_target = reports_dir / "dashboard.html"
    banner = _dashboard_status_banner(report)
    try:
        generated = build_project_dashboard_html(
            showcase_out,
            job_state_path=primary_job_path,
        )
        target = Path(generated)
        text = target.read_text(encoding="utf-8", errors="replace")
        marker = "<body>"
        if marker in text:
            text = text.replace(marker, f"{marker}\n{banner}", 1)
        else:
            text = banner + text
        _write_text_atomic(target, text)
        if target.resolve() != legacy_target.resolve():
            _write_text_atomic(legacy_target, text)
        return target
    except Exception:  # noqa: BLE001 - legacy dashboard fallback
        fallback = (
            "<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
            "<title>VF Studio — Dashboard</title></head><body>"
            f"{banner}<h1>VF Studio — Dashboard do projeto</h1>"
            "</body></html>\n"
        )
        _write_text_atomic(legacy_target, fallback)
        return legacy_target


def _collect_legacy_attributions(
    validation_maps: Sequence[Mapping[str, Any]],
    vault_info: Mapping[str, Any],
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str, str, str]] = set()

    def _add(entry: Mapping[str, Any]) -> None:
        raw_path = str(entry.get("path") or entry.get("file_path") or "")
        asset_id = str(entry.get("asset_id") or entry.get("id") or "")
        creator = str(entry.get("creator") or "VideoFlow Studio")
        license_name = str(entry.get("license") or "local_curated")
        license_version = str(entry.get("license_version") or "")
        provider = str(entry.get("provider") or "vf_vault")
        source_url = str(entry.get("source_url") or "")
        key = (raw_path, asset_id, license_name, creator)
        if key in seen:
            return
        seen.add(key)
        rows.append(
            {
                "path": raw_path,
                "asset_id": asset_id,
                "creator": creator,
                "license": license_name,
                "license_version": license_version,
                "provider": provider,
                "source_url": source_url,
            }
        )

    for mapping in validation_maps:
        if not isinstance(mapping, Mapping):
            continue
        for value in mapping.values():
            if not isinstance(value, Mapping):
                continue
            raw_attr = value.get("attributions")
            if isinstance(raw_attr, list):
                for item in raw_attr:
                    if isinstance(item, Mapping):
                        _add(item)
    if not rows:
        for key in (
            "videos",
            "images",
            "sfx_items",
            "music_items",
            "music_beds",
        ):
            raw_list = vault_info.get(key)
            if isinstance(raw_list, list):
                for item in raw_list:
                    if isinstance(item, Mapping):
                        _add(item)
                        if len(rows) >= 12:
                            break
            if len(rows) >= 12:
                break
    return rows


def _write_credits_markdown(path: Path, rows: Sequence[Mapping[str, str]]) -> Path:
    lines = [
        "# Créditos — Showcase VideoFlow",
        "",
        "Gerado a partir dos manifestos/validações do showcase "
        "(creator/license/license_version/source_url por asset).",
        "",
    ]
    if not rows:
        lines.append("_Nenhum asset registrado nos manifestos._")
        lines.append("")
    else:
        lines.extend(
            [
                "| Arquivo | Asset | Criador | Licença | Versão | Provedor | Fonte |",
                "|---|---|---|---|---|---|---|",
            ]
        )

        def _cell(value: Any) -> str:
            return str(value or "").replace("|", "\\|").replace("\n", " ")

        for row in rows:
            source = str(row.get("source_url") or "")
            source_cell = f"[{_cell(source)}]({source})" if source else "—"
            filename = Path(str(row.get("path") or "")).name or "—"
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"`{_cell(filename)}`",
                        _cell(row.get("asset_id")),
                        _cell(row.get("creator")),
                        _cell(row.get("license")),
                        _cell(row.get("license_version")),
                        _cell(row.get("provider")),
                        source_cell,
                    ]
                )
                + " |"
            )
        lines.append("")
    return _write_text_atomic(path, "\n".join(lines))


def _copy_review_and_motion_artifacts(
    *,
    showcase_out: Path,
    engine_name: str,
    engines: Mapping[str, Mapping[str, Any]],
    warnings_out: list[str],
) -> dict[str, str]:
    primary = engines.get(engine_name)
    engine_out: Path | None = None
    if isinstance(primary, Mapping):
        raw_dir = str(primary.get("output_dir") or "").strip()
        if raw_dir:
            candidate = Path(raw_dir).expanduser()
            if candidate.is_dir():
                engine_out = candidate
    if engine_out is None:
        candidate = _engine_output_dir(showcase_out, engine_name)
        if candidate.is_dir():
            engine_out = candidate
    reviews_dir = showcase_out / "_dados" / "revisao"
    reviews_dir.mkdir(parents=True, exist_ok=True)
    paths: dict[str, str] = {}
    for review_name, label in (
        ("review_broll.html", "Revisão de B-roll"),
        ("review_audio.html", "Revisão de áudio"),
        ("review_motion.html", "Revisão de motion"),
    ):
        source: Path | None = None
        if engine_out is not None:
            for candidate in (
                engine_out / "_dados" / "revisao" / review_name,
                engine_out / "revisao" / review_name,
                engine_out / review_name,
            ):
                if candidate.is_file():
                    source = candidate
                    break
        target = reviews_dir / review_name
        if source is not None:
            shutil.copyfile(source, target)
        else:
            _write_text_atomic(
                target,
                "<!doctype html><html lang=\"pt-BR\"><head><meta charset=\"utf-8\">"
                f"<title>{_escape(label)}</title></head><body>"
                f"<h1>{_escape(label)}</h1>"
                "<p>Artefato ausente nesta execução; consulte os manifestos do job.</p>"
                "</body></html>\n",
            )
            warning = f"review_artifact_missing:{review_name}"
            if warning not in warnings_out:
                warnings_out.append(warning)
        paths[review_name] = str(target.resolve())
    if engine_out is None:
        engine_out = _engine_output_dir(showcase_out, engine_name)
    motion_source: Path | None = None
    for candidate in (
        engine_out / "_dados" / "state" / "motion_apply_result.json",
        engine_out / "motion_apply_result.json",
    ):
        if candidate.is_file():
            motion_source = candidate
            break
    motion_target = engine_out / "_dados" / "state" / "motion_apply_result.json"
    motion_target.parent.mkdir(parents=True, exist_ok=True)
    if (
        motion_source is not None
        and motion_source.resolve() != motion_target.resolve()
    ):
        shutil.copyfile(motion_source, motion_target)
    elif motion_source is None:
        _write_json_atomic(
            motion_target,
            {
                "schema_version": 1,
                "ok": False,
                "status": "missing",
                "items_status": {},
                "warnings": ["motion_apply_result_missing"],
            },
        )
        warning = "motion_apply_result_missing"
        if warning not in warnings_out:
            warnings_out.append(warning)
    (showcase_out / "_dados" / "state" / "motion_apply_result.json").unlink(
        missing_ok=True
    )
    paths["motion_apply_result.json"] = str(motion_target.resolve())
    return paths


def _write_thumbnail_artifacts(
    *,
    a_roll: Path,
    showcase_out: Path,
    primary_job_path: Path | None,
    warnings_out: list[str],
) -> dict[str, Any]:
    reports_dir = showcase_out / "_dados" / "relatorios"
    thumbs_dir = reports_dir / "thumbnails"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    error_code = ""
    try:
        result = extract_thumbnail_candidates(
            Path(a_roll),
            showcase_out,
            job_state_path=primary_job_path,
            count=5,
        )
    except Exception as exc:  # noqa: BLE001 - thumbnails are best effort
        result = {"ok": False, "error_code": type(exc).__name__}
    if isinstance(result, Mapping) and result.get("ok") is True:
        sheet_path = Path(str(result.get("sheet_path") or ""))
        if sheet_path.is_file():
            thumbnails = [
                str(Path(str(item)).resolve())
                for item in (result.get("thumbnails") or [])
                if str(item).strip() and Path(str(item)).is_file()
            ]
            return {
                "ok": True,
                "sheet_path": str(sheet_path.resolve()),
                "thumbnails": thumbnails,
                "fallback": False,
                "error_code": "",
            }
        error_code = "thumbnail_sheet_missing"
    elif isinstance(result, Mapping):
        error_code = str(result.get("error_code") or "thumbnail_failed")
    else:
        error_code = "thumbnail_failed"
    sheet_path = thumbs_dir / "thumbnails_sheet.png"
    try:
        fixtures._create_labeled_png(
            sheet_path,
            label="THUMBNAILS",
            subtitle=f"Fallback visual ({error_code})",
            background="#0f172a",
            accent="#38bdf8",
            shape="bars",
        )
    except Exception as exc:  # noqa: BLE001 - never break showcase
        warnings_out.append(
            f"thumbnail_sheet_failed:{error_code}:{type(exc).__name__}"
        )
        return {
            "ok": False,
            "sheet_path": "",
            "thumbnails": [],
            "fallback": True,
            "error_code": error_code,
        }
    warning = f"thumbnail_extraction_fallback:{error_code}"
    if warning not in warnings_out:
        warnings_out.append(warning)
    return {
        "ok": False,
        "sheet_path": str(sheet_path.resolve()),
        "thumbnails": [],
        "fallback": True,
        "error_code": error_code,
    }


def _write_qa_artifacts(
    *,
    showcase_out: Path,
    kdenlive_dir: Path,
    kdenlive_copies: Mapping[str, str],
    shorts_state: Mapping[str, str],
    short_jobs: Mapping[str, Any],
    primary_job_path: Path | None,
    warnings_out: list[str],
) -> dict[str, Any]:
    _ = kdenlive_dir
    try:
        melt = find_melt()
    except Exception:  # noqa: BLE001 - melt is optional
        melt = None
    if melt is None:
        warning = "qa_contact_sheet_skipped:melt_not_found"
        if warning not in warnings_out:
            warnings_out.append(warning)
        return {
            "ok": False,
            "error_code": "melt_not_found",
            "long": "",
            "shorts": {},
        }
    def _run(target: Path, output_dir: Path, job: Path | None) -> str:
        if not target.is_file():
            return ""
        try:
            result = generate_qa_contact_sheet(
                target,
                output_dir,
                max_frames=8,
                timeout_sec=0.0,
                job_state_path=job,
                min_frames=6,
            )
        except Exception as exc:  # noqa: BLE001 - QA is best effort
            result = {"ok": False, "error_code": type(exc).__name__}
        if isinstance(result, Mapping) and result.get("ok") is True:
            sheet = str(result.get("qa_sheet_path") or "")
            return str(Path(sheet).resolve()) if sheet else ""
        code = (
            str(result.get("error_code") or "qa_sheet_failed")
            if isinstance(result, Mapping)
            else "qa_sheet_failed"
        )
        warning = f"qa_contact_sheet_skipped:{output_dir.name}:{code}"
        if warning not in warnings_out:
            warnings_out.append(warning)
        return ""

    long_published = ""
    for engine_name in ("vf_cut", "vf_decup"):
        published_name = next(
            (
                name
                for name, key in _PUBLISHED_KENLIVE_NAMES
                if key == engine_name
            ),
            "",
        )
        candidate = str(kdenlive_copies.get(published_name) or "")
        if candidate and Path(candidate).is_file():
            long_published = candidate
            break
    long_sheet = _run(
        Path(long_published) if long_published else Path(""),
        showcase_out,
        primary_job_path,
    )
    short_sheets: dict[str, str] = {}
    for key, job_raw in short_jobs.items():
        job_path = Path(str(job_raw)).expanduser() if str(job_raw).strip() else None
        if job_path is not None and not job_path.is_file():
            job_path = None
        target_raw = str(shorts_state.get(str(key)) or "")
        if not target_raw:
            published_name = next(
                (
                    name
                    for name, map_key in _LEGACY_PUBLISHED_KENLIVE_NAMES
                    if map_key == str(key)
                ),
                "",
            )
            if published_name:
                target_raw = str(kdenlive_copies.get(published_name) or "")
        target = Path(target_raw).expanduser() if target_raw else Path("")
        if not target.is_file():
            continue
        from vf_core.workspace import resolve_project_root

        if job_path is not None:
            output_dir = resolve_project_root(job_path)
        else:
            output_dir = showcase_out / "shorts" / "_projects" / str(key)
            try:
                resolved_parts = target.resolve().parts
                project_index = resolved_parts.index("_projects")
                if project_index + 1 < len(resolved_parts):
                    output_dir = Path(
                        *resolved_parts[: project_index + 2]
                    )
            except (OSError, ValueError):
                pass
        sheet = _run(target, output_dir, job_path)
        if sheet:
            short_sheets[str(key)] = sheet
    return {
        "ok": bool(long_sheet or short_sheets),
        "error_code": "",
        "long": long_sheet,
        "shorts": short_sheets,
    }


def _write_youtube_upload_md(
    showcase_out: Path,
    *,
    primary_job_path: Path | None,
    warnings_out: list[str],
) -> tuple[Path, Path]:
    reports_dir = showcase_out / "_dados" / "relatorios"
    reports_dir.mkdir(parents=True, exist_ok=True)
    legacy_target = reports_dir / "YOUTUBE_UPLOAD.md"
    root_target = showcase_out / "YOUTUBE_UPLOAD.md"
    generated_path: Path | None = None
    try:
        generated = build_youtube_upload_md(
            showcase_out,
            job_state_path=primary_job_path,
        )
        candidate = Path(generated)
        if candidate.is_file():
            generated_path = candidate
    except Exception as exc:  # noqa: BLE001 - fallback below
        warning = f"youtube_upload_fallback:{type(exc).__name__}"
        if warning not in warnings_out:
            warnings_out.append(warning)
    if generated_path is not None:
        text = generated_path.read_text(encoding="utf-8", errors="replace")
        _write_text_atomic(legacy_target, text)
        root_target.unlink(missing_ok=True)
        return legacy_target, legacy_target
    credits_path = reports_dir / "CREDITS.md"
    credits_text = (
        credits_path.read_text(encoding="utf-8", errors="replace").strip()
        if credits_path.is_file()
        else ""
    )
    lines = [
        "# Upload — YouTube",
        "",
        "## Capítulos",
        "",
        "- 00:00 Início",
        "",
        "## Créditos",
        "",
        credits_text or "_Créditos não disponíveis._",
        "",
        "## Resumo técnico",
        "",
        "- Projeto: `showcase_out`",
        "- Formato: Kdenlive (.kdenlive) — render via melt quando solicitado",
        "",
    ]
    content = "\n".join(lines)
    _write_text_atomic(legacy_target, content)
    root_target.unlink(missing_ok=True)
    return legacy_target, legacy_target


def _write_legacy_deliverables(
    *,
    showcase_out: Path,
    engines: Mapping[str, Mapping[str, Any]],
    kdenlive_dir: Path,
    kdenlive_copies: Mapping[str, str],
    published_validation: Mapping[str, Any],
    shorts_validation: Mapping[str, Any],
    style_validation: Mapping[str, Any] | None = None,
    shorts_state: Mapping[str, str],
    short_jobs: Mapping[str, Any],
    vault_info: Mapping[str, Any],
    a_roll: Path,
    primary_job_path: Path | None,
    warnings_out: list[str],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    reports_dir = showcase_out / "_dados" / "relatorios"
    reports_dir.mkdir(parents=True, exist_ok=True)
    validation_maps: list[Mapping[str, Any]] = []
    if isinstance(published_validation, Mapping):
        validation_maps.append(published_validation)
    if isinstance(shorts_validation, Mapping):
        validation_maps.append(shorts_validation)
    if isinstance(style_validation, Mapping):
        validation_maps.append(style_validation)
    attributions = _collect_legacy_attributions(
        validation_maps,
        vault_info,
    )
    credits_legacy = _write_credits_markdown(
        reports_dir / "CREDITS.md",
        attributions,
    )
    (showcase_out / "CREDITS.md").unlink(missing_ok=True)
    credits_root = credits_legacy
    primary_engine = next(
        (
            engine
            for engine in ("vf_cut", "vf_decup")
            if (engines.get(engine) or {}).get("ok") is True
        ),
        "vf_cut",
    )
    review_paths = _copy_review_and_motion_artifacts(
        showcase_out=showcase_out,
        engine_name=primary_engine,
        engines=engines,
        warnings_out=warnings_out,
    )
    thumbnail_info = _write_thumbnail_artifacts(
        a_roll=a_roll,
        showcase_out=showcase_out,
        primary_job_path=primary_job_path,
        warnings_out=warnings_out,
    )
    qa_info = _write_qa_artifacts(
        showcase_out=showcase_out,
        kdenlive_dir=kdenlive_dir,
        kdenlive_copies=kdenlive_copies,
        shorts_state=shorts_state,
        short_jobs=short_jobs,
        primary_job_path=primary_job_path,
        warnings_out=warnings_out,
    )
    youtube_legacy, youtube_root = _write_youtube_upload_md(
        showcase_out,
        primary_job_path=primary_job_path,
        warnings_out=warnings_out,
    )
    paths: dict[str, Any] = {
        "credits": str(credits_legacy.resolve()),
        "credits_legacy": str(credits_legacy.resolve()),
        "credits_root": str(credits_root.resolve()),
        "review_broll": review_paths.get("review_broll.html", ""),
        "review_audio": review_paths.get("review_audio.html", ""),
        "review_motion": review_paths.get("review_motion.html", ""),
        "motion_apply_result": review_paths.get(
            "motion_apply_result.json",
            "",
        ),
        "thumbnails_sheet": str(thumbnail_info.get("sheet_path") or ""),
        "thumbnails": list(thumbnail_info.get("thumbnails") or []),
        "thumbnail_fallback": bool(thumbnail_info.get("fallback", False)),
        "qa_contact_sheet": str(qa_info.get("long") or ""),
        "qa_sheets": dict(qa_info.get("shorts") or {}),
        "qa_sheet_error_code": str(qa_info.get("error_code") or ""),
        "youtube_upload": str(youtube_legacy.resolve()),
        "youtube_upload_legacy": str(youtube_legacy.resolve()),
        "youtube_upload_root": str(youtube_root.resolve()),
    }
    return paths, attributions


def _showcase_project_validation(
    project_dir: Path,
    fallback: Mapping[str, Any],
) -> dict[str, Any]:
    report_path = (
        project_dir / "_dados" / "relatorios" / "final_validation_report.json"
    )
    if report_path.is_file():
        try:
            payload = json.loads(report_path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, json.JSONDecodeError):
            payload = None
        if isinstance(payload, dict) and "ok" in payload:
            return payload
    return dict(fallback)


def _sync_showcase_run_summaries(
    showcase_out: Path,
    validation_payload: Mapping[str, Any],
) -> list[str]:
    """Sync each subproject run_summary with its own final validation report."""
    from vf_orchestrator.models import StudioRunReport
    from vf_orchestrator.runner import refresh_run_summary

    known_dirs: list[Path] = [
        showcase_out / key
        for key in (
            "vf_cut",
            "vf_decup",
            *[str(entry["key"]) for entry in _STYLE_LONG_PROJECTS],
        )
    ]
    project_dirs: list[Path] = [
        project_dir
        for project_dir in known_dirs
        if (project_dir / "run_summary.json").is_file()
    ]
    known_resolved = {path.resolve() for path in project_dirs}
    for summary_candidate in sorted(showcase_out.rglob("run_summary.json")):
        project_dir = summary_candidate.parent
        try:
            resolved = project_dir.resolve()
        except OSError:
            resolved = project_dir
        if resolved in known_resolved:
            continue
        if not (
            project_dir
            / "_dados"
            / "relatorios"
            / "final_validation_report.json"
        ).is_file():
            continue
        known_resolved.add(resolved)
        project_dirs.append(project_dir)
    updated: list[str] = []
    for project_dir in project_dirs:
        summary_path = project_dir / "run_summary.json"
        if not summary_path.is_file():
            continue
        try:
            existing_payload = json.loads(
                summary_path.read_text(encoding="utf-8-sig")
            )
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(existing_payload, dict):
            continue
        project_validation = _showcase_project_validation(
            project_dir,
            validation_payload,
        )
        validation_ok = project_validation.get("ok") is True
        raw_errors = project_validation.get("errors")
        validation_errors = (
            [str(item) for item in raw_errors if str(item).strip()]
            if isinstance(raw_errors, list)
            else []
        )
        refreshed_path = ""
        try:
            existing_artifacts = (
                existing_payload.get("artifacts")
                if isinstance(existing_payload.get("artifacts"), Mapping)
                else {}
            )
            timings = existing_payload.get("timings_sec")
            timing_payload = (
                {
                    str(name): float(value)
                    for name, value in timings.items()
                    if isinstance(value, (int, float))
                    and not isinstance(value, bool)
                }
                if isinstance(timings, Mapping)
                else {}
            )
            warnings = existing_payload.get("warnings")
            stages_reused = existing_payload.get("stages_reused")
            stages_executed = existing_payload.get("stages_executed")
            artifacts_for_run = dict(existing_artifacts)
            if (
                artifacts_for_run.get("preview_mp4_path")
                and not artifacts_for_run.get("preview_mp4")
            ):
                artifacts_for_run["preview_mp4"] = artifacts_for_run.get(
                    "preview_mp4_path"
                )
            existing_ok = bool(existing_payload.get("ok", True))
            existing_errors: list[dict[str, Any]] = []
            if not existing_ok:
                failed_stage = str(
                    existing_payload.get("failed_stage") or ""
                )
                error_code = str(
                    existing_payload.get("error_code") or "failed"
                )
                existing_errors.append(
                    {
                        "stage": failed_stage or "finalize",
                        "code": error_code,
                        "message": error_code,
                    }
                )
            report = StudioRunReport(
                ok=existing_ok,
                errors=existing_errors,
                mode=str(existing_payload.get("mode") or ""),
                recipe_slug=str(existing_payload.get("recipe") or ""),
                decup_engine=str(
                    existing_payload.get("decup_engine") or "vf_cut"
                ),
                decup_profile=str(
                    existing_payload.get("decup_profile") or "balanced"
                ),
                aspect_preset=str(
                    existing_payload.get("aspect_preset")
                    or "landscape_16_9"
                ),
                output_dir=str(project_dir.resolve()),
                elapsed_sec=float(timing_payload.get("total", 0.0)),
                timings_sec=timing_payload,
                warnings=(
                    [str(item) for item in warnings]
                    if isinstance(warnings, list)
                    else []
                ),
                stages_reused=(
                    [str(item) for item in stages_reused]
                    if isinstance(stages_reused, list)
                    else []
                ),
                stages_executed=(
                    [str(item) for item in stages_executed]
                    if isinstance(stages_executed, list)
                    else []
                ),
                artifacts=artifacts_for_run,
                final_kdenlive_path=str(
                    existing_artifacts.get("kdenlive_path") or ""
                ),
                dashboard_path=str(
                    existing_artifacts.get("dashboard_path") or ""
                ),
                qa_sheet_path=str(
                    existing_artifacts.get("qa_contact_sheet_path") or ""
                ),
                run_summary_path=str(summary_path.resolve()),
                validation=dict(project_validation),
            )
            refreshed_path = refresh_run_summary(report)
        except Exception:  # noqa: BLE001 - fallback keeps fail-closed sync
            refreshed_path = ""
        if refreshed_path:
            updated.append(str(Path(refreshed_path).resolve()))
            continue
        existing_payload["validation_ok"] = validation_ok
        existing_payload["validation_errors"] = list(validation_errors)
        _write_json_atomic(summary_path, existing_payload)
        updated.append(str(summary_path.resolve()))
    return updated


def _write_final_validation_report(
    *,
    showcase_out: Path,
    kdenlive_dir: Path,
    published_validation: Mapping[str, Any],
    shorts_validation: Mapping[str, Any],
    style_validation: Mapping[str, Any] | None = None,
    attributions: Sequence[Mapping[str, str]],
    credits_path: str,
    errors: Sequence[str],
    warnings: Sequence[str],
    missing_effects: Sequence[str],
    pipeline_ok: bool,
    all_gates_passed: bool,
    composite_status: str,
    golden_failure_reasons: Mapping[str, Any] | None = None,
    retention_pacing: Mapping[str, Any] | None = None,
    verify_passed: Mapping[str, Any] | None = None,
    decup_best_effort: Mapping[str, Any] | None = None,
    golden_passed: Mapping[str, Any] | None = None,
    allow_golden_alert: bool = False,
) -> tuple[Path, Path, dict[str, Any]]:
    reports_dir = showcase_out / "_dados" / "relatorios"
    reports_dir.mkdir(parents=True, exist_ok=True)
    editorial: dict[str, Any] = {
        "motion_alpha_ok": True,
        "motion_missing_alpha": [],
        "v3_v4_graphic_overlaps": [],
        "cross_stage_duplicate_sources": [],
        "short_letterbox_crop_detected": False,
        "short_double_crop_detected": False,
    }
    all_validations: list[Mapping[str, Any]] = []
    for mapping in (published_validation, shorts_validation, style_validation):
        if not isinstance(mapping, Mapping):
            continue
        for value in mapping.values():
            if isinstance(value, Mapping):
                all_validations.append(value)
    for validation in all_validations:
        checks = validation.get("editorial_checks")
        if not isinstance(checks, Mapping):
            continue
        for raw_key, raw_value in checks.items():
            key = str(raw_key)
            if isinstance(raw_value, bool):
                if key not in editorial:
                    editorial[key] = raw_value
                elif key.endswith("_ok"):
                    editorial[key] = bool(editorial[key]) and raw_value
                elif key.endswith("detected"):
                    editorial[key] = bool(editorial[key]) or raw_value
                else:
                    editorial[key] = raw_value
            elif isinstance(raw_value, list):
                existing = editorial.get(key)
                merged = list(existing) if isinstance(existing, list) else []
                for item in raw_value:
                    if item not in merged:
                        merged.append(item)
                editorial[key] = merged
            elif key not in editorial:
                editorial[key] = raw_value
    incomplete: list[Any] = []
    for validation in all_validations:
        raw_incomplete = validation.get("incomplete_attributions")
        if isinstance(raw_incomplete, list):
            for item in raw_incomplete:
                if item not in incomplete:
                    incomplete.append(item)
    attributions_complete = bool(
        not incomplete
        and all(
            validation.get("attributions_complete", True) is not False
            for validation in all_validations
        )
    )
    ok = bool(pipeline_ok and all_gates_passed)
    validation_errors = [
        str(item).strip()
        for item in errors
        if str(item).strip()
    ]
    if ok and validation_errors:
        ok = False
    if not ok:
        for engine_name in ("vf_cut", "vf_decup"):
            if (
                isinstance(verify_passed, Mapping)
                and verify_passed.get(engine_name) is False
                and not (
                    isinstance(decup_best_effort, Mapping)
                    and decup_best_effort.get(engine_name) is True
                )
            ):
                reason = f"verify_passed_false:{engine_name}"
                if reason not in validation_errors:
                    validation_errors.append(reason)
        if not all_gates_passed and isinstance(
            golden_failure_reasons, Mapping
        ):
            golden_map = (
                golden_passed
                if isinstance(golden_passed, Mapping)
                else {}
            )
            for engine_name, raw_reason in golden_failure_reasons.items():
                if golden_map.get(engine_name) is True:
                    continue
                if golden_map.get(engine_name) is None and not raw_reason:
                    continue
                reasons = (
                    [str(item) for item in raw_reason]
                    if isinstance(raw_reason, (list, tuple))
                    else [str(raw_reason)]
                )
                reasons = [item for item in reasons if item.strip()]
                if not reasons:
                    reasons = ["golden_failed"]
                for reason in reasons:
                    item = f"golden_passed_false:{engine_name}:{reason}"
                    if item not in validation_errors:
                        validation_errors.append(item)
        if not validation_errors:
            for engine_name, validation in (
                published_validation.items()
                if isinstance(published_validation, Mapping)
                else ()
            ):
                if (
                    isinstance(validation, Mapping)
                    and validation.get("ok") is False
                ):
                    reason = f"long_validation_failed:{engine_name}"
                    if reason not in validation_errors:
                        validation_errors.append(reason)
            for key, validation in (
                shorts_validation.items()
                if isinstance(shorts_validation, Mapping)
                else ()
            ):
                if (
                    isinstance(validation, Mapping)
                    and validation.get("ok") is False
                ):
                    reason = f"shorts_validation_failed:{key}"
                    if reason not in validation_errors:
                        validation_errors.append(reason)
        if not validation_errors:
            for effect in missing_effects:
                text_effect = str(effect).strip()
                if text_effect and f"missing_effect:{text_effect}" not in validation_errors:
                    validation_errors.append(f"missing_effect:{text_effect}")
        if not validation_errors:
            validation_errors.append("final_validation_failed")
    validation_errors = list(dict.fromkeys(validation_errors))
    payload: dict[str, Any] = {
        "schema_version": 1,
        "ok": ok,
        "ok_with_golden_alert": bool(
            allow_golden_alert
            and pipeline_ok
            and not all_gates_passed
            and composite_status == "PASS_COM_ALERTA_GOLDEN"
        ),
        "pipeline_ok": bool(pipeline_ok),
        "all_gates_passed": bool(all_gates_passed),
        "composite_status": composite_status,
        "retention_pacing": dict(retention_pacing or {}),
        "broll_sources_used": dict(
            (retention_pacing or {}).get("broll_sources_used") or {}
        ),
        "offline": bool((retention_pacing or {}).get("offline")),
        "golden_failure_reasons": {
            str(key): [
                str(item)
                for item in value
            ] if isinstance(value, (list, tuple)) else [str(value)]
            for key, value in (
                (golden_failure_reasons or {}).items()
            )
        },
        "kdenlive_dir": str(kdenlive_dir.resolve()),
        "attributions_complete": attributions_complete,
        "incomplete_attributions": incomplete,
        "attributions": [dict(row) for row in attributions],
        "editorial_checks": editorial,
        "v3_v4_graphic_overlaps": editorial.get(
            "v3_v4_graphic_overlaps",
            [],
        ),
        "cross_stage_duplicate_sources": editorial.get(
            "cross_stage_duplicate_sources",
            [],
        ),
        "engines": {
            str(key): value
            for key, value in (
                published_validation.items()
                if isinstance(published_validation, Mapping)
                else ()
            )
        },
        "shorts": {
            str(key): value
            for key, value in (
                shorts_validation.items()
                if isinstance(shorts_validation, Mapping)
                else ()
            )
        },
        "style_projects": {
            str(key): value
            for key, value in (
                style_validation.items()
                if isinstance(style_validation, Mapping)
                else ()
            )
        },
        "errors": validation_errors,
        "warnings": sorted(
            dict.fromkeys(_dedupe_showcase_warnings(warnings))
        ),
        "missing_effects": list(missing_effects),
        "credits_path": str(Path(credits_path).resolve()) if credits_path else "",
    }
    legacy_target = reports_dir / "final_validation_report.json"
    root_target = showcase_out / "final_validation_report.json"
    payload["report_path"] = str(legacy_target.resolve())
    _write_json_atomic(legacy_target, payload)
    root_target.unlink(missing_ok=True)
    return legacy_target, legacy_target, payload


def _generate_synthetic_only_video(
    target: Path,
    *,
    duration_sec: float = 6.0,
) -> Path:
    """Create a deterministic short synthetic video with spoken audio."""
    ffmpeg = fixtures._require_tool("ffmpeg")
    work_dir = Path(tempfile.mkdtemp(prefix="vf_showcase_synth_work_"))
    try:
        speech_wav = fixtures._generate_speech_wav(
            ffmpeg,
            work_dir / "speech.wav",
            work_dir,
        )
        dest = Path(target)
        dest.parent.mkdir(parents=True, exist_ok=True)
        fixtures._run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                (
                    f"testsrc2=size={fixtures.BROLL_WIDTH}x{fixtures.BROLL_HEIGHT}"
                    f":rate=30:duration={float(duration_sec):.3f}"
                ),
                "-i",
                str(speech_wav),
                "-t",
                f"{float(duration_sec):.3f}",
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
                str(fixtures.SAMPLE_RATE),
                "-ac",
                "2",
                str(dest),
            ],
            timeout=120.0,
        )
        return dest
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def _timing_cache_stats(
    summaries: Sequence[Mapping[str, Any]],
    artifact_stats: Mapping[str, Any],
) -> dict[str, Any]:
    """Aggregate cache hit/miss counters from run summaries and artifact cache."""
    buckets: dict[str, dict[str, int]] = {}

    def _add(bucket: str, hits: Any, misses: Any) -> None:
        def _int(value: Any) -> int:
            if isinstance(value, bool):
                return 0
            if isinstance(value, (int, float)):
                return max(0, int(value))
            return 0

        entry = buckets.setdefault(
            str(bucket),
            {"hits": 0, "misses": 0},
        )
        entry["hits"] += _int(hits)
        entry["misses"] += _int(misses)

    for summary in summaries:
        if not isinstance(summary, Mapping):
            continue
        candidates: list[Any] = []
        pipeline = summary.get("pipeline_report")
        if isinstance(pipeline, Mapping):
            artifacts = pipeline.get("artifacts")
            if isinstance(artifacts, Mapping):
                candidates.append(artifacts.get("cache_stats"))
            candidates.append(pipeline.get("cache_stats"))
        candidates.append(summary.get("cache_stats"))
        for raw in candidates:
            if not isinstance(raw, Mapping):
                continue
            for bucket_name, values in raw.items():
                if not isinstance(values, Mapping):
                    continue
                _add(
                    str(bucket_name),
                    values.get("hits"),
                    values.get("misses"),
                )
    if isinstance(artifact_stats, Mapping):
        _add(
            "artifact_cache",
            artifact_stats.get("hits"),
            artifact_stats.get("misses"),
        )
    hits = sum(int(item["hits"]) for item in buckets.values())
    misses = sum(int(item["misses"]) for item in buckets.values())
    total = hits + misses
    return {
        "buckets": buckets,
        "hits": hits,
        "misses": misses,
        "total": total,
        "hit_rate": round(hits / total, 4) if total else 0.0,
    }


def _validate_synthetic_only_smoke(
    temp_root: Path,
    *,
    workspace: Path,
) -> dict[str, Any]:
    """Validate 6 s synthetic video + fixtures + vault + explicit plan."""
    from vf_core import VaultEnumCatalog, validate_edit_plan
    from vf_core.ffmpeg import probe_media
    from vf_core.recipe_spec import load_recipe_spec

    synthetic_video = temp_root / "synthetic_6s.mp4"
    if not synthetic_video.is_file():
        _generate_synthetic_only_video(synthetic_video, duration_sec=6.0)
    video_probe = probe_media(synthetic_video)
    video_duration = float(video_probe.duration_sec)
    if video_duration < 5.3:
        raise ShowcaseError(
            "synthetic_only_video_too_short",
            f"{video_duration:.3f}s",
        )
    if not video_probe.has_audio:
        raise ShowcaseError(
            "synthetic_only_video_missing_audio",
            str(synthetic_video),
        )
    fixture_result = fixtures.generate_fixtures(
        temp_root,
        synthetic=True,
        force=True,
        seed_vault=True,
        workspace_root=workspace,
        duration_hint=6.0,
    )
    vault_info = fixture_result.get("vault")
    if not isinstance(vault_info, Mapping):
        raise ShowcaseError("synthetic_only_vault_missing", "vault_info")
    vault_enum = VaultEnumCatalog.model_validate(vault_info["catalog"])
    recipe = load_recipe_spec(workspace / "recipes" / f"{RECIPE_SLUG}.md")
    plan = fixtures.build_showcase_edit_plan(
        edited_duration_sec=6.0,
        recipe=recipe,
        vault_enum=vault_enum,
        vault_info=dict(vault_info),
        recipe_slug=RECIPE_SLUG,
        screenshot_path=str(Path(fixture_result["media"]["site_screenshot"])),
    )
    violations = validate_edit_plan(plan, recipe, vault_enum, 6.0)
    if violations:
        detail = "; ".join(
            f"{item.code}@{item.field_path}"
            for item in violations[:8]
        )
        raise ShowcaseError("synthetic_only_plan_invalid", detail)
    return {
        "ok": True,
        "synthetic_only": True,
        "allow_synthetic_broll": True,
        "video": str(synthetic_video),
        "video_duration_sec": round(video_duration, 3),
        "video_has_audio": bool(video_probe.has_audio),
        "fixture_manifest_path": str(
            Path(fixture_result.get("manifest_path") or "")
        ),
        "vault_data_dir": str(fixture_result.get("vault_data_dir") or ""),
        "plan_valid": True,
        "brolls": len(plan.brolls),
        "mographs": len(plan.mographs),
        "sfx": len(plan.sfx),
        "music": len(plan.music),
        "warnings": [],
        "errors": [],
    }


def run_synthetic_only_smoke(
    *,
    workspace_root: Path | str | None = None,
    auto_approve_clean: bool = True,
    min_free_gb: float | None = None,
) -> dict[str, Any]:
    """Generate a 6 s synthetic video in <tmp> and run the showcase smoke."""
    effective_min_free_gb = (
        _validate_min_free_gb(min_free_gb)
        if min_free_gb is not None
        else _SHOWCASE_MIN_FREE_GB_SYNTHETIC
    )
    temp_root = Path(tempfile.mkdtemp(prefix="vf_showcase_synthetic_"))
    try:
        _preflight_showcase_environment(
            temp_root,
            min_free_gb=effective_min_free_gb,
        )
        _generate_synthetic_only_video(
            temp_root / "synthetic_6s.mp4",
            duration_sec=6.0,
        )
        return run_showcase(
            temp_root,
            synthetic=True,
            workspace_root=workspace_root,
            auto_approve_clean=auto_approve_clean,
            synthetic_only=True,
            allow_synthetic_broll=True,
            min_free_gb=effective_min_free_gb,
        )
    finally:
        shutil.rmtree(temp_root, ignore_errors=True)


_ORIGINAL_RUN_ENGINE = _run_engine
_ORIGINAL_RUN_WORKER_JSON = _run_worker_json


def run_showcase(
    target_dir: Path | str,
    *,
    synthetic: bool = False,
    workspace_root: Path | str | None = None,
    auto_approve_clean: bool = True,
    decup_cache_dir: Path | str | None = None,
    keep_out: bool = False,
    cut_job_state: Path | str | None = None,
    decup_job_state: Path | str | None = None,
    no_broll_source: bool = False,
    resume_review: bool = False,
    cut_review_patch: Path | str | None = None,
    decup_review_patch: Path | str | None = None,
    synthetic_only: bool = False,
    offline: bool = False,
    allow_golden_alert: bool = False,
    allow_synthetic_broll: bool = False,
    resume: bool = False,
    min_free_gb: float | None = None,
) -> dict[str, Any]:
    """Run the full dual showcase and write ``showcase_out/showcase_report.json``."""
    from vf_core.env import load_workspace_env
    from vf_core.golden_benchmark import (
        compute_composite_status,
        golden_from_value,
    )
    from vf_core.recipe_spec import load_recipe_spec

    requested_min_free_gb = (
        _validate_min_free_gb(min_free_gb)
        if min_free_gb is not None
        else None
    )
    workspace = (
        Path(workspace_root).expanduser().resolve()
        if workspace_root is not None
        else ROOT
    )
    load_workspace_env()
    target = Path(target_dir).expanduser()
    if not target.is_absolute():
        target = (Path.cwd() / target).resolve()
    target.mkdir(parents=True, exist_ok=True)
    if synthetic_only:
        effective_min_free_gb = (
            requested_min_free_gb
            if requested_min_free_gb is not None
            else _SHOWCASE_MIN_FREE_GB_SYNTHETIC
        )
        _preflight_showcase_environment(
            target,
            min_free_gb=effective_min_free_gb,
        )
        return _validate_synthetic_only_smoke(target, workspace=workspace)
    user_video = None if synthetic else _find_user_video(target)
    use_synthetic = synthetic or user_video is None
    effective_min_free_gb = (
        requested_min_free_gb
        if requested_min_free_gb is not None
        else (
            _SHOWCASE_MIN_FREE_GB_SYNTHETIC
            if use_synthetic
            else _SHOWCASE_MIN_FREE_GB_REAL
        )
    )
    _preflight_showcase_environment(
        target,
        min_free_gb=effective_min_free_gb,
    )
    from vf_core.artifact_cache import (
        get_artifact_cache_stats,
        reset_artifact_cache_stats,
    )

    _run_started = time.perf_counter()
    timings_sec: dict[str, float] = {}
    reset_artifact_cache_stats()

    def _validated_job_state(
        raw: Path | str | None,
        label: str,
    ) -> Path | None:
        if raw is None or not str(raw).strip():
            return None
        path = Path(str(raw)).expanduser()
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        else:
            path = path.resolve()
        if not path.is_file():
            raise ShowcaseError(
                "file_not_found",
                f"{label} não encontrado: {path}",
            )
        return path

    cut_job_path = _validated_job_state(cut_job_state, "cut_job_state")
    decup_job_path = _validated_job_state(decup_job_state, "decup_job_state")
    showcase_out = target / "showcase_out"
    _check_showcase_dir_lock(showcase_out)
    review_patches = _resolve_review_patches(
        showcase_out=showcase_out,
        resume_review=bool(resume_review),
        cut_review_patch=cut_review_patch,
        decup_review_patch=decup_review_patch,
    )
    cache_raw: Path | str | None
    if decup_cache_dir is not None and str(decup_cache_dir).strip():
        cache_raw = decup_cache_dir
    else:
        env_cache = os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
        cache_raw = (
            env_cache
            if env_cache
            else showcase_out / "_decup_cache"
        )
    cache_dir = Path(str(cache_raw)).expanduser()
    if not cache_dir.is_absolute():
        cache_dir = (Path.cwd() / cache_dir).resolve()
    else:
        cache_dir = cache_dir.resolve()
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_mode = (
        "explicit"
        if decup_cache_dir is not None and str(decup_cache_dir).strip()
        else (
            "env"
            if os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR", "").strip()
            else "default"
        )
    )

    effective_allow_synthetic_broll = bool(
        allow_synthetic_broll or synthetic_only or use_synthetic
    )
    _fixture_started = time.perf_counter()
    fixture_result = fixtures.generate_fixtures(
        target,
        synthetic=use_synthetic,
        force=False,
        seed_vault=True,
        workspace_root=workspace,
    )
    timings_sec["fixtures"] = round(time.perf_counter() - _fixture_started, 3)
    media = fixture_result["media"]
    vault_info = fixture_result["vault"]
    vault_data_dir = Path(fixture_result["vault_data_dir"])
    if effective_allow_synthetic_broll:
        vault_info = _seed_showcase_vault_diversity(
            workspace=workspace,
            vault_data_dir=vault_data_dir,
            vault_info=dict(vault_info) if isinstance(vault_info, Mapping) else {},
        )
        fixture_result["vault"] = vault_info
    a_roll = (
        Path(media["a_roll"])
        if use_synthetic
        else Path(user_video)  # type: ignore[arg-type]
    ).resolve()
    b_roll_source = Path(media["b_roll_source"]).resolve()
    stem = a_roll.stem or "showcase_video"
    expected_fingerprint = ""
    try:
        from vf_core.video_cache import compute_video_fingerprint

        if a_roll.is_file():
            expected_fingerprint = compute_video_fingerprint(a_roll)
    except Exception:  # noqa: BLE001 - best effort cache/resume match
        expected_fingerprint = ""
    if cut_job_path is None and not resume:
        cut_job_path = _auto_detect_revised_job_state(
            roots=[showcase_out, cache_dir],
            engine="vf_cut",
            a_roll=a_roll,
            expected_fingerprint=expected_fingerprint,
        )
    if decup_job_path is None and not resume:
        decup_job_path = _auto_detect_revised_job_state(
            roots=[showcase_out, cache_dir],
            engine="vf_decup",
            a_roll=a_roll,
            expected_fingerprint=expected_fingerprint,
        )
    preserved_dirs: set[str] = set()
    if cut_job_path is not None or decup_job_path is not None:
        try:
            from vf_core.workspace import resolve_project_root

            for engine_name, job_ref in (
                ("vf_cut", cut_job_path),
                ("vf_decup", decup_job_path),
            ):
                if job_ref is None:
                    continue
                project_root = resolve_project_root(job_ref).resolve()
                engine_dir = _engine_output_dir(showcase_out, engine_name).resolve()
                if project_root == engine_dir or engine_dir in project_root.parents:
                    preserved_dirs.add(engine_name)
        except Exception:  # noqa: BLE001 - best-effort cleanup guard
            preserved_dirs.clear()
    protected_job_paths = [
        path
        for path in (cut_job_path, decup_job_path)
        if path is not None
    ]
    if (showcase_out / "_cache").is_dir():
        preserved_dirs.add("_cache")
    _prepare_started = time.perf_counter()
    _clean_showcase_transients(
        showcase_out,
        resume=bool(resume),
        preserve_dirs=sorted(preserved_dirs),
        protected_paths=protected_job_paths,
    )
    timings_sec["prepare_output"] = round(
        time.perf_counter() - _prepare_started,
        3,
    )
    recipe_path = workspace / "recipes" / f"{RECIPE_SLUG}.md"
    recipe = load_recipe_spec(recipe_path)
    from vf_core.contracts import VaultEnumCatalog

    vault_enum = VaultEnumCatalog.model_validate(vault_info["catalog"])
    golden_path = target / "golden_reference.json"
    golden_model = None
    golden_mode = "auto_baseline"
    golden_source = ""
    if golden_path.is_file():
        try:
            loaded = golden_from_value(golden_path)
        except Exception as exc:  # noqa: BLE001 - fail-closed golden
            raise ShowcaseError("invalid_golden_reference", str(exc)) from exc
        golden_model = loaded
        golden_mode = "explicit_golden"
        golden_source = str(golden_path.resolve())
    elif use_synthetic:
        generated_golden = fixtures.build_golden_reference(a_roll.name)
        _write_json_atomic(
            golden_path,
            generated_golden.model_dump(mode="json"),
        )
        golden_model = generated_golden
        golden_mode = "explicit_golden"
        golden_source = str(golden_path.resolve())
    llm_configured = bool(
        str(os.environ.get("VF_LLM_BASE_URL", "")).strip()
        and str(os.environ.get("VF_LLM_MODEL", "")).strip()
    )
    planner_mode_used = "llm_api" if llm_configured else "explicit_plan"
    screenshot_path = (
        Path(tempfile.gettempdir()) / f"vf_showcase_site_{os.getpid()}.png"
    )
    shutil.copyfile(media["site_screenshot"], screenshot_path)
    engines: dict[str, dict[str, Any]] = {}
    engine_effects: dict[str, Any] = {}
    errors: list[str] = []
    error_details: list[dict[str, Any]] = []
    warnings: list[str] = []

    def _capture_exception(
        prefix: str,
        exc: BaseException,
        *,
        stage: str = "",
    ) -> dict[str, str]:
        structured = _structured_exception(exc, stage=stage)
        errors.append(_structured_error_text(prefix, structured))
        error_details.append(dict(structured))
        return structured

    prepared_media_dir = showcase_out / "_cache" / "prepared_media"
    prepared_media_dir.mkdir(parents=True, exist_ok=True)
    previous_cache_env = os.environ.get("VF_STUDIO_VIDEO_CACHE_DIR")
    os.environ["VF_STUDIO_VIDEO_CACHE_DIR"] = str(cache_dir)
    broll_pool_root = prepared_media_dir
    broll_shared_cache_dir = prepared_media_dir
    previous_broll_pool_env = os.environ.get("VF_STUDIO_MEDIA_POOL_DIR")
    os.environ["VF_STUDIO_MEDIA_POOL_DIR"] = str(broll_pool_root)
    previous_vf_broll_pool_env = os.environ.get("VF_BROLL_POOL_DIR")
    if not str(previous_vf_broll_pool_env or "").strip():
        os.environ["VF_BROLL_POOL_DIR"] = str(
            (Path.home() / ".vf-studio" / "pool").resolve()
        )
    previous_studio_cache_env = os.environ.get("VF_STUDIO_CACHE_DIR")
    os.environ["VF_STUDIO_CACHE_DIR"] = str(prepared_media_dir)
    previous_shared_cache_env = os.environ.get("VF_SHARED_CACHE_DIR")
    os.environ["VF_SHARED_CACHE_DIR"] = str(prepared_media_dir.resolve())
    for _prepared_subdir in (
        "prepared_broll",
        "prepared_motion",
        "prepared_audio",
    ):
        (prepared_media_dir / _prepared_subdir).mkdir(
            parents=True,
            exist_ok=True,
        )
    previous_mograph_cache_env = os.environ.get("VF_MOGRAPH_CACHE_DIR")
    mograph_cache_dir = prepared_media_dir / "prepared_motion"
    mograph_cache_dir.mkdir(parents=True, exist_ok=True)
    os.environ["VF_MOGRAPH_CACHE_DIR"] = str(mograph_cache_dir)
    previous_probe_env = os.environ.get("VF_PROBE_CACHE_DIR")
    probe_cache_dir = prepared_media_dir / "audio" / "probe_cache"
    probe_cache_dir.mkdir(parents=True, exist_ok=True)
    os.environ["VF_PROBE_CACHE_DIR"] = str(probe_cache_dir)
    cache_info = {
        "dir": str(cache_dir),
        "mode": cache_mode,
        "enabled": True,
        "env_var": "VF_STUDIO_VIDEO_CACHE_DIR",
        "prepared_media_dir": str(prepared_media_dir.resolve()),
        "shared_cache_dir": str(prepared_media_dir.resolve()),
        "prepared_motion_dir": str(mograph_cache_dir.resolve()),
    }
    shared_broll_context: dict[str, Any] = {
        "built": False,
        "catalog_path": "",
        "api_info": None,
        "queries": [],
        "warnings": [],
        "reason": "",
    }
    shared_broll_catalog_arg = ""
    _shared_build_allowed = bool(
        offline
        or _run_engine is _ORIGINAL_RUN_ENGINE
        or _run_worker_json is not _ORIGINAL_RUN_WORKER_JSON
    )
    if (
        (_configured_broll_api_keys() or bool(offline))
        and _shared_build_allowed
        and (use_synthetic or bool(offline))
    ):
        _shared_started = time.perf_counter()
        built_shared_catalog = build_shared_broll_catalog(
            workspace=workspace,
            showcase_out=showcase_out,
            vault_data_dir=vault_data_dir,
            shared_cache_dir=prepared_media_dir,
            fixture_result=fixture_result,
            offline=bool(offline),
            synthetic_only=bool(synthetic_only),
        )
        shared_broll_context.update(built_shared_catalog)
        shared_broll_context["built"] = True
        shared_broll_catalog_arg = str(
            built_shared_catalog.get("catalog_path") or ""
        )
        if not shared_broll_catalog_arg and built_shared_catalog.get(
            "worker_called"
        ):
            shared_broll_catalog_arg = str(
                (showcase_out / "_cache" / "shared_broll_catalog.json")
                .resolve()
            )
        for _shared_warning in built_shared_catalog.get("warnings") or []:
            _warning_text = str(_shared_warning or "").strip()
            if _warning_text and _warning_text not in warnings:
                warnings.append(_warning_text)
        timings_sec["shared_broll_catalog"] = round(
            time.perf_counter() - _shared_started,
            3,
        )
    decup_needs_review_state: dict[str, Any] = {}
    pending_review_states: dict[str, dict[str, Any]] = {}
    try:
        for engine in ("vf_cut", "vf_decup"):
            _engine_started = time.perf_counter()
            resumed_engine = (
                _resume_engine_summary(
                    showcase_out=showcase_out,
                    engine=engine,
                    stem=stem,
                )
                if resume
                else None
            )
            try:
                if resumed_engine is not None:
                    summary = resumed_engine
                else:
                    summary = _run_engine(
                        workspace=workspace,
                        showcase_out=showcase_out,
                        engine=engine,
                        a_roll=a_roll,
                        b_roll_source=b_roll_source,
                        stem=stem,
                        vault_data_dir=vault_data_dir,
                        vault_info=vault_info,
                        recipe_path=recipe_path,
                        recipe=recipe,
                        vault_enum=vault_enum,
                        llm_configured=llm_configured,
                        screenshot_path=str(screenshot_path),
                        seed_decup_from_cut=True,
                        auto_approve_clean=bool(auto_approve_clean),
                        pre_revised_job_state=(
                            cut_job_path if engine == "vf_cut" else decup_job_path
                        ),
                        decup_cache_dir=str(cache_dir),
                        broll_shared_cache_dir=broll_shared_cache_dir,
                        prepared_media_cache_dir=str(prepared_media_dir),
                        no_broll_source=bool(no_broll_source),
                        resume_review=bool(resume_review),
                        review_patch=review_patches.get(engine),
                        offline=bool(offline),
                        synthetic_only=bool(synthetic_only),
                        synthetic_fixture=bool(use_synthetic),
                        allow_synthetic_broll=effective_allow_synthetic_broll,
                        shared_broll_catalog_path=str(
                            shared_broll_context.get("catalog_path")
                            or shared_broll_catalog_arg
                        ),
                        shared_broll_context=shared_broll_context,
                        resume=bool(resume),
                    )
            except Exception as exc:  # noqa: BLE001 - per-engine isolation
                structured = _structured_exception(exc, stage=engine)
                error_details.append(dict(structured))
                code = structured["error_code"]
                message = structured["message"]
                engine_out = _engine_output_dir(showcase_out, engine)
                review_summary = _review_summary_from_exception(exc)
                if code == "decup_needs_review" and not review_summary:
                    review_summary = _review_summary_from_work_dir(
                        engine_out
                        / "_dados"
                        / "intermediarios"
                        / "decup_work"
                    )
                pre_revised = (
                    cut_job_path if engine == "vf_cut" else decup_job_path
                ) is not None
                summary = {
                    "ok": False,
                    "engine": engine,
                    "status": (
                        "needs_review"
                        if code == "decup_needs_review"
                        else "failed"
                    ),
                    "error_code": code,
                    "message": message,
                    "output_dir": str(engine_out.resolve()),
                    "job_state_path": "",
                    "edited_transcript_path": "",
                    "audio_envelope_path": "",
                    "kdenlive_path": "",
                    "edited_duration_sec": 0.0,
                    "clip_count": 0,
                    "words_kept": 0,
                    "elapsed_sec": 0.0,
                    "kdenlive_valid": False,
                    "verify_passed": False,
                    "cut_plan_path": "",
                    "metrics": {},
                    "decup_origin": (
                        "pre_revised" if pre_revised else "native"
                    ),
                }
                error_text = _structured_error_text(engine, structured)
                if code == "decup_needs_review":
                    summary["review_summary"] = dict(review_summary)
                    review_state = {
                        "engine": engine,
                        "error_code": code,
                        "message": message,
                        "review_summary": dict(review_summary),
                        **dict(review_summary),
                    }
                    pending_review_states[engine] = review_state
                    if not decup_needs_review_state:
                        decup_needs_review_state = review_state
                    if review_summary:
                        error_text += (
                            " | review_summary="
                            + json.dumps(
                                review_summary,
                                ensure_ascii=False,
                                sort_keys=True,
                            )
                        )
                errors.append(error_text)
            engines[engine] = summary
            timings_sec[f"engine_{engine}"] = round(
                time.perf_counter() - _engine_started,
                3,
            )
            _api_info = summary.get("api_brolls")
            if isinstance(_api_info, Mapping):
                for _api_warning in _api_info.get("warnings") or []:
                    _warning_text = str(_api_warning or "").strip()
                    if _warning_text and _warning_text not in warnings:
                        warnings.append(_warning_text)
            plan_path = Path(str(summary.get("plan_path") or ""))
            if not plan_path.is_file():
                plan_path = (
                    _engine_output_dir(showcase_out, engine)
                    / "_dados"
                    / "state"
                    / "edit_plan.json"
                )
            engine_effects[engine] = _audit_engine_effects(
                engine=engine,
                summary=summary,
                plan_path=plan_path,
                b_roll_source=(
                    None if no_broll_source else b_roll_source
                ),
                include_b_roll_source=not no_broll_source,
            )
            if engine not in pending_review_states and (
                str(summary.get("error_code") or "") == "decup_needs_review"
                or str(summary.get("status") or "") == "needs_review"
            ):
                review = summary.get("review_summary")
                review_summary = (
                    dict(review) if isinstance(review, Mapping) else {}
                )
                if not review_summary:
                    review_summary = _review_summary_from_work_dir(
                        _engine_output_dir(showcase_out, engine)
                        / "_dados"
                        / "intermediarios"
                        / "decup_work"
                    )
                    if isinstance(summary, dict):
                        summary["review_summary"] = dict(review_summary)
                review_state = {
                    "engine": engine,
                    "error_code": "decup_needs_review",
                    "message": str(
                        summary.get("message")
                        or "decupagem precisa de revisão antes de continuar"
                    ),
                    "review_summary": dict(review_summary),
                    **dict(review_summary),
                }
                pending_review_states[engine] = review_state
                if not decup_needs_review_state:
                    decup_needs_review_state = review_state
        stages_summary, stages_skipped, stages_reused_from_previous_run = (
            _build_stage_transparency(engines)
        )
        input_copies = _discover_input_copies(showcase_out, source_path=a_roll)
        decup_origin = {
            engine_name: (
                "pre_revised"
                if (
                    (cut_job_path if engine_name == "vf_cut" else decup_job_path)
                    is not None
                )
                else _decup_origin_for_summary(
                    engines.get(engine_name) or {}
                )
            )
            for engine_name in ("vf_cut", "vf_decup")
        }
        for engine_name, origin_value in decup_origin.items():
            summary = engines.get(engine_name)
            if isinstance(summary, dict):
                summary["decup_origin"] = origin_value
                if (
                    engine_name not in pending_review_states
                    and (
                        str(summary.get("error_code") or "")
                        == "decup_needs_review"
                        or str(summary.get("status") or "")
                        == "needs_review"
                    )
                ):
                    review = summary.get("review_summary")
                    if isinstance(review, Mapping):
                        review_state = {
                            "engine": engine_name,
                            "error_code": "decup_needs_review",
                            "message": str(summary.get("message") or ""),
                            "review_summary": dict(review),
                            **dict(review),
                        }
                        pending_review_states[engine_name] = review_state
                        if not decup_needs_review_state:
                            decup_needs_review_state = review_state
        execution_modes = {
            engine_name: str(
                (engines.get(engine_name) or {}).get("execution_mode")
                or (engines.get(engine_name) or {}).get(
                    "decup_execution_mode"
                )
                or "native"
            )
            for engine_name in ("vf_cut", "vf_decup")
        }
        for engine_name, mode in execution_modes.items():
            if mode not in {"native", "cache", "pre_revised"}:
                warnings.append(f"{engine_name}:{mode}")
        manual_decisions = {
            engine_name: _manual_decisions_for_engine(
                engine=engine_name,
                summary=engines.get(engine_name) or {},
                showcase_out=showcase_out,
                origin=decup_origin.get(engine_name, "native"),
                source_job_state=(
                    cut_job_path
                    if engine_name == "vf_cut"
                    else decup_job_path
                ),
            )
            for engine_name in ("vf_cut", "vf_decup")
        }
        retention_pacing = compute_retention_pacing(
            showcase_out=showcase_out,
            engines=engines,
            recipe=recipe,
            workspace=workspace,
            offline=bool(offline),
        )
        if decup_needs_review_state:
            pending_engines = [
                name
                for name in ("vf_cut", "vf_decup")
                if name in pending_review_states
            ]
            return _finalize_needs_review_report(
                showcase_out=showcase_out,
                engines=engines,
                decup_origin=decup_origin,
                decup_needs_review_state=decup_needs_review_state,
                errors=errors,
                warnings=warnings,
                golden_mode=golden_mode,
                reference_mode=(
                    "golden_file" if golden_source else "auto_baseline"
                ),
                planner_mode_used=planner_mode_used,
                execution_modes=execution_modes,
                cache=cache_info,
                manual_decisions=manual_decisions,
                error_details=error_details,
                stages_summary=stages_summary,
                stages_skipped=stages_skipped,
                stages_reused_from_previous_run=stages_reused_from_previous_run,
                input_copies=input_copies,
                pending_engines=pending_engines,
                pending_review_states=pending_review_states,
                retention_pacing=retention_pacing,
                allow_golden_alert=bool(allow_golden_alert),
            )
        _mcp_started = time.perf_counter()
        mcp_protocol_probe = _showcase_mcp_protocol_probe(workspace)
        timings_sec["mcp_protocol"] = round(
            time.perf_counter() - _mcp_started,
            3,
        )
        if not mcp_protocol_probe.get("ok"):
            errors.append("mcp_protocol_failed")
            error_details.append(
                {
                    "stage": "mcp_protocol",
                    "error_code": "mcp_protocol_failed",
                    "message": "; ".join(
                        str(item)
                        for item in mcp_protocol_probe.get("errors") or []
                    )
                    or "MCP protocol probe failed",
                    "fix_hint": (
                        "Rode `uv run pytest tests/test_mcp_protocol.py` e "
                        "confira stdout/latência dos entrypoints *-mcp."
                    ),
                }
            )
        comparison_report: dict[str, Any] = {}
        html_path = showcase_out / "decup_comparison.html"
        json_path = showcase_out / "decup_comparison.json"
        _comparison_started = time.perf_counter()
        try:
            comparison_report, html_path, json_path = _build_comparison(
                showcase_out=showcase_out,
                engines=engines,
                golden_model=golden_model,
                golden_mode=golden_mode,
                video_name=a_roll.name,
                source_duration=_probe_duration(a_roll),
            )
        except Exception as exc:  # noqa: BLE001 - still render fail-closed
            structured = _capture_exception(
                "comparison",
                exc,
                stage="comparison",
            )
            code = structured["error_code"]
            html_path.write_text(
                "<!doctype html><html><body><h1>Showcase FAILED</h1>"
                f"<p>{_escape(code)}</p></body></html>\n",
                encoding="utf-8",
            )
            _write_json_atomic(
                json_path,
                {"schema_version": 1, "ok": False, "error_code": code},
            )
        timings_sec["comparison"] = round(
            time.perf_counter() - _comparison_started,
            3,
        )
        shorts_outputs: dict[str, str] = {}
        _shorts_started = time.perf_counter()
        if (
            engines.get("vf_cut", {}).get("ok") is True
            and engines["vf_cut"].get("job_state_path")
        ):
            try:
                shorts_outputs, short_errors = _create_shorts(
                    workspace=workspace,
                    showcase_out=showcase_out,
                    shorts_media=media,
                    vf_cut_job_path=Path(engines["vf_cut"]["job_state_path"]),
                    vf_cut_duration=float(
                        engines["vf_cut"].get("edited_duration_sec") or 0.0
                    ),
                    b_roll_source=b_roll_source,
                    vf_cut_kdenlive_path=str(
                        engines["vf_cut"].get("kdenlive_path") or ""
                    ),
                    vault_data_dir=vault_data_dir,
                    recipe=recipe,
                    shared_cache_dir=prepared_media_dir,
                    resume=bool(resume),
                )
                errors.extend(short_errors)
            except Exception as exc:  # noqa: BLE001 - shorts fail-closed
                _capture_exception("shorts", exc, stage="shorts")
        else:
            errors.append("shorts:vf_cut_job_missing")
        timings_sec["shorts"] = round(
            time.perf_counter() - _shorts_started,
            3,
        )
        shorts_state = {
            str(key): str(value)
            for key, value in shorts_outputs.items()
            if str(value).strip()
        }
        shorts_state.setdefault("derived", "")
        shorts_state.setdefault("standalone", "")
        shorts_state.setdefault(
            "short_derived",
            shorts_state["derived"],
        )
        shorts_state.setdefault(
            "short_standalone",
            shorts_state["standalone"],
        )
        shorts_meta: dict[str, Any] = {}
        shorts_meta_path = showcase_out / "shorts" / "shorts_meta.json"
        if shorts_meta_path.is_file():
            try:
                loaded_meta = _read_json(shorts_meta_path)
                if isinstance(loaded_meta, dict):
                    shorts_meta = loaded_meta
            except (OSError, ValueError):
                shorts_meta = {}
        short_jobs = (
            dict(shorts_meta.get("jobs") or {})
            if isinstance(shorts_meta.get("jobs"), Mapping)
            else {}
        )
        short_worker_warnings = [
            str(item)
            for item in (shorts_meta.get("warnings") or [])
            if str(item).strip()
        ] if isinstance(shorts_meta.get("warnings"), list) else []
        shorts_tracking_summary = _shorts_tracking_summary(
            shorts_meta,
            short_jobs,
        )
        style_projects: dict[str, dict[str, Any]] = {}
        _style_started = time.perf_counter()
        try:
            (
                style_projects,
                style_errors,
                style_error_details,
            ) = _create_style_long_projects(
                workspace=workspace,
                showcase_out=showcase_out,
                engines=engines,
                a_roll=a_roll,
                b_roll_source=b_roll_source,
                stem=stem,
                vault_data_dir=vault_data_dir,
                vault_info=vault_info,
                vault_enum=vault_enum,
                screenshot_path=str(screenshot_path),
                no_broll_source=bool(no_broll_source),
                broll_shared_cache_dir=broll_shared_cache_dir,
                prepared_media_cache_dir=str(prepared_media_dir),
                offline=bool(offline),
                synthetic_only=bool(synthetic_only),
                auto_approve_clean=bool(auto_approve_clean),
                allow_synthetic_broll=effective_allow_synthetic_broll,
                shared_broll_catalog_path=str(
                    shared_broll_context.get("catalog_path")
                    or shared_broll_catalog_arg
                ),
                shared_broll_context=shared_broll_context,
                resume=bool(resume),
            )
            errors.extend(style_errors)
            error_details.extend(style_error_details)
        except Exception as exc:  # noqa: BLE001 - style variants fail-closed
            _capture_exception("style_projects", exc, stage="style_projects")
        timings_sec["style_projects"] = round(
            time.perf_counter() - _style_started,
            3,
        )

        missing_effects: list[str] = []
        if not shorts_state["derived"]:
            missing_effects.append("short_derived_9x16")
        if not shorts_state["standalone"]:
            missing_effects.append("short_standalone_9x16")
        if not html_path.is_file():
            missing_effects.append("comparison_html")
        if not json_path.is_file():
            missing_effects.append("comparison_json")
        kdenlive_dir, kdenlive_copies, kdenlive_missing = _publish_kdenlive_dir(
            showcase_out,
            engines=engines,
            shorts=shorts_state,
            style_projects=style_projects,
        )
        for name in kdenlive_missing:
            missing_effects.append(f"kdenlive_{name}")

        # Validate the files published directly under <showcase_out>/kdenlive/.
        published_validation: dict[str, Any] = {}
        for engine in ("vf_cut", "vf_decup"):
            published_name = next(
                (name for name, key in _PUBLISHED_KENLIVE_NAMES if key == engine),
                "",
            )
            result = _validate_published_project(
                kdenlive_copies.get(published_name, ""),
                str((engines.get(engine) or {}).get("job_state_path") or ""),
                kdenlive_dir,
            )
            published_validation[engine] = result
            engine_summary = engines.get(engine)
            if isinstance(engine_summary, dict):
                engine_summary["published_validation"] = result
                engine_summary["validation"] = result
            if result.get("ok") is not True:
                errors.append(
                    f"long_validation_failed:{engine}:"
                    + "; ".join(str(item) for item in result.get("errors") or [])
                )

        def _short_job_state_path(key: str) -> Path | None:
            raw_job = str(short_jobs.get(key) or "").strip()
            candidates: list[Path] = []
            if raw_job:
                candidates.append(Path(raw_job))
            nested_name = {
                "derived": "short_derived_9x16",
                "standalone": "short_standalone_9x16",
            }.get(key, key)
            candidates.extend(
                [
                    showcase_out
                    / "shorts"
                    / "_projects"
                    / nested_name
                    / "_dados"
                    / "state"
                    / f"{nested_name}_job_state.json",
                    showcase_out
                    / "shorts"
                    / nested_name
                    / "_dados"
                    / "state"
                    / f"{nested_name}_job_state.json",
                    showcase_out
                    / nested_name
                    / "_dados"
                    / "state"
                    / f"{nested_name}_job_state.json",
                ]
            )
            for candidate in candidates:
                if candidate.is_file():
                    return candidate.resolve()
            return None

        shorts_validation: dict[str, Any] = {}
        short_effects_meta = (
            shorts_meta.get("effects")
            if isinstance(shorts_meta.get("effects"), Mapping)
            else {}
        )
        short_validation_targets: list[tuple[str, str]] = [
            ("derived", "03_short_derivado_longo_9x16"),
            ("standalone", "04_short_standalone_9x16"),
        ]
        for legacy_published, legacy_key in _LEGACY_PUBLISHED_KENLIVE_NAMES:
            if legacy_published in kdenlive_copies:
                short_validation_targets.append(
                    (legacy_key, legacy_published)
                )
        for key, published_name in short_validation_targets:
            job_candidate = _short_job_state_path(key)
            result = _validate_published_project(
                kdenlive_copies.get(published_name, ""),
                str(job_candidate) if job_candidate is not None else "",
                kdenlive_dir,
            )
            editorial = (
                result.get("editorial_checks")
                if isinstance(result.get("editorial_checks"), Mapping)
                else {}
            )
            result["letterbox_detected"] = bool(
                editorial.get("short_letterbox_crop_detected", False)
            )
            result["double_crop_detected"] = bool(
                editorial.get("short_double_crop_detected", False)
            )
            short_meta = (
                short_effects_meta.get(key)
                if isinstance(short_effects_meta, Mapping)
                else {}
            )
            result = _apply_short_validation_gate(
                result,
                key=key,
                short_meta=short_meta if isinstance(short_meta, Mapping) else {},
                recipe=recipe,
            )
            shorts_validation[key] = result
            if result.get("ok") is not True:
                if result.get("error_code"):
                    error_details.append(
                        {
                            "stage": str(
                                result.get("stage")
                                or "shorts_validation"
                            ),
                            "error_code": str(result.get("error_code")),
                            "message": str(result.get("message") or ""),
                            "fix_hint": str(
                                result.get("fix_hint")
                                or _default_fix_hint("shorts_validation_failed")
                            ),
                        }
                    )
                errors.append(
                    f"shorts_validation_failed:{key}:"
                    + "; ".join(str(item) for item in result.get("errors") or [])
                )
                missing_effects.append(f"short_{key}_validation")

        style_validation: dict[str, Any] = {}
        for entry in _STYLE_LONG_PROJECTS:
            key = str(entry["key"])
            published_name = str(entry["published_name"])
            style_info = style_projects.get(key) or {}
            style_job = str(style_info.get("job_state_path") or "").strip()
            if not style_job:
                style_job = str(
                    (engines.get("vf_cut") or {}).get("job_state_path") or ""
                )
            result = _validate_published_project(
                kdenlive_copies.get(published_name, ""),
                style_job,
                kdenlive_dir,
            )
            style_validation[key] = result
            if result.get("ok") is not True:
                errors.append(
                    f"style_validation_failed:{key}:"
                    + "; ".join(str(item) for item in result.get("errors") or [])
                )
                missing_effects.append(f"style_{key}_validation")

        engines_validated = [
            engine
            for engine in ("vf_cut", "vf_decup")
            if engines.get(engine, {}).get("ok") is True
            and engines.get(engine, {}).get("kdenlive_valid") is True
            and published_validation.get(engine, {}).get("ok") is True
        ]
        if engines_validated != ["vf_cut", "vf_decup"]:
            missing_effects.append("dual_decup")
        for engine in ("vf_cut", "vf_decup"):
            detail = engine_effects.get(engine, {})
            checks = detail.get("checks") if isinstance(detail, dict) else None
            base_expected_checks = (
                "camera_fx_v1",
                "broll_video",
                "broll_image_ken_burns",
                "narrator_pip_v3",
                "pip_v3_synthesized",
                "multi_source_b_roll_source",
                "mograph_webm_alpha",
                "mograph_cards",
                "mograph_site_3d",
                "audio_dialogue_normalized",
                "audio_music_ducked",
                "audio_sfx_peak_synced",
                "captions_ass_safe_area",
            )
            expected_checks = (
                *base_expected_checks,
                *(f"camera_fx_{effect}" for effect in _REQUIRED_CAMERA_FX),
            )
            if not isinstance(checks, dict):
                for item in expected_checks:
                    missing_effects.append(f"{engine}:{item}")
                continue
            for item in expected_checks:
                value = checks.get(item)
                if value == "not_applicable":
                    continue
                if value is not True:
                    missing_effects.append(f"{engine}:{item}")

        # Persist golden_reference.json and showcase_edit_plan_seed.json in showcase_out.
        showcase_golden_path = showcase_out / "golden_reference.json"
        golden_doc = (
            comparison_report.get("golden")
            if isinstance(comparison_report, Mapping)
            else None
        )
        if isinstance(golden_doc, Mapping) and golden_doc:
            _write_json_atomic(showcase_golden_path, dict(golden_doc))
        elif golden_source and Path(golden_source).is_file():
            shutil.copyfile(golden_source, showcase_golden_path)
        elif golden_model is not None:
            _write_json_atomic(
                showcase_golden_path,
                golden_model.model_dump(mode="json"),
            )
        elif golden_path.is_file():
            shutil.copyfile(golden_path, showcase_golden_path)
        else:
            _write_json_atomic(
                showcase_golden_path,
                {
                    "schema_version": 1,
                    "video_name": a_roll.name,
                    "expected_words": [],
                },
            )
        golden_reference_path = str(showcase_golden_path.resolve())

        seed_dest = showcase_out / "showcase_edit_plan_seed.json"
        seed_info = fixture_result.get("seed_plan")
        seed_source_raw = (
            str(seed_info.get("path") or "")
            if isinstance(seed_info, Mapping)
            else ""
        )
        seed_source = (
            Path(seed_source_raw).expanduser() if seed_source_raw else None
        )
        if seed_source is not None and seed_source.is_file():
            if seed_source.resolve() != seed_dest.resolve():
                shutil.copyfile(seed_source, seed_dest)
        else:
            seed_duration = float(
                (engines.get("vf_cut") or {}).get("edited_duration_sec")
                or (engines.get("vf_decup") or {}).get("edited_duration_sec")
                or 12.0
            )
            try:
                seed_plan = fixtures.build_showcase_edit_plan(
                    edited_duration_sec=seed_duration,
                    recipe=recipe,
                    vault_enum=vault_enum,
                    vault_info=vault_info,
                    recipe_slug=RECIPE_SLUG,
                    screenshot_path=str(screenshot_path),
                )
                _write_json_atomic(
                    seed_dest,
                    seed_plan.model_dump(mode="json"),
                )
            except Exception:  # noqa: BLE001 - diagnostic seed fallback
                _write_json_atomic(
                    seed_dest,
                    {
                        "schema_version": 1,
                        "recipe_slug": RECIPE_SLUG,
                        "edited_duration_sec": round(seed_duration, 6),
                    },
                )
        edit_plan_seed_path = str(seed_dest.resolve())

        # Golden gate status is reported explicitly without hiding failures.
        comparison_engines = (
            comparison_report.get("engines")
            if isinstance(comparison_report, Mapping)
            else None
        )
        if not isinstance(comparison_engines, Mapping):
            comparison_engines = {}
        golden_passed: dict[str, bool] = {}
        golden_failure_reasons: dict[str, list[str]] = {}
        for engine in ("vf_cut", "vf_decup"):
            metrics = comparison_engines.get(engine)
            if isinstance(metrics, Mapping):
                if "passed" in metrics:
                    passed = bool(metrics.get("passed"))
                else:
                    passed = bool(
                        comparison_report.get("ok") is not False
                        and (engines.get(engine) or {}).get("ok") is True
                    )
                raw_reasons = metrics.get("failure_reasons")
                reasons = (
                    [str(item) for item in raw_reasons]
                    if isinstance(raw_reasons, list)
                    else []
                )
                if not passed and not reasons:
                    reasons = ["golden_failed"]
                golden_passed[engine] = passed
                golden_failure_reasons[engine] = [] if passed else reasons
            else:
                golden_passed[engine] = False
                golden_failure_reasons[engine] = ["comparison_metrics_missing"]

        outputs: dict[str, Any] = {
            "vf_cut_final": str(engines.get("vf_cut", {}).get("kdenlive_path") or ""),
            "vf_decup_final": str(
                engines.get("vf_decup", {}).get("kdenlive_path") or ""
            ),
            "comparison_html": str(html_path.resolve()),
            "comparison_json": str(json_path.resolve()),
            "benchmark_html": str(html_path.resolve()),
            "golden_reference": golden_reference_path,
            "edit_plan_seed": edit_plan_seed_path,
            "short_derived": shorts_state.get("derived", ""),
            "short_standalone": shorts_state.get("standalone", ""),
            "short_01": shorts_state.get("short_01", ""),
            "short_02": shorts_state.get("short_02", ""),
            "short_03": shorts_state.get("short_03", ""),
            "kdenlive_dir": str(kdenlive_dir),
            "kdenlive_files": dict(kdenlive_copies),
            "showcase_report": str(
                (showcase_out / "showcase_report.json").resolve()
            ),
        }
        for entry in _STYLE_LONG_PROJECTS:
            key = str(entry["key"])
            info = style_projects.get(key) or {}
            outputs[key] = str(info.get("kdenlive_path") or "")
            outputs[f"kdenlive_{entry['published_name']}"] = str(
                kdenlive_copies.get(str(entry["published_name"])) or ""
            )
        for name, _key in (
            *_PUBLISHED_KENLIVE_NAMES,
            *_LEGACY_PUBLISHED_KENLIVE_NAMES,
        ):
            if name in kdenlive_copies:
                outputs[f"kdenlive_{name}"] = str(kdenlive_copies.get(name) or "")

        legacy_short_keys = [
            key
            for _published_name, key in _LEGACY_PUBLISHED_KENLIVE_NAMES
            if key in shorts_state and bool(shorts_state.get(key))
        ]
        for engine_name in ("vf_cut", "vf_decup"):
            engine_summary = engines.get(engine_name)
            if (
                isinstance(engine_summary, Mapping)
                and engine_summary.get("verify_passed") is False
                and engine_summary.get("decup_best_effort_export") is not True
            ):
                reason = f"verify_passed_false:{engine_name}"
                if reason not in errors:
                    errors.append(reason)
        pipeline_ok = bool(
            not missing_effects
            and not errors
            and engines_validated == ["vf_cut", "vf_decup"]
            and all(
                published_validation.get(engine, {}).get("ok") is True
                for engine in ("vf_cut", "vf_decup")
            )
            and all(
                shorts_validation.get(key, {}).get("ok") is True
                for key in ("derived", "standalone", *legacy_short_keys)
            )
            and all(
                style_validation.get(str(entry["key"]), {}).get("ok") is True
                for entry in _STYLE_LONG_PROJECTS
            )
            and bool(shorts_state.get("derived"))
            and bool(shorts_state.get("standalone"))
        )
        all_gates_passed = bool(
            pipeline_ok and all(golden_passed.values())
        )
        composite_status = compute_composite_status(
            pipeline_ok,
            golden_passed,
        )
        primary_job_raw = str(
            (engines.get("vf_cut") or {}).get("job_state_path")
            or (engines.get("vf_decup") or {}).get("job_state_path")
            or ""
        ).strip()
        primary_job_path = (
            Path(primary_job_raw).expanduser()
            if primary_job_raw
            else None
        )
        legacy_warnings: list[str] = []
        legacy_paths, legacy_attributions = _write_legacy_deliverables(
            showcase_out=showcase_out,
            engines=engines,
            kdenlive_dir=kdenlive_dir,
            kdenlive_copies=kdenlive_copies,
            published_validation=published_validation,
            shorts_validation=shorts_validation,
            style_validation=style_validation,
            shorts_state=shorts_state,
            short_jobs=short_jobs,
            vault_info=vault_info,
            a_roll=a_roll,
            primary_job_path=primary_job_path,
            warnings_out=legacy_warnings,
        )
        nested_warning_sources = {
            "engines": engines,
            "shorts_validation": shorts_validation,
            "validation": published_validation,
            "shorts": {"warnings": short_worker_warnings},
        }
        final_warnings = sorted(
            dict.fromkeys(
                _dedupe_showcase_warnings(
                    [
                        *warnings,
                        *legacy_warnings,
                        *_collect_nested_warnings(nested_warning_sources),
                    ]
                )
            )
        )
        final_warnings = [
            item
            for item in final_warnings
            if "pre_revised" not in item.casefold()
            and "duplicate_candidate_excluded" not in item.casefold()
            and "over_screen_recording" not in item.casefold()
        ]
        final_validation_legacy, final_validation_root, final_validation_payload = (
            _write_final_validation_report(
                showcase_out=showcase_out,
                kdenlive_dir=kdenlive_dir,
                published_validation=published_validation,
                shorts_validation=shorts_validation,
                style_validation=style_validation,
                attributions=legacy_attributions,
                credits_path=str(legacy_paths.get("credits") or ""),
                errors=errors,
                warnings=final_warnings,
                missing_effects=missing_effects,
                pipeline_ok=pipeline_ok,
                all_gates_passed=all_gates_passed,
                composite_status=composite_status,
                golden_failure_reasons=golden_failure_reasons,
                retention_pacing=retention_pacing,
                verify_passed={
                    engine_name: (
                        (engines.get(engine_name) or {}).get("verify_passed")
                    )
                    for engine_name in ("vf_cut", "vf_decup")
                },
                decup_best_effort={
                    engine_name: bool(
                        (engines.get(engine_name) or {}).get(
                            "decup_best_effort_export"
                        )
                        is True
                    )
                    for engine_name in ("vf_cut", "vf_decup")
                },
                golden_passed=golden_passed,
                allow_golden_alert=bool(allow_golden_alert),
            )
        )
        legacy_paths["final_validation_report"] = str(
            final_validation_legacy.resolve()
        )
        legacy_paths["final_validation_report_root"] = str(
            final_validation_root.resolve()
        )
        _sync_showcase_run_summaries(
            showcase_out,
            final_validation_payload,
        )
        for key, value in legacy_paths.items():
            if key == "thumbnails":
                outputs["thumbnails"] = value
            elif key == "qa_sheets":
                outputs["qa_sheets"] = value
            elif key not in outputs:
                outputs[key] = value
        outputs["dashboard"] = str((showcase_out / "dashboard.html").resolve())
        legacy_dashboard_target = (
            showcase_out / "_dados" / "relatorios" / "dashboard.html"
        ).resolve()
        outputs["dashboard_legacy"] = str(legacy_dashboard_target)
        outputs["legacy_dashboard"] = str(legacy_dashboard_target)
        reference_mode = str(
            comparison_report.get("reference_mode")
            or ("golden_file" if golden_source else "auto_baseline")
        )
        review_summary = (
            dict(decup_needs_review_state.get("review_summary") or {})
            if isinstance(decup_needs_review_state, Mapping)
            else {}
        )
        ok_with_golden_alert = bool(
            allow_golden_alert
            and pipeline_ok
            and not all_gates_passed
            and composite_status == "PASS_COM_ALERTA_GOLDEN"
        )
        timings_sec["total"] = round(time.perf_counter() - _run_started, 3)
        artifact_cache_stats = get_artifact_cache_stats()
        cache_stats_payload = _timing_cache_stats(
            [
                *(value for value in engines.values() if isinstance(value, Mapping)),
                *(value for value in style_projects.values() if isinstance(value, Mapping)),
            ],
            artifact_cache_stats,
        )
        timings_payload = {
            "schema_version": 1,
            "ok": bool(
                mcp_protocol_probe.get("ok") and pipeline_ok and not errors
            ),
            "pipeline_ok": pipeline_ok,
            "all_gates_passed": all_gates_passed,
            "total_sec": timings_sec["total"],
            "timings_sec": dict(timings_sec),
            "cache_stats": cache_stats_payload,
            "cache_hits": cache_stats_payload["hits"],
            "cache_misses": cache_stats_payload["misses"],
            "cache_hit_rate": cache_stats_payload["hit_rate"],
            "mcp_latency": dict(mcp_protocol_probe.get("latency") or {}),
            "mcp_handshake": dict(mcp_protocol_probe.get("handshake") or {}),
            "mcp_ok": bool(mcp_protocol_probe.get("ok")),
        }
        timings_path = showcase_out / "timings.json"
        _write_json_atomic(timings_path, timings_payload)
        outputs["timings"] = str(timings_path.resolve())
        report: dict[str, Any] = {
            "schema_version": 1,
            "ok": bool(pipeline_ok and all_gates_passed),
            "ok_with_golden_alert": ok_with_golden_alert,
            "pipeline_ok": pipeline_ok,
            "validation_ok": bool(final_validation_payload.get("ok")),
            "validation_errors": [
                str(item)
                for item in (
                    final_validation_payload.get("errors") or []
                )
            ]
            if isinstance(
                final_validation_payload.get("errors"),
                list,
            )
            else [],
            "composite_status": composite_status,
            "allow_golden_alert": bool(allow_golden_alert),
            "retention_pacing": retention_pacing,
            "voice_polish": str(retention_pacing.get("voice_polish") or ""),
            "broll_sources_used": dict(
                retention_pacing.get("broll_sources_used") or {}
            ),
            "offline": bool(offline),
            "shared_broll_catalog": {
                "path": shared_broll_catalog_arg,
                "used": bool(shared_broll_context.get("used")),
                "reason": str(shared_broll_context.get("reason") or ""),
                "worker_called": bool(
                    shared_broll_context.get("worker_called")
                ),
            },
            "stage_aborted": "",
            "decup_origin": dict(decup_origin),
            "decup_convergence_warnings": [
                str(item)
                for engine_name in ("vf_cut", "vf_decup")
                for item in (
                    (engines.get(engine_name) or {}).get(
                        "decup_convergence_warnings", []
                    )
                    or []
                )
            ],
            "manual_decisions": manual_decisions,
            "stages_summary": stages_summary,
            "stages_skipped": stages_skipped,
            "stages_reused_from_previous_run": stages_reused_from_previous_run,
            "input_copies": input_copies,
            "shorts_tracking_summary": shorts_tracking_summary,
            "style_projects": style_projects,
            "style_validation": style_validation,
            "planner_mode_used": planner_mode_used,
            "golden_passed": golden_passed,
            "golden_failure_reasons": golden_failure_reasons,
            "review_summary": review_summary,
            "review_checklist_path": "",
            "blocking_reasons": [],
            "decup_needs_review": dict(decup_needs_review_state),
            "all_gates_passed": all_gates_passed,
            "melt_executed": False,
            "melt_available": find_melt() is not None,
            "missing_effects": missing_effects,
            "camera_fx_catalog": list(_REQUIRED_CAMERA_FX),
            "engines_validated": engines_validated,
            "comparison_html_path": str(html_path.resolve()),
            "comparison_json_path": str(json_path.resolve()),
            "benchmark_html_path": str(html_path.resolve()),
            "golden_mode": golden_mode,
            "reference_mode": reference_mode,
            "golden_reference_path": golden_reference_path,
            "golden_winner": comparison_report.get("winner", ""),
            "golden_metrics": comparison_report.get("engines", {}),
            "degraded_engines": list(
                comparison_report.get("degraded_engines") or []
            ),
            "execution_notes": {
                engine_name: mode
                for engine_name, mode in execution_modes.items()
            },
            "decup_execution_modes": execution_modes,
            "decup_execution_mode": execution_modes.get(
                "vf_decup",
                "native",
            ),
            "cache": dict(cache_info),
            "cache_stats": cache_stats_payload,
            "timings_path": str(timings_path.resolve()),
            "timings_sec": dict(timings_sec),
            "mcp_protocol": mcp_protocol_probe,
            "mcp_latency": dict(mcp_protocol_probe.get("latency") or {}),
            "final_validation": {
                "ok": bool(final_validation_payload.get("ok")),
                "pipeline_ok": bool(
                    final_validation_payload.get("pipeline_ok")
                ),
                "all_gates_passed": bool(
                    final_validation_payload.get("all_gates_passed")
                ),
                "attributions_complete": bool(
                    final_validation_payload.get("attributions_complete")
                ),
                "editorial_checks": final_validation_payload.get(
                    "editorial_checks",
                    {},
                ),
                "report_path": str(final_validation_legacy.resolve()),
                "credits_path": str(legacy_paths.get("credits") or ""),
            },
            "effects": engine_effects,
            "shorts": shorts_state,
            "shorts_validation": shorts_validation,
            "long_validation": published_validation,
            "legacy": {
                "reviews": {
                    "broll": str(legacy_paths.get("review_broll") or ""),
                    "audio": str(legacy_paths.get("review_audio") or ""),
                    "motion": str(legacy_paths.get("review_motion") or ""),
                },
                "motion_apply_result": str(
                    legacy_paths.get("motion_apply_result") or ""
                ),
                "youtube_upload": str(
                    legacy_paths.get("youtube_upload") or ""
                ),
                "credits": str(legacy_paths.get("credits") or ""),
                "final_validation_report": str(
                    final_validation_legacy.resolve()
                ),
                "thumbnails_sheet": str(
                    legacy_paths.get("thumbnails_sheet") or ""
                ),
                "qa_contact_sheet": str(
                    legacy_paths.get("qa_contact_sheet") or ""
                ),
                "qa_sheets": dict(legacy_paths.get("qa_sheets") or {}),
            },
            "kdenlive": {
                "dir": str(kdenlive_dir),
                "files": kdenlive_copies,
            },
            "outputs": outputs,
            "engines": engines,
            "warnings": final_warnings,
            "errors": errors,
            "error_details": error_details,
            "scenario": {
                "dir": str(target),
                "video": str(a_roll),
                "stem": stem,
                "synthetic": bool(use_synthetic),
                "vault_data_dir": str(vault_data_dir),
                "recipe_slug": RECIPE_SLUG,
                "profile": "balanced",
                "llm_configured": llm_configured,
                "auto_approve_clean": bool(auto_approve_clean),
                "decup_cache_dir": str(cache_dir),
                "decup_cache_mode": cache_mode,
                "decup_cache_enabled": True,
                "prepared_media_dir": str(prepared_media_dir.resolve()),
                "keep_out": bool(keep_out),
                "no_broll_source": bool(no_broll_source),
                "resume_review": bool(resume_review),
                "resume": bool(resume),
                "min_free_gb": effective_min_free_gb,
                "offline": bool(offline),
                "shared_broll_catalog_path": shared_broll_catalog_arg,
                "broll_pool_dir": os.environ.get(
                    "VF_BROLL_POOL_DIR",
                    "",
                ),
                "allow_golden_alert": bool(allow_golden_alert),
                "review_patches": {
                    engine_name: (
                        str(path.resolve()) if path is not None else ""
                    )
                    for engine_name, path in review_patches.items()
                },
            },
            "validation": {
                **{
                    engine: published_validation.get(engine, {})
                    for engine in ("vf_cut", "vf_decup")
                },
                **{
                    str(entry["key"]): style_validation.get(
                        str(entry["key"]),
                        {},
                    )
                    for entry in _STYLE_LONG_PROJECTS
                },
            },
        }
        report["dashboard_path"] = str(
            (showcase_out / "dashboard.html").resolve()
        )
        report["dashboard_legacy_path"] = str(legacy_dashboard_target)
        report["final_validation_report_path"] = str(
            final_validation_legacy.resolve()
        )
        report["credits_path"] = str(legacy_paths.get("credits") or "")
        report["youtube_upload_path"] = str(
            legacy_paths.get("youtube_upload") or ""
        )
        report["thumbnails_sheet_path"] = str(
            legacy_paths.get("thumbnails_sheet") or ""
        )
        report["qa_contact_sheet_path"] = str(
            legacy_paths.get("qa_contact_sheet") or ""
        )
        report["legacy_deliverables"] = {
            "dashboard": report["dashboard_legacy_path"],
            "youtube_upload": report["youtube_upload_path"],
            "credits": report["credits_path"],
            "final_validation_report": report["final_validation_report_path"],
            "thumbnails_sheet": report["thumbnails_sheet_path"],
            "qa_contact_sheet": report["qa_contact_sheet_path"],
            "qa_sheets": dict(legacy_paths.get("qa_sheets") or {}),
            "reviews": {
                "broll": str(legacy_paths.get("review_broll") or ""),
                "audio": str(legacy_paths.get("review_audio") or ""),
                "motion": str(legacy_paths.get("review_motion") or ""),
            },
            "motion_apply_result": str(
                legacy_paths.get("motion_apply_result") or ""
            ),
        }
        report["outputs"]["dashboard"] = report["dashboard_path"]
        report["outputs"]["dashboard_legacy"] = report["dashboard_legacy_path"]
        report["outputs"]["legacy_dashboard"] = report[
            "dashboard_legacy_path"
        ]
        report["outputs"]["final_validation_report_path"] = report[
            "final_validation_report_path"
        ]
        dashboard_path = _write_dashboard(showcase_out, report)
        report["dashboard_path"] = str(dashboard_path.resolve())
        report["outputs"]["dashboard"] = report["dashboard_path"]
        legacy_dashboard_path = _write_legacy_dashboard(
            showcase_out,
            report,
            primary_job_path,
        )
        report["dashboard_legacy_path"] = str(
            legacy_dashboard_path.resolve()
        )
        report["legacy_deliverables"]["dashboard"] = report[
            "dashboard_legacy_path"
        ]
        report["outputs"]["dashboard_legacy"] = report[
            "dashboard_legacy_path"
        ]
        report["outputs"]["legacy_dashboard"] = report[
            "dashboard_legacy_path"
        ]
        _write_json_atomic(showcase_out / "showcase_report.json", report)
        return report
    finally:
        screenshot_path.unlink(missing_ok=True)
        if previous_cache_env is None:
            os.environ.pop("VF_STUDIO_VIDEO_CACHE_DIR", None)
        else:
            os.environ["VF_STUDIO_VIDEO_CACHE_DIR"] = previous_cache_env
        if previous_broll_pool_env is None:
            os.environ.pop("VF_STUDIO_MEDIA_POOL_DIR", None)
        else:
            os.environ["VF_STUDIO_MEDIA_POOL_DIR"] = previous_broll_pool_env
        if previous_vf_broll_pool_env is None:
            os.environ.pop("VF_BROLL_POOL_DIR", None)
        else:
            os.environ["VF_BROLL_POOL_DIR"] = previous_vf_broll_pool_env
        if previous_studio_cache_env is None:
            os.environ.pop("VF_STUDIO_CACHE_DIR", None)
        else:
            os.environ["VF_STUDIO_CACHE_DIR"] = previous_studio_cache_env
        if previous_shared_cache_env is None:
            os.environ.pop("VF_SHARED_CACHE_DIR", None)
        else:
            os.environ["VF_SHARED_CACHE_DIR"] = previous_shared_cache_env
        if previous_mograph_cache_env is None:
            os.environ.pop("VF_MOGRAPH_CACHE_DIR", None)
        else:
            os.environ["VF_MOGRAPH_CACHE_DIR"] = previous_mograph_cache_env
        if previous_probe_env is None:
            os.environ.pop("VF_PROBE_CACHE_DIR", None)
        else:
            os.environ["VF_PROBE_CACHE_DIR"] = previous_probe_env


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default="TesteRapido", help="pasta do teste")
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="força mídia sintética mesmo se houver vídeo real na pasta",
    )
    parser.add_argument(
        "--synthetic-only",
        action="store_true",
        help=(
            "mini-showcase rápido: gera vídeo sintético de 6 s em <tmp> "
            "e valida o pipeline ponta-a-ponta sem vídeo externo"
        ),
    )
    parser.add_argument(
        "--skip-melt",
        action="store_true",
        help="compatibilidade: o showcase nunca executa melt",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="desliga buscas de API de B-roll e usa 100% Vault/fixtures",
    )
    parser.add_argument(
        "--allow-golden-alert",
        action="store_true",
        help=(
            "retorna exit code 0 em PASS_COM_ALERTA_GOLDEN mantendo "
            "ok_with_golden_alert=true e all_gates_passed=false"
        ),
    )
    parser.add_argument(
        "--auto-approve-clean",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "promove decupagem limpa para ok sem revisão manual "
            "(padrão: ativo; use --no-auto-approve-clean para desativar)"
        ),
    )
    parser.add_argument(
        "--decup-cache-dir",
        default="",
        help="diretório oficial de cache de decupagem por fingerprint",
    )
    parser.add_argument(
        "--keep-out",
        action="store_true",
        help="preserva artefatos existentes fora dos alvos desta rodada",
    )
    parser.add_argument(
        "--cut-job-state",
        default="",
        help="JobState pré-revisado do vf-cut para pular decupagem",
    )
    parser.add_argument(
        "--decup-job-state",
        default="",
        help="JobState pré-revisado do vf-decoup para pular decupagem",
    )
    parser.add_argument(
        "--no-broll-source",
        action="store_true",
        help="executa single-source explícito sem pool b_roll_source",
    )
    parser.add_argument(
        "--resume-review",
        action="store_true",
        help=(
            "detecta e aplica review_patch_template.json / "
            "review_discard_template.json pendentes antes de rodar"
        ),
    )
    parser.add_argument(
        "--cut-review-patch",
        default="",
        help="arquivo JSON de review patch explícito para o vf-cut",
    )
    parser.add_argument(
        "--decup-review-patch",
        default="",
        help="arquivo JSON de review patch explícito para o vf-decoup",
    )
    parser.add_argument("--workspace-root", default=str(ROOT))
    parser.add_argument(
        "--min-free-gb",
        type=_parse_min_free_gb_arg,
        default=None,
        help=(
            "espaco livre minimo em GB antes do showcase "
            "(default: 60 real / 2 --synthetic-only)"
        ),
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help=(
            "retoma granularmente: pula projetos/estagios com run_summary ok=true "
            "e artefatos > 0 bytes e reexecuta apenas o que estiver pendente"
        ),
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    _ = args.skip_melt
    try:
        if args.synthetic_only:
            smoke_kwargs: dict[str, Any] = {
                "workspace_root": args.workspace_root,
                "auto_approve_clean": bool(args.auto_approve_clean),
            }
            if args.min_free_gb is not None:
                smoke_kwargs["min_free_gb"] = args.min_free_gb
            report = run_synthetic_only_smoke(**smoke_kwargs)
        else:
            report = run_showcase(
                args.dir,
                synthetic=bool(args.synthetic),
                workspace_root=args.workspace_root,
                auto_approve_clean=bool(args.auto_approve_clean),
                decup_cache_dir=args.decup_cache_dir or None,
                keep_out=bool(args.keep_out),
                cut_job_state=args.cut_job_state or None,
                decup_job_state=args.decup_job_state or None,
                no_broll_source=bool(args.no_broll_source),
                resume_review=bool(args.resume_review),
                cut_review_patch=args.cut_review_patch or None,
                decup_review_patch=args.decup_review_patch or None,
                offline=bool(args.offline),
                allow_golden_alert=bool(args.allow_golden_alert),
                resume=bool(args.resume),
                min_free_gb=args.min_free_gb,
            )
    except Exception as exc:  # noqa: BLE001 - CLI fail-closed
        structured = _structured_exception(exc, stage="cli")
        payload = {
            "ok": False,
            "error_code": structured["error_code"],
            "stage": structured["stage"],
            "message": structured["message"],
            "fix_hint": structured["fix_hint"],
            "error": str(exc),
            "melt_executed": False,
        }
        raw_details = getattr(exc, "details", None)
        if isinstance(raw_details, Mapping) and raw_details:
            payload["details"] = dict(raw_details)
            for key in ("free_gb", "required_gb"):
                if key in raw_details:
                    payload[key] = raw_details[key]
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    allowed_golden_exit = bool(
        args.allow_golden_alert
        and (
            report.get("ok_with_golden_alert") is True
            or report.get("composite_status") == "PASS_COM_ALERTA_GOLDEN"
        )
    )
    return 0 if report.get("ok") is True or allowed_golden_exit else 1


if __name__ == "__main__":
    raise SystemExit(main())
