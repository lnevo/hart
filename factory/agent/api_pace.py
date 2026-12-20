#!/usr/bin/env hart-python
# why: lane L4 of wiki/projects/budget-controls.md; the API pool only, the plan pool is never read or held here
# why: the one API-job queue; lane QM of wiki/projects/test-cleanup.md merged job_queue.py (after, hold, capacity) into it
from __future__ import annotations

import argparse
import functools
import json
import math
import os
import re
import subprocess
import sys
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import budget_forecast  # noqa: E402
import launch_log  # noqa: E402

from budget_forecast import Reading  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HOLD, LAUNCH, IDLE, REFUSE = "hold", "launch", "idle", "refuse"
STALE = timedelta(hours=24)  # why: a balance reading older than this no longer rebases the line; hold until a new one
STARTING = timedelta(minutes=15)  # why: a queue item moved to launched/ this recently may not have its result.json yet
RUNNING_MAX = timedelta(hours=12)  # why: a result.json still "running" after this is a crashed job, not a live one
# why: seconds a started job must stay alive before it counts as launched; claude-api-job refuses or fails fast
STARTUP_WAIT = 3.0
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")  # why: the launcher's own --name rule
LAUNCHER_KEYS = ("agent", "model", "max_turns", "project", "lane", "what", "brief")
QUEUE_KEYS = {"name", "budget", "prompt_file", "after", "hold", *LAUNCHER_KEYS}
LAUNCHER = "tools/api-jobs/claude-api-job"
CAPACITY = ROOT / "factory/agent/capacity.py"
OLD_QUEUE = Path.home() / ".cache/hart/job-queue.toml"  # why: job_queue.py's file; --import-queue reads it once
OLD_KEYS = {"name", "agent", "brief", "cap", "after", "hold"}
OLD_CAP = 2.5  # why: job_queue.py's default cap for a row with none
SHOWN_SKIPS = 3  # why: a pace line's reason field is cut at launch_log.MAX_FIELD; more skips show as "+N more"
Rows = list[launch_log.Launch | launch_log.End]
Gate = Callable[[], tuple[bool, str]]
MergedCheck = Callable[[int], bool]


class QueueError(ValueError):
    pass


@dataclass(frozen=True)
class Job:
    name: str
    budget: float
    args: tuple[str, ...]
    source: Path
    after: tuple[int, ...] = ()  # why: PRs that must be merged first; read by the queue, never passed to the launcher
    hold: bool = False


@dataclass(frozen=True)
class Skip:
    # why: a queued job passed over this tick; no PRs means it is held by hand
    name: str
    waits_for: tuple[int, ...] = ()

    def text(self) -> str:
        if not self.waits_for:
            return f"{self.name}: held"
        return f"{self.name}: waits for PR {', '.join(f'#{n}' for n in self.waits_for)}"


