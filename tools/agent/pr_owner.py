#!/usr/bin/env python3
"""Who lands each PR make ready opened, and the PRs nobody lands: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
import capacity  # noqa: E402

OWNERS_ENV = "HART_PR_OWNERS_DIR"
LAND_ENV = "HART_LAND_LOGS"  # why: land.py's LOG_DIR; <N>.pid is there while a land job runs
PROJECTS_ENV = "HART_CLAUDE_PROJECTS"  # why: the tests point the transcript search at a temporary folder
OPEN_FILE = "open.json"
UNLANDED_AFTER = timedelta(hours=2)
IDLE_AFTER = timedelta(hours=1)  # why: a session whose transcript sat this long is not watching its PR
STOP_GH_TIMEOUT = 5  # why: the Stop hook stays quiet rather than hold a session's stop on a slow GitHub
STOP_BUDGET = 12.0  # why: every gh call of one Stop hook run starts within this many seconds (hook timeout 30 s)
SWEEP_GH_TIMEOUT = 8
FAILING = frozenset({"FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED", "ERROR"})
BRANCH_PREFIX = "agent/"  # why: only agent branches are shipped by make ready and landed by a session
LIST_FIELDS = "number,headRefName,statusCheckRollup,updatedAt"
LIST_LIMIT = 100
KEEP_NEW = timedelta(minutes=10)  # why: make ready records a PR after gh created it; the sweep's list can predate it
Run = Callable[..., "subprocess.CompletedProcess[str]"]


@dataclass(frozen=True)
class Owner:
    pr: int
    branch: str
    head: str
    session: str
    pid: int
    at: str
    worktree: str = ""
    reminded: str = ""  # why: when the Stop hook named this PR; it does so once per PR


@dataclass(frozen=True)
class PrState:
    state: str
    failing: bool


def owners_dir() -> Path:
    return Path(os.environ.get(OWNERS_ENV) or Path.home() / ".cache" / "hart" / "pr-owners")


def land_dir() -> Path:
    return Path(os.environ.get(LAND_ENV) or Path.home() / ".cache" / "hart" / "land")


def now() -> datetime:
    return datetime.now().astimezone().replace(microsecond=0)


def run_cmd(args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, check=False, **kw)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def read(pr: int) -> Owner | None:
    try:
        data = json.loads((owners_dir() / f"{pr}.json").read_text(encoding="utf-8"))
        return Owner(**{k: data[k] for k in Owner.__dataclass_fields__ if k in data})
    except (OSError, ValueError, TypeError):
        return None


def read_all() -> list[Owner]:
    found = [read(int(p.stem)) for p in owners_dir().glob("*.json") if p.stem.isdigit()]
    return [o for o in found if o is not None]


def save(owner: Owner) -> None:
    write_json(owners_dir() / f"{owner.pr}.json", asdict(owner))


def drop(pr: int) -> None:
    (owners_dir() / f"{pr}.json").unlink(missing_ok=True)


def env_pid(env: Mapping[str, str]) -> int:
    text = env.get("CLAUDE_PID", "")
    return int(text) if text.isdigit() else 0


def record(pr: int, branch: str, head: str, worktree: Path, env: Mapping[str, str] = os.environ) -> str:
    # why: a subagent inherits its parent's session id and CLAUDE_PID: the owner is the session its report reaches
    session, pid = env.get("CLAUDE_CODE_SESSION_ID", ""), env_pid(env)
    before = read(pr)
    # why: a second make ready on the same PR by the same session keeps the once-per-PR reminder spent
    reminded = before.reminded if before and before.session == session and before.pid == pid else ""
    try:
        save(Owner(pr, branch, head, session, pid, now().isoformat(), str(worktree), reminded))
    except OSError as err:
        return f"PR #{pr} owner not recorded ({err}); the session-start sweep lists it once it waits"
    who = f"session {session or '(none)'}, process {pid or '(none)'}"
    return f"PR #{pr} owner: {who}; land it with make land PR={pr} or hand it off before you stop"


def pid_alive(pid: int) -> bool:
    return pid > 0 and capacity.pid_alive(pid)


def land_job(pr: int, folder: Path) -> int | None:
    import land  # why: loaded only when a record is checked; the hooks that import this module stay light

    return land.job_pid(pr, folder)


def landing(pr: int, job: Callable[[int, Path], int | None] = land_job) -> bool:
    # why: land.job_pid reads <N>.pid and checks the process is land.py, so a reused pid is not a land job
    return job(pr, land_dir()) is not None


def failing(rollup: Any) -> bool:
    if not isinstance(rollup, list):
        return False
    return any(
        isinstance(c, Mapping) and (str(c.get("conclusion") or "") in FAILING or str(c.get("state") or "") in FAILING)
        for c in rollup
    )


def pr_state(pr: int, timeout: float, run: Run = run_cmd) -> PrState | None:
    try:
        done = run(["gh", "pr", "view", str(pr), "--json", "state,statusCheckRollup"], timeout=timeout)
        data = json.loads(done.stdout or "null") if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    if not isinstance(data, dict) or not data.get("state"):
        return None
    return PrState(str(data["state"]), failing(data.get("statusCheckRollup")))


def stop_lines(session: str, pid: int, run: Run = run_cmd, is_landing: Callable[[int], bool] = landing) -> list[str]:
    if not session and not pid:
        return []
    start, lines = time.monotonic(), []
    for owner in sorted(read_all(), key=lambda o: o.pr):
        mine = owner.session == session if session and owner.session else bool(pid) and owner.pid == pid
        if not mine or owner.reminded or is_landing(owner.pr):
            continue
        if time.monotonic() - start > STOP_BUDGET:
            break
        state = pr_state(owner.pr, STOP_GH_TIMEOUT, run)
        if state is None:
            continue  # why: offline or slow GitHub: say nothing, the next stop asks again
        if state.state != "OPEN":
            drop(owner.pr)
            continue
        if state.failing:
            continue  # why: a failing check is the session's to fix; make land would refuse it
        save(replace(owner, reminded=now().isoformat()))
        lines.append(f"PR #{owner.pr} ({owner.branch}) is open with its checks passed or running")
    return lines


def stop_reason(payload: Mapping[str, Any], env: Mapping[str, str] = os.environ, **kw: Any) -> str:
    # why: stop_hook_active means this stop follows a block; letting it go is what keeps the hook from looping
    if payload.get("stop_hook_active"):
        return ""
    lines = stop_lines(str(payload.get("session_id") or ""), env_pid(env), **kw)
    if not lines:
        return ""
    numbers = [line.split()[1].lstrip("#") for line in lines]
    return (
        "This session owns PRs that nobody is landing: "
        + "; ".join(lines)
        + ". Next step for each: "
        + ", ".join(f"make land PR={n}" for n in numbers)
        + " once its review is done (a lane run lands after review and verify), or hand it off (tell the owner or "
        "the coordinating session which PR to land, and why not now). "
        "This is said once per PR."
    )


def last_push(pr: Mapping[str, Any]) -> datetime | None:
    # why: commits in a 100-PR list passes GitHub's node limit; updatedAt is the push or a later comment or edit
    try:
        return datetime.fromisoformat(str(pr.get("updatedAt")).replace("Z", "+00:00"))
    except ValueError:
        return None


def transcript_touched(session: str) -> datetime | None:
    # why: a subagent writes only <session>/subagents/*.jsonl, so its parent's own transcript can sit still for hours
    if not session or "/" in session:
        return None
    base = Path(os.environ.get(PROJECTS_ENV) or Path.home() / ".claude" / "projects")
    times = []
    for path in [*base.glob(f"*/{session}.jsonl"), *base.glob(f"*/{session}/subagents/*.jsonl")]:
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            continue
    return datetime.fromtimestamp(max(times)).astimezone() if times else None


def owner_gone(owner: Owner | None, at: datetime, alive: Callable[[int], bool] = pid_alive) -> str:
    if owner is None:
        return "no owner recorded"
    # why: a record with a session but no CLAUDE_PID is judged by its transcript alone
    if (owner.pid or not owner.session) and not alive(owner.pid):
        return f"owner process {owner.pid or '(none)'} gone"
    last = transcript_touched(owner.session)
    if last is None and not owner.pid:
        return "owner session not found"
    if last is not None and at - last > IDLE_AFTER:
        return f"owner session idle since {last:%H:%M}"
    return ""


def unlanded(
    prs: Iterable[Mapping[str, Any]],
    at: datetime,
    is_landing: Callable[[int], bool] = landing,
    gone: Callable[[Owner | None, datetime], str] = owner_gone,
) -> list[tuple[int, str]]:
    found = []
    for pr in prs:
        number, branch = pr.get("number"), str(pr.get("headRefName") or "")
        pushed = last_push(pr)
        if not isinstance(number, int) or not branch.startswith(BRANCH_PREFIX) or pushed is None:
            continue
        if at - pushed < UNLANDED_AFTER or failing(pr.get("statusCheckRollup")) or is_landing(number):
            continue
        why = gone(read(number), at)
        if why:
            hours = (at - pushed).total_seconds() / 3600
            found.append((number, f"#{number} {branch}: last push {hours:.0f} h ago, {why}: make land PR={number}"))
    return found


def list_open(timeout: float, run: Run = run_cmd) -> list[dict[str, Any]]:
    args = ["gh", "pr", "list", "--state", "open", "--limit", str(LIST_LIMIT), "--json", LIST_FIELDS]
    done = run(args, timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or f"exit {done.returncode}")
    prs = json.loads(done.stdout or "null")
    if not isinstance(prs, list):
        raise RuntimeError("gh pr list gave no list")
    return prs


def recent(owner: Owner, at: datetime) -> bool:
    try:
        return at - datetime.fromisoformat(owner.at) < KEEP_NEW
    except ValueError:
        return False


def open_numbers() -> tuple[datetime, frozenset[int]] | None:
    try:
        data = json.loads((owners_dir() / OPEN_FILE).read_text(encoding="utf-8"))
        return datetime.fromisoformat(str(data["at"])), frozenset(int(n) for n in data["open"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def landed(pr: int, since: datetime) -> bool:
    try:
        data = json.loads((land_dir() / f"{pr}.result").read_text(encoding="utf-8"))
        return int(data["code"]) == 0 and float(data["at"]) >= since.timestamp()
    except (OSError, ValueError, KeyError, TypeError):
        return False


def still_unlanded(pr: int, raised: datetime) -> bool:
    # why: owner_notify's show-time recheck reads two small files, never GitHub; an unreadable list keeps the alarm
    if landed(pr, raised):
        return False
    seen = open_numbers()
    return seen is None or seen[0] < raised or pr in seen[1]


def sweep(at: datetime, timeout: float, run: Run = run_cmd, alarm: bool = True) -> list[str]:
    try:
        prs = list_open(timeout, run)
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as err:
        return [f"Unlanded PRs not read ({err}); make orient lists open PRs"]
    numbers = {pr["number"] for pr in prs if isinstance(pr.get("number"), int)}
    try:
        # why: a full page may leave open PRs out, and a record younger than the list may be a PR it predates
        if len(prs) < LIST_LIMIT:
            write_json(owners_dir() / OPEN_FILE, {"at": at.isoformat(), "open": sorted(numbers)})
            for owner in read_all():
                if owner.pr not in numbers and not recent(owner, at):
                    drop(owner.pr)
    except OSError as err:
        return [f"Unlanded PRs not checked ({err})"]
    found = unlanded(prs, at)
    if not found:
        return []
    lines = ["Unlanded PRs (open, checks not failing, no live owner; land each or hand it off):"]
    lines += [f"  {line}" for _, line in found]
    return lines + (raise_alarms(found, at) if alarm else [])


def raise_alarms(found: list[tuple[int, str]], at: datetime) -> list[str]:
    import owner_notify  # why: owner_notify imports this module for the recheck

    notices = [
        owner_notify.Notice(
            "pr-unlanded",
            f"pr-unlanded:{n}",
            f"PR #{n} is open and passing with no session landing it: make land PR={n}",
        )
        for n, _ in found
    ]
    try:
        owner_notify.raise_new(notices, owner_notify.recent_events(at), dry_run=False)
    except OSError as err:
        return [f"  owner alarms not raised ({err})"]
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PR owner records and the unlanded-PR sweep")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sw = sub.add_parser("sweep", help="list the unlanded PRs and raise an owner alarm for each")
    sw.add_argument("--gh-timeout", type=float, default=SWEEP_GH_TIMEOUT)
    sw.add_argument("--dry-run", action="store_true", help="list them, raise no alarm")
    a = ap.parse_args(argv)
    lines = sweep(now(), a.gh_timeout, alarm=not a.dry_run)
    print("\n".join(lines), end="\n" if lines else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
