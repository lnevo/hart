# why: lane L5 of archive/history/wiki/projects/budget-controls.md; the API balance reading and today's budget, for api_pace.py
from __future__ import annotations

import math
import os
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import launch_log
import session_spend
from context_monitor import write_text_atomic

# why: the $200 grant renews on the 21st with no rollover; $15 reserve until noon on the 20th, empty by 19:00 that day; fixed dates, moved by hand at each renewal; the balance reading is in the config file, not here
DAILY_CEILING = 25.0  # why: unused credit is lost at renewal, so the spend may come early; at most this much a day
RESERVE = 15.0
RESERVE_UNTIL = "2027-01-20T12:00"
USE_ALL_BY = "2027-01-20T19:00"
UNKNOWN_CAP = 50.0  # why: a job whose budget cannot be read counts at the most a job may be given


@dataclass(frozen=True)
class Reading:
    balance: float
    at: datetime


@dataclass(frozen=True)
class Daily:
    spent: float
    budget: float
    left: float


def _at(text: str, zone: datetime) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=zone.tzinfo)


def balance_path() -> Path:
    named = os.environ.get("HART_API_BALANCE")
    return Path(named) if named else Path.home() / ".config" / "hart" / "api-balance.toml"


def load_balance(path: Path, now: datetime) -> Reading:
    # why: one owner-kept value, `balance = <dollars>` and `at = "<ISO local time>"`; anything else raises ValueError
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"no API balance set in {path}; make api-pace BALANCE=<dollars> AT=<ISO time>") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    balance, at = data.get("balance"), data.get("at")
    if isinstance(balance, bool) or not isinstance(balance, (int, float)) or not math.isfinite(balance) or balance < 0:
        raise ValueError(f"{path}: balance must be dollars, 0 or more")
    if not isinstance(at, str):
        raise ValueError(f"{path}: at must be an ISO local time in quotes")
    return Reading(float(balance), _at(at, now))


def save_balance(path: Path, reading: Reading) -> None:
    text = f'balance = {reading.balance:.2f}\nat = "{reading.at.replace(tzinfo=None).isoformat(timespec="minutes")}"\n'
    write_text_atomic(path, text)


def cost(end: launch_log.End) -> float:
    return next((c for c in (end.cost, end.cap) if c is not None), UNKNOWN_CAP)


def spent(launches: list[launch_log.Launch | launch_log.End], since: datetime, now: datetime) -> float:
    """What the API key paid since then: the launcher's jobs, and the sessions billed to the key."""
    jobs = sum(cost(e) for e in launches if isinstance(e, launch_log.End) and e.pool == "api" and e.at >= since)
    sessions = session_spend.summarize(session_spend.sessions_path(), since, now)
    return jobs + (sessions["api"] if sessions else 0.0)


def daily(launches: list[launch_log.Launch | launch_log.End], now: datetime, reading: Reading) -> Daily:
    # why: today's real spend (local calendar day) against the daily ceiling, the reserve held until RESERVE_UNTIL
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today = spent(launches, day_start, now)
    left = reading.balance - spent(launches, reading.at, now)
    # why: the reading already holds today's spend before it, so left + today is the balance at midnight
    at_midnight = left + today
    reserve = RESERVE if now < _at(RESERVE_UNTIL, now) else 0.0
    budget = min(DAILY_CEILING, max(at_midnight - reserve, 0.0)) if now < _at(USE_ALL_BY, now) else 0.0
    return Daily(round(today, 2), round(budget, 2), round(left, 2))
