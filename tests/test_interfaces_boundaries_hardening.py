"""Fase 3: hardening de rede, download seguro e bordas CLI/modelos."""

from __future__ import annotations

import builtins
import http.client
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx
import pytest
from pydantic import ValidationError
from vf_captions import cli as captions_cli
from vf_decup import setup_local as decup_setup_local
from vf_mograph.models import MotionPlacement, TextBehindSpec
from vf_vault import http_utils

ROOT = Path(__file__).resolve().parents[1]


def _load_module(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fetch_assets = _load_module(
    "vf_fetch_assets_phase3",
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


def _raise_broken_pipe(*_args: Any, **_kwargs: Any) -> Any:
    raise BrokenPipeError


# -- tools/fetch_assets.py ---------------------------------------------------------------------


def test_fetch_matte_rejects_non_http_url_and_redirect(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dest = tmp_path / "u2net" / fetch_assets.MATTE_FILENAME
    invalid = fetch_assets.fetch_matte(
        url="file:///etc/passwd",
        force=True,
    )
    assert invalid == {
        "ok": False,
        "status": "download_invalid",
        "error_code": "matte_invalid_url",
        "path": str(dest),
    }
    assert not (tmp_path / "u2net").exists()

    class FakeRedirectResponse:
        headers: dict[str, str] = {}

        def geturl(self) -> str:
            return "ftp://example.invalid/matte.onnx"

        def read(self, _size: int = -1) -> bytes:
            return b""

        def __enter__(self) -> FakeRedirectResponse:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    monkeypatch.setattr(
        fetch_assets.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: FakeRedirectResponse(),
    )
    redirected = fetch_assets.fetch_matte(force=True)
    assert redirected["ok"] is False
    assert redirected["status"] == "download_failed"
    assert redirected["error_code"] == "matte_invalid_redirect"
    assert "matte_invalid_redirect" in redirected["error"]
    assert not dest.exists()
    assert [
        path
        for path in dest.parent.iterdir()
        if path.name.endswith(".tmp")
    ] == []


def test_fetch_matte_rejects_oversized_content_length_and_body(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dest = tmp_path / "u2net" / fetch_assets.MATTE_FILENAME

    class OversizedHeaderResponse:
        headers = {
            "Content-Length": str(fetch_assets._MAX_MATTE_BYTES + 1)
        }

        def geturl(self) -> str:
            return "https://example.com/matte.onnx"

        def read(self, _size: int = -1) -> bytes:
            raise AssertionError("nao deve ler corpo apos Content-Length")

        def __enter__(self) -> OversizedHeaderResponse:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    monkeypatch.setattr(
        fetch_assets.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: OversizedHeaderResponse(),
    )
    payload = fetch_assets.fetch_matte(force=True)
    assert payload["ok"] is False
    assert payload["status"] == "download_failed"
    assert payload["error_code"] == "matte_download_too_large"
    assert not dest.exists()

    monkeypatch.setattr(fetch_assets, "_MAX_MATTE_BYTES", 16)

    class OversizedBodyResponse:
        headers: dict[str, str] = {}

        def geturl(self) -> str:
            return "https://example.com/matte.onnx"

        def read(self, size: int = -1) -> bytes:
            if size < 0:
                return b"x" * 17
            return b"x" * min(size, 17)

        def __enter__(self) -> OversizedBodyResponse:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    monkeypatch.setattr(
        fetch_assets.urllib.request,
        "urlopen",
        lambda *_args, **_kwargs: OversizedBodyResponse(),
    )
    body_payload = fetch_assets.fetch_matte(force=True)
    assert body_payload["ok"] is False
    assert body_payload["error_code"] == "matte_download_too_large"
    assert not dest.exists()
    assert [
        path
        for path in dest.parent.iterdir()
        if path.name.endswith(".tmp")
    ] == []


def test_fetch_matte_handles_http_exception_and_cleans_tmp(
    tmp_path: Path,
) -> None:
    dest = tmp_path / "u2net" / fetch_assets.MATTE_FILENAME
    seen_targets: list[Path] = []

    def _incomplete_get(_url: str, target: Path) -> None:
        seen_targets.append(target)
        target.write_bytes(b"partial")
        raise http.client.IncompleteRead(b"partial")

    payload = fetch_assets.fetch_matte(
        force=True,
        http_get_fn=_incomplete_get,
    )
    assert payload == {
        "ok": False,
        "status": "download_failed",
        "error_code": "matte_download_failed",
        "error": str(http.client.IncompleteRead(b"partial")),
        "path": str(dest),
    }
    assert len(seen_targets) == 1
    assert seen_targets[0].parent == dest.parent
    assert not dest.exists()
    assert [
        path
        for path in dest.parent.iterdir()
        if path.name.endswith(".tmp")
    ] == []


def test_fetch_assets_default_open_dir_hardening(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = Path("approved")
    calls: list[tuple[list[str], dict[str, Any]]] = []
    for platform, opener_name in (
        ("darwin", "open"),
        ("linux", "xdg-open"),
    ):
        calls.clear()
        monkeypatch.setattr(fetch_assets.sys, "platform", platform)
        monkeypatch.setattr(
            fetch_assets.shutil,
            "which",
            lambda name, expected=opener_name: (
                f"/usr/bin/{name}" if name == expected else None
            ),
        )
        monkeypatch.setattr(
            fetch_assets.subprocess,
            "Popen",
            lambda args, **kwargs: calls.append((args, kwargs)),
        )
        fetch_assets._default_open_dir(target)
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert args == [f"/usr/bin/{opener_name}", str(target)]
        assert kwargs["stdin"] is fetch_assets.subprocess.DEVNULL
        assert kwargs["stdout"] is fetch_assets.subprocess.DEVNULL
        assert kwargs["stderr"] is fetch_assets.subprocess.DEVNULL
        assert kwargs["start_new_session"] is True

        calls.clear()
        monkeypatch.setattr(
            fetch_assets.shutil,
            "which",
            lambda _name: None,
        )
        fetch_assets._default_open_dir(target)
        assert calls == []


def test_fetch_assets_main_handles_broken_pipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(builtins, "print", _raise_broken_pipe)
    assert fetch_assets.main(["--status", "--no-open"]) == 0


# -- packages/vf-vault/src/vf_vault/http_utils.py ----------------------------------------------


def test_http_utils_validates_bounds_scheme_and_get_content_length(
    tmp_path: Path,
) -> None:
    for bad_timeout in (
        float("nan"),
        float("inf"),
        float("-inf"),
        0.0,
        -1.0,
    ):
        with pytest.raises(
            ValueError, match="timeout deve ser finito e > 0"
        ):
            http_utils.build_http_client(timeout=bad_timeout)

    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method}:{request.url}")
        return httpx.Response(200, text="ok")

    client = http_utils.build_http_client(
        transport=httpx.MockTransport(handler)
    )
    for bad_delay in (float("nan"), float("inf"), -0.1):
        with pytest.raises(ValueError):
            http_utils.request_with_retry(
                client,
                "https://example.com/x",
                retry_delays=(bad_delay,),
            )
    with pytest.raises(ValueError, match="timeout deve ser finito e > 0"):
        http_utils.request_with_retry(
            client,
            "https://example.com/x",
            timeout=float("nan"),
        )
    assert calls == []

    dest = tmp_path / "downloaded" / "file.bin"
    with pytest.raises(ValueError, match="max_bytes"):
        http_utils.download_with_limit(
            client,
            "https://example.com/x",
            dest,
            max_bytes=0,
        )
    with pytest.raises(ValueError, match="max_bytes"):
        http_utils.download_with_limit(
            client,
            "https://example.com/x",
            dest,
            max_bytes=-1,
        )
    with pytest.raises(ValueError, match="timeout deve ser finito e > 0"):
        http_utils.download_with_limit(
            client,
            "https://example.com/x",
            dest,
            timeout=float("nan"),
        )
    with pytest.raises(ValueError, match="url_invalida"):
        http_utils.download_with_limit(
            client,
            "file:///etc/passwd",
            dest,
        )
    assert not dest.parent.exists()
    assert calls == []

    state = {"gets": 0}

    def content_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "HEAD":
            return httpx.Response(405)
        state["gets"] += 1
        return httpx.Response(
            200,
            headers={"Content-Length": "99999"},
            content=b"x",
        )

    content_client = http_utils.build_http_client(
        transport=httpx.MockTransport(content_handler)
    )
    dest2 = tmp_path / "file.bin"
    with pytest.raises(http_utils.DownloadTooLargeError):
        http_utils.download_with_limit(
            content_client,
            "https://example.com/big",
            dest2,
            max_bytes=1024,
        )
    assert state["gets"] == 1
    assert not dest2.exists()
    assert [
        path
        for path in tmp_path.iterdir()
        if path.name.endswith(".tmp")
    ] == []


def test_download_with_limit_rejects_non_http_redirect_url(
    tmp_path: Path,
) -> None:
    class FakeResponse:
        status_code = 200
        headers: dict[str, str] = {}
        url = "ftp://example.invalid/file"

        def raise_for_status(self) -> None:
            return None

        def iter_bytes(self) -> Any:
            yield b"x"

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *_args: object) -> bool:
            return False

    class FakeClient:
        def __init__(self) -> None:
            self.head_calls = 0
            self.stream_calls = 0

        def head(self, _url: str, timeout: float = 0.0) -> FakeResponse:
            _ = timeout
            self.head_calls += 1
            return FakeResponse()

        def stream(
            self,
            _method: str,
            _url: str,
            timeout: float = 0.0,
        ) -> FakeResponse:
            _ = timeout
            self.stream_calls += 1
            return FakeResponse()

    client = FakeClient()
    dest = tmp_path / "redirect.bin"
    with pytest.raises(ValueError, match="url_invalida"):
        http_utils.download_with_limit(
            client,
            "https://example.com/file",
            dest,
        )
    assert client.head_calls == 1
    assert client.stream_calls == 1
    assert not dest.exists()
    assert [
        path
        for path in tmp_path.iterdir()
        if path.name.endswith(".tmp")
    ] == []


def test_http_utils_exports_retry_delay_for() -> None:
    assert "retry_delay_for" in http_utils.__all__
    assert http_utils._retry_delay_for is http_utils.retry_delay_for
    response = httpx.Response(429, headers={"Retry-After": "2"})
    assert http_utils.retry_delay_for(response, 0.5) == 2.0
    assert http_utils.retry_delay_for(httpx.Response(429), 0.5) == 0.5


# -- packages/vf-captions/src/vf_captions/cli.py -----------------------------------------------


def test_captions_cli_rejects_nonfinite_float_flags_and_empty_correction_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def _should_not_run(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("impl chamada com parametro nao finito")

    monkeypatch.setattr(
        captions_cli,
        "captions_suggest_smart_impl",
        _should_not_run,
    )
    monkeypatch.setattr(
        captions_cli,
        "captions_generate_impl",
        _should_not_run,
    )
    for flag, value in (
        ("--hook-window", "nan"),
        ("--max-coverage", "inf"),
        ("--min-gap", "-inf"),
    ):
        exit_code = captions_cli.main(
            ["suggest-smart", f"{flag}={value}"]
        )
        assert exit_code == 1
        payload = json.loads(capsys.readouterr().out)
        assert payload["ok"] is False
        assert payload["error_code"] == "validation_error"
        assert flag in payload["message"]
        assert payload["fix_hint"]

    output_dir = tmp_path / "out"
    for flag, value in (
        ("--first-seconds", "nan"),
        ("--min-gap-sec", "inf"),
        ("--tail-linger", "nan"),
        ("--min-last-word", "-inf"),
    ):
        exit_code = captions_cli.main(
            [
                "generate",
                "--output-dir",
                str(output_dir),
                f"{flag}={value}",
            ]
        )
        assert exit_code == 1
        payload = json.loads(capsys.readouterr().out)
        assert payload["ok"] is False
        assert payload["error_code"] == "validation_error"
        assert flag in payload["message"]
        assert not output_dir.exists()

    assert captions_cli._parse_text_corrections('{"casa": "caza"}') == {
        "casa": "caza"
    }
    for raw in ('{"": "x"}', '{"   ": "x"}'):
        with pytest.raises(ValueError):
            captions_cli._parse_text_corrections(raw)
    corrections_file = tmp_path / "corrections.json"
    corrections_file.write_text('{" ": "x"}', encoding="utf-8")
    with pytest.raises(ValueError):
        captions_cli._parse_text_corrections(
            f"@{corrections_file}"
        )


def test_captions_cli_handles_broken_pipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(builtins, "print", _raise_broken_pipe)
    assert captions_cli.main(["health"]) == 0


# -- packages/vf-mograph/src/vf_mograph/models.py ----------------------------------------------


@pytest.mark.parametrize(
    "bad_color",
    [
        "#fff;}</style><script>",
        "#FFF",
        "",
        "FFD60A",
        "#GGGGGG",
    ],
)
def test_mograph_models_reject_unsafe_accent_color(
    bad_color: str,
) -> None:
    with pytest.raises(ValidationError):
        TextBehindSpec(
            start_sec=0.0,
            end_sec=1.0,
            text="texto",
            accent_color=bad_color,
        )
    with pytest.raises(ValidationError):
        MotionPlacement(
            kind="text_behind",
            start_sec=0.0,
            end_sec=1.0,
            text="texto",
            accent_color=bad_color,
        )


def test_mograph_models_accept_rrggbb_accent_color() -> None:
    text_behind = TextBehindSpec(
        start_sec=0.0,
        end_sec=1.0,
        text="texto",
        accent_color="#a1B2c3",
    )
    assert text_behind.accent_color == "#a1B2c3"
    placement = MotionPlacement(
        kind="text_behind",
        start_sec=0.0,
        end_sec=1.0,
        text="texto",
        accent_color="#00FF00",
    )
    assert placement.accent_color == "#00FF00"


# -- packages/vf-decup/src/vf_decup/setup_local.py ---------------------------------------------


def test_vf_decup_setup_local_handles_broken_pipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        decup_setup_local,
        "verify_align_runtime",
        lambda: {"ok": True, "torch": "x", "torchaudio": "y"},
    )
    monkeypatch.setattr(builtins, "print", _raise_broken_pipe)
    assert decup_setup_local.main(["--check-align"]) == 0
