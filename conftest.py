"""Workspace pytest hooks for monorepo test module isolation."""

from __future__ import annotations

import importlib.util
import re
import sys
from collections import Counter
from pathlib import Path

import pytest
from _pytest.pathlib import module_name_from_path
from _pytest.python import Module

_ROOT = Path(__file__).resolve().parent


def _duplicate_test_basenames() -> set[str]:
    counts: Counter[str] = Counter()
    roots = [_ROOT / "tests", *sorted(_ROOT.glob("packages/*/tests"))]
    for root in roots:
        if not root.is_dir():
            continue
        for path in root.rglob("test_*.py"):
            if path.is_file():
                counts[path.name] += 1
    return {name for name, count in counts.items() if count > 1}


_DUPLICATE_TEST_NAMES = _duplicate_test_basenames()


class _PathUniqueModule(Module):
    """Import duplicate-basename tests under a path-unique module name."""

    def _getobj(self):
        path = Path(self.path).resolve()
        module_name = module_name_from_path(
            path,
            Path(self.config.rootpath).resolve(),
        )
        module_name = re.sub(r"[^0-9A-Za-z_]+", "_", module_name)
        parent_dir = str(path.parent)
        if parent_dir in sys.path:
            sys.path.remove(parent_dir)
        sys.path.insert(0, parent_dir)
        existing = sys.modules.get(module_name)
        if existing is not None and Path(
            str(getattr(existing, "__file__", "") or "")
        ).resolve() == path:
            return existing
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot import {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        self.config.pluginmanager.consider_module(module)
        return module


@pytest.hookimpl(tryfirst=True)
def pytest_pycollect_makemodule(module_path: Path, parent):
    if Path(module_path).name in _DUPLICATE_TEST_NAMES:
        return _PathUniqueModule.from_parent(parent, path=module_path)
    return None
