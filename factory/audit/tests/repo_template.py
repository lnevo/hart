from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path


# why: git's background maintenance takes and drops .git/objects/maintenance.lock while a fresh test repo is copied; a vanished lock made copytree raise (CI 2026-12-21, test_worktrees.Plan)
SKIP = shutil.ignore_patterns("maintenance.lock")


class RepoTemplate:
    # why: the copy goes back to the same path, so absolute paths inside .git (worktree links, origin URL) stay valid
    def __init__(self, build: Callable[[Path], None]) -> None:
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.work = self.base / "work"
        self.work.mkdir()
        build(self.work)
        shutil.copytree(self.work, self.base / "template", symlinks=True, ignore=SKIP)

    def fresh(self) -> Path:
        shutil.rmtree(self.work, ignore_errors=True)
        shutil.copytree(self.base / "template", self.work, symlinks=True, ignore=SKIP)
        return self.work

    def close(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)


def forget_cached_git(module: object) -> None:
    # why: a copied repo has the same path and commit ids in every test, so a cached answer would carry over
    for value in vars(module).values():
        clear = getattr(value, "cache_clear", None)
        if callable(clear):
            clear()
    absorbed = getattr(module, "ABSORBED", None)
    if isinstance(absorbed, set):
        absorbed.clear()
