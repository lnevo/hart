#!/usr/bin/env hart-python
# why: lane L6 of wiki/projects/factory-features.md; the queue format is in the pipeline map desc
from __future__ import annotations

import argparse
import json
import math
import re
import shlex
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HOME = Path.home() / ".cache/hart"
QUEUE = HOME / "job-queue.toml"
LOG = HOME / "job-queue.log"
JOB = ROOT / "tools/api-jobs/claude-api-job"
CAPACITY = ROOT / "factory/agent/capacity.py"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
DEFAULT_CAP = 2.5
# why: seconds a started job must stay alive before it counts as launched; claude-api-job refuses or fails fast
STARTUP_WAIT = 3.0

Gate = Callable[[], tuple[bool, str]]
MergedCheck = Callable[[int], bool]


class QueueError(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    name: str
    agent: str
    brief: Path
    cap: float = DEFAULT_CAP
    after: tuple[int, ...] = ()
    hold: bool = False

    def command(self) -> list[str]:
        return [
            str(JOB),
            "--name",
            self.name,
            "--agent",
            self.agent,
            "--prompt-file",
            str(self.brief),
            "--budget",
            f"{self.cap:g}",
        ]


def load(path: Path) -> list[Item]:
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise QueueError(f"{path}: {exc}") from exc
    items: list[Item] = []
    for row in data.get("job", []):
        try:
            after = row.get("after", [])
            if not isinstance(after, list) or not all(type(n) is int for n in after):
                raise ValueError("after must be a list of PR numbers")
            cap = float(row.get("cap", DEFAULT_CAP))
            if not math.isfinite(cap) or cap <= 0:
                raise ValueError("cap must be a positive number")
            item = Item(
                name=row["name"],
                agent=row["agent"],
                brief=Path(row["brief"]).expanduser(),
                cap=cap,
                after=tuple(after),
                hold=bool(row.get("hold", False)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise QueueError(f"{path}: bad job row {row!r}: {exc!r}") from exc
        if not NAME.fullmatch(item.name):
            raise QueueError(f"{path}: job name {item.name!r} must be [a-z0-9-], at most 41 characters")
        if any(i.name == item.name for i in items):
            raise QueueError(f"{path}: job name {item.name!r} is listed twice")
        items.append(item)
    return items


def launched(log: Path) -> set[str]:
    if not log.exists():
        return set()
    names = set()
    for line in log.read_text().splitlines():
        try:
            names.add(json.loads(line)["name"])
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
    return names


def pr_merged(number: int) -> bool:
    r = subprocess.run(
        ["gh", "pr", "view", str(number), "--json", "state", "--jq", ".state"],
        capture_output=True,
        text=True,
        check=False,
    )
    return r.returncode == 0 and r.stdout.strip() == "MERGED"


def capacity_gate() -> tuple[bool, str]:
    r = subprocess.run([sys.executable, str(CAPACITY), "--can", "edit"], capture_output=True, text=True, check=False)
    lines = (r.stdout + r.stderr).strip().splitlines()
    return r.returncode == 0, lines[-1] if lines else ""


def next_item(items: list[Item], done: set[str], merged: MergedCheck) -> tuple[Item | None, list[str]]:
    notes: list[str] = []
    for item in items:
        if item.name in done:
            notes.append(f"{item.name}: already launched")
        elif item.hold:
            notes.append(f"{item.name}: held")
        else:
            waiting = [n for n in item.after if not merged(n)]
            if waiting:
                notes.append(f"{item.name}: waits for PR {', '.join(f'#{n}' for n in waiting)}")
            else:
                return item, notes
    return None, notes


def record(log: Path, item: Item, mode: str) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "name": item.name,
        "agent": item.agent,
        "cap": item.cap,
        "mode": mode,
    }
    with log.open("a") as fh:
        fh.write(json.dumps(row) + "\n")


@dataclass(frozen=True)
class Deps:
    gate: Gate = capacity_gate
    merged: MergedCheck = pr_merged
    start: Callable[[list[str]], object] | None = None


# why: returns 0 when an item was printed or launched, 1 when nothing could start, 2 on a bad queue file
def tick(queue: Path, log: Path, launch: bool, deps: Deps = Deps()) -> tuple[int, list[str]]:
    out: list[str] = []
    try:
        items = load(queue) if queue.exists() else []
    except QueueError as exc:
        return 2, [f"job_queue: {exc}"]
    item, notes = next_item(items, launched(log), deps.merged)
    out += notes
    if item is None:
        out.append("job_queue: nothing to start")
        return 1, out
    go, why = deps.gate()
    if not go:
        out.append(f"job_queue: {item.name} ready, held by capacity: {why}")
        return 1, out
    cmd = shlex.join(item.command())
    if not launch:
        out.append(f"job_queue: would launch {item.name} (dry run; --launch starts it):\n  {cmd}")
        return 0, out
    if not item.brief.is_file():
        return 2, out + [f"job_queue: {item.name}: brief {item.brief} is not a file"]
    try:
        (deps.start or start_detached)(item.command())
    except (OSError, QueueError) as exc:
        return 1, out + [f"job_queue: {item.name} did not start, not logged: {exc}"]
    record(log, item, "launch")
    out.append(f"job_queue: launched {item.name}: {cmd}")
    return 0, out


# why: output goes nowhere so a caller that captures it gets EOF now; the job keeps its own log under ~/.cache/hart/api-jobs
def start_detached(cmd: list[str]) -> subprocess.Popen[bytes]:
    proc = subprocess.Popen(
        cmd,
        cwd=ROOT,
        start_new_session=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        rc = proc.wait(timeout=STARTUP_WAIT)
    except subprocess.TimeoutExpired:
        return proc
    if rc != 0:
        raise QueueError(f"exited with status {rc} within {STARTUP_WAIT:g}s")
    return proc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Start the next queued job when make capacity CAN=edit says go and its prerequisite PRs are merged. "
        "Prints the claude-api-job command unless --launch is given. Queue: " + str(QUEUE)
    )
    ap.add_argument("--queue", type=Path, default=QUEUE)
    ap.add_argument("--log", type=Path, default=LOG)
    ap.add_argument("--launch", action="store_true", help="start the job (default: print the command)")
    a = ap.parse_args(argv)
    rc, lines = tick(a.queue, a.log, a.launch)
    print("\n".join(lines), file=sys.stderr if rc == 2 else sys.stdout)
    return rc


if __name__ == "__main__":
    sys.exit(main())
