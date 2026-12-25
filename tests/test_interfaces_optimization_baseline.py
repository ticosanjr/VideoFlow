"""Fase 1: caracterização determinística (offline) de interfaces/APIs/MCPs.

Este arquivo fixa as saídas de referência anteriores ao hardening,
refatoração e otimização da camada de interfaces, APIs e protocolo MCP.
Nenhuma chamada de rede real, binário externo ou gravação fora de
``tmp_path`` é executada aqui.
"""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, get_args

import pytest
from pydantic import ValidationError
from vf_captions import cli as captions_cli
from vf_mograph.models import MotionGraphicSpec, MotionTemplateKind
from vf_vault.extractors.web_utils import (
    canonicalize_url,
    detect_block_reason,
    parse_text_fragment_parts,
)

from vf_core.mcp_protocol import (
    MCP_HEAVY_TIMEOUT_SEC,
    MCP_LIGHT_TIMEOUT_SEC,
    McpClientSession,
    compute_mcp_latency_stats,
    decode_mcp_tool_result,
    mcp_error_payload,
    protocol_error_payload_from_exception,
    protocol_error_payload_from_result,
)

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fetch_assets = _load_module(
    "vf_fetch_assets_interfaces_baseline",
    ROOT / "tools" / "fetch_assets.py",
)


@pytest.fixture(autouse=True)
def _isolate_fetch_assets_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("U2NET_HOME", str(tmp_path / "u2net"))
    monkeypatch.setenv(
        "VF_STUDIO_APPROVED_DIR", str(tmp_path / "approved_env")
    )
    monkeypatch.delenv("VF_U2NET_SHA256", raising=False)


# -- vf_core.mcp_protocol: payloads e decodificação ---------------------------------------------


def test_mcp_error_payload_reference() -> None:
    details = {"stage": "decup", "trace": [1, 2]}
    payload = mcp_error_payload("decup_failed", "falha", details)
    assert payload == {
        "code": "decup_failed",
        "message": "falha",
        "details": {"stage": "decup", "trace": [1, 2]},
    }
    assert payload["details"] is not details
    assert mcp_error_payload("", "", None) == {
        "code": "error",
        "message": "",
        "details": {},
    }


@pytest.mark.parametrize(
    ("result", "tool_name", "expected"),
    [
        ({"ok": True}, "vf-cut", None),
        ("not-json", "vf-cut", None),
        ("[1, 2]", "", None),
        ('{"code":"x","message":"y"}', "", None),
        ("{invalid", "", None),
        (
            {"code": "c", "message": "m", "details": {"k": 1}},
            "",
            {"code": "c", "message": "m", "details": {"k": 1}},
        ),
        (
            {
                "ok": False,
                "errors": [
                    {"code": "E1", "message": "primeiro"},
                    {"error_code": "E2"},
                    "texto",
                ],
                "output_dir": "saida",
                "warnings": ["w1"],
            },
            "studio_run",
            {
                "code": "E1",
                "message": "primeiro",
                "details": {
                    "tool": "studio_run",
                    "error_count": 3,
                    "errors": [
                        {"code": "E1", "message": "primeiro"},
                        {"error_code": "E2"},
                        "texto",
                    ],
                    "output_dir": "saida",
                    "warnings": ["w1"],
                },
            },
        ),
        (
            {
                "ok": False,
                "error_code": "E3",
                "error": "boom",
                "stage": "decup",
            },
            "vf-decUP",
            {
                "code": "E3",
                "message": "boom",
                "details": {"stage": "decup", "tool": "vf-decUP"},
            },
        ),
        (
            {"ok": False, "error_code": "E4"},
            "tool",
            {
                "code": "E4",
                "message": "E4",
                "details": {"tool": "tool"},
            },
        ),
        (
            '{"code":"from_json","message":"json msg","details":{"a":1}}',
            "tool",
            {
                "code": "from_json",
                "message": "json msg",
                "details": {"a": 1},
            },
        ),
    ],
)
def test_protocol_error_payload_from_result_reference(
    result: Any,
    tool_name: str,
    expected: dict[str, Any] | None,
) -> None:
    assert (
        protocol_error_payload_from_result(result, tool_name=tool_name)
        == expected
    )


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (
            ValueError("boom"),
            {
                "code": "validation_error",
                "message": "boom",
                "details": {"tool": "tool", "exception_type": "ValueError"},
            },
        ),
        (
            FileNotFoundError("missing"),
            {
                "code": "file_not_found",
                "message": "missing",
                "details": {
                    "tool": "tool",
                    "exception_type": "FileNotFoundError",
                },
            },
        ),
        (
            PermissionError("denied"),
            {
                "code": "permission_denied",
                "message": "denied",
                "details": {
                    "tool": "tool",
                    "exception_type": "PermissionError",
                },
            },
        ),
        (
            TimeoutError("late"),
            {
                "code": "timeout",
                "message": "late",
                "details": {"tool": "tool", "exception_type": "TimeoutError"},
            },
        ),
        (
            RuntimeError("Unknown tool: x"),
            {
                "code": "unknown_tool",
                "message": "Unknown tool: x",
                "details": {"tool": "tool", "exception_type": "RuntimeError"},
            },
        ),
        (
            RuntimeError('{"code":"c","message":"m","details":{"x":1}}'),
            {
                "code": "c",
                "message": "m",
                "details": {"x": 1, "tool": "tool"},
            },
        ),
    ],
)
def test_protocol_error_payload_from_exception_reference(
    exc: BaseException,
    expected: dict[str, Any],
) -> None:
    assert protocol_error_payload_from_exception(exc, tool_name="tool") == expected


