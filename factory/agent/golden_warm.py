#!/usr/bin/env hart-python
"""Build main's golden snapshot when main moves: docs/pipeline-map/checks-and-remote.md, "Golden warm build"."""

from __future__ import annotations

import argparse
import fcntl
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import TypeVar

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


def hit_row(commit: str) -> None:
    # why: a warm that found main's tip cached gets a hit row once per commit, so the hourly run with main unmoved adds none
    if not run_progress.last_row(RUNNER, "build", commit=commit[:12]):
        run_progress.note("build", "hit", f"commit={commit[:12]}", runner=RUNNER)
        run_progress.record(RUNNER, "build", 0, "ok")


def not_needed(source: Path, commit: str, gate: G.Gate, gold: ModuleType = G) -> str:
    # why: why no build is needed, or ""; start() asks before it waits for a golden slot, warm() again once it holds one
    if not gold.has_contract(source, commit):
        return f"golden warm: skipped, {commit[:12]} has no {gold.so.GOLDEN_TOML}"
    if gold.all_ok(gold.entry(source, commit, gate.cache, gate.engine)):
        hit_row(commit)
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
        run_progress.note("build", "built", f"commit={commit[:12]}", runner=RUNNER)
        base_build, old = gold.from_ancestor(source, commit, build, gate, contract)
        _, how = gold.cached(source, commit, gate.cache, base_build, gate.engine)
        if how == "reused":
            run_progress.note("build", "hit", f"commit={commit[:12]}", runner=RUNNER)
    # why: no prune here: a gate run prunes holding its own base and head, and this one could drop a base a run reads
    since = f" from cached ancestor {old[:12]}" if old else ""
    return f"golden warm: {commit[:12]} {how}{since}"


BUSY = "golden warm: another warm build waits or runs; nothing done"
# why: Superintendent 19:33 on #2928; the p90 build is about 195 s, so a run past 15 minutes (slot wait included) is hung
WARM_TIMEOUT_S = 900.0
GROUP_GONE_S = 5.0  # why: SIGKILL repeats to the group until no process is left or this long passes
KILL_GRACE_S = 10.0  # why: SIGTERM first, then SIGKILL for a process group that ignores it
# why: a merge that lands while a build waits or runs finds the lock held; the holder builds the new tip after, bounded
MAX_ROUNDS = 3

T = TypeVar("T")


def locked(lock: Path, work: Callable[[], T]) -> T | None:
    # why: None when another process holds the lock (BUSY)
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None
        return work()


def slot_argv(source: Path, commit: str) -> list[str]:
    # why: the build itself (cmd build: no lock, its queue holds it) in one golden-pool lock
    return [
        *(sys.executable, str(source / CAPACITY), "heavy", "--pool", "golden", "--"),
        *(sys.executable, str(Path(__file__).resolve()), "build", "--rev", commit),
    ]


@dataclass(frozen=True)
class Slot:
    # why: what queue runs for one commit, its time limit and where a timed-out row goes; the tests replace them

    argv: Callable[[Path, str], list[str]] = slot_argv
    timeout: float = WARM_TIMEOUT_S
    log: Path = LOG


def run_slot(argv: Sequence[str], source: Path, timeout: float) -> int | str:
    # why: the exit code, or a str when it ran past `timeout` and its process group was killed (the golden-pool lock goes
    # why: with it): "" when the whole group is gone, else what is still alive
    proc = subprocess.Popen(list(argv), cwd=source, stdin=subprocess.DEVNULL, start_new_session=True)
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        return kill_group(proc)
    except BaseException:  # why: queue interrupted (a signal, Ctrl-C): its warm lock goes, so its build goes too
        if left := kill_group(proc):
            print(f"golden warm: build killed{left}", file=sys.stderr, flush=True)
        raise


