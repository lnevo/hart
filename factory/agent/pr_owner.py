"""Who lands each PR make ready opened, read by the Stop hook: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import land_job  # noqa: E402

OWNERS_ENV = "HART_PR_OWNERS_DIR"
LAND_ENV = "HART_LAND_LOGS"  # why: ship_merge.land_dir(): <N>.log and <N>.result of make highball, <N>.pid of land.py
OPEN_FILE = "open.json"
LOG_FRESH = (
    7200  # why: make highball-wait gives up after 1 h on the checks and 1 h on the merge, and writes the log as it goes
)
STOP_GH_TIMEOUT = 5  # why: the Stop hook stays quiet rather than hold a session's stop on a slow GitHub
STOP_BUDGET = 12.0  # why: every gh call of one Stop hook run starts within this many seconds (hook timeout 30 s)
PS_TIMEOUT = 3
# why: CANCELLED and STALE never pass on their own, and land_wait.py would wait on them until it stalls
FAILING = frozenset({"FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED", "ERROR", "CANCELLED", "STALE"})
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
    return f"PR #{pr} owner: {who}; land it with make highball PR={pr} (then make highball-wait PR={pr}) or hand it off before you stop"


def land_running(pr: int, folder: Path) -> int | None:
    return land_job.job_pid(pr, folder, PS_TIMEOUT)


def landing(pr: int, job: Callable[[int, Path], int | None] = land_running) -> bool:
    # why: make highball writes <N>.log at its start, <N>.result at its end and no pid file
    # why: the old land.py pid file still counts; job_pid checks the process is land.py, so a reused pid does not
    # why: a log nobody wrote to for LOG_FRESH seconds is a killed or abandoned job, not a landing PR
    folder = land_dir()
    log = folder / f"{pr}.log"
    if log.exists() and not (folder / f"{pr}.result").exists() and time.time() - log.stat().st_mtime < LOG_FRESH:
        return True
    return job(pr, folder) is not None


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
            continue  # why: a failing check is the session's to fix; make highball would refuse it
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
        + ", ".join(f"make highball PR={n}" for n in numbers)
        + " once its review is done (a lane run lands after review and verify), or hand it off (tell the owner or "
        "the coordinating session which PR to land, and why not now). "
        "This is said once per PR."
    )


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
