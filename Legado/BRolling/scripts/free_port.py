"""Localiza e encerra processos ouvindo em uma porta TCP local.

Usado pelo launcher Windows ``broll-factory.bat`` para garantir que uma
instância antiga do servidor não continue servindo a UI após uma atualização.
No Windows usa ``netstat -ano -p tcp`` + ``taskkill /T /F`` (stdlib apenas);
em Linux/macOS tenta ``lsof`` como cortesia para desenvolvimento/testes.
"""

from __future__ import annotations

import argparse
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Sequence

_FOREIGN_ZERO = frozenset(
    {"0.0.0.0:0", "[::]:0", "*:*", "0.0.0.0:*", "[::]:*"}
)


def parse_listening_pids(netstat_output: str, port: int) -> list[int]:
    """Extrai PIDs únicos de linhas ``LISTEN`` do ``netstat -ano -p tcp``.

    Não depende do texto localizado do estado: sockets em escuta têm endereço
    remoto zero (``0.0.0.0:0``/``[::]:0``), o que evita confundir conexões
    de saída que usem a mesma porta como porta efêmera local.
    """
    suffix = f":{int(port)}"
    pids: list[int] = []
    for line in netstat_output.splitlines():
        parts = line.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        local_address = parts[1]
        foreign_address = parts[2]
        pid_text = parts[4]
        if not local_address.endswith(suffix):
            continue
        if foreign_address not in _FOREIGN_ZERO:
            continue
        if not pid_text.isdigit():
            continue
        pid = int(pid_text)
        if pid > 0 and pid not in pids:
            pids.append(pid)
    return pids


def _run_capture(command: Sequence[str]) -> str:
    try:
        result = subprocess.run(
            list(command),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return ""
    return result.stdout or ""


def find_listening_pids(port: int) -> list[int]:
    """Lista PIDs ouvindo na porta TCP informada no sistema atual."""
    if os.name == "nt":
        return parse_listening_pids(
            _run_capture(["netstat", "-ano", "-p", "tcp"]), int(port)
        )
    output = _run_capture(
        ["lsof", "-nP", f"-iTCP:{int(port)}", "-sTCP:LISTEN", "-t"]
    )
    pids: list[int] = []
    for line in output.splitlines():
        text = line.strip()
        if not text.isdigit():
            continue
        pid = int(text)
        if pid > 0 and pid not in pids:
            pids.append(pid)
    return pids


def terminate_pids(pids: Sequence[int]) -> list[int]:
    """Encerra a árvore de cada PID; retorna os PIDs que falharam."""
    failures: list[int] = []
    for raw_pid in pids:
        pid = int(raw_pid)
        if os.name == "nt":
            try:
                result = subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=False,
                )
            except OSError:
                failures.append(pid)
                continue
            if result.returncode not in (0, 128):
                failures.append(pid)
            continue
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            continue
        except OSError:
            failures.append(pid)
    return failures


def port_in_use(host: str, port: int, timeout: float = 0.4) -> bool:
    """Retorna ``True`` se houver um listener TCP aceitando conexão."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def wait_port_free(host: str, port: int, timeout_sec: float = 10.0) -> bool:
    """Aguarda a porta fechar; retorna ``False`` se o prazo expirar."""
    deadline = time.monotonic() + max(0.0, float(timeout_sec))
    while True:
        if not port_in_use(host, port):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.25)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Para servidores ouvindo em uma porta TCP e libera a porta."
    )
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--wait", type=float, default=10.0)
    parser.add_argument(
        "--pids",
        action="store_true",
        help="apenas lista os PIDs encontrados, sem encerrar",
    )
    args = parser.parse_args(argv)
    port = int(args.port)
    host = str(args.host or "127.0.0.1")
    pids = find_listening_pids(port)
    if args.pids:
        print(" ".join(str(pid) for pid in pids))
        return 0
    if not pids:
        if port_in_use(host, port):
            print(
                f"ERRO: porta {port} em uso, mas o processo nao foi identificado.",
                file=sys.stderr,
            )
            return 1
        print(f"Nenhum servidor ouvindo na porta {port}.")
        return 0
    for pid in pids:
        print(f"Encerrando servidor PID {pid} na porta {port}...")
    failures = terminate_pids(pids)
    for pid in failures:
        print(
            f"Aviso: falha ao encerrar o PID {pid}; execute como administrador.",
            file=sys.stderr,
        )
    if not wait_port_free(host, port, timeout_sec=float(args.wait)):
        print(
            f"ERRO: porta {port} continua em uso apos encerrar os processos.",
            file=sys.stderr,
        )
        return 1
    print(f"Porta {port} liberada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
