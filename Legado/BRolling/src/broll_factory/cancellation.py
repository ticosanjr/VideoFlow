"""Cancelamento cooperativo: operações longas checam o evento entre passos."""

from __future__ import annotations

import threading


class OperationCancelledError(RuntimeError):
    """Operação interrompida pelo usuário (cancelamento cooperativo)."""


def check_cancelled(cancel_event: threading.Event | None, stage: str = "") -> None:
    """Lança ``OperationCancelledError`` se o evento de cancelamento estiver setado."""
    if cancel_event is not None and cancel_event.is_set():
        suffix = f" ({stage})" if stage else ""
        raise OperationCancelledError(f"operação cancelada pelo usuário{suffix}")


__all__ = ["OperationCancelledError", "check_cancelled"]
