#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterator, Literal, TextIO

Kind = Literal["light", "edit", "heavy"]
LIGHT = 0.5
EDIT = 1.0
POLL = 15.0
USAGE = ("Weights in cores: read-only agent 0.5, editing agent 1, heavy job half the cores. Headroom is cores minus the 1-minute load. "
         "`capacity.py heavy -- CMD` runs CMD holding one of HART_HEAVY_SLOTS "
         "locks (default 1). Overrides: HART_CORES, HART_MAX_AGENTS, HART_HEAVY_SLOTS, HART_HEAVY_DIR, "
         "HART_HEAVY_MAX_LOAD_WAIT (default 600 s).")
EXIT_GO, EXIT_HOLD, EXIT_USAGE = 0, 1, 2


@dataclass(frozen=True)
class Snapshot:
    cores: int
    load1: float
    load5: float
    claude: int
    max_agents: int
    heavy_slots: int
    heavy_busy: int

    @property
    def headroom(self) -> float:
        return self.cores - self.load1

    @property
    def heavy_weight(self) -> float:
        return self.cores / 2

    def free(self, weight: float) -> int:
        by_load = int(max(self.headroom, 0.0) // weight)
        return max(0, min(by_load, self.max_agents - self.claude))

    @property
    def free_light(self) -> int:
        return self.free(LIGHT)

    @property
    def free_edit(self) -> int:
        return self.free(EDIT)

    @property
    def free_heavy(self) -> int:
        free_locks = max(0, self.heavy_slots - self.heavy_busy)
        return min(free_locks, int(max(self.headroom, 0.0) // self.heavy_weight))

    def can(self, kind: Kind) -> tuple[bool, str]:
        free = {"light": self.free_light, "edit": self.free_edit, "heavy": self.free_heavy}[kind]
        if free > 0:
            return True, f"go: {free} {kind} slot(s) free; {self.describe()}"
        if kind == "heavy" and self.heavy_busy >= self.heavy_slots:
            why = f"all {self.heavy_slots} heavy slot(s) taken"
        elif self.claude >= self.max_agents:
            why = f"{self.claude} Claude processes at the ceiling of {self.max_agents}"
        else:
            why = f"load leaves {self.headroom:.1f} of {self.cores} cores"
        return False, f"hold: {why}; {self.describe()}"

    def describe(self) -> str:
        return (f"load {self.load1:.1f}/{self.load5:.1f} on {self.cores} cores, {self.claude} Claude running, "
                f"heavy {self.heavy_busy}/{self.heavy_slots} busy")

    def line(self) -> str:
        return (f"agents: {self.free_light} light or {self.free_edit} editing free; heavy: {self.free_heavy} free; "
                f"{self.describe()}")


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def heavy_dir() -> Path:
    return Path(os.environ.get("HART_HEAVY_DIR") or Path.home() / ".cache/hart/heavy")


def count_claude(ps_out: str, me: int) -> int:
    parent: dict[int, int] = {}
    names: dict[int, str] = {}
    for line in ps_out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            pid = int(parts[0])
            parent[pid], names[pid] = int(parts[1]), os.path.basename(parts[2].strip())
    mine: set[int] = set()
    pid = me
    while pid and pid not in mine:
        mine.add(pid)
        pid = parent.get(pid, 0)
    return sum(1 for pid, name in names.items() if name == "claude" and pid not in mine)


def running_claude() -> int:
    try:
        out = subprocess.run(["ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    return count_claude(out, os.getpid())


def lock_free(path: Path) -> bool:
    try:
        with open(path, "a+") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(handle, fcntl.LOCK_UN)
            return True
    except BlockingIOError:
        return False
    except OSError:
        return True


def slot_paths(folder: Path, slots: int) -> list[Path]:
    return [folder / f"slot-{i}.lock" for i in range(slots)]


def heavy_busy(folder: Path, slots: int) -> int:
    folder.mkdir(parents=True, exist_ok=True)
    return sum(1 for path in slot_paths(folder, slots) if not lock_free(path))


def snapshot(load: Callable[[], tuple[float, float, float]] = os.getloadavg,
             claude: Callable[[], int] = running_claude) -> Snapshot:
    cores = env_int("HART_CORES", os.cpu_count() or 1)
    slots = env_int("HART_HEAVY_SLOTS", 1)
    load1, load5, _ = load()
    return Snapshot(cores=cores, load1=load1, load5=load5, claude=claude(),
                    max_agents=env_int("HART_MAX_AGENTS", cores), heavy_slots=slots,
                    heavy_busy=heavy_busy(heavy_dir(), slots))


@contextmanager
def heavy_slot(folder: Path, slots: int, say: Callable[[str], None],
               sleep: Callable[[float], None] = time.sleep) -> Iterator[TextIO]:
    folder.mkdir(parents=True, exist_ok=True)
    waited = 0.0
    while True:
        for path in slot_paths(folder, slots):
            handle = open(path, "a+")
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                handle.close()
                continue
            try:
                handle.seek(0)
                handle.truncate()
                handle.write(f"{os.getpid()} {' '.join(sys.argv)}\n")
                handle.flush()
                yield handle
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)
                handle.close()
            return
        if waited % 60 < POLL:
            say(f"capacity: all {slots} heavy slot(s) taken; waiting ({waited:.0f} s)")
        sleep(POLL)
        waited += POLL


def run_heavy(cmd: list[str], say: Callable[[str], None], sleep: Callable[[float], None] = time.sleep,
              snap: Callable[[], Snapshot] = snapshot) -> int:
    max_wait = env_int("HART_HEAVY_MAX_LOAD_WAIT", 600)
    waited = 0
    with heavy_slot(heavy_dir(), env_int("HART_HEAVY_SLOTS", 1), say, sleep) as lock:
        while True:
            current = snap()
            if current.headroom >= current.heavy_weight or waited >= max_wait:
                if waited >= max_wait:
                    say(f"capacity: load still high after {waited} s; running anyway ({current.describe()})")
                break
            if waited % 60 == 0:
                say(f"capacity: waiting for load headroom ({current.describe()})")
            sleep(POLL)
            waited += int(POLL)
        return subprocess.run(cmd, pass_fds=(lock.fileno(),)).returncode


def main(argv: list[str] | None = None, out: TextIO = sys.stdout) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["heavy"]:
        cmd = args[2:] if args[1:2] == ["--"] else args[1:]
        if not cmd:
            print("usage: capacity.py heavy -- CMD [ARG ...]", file=sys.stderr)
            return EXIT_USAGE
        return run_heavy(cmd, lambda line: print(line, file=sys.stderr, flush=True))
    parser = argparse.ArgumentParser(description="Free agent and heavy-job slots now.", epilog=USAGE)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--can", choices=("light", "edit", "heavy"))
    opts = parser.parse_args(args)
    snap = snapshot()
    if opts.can:
        go, line = snap.can(opts.can)
        print(line, file=out)
        return EXIT_GO if go else EXIT_HOLD
    if opts.json:
        data = asdict(snap) | {"headroom": round(snap.headroom, 2), "free_light": snap.free_light,
                               "free_edit": snap.free_edit, "free_heavy": snap.free_heavy}
        print(json.dumps(data), file=out)
    else:
        print(snap.line(), file=out)
    return EXIT_GO


if __name__ == "__main__":
    sys.exit(main())
