#!/usr/bin/env hart-python
# why: lane L4 of archive/history/wiki/projects/budget-controls.md; the API pool only, the plan pool is never read here
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from typing import NamedTuple
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", root=hartlib.root.find_root(__file__))
import budget_forecast  # noqa: E402
import launch_log  # noqa: E402
import owner_notify  # noqa: E402

from budget_forecast import UNKNOWN_CAP, Reading  # noqa: E402

LAUNCH, REFUSE = "launch", "refuse"
OLD = timedelta(days=7)  # why: only spend outside the launcher drifts from the calculated balance; weekly is enough
SET_BALANCE = "make api-pace BALANCE=<dollars>"
RUNNING_MAX = timedelta(hours=12)  # why: a result.json still "running" after this is a crashed job, not a live one
MAX_RUNNING = 2  # why: the caps of the jobs running now count against the day (committed)
Rows = list[launch_log.Launch | launch_log.End]


@dataclass(frozen=True)
class Decision:
    action: str
    balance: float | None
    line: float | None
    job: str
    reason: str


def _time(name: str, now: datetime) -> datetime:
    return budget_forecast._at(getattr(budget_forecast, name), now)


def unusable(now: datetime, reading: Reading | str) -> str | None:
    # why: no reading or one dated ahead leaves the balance unknown; every caller refuses. An old one does not block
    if isinstance(reading, str):
        return reading
    if reading.at > now:
        return f"balance reading of {reading.at:%m-%d %H:%M} is dated ahead of now; set a new one: {SET_BALANCE}"
    return None


def old_note(now: datetime, reading: Reading | str) -> str:
    if isinstance(reading, str) or now - reading.at <= OLD:
        return ""
    return f"; the balance reading is {(now - reading.at).days} days old, set a new one: {SET_BALANCE}"


def remind(now: datetime, reading: Reading | str) -> None:
    if isinstance(reading, str) or not old_note(now, reading):
        return
    text = f"The API balance reading of {reading.at:%Y-%m-%d %H:%M} is over {OLD.days} days old; API jobs go on, "
    text += f"counting the launcher's spend since. Set a new one: {SET_BALANCE}"
    notice = owner_notify.Notice("api-balance-old", f"api-balance-old:{reading.at:%Y-%m-%dT%H:%M}", text)
    try:
        owner_notify.raise_new([notice], owner_notify.recent_events(reading.at), dry_run=False)
    except (OSError, ValueError) as exc:
        print(f"api-pace: owner reminder not raised: {exc}", file=sys.stderr)


def default_total_cap() -> float:
    # why: the launcher's --total-cap default
    return float(os.environ.get("API_JOBS_TOTAL_CAP", 200))


class Caps(NamedTuple):
    job: float  # why: this job's budget
    total: float  # why: the launcher's --total-cap


def over_cap(now: datetime, d: budget_forecast.Daily, caps: Caps, committed: float = 0.0) -> str | None:
    # why: like with like: today's real spend plus the caps of the jobs running (no End row yet) plus this job's cap
    # why: against today's budget, the --total-cap and the reserve floor; d is budget_forecast.daily() for today
    cap, total_cap = caps
    floor = budget_forecast.RESERVE if now < _time("RESERVE_UNTIL", now) else 0.0
    held = f" + ${committed:.2f} for the jobs running" if committed else ""
    if d.left <= floor:
        return f"the ${d.left:.2f} left is at or under the ${floor:.2f} reserve"
    if d.left - committed - cap < floor:
        return f"its ${cap:.2f} cap{held} would take the ${d.left:.2f} left under the ${floor:.2f} floor"
    if d.spent + committed + cap > total_cap:
        return f"today ${d.spent:.2f} spent{held} + ${cap:.2f} cap would pass the ${total_cap:.2f} total cap"
    if d.spent + committed + cap > d.budget:
        return f"today ${d.spent:.2f} spent{held} + ${cap:.2f} cap would pass today's ${d.budget:.2f} budget"
    return None


def admit(now: datetime, reading: Reading | str, launches: Rows, caps: Caps, committed: float = 0.0) -> Decision:
    # why: the launcher's own check; balance is what is left, line is today's budget
    if why := unusable(now, reading):
        return Decision(REFUSE, None, None, "-", why)
    assert isinstance(reading, Reading)  # why: unusable() returned the text for a str reading
    d = budget_forecast.daily(launches, now, reading)
    if why := over_cap(now, d, caps, committed):
        return Decision(REFUSE, d.left, d.budget, "-", why)
    today = d.spent + committed + caps.job
    return Decision(LAUNCH, d.left, d.budget, "-", f"today ${today:.2f} with this cap, of ${d.budget:.2f}")


def usage_line(now: datetime, reading: Reading | str, launches: Rows) -> str:
    if why := unusable(now, reading):
        return f"API: unknown ({why})"
    assert isinstance(reading, Reading)  # why: unusable() returned the text for a str reading
    d = budget_forecast.daily(launches, now, reading)
    return f"API: ${d.spent:.2f} today of ${d.budget:.2f} · ${d.left:.2f} left{old_note(now, reading)}"


