"""orient.py (OR) and worktrees.py loaded for the orient tests, no tests (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
import textwrap
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


hartlib.root.use("factory/repo")  # orient.py imports orient_pages from its own folder, as when it runs
OR = load(ROOT / "factory/repo/orient.py", "hart_orient_test")

WT = load(ROOT / "factory/agent/worktrees.py", "hart_worktrees_for_orient_test")


def sh(*args: str, cwd) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def page(body: str) -> str:
    return textwrap.dedent(body).lstrip("\n")


CLAIM = "Claimed: agent/claude/x, /r/wt/x, since 2026-11-25 08:00"