def pr_merged(number: int) -> bool:
    # why: any gh failure (network, auth, timeout) reads as not merged, so the job waits
    try:
        r = subprocess.run(
            ["gh", "pr", "view", str(number), "--json", "state", "--jq", ".state"],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode == 0 and r.stdout.strip() == "MERGED"


def capacity_gate() -> tuple[bool, str]:
    # why: make capacity CAN=edit; a check that cannot run is a no
    try:
        r = subprocess.run(
            [sys.executable, str(CAPACITY), "--can", "edit"], capture_output=True, text=True, check=False, timeout=120
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"capacity check failed: {exc}"
    lines = (r.stdout + r.stderr).strip().splitlines()
    return r.returncode == 0, lines[-1] if lines else f"capacity.py exited {r.returncode}"


@dataclass(frozen=True)
class Deps:
    # why: tests pass stand-ins, so no test runs gh, capacity.py or the real launcher
    gate: Gate = capacity_gate
    merged: MergedCheck = pr_merged
    launcher: tuple[str, ...] = (str(ROOT / LAUNCHER),)


Picked = tuple[Job | str | None, tuple[Skip, ...]]


@dataclass(frozen=True)
class QueueState:
    # why: decide calls pick (first eligible job, error text or None; skips) and the gate only when the rest would launch
    running: list[str]
    gate: Gate
    pick: Callable[[], Picked]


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


def decide(now: datetime, reading: Reading | str, launches: Rows, q: QueueState) -> Decision:
    if why := unusable(now, reading, launches):
        return Decision(HOLD, None, None, "-", why)
    assert isinstance(reading, Reading)  # why: unusable() returned the text for a str reading
    balance, line = budget_forecast.daily(launches, now, reading).left, round(target(now, reading), 2)
    if now >= _time("USE_ALL_BY", now):
        return Decision(HOLD, balance, line, "-", "past the use-all deadline")
    if q.running:
        return Decision(HOLD, balance, line, "-", f"one job at a time; running: {', '.join(q.running)}")
    if balance < line:
        return Decision(HOLD, balance, line, "-", f"under the target line by ${line - balance:.2f}")
    # why: the queue is read (gh pr view per after PR) only once the cheap holds above have passed
    head, skipped = q.pick()
    shown = [s.text() for s in skipped[:SHOWN_SKIPS]] + [f"+{len(skipped) - SHOWN_SKIPS} more"] * (
        len(skipped) > SHOWN_SKIPS
    )
    passed = "".join(f"; {t}" for t in shown)
    if head is None:
        # why: a job waiting for a PR will start once it merges, so the pace holds; jobs held by hand leave it idle
        waiting = any(s.waits_for for s in skipped)
        return Decision(HOLD if waiting else IDLE, balance, line, "-", f"over the target line; nothing ready{passed}")
    if isinstance(head, str):
        return Decision(HOLD, balance, line, "-", f"queue item unreadable: {head}")
    if why := over_cap(now, reading, launches, head.budget, default_total_cap()):
        return Decision(HOLD, balance, line, head.name, why)
    go, why = q.gate()
    if not go:
        return Decision(HOLD, balance, line, head.name, f"held by capacity: {why}")
    return Decision(LAUNCH, balance, line, head.name, f"over the target line by ${balance - line:.2f}{passed}")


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
    return job_from(json.loads(source.read_text(encoding="utf-8")), source.name, source)


def job_from(data: object, label: str, source: Path) -> Job:
    # why: a queue file is a JSON object of launcher options plus after and hold; anything else raises ValueError
    if not isinstance(data, dict) or set(data) - QUEUE_KEYS:
        raise ValueError(f"{label}: keys must be among {', '.join(sorted(QUEUE_KEYS))}")
    name, budget, prompt = data.get("name"), data.get("budget"), data.get("prompt_file")
    after, hold = data.get("after", []), data.get("hold", False)
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError(f"{label}: name must be [a-z0-9-]")
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or not 0 < budget <= 50:
        raise ValueError(f"{label}: budget must be dollars above 0 and at most 50")
    if not isinstance(prompt, str) or not Path(prompt).is_absolute() or not Path(prompt).is_file():
        raise ValueError(f"{label}: prompt_file must be an absolute path to a file")
    if not isinstance(after, list) or not all(type(n) is int and n > 0 for n in after):
        raise ValueError(f"{label}: after must be a list of PR numbers")
    if not isinstance(hold, bool):
        raise ValueError(f"{label}: hold must be true or false")
    args = ["--name", name, "--budget", f"{budget:.2f}", "--prompt-file", prompt]
    for key in LAUNCHER_KEYS:
        value = data.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int)) or str(value).startswith("-"):
            raise ValueError(f"{label}: {key} must be a plain value")
        args += [f"--{key.replace('_', '-')}", str(value)]
    return Job(name, float(budget), tuple(args), source, tuple(after), hold)


def _order(item: Path) -> tuple[int, int, str]:
    # why: a numeric prefix sorts as a number (100-x after 11-y), and numbered files before the rest, as name order had them
    m = re.match(r"\d+", item.name)
    return (0, int(m.group()), item.name) if m else (1, 0, item.name)


def next_job(base: Path, merged: MergedCheck) -> tuple[Job | str | None, tuple[Skip, ...]]:
    # why: the first file in order that is not held and has every prerequisite PR merged; an unreadable file on the way holds
    skipped: list[Skip] = []
    for item in sorted((base / "queue").glob("*.json"), key=_order):
        try:
            job = parse_job(item)
        except (OSError, ValueError) as exc:
            return str(exc), tuple(skipped)
        if job.hold:
            skipped.append(Skip(job.name))
        elif waiting := tuple(n for n in job.after if not merged(n)):
            skipped.append(Skip(job.name, waiting))
        else:
            return job, tuple(skipped)
    return None, tuple(skipped)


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


def start(job: Job, base: Path, launcher: list[str]) -> Path:
    # why: the queue file moves to launched/ before the start, so no later tick starts it again
    done = base / "queue" / "launched"
    done.mkdir(parents=True, exist_ok=True)
    moved = done / job.source.name
    job.source.replace(moved)
    moved.touch()
    try:
        # why: a launcher that exits non-zero within STARTUP_WAIT (no key, make wt, its own refusal) is a failed start
        start_detached([*launcher, *job.args])
    except (OSError, QueueError):
        # why: a failed start puts the item back, so it is tried again and not lost
        moved.replace(job.source)
        raise
    return moved


def queue_state(base: Path, now: datetime, deps: Deps) -> QueueState:
    # why: cached, so tick starts the same job decide picked without a second round of gh calls
    return QueueState(running_jobs(base, now), deps.gate, functools.cache(lambda: next_job(base, deps.merged)))


