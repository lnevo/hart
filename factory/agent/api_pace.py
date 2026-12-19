#!/usr/bin/env hart-python
# why: lane L4 of wiki/projects/budget-controls.md; the API pool only, the plan pool is never read or held here
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import budget_forecast  # noqa: E402
import launch_log  # noqa: E402

HOLD, LAUNCH, IDLE = "hold", "launch", "idle"
STALE = timedelta(hours=24)  # why: a balance reading older than this no longer rebases the line; hold until a new one
STARTING = timedelta(minutes=15)  # why: a queue item moved to launched/ this recently may not have its result.json yet
RUNNING_MAX = timedelta(hours=12)  # why: a result.json still "running" after this is a crashed job, not a live one
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")  # why: the launcher's own --name rule
QUEUE_KEYS = {"name", "budget", "prompt_file", "agent", "model", "max_turns", "project", "lane", "what", "brief"}
LAUNCHER = "tools/api-jobs/claude-api-job"


@dataclass(frozen=True)
class Reading:
    balance: float
    at: datetime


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


def target(now: datetime, reading: Reading) -> float:
    # why: straight line from the reading to the reserve at Thursday noon, then to zero by Thursday 19:00
    reserve_until = budget_forecast._at(budget_forecast.RESERVE_UNTIL, now)
    use_all_by = budget_forecast._at(budget_forecast.USE_ALL_BY, now)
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


def decide(
    now: datetime,
    reading: Reading,
    launches: list[launch_log.Launch | launch_log.End],
    head: Job | str | None,
    running: list[str],
) -> Decision:
    # why: head is the next queued job, an error text for an unreadable one, or None for an empty queue
    if reading.at > now or now - reading.at > STALE:
        return Decision(
            HOLD, None, None, "-", f"balance reading of {reading.at:%m-%d %H:%M} is stale or ahead; rebase it"
        )
    f = budget_forecast.forecast(launches, now, reading.balance, reading.at)
    if f.unknown:
        return Decision(HOLD, None, None, "-", f"{f.unknown} ended api jobs have no spend figure; rebase the balance")
    balance, line = round(reading.balance - f.spent, 2), round(target(now, reading), 2)
    if now >= budget_forecast._at(budget_forecast.USE_ALL_BY, now):
        return Decision(HOLD, balance, line, "-", "past the use-all deadline")
    if running:
        return Decision(HOLD, balance, line, "-", f"one job at a time; running: {', '.join(running)}")
    if balance < line:
        return Decision(HOLD, balance, line, "-", f"under the target line by ${line - balance:.2f}")
    if head is None:
        return Decision(IDLE, balance, line, "-", "over the target line; nothing queued")
    if isinstance(head, str):
        return Decision(HOLD, balance, line, "-", f"queue head unreadable: {head}")
    floor = budget_forecast.RESERVE if now < budget_forecast._at(budget_forecast.RESERVE_UNTIL, now) else 0.0
    if balance - head.budget < floor:
        return Decision(
            HOLD, balance, line, head.name, f"its ${head.budget:.2f} cap would go under the ${floor:.2f} floor"
        )
    return Decision(LAUNCH, balance, line, head.name, f"over the target line by ${balance - line:.2f}")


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


def cache_dir() -> Path:
    return Path(os.environ.get("HART_CACHE") or Path.home() / ".cache" / "hart")


def readings_path() -> Path:
    return cache_dir() / "api-balance.tsv"


def jobs_dir() -> Path:
    return Path(os.environ.get("HART_API_JOBS_DIR") or cache_dir() / "api-jobs")


def latest_reading(path: Path, now: datetime) -> Reading:
    # why: the newest good line of the readings file wins; with none, the project page's reading
    best = Reading(budget_forecast.BALANCE, budget_forecast._at(budget_forecast.BALANCE_AT, now))
    try:
        rows = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return best
    for row in rows:
        parts = row.split("\t")
        try:
            at, balance = datetime.fromisoformat(parts[0]), float(parts[1])
        except (IndexError, ValueError):
            continue
        if len(parts) == 2 and at.tzinfo is not None and balance >= 0 and at >= best.at:
            best = Reading(balance, at)
    return best


def record_reading(path: Path, reading: Reading) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{reading.at.isoformat(timespec='seconds')}\t{reading.balance:.2f}\n")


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


def running_jobs(base: Path, now: datetime) -> list[str]:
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
            names.append(item.stem)
    return names


def start(job: Job, base: Path, launcher: list[str]) -> Path:
    # why: the queue file moves to launched/ before the start, so no later tick starts it again
    done = base / "queue" / "launched"
    done.mkdir(parents=True, exist_ok=True)
    moved = done / job.source.name
    job.source.replace(moved)
    moved.touch()
    with (done / f"{job.source.stem}.out").open("w", encoding="utf-8") as out:
        subprocess.Popen(
            [*launcher, *job.args],
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    return moved


def tick(now: datetime, log: Path, base: Path, reading: Reading, launcher: list[str]) -> Decision:
    launches, _ = launch_log.read(log)
    head = queue_head(base)
    d = decide(now, reading, launches, head, running_jobs(base, now))
    launch_log.append_text(log, pace_line(now, d))
    if d.action == LAUNCH and isinstance(head, Job):
        try:
            start(head, base, launcher)
        except OSError as exc:
            failed = Decision(HOLD, d.balance, d.line, head.name, f"launch failed: {exc}")
            launch_log.append_text(log, pace_line(now, failed))
            return failed
        launch_log.append(log, launch_log.make("api", str(head.budget), "L4 pace", head.name, now))
    return d


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="API pace: hold or launch the next queued api-job against the target line")
    ap.add_argument("--tick", action="store_true", help="record the decision in the launch log and act on it")
    ap.add_argument("--balance", type=float, help="record a new API balance reading in dollars (rebases the line)")
    ap.add_argument("--at", help="local ISO time of --balance (default now)")
    args = ap.parse_args(argv)
    now = datetime.now().astimezone()
    try:
        if args.balance is not None:
            if args.balance < 0:
                raise ValueError("--balance must be 0 or more")
            at = budget_forecast._at(args.at, now) if args.at else now
            record_reading(readings_path(), Reading(args.balance, at))
        reading = latest_reading(readings_path(), now)
        base = jobs_dir()
        if args.tick:
            d = tick(now, launch_log.log_path(), base, reading, [str(hartlib.root.REPO_ROOT / LAUNCHER)])
        else:
            launches, _ = launch_log.read(launch_log.log_path())
            d = decide(now, reading, launches, queue_head(base), running_jobs(base, now))
    except (OSError, ValueError, launch_log.LaunchError) as exc:
        print(f"api-pace: {exc}; holding", file=sys.stderr)
        return 2
    print(render(d))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
