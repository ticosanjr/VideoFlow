"""Testes da Fase 2 v0.8: captura web com sessão real e destaque de passagem."""

from __future__ import annotations

import json
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from broll_factory.extractors.web import (
    WebBlockedError,
    WebSessionConfig,
    capture_website,
    capture_website_passages,
)

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None,
    reason="ffmpeg ausente (Playwright usa Chromium próprio, mas o pacote exige)",
)

_SPACER = '<div style="height:520px"></div>'
_LONG_PAGE = (
    "<!DOCTYPE html><html><head><title>Long Article</title></head><body>"
    "<h1>December 14, 2026 release notes</h1>"
    + _SPACER * 3
    + "<p><span>26×</span> faster than ever before.</p>"
    + _SPACER * 5
    + "<table><tr><td>Pro 100:</td><td>5 hours/week</td></tr></table>"
    + "</body></html>"
)


class _Handler(BaseHTTPRequestHandler):
    counts: dict[str, int] = {}

    def do_GET(self) -> None:
        type(self).counts[self.path] = type(self).counts.get(self.path, 0) + 1
        if self.path == "/blocked":
            body = (
                b"<html><head><title>Just a moment...</title></head>"
                b"<body><p>Verify you are human</p></body></html>"
            )
            self.send_response(403)
        elif self.path == "/auth-check":
            cookie = self.headers.get("Cookie") or ""
            if "session=abc123" in cookie:
                body = (
                    b"<html><head><title>Authenticated Area</title></head>"
                    b"<body><h1>Welcome authenticated</h1></body></html>"
                )
                self.send_response(200)
            else:
                body = (
                    b"<html><head><title>Login required</title></head>"
                    b"<body><p>please login</p></body></html>"
                )
                self.send_response(401)
        else:
            body = _LONG_PAGE.encode()
            self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@contextmanager
def _server() -> Iterator[str]:
    _Handler.counts = {}
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture()
def base_url() -> Iterator[str]:
    with _server() as base:
        yield base


def test_capture_highlight_top_cross_node_and_footer(
    tmp_path: Path, base_url: str
) -> None:
    session = WebSessionConfig(challenge_wait_sec=0.0)
    top = capture_website(
        base_url + "/long",
        tmp_path / "top",
        highlight_text="December 14, 2026",
        session=session,
    )
    assert top.highlight_found is True
    assert top.screenshot_path.exists()

    cross = capture_website(
        base_url + "/long",
        tmp_path / "cross",
        highlight_text="26× faster",
        session=session,
    )
    assert cross.highlight_found is True

    footer = capture_website(
        base_url + "/long",
        tmp_path / "footer",
        highlight_text="Pro 100: 5 hours/week",
        session=session,
    )
    assert footer.highlight_found is True
    assert footer.recommended_scroll_start_pct > top.recommended_scroll_start_pct + 0.3


def test_capture_website_passages_single_load(tmp_path: Path, base_url: str) -> None:
    session = WebSessionConfig(challenge_wait_sec=0.0)
    results = capture_website_passages(
        base_url + "/multi",
        ["December 14, 2026", "26× faster", "Pro 100: 5 hours/week"],
        tmp_path / "passages",
        session=session,
    )
    assert _Handler.counts.get("/multi") == 1
    assert len(results) == 3
    assert all(result.highlight_found for result in results)
    paths = [result.screenshot_path for result in results]
    assert len(set(paths)) == 3
    assert all(path.exists() for path in paths)


def test_capture_blocked_page_fails_closed_without_png(
    tmp_path: Path, base_url: str
) -> None:
    out_dir = tmp_path / "blocked-out"
    with pytest.raises(WebBlockedError) as exc_info:
        capture_website(
            base_url + "/blocked",
            out_dir,
            session=WebSessionConfig(challenge_wait_sec=1.0),
        )
    assert exc_info.value.reason == "cloudflare_or_bot_challenge"
    assert "web-login" in str(exc_info.value)
    assert list(out_dir.glob("*.png")) == []


def test_storage_state_cookie_is_sent(tmp_path: Path, base_url: str) -> None:
    state_path = tmp_path / "state.json"
    state_path.write_text(
        json.dumps(
            {
                "cookies": [
                    {
                        "name": "session",
                        "value": "abc123",
                        "domain": "127.0.0.1",
                        "path": "/",
                        "expires": -1,
                        "httpOnly": False,
                        "secure": False,
                        "sameSite": "Lax",
                    }
                ],
                "origins": [],
            }
        ),
        encoding="utf-8",
    )
    session = WebSessionConfig(
        storage_state_path=state_path, challenge_wait_sec=0.0
    )
    result = capture_website(
        base_url + "/auth-check", tmp_path / "auth", session=session
    )
    assert "Authenticated" in result.title

    with pytest.raises(WebBlockedError):
        capture_website(
            base_url + "/auth-check",
            tmp_path / "auth-anon",
            session=WebSessionConfig(challenge_wait_sec=0.0),
        )