def test_protocol_error_payload_from_exception_coded_and_pydantic() -> None:
    class CodedError(RuntimeError):
        def __init__(self) -> None:
            super().__init__("coded")
            self.code = "custom_code"
            self.stderr_tail = "tail"
            self.stage = "decup"
            self.details = {"a": 1}

    assert protocol_error_payload_from_exception(
        CodedError(), tool_name="t"
    ) == {
        "code": "custom_code",
        "message": "coded",
        "details": {
            "tool": "t",
            "exception_type": "CodedError",
            "stderr_tail": "tail",
            "stage": "decup",
            "a": 1,
        },
    }
    assert protocol_error_payload_from_exception(ValueError("x")) == {
        "code": "validation_error",
        "message": "x",
        "details": {"tool": "", "exception_type": "ValueError"},
    }
    with pytest.raises(ValidationError) as excinfo:
        MotionGraphicSpec(template="kpi_counter", params={})
    assert protocol_error_payload_from_exception(
        excinfo.value, tool_name="motion_render"
    ) == {
        "code": "invalid_params",
        "message": "1 validation error for MotionGraphicSpec",
        "details": {
            "tool": "motion_render",
            "errors": [
                {
                    "loc": [],
                    "msg": (
                        "Value error, "
                        "missing_template_param:kpi_counter:value_to"
                    ),
                    "type": "value_error",
                }
            ],
            "exception_type": "ValidationError",
        },
    }


def test_decode_mcp_tool_result_reference() -> None:
    assert decode_mcp_tool_result({"structuredContent": {"ok": True}}) == {
        "ok": True
    }
    assert decode_mcp_tool_result(
        {
            "structured_content": {"a": 1},
            "content": [{"type": "text", "text": "ignorado"}],
        }
    ) == {"a": 1}
    assert decode_mcp_tool_result(
        {"content": [{"type": "text", "text": '{"ok": true}'}]}
    ) == {"ok": True}
    assert decode_mcp_tool_result(
        {
            "content": [
                {"type": "text", "text": '{"a": 1}'},
                {"type": "text", "text": "[2, 3]"},
            ]
        }
    ) == [{"a": 1}, [2, 3]]
    assert decode_mcp_tool_result(
        {"content": [{"type": "text", "text": "plain text"}]}
    ) == "plain text"
    assert decode_mcp_tool_result(
        {
            "content": [
                {"type": "text", "text": '{"a": 1}'},
                {"type": "text", "text": "not json"},
            ]
        }
    ) == ['{"a": 1}', "not json"]
    assert decode_mcp_tool_result({"plain": "mapping"}) == {
        "plain": "mapping"
    }
    assert decode_mcp_tool_result(
        SimpleNamespace(structured_content={"x": 1})
    ) == {"x": 1}
    assert decode_mcp_tool_result(SimpleNamespace(data={"d": 1})) == {"d": 1}
    assert decode_mcp_tool_result(
        SimpleNamespace(
            content=[SimpleNamespace(type="text", text="[1, 2]")]
        )
    ) == [1, 2]
    assert decode_mcp_tool_result("raw") == "raw"


