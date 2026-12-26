from __future__ import annotations

import atexit
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest import mock


# why: git's background maintenance takes and drops .git/objects/maintenance.lock while a fresh test repo is copied; a vanished lock made copytree raise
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


def load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # why: dataclasses look the module up by name while it loads
    spec.loader.exec_module(module)
    return module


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


def git_in(cwd: str | Path, *args: str) -> str:
    return git(*args, cwd=cwd)


def ship_repo(test: unittest.TestCase, gh: str, files: dict[str, str]) -> tuple[Path, Path, Path]:
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    root = Path(tmp.name).resolve()
    for folder in ("user", "bin"):
        (root / folder).mkdir()
    (root / "bin/gh").write_text(gh, encoding="utf-8")
    (root / "bin/gh").chmod(0o755)
    env = {"HOME": str(root / "user"), "PATH": f"{root / 'bin'}:{os.environ['PATH']}"}
    patch = mock.patch.dict(os.environ, env)
    patch.start()
    test.addCleanup(patch.stop)
    test.addCleanup(os.chdir, os.getcwd())
    cloned_repo(root)
    main = root / "repo"
    for name, text in {"a.txt": "one\n", **files}.items():
        (main / name).parent.mkdir(parents=True, exist_ok=True)
        (main / name).write_text(text, encoding="utf-8")
    git("add", "-A", cwd=main)
    git("commit", "-q", "-m", "base", cwd=main)
    git("push", "-q", "origin", "HEAD:main", cwd=main)
    tree = main / ".claude/worktrees/topic"
    git("worktree", "add", "-q", "-b", "agent/claude/topic", str(tree), "origin/main", cwd=main)
    return root, main, tree
