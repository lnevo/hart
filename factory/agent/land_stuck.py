#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import land  # noqa: E402
from land_job import job_pid  # noqa: E402

STUCK_SECONDS = 15 * 60
# why: the land log has no phase field, so the phase is read from its wording; first matching row wins
with Path(__file__).with_name("land_phases.csv").open(encoding="utf-8", newline="") as f:
    PHASES = [(row["pattern"], row["phase"]) for row in csv.DictReader(f)]
NOISE = re.compile(
    r"^(housekeeping|kept |waiting /|worktree sweep|main checkout|stale claims|no stale|progress prune|ships:|overlap|action:)"
)
STAMP = re.compile(r"^(\d\d):(\d\d) ")
HEADER = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) make land PR=")


def phase_of(line: str) -> str:
    return next((name for pat, name in PHASES if re.search(pat, line)), "")


def classify(text: str, mtime: float, now: float) -> tuple[str, float]:
    run_start, phase = None, ""
    for line in reversed([x for x in text.splitlines() if x.strip() and not NOISE.match(x)]):
        h = HEADER.match(line)
        if h:  # why: the log is appended per run; the walk stops at the current run's header
            if not phase:
                run_start = datetime.strptime(h[1], "%Y-%m-%d %H:%M:%S").timestamp()
            break
        p = phase_of(line)
        if not p or (phase and p != phase):
            if phase:
                break
            continue
        phase = p
        m = STAMP.match(line)
        if m:
            t = datetime.fromtimestamp(now).replace(hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)
            ts = t.timestamp()
            run_start = ts if ts <= now else ts - 86400
    return (phase or "starting"), max(0.0, now - (run_start if run_start is not None else mtime))


def gh_state(number: int) -> str:
    try:
        out = subprocess.run(
            ["gh", "pr", "view", str(number), "--json", "state,mergeStateStatus"],
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        ).stdout
        d = json.loads(out)
        return f"{d['state']}/{d['mergeStateStatus']}"
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return "gh?"


def rows(log_dir: Path, now: float, state=gh_state) -> list[dict]:
    out = []
    for log in sorted(log_dir.glob("[0-9]*.log")):
        number = int(log.stem) if log.stem.isdigit() else 0
        if not number or job_pid(number, log_dir) is None:
            continue
        phase, secs = classify(log.read_text(encoding="utf-8", errors="replace"), log.stat().st_mtime, now)
        out.append(
            {
                "pr": number,
                "phase": phase,
                "secs": secs,
                "log": str(log),
                "gh": state(number),
                "stuck": secs > STUCK_SECONDS,
            }
        )
    return out


def show(rs: list[dict]) -> None:
    if not rs:
        print("no land job is running")
    for r in rs:
        flag = "  STUCK" if r["stuck"] else ""
        print(f"#{r['pr']:<5} {r['phase']:<14} {int(r['secs'] // 60):>3} min  {r['gh']:<20} {r['log']}{flag}")


def watch_pass(rs: list[dict], seen: set[tuple[int, str]]) -> None:
    # why: a pair leaves `seen` once it is no longer stuck, so a later stall in the same phase prints again
    seen &= {(r["pr"], r["phase"]) for r in rs if r["stuck"]}
    for r in rs:
        if r["stuck"] and (r["pr"], r["phase"]) not in seen:
            seen.add((r["pr"], r["phase"]))
            print(f"STUCK #{r['pr']} in {r['phase']} for {int(r['secs'] // 60)} min: {r['log']}", flush=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="List the running land jobs by phase; flag any stuck over 15 minutes")
    ap.add_argument("--watch", action="store_true", help="print one line per newly stuck PR every 60 s, until stopped")
    a = ap.parse_args(argv)
    if not a.watch:
        rs = rows(land.LOG_DIR, time.time())
        show(rs)
        return int(any(r["stuck"] for r in rs))
    seen: set[tuple[int, str]] = set()
    while True:
        watch_pass(rows(land.LOG_DIR, time.time()), seen)
        time.sleep(60)


if __name__ == "__main__":
    raise SystemExit(main())
