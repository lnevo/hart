#!/usr/bin/env hart-python
"""Build main's golden snapshot when main moves: docs/pipeline-map/checks-and-remote.md, "Golden warm build"."""

from __future__ import annotations

import argparse
import fcntl
import os
import subprocess
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from types import ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/pipeline")
import run_progress  # noqa: E402
import snapshot_golden as G  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LOCK = Path.home() / ".cache/hart/golden-warm.lock"
LOG = Path.home() / ".cache/hart/golden-warm.log"
RUNNER = "golden-warm"
CAPACITY = "factory/agent/capacity.py"
# why: a make ready run's id and waits file must not reach a build that outlives it (run_progress.RUN_ENV)
DROP_ENV = (run_progress.RUN_ENV, run_progress.WAITS_ENV)


def engine_drift(source: Path, commit: str, engine: Iterable[Path]) -> str:
    # why: the first engine file under `source` whose bytes differ from the commit's copy; "" when all match
    for path in engine:
        if not path.resolve().is_relative_to(source.resolve()):
            continue
        rel = path.resolve().relative_to(source.resolve()).as_posix()
        done = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=source, capture_output=True)
        if done.returncode != 0 or not path.is_file() or done.stdout != path.read_bytes():
            return rel
    return ""


def not_needed(source: Path, commit: str, gate: G.Gate, gold: ModuleType = G) -> str:
    # why: why no build is needed, or ""; start() asks before it waits for a golden slot, warm() again once it holds one
    if not gold.has_contract(source, commit):
        return f"golden warm: skipped, {commit[:12]} has no {gold.so.GOLDEN_TOML}"
    if gold.all_ok(gate.cache / gold.cache_key(commit, gate.engine)):
        return f"golden warm: {commit[:12]} already cached"
    if drift := engine_drift(source, commit, gate.engine):
        return f"golden warm: skipped, {drift} here differs from {commit[:12]}'s (the cache key would not match)"
    return ""


def warm(source: Path, rev: str, gate: G.Gate | None = None, gold: ModuleType = G) -> str:
    gate = gate or gold.Gate()
    commit = gold.so.resolve(source, rev)
    if why := not_needed(source, commit, gate, gold):
        return why
    contract = gate.contract or gold.so.default_contract()
    build = gate.build or gold.so.contract_build(contract)
    with run_progress.timed(RUNNER, "build"):
        base_build, old = gold.from_ancestor(source, commit, build, gate, contract)
        _, how = gold.cached(source, commit, gate.cache, base_build, gate.engine)
    # why: no prune here: a gate run prunes holding its own base and head, and this one could drop a base a run reads
    since = f" from cached ancestor {old[:12]}" if old else ""
    return f"golden warm: {commit[:12]} {how}{since}"


BUSY = "golden warm: another warm build waits or runs; nothing done"


def locked(lock: Path, work: Callable[[], str]) -> str:
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return BUSY
        return work()


def slot_argv(source: Path, rev: str) -> list[str]:
    # why: the build itself (cmd build: no lock, its queue holds it) in one golden-pool lock
    return [
        *(sys.executable, str(source / CAPACITY), "heavy", "--pool", "golden", "--"),
        *(sys.executable, str(Path(__file__).resolve()), "build", "--rev", rev),
    ]


def queue(
    source: Path, rev: str, lock: Path = LOCK, gate: G.Gate | None = None, run: Callable[..., Any] = subprocess.run
) -> str:
    # why: the warm lock is held from before the golden-slot wait to the build's end, so starts never pile up waiting
    def work() -> str:
        if why := not_needed(source, G.so.resolve(source, rev), gate or G.Gate()):
            return why
        done = run(slot_argv(source, rev), cwd=source)
        return f"golden warm: build exit {done.returncode}"

    return locked(lock, work)


def start(source: Path, rev: str, log: Path = LOG, lock: Path = LOCK) -> str:
    # why: detached, so make land and the hourly run never wait the minutes a cold build takes
    if not (source / CAPACITY).is_file():
        return f"golden warm: not started, {CAPACITY} is missing here"
    if locked(lock, lambda: "") == BUSY:
        return BUSY
    env = {k: v for k, v in os.environ.items() if k not in DROP_ENV}
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as out:
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "queue", "--rev", rev],
            cwd=source,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return f"golden warm: started for {rev} in the background (log {log})"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument(
        "cmd",
        nargs="?",
        default="queue",
        choices=("start", "queue", "build"),
        help="start: queue in the background and return; queue (default): the warm lock, then build in a golden "
        "slot; build: the build alone (what queue runs in the slot)",
    )
    ap.add_argument("--rev", default="origin/main", help="the commit to build (default %(default)s)")
    args = ap.parse_args(argv)
    if args.cmd == "start":
        print(start(ROOT, args.rev))
        return 0
    try:
        print(queue(ROOT, args.rev) if args.cmd == "queue" else warm(ROOT, args.rev), flush=True)
    except G.so.SnapshotError as err:
        print(f"golden warm: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
