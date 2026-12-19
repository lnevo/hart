"""The deploy tests' one full stage, built once per suite run across processes (wiki/projects/test-cleanup.md, lane H)."""

from __future__ import annotations

import atexit
import fcntl
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest.mock
from dataclasses import dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/tests")
    import test_deploy_stage as stage

# why: staging both hosts takes about 100 s. StageOnly reads this build, the gate tests copy its host-independent part
# (HART_STAGE_REUSE), and the stamp and litter cases read the same tree. It is built from a private clone of HEAD
# (tools/hosts and the roster master copied in) with one untracked marker and four planted litter files, so the stamp
# is dirty on purpose and the live tree is never written. A lock file makes the first process build and the rest wait.
# Readers never write into it; a case that edits a tree uses local_clone().
MARKER = "stamp-test-untracked.txt"
PLANTED = (
    "jmri/resources/jmri-web/.DS_Store",
    "jmri/resources/jmri-web/servlet/.DS_Store",
    "tools/hosts/pi/.DS_Store",
    "tools/hosts/windows/._apply_hart_package_local.ps1",
)
COPIED_IN = (
    "tools/hosts",
    "jmri/layouts/hart/roster",
    "tools/env/load_env.sh",
    "tools/env/defaults.env",
    "tools/env/repo_python.sh",
)
KEEP_HOURS = 3  # why: a build of another key is removed once nothing has touched it for this long


@dataclass(frozen=True)
class Shared:
    root: Path
    tmp: Path
    repo: Path
    env: dict[str, str]
    changes: list[str]
    out: Path
    done: subprocess.CompletedProcess[str]


def source_key() -> str:
    head = stage.git("rev-parse", "HEAD")
    digest = hashlib.sha256(head.encode())
    for name in COPIED_IN:
        base = ROOT / name
        for path in sorted([base] if base.is_file() else base.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.name != ".DS_Store":
                digest.update(str(path.relative_to(ROOT)).encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()[:16]


_ROOT: Path | None = None


def shared_root() -> Path:
    global _ROOT
    if _ROOT is None:
        _ROOT = Path(tempfile.gettempdir()) / f"hart-shared-stage-{source_key()}"
    return _ROOT


def reuse_dir(env: dict[str, str]) -> str:
    key = "\0".join(env.get(n, "") for n in ("HART_MQTT_BROKER", "HART_PI_USERFILES", "HART_WIN_USERFILES"))
    return str(shared_root() / "reuse" / hashlib.sha256(key.encode()).hexdigest()[:16])


def prune(keep: Path) -> None:
    for old in keep.parent.glob("hart-shared-stage-*"):
        if old != keep and old.is_dir() and time.time() - old.stat().st_mtime > KEEP_HOURS * 3600:
            shutil.rmtree(old, ignore_errors=True)
            old.with_suffix(".lock").unlink(missing_ok=True)


def build(base: Path) -> Shared:
    tmp = base / "tmp"
    tmp.mkdir(parents=True)
    repo, env = stage.private_clone(tmp)
    # why: the python3 calls are logged, then handed to the shared stub, so test_one_build_for_both_hosts counts them
    stub = tmp / "bin/python3-stub"
    (tmp / "bin/python3").rename(stub)
    tool = tmp / "bin/python3"
    tool.write_text(f'#!/bin/bash\necho "$*" >>"{tmp}/python.log"\nexec "{stub}" "$@"\n', encoding="utf-8")
    tool.chmod(0o755)
    env["HART_STAGE_REUSE"] = reuse_dir(env)
    (repo / MARKER).write_text("untracked\n", encoding="utf-8")
    for rel in PLANTED:
        assert (repo / rel).parent.is_dir(), rel
        (repo / rel).write_bytes(b"\0")
    changes = stage.git("status", "--porcelain", repo=repo).splitlines()
    out = tmp / "stage"
    done = stage.run(repo / "cats/scripts/sync_hart_package.sh", out, env, cwd=repo)
    if done.returncode != 0:
        raise RuntimeError("staging from the clone failed:\n" + done.stderr[-6000:] + done.stdout[-1500:])
    record = {"env": env, "changes": changes, "stdout": done.stdout, "stderr": done.stderr}
    (base / "done.json").write_text(json.dumps(record), encoding="utf-8")
    return load(base)


def load(base: Path) -> Shared:
    record = json.loads((base / "done.json").read_text(encoding="utf-8"))
    tmp = base / "tmp"
    done = subprocess.CompletedProcess([], 0, record["stdout"], record["stderr"])
    return Shared(base, tmp, tmp / "repo", record["env"], record["changes"], tmp / "stage", done)


_SHARED: Shared | None = None


def get() -> Shared:
    global _SHARED
    if _SHARED is None:
        base = shared_root()
        with open(base.with_suffix(".lock"), "w", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if not (base / "done.json").exists():
                prune(base)
                shutil.rmtree(base, ignore_errors=True)
                build(base)
            os.utime(base)
        _SHARED = load(base)
    return _SHARED


@functools.cache
def _local() -> tuple[Path, Path, dict[str, str]]:
    tmp = Path(tempfile.mkdtemp())
    atexit.register(shutil.rmtree, tmp, True)
    repo, env = stage.private_clone(tmp)
    return tmp, repo, env


def local_clone() -> tuple[Path, Path, dict[str, str]]:
    # why: one clone per process for the cases that edit a tree and put it back; each gets its own copy of the env
    tmp, repo, env = _local()
    return tmp, repo, dict(env)
