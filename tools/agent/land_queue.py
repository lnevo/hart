"""make land's local queue (wiki/projects/process-reset.md, P-L38); what it does is in the map node."""

from __future__ import annotations

import fcntl
import json
import os
import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path

JOB = "land.py"
PS_TIMEOUT = 10


class QueueError(Exception):
    pass


@dataclass(frozen=True)
class Entry:
    pr: int
    pid: int
    at: float


def runs_land(pid: int) -> bool:
    # why: a reused PID that runs something else is not the job, so a crashed job never holds the line
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    except OSError:
        return False
    try:
        command = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=PS_TIMEOUT
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return True  # why: alive but unreadable; dropping a live job would let two PRs arm at once
    return JOB in command


def ordinal(n: int) -> str:
    tail = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{tail}"


@dataclass
class Queue:
    folder: Path
    alive: Callable[[int], bool] = runs_land
    clock: Callable[[], float] = time.time
    dropped: list[Entry] = field(default_factory=list)

    @contextmanager
    def locked(self) -> Iterator[list[Entry]]:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            lock = (self.folder / "queue.lock").open("a", encoding="utf-8")
        except OSError as e:
            raise QueueError(f"the land queue in {self.folder} cannot be opened: {e}") from e
        with lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            entries = self.read()
            live = [e for e in entries if self.alive(e.pid)]
            self.dropped += [e for e in entries if e not in live]
            yield live
            self.write(live)

    def read(self) -> list[Entry]:
        path = self.folder / "queue.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
            return [Entry(int(r["pr"]), int(r["pid"]), float(r["at"])) for r in raw]
        except (OSError, ValueError, TypeError, KeyError) as e:
            raise QueueError(f"{path} cannot be read ({e}): fix or remove it, then make land again") from e

    def write(self, entries: list[Entry]) -> None:
        path = self.folder / "queue.json"
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        try:
            tmp.write_text(json.dumps([asdict(e) for e in entries]), encoding="utf-8")
            tmp.replace(path)
        except OSError as e:
            raise QueueError(f"{path} cannot be written: {e}") from e

    def claim(self, entries: list[Entry], pr: int, pid: int) -> bool:
        # why: a PID that runs this job is no dead job's, so its older entry for another PR is stale
        stale = [e for e in entries if e.pid == pid and e.pr != pr]
        self.dropped += stale
        entries[:] = [e for e in entries if e not in stale]
        for i, e in enumerate(entries):
            if e.pr == pr:  # why: a PR already in line keeps its place under the new PID
                entries[i] = Entry(pr, pid, e.at)
                return False
        entries.append(Entry(pr, pid, self.clock()))
        return True

    def join(self, pr: int, pid: int) -> None:
        with self.locked() as entries:
            self.claim(entries, pr, pid)

    def turn(self, pr: int, pid: int) -> tuple[list[int], bool]:
        # why: a waiting job whose entry vanished (another job's leave, a deleted file) must not go at once
        with self.locked() as entries:
            rejoined = self.claim(entries, pr, pid)
            prs = [e.pr for e in entries]
        return prs[: prs.index(pr)], rejoined

    def leave(self, pr: int, pid: int) -> None:
        with self.locked() as entries:
            entries[:] = [e for e in entries if not (e.pr == pr and e.pid == pid)]

    def ahead(self, pr: int) -> list[int]:
        with self.locked() as entries:
            prs = [e.pr for e in entries]
        return prs[: prs.index(pr)] if pr in prs else []


def waiting_line(ahead: list[int]) -> str:
    return f"waiting: {ordinal(len(ahead) + 1)} in line behind {', '.join(f'#{n}' for n in ahead)}"
