"""Testes do utilitário scripts/free_port.py (launcher Windows v0.13.2)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any, cast

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _load_module() -> Any:
    script_path = ROOT / "scripts" / "free_port.py"
    spec = importlib.util.spec_from_file_location("free_port_v132", script_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(Any, module)


def test_parse_listening_pids_is_locale_independent_and_strict() -> None:
    module = _load_module()
    output = """
  TCP    0.0.0.0:64011          0.0.0.0:0              LISTENING       1111
  TCP    127.0.0.1:64011        0.0.0.0:0              OUVINDO         1111
  TCP    [::]:64011             [::]:0                 LISTENING       2222
  TCP    127.0.0.1:64011        127.0.0.1:55555        ESTABLISHED     3333
  TCP    127.0.0.1:54321        127.0.0.1:64011        ESTABLISHED     4444
  TCP    0.0.0.0:64012          0.0.0.0:0              LISTENING       5555
  TCP    0.0.0.0:64011          0.0.0.0:0              LISTENING       0
  UDP    0.0.0.0:64011          *:*                                    6666
"""
    assert module.parse_listening_pids(output, 64011) == [1111, 2222]
    assert module.parse_listening_pids(output, 64012) == [5555]
    assert module.parse_listening_pids("", 64011) == []


def test_find_listening_pids_parses_netstat_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    netstat = (
        "  TCP    127.0.0.1:64011    0.0.0.0:0    LISTENING    1234\n"
        "  TCP    [::]:64011         [::]:0       LISTENING    5678\n"
    )

    def fake_capture(command: list[str]) -> str:
        assert command == ["netstat", "-ano", "-p", "tcp"]
        return netstat

    monkeypatch.setattr(module.os, "name", "nt")
    monkeypatch.setattr(module, "_run_capture", fake_capture)
    assert module.find_listening_pids(64011) == [1234, 5678]


def test_cli_stops_pids_and_waits_port_release(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = _load_module()
    terminated: list[list[int]] = []
    waited: list[tuple[str, int, float]] = []

    def fake_terminate(pids: list[int]) -> list[int]:
        terminated.append(list(pids))
        return []

    def fake_wait(host: str, port: int, timeout_sec: float = 10.0) -> bool:
        waited.append((host, int(port), float(timeout_sec)))
        return True

    monkeypatch.setattr(module, "find_listening_pids", lambda port: [123, 456])
    monkeypatch.setattr(module, "terminate_pids", fake_terminate)
    monkeypatch.setattr(module, "wait_port_free", fake_wait)
    code = module.main(["--port", "64011", "--host", "127.0.0.1", "--wait", "5"])
    assert code == 0
    assert terminated == [[123, 456]]
    assert waited == [("127.0.0.1", 64011, 5.0)]
    out = capsys.readouterr().out
    assert "Encerrando servidor PID 123 na porta 64011" in out
    assert "Encerrando servidor PID 456 na porta 64011" in out
    assert "Porta 64011 liberada." in out


def test_cli_no_pids_and_pids_listing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = _load_module()
    monkeypatch.setattr(module, "find_listening_pids", lambda port: [])
    monkeypatch.setattr(module, "port_in_use", lambda host, port, timeout=0.4: False)
    assert module.main(["--port", "64011"]) == 0
    assert "Nenhum servidor ouvindo na porta 64011." in capsys.readouterr().out

    monkeypatch.setattr(module, "find_listening_pids", lambda port: [999, 1000])
    assert module.main(["--port", "64011", "--pids"]) == 0
    assert capsys.readouterr().out.strip() == "999 1000"

    monkeypatch.setattr(module, "find_listening_pids", lambda port: [])
    monkeypatch.setattr(module, "port_in_use", lambda host, port, timeout=0.4: True)
    assert module.main(["--port", "64011"]) == 1
    assert "em uso, mas o processo nao foi identificado" in capsys.readouterr().err


def test_cli_reports_failure_when_port_remains_busy(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = _load_module()
    monkeypatch.setattr(module, "find_listening_pids", lambda port: [123])
    monkeypatch.setattr(module, "terminate_pids", lambda pids: [123])
    monkeypatch.setattr(
        module,
        "wait_port_free",
        lambda host, port, timeout_sec=10.0: False,
    )
    assert module.main(["--port", "64011"]) == 1
    captured = capsys.readouterr()
    assert "porta 64011 continua em uso" in captured.err
    assert "falha ao encerrar o PID 123" in captured.err