def test_compute_mcp_latency_stats_reference() -> None:
    assert compute_mcp_latency_stats([]) == {
        "count": 0,
        "avg_ms": 0.0,
        "p95_ms": 0.0,
        "max_ms": 0.0,
    }
    assert compute_mcp_latency_stats([0.1, 0.2, 0.3]) == {
        "count": 3,
        "avg_ms": 200.0,
        "p95_ms": 300.0,
        "max_ms": 300.0,
    }
    assert compute_mcp_latency_stats([0.001, 0.002, 0.01]) == {
        "count": 3,
        "avg_ms": 4.333,
        "p95_ms": 10.0,
        "max_ms": 10.0,
    }


def test_mcp_client_session_tool_timeout_sec_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VF_MCP_HEAVY_TIMEOUT_SEC", raising=False)
    session = McpClientSession("baseline", ["python", "-c", "pass"])
    assert session.tool_timeout_sec("health") == MCP_LIGHT_TIMEOUT_SEC
    assert session.tool_timeout_sec("studio_run") == MCP_HEAVY_TIMEOUT_SEC
    assert session.tool_timeout_sec("STUDIO_ANALYZE", timeout_sec=12.5) == 12.5
    assert session.tool_timeout_sec("probe", timeout_sec=0.0001) == 0.001
    monkeypatch.setenv("VF_MCP_HEAVY_TIMEOUT_SEC", "42.5")
    assert session.tool_timeout_sec("render_html") == 42.5
    monkeypatch.setenv("VF_MCP_HEAVY_TIMEOUT_SEC", "abc")
    assert session.tool_timeout_sec("render_html") == MCP_HEAVY_TIMEOUT_SEC


# -- vf_vault.extractors.web_utils -------------------------------------------------------------


def test_detect_block_reason_reference() -> None:
    assert (
        detect_block_reason(403, "Just a moment...", "Verify you are human")
        == "cloudflare_or_bot_challenge"
    )
    assert (
        detect_block_reason(200, "Checking your browser", "corpo qualquer")
        == "cloudflare_or_bot_challenge"
    )
    assert (
        detect_block_reason(200, "Artigo", "Access Denied apenas no corpo")
        == "cloudflare_or_bot_challenge"
    )
    long_body = (
        "Este artigo menciona Cloudflare e access denied em prosa. " * 100
    )
    assert len(long_body) >= 4000
    assert detect_block_reason(200, "Meet Skydive", long_body) is None
    assert detect_block_reason(200, "Artigo Técnico", "palavra " * 40000) is None
    assert detect_block_reason(403, "Blocked", "curto") == "http_403_blocked"
    assert detect_block_reason(503, "Indisponível", "x" * 2499) == (
        "http_503_blocked"
    )
    assert detect_block_reason(403, "Blocked", "x" * 2500) is None
    assert detect_block_reason(429, "Limite", "x" * 2500) is None
    body_3999 = "access denied" + "x" * (3999 - len("access denied"))
    body_4000 = "access denied" + "x" * (4000 - len("access denied"))
    assert len(body_3999) == 3999
    assert len(body_4000) == 4000
    assert (
        detect_block_reason(200, "Artigo", body_3999)
        == "cloudflare_or_bot_challenge"
    )
    assert detect_block_reason(200, "Artigo", body_4000) is None


