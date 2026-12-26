#!/usr/bin/env hart-python
# why: lane L5 of archive/history/wiki/projects/budget-controls.md; reads the launch log through launch_log, no second reader
from __future__ import annotations

import argparse
import math
import os
import sys
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import launch_log

# why: the $200 grant renews on the 21st with no rollover; $15 reserve until noon on the 20th, empty by 19:00 that day; fixed dates, moved by hand at each renewal; the balance reading is in the config file, not here
DAILY_CEILING = 25.0  # why: unused credit is lost at renewal, so the spend may come early; at most this much a day
RESERVE = 15.0
RESERVE_UNTIL = "2027-01-20T12:00"
USE_ALL_BY = "2027-01-20T19:00"
DAY = 86400.0
MIN_DAYS = 0.25  # why: a rate over under six hours is noise; the rate uses at least this much time


@dataclass(frozen=True)
class Forecast:
    start: datetime
    now: datetime
    balance: float
    spent: float
    unknown: int
    rate: float
    days_left: float
    end_balance: float
    runs_out: datetime | None
    needed: float
    reserve_held: bool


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
    path.parent.mkdir(parents=True, exist_ok=True)
    text = f'balance = {reading.balance:.2f}\nat = "{reading.at.replace(tzinfo=None).isoformat(timespec="minutes")}"\n'
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def daily(launches: list[launch_log.Launch | launch_log.End], now: datetime, reading: Reading) -> Daily:
    # why: today's real spend (local calendar day) against the daily ceiling, the reserve held until RESERVE_UNTIL
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    api = [e for e in launches if isinstance(e, launch_log.End) and e.pool == "api" and e.cost is not None]
    today = sum(e.cost for e in api if e.at >= day_start)
    left = reading.balance - sum(e.cost for e in api if e.at >= reading.at)
    # why: the reading already holds today's spend before it, so left + today is the balance at midnight
    at_midnight = left + today
    reserve = RESERVE if now < _at(RESERVE_UNTIL, now) else 0.0
    budget = min(DAILY_CEILING, max(at_midnight - reserve, 0.0)) if now < _at(USE_ALL_BY, now) else 0.0
    return Daily(round(today, 2), round(budget, 2), round(left, 2))


def forecast(
    launches: list[launch_log.Launch | launch_log.End], now: datetime, balance: float, start: datetime
) -> Forecast:
    ended = [e for e in launches if isinstance(e, launch_log.End) and e.pool == "api" and e.at >= start]
    spent = sum(e.cost or 0.0 for e in ended)
    unknown = sum(e.cost is None for e in ended)
    current = balance - spent
    elapsed = max((now - start).total_seconds() / DAY, MIN_DAYS)
    rate = spent / elapsed
    deadline = _at(USE_ALL_BY, now)
    days_left = max((deadline - now).total_seconds() / DAY, 0.0)
    runs_out = now + timedelta(days=current / rate) if rate > 0 and current > 0 else None
    # why: below the reserve before its end is a breach even when the balance is not yet zero
    reserve_held = current >= RESERVE or now >= _at(RESERVE_UNTIL, now)
    needed = current / days_left if days_left else 0.0
    return Forecast(
        start, now, balance, spent, unknown, rate, days_left, current - rate * days_left, runs_out, needed, reserve_held
    )


def verdict(f: Forecast) -> str:
    deadline = _at(USE_ALL_BY, f.now)
    if f.days_left == 0:
        return f"past the deadline; ${max(f.balance - f.spent, 0):.2f} left"
    if f.runs_out is not None and f.runs_out < deadline:
        return f"runs out {f.runs_out:%a %m-%d %H:%M}, {(deadline - f.runs_out).total_seconds() / DAY:.1f} days early"
    return f"${f.end_balance:.2f} left at {deadline:%a %m-%d %H:%M}; spend ${f.needed:.2f} a day to use it all"


def render_api(f: Forecast) -> str:
    current = f.balance - f.spent
    text = (
        f"API forecast: ${f.spent:.2f} spent since {f.start:%m-%d %H:%M} on the ${f.balance:.2f} balance, about ${current:.2f} left;"
        f" ${f.rate:.2f} a day against the ${DAILY_CEILING:.2f} daily ceiling; {verdict(f)}"
    )
    if f.unknown:
        text += f" ({f.unknown} ended jobs with no spend figure)"
    if not f.reserve_held:
        text += f"\nRESERVE: under the ${RESERVE:.0f} reserve before {_at(RESERVE_UNTIL, f.now):%a %m-%d %H:%M}"
    return text


def render_plan(result: launch_log.Totals | None, days: int) -> str:
    plan = result.pools.get("plan") if result else None
    if not plan:
        return f"Plan pool: no launches in the last {days} days (the plan % is the owner's to read)"
    per_day = plan.launches / days
    return f"Plan pool: {plan.launches} launches, ${plan.cap:.2f} cap in the last {days} days ({per_day:.1f} a day); the plan % is the owner's to read"


def run(path: Path, now: datetime, balance: float, start: datetime, days: int = 7) -> str:
    launches, _ = launch_log.read(path)
    lines = [
        render_api(forecast(launches, now, balance, start)),
        render_plan(launch_log.summary(path, now, days), days),
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="budget forecast per pool from the launch log")
    ap.add_argument("--balance", type=float, help=f"API balance in dollars at --at (default: {balance_path()})")
    ap.add_argument("--at", help="local time of --balance, ISO (default now)")
    ap.add_argument("--days", type=int, default=7, help="window of the plan-pool launch count")
    ap.add_argument("--quiet", action="store_true", help="print nothing when no launch log or no balance exists")
    args = ap.parse_args(argv)
    now = datetime.now().astimezone()
    if args.at and args.balance is None:
        print("budget-forecast: --at goes with --balance", file=sys.stderr)
        return 2
    try:
        start = _at(args.at, now) if args.at else now
    except ValueError:
        print(f"budget-forecast: --at must be an ISO time, not {args.at!r}", file=sys.stderr)
        return 2
    if (args.balance is not None and args.balance < 0) or args.days < 1:
        print("budget-forecast: --balance must be 0 or more and --days 1 or more", file=sys.stderr)
        return 2
    path = launch_log.log_path()
    try:
        reading = Reading(args.balance, start) if args.balance is not None else load_balance(balance_path(), now)
    except ValueError as exc:
        if not args.quiet:
            print(f"budget-forecast: {exc}")
        return 0
    if not path.is_file():
        if not args.quiet:
            print(f"budget-forecast: no launch log yet at {path}")
        return 0
    print(run(path, now, reading.balance, reading.at, args.days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
