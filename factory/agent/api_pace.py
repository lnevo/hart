#!/usr/bin/env hart-python
# why: lane L4 of wiki/projects/budget-controls.md; the API pool only, the plan pool is never read or held here
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import budget_forecast  # noqa: E402
import job_queue  # noqa: E402
import launch_log  # noqa: E402

from budget_forecast import Reading  # noqa: E402

HOLD, LAUNCH, IDLE, REFUSE = "hold", "launch", "idle", "refuse"
STALE = timedelta(hours=24)  # why: a balance reading older than this no longer rebases the line; hold until a new one
STARTING = timedelta(minutes=15)  # why: a queue item moved to launched/ this recently may not have its result.json yet
RUNNING_MAX = timedelta(hours=12)  # why: a result.json still "running" after this is a crashed job, not a live one
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")  # why: the launcher's own --name rule
QUEUE_KEYS = {"name", "budget", "prompt_file", "agent", "model", "max_turns", "project", "lane", "what", "brief"}
LAUNCHER = "tools/api-jobs/claude-api-job"
Rows = list[launch_log.Launch | launch_log.End]


@dataclass(frozen=True)
class Job:
    name: str
    budget: float
    args: tuple[str, ...]
    source: Path


@dataclass(frozen=True)
class Decision:
    action: str
    balance: float | None
    line: float | None
    job: str
    reason: str


def _time(name: str, now: datetime) -> datetime:
    return budget_forecast._at(getattr(budget_forecast, name), now)


def target(now: datetime, reading: Reading) -> float:
    # why: straight line from the reading to the reserve at Thursday noon, then to zero by Thursday 19:00
    reserve_until, use_all_by = _time("RESERVE_UNTIL", now), _time("USE_ALL_BY", now)
    points = [(reading.at, reading.balance)]
    if reading.at < reserve_until:
        points.append((reserve_until, min(budget_forecast.RESERVE, reading.balance)))
    points.append((use_all_by, 0.0))
    if now <= points[0][0]:
        return points[0][1]
    for (t0, b0), (t1, b1) in zip(points, points[1:]):
        if now <= t1:
            return b0 + (b1 - b0) * (now - t0) / (t1 - t0)
    return 0.0


def unusable(now: datetime, reading: Reading | str, launches: Rows) -> str | None:
    # why: no reading, a stale one, or an ended job with no spend figure leaves the balance unknown; every caller holds
    if isinstance(reading, str):
        return reading
    if reading.at > now or now - reading.at > STALE:
        return f"balance reading of {reading.at:%m-%d %H:%M} is stale or ahead; update it (make api-pace BALANCE=)"
    unknown = sum(
        isinstance(e, launch_log.End) and e.pool == "api" and e.cost is None and e.at >= reading.at for e in launches
    )
    if unknown:
        return f"{unknown} ended api jobs have no spend figure; update the balance"
    return None


def default_total_cap() -> float:
    # why: the launcher's --total-cap default; a queued job runs with it, so decide() and admit() test the same cap
    return float(os.environ.get("API_JOBS_TOTAL_CAP", 200))


def over_cap(now: datetime, reading: Reading, launches: Rows, cap: float, total_cap: float) -> str | None:
    # why: like with like: today's real spend plus this job's cap against today's budget, the --total-cap and the reserve floor
    d = budget_forecast.daily(launches, now, reading)
    floor = budget_forecast.RESERVE if now < _time("RESERVE_UNTIL", now) else 0.0
    if d.left - cap < floor:
        return f"its ${cap:.2f} cap would take the ${d.left:.2f} left under the ${floor:.2f} floor"
    if d.spent + cap > total_cap:
        return f"today ${d.spent:.2f} spent + ${cap:.2f} cap would pass the ${total_cap:.2f} total cap"
    if d.spent + cap > d.budget:
        return f"today ${d.spent:.2f} spent + ${cap:.2f} cap would pass today's ${d.budget:.2f} budget"
    return None