def pace_line(now: datetime, d: Decision) -> str:
    def money(value: float | None) -> str:
        return launch_log.NONE if value is None else f"{value:.2f}"

    reason = " ".join(d.reason.split())[: launch_log.MAX_FIELD]
    fields = (
        now.isoformat(timespec="seconds"),
        launch_log.PACE,
        d.action,
        money(d.balance),
        money(d.line),
        d.job,
        reason,
    )
    return "\t".join(fields) + "\n"


def jobs_dir() -> Path:
    named = os.environ.get("HART_API_JOBS_DIR")
    return Path(named) if named else launch_log.log_path().parent / "api-jobs"


def reading_now(now: datetime) -> Reading | str:
    try:
        return budget_forecast.load_balance(budget_forecast.balance_path(), now)
    except (OSError, ValueError) as exc:
        return str(exc)


def unlogged(base: Path, rows: Rows, now: datetime) -> Rows:
    logged = {e.name for e in rows if isinstance(e, launch_log.End)}
    found: Rows = []
    for result in sorted(base.glob("*/result.json")):
        data, status = launch_log.read_result(result)
        if result.parent.name in logged or status.startswith("refused"):
            continue
        try:
            started = datetime.fromisoformat(str(data.get("started"))).astimezone(now.tzinfo)
        except ValueError:
            started = datetime.fromtimestamp(result.stat().st_mtime, now.tzinfo)
        if status == "running" and now - started < RUNNING_MAX:
            continue
        seconds = launch_log._number(data.get("seconds"))
        ended = started + (RUNNING_MAX if seconds is None else timedelta(seconds=seconds))
        found.append(launch_log.end_from_result(result, launch_log.JobTags("api"), min(ended, now)))
    return found


def priced(base: Path, rows: Rows) -> Rows:
    # why: a row with no spend takes the figure in the job's result.json; a job is charged once
    known = {e.name for e in rows if isinstance(e, launch_log.End) and e.cost is not None}
    out: Rows = []
    for row in rows:
        if isinstance(row, launch_log.End) and row.pool == "api" and row.cost is None:
            data, _ = launch_log.read_result(base / row.name / "result.json")
            if (spent := launch_log._number(data.get("cost_usd"))) is not None:
                if row.name in known:
                    continue
                known.add(row.name)
                row = replace(row, cost=spent)
        out.append(row)
    return out


def books(now: datetime, reading: Reading | str, log: Path, base: Path) -> tuple[Reading | str, Rows]:
    if isinstance(reading, str):
        return reading, []
    try:
        rows, bad = launch_log.read(log, reading.at)
        if bad:
            return f"{bad} line(s) of the launch log {log} cannot be read; fix or remove them", []
        return reading, priced(base, rows) + unlogged(base, rows, now)
    except (OSError, ValueError) as exc:
        return f"the launch log cannot be read: {exc}", []


def check_launch(cap: float, total_cap: float, name: str, now: datetime, record: bool) -> Decision:
    # why: called by tools/api-jobs/claude_api_job.py before any job folder; a refusal is a pace line in the launch log
    log = launch_log.log_path()
    running = _running(jobs_dir(), now)
    reading, rows = books(now, reading_now(now), log, jobs_dir())
    d = replace(admit(now, reading, rows, Caps(cap, total_cap), sum(running.values())), job=name)
    if d.action == LAUNCH and len(running) >= MAX_RUNNING:
        d = replace(d, action=REFUSE, reason=f"at most {MAX_RUNNING} jobs at once; running: {', '.join(running)}")
    d = replace(d, reason=d.reason + old_note(now, reading))
    if record:
        remind(now, reading)
    if record and d.action != LAUNCH:
        launch_log.append_text(log, pace_line(now, d))
    return d


def _budget(data: object) -> float:
    value = data.get("budget") if isinstance(data, dict) else None
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else UNKNOWN_CAP


def _running(base: Path, now: datetime) -> dict[str, float]:
    # why: job id -> the budget it was given (two running jobs of one name are two)
    found: dict[str, float] = {}
    for result in sorted(base.glob("*/result.json")):
        try:
            data = json.loads(result.read_text(encoding="utf-8"))
            started = datetime.fromisoformat(data["started"]).astimezone(now.tzinfo)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if data.get("status") == "running" and now - started < RUNNING_MAX:
            found[result.parent.name] = _budget(data)
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The API balance left and today's budget")
    ap.add_argument("--balance", type=float, help="set the API balance reading in dollars (rebases today's budget)")
    ap.add_argument("--at", help="local ISO time of --balance (default now)")
    args = ap.parse_args(argv)
    now = datetime.now().astimezone()
    try:
        if args.at and args.balance is None:
            raise ValueError("--at goes with --balance")
        if args.balance is not None:
            if not math.isfinite(args.balance) or args.balance < 0:
                raise ValueError("--balance must be 0 or more")
            at = budget_forecast._at(args.at, now) if args.at else now
            budget_forecast.save_balance(budget_forecast.balance_path(), Reading(args.balance, at))
            if now - at <= OLD:
                owner_notify.resolve("api-balance-old", now)
    except (OSError, ValueError) as exc:
        print(f"api-pace: {exc}", file=sys.stderr)
        return 2
    print(usage_line(now, *books(now, reading_now(now), launch_log.log_path(), jobs_dir())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