def test_canonicalize_url_reference() -> None:
    assert canonicalize_url(
        " https://www.Example.com:443/a//b/?utm_source=x&b=2&a=1#frag "
    ) == "https://example.com/a/b?a=1&b=2"
    assert canonicalize_url(
        "https://www.youtube.com/watch?v=def456&t=10&feature=share"
    ) == "https://www.youtube.com/watch?v=def456"
    assert canonicalize_url("https://youtu.be/abc123?t=42&si=foo") == (
        "https://www.youtube.com/watch?v=abc123"
    )
    assert canonicalize_url(
        "https://www.youtube.com/shorts/XYZ?feature=share"
    ) == "https://www.youtube.com/watch?v=XYZ"
    assert canonicalize_url(
        "https://twitter.com/user/status/12345?s=20"
    ) == "https://x.com/i/status/12345"
    assert canonicalize_url("http://Example.com:8080/path/") == (
        "http://example.com:8080/path"
    )
    assert canonicalize_url("https://example.com/") == "https://example.com/"
    assert canonicalize_url("data:video/mp4;base64,AAAA") == (
        "data-sha256:054f0d4d0960135a3a605483"
    )
    assert canonicalize_url(
        "https://example.com/page?utm_medium=x&keep=1&ref=abc"
    ) == "https://example.com/page?keep=1"
    with pytest.raises(ValueError, match="url vazia"):
        canonicalize_url("   ")
    with pytest.raises(
        ValueError, match="esquema de URL não suportado: ftp"
    ):
        canonicalize_url("ftp://example.com")
    with pytest.raises(ValueError, match="URL sem hostname"):
        canonicalize_url("https:///path")


def test_parse_text_fragment_parts_reference() -> None:
    assert parse_text_fragment_parts(
        "https://example.com/a#anchor:~:text="
        "prefix-,26%C3%97%20faster,ready,-suffix"
    ) == ("https://example.com/a", "26× faster", "ready")
    assert parse_text_fragment_parts(
        "https://example.com/a#:~:text=hello%20%20world"
    ) == ("https://example.com/a", "hello world", None)
    assert parse_text_fragment_parts(
        "https://example.com/a#:~:text=-,hello"
    ) == ("https://example.com/a", "hello", None)
    assert parse_text_fragment_parts("https://example.com/a") == (
        "https://example.com/a",
        None,
        None,
    )
    assert parse_text_fragment_parts("https://example.com/a#:~:foo=1") == (
        "https://example.com/a",
        None,
        None,
    )
    assert parse_text_fragment_parts("  https://example.com/a#frag  ") == (
        "https://example.com/a",
        None,
        None,
    )


# -- vf_mograph.models -------------------------------------------------------------------------

_VALID_TEMPLATE_PARAMS: dict[str, dict[str, Any]] = {
    "kpi_counter": {"value_to": 42},
    "bar_chart": {
        "bars": [
            {"label": "A", "value": 1},
            {"label": "B", "value": 2},
        ]
    },
    "lower_third": {"name": "Ana"},
    "news_card": {"headline": "Titulo"},
    "kinetic_title": {"title": "Titulo"},
    "callout_box": {"text": "Texto"},
    "line_chart": {
        "title": "Linha",
        "points": [{"value": 1}, {"value": 2}],
    },
    "donut_chart": {
        "title": "Donut",
        "slices": [{"value": 1}, {"value": 2}],
    },
    "comparison_table": {
        "title": "Tabela",
        "left_header": "A",
        "right_header": "B",
        "rows": [{"left": "x", "right": "y"}],
    },
    "timeline_steps": {"heading": "Etapas", "steps": ["a", "b"]},
    "quote_card": {"quote": "Citação", "author": "Autor"},
    "bullet_checklist": {"title": "Lista", "items": ["a"]},
    "code_block": {"lines": ["print(1)"]},
    "terminal_command": {"command": "ls -la"},
    "architecture_flow": {
        "nodes": [{"label": "A"}, {"label": "B"}]
    },
    "prompt_card": {"prompt": "Explique"},
}

