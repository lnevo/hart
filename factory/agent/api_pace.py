#!/usr/bin/env hart-python
# why: lane L4 of archive/history/wiki/projects/budget-controls.md; the API pool only, the plan pool is never read or held here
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
from typing import NamedTuple
from collections.abc import Callable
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

ROOT = hartlib.root.REPO_ROOT
HOLD, LAUNCH, IDLE, REFUSE = "hold", "launch", "idle", "refuse"
OLD = timedelta(days=7)  # why: only spend outside the launcher drifts from the calculated balance; weekly is enough
SET_BALANCE = "make api-pace BALANCE=<dollars>"
LAUNCH_SLACK = 2.0  # why: seconds a result.json may be dated before the moment its queue file was moved
STARTING = timedelta(minutes=15)  # why: a queue item moved to launched/ this recently may not have its result.json yet
RUNNING_MAX = timedelta(hours=12)  # why: a result.json still "running" after this is a crashed job, not a live one
# why: seconds a started job must stay alive before it counts as launched; claude-api-job refuses or fails fast
STARTUP_WAIT = 3.0
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")  # why: the launcher's own --name rule
LAUNCHER_KEYS = ("agent", "model", "max_turns", "project", "lane", "what", "brief")
QUEUE_KEYS = {"name", "budget", "prompt_file", "after", "hold", "runner", *LAUNCHER_KEYS}
RUNNERS = (
    "cloud",
    "windows",
    "mac",
    "api",
)  # why: cloud > windows > mac > api, written on the job by whoever posts it; the queue takes only api
MAX_RUNNING = 2  # why: replaces one at a time; the caps of the jobs running now count against the day (committed)
LAUNCHER = "tools/api-jobs/claude-api-job"
CAPACITY = ROOT / "factory/agent/capacity.py"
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
    runner: str | None = "api"  # why: read by the queue, never passed to the launcher; None is no runner line


@dataclass(frozen=True)
class Skip:
    # why: a queued job passed over this tick; why is set for any skip that is not a wait or a hold by hand
    name: str
    waits_for: tuple[int, ...] = ()
    why: str = ""

    def text(self) -> str:
        if self.why:
            return f"{self.name}: {self.why}"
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


Picked = tuple[Job | None, tuple[Skip, ...]]


@dataclass(frozen=True)
class QueueState:
    # why: decide calls pick (first eligible job, error text or None; skips) and the gate only when the rest would launch
    running: list[str]
    gate: Gate
    pick: Callable[[], Picked]
    committed: float = 0.0  # why: the budgets of the jobs in running, which no End row has counted yet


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
    # why: no reading or one dated ahead leaves the balance unknown; every caller holds. An old one does not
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
    # why: the launcher's --total-cap default; a queued job runs with it, so decide() and admit() test the same cap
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


def decide(now: datetime, reading: Reading | str, launches: Rows, q: QueueState) -> Decision:
    if why := unusable(now, reading):
        return Decision(HOLD, None, None, "-", f"fix this first, it holds every job: {why}")
    assert isinstance(reading, Reading)  # why: unusable() returned the text for a str reading
    # why: line is today's budget; over_cap() below holds a job that would pass it
    d = budget_forecast.daily(launches, now, reading)
    balance, line = d.left, d.budget
    if now >= _time("USE_ALL_BY", now):
        return Decision(HOLD, balance, line, "-", "past the use-all deadline")
    if len(q.running) >= MAX_RUNNING:
        return Decision(
            HOLD, balance, line, "-", f"at most {MAX_RUNNING} jobs at once; running: {', '.join(q.running)}"
        )
    # why: the queue is read (gh pr view per after PR) only once the cheap holds above have passed
    head, skipped = q.pick()
    shown = [s.text() for s in skipped[:SHOWN_SKIPS]] + [f"+{len(skipped) - SHOWN_SKIPS} more"] * (
        len(skipped) > SHOWN_SKIPS
    )
    passed = "".join(f"; {t}" for t in shown)
    if head is None:
        # why: a job waiting for a PR will start once it merges, so the pace holds; jobs held by hand, unreadable or of another runner leave it idle
        waiting = any(s.waits_for for s in skipped)
        return Decision(HOLD if waiting else IDLE, balance, line, "-", f"nothing ready{passed}")
    if why := over_cap(now, d, Caps(head.budget, default_total_cap()), q.committed):
        return Decision(HOLD, balance, line, head.name, why)
    go, why = q.gate()
    if not go:
        return Decision(HOLD, balance, line, head.name, f"held by capacity: {why}")
    today = d.spent + q.committed + head.budget
    return Decision(LAUNCH, balance, line, head.name, f"today ${today:.2f} with this cap, of ${line:.2f}{passed}")


