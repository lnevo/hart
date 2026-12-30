#!/usr/bin/env hart-python
"""make clear-engineer, clears a cloud Engineer: .claude/skills/cloud-engineer/SKILL.md"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")

import engineer  # noqa: E402
from clear_session import Refused  # noqa: E402

Run = Callable[..., Any]
IDS = Path.home() / ".cache/hart/engineers.json"
SESSION = re.compile(r"session_[A-Za-z0-9]+")
JOBS = re.compile(r"(?:- )?Open jobs:(.*)", re.I)
CLOUD = [name for name in engineer.NAMES if name.startswith("Cloud ")]
ANY_NAME = re.compile(r"\bengineer \d+\b|\bwindows engineer\b", re.I)
EVERYONE = re.compile(r"\ball engineers\b", re.I)
EVERY_CLOUD = re.compile(r"\bcloud engineers\b|\bcloud engineer\b(?! \d)", re.I)
AN_ORDER = re.compile(r"\b(?:BRIEF|ORDERS?)\b", re.I)
ACK = re.compile(r"\bACK\b")
JOB = re.compile(r"\bJOBS? \d+(?:(?:\s*(?:,|&|/|\+|-|–|and\b|to\b))+\s*\d+)*", re.I)


def first_line(comment: Any) -> str:
    return comment["body"].split("\n", 1)[0].lstrip("#* ")


def names(name: str, line: str) -> bool:
    return bool(re.search(rf"\b{name.removeprefix('Cloud ')}\b", line, re.I))


def concerns(name: str, comment: Any) -> bool:
    line = first_line(comment)
    if (comment["author"] or {}).get("login") != engineer.OWNER or line.startswith("Context:"):
        return False
    if names(name, line) or EVERYONE.search(line) or EVERY_CLOUD.search(line):
        return True
    return not ANY_NAME.search(line) and bool(AN_ORDER.search(line)) and not line.startswith("ACK")


def newest(name: str, comments: list[Any]) -> Any:
    return max((c for c in comments if concerns(name, c)), key=lambda c: c["createdAt"], default=None)


def result_job(name: str, comment: Any) -> int | None:
    m = re.match(rf"JOB (\d+) RESULT(?:, corrected)? \({name}[;)]", first_line(comment))
    return int(m[1]) if m else None


def jobs_in(line: str) -> list[int]:
    return [int(job) for group in JOB.findall(line) for job in re.findall(r"\d+", group)]


def ordered_jobs(name: str, comments: list[Any]) -> list[int]:
    lines = [first_line(c) for c in comments if concerns(name, c)]
    return [job for line in lines if AN_ORDER.search(line) for job in jobs_in(line)]


def check_notes(name: str, now: datetime, run: Run) -> int:
    if (got := engineer.ask(now, run, every=True)) is None or not (note := got[1].get(name)):
        raise Refused(f"the notes of {name} or the comments of PR #2780 could not be read")
    line = engineer.reading(note, now)
    if line is None or line[1]["name"] != name:
        raise Refused("line 1 of its NOTES.md is not its Context line of the last 24 hours")
    jobs = [m[1].strip().rstrip(".").lower() for s in note["body"].splitlines() if (m := JOBS.match(s.strip()))]
    if jobs != ["none"]:
        raise Refused('its NOTES.md must have one "Open jobs:" line, and it must say none')
    if (last := newest(name, got[0])) is None:
        raise Refused("PR #2780 has no brief or result of it")
    if (job := result_job(name, last)) is None:
        raise Refused(f"the newest comment on PR #2780 for it is not its result: {first_line(last)[:80]!r}")
    if (ordered := max(ordered_jobs(name, got[0]), default=job)) > job:
        raise Refused(f"its newest result on PR #2780 is of JOB {job}, and JOB {ordered} has a brief or order for it")
    context: int = line[1]["context"]
    return context


def clear_cloud(name: str, run: Run) -> None:
    try:
        session = json.loads(IDS.read_text(encoding="utf-8"))[name]
    except (OSError, ValueError, LookupError, TypeError) as err:
        raise Refused(f'{IDS} has no session id for it ({{"{name}": "session_..."}})') from err
    if not isinstance(session, str) or not SESSION.fullmatch(session):
        raise Refused(f"the id of {name} in {IDS} is not a session id")
    try:
        done = run(["claude", "-p", "/clear", "--cloud", session], capture_output=True, text=True, timeout=180)
    except (OSError, subprocess.SubprocessError) as err:
        raise Refused(f"claude gave no answer ({type(err).__name__}); tell the lead, try no other way") from err
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip()[:200]
        raise Refused(f"claude exit {done.returncode}: {said}; tell the lead, try no other way")


def main(argv: list[str] | None = None, run: Run = subprocess.run) -> int:
    ap = argparse.ArgumentParser(description="clear a cloud Engineer (make clear-engineer)")
    ap.add_argument("--name", required=True, choices=CLOUD)
    ap.add_argument("--idle", default="", help="'yes': the caller's word that no order was sent since")
    args = ap.parse_args(argv)
    try:
        if args.idle != "yes":
            raise Refused("IDLE=yes is your word that no order was sent to it since its last result")
        context = check_notes(args.name, datetime.now(UTC), run)
        clear_cloud(args.name, run)
    except Refused as err:
        print(f"clear-engineer: refused, {args.name}: {err}", file=sys.stderr)
        return 1
    print(
        f"/clear sent to {args.name}; NOT PROVEN. Its reading before was {context}%. Now the two proof orders in the"
        " cloud-engineer skill; no new work before both are answered."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