_EXPECTED_EMPTY_PARAM_ERROR: dict[str, str] = {
    "kpi_counter": "missing_template_param:kpi_counter:value_to",
    "bar_chart": "missing_template_param:bar_chart:bars",
    "lower_third": "missing_template_param:lower_third:name",
    "news_card": "missing_template_param:news_card:headline",
    "kinetic_title": "missing_template_param:kinetic_title:title",
    "callout_box": "missing_template_param:callout_box:text",
    "line_chart": "missing_template_param:line_chart:title",
    "donut_chart": "missing_template_param:donut_chart:title",
    "comparison_table": "missing_template_param:comparison_table:title",
    "timeline_steps": "missing_template_param:timeline_steps:heading",
    "quote_card": "missing_template_param:quote_card:quote",
    "bullet_checklist": "missing_template_param:bullet_checklist:title",
    "code_block": "invalid_template_param:code_block:lines",
    "terminal_command": "missing_template_param:terminal_command:command",
    "architecture_flow": "invalid_template_param:architecture_flow:nodes",
    "prompt_card": "missing_template_param:prompt_card:prompt",
}


def test_motion_graphic_spec_covers_all_16_templates() -> None:
    assert set(_VALID_TEMPLATE_PARAMS) == set(get_args(MotionTemplateKind))
    assert len(_VALID_TEMPLATE_PARAMS) == 16
    assert set(_EXPECTED_EMPTY_PARAM_ERROR) == set(_VALID_TEMPLATE_PARAMS)


@pytest.mark.parametrize("template", sorted(_VALID_TEMPLATE_PARAMS))
def test_motion_graphic_spec_accepts_valid_template_reference(
    template: str,
) -> None:
    params = _VALID_TEMPLATE_PARAMS[template]
    spec = MotionGraphicSpec(template=template, params=params)
    assert spec.template == template
    assert spec.params == params
    assert spec.dock == "auto"
    assert spec.duration_sec == 3.5
    assert spec.width == 1920
    assert spec.height == 1080
    assert spec.fps == 30
    assert spec.aspect_preset == "landscape_16_9"
    assert spec.alpha_format == "webm"
    assert spec.peak_frame_ms == 560


@pytest.mark.parametrize("template", sorted(_EXPECTED_EMPTY_PARAM_ERROR))
def test_motion_graphic_spec_rejects_missing_required_params(
    template: str,
) -> None:
    with pytest.raises(ValidationError) as excinfo:
        MotionGraphicSpec(template=template, params={})
    first = excinfo.value.errors()[0]
    assert first["loc"] == ()
    assert first["type"] == "value_error"
    assert first["msg"] == (
        f"Value error, {_EXPECTED_EMPTY_PARAM_ERROR[template]}"
    )


@pytest.mark.parametrize(
    ("template", "params", "message"),
    [
        ("line_chart", {"title": "L"}, "line_chart_requires_two_points"),
        (
            "donut_chart",
            {"title": "D", "slices": [{"value": 0}, {"value": 0}]},
            "donut_chart_positive_values_required",
        ),
        (
            "comparison_table",
            {
                "title": "T",
                "left_header": "L",
                "right_header": "R",
            },
            "missing_template_param:comparison_table:rows",
        ),
        (
            "kpi_counter",
            {"value_to": "abc"},
            "invalid_template_param:kpi_counter:value_to",
        ),
        (
            "timeline_steps",
            {"heading": "H", "steps": ["unico"]},
            "invalid_template_param:timeline_steps:steps",
        ),
    ],
)
def test_motion_graphic_spec_param_error_messages_reference(
    template: str,
    params: dict[str, Any],
    message: str,
) -> None:
    with pytest.raises(ValidationError) as excinfo:
        MotionGraphicSpec(template=template, params=params)
    assert excinfo.value.errors()[0]["msg"] == f"Value error, {message}"