def admit(now: datetime, reading: Reading | str, launches: Rows, caps: Caps, committed: float = 0.0) -> Decision:
    # why: the launcher's own check for any launch, queued or by hand; balance is what is left, line is today's budget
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


def render(d: Decision) -> str:
    where = "" if d.balance is None else f": ${d.balance:.2f} left, today's budget ${d.line:.2f}"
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
    running = _running(jobs_dir(), now, name)  # why: not the job asking, so a queued job does not count against itself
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


def parse_job(source: Path) -> Job:
    return job_from(json.loads(source.read_text(encoding="utf-8")), source.name, source)


def _check_flags(label: str, hold: object, runner: object) -> None:
    if not isinstance(hold, bool):
        raise ValueError(f"{label}: hold must be true or false")
    if runner is not None and not isinstance(runner, str):
        raise ValueError(f"{label}: runner must be one of {', '.join(RUNNERS)}")


def job_from(data: object, label: str, source: Path) -> Job:
    # why: a queue file is a JSON object of launcher options plus after and hold; anything else raises ValueError
    if not isinstance(data, dict) or set(data) - QUEUE_KEYS:
        raise ValueError(f"{label}: keys must be among {', '.join(sorted(QUEUE_KEYS))}")
    name, budget, prompt = data.get("name"), data.get("budget"), data.get("prompt_file")
    after, hold, runner = data.get("after", []), data.get("hold", False), data.get("runner")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise ValueError(f"{label}: name must be [a-z0-9-]")
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or not 0 < budget <= 50:
        raise ValueError(f"{label}: budget must be dollars above 0 and at most 50")
    if not isinstance(prompt, str) or not Path(prompt).is_absolute() or not Path(prompt).is_file():
        raise ValueError(f"{label}: prompt_file must be an absolute path to a file")
    if not isinstance(after, list) or not all(type(n) is int and n > 0 for n in after):
        raise ValueError(f"{label}: after must be a list of PR numbers")
    _check_flags(label, hold, runner)
    args = ["--name", name, "--budget", f"{budget:.2f}", "--prompt-file", prompt]
    for key in LAUNCHER_KEYS:
        value = data.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int)) or str(value).startswith("-"):
            raise ValueError(f"{label}: {key} must be a plain value")
        args += [f"--{key.replace('_', '-')}", str(value)]
    return Job(name, float(budget), tuple(args), source, tuple(after), hold, runner)


def _order(item: Path) -> tuple[int, int, str]:
    # why: a numeric prefix sorts as a number (100-x after 11-y), and numbered files before the rest, as name order had them
    m = re.match(r"\d+", item.name)
    return (0, int(m.group()), item.name) if m else (1, 0, item.name)


def next_job(base: Path, merged: MergedCheck) -> Picked:
    # why: the first file in order that is ready; a file that is held, waits for a PR, is unreadable or is not an api job is
    # why: skipped and named, and the next one is tried
    skipped: list[Skip] = []
    for item in sorted((base / "queue").glob("*.json"), key=_order):
        try:
            job = parse_job(item)
        except (OSError, ValueError) as exc:
            skipped.append(Skip(item.stem, why=f"unreadable ({' '.join(str(exc).split())})"))
            continue
        if job.runner != "api":
            seen = f"runner is {job.runner}" if job.runner else "no runner line"
            skipped.append(Skip(job.name, why=f"{seen}, the queue takes only api"))
        elif job.hold:
            skipped.append(Skip(job.name))
        elif waiting := tuple(n for n in job.after if not merged(n)):
            skipped.append(Skip(job.name, waiting))
        else:
            return job, tuple(skipped)
    return None, tuple(skipped)


def _budget(data: object) -> float:
    value = data.get("budget") if isinstance(data, dict) else None
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else UNKNOWN_CAP


