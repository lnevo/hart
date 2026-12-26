"""What the unlanded-PR list, its alarm and the land-log readers share: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

OWNERS_ENV = "HART_PR_OWNERS_DIR"
LAND_ENV = "HART_LAND_LOGS"  # why: ship_merge.land_dir(): <N>.log and <N>.result of make land
OPEN_FILE = "open.json"
LOG_FRESH = (
    7200  # why: make land-wait gives up after 1 h on the checks and 1 h on the merge, and writes the log as it goes
)
# why: CANCELLED and STALE never pass on their own, and land_wait.py would wait on them until it stalls
FAILING = frozenset({"FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED", "ERROR", "CANCELLED", "STALE"})
Run = Callable[..., "subprocess.CompletedProcess[str]"]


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


def landing(pr: int) -> bool:
    # why: make land writes <N>.log at its start and <N>.result at its end
    # why: a log nobody wrote to for LOG_FRESH seconds is a killed or abandoned job, not a landing PR
    log = land_dir() / f"{pr}.log"
    try:
        return not log.with_suffix(".result").exists() and time.time() - log.stat().st_mtime < LOG_FRESH
    except FileNotFoundError:
        return False


def failing(rollup: Any) -> bool:
    if not isinstance(rollup, list):
        return False
    return any(
        isinstance(c, Mapping) and (str(c.get("conclusion") or "") in FAILING or str(c.get("state") or "") in FAILING)
        for c in rollup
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
        return int(data["code"]) in (0, 6) and float(data["at"]) >= since.timestamp()
    except (OSError, ValueError, KeyError, TypeError):
        return False


def still_unlanded(pr: int, raised: datetime) -> bool:
    # why: owner_notify's show-time recheck reads two small files, never GitHub; an unreadable list keeps the alarm
    if landed(pr, raised):
        return False
    seen = open_numbers()
    return seen is None or seen[0] < raised or pr in seen[1]