# -- vf_captions.cli ---------------------------------------------------------------------------


def test_captions_parse_range_reference() -> None:
    assert captions_cli._parse_range("1:2") == {
        "start_sec": 1.0,
        "end_sec": 2.0,
    }
    assert captions_cli._parse_range("1.5:2.5:wide") == {
        "start_sec": 1.5,
        "end_sec": 2.5,
        "preset": "wide",
    }
    assert captions_cli._parse_range("0:10:") == {
        "start_sec": 0.0,
        "end_sec": 10.0,
    }
    assert captions_cli._parse_range(" 1 : 2 ") == {
        "start_sec": 1.0,
        "end_sec": 2.0,
    }


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("1", "invalid range: '1'; use START:END[:PRESET]"),
        ("1:2:3:4", "invalid range: '1:2:3:4'; use START:END[:PRESET]"),
        (
            "nan:2",
            "invalid range: 'nan:2'; use START:END[:PRESET] with finite "
            "0 <= START < END",
        ),
        (
            "0:inf",
            "invalid range: '0:inf'; use START:END[:PRESET] with finite "
            "0 <= START < END",
        ),
        (
            "-1:2",
            "invalid range: '-1:2'; use START:END[:PRESET] with finite "
            "0 <= START < END",
        ),
        (
            "2:2",
            "invalid range: '2:2'; use START:END[:PRESET] with finite "
            "0 <= START < END",
        ),
        (
            "3:2",
            "invalid range: '3:2'; use START:END[:PRESET] with finite "
            "0 <= START < END",
        ),
    ],
)
def test_captions_parse_range_rejects_invalid_reference(
    raw: str,
    message: str,
) -> None:
    with pytest.raises(ValueError) as excinfo:
        captions_cli._parse_range(raw)
    assert str(excinfo.value) == message


def test_captions_parse_text_corrections_reference(tmp_path: Path) -> None:
    assert captions_cli._parse_text_corrections('{"casa": "caza"}') == {
        "casa": "caza"
    }
    assert captions_cli._parse_text_corrections('{"numero": 42}') == {
        "numero": "42"
    }
    path = tmp_path / "corrections.json"
    path.write_text('{"teh": "the"}', encoding="utf-8-sig")
    assert captions_cli._parse_text_corrections(f"@{path}") == {"teh": "the"}
    with pytest.raises(
        ValueError, match="--text-corrections must be a JSON object"
    ):
        captions_cli._parse_text_corrections("[]")


# -- tools.fetch_assets ------------------------------------------------------------------------


def test_fetch_assets_init_approved_and_status_reference(
    tmp_path: Path,
) -> None:
    approved = tmp_path / "approved_env"
    expected_readmes = [
        str(approved / kind / "LEIA-ME.txt")
        for kind in ("sfx", "music", "broll")
    ]
    expected_folders = [
        str(approved / kind) for kind in ("sfx", "music", "broll")
    ]
    first = fetch_assets.init_approved()
    assert first == {
        "ok": True,
        "approved_root": str(approved),
        "readmes_created": expected_readmes,
        "folders": expected_folders,
    }
    for kind in ("sfx", "music", "broll"):
        readme = approved / kind / "LEIA-ME.txt"
        assert readme.read_text(encoding="utf-8") == (
            f"Pasta de midia aprovada ({kind}) do VF Studio.\n"
            "Arquivos aqui sao usados localmente pelos provedores "
            "vf-audio/vf-broll (source_mode).\n"
        )
    assert fetch_assets.init_approved() == {
        "ok": True,
        "approved_root": str(approved),
        "readmes_created": [],
        "folders": expected_folders,
    }
    matte_path = tmp_path / "u2net" / fetch_assets.MATTE_FILENAME
    assert fetch_assets.assets_status() == {
        "ok": True,
        "approved_root": str(approved),
        "approved_counts": {"sfx": 0, "music": 0, "broll": 0},
        "matte": {
            "path": str(matte_path),
            "cached": False,
            "size_bytes": 0,
        },
    }
    (approved / "sfx" / "whoosh.wav").write_bytes(b"x" * 10)
    (approved / "sfx" / "note.txt").write_text("ignorado", encoding="utf-8")
    (approved / "sfx" / ".hidden.wav").write_bytes(b"x" * 10)
    (approved / "sfx" / "empty.wav").write_bytes(b"")
    (approved / "music" / "nested").mkdir(parents=True)
    (approved / "music" / "nested" / "track.mp3").write_bytes(b"y" * 5)
    matte_path.parent.mkdir(parents=True)
    matte_path.write_bytes(b"m" * 7)
    assert fetch_assets.assets_status() == {
        "ok": True,
        "approved_root": str(approved),
        "approved_counts": {"sfx": 1, "music": 1, "broll": 0},
        "matte": {
            "path": str(matte_path),
            "cached": True,
            "size_bytes": 7,
        },
    }