def decide(
    now: datetime, reading: Reading | str, launches: Rows, head: Job | str | None, running: list[str]
) -> Decision:
    # why: head is the next queued job, an error text for an unreadable one, or None for an empty queue
    if why := unusable(now, reading, launches):
        return Decision(HOLD, None, None, "-", why)
    assert isinstance(reading, Reading)  # why: unusable() returned the text for a str reading
    balance, line = budget_forecast.daily(launches, now, reading).left, round(target(now, reading), 2)
    if now >= _time("USE_ALL_BY", now):
        return Decision(HOLD, balance, line, "-", "past the use-all deadline")
    if running:
        return Decision(HOLD, balance, line, "-", f"one job at a time; running: {', '.join(running)}")
    if balance < line:
        return Decision(HOLD, balance, line, "-", f"under the target line by ${line - balance:.2f}")
    if head is None:
        return Decision(IDLE, balance, line, "-", "over the target line; nothing queued")
    if isinstance(head, str):
        return Decision(HOLD, balance, line, "-", f"queue head unreadable: {head}")
    if why := over_cap(now, reading, launches, head.budget, default_total_cap()):
        return Decision(HOLD, balance, line, head.name, why)
    return Decision(LAUNCH, balance, line, head.name, f"over the target line by ${balance - line:.2f}")


def admit(now: datetime, reading: Reading | str, launches: Rows, cap: float, total_cap: float) -> Decision:
    # why: the launcher's own check for any launch, queued or by hand; balance is what is left, line is today's budget
    if why := unusable(now, reading, launches):
        return Decision(REFUSE, None, None, "-", why)
    assert isinstance(reading, Reading)  # why: unusable() returned the text for a str reading
    d = budget_forecast.daily(launches, now, reading)
    if why := over_cap(now, reading, launches, cap, total_cap):
        return Decision(REFUSE, d.left, d.budget, "-", why)
    return Decision(LAUNCH, d.left, d.budget, "-", f"today ${d.spent + cap:.2f} with this cap, of ${d.budget:.2f}")


def usage_line(now: datetime, reading: Reading | str, launches: Rows) -> str:
    if why := unusable(now, reading, launches):
        return f"API: unknown ({why})"
    assert isinstance(reading, Reading)  # why: unusable() returned the text for a str reading
    d = budget_forecast.daily(launches, now, reading)
    return f"API: ${d.spent:.2f} today of ${d.budget:.2f} · ${d.left:.2f} left"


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


def render(d: Decision) -> str:
    where = "" if d.balance is None else f": ${d.balance:.2f} against the ${d.line:.2f} line"
    job = "" if d.job == "-" else f" {d.job}"
    return f"API pace{where}; {d.action}{job} ({d.reason}); the plan pool is not affected"


def jobs_dir() -> Path:
    named = os.environ.get("HART_API_JOBS_DIR")
    return Path(named) if named else launch_log.log_path().parent / "api-jobs"


def reading_now(now: datetime) -> Reading | str:
    try:
        return budget_forecast.load_balance(budget_forecast.balance_path(), now)
    except (OSError, ValueError) as exc:
        return str(exc)


def check_launch(cap: float, total_cap: float, name: str, now: datetime, record: bool) -> Decision:
    # why: called by tools/api-jobs/claude_api_job.py before any job folder; a refusal is a pace line in the launch log
    log = launch_log.log_path()
    d = replace(admit(now, reading_now(now), launch_log.read(log)[0], cap, total_cap), job=name)
    # why: d.spent counts ended jobs only, so a job still running would let two hand launches pass the budget together
    if d.action == LAUNCH and (running := running_jobs(jobs_dir(), now, name)):
        d = replace(d, action=REFUSE, reason=f"one job at a time; running: {', '.join(running)}")
    if record and d.action != LAUNCH:
        launch_log.append_text(log, pace_line(now, d))
    return d


def parse_job(source: Path) -> Job:
    # why: a queue file is a JSON object of launcher options; anything else raises ValueError with the reason
    data = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or set(data) - QUEUE_KEYS:
        raise ValueError(f"{source.name}: keys must be among {', '.join(sorted(QUEUE_KEYS))}")
    name, budget, prompt = data.get("name"), data.get("budget"), data.get("prompt_file")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError(f"{source.name}: name must be [a-z0-9-]")
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or not 0 < budget <= 50:
        raise ValueError(f"{source.name}: budget must be dollars above 0 and at most 50")
    if not isinstance(prompt, str) or not Path(prompt).is_absolute() or not Path(prompt).is_file():
        raise ValueError(f"{source.name}: prompt_file must be an absolute path to a file")
    args = ["--name", name, "--budget", f"{budget:.2f}", "--prompt-file", prompt]
    for key in ("agent", "model", "max_turns", "project", "lane", "what", "brief"):
        value = data.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int)) or str(value).startswith("-"):
            raise ValueError(f"{source.name}: {key} must be a plain value")
        args += [f"--{key.replace('_', '-')}", str(value)]
    return Job(name, float(budget), tuple(args), source)


