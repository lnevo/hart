"""Shared helpers for the repo's CPython tools: tables.xml, paths, hosts and the device master.

CPython 3.9+ only, standard library only. Jython scripts that run inside JMRI must not
import it. See tools/hartlib/README.md for the API and the rules for moving a script.
"""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import sys
from collections.abc import Sequence
from types import ModuleType

__all__ = ["cats", "core", "hosts", "names", "operations", "parked", "paths", "railroad", "tables"]

MOVED = {"hartlib.errors": "hartlib.core.errors", "hartlib.files": "hartlib.core.files"}


class _OldNames(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def __init__(self) -> None:
        self.specs: dict[str, importlib.machinery.ModuleSpec | None] = {}

    def find_spec(
        self, fullname: str, path: Sequence[str] | None, target: ModuleType | None = None
    ) -> importlib.machinery.ModuleSpec | None:
        return importlib.util.spec_from_loader(fullname, self) if fullname in MOVED else None

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> ModuleType:
        module = importlib.import_module(MOVED[spec.name])
        self.specs[module.__name__] = module.__spec__
        return module

    def exec_module(self, module: ModuleType) -> None:
        module.__spec__ = self.specs[module.__name__]


# why: an old name loads as the moved module itself, so a mock.patch of it patches what the code uses (ADR-044)
if not any(type(f).__module__ == __name__ and type(f).__name__ == _OldNames.__name__ for f in sys.meta_path):
    sys.meta_path.append(_OldNames())