def tick(now: datetime, log: Path, base: Path, reading: Reading | str, deps: Deps) -> Decision:
    launches, _ = launch_log.read(log)
    q = queue_state(base, now, deps)
    d = decide(now, reading, launches, q)
    launch_log.append_text(log, pace_line(now, d))
    head = q.pick()[0] if d.action == LAUNCH else None
    if isinstance(head, Job):
        try:
            start(head, base, list(deps.launcher))
        except (OSError, QueueError) as exc:
            failed = Decision(HOLD, d.balance, d.line, head.name, f"launch failed: {exc}")
            launch_log.append_text(log, pace_line(now, failed))
            return failed
        launch_log.append(log, launch_log.make("api", str(head.budget), "L4 pace", head.name, now))
    return d


def _old_launched(log: Path) -> set[str]:
    names = set()
    for line in log.read_text().splitlines() if log.exists() else []:
        try:
            names.add(json.loads(line)["name"])
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
    return names


def main_checkout() -> Path:
    # why: a queue file outlives the worktree it was imported from, so a relative brief resolves in the main checkout
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=ROOT, capture_output=True, text=True, check=True, timeout=30,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError(f"cannot find the main checkout: {exc}") from exc
    return Path(r.stdout.strip()).parent


def _old_row(row: object, label: str, main: Path) -> dict[str, object]:
    # why: a job-queue.toml row as a queue file: cap is the budget, brief the prompt file (relative to the main checkout)
    if not isinstance(row, dict) or set(row) - OLD_KEYS or not isinstance(row.get("brief"), str):
        raise ValueError(f"{label}: keys must be among {', '.join(sorted(OLD_KEYS))}, with brief a path")
    prompt = main / Path(row["brief"]).expanduser()
    data = {"name": row.get("name"), "budget": row.get("cap", OLD_CAP), "prompt_file": str(prompt)}
    return data | {k: row[k] for k in ("agent", "after", "hold") if k in row}


def import_queue(old: Path, base: Path) -> list[str]:
    # why: one-time move of job_queue.py's toml rows to queue files; every row is checked before any file is written
    if not old.exists():
        return [f"{old}: nothing to import"]
    rows = tomllib.loads(old.read_text()).get("job", [])
    if not isinstance(rows, list):
        raise ValueError(f"{old}: job must be a list of [[job]] rows")
    queue = base / "queue"
    done = _old_launched(old.with_suffix(".log"))
    done |= {q for f in [*queue.glob("*.json"), *queue.glob("launched/*.json")] if (q := _queued_name(f))}
    out, new, errors, main = [], [], [], main_checkout()
    for i, row in enumerate(rows, 1):
        label = f"{old.name} row {i}"
        try:
            data = _old_row(row, label, main)
            job_from(data, label, old)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        if data["name"] in done:
            out.append(f"skipped {data['name']}: already queued or launched")
            continue
        done.add(str(data["name"]))
        new.append(data)
    if errors:
        raise ValueError("; ".join(errors) + "; nothing written")
    numbers = [int(m.group()) for f in queue.glob("*.json") if (m := re.match(r"\d+", f.name))]
    queue.mkdir(parents=True, exist_ok=True)
    for n, data in enumerate(new, max(numbers, default=0) + 1):
        path = queue / f"{n:02d}-{data['name']}.json"
        part = path.with_suffix(".part")
        part.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        part.replace(path)
        out.append(f"wrote {path}")
    old.replace(old.with_name(old.name + ".migrated"))
    return [*out, f"renamed {old.name} to {old.name}.migrated"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="API pace: hold or launch the next queued api-job against the target line")
    ap.add_argument("--tick", action="store_true", help="record the decision in the launch log and act on it")
    ap.add_argument("--usage", action="store_true", help="print one line: today's API spend, budget and what is left")
    ap.add_argument("--balance", type=float, help="set the API balance reading in dollars (rebases the line)")
    ap.add_argument("--at", help="local ISO time of --balance (default now)")
    ap.add_argument(
        "--import-queue", nargs="?", const=OLD_QUEUE, type=Path, metavar="TOML",
        help=f"move the rows of job_queue.py's file (default {OLD_QUEUE}) into the queue folder, once",
    )  # fmt: skip
    args = ap.parse_args(argv)
    if args.import_queue and (args.tick or args.usage or args.balance is not None or args.at):
        ap.error("--import-queue goes alone")
    now = datetime.now().astimezone()
    log = launch_log.log_path()
    deps = Deps()
    try:
        if args.import_queue:
            print("\n".join(import_queue(args.import_queue, jobs_dir())))
            return 0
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
            d = tick(now, log, base, reading, deps)
        else:
            d = decide(now, reading, launch_log.read(log)[0], queue_state(base, now, deps))
    except (OSError, ValueError, launch_log.LaunchError) as exc:
        print(f"api-pace: {exc}; holding", file=sys.stderr)
        return 2
    print(render(d))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