def kill_group(proc: subprocess.Popen[bytes]) -> str:
    # why: the leader's exit is not the group's: a forked child can outlive it and keep a flock, so each signal waits for the group;
    # why: the leader is reaped only at the end, so its zombie keeps the pgid in use and no new group can take that id meanwhile
    gone = False
    try:
        gone = signal_until_gone(proc.pid, signal.SIGTERM, KILL_GRACE_S)
    finally:
        gone = gone or signal_until_gone(proc.pid, signal.SIGKILL, GROUP_GONE_S)
        try:  # why: macOS answers EPERM while the leader is still exiting, so it may not be a zombie yet when the group counts as gone
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
    return "" if gone else f", but process group {proc.pid} still had live processes {GROUP_GONE_S:g} s after SIGKILL"


def signal_until_gone(pgid: int, sig: int, limit: float) -> bool:
    # why: True when no live process is left in the group; EPERM is how macOS reports a group with only zombies left
    end = time.monotonic() + limit
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        return True
    # why: ps -A is not one snapshot, so a fork during a listing can be missed; gone needs two listings in a row
    misses = 0
    while (misses := 0 if group_alive(pgid) else misses + 1) < 2:
        if time.monotonic() >= end:
            return False
        time.sleep(0.05)
    return True


def group_alive(pgid: int) -> bool:
    # why: Linux counts a zombie (the unreaped leader) as a member, so ps tells live from zombie; a ps that fails counts as alive
    try:
        os.killpg(pgid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    try:
        ps = ["ps", "-A", "-o", "pgid=,stat="]
        rows = subprocess.run(ps, capture_output=True, text=True, check=True, timeout=2).stdout
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return True
    return any(f[0] == str(pgid) and f[1][0] not in "ZX" for f in (r.split() for r in rows.splitlines()) if len(f) == 2)


def note(log: Path, text: str) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", encoding="utf-8") as out:
        out.write(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {text}\n")


def queue(
    source: Path, rev: str, lock: Path = LOCK, gate: G.Gate | None = None, slot: Slot = Slot()
) -> tuple[int, list[str]]:
    # why: the warm lock is held from before the golden-slot wait to the build's end, so starts never pile up waiting;
    # why: a build that fails or is killed leaves no cache entry, so the next make ready builds its base as before
    def work() -> tuple[int, list[str]]:
        said: list[str] = []
        tried: set[str] = set()
        for _ in range(MAX_ROUNDS):
            commit = G.so.resolve(source, rev)
            if why := not_needed(source, commit, gate or G.Gate()):
                return 0, [*said, why]
            if commit in tried:  # why: it exited 0 yet left no whole entry; never the same commit twice in one run
                return 1, [*said, f"golden warm: {commit[:12]} built but not cached"]
            tried.add(commit)
            code = run_slot(slot.argv(source, commit), source, slot.timeout)
            if isinstance(code, str):
                note(
                    slot.log,
                    f"golden warm: timed out: rev {commit} ({rev}), limit {slot.timeout:g} s, build killed{code}",
                )
                return 1, [*said, f"golden warm: {commit[:12]} killed after {slot.timeout:g} s{code}"]
            said.append(f"golden warm: {commit[:12]} build exit {code}")
            if code:
                return 1, said
        return 0, said

    return locked(lock, work) or (0, [BUSY])


def start(source: Path, rev: str, log: Path = LOG, lock: Path = LOCK) -> str:
    # why: detached, so make land and the hourly run never wait the minutes a cold build takes
    if not (source / CAPACITY).is_file():
        return f"golden warm: not started, {CAPACITY} is missing here"
    if locked(lock, lambda: True) is None:
        return BUSY
    try:  # why: a commit already cached starts no process and writes no log line (the hourly run, main unmoved)
        if why := not_needed(source, G.so.resolve(source, rev), G.Gate()):
            return why
    except G.so.SnapshotError:
        pass  # why: the queue resolves it again and reports the error in the log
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
    # why: SIGTERM (launchd, logout) as SystemExit, so run_slot kills the build's group before the warm lock goes
    signal.signal(signal.SIGTERM, lambda *_a: sys.exit(143))
    try:
        code, said = queue(ROOT, args.rev) if args.cmd == "queue" else (0, [warm(ROOT, args.rev)])
    except G.so.SnapshotError as err:
        print(f"golden warm: {err}", file=sys.stderr)
        return 2
    print("\n".join(said), flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