def queue_head(base: Path) -> Job | str | None:
    items = sorted((base / "queue").glob("*.json"))
    if not items:
        return None
    try:
        return parse_job(items[0])
    except (OSError, ValueError) as exc:
        return str(exc)


def running_jobs(base: Path, now: datetime, skip: str | None = None) -> list[str]:
    # why: skip is the job asking, so a queued job the tick just moved to launched/ does not refuse itself
    names = []
    for result in sorted(base.glob("*/result.json")):
        try:
            data = json.loads(result.read_text(encoding="utf-8"))
            started = datetime.fromisoformat(data["started"]).astimezone(now.tzinfo)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if data.get("status") == "running" and now - started < RUNNING_MAX:
            names.append(str(data.get("name") or result.parent.name))
    for item in sorted((base / "queue" / "launched").glob("*.json")):
        if now.timestamp() - item.stat().st_mtime < STARTING.total_seconds():
            if skip is not None and skip in (item.stem, _queued_name(item)):
                continue
            names.append(item.stem)
    return names


def _queued_name(item: Path) -> str | None:
    try:
        name = json.loads(item.read_text(encoding="utf-8")).get("name")
    except (OSError, ValueError, AttributeError):
        return None
    return name if isinstance(name, str) else None


def start(job: Job, base: Path, launcher: list[str]) -> Path:
    # why: the queue file moves to launched/ before the start, so no later tick starts it again
    done = base / "queue" / "launched"
    done.mkdir(parents=True, exist_ok=True)
    moved = done / job.source.name
    job.source.replace(moved)
    moved.touch()
    try:
        # why: job_queue's start waits STARTUP_WAIT seconds; a launcher that exits non-zero by then (no key, make wt, its own refusal) is a failed start
        job_queue.start_detached([*launcher, *job.args])
    except (OSError, job_queue.QueueError):
        # why: a failed start puts the item back, so it is tried again and not lost
        moved.replace(job.source)
        raise
    return moved


def tick(now: datetime, log: Path, base: Path, reading: Reading | str, launcher: list[str]) -> Decision:
    launches, _ = launch_log.read(log)
    head = queue_head(base)
    d = decide(now, reading, launches, head, running_jobs(base, now))
    launch_log.append_text(log, pace_line(now, d))
    if d.action == LAUNCH and isinstance(head, Job):
        try:
            start(head, base, launcher)
        except (OSError, job_queue.QueueError) as exc:
            failed = Decision(HOLD, d.balance, d.line, head.name, f"launch failed: {exc}")
            launch_log.append_text(log, pace_line(now, failed))
            return failed
        launch_log.append(log, launch_log.make("api", str(head.budget), "L4 pace", head.name, now))
    return d


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="API pace: hold or launch the next queued api-job against the target line")
    ap.add_argument("--tick", action="store_true", help="record the decision in the launch log and act on it")
    ap.add_argument("--usage", action="store_true", help="print one line: today's API spend, budget and what is left")
    ap.add_argument("--balance", type=float, help="set the API balance reading in dollars (rebases the line)")
    ap.add_argument("--at", help="local ISO time of --balance (default now)")
    args = ap.parse_args(argv)
    now = datetime.now().astimezone()
    log = launch_log.log_path()
    try:
        if args.at and args.balance is None:
            raise ValueError("--at goes with --balance")
        if args.balance is not None:
            if not math.isfinite(args.balance) or args.balance < 0:
                raise ValueError("--balance must be 0 or more")
            at = budget_forecast._at(args.at, now) if args.at else now
            budget_forecast.save_balance(budget_forecast.balance_path(), Reading(args.balance, at))
        reading, base = reading_now(now), jobs_dir()
        if args.usage:
            print(usage_line(now, reading, launch_log.read(log)[0]))
            return 0
        if args.tick:
            d = tick(now, log, base, reading, [str(hartlib.root.REPO_ROOT / LAUNCHER)])
        else:
            d = decide(now, reading, launch_log.read(log)[0], queue_head(base), running_jobs(base, now))
    except (OSError, ValueError, launch_log.LaunchError) as exc:
        print(f"api-pace: {exc}; holding", file=sys.stderr)
        return 2
    print(render(d))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
