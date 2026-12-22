from __future__ import annotations

import atexit
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any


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


_SHARED: dict[Callable[[Path], None], RepoTemplate] = {}


def shared(build: Callable[[Path], None]) -> RepoTemplate:
    # why: one build per run, however many classes and files use it; every test gets its own fresh copy
    if build not in _SHARED:
        _SHARED[build] = RepoTemplate(build)
        atexit.register(_SHARED[build].close)
    return _SHARED[build]


def git(*args: str, cwd: str | Path) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


def plain_repo(base: Path) -> None:
    main = base / "repo"
    git("init", "-q", "-b", "main", str(main), cwd=base)
    git("config", "user.email", "t@example.invalid", cwd=main)
    git("config", "user.name", "t", cwd=main)
    (main / "a.txt").write_text("a\n", encoding="utf-8")
    git("add", ".", cwd=main)
    git("commit", "-q", "-m", "init", cwd=main)
    git("update-ref", "refs/remotes/origin/main", "main", cwd=main)


def cloned_repo(base: Path) -> None:
    origin, repo = base / "origin.git", base / "repo"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=base)
    git("clone", "-q", str(origin), str(repo), cwd=base)
    git("config", "user.email", "t@example.invalid", cwd=repo)
    git("config", "user.name", "t", cwd=repo)
    git("checkout", "-q", "-b", "main", cwd=repo)
    git("commit", "-q", "--allow-empty", "-m", "init", cwd=repo)
    git("push", "-q", "origin", "main", cwd=repo)


def fresh_trees(build: Callable[[Path], None], worktrees: Any) -> Path:
    worktrees._ON_BASE.clear()
    worktrees._ON_REMOTE.clear()
    forget_cached_git(worktrees.worktree_git)
    return shared(build).fresh()


def forget_cached_git(module: object) -> None:
    # why: a copied repo has the same path and commit ids in every test, so a cached answer would carry over
    for value in vars(module).values():
        clear = getattr(value, "cache_clear", None)
        if callable(clear):
            clear()
    absorbed = getattr(module, "ABSORBED", None)
    if isinstance(absorbed, set):
        absorbed.clear()
