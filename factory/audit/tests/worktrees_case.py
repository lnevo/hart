"""worktrees.py loaded as WT with GitHub mocked, no tests (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from unittest import mock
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


WT = load(ROOT / "factory/agent/worktrees.py", "hart_worktrees_test")
mock.patch.object(WT, "PrSearch", return_value=mock.Mock(result=lambda: None)).start()  # why: GitHub is mocked


def sh(*args: str, cwd: str) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()
