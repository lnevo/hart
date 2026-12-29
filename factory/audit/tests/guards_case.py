"""Shared by the guard tests (test_guards, test_guards_names): the repo root, a PATH
holding only git, the operating-flag stand-in, and the helpers that load a hook or start one as Claude Code does.
Each test file names the hooks it tests itself. Not a test file: it holds no tests."""

from __future__ import annotations

import contextlib
import io
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from repo_template import load_module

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
# why: a block with a session_id goes to the block log; the hooks these tests start write here instead
_LOG_DIR = tempfile.TemporaryDirectory()
BLOCK_LOG = os.path.join(_LOG_DIR.name, "blocks.jsonl")
os.environ["HART_BLOCK_LOG"] = BLOCK_LOG


def load(path: Path, name: str):
    return load_module(name, path)


def git_repo(test: unittest.TestCase, branch: str = "main") -> str:
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    repo = os.path.realpath(tmp.name)
    subprocess.run(["git", "init", "-q", "-b", branch, repo], check=True)
    return repo


def start(hook: Path, payload: dict, **env: str) -> subprocess.CompletedProcess[str]:
    full = {**os.environ, "PATH": GIT_ONLY_PATH, **env}
    argv = [sys.executable, str(hook)]
    return subprocess.run(argv, input=json.dumps(payload), capture_output=True, text=True, env=full)


def call(hook: Path, payload: dict | str, **env: str) -> subprocess.CompletedProcess[str]:
    # why: start() without the cost of a process: the file runs afresh as __main__, so what it reads at load is read
    code: object = 0
    with (
        mock.patch.dict(os.environ, {"PATH": GIT_ONLY_PATH, **env}),
        mock.patch.object(sys, "path", sys.path[:]),
        mock.patch.object(sys, "stdin", io.StringIO(payload if isinstance(payload, str) else json.dumps(payload))),
        contextlib.redirect_stdout(io.StringIO()) as out,
        contextlib.redirect_stderr(io.StringIO()) as err,
    ):
        try:
            runpy.run_path(str(hook), run_name="__main__")
        except SystemExit as done:
            code = done.code
    return subprocess.CompletedProcess([str(hook)], code, out.getvalue(), err.getvalue())


def run(hook: Path, command: str, cwd: str, agent: str = "", agent_id: str = "", by=call):
    """Run a hook as Claude Code does, with no MQTT client reachable on PATH; by=start gives it a process of its own."""
    payload = {"tool_input": {"command": command}, "cwd": cwd, "agent_type": agent, "agent_id": agent_id}
    return by(hook, payload, CLAUDE_PROJECT_DIR=cwd)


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
