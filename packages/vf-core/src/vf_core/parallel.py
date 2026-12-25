"""Small deterministic bounded-parallel helpers for I/O/worker fan-out."""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import TypeVar

T = TypeVar("T")
R = TypeVar("R")


def bounded_worker_count(
    item_count: int,
    *,
    max_workers: int | None = None,
    limit: int = 4,
) -> int:
    """Return ``min(limit, cpu_count or 1, item_count)`` (or explicit value)."""
    items = max(0, int(item_count))
    if items <= 1:
        return max(1, items)
    cap = max(1, int(limit))
    if max_workers is not None:
        return max(1, min(int(max_workers), items))
    return max(1, min(cap, os.cpu_count() or 1, items))


def run_parallel_ordered(
    items: Sequence[T],
    worker_fn: Callable[[T], R],
    *,
    max_workers: int | None = None,
    limit: int = 4,
) -> list[R]:
    """Run independent jobs concurrently and return results in input order.

    Any worker exception cancels pending futures and propagates fail-closed;
    successful results are only returned after every item completes.
    """
    values = list(items)
    if not values:
        return []
    workers = bounded_worker_count(
        len(values),
        max_workers=max_workers,
        limit=limit,
    )
    if workers <= 1 or len(values) == 1:
        return [worker_fn(value) for value in values]
    executor = ThreadPoolExecutor(max_workers=workers)
    futures = {
        executor.submit(worker_fn, value): index
        for index, value in enumerate(values)
    }
    results: list[R | None] = [None] * len(values)
    try:
        for future in as_completed(futures):
            index = futures[future]
            results[index] = future.result()
    except BaseException:
        for future in futures:
            future.cancel()
        executor.shutdown(wait=False, cancel_futures=True)
        raise
    executor.shutdown(wait=True)
    return [result for result in results]  # type: ignore[misc]


__all__ = ["bounded_worker_count", "run_parallel_ordered"]
