"""The v2 report cards' cadence, Strategy step 6 of wiki/projects/kpi-v2.md: a daily run and a monthly hand check."""

from __future__ import annotations

import csv
import json
import os
import random
import shutil
import time
from collections.abc import Callable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

RETRY_S = 3 * 3600  # why: a failed daily run is tried again after 3 hours, not every minute of the cron
HAND_EVERY_DAYS = 31
HAND_FILES = 10
HAND_LOG = "docs/report-cards/hand-checks.csv"
HAND_COLUMNS = ("date", "commit", "files", "agreed", "rubric_change")


def due(stamp: Path, today: date, now: float) -> bool:
    try:
        got = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if got.get("date") != today.isoformat():
        return True
    return not got.get("ok") and now - float(got.get("at", 0)) >= RETRY_S


def take_lock(lock: Path) -> bool:
    try:
        lock.mkdir(parents=True)
    except FileExistsError:
        try:
            pid = int((lock / "pid").read_text(encoding="utf-8"))
            os.kill(pid, 0)
            return False
        except PermissionError:
            return False
        except (OSError, ValueError):
            shutil.rmtree(lock, ignore_errors=True)
            return take_lock(lock)
    (lock / "pid").write_text(f"{os.getpid()}\n", encoding="utf-8")
    return True


def daily(out: Path, run: Callable[[], Mapping[str, Any]], today: date | None = None) -> str:
    today = today or date.today()
    stamp, lock = out / "daily.stamp", out / "daily.lock"
    out.mkdir(parents=True, exist_ok=True)
    if not due(stamp, today, time.time()):
        return "daily: not due"
    if not take_lock(lock):
        return "daily: a run is still going"
    ok = False
    try:
        rec = run()
        summary = {
            "at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "commit": rec["provenance"]["commit"],
            "provenance": rec["provenance"],
            "cards": {
                card: {"value": c["value"], "letter": c["letter"], "incomplete": c["incomplete"]}
                for card, c in rec["cards"].items()
            },
        }
        tmp = out / "daily.json.tmp"
        tmp.write_text(json.dumps(summary, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, out / "daily.json")
        ok = True
        return f"daily: measured {summary['commit']}"
    finally:
        stamp.write_text(json.dumps({"date": today.isoformat(), "ok": ok, "at": time.time()}), encoding="utf-8")
        shutil.rmtree(lock, ignore_errors=True)


def daily_cards(out: Path) -> dict[str, Any] | None:
    try:
        got = json.loads((out / "daily.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) and isinstance(got.get("cards"), dict) else None


def hand_sample(grades: Mapping[str, float], seed: str, n: int = HAND_FILES) -> list[tuple[str, float]]:
    paths = sorted(grades)
    picked = random.Random(seed).sample(paths, min(n, len(paths)))
    return sorted(((p, grades[p]) for p in picked), key=lambda x: (x[1], x[0]))


def last_hand_check(root: Path) -> date | None:
    try:
        rows = list(csv.DictReader((root / HAND_LOG).open(encoding="utf-8")))
    except OSError:
        return None
    days = [date.fromisoformat(r["date"]) for r in rows if r.get("date")]
    return max(days) if days else None


def hand_check_line(root: Path, today: date | None = None) -> str | None:
    today = today or date.today()
    last = last_hand_check(root)
    if last is not None and (today - last).days < HAND_EVERY_DAYS:
        return None
    when = "never" if last is None else last.isoformat()
    return (
        f"Report cards: the monthly hand check is due (last {when}): "
        "python3 tools/agent/report_cards_v2.py handcheck, then a row in " + HAND_LOG
    )