def test_fetch_assets_fetch_matte_reference(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = (bytes(range(256)) * 3907)[:1_000_001]
    dest = tmp_path / "u2net" / fetch_assets.MATTE_FILENAME
    calls: list[tuple[str, Path]] = []

    def _fake_get(url: str, target: Path) -> None:
        calls.append((url, target))
        target.write_bytes(data)

    monkeypatch.setenv("VF_U2NET_SHA256", hashlib.sha256(data).hexdigest())
    downloaded = fetch_assets.fetch_matte(http_get_fn=_fake_get)
    assert downloaded == {
        "ok": True,
        "status": "downloaded",
        "path": str(dest),
        "size_bytes": 1_000_001,
    }
    assert dest.read_bytes() == data
    assert len(calls) == 1
    called_url, temporary = calls[0]
    assert called_url == fetch_assets.MATTE_URL
    assert temporary.parent == dest.parent
    assert temporary.name.startswith(f".{dest.name}.")
    assert temporary.name.endswith(".tmp")
    assert not temporary.exists()
    assert [p for p in dest.parent.iterdir() if p.name.endswith(".tmp")] == []

    cached = fetch_assets.fetch_matte(http_get_fn=_fake_get)
    assert cached == {
        "ok": True,
        "status": "already_cached",
        "path": str(dest),
        "size_bytes": 1_000_001,
    }
    assert len(calls) == 1

    monkeypatch.setenv("VF_U2NET_SHA256", "0" * 64)
    mismatch = fetch_assets.fetch_matte(force=True, http_get_fn=_fake_get)
    assert mismatch == {
        "ok": False,
        "status": "download_invalid",
        "error_code": "matte_sha256_mismatch",
        "path": str(dest),
        "size_bytes": 1_000_001,
    }
    assert len(calls) == 2
    assert dest.read_bytes() == data
    assert [p for p in dest.parent.iterdir() if p.name.endswith(".tmp")] == []


def test_fetch_assets_fetch_matte_failure_modes_reference(
    tmp_path: Path,
) -> None:
    dest = tmp_path / "u2net" / fetch_assets.MATTE_FILENAME

    def _tiny_get(url: str, target: Path) -> None:
        target.write_bytes(b"x" * 10)

    assert fetch_assets.fetch_matte(http_get_fn=_tiny_get) == {
        "ok": False,
        "status": "download_invalid",
        "error_code": "matte_download_invalid",
        "path": str(dest),
        "size_bytes": 10,
    }
    assert not dest.exists()
    assert [p for p in dest.parent.iterdir() if p.name.endswith(".tmp")] == []

    def _failing_get(url: str, target: Path) -> None:
        raise OSError("disk full")

    assert fetch_assets.fetch_matte(http_get_fn=_failing_get) == {
        "ok": False,
        "status": "download_failed",
        "error_code": "matte_download_failed",
        "error": "disk full",
        "path": str(dest),
    }
    assert not dest.exists()
    assert [p for p in dest.parent.iterdir() if p.name.endswith(".tmp")] == []