def _running(base: Path, now: datetime, skip: str | None = None) -> dict[str, float]:
    # why: job id -> the budget it was given (two running jobs of one name are two). A launched/ file is a job the tick
    # why: just started; it is the same job as a running result.json of its name that began at or after it was moved,
    # why: each result.json pairing with one file. A file with no such result.json yet counts; an older job of the
    # why: same name does not stand in for it. A job that already ended pairs the same way and is then not counted (its
    # why: spend is an End row), so it neither doubles its cap nor holds a MAX_RUNNING slot. skip is the job asking, so
    # why: a queued job does not refuse itself.
    found: dict[str, float] = {}
    began: dict[str, list[tuple[float, str]]] = {}  # why: name -> (started, job id) of the running jobs
    ended: dict[str, list[tuple[float, str]]] = {}  # why: the same for results that are not running, or stale
    for result in sorted(base.glob("*/result.json")):
        try:
            data = json.loads(result.read_text(encoding="utf-8"))
            started = datetime.fromisoformat(data["started"]).astimezone(now.tzinfo)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        name, row = str(data.get("name") or ""), (started.timestamp(), result.parent.name)
        if data.get("status") == "running" and now - started < RUNNING_MAX:
            found[result.parent.name] = _budget(data)
            began.setdefault(name, []).append(row)
        else:
            ended.setdefault(name, []).append(row)
    launched = [
        (item.stat().st_mtime, item)
        for item in (base / "queue" / "launched").glob("*.json")
        if now.timestamp() - item.stat().st_mtime < STARTING.total_seconds()
    ]
    for moved, item in sorted(launched):
        queued = _queued_name(item)
        if skip is not None and skip in (item.stem, queued):
            continue
        # why: the earliest result of the name that began at or after the move, running or finished, so an older file
        # why: whose job ended does not take the running result of a later file
        picks = []
        for rows in (began, ended):
            key = queued if queued in rows else item.stem
            picks += [(r, rows[key]) for r in rows.get(key, []) if r[0] >= moved - LAUNCH_SLACK]
        if picks:
            match, rows = min(picks, key=lambda pick: pick[0])
            rows.remove(match)
            continue
        try:
            data = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        found[item.stem] = _budget(data)
    return found


def running_jobs(base: Path, now: datetime, skip: str | None = None) -> list[str]:
    return list(_running(base, now, skip))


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
    running = _running(base, now)
    return QueueState(
        list(running), deps.gate, functools.cache(lambda: next_job(base, deps.merged)), sum(running.values())
    )


def tick(now: datetime, log: Path, base: Path, reading: Reading | str, deps: Deps) -> Decision:
    reading, launches = books(now, reading, log, base)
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


def set_hold(base: Path, name: str, hold: bool) -> str:
    # why: make api-pace HOLD=<name> / RELEASE=<name>; the file whose "name" (or file stem) is name, written back whole
    found = []
    for item in sorted((base / "queue").glob("*.json"), key=_order):
        try:
            data = json.loads(item.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = None
        if item.stem == name or (isinstance(data, dict) and data.get("name") == name):
            found.append((item, data))
    if len(found) != 1:
        raise ValueError(f"{name}: {'no queued job' if not found else 'more than one queued job'} by that name")
    item, data = found[0]
    if not isinstance(data, dict):
        raise ValueError(f"{item.name}: unreadable, fix the file by hand")
    if hold:
        data["hold"] = True
    else:
        data.pop("hold", None)
    part = item.with_suffix(".part")
    part.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    part.replace(item)
    return f"{item.name}: {'held' if hold else 'released'}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="API pace: hold or launch the next queued api-job against today's budget")
    ap.add_argument("--tick", action="store_true", help="record the decision in the launch log and act on it")
    ap.add_argument("--balance", type=float, help="set the API balance reading in dollars (rebases today's budget)")
    ap.add_argument("--at", help="local ISO time of --balance (default now)")
    ap.add_argument("--hold", metavar="NAME", help="hold the queued job NAME (sets hold in its file); goes alone")
    ap.add_argument("--release", metavar="NAME", help="release the queued job NAME (clears hold); goes alone")
    args = ap.parse_args(argv)
    if (args.hold or args.release) and (
        args.tick or args.balance is not None or args.at or (args.hold and args.release)
    ):
        ap.error("--hold and --release go alone")
    now = datetime.now().astimezone()
    log = launch_log.log_path()
    deps = Deps()
    try:
        if args.hold or args.release:
            print(set_hold(jobs_dir(), args.hold or args.release, bool(args.hold)))
            return 0
        if args.at and args.balance is None:
            raise ValueError("--at goes with --balance")
        if args.balance is not None:
            if not math.isfinite(args.balance) or args.balance < 0:
                raise ValueError("--balance must be 0 or more")
            at = budget_forecast._at(args.at, now) if args.at else now
            budget_forecast.save_balance(budget_forecast.balance_path(), Reading(args.balance, at))
        reading, base = reading_now(now), jobs_dir()
        if args.tick:
            remind(now, reading)
            d = tick(now, log, base, reading, deps)
        else:
            d = decide(now, *books(now, reading, log, base), queue_state(base, now, deps))
    except (OSError, ValueError, launch_log.LaunchError) as exc:
        print(f"api-pace: {exc}; holding", file=sys.stderr)
        return 2
    print(render(d) + old_note(now, reading))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
