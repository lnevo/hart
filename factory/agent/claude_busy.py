#!/usr/bin/env hart-python
from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable
from typing import NamedTuple

WINDOW = 2.0
# why: share of one core. Idle sessions read 0.0 to 1.7 percent over 3 s, a tool or test run 50 to 200 percent
BUSY_CPU = 0.05
PS_ARGV = ["ps", "-axo", "pid=,ppid=,time=,comm="]
# why: two reads and the window must end inside the portal build's 15 s wait for the pools, so no ps outlives it
PS_TIMEOUT = 5


class Proc(NamedTuple):
    ppid: int
    cpu: float
    name: str


class ClaudeCount(NamedTuple):
    busy: int
    running: int


def cpu_seconds(text: str) -> float | None:
    days, _, clock = text.strip().rpartition("-")
    try:
        total = 0.0
        for part in clock.split(":"):
            total = total * 60 + float(part)
        return total + (float(days) * 86400 if days else 0.0)
    except ValueError:
        return None


def parse(ps_out: str) -> dict[int, Proc]:
    rows: dict[int, Proc] = {}
    for line in ps_out.splitlines():
        parts = line.split(None, 3)
        if len(parts) != 4 or not (parts[0].isdigit() and parts[1].isdigit()):
            continue
        cpu = cpu_seconds(parts[2])
        if cpu is not None:
            rows[int(parts[0])] = Proc(int(parts[1]), cpu, os.path.basename(parts[3].strip()))
    return rows


def claude_pids(rows: dict[int, Proc], me: int) -> list[int]:
    mine: set[int] = set()
    pid = me
    while pid and pid not in mine:
        mine.add(pid)
        pid = rows[pid].ppid if pid in rows else 0
    return sorted(pid for pid, row in rows.items() if row.name == "claude" and pid not in mine)


def tree(rows: dict[int, Proc], root: int) -> set[int]:
    kids: dict[int, list[int]] = {}
    for pid, row in rows.items():
        kids.setdefault(row.ppid, []).append(pid)
    seen: set[int] = set()
    stack = [root]
    while stack:
        pid = stack.pop()
        if pid not in seen:
            seen.add(pid)
            stack.extend(kids.get(pid, []))
    return seen


def used(before: dict[int, Proc], after: dict[int, Proc], root: int) -> float:
    total = 0.0
    for pid in tree(after, root):
        now = after[pid].cpu
        # why: a process new since the first read (or a reused pid) used all its time inside the window
        then = before[pid].cpu if pid in before and before[pid].name == after[pid].name else 0.0
        total += now - then if now >= then else now
    return total


def count(before: str, after: str, window: float, me: int, share: float = BUSY_CPU) -> ClaudeCount:
    first, second = parse(before), parse(after)
    pids = claude_pids(second, me)
    # why: ps shows hundredths of a second; rounding keeps 0.10 s from reading as 0.0999
    busy = sum(1 for pid in pids if round(used(first, second, pid), 2) >= round(share * window, 2))
    return ClaudeCount(busy, len(pids))


def read_ps() -> str | None:
    try:
        done = subprocess.run(PS_ARGV, capture_output=True, text=True, timeout=PS_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 and done.stdout.strip() else None


def sample(
    read: Callable[[], str | None] = read_ps,
    sleep: Callable[[float], None] = time.sleep,
    window: float = WINDOW,
    me: int | None = None,
) -> ClaudeCount | None:
    before = read()
    if before is None:
        return None
    sleep(window)
    after = read()
    if after is None:
        return None
    return count(before, after, window, os.getpid() if me is None else me)
