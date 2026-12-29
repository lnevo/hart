from __future__ import annotations

import fcntl
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import capacity

CAP_POLL = 15.0
DEFAULT_MAX_WAIT = 1800


class CapWaits(NamedTuple):
    poll: float = CAP_POLL
    settle: float = 0.5
    max_wait: float = DEFAULT_MAX_WAIT


class Admission(NamedTuple):
    free: bool
    queued: float = 0.0
    waited: float = 0.0
    unread: bool = False


@dataclass
class SessionCap:
    cap: int
    count: Callable[[], int | None]  # why: None is an unreadable process list; it counts as at the cap
    clock: capacity.Clock = capacity.Clock()
    waits: CapWaits = CapWaits()
    room: Callable[[], bool] = lambda: True
    shared: Path | None = None
    spent: float = 0.0
    unread: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)

    def exhausted(self) -> bool:
        return 0 < self.waits.max_wait <= self.spent

    def wait(self, label: str, allowance: float) -> tuple[bool, float]:
        began = self.clock.now()
        while True:
            now = self.count()
            self.unread = now is None
            waited = self.clock.now() - began
            if (free := now is not None and now < self.cap and self.room()) or waited >= allowance:
                return free, waited
            seen = "the process list cannot be read" if now is None else f"{now} Claude processes running"
            print(f"triage: {seen}, cap {self.cap}; {label} waits", flush=True)
            # why: a full poll past the allowance overran the budget and held start.lock that long
            self.clock.sleep(min(self.waits.poll, allowance - waited))

    def queue_on(self, since: float) -> Callable[[], bool]:
        def retry() -> bool:  # why: a blocking flock waited past the budget behind another run's cap.wait
            left = self.waits.max_wait - self.spent - (self.clock.now() - since)
            if left <= 0:  # why: a budget of 0 or less tries the lock once and never polls it
                return False
            self.clock.sleep(min(self.waits.poll, left))
            return True

        return retry

    def admit(self, label: str, launch: Callable[[], None]) -> Admission:
        with self.lock:  # why: waits behind this lock are the other start's waits, already charged
            since = self.clock.now()
            if self.exhausted():
                return Admission(False)
            with held(self.shared, self.queue_on(since)) as got:
                queued = self.clock.now() - since
                self.spent += queued
                if not got or self.exhausted():
                    return Admission(False, queued)
                free, waited = self.wait(label, self.waits.max_wait - self.spent)
                self.spent += waited
                if free:
                    launch()
                    time.sleep(self.waits.settle)  # why: the next count must see this start in ps
                return Admission(free, queued, waited, self.unread)

    def gave_up(self, admission: Admission) -> str:
        queue = f"queued {admission.queued:.0f} s behind another triage run's start, " if admission.queued >= 1 else ""
        total = f"the run's starts waited {self.spent:.0f} s of the {self.waits.max_wait:.0f} s allowed"
        at = (
            f"with the process list unreadable, cap {self.cap}"
            if admission.unread
            else f"at the capacity ceiling of {self.cap} Claude processes"
        )
        return f"{queue}waited {admission.waited:.0f} s {at}; {total}"


@contextmanager
def held(path: Path | None, retry: Callable[[], bool] | None = None) -> Iterator[bool]:
    try:
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "a") if path is not None else None
    except OSError:
        handle = None
    if handle is None:
        yield True
        return
    with handle:
        while retry is not None:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if not retry():
                    yield False
                    return
        else:
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield True
        finally:
            # why: a child forked under the lock holds a copy of the file until exec, so closing it does not free it
            fcntl.flock(handle, fcntl.LOCK_UN)
