"""A scratch git repo built once per test class and copied back for each test.

A class builds its repo at a fixed path in setUpClass. setUp puts a fresh copy
of that tree at the same path, so absolute paths inside .git (worktree links,
the origin URL) stay valid and a test may change the repo freely.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path


class RepoTemplate:
    def __init__(self, build: Callable[[Path], None]) -> None:
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.work = self.base / "work"
        self.work.mkdir()
        build(self.work)
        shutil.copytree(self.work, self.base / "template", symlinks=True)

    def fresh(self) -> Path:
        """Replace the work tree with the template and return its path."""
        shutil.rmtree(self.work, ignore_errors=True)
        shutil.copytree(self.base / "template", self.work, symlinks=True)
        return self.work

    def close(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)


def forget_cached_git(module: object) -> None:
    """Empty the functools caches of a module whose results are keyed by repo path and commit id.

    A copied repo has the same path and the same commit ids in every test, so a cached answer from
    an earlier test would be read as this test's own.
    """
    for value in vars(module).values():
        clear = getattr(value, "cache_clear", None)
        if callable(clear):
            clear()
    absorbed = getattr(module, "ABSORBED", None)
    if isinstance(absorbed, set):
        absorbed.clear()
