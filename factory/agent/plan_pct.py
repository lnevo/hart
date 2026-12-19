#!/usr/bin/env hart-python
# why: lane L3 of wiki/projects/budget-controls.md; the file, the line and the check-in slots are in the pipeline map desc
from __future__ import annotations

import argparse
import math
import os
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

PER_DAY = 12.0
KEEP = 20.0
WEEK_DAYS = 7
# why: the owner's plan week resets on Thursdays at 19:00 local; this is one known reset and later ones are found by adding weeks
RESET = datetime.fromisoformat("2026-12-24T19:00:00")
SLOTS = (6, 18)
MAX_NOTE = 120


class PlanError(ValueError):
    pass


@dataclass(frozen=True)
class Reading:
    at: datetime
    pct: float
    note: str


def log_path() -> Path:
    named = os.environ.get("HART_PLAN_PCT")
    if named:
        return Path(named)
    return Path(os.environ.get("HART_CACHE") or Path.home() / ".cache" / "hart") / "plan-pct.tsv"


def week_start(now: datetime) -> datetime:
    reset = RESET.replace(tzinfo=now.tzinfo)
    weeks = math.ceil((now - reset) / timedelta(days=WEEK_DAYS))
    return reset + timedelta(days=WEEK_DAYS * weeks) - timedelta(days=WEEK_DAYS)


def allowed(at: datetime) -> float:
    # why: 12% a day, and never above the 100 - 20 that keeps 20% at the week's end
    days = (at - week_start(at)) / timedelta(days=1)
    return min(PER_DAY * days, 100.0 - KEEP)


def make(pct: str, note: str | None, now: datetime) -> Reading:
    try:
        value = float((pct or "").strip().rstrip("%"))
    except ValueError:
        raise PlanError(f"pct must be a number from 0 to 100, not {pct!r}") from None
    text = (note or "").strip()
    if not math.isfinite(value) or not 0 <= value <= 100:
        raise PlanError(f"pct must be a number from 0 to 100, not {pct!r}")
    if len(text) > MAX_NOTE or any(not c.isprintable() for c in text):
        raise PlanError(f"note must be one line of at most {MAX_NOTE} characters with no tabs")
    return Reading(now, value, text or "-")


def append(path: Path, reading: Reading) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    row = f"{reading.at.isoformat(timespec='seconds')}\t{reading.pct:.12g}\t{reading.note}\n"
    # why: one write on an O_APPEND descriptor keeps two writers' lines whole
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, row.encode("utf-8"))
    finally:
        os.close(fd)


def read(path: Path) -> tuple[list[Reading], int]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [], 0
    out, bad = [], 0
    for raw in text.split("\n"):
        if not raw.strip():
            continue
        parts = raw.split("\t")
        try:
            at = datetime.fromisoformat(parts[0])
            pct = float(parts[1])
            if len(parts) != 3 or at.tzinfo is None or not 0 <= pct <= 100:
                raise ValueError(raw)
        except (ValueError, IndexError):
            bad += 1
            continue
        out.append(Reading(at, pct, parts[2]))
    return sorted(out, key=lambda r: r.at), bad


def last_slot(now: datetime) -> datetime:
    today = [now.replace(hour=h, minute=0, second=0, microsecond=0) for h in SLOTS]
    past = [s for s in today if s <= now]
    return past[-1] if past else today[-1] - timedelta(days=1)


def due(readings: list[Reading], now: datetime) -> bool:
    return not readings or readings[-1].at < last_slot(now)


def verdict(reading: Reading) -> tuple[str, bool]:
    line = allowed(reading.at)
    gap = reading.pct - line
    day = (reading.at - week_start(reading.at)) / timedelta(days=1)
    head = f"plan {reading.pct:g}% at day {day:.1f} of {WEEK_DAYS}, line {line:.1f}%"
    if gap > 0:
        return f"{head}: OVER by {gap:.1f} points; slow the plan jobs", True
    return f"{head}: under by {-gap:.1f} points", False


def ask_line(path: Path, now: datetime) -> str | None:
    # why: the desk's Open list shows this line while a morning or evening reading is missing; no figure in it
    readings, _ = read(path)
    if not due(readings, now):
        return None
    return "Ask the owner: plan % (one line: make plan-pct PCT=<n>; from /usage, week all models)"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="plan % check-in: record the owner's reading, or check it against the pace line"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add", help="append one reading")
    a.add_argument("--pct", required=True, help="week, all models, from /usage")
    a.add_argument("--at", help="ISO time with offset; default now")
    a.add_argument("--note", default="")
    sub.add_parser("check", help="last reading against the line; exit 1 when over or none yet")
    sub.add_parser("due", help="print the ask line when a morning or evening reading is missing")
    args = ap.parse_args(argv)
    path, now = log_path(), datetime.now().astimezone()
    if args.cmd == "add":
        try:
            at = datetime.fromisoformat(args.at) if args.at else now
            if at.tzinfo is None:
                raise PlanError("--at needs a UTC offset, such as 2026-12-19T10:29:00-05:00")
            reading = make(args.pct, args.note, at)
            append(path, reading)
        except (PlanError, ValueError, OSError) as exc:
            print(f"plan-pct: {exc}", file=sys.stderr)
            return 2
        print(f"plan-pct: {verdict(reading)[0]}; recorded in {path}")
        return 1 if verdict(reading)[1] else 0
    if args.cmd == "due":
        text = ask_line(path, now)
        if text:
            print(text)
        return 0
    readings, bad = read(path)
    if bad:
        print(f"plan-pct: {bad} unreadable lines in {path}", file=sys.stderr)
    if not readings:
        print("plan-pct: no reading yet; ask the owner for /usage")
        return 1
    text, over = verdict(readings[-1])
    print(text + ("" if not due(readings, now) else "; a newer reading is due"))
    return 1 if over else 0


if __name__ == "__main__":
    raise SystemExit(main())
