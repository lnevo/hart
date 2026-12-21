"""Shared by the guard tests (test_guards, test_guards_names, test_guards_after_edit): the repo root, a PATH
holding only git, the operating-flag stand-in, and the helpers that load a hook or start one as Claude Code does.
Each test file names the hooks it tests itself, so the after-edit hook finds it by their names. Not a test
file: it holds no tests."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT

_GIT = shutil.which("git")
assert _GIT is not None, "the guard tests need git on PATH"
_BIN = tempfile.TemporaryDirectory()
os.symlink(_GIT, os.path.join(_BIN.name, "git"))
GIT_ONLY_PATH = _BIN.name
_HOOK_BIN = tempfile.TemporaryDirectory()
os.symlink(_GIT, os.path.join(_HOOK_BIN.name, "git"))
with open(os.path.join(_HOOK_BIN.name, "python3"), "w", encoding="utf-8") as _py:
    _py.write(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
os.chmod(os.path.join(_HOOK_BIN.name, "python3"), 0o755)
HOOK_PATH = _HOOK_BIN.name


# The guard reads the Mac's operating flag (tools/hosts/operating.sh); these tests never see the real one.
os.environ["HART_OPERATING_FLAG"] = "/nonexistent/hart-test-operating-flag"
os.environ.pop("HART_GUARD_OPERATING", None)
# why: a block with a session_id goes to the log friction.py counts; the hooks these tests start write here instead
_LOG_DIR = tempfile.TemporaryDirectory()
BLOCK_LOG = os.path.join(_LOG_DIR.name, "blocks.jsonl")
os.environ["HART_BLOCK_LOG"] = BLOCK_LOG


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    # why: @dataclass looks the module up in sys.modules when annotations are strings (from __future__ import annotations)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def run(hook: Path, command: str, cwd: str, agent: str = "", agent_id: str = ""):
    """Start a hook as Claude Code does, with no MQTT client reachable on PATH."""
    env = dict(os.environ, CLAUDE_PROJECT_DIR=cwd, PATH=GIT_ONLY_PATH)
    payload = json.dumps({"tool_input": {"command": command}, "cwd": cwd, "agent_type": agent, "agent_id": agent_id})
    return subprocess.run([sys.executable, str(hook)], input=payload, capture_output=True, text=True, env=env)


@contextlib.contextmanager
def mock_env(**values):
    saved = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
