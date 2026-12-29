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
QUIET_GIT = "[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n[receive]\n\tautogc = false\n"


def wipe(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)
    if path.exists():  # why: a test may leave a folder its owner may not write in
        subprocess.run(["chmod", "-R", "u+rwX", str(path)], check=True, capture_output=True)
        shutil.rmtree(path)


class RepoTemplate:
    # why: the copy goes back to the same path, so absolute paths inside .git (worktree links, origin URL) stay valid
    def __init__(self, build: Callable[[Path], None]) -> None:
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.work = self.base / "work"
        self.work.mkdir()
        self.stages: dict[str, dict[str, bytes]] = {}
        build(self.work)
        shutil.copytree(self.work, self.base / "template", symlinks=True, ignore=SKIP)

    def fresh(self) -> Path:
        wipe(self.work)
        shutil.copytree(self.base / "template", self.work, symlinks=True, ignore=SKIP)
        return self.work

    def copy_to(self, folder: Path) -> None:
        shutil.copytree(self.base / "template", folder, symlinks=True, ignore=SKIP, dirs_exist_ok=True)

    def stage(self, name: str, build: Callable[[], None]) -> None:
        kept = self.base / name
        before = {str(p.relative_to(self.work)): p.read_bytes() for p in self.work.rglob("*") if p.is_file()}
        if name not in self.stages:
            build()
            shutil.copytree(self.work, kept, symlinks=True, ignore=SKIP)
            self.stages[name] = before
            return
        if self.stages[name] != before:  # why: the copy would drop what the test did first
            raise ValueError(f"{name} is copied only onto the files it was built from")
        wipe(self.work)
        shutil.copytree(kept, self.work, symlinks=True, ignore=SKIP)

    def close(self) -> None:
        wipe(self.base)


_SHARED: dict[Callable[[Path], None], RepoTemplate] = {}
_SHIP: dict[tuple[bool, tuple[tuple[str, str], ...]], RepoTemplate] = {}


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


def ship_env(root: Path) -> dict[str, str]:
    path = f"{root / 'bin'}:{os.environ['PATH']}"
    kept = {"HOME": str(root / "user"), "PATH": path, "GIT_CONFIG_GLOBAL": str(root / "gitconfig")}
    return {**kept, "GIT_TEMPLATE_DIR": str(root / "git-template")}  # why: no sample hooks to copy


def ship_repo(test: unittest.TestCase, gh: str, files: dict[str, str]) -> tuple[Path, Path, Path]:
    key = ("GIT_COMMITTER_DATE" in os.environ, tuple(sorted(files.items())))  # why: a class may date its commits back
    if key not in _SHIP:
        _SHIP[key] = RepoTemplate(lambda root: ship_tree(root, files))
        atexit.register(_SHIP[key].close)
    test.addCleanup(os.chdir, os.getcwd())
    root = _SHIP[key].fresh()
    (root / "bin/gh").write_text(gh, encoding="utf-8")
    (root / "bin/gh").chmod(0o755)
    patch = mock.patch.dict(os.environ, ship_env(root))
    patch.start()
    test.addCleanup(patch.stop)
    main = root / "repo"
    return root, main, main / ".claude/worktrees/topic"


def ship_stage(root: Path, name: str, build: Callable[[], None]) -> None:
    next(t for t in _SHIP.values() if t.work == root).stage(name, build)


@mock.patch.dict(os.environ)
def ship_tree(root: Path, files: dict[str, str]) -> None:
    os.environ.update(ship_env(root))
    for folder in ("user", "bin", "git-template/info"):
        (root / folder).mkdir(parents=True)
    (root / "git-template/info/exclude").write_text("", encoding="utf-8")
    (root / "gitconfig").write_text(QUIET_GIT, encoding="utf-8")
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
    for repo in (root / "origin.git", main / ".git"):  # why: one pack makes the copy small
        git("repack", "-adq", cwd=repo)
