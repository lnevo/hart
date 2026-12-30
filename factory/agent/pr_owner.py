"""What the unlanded-PR list reads of make land and gh: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

LAND_ENV = "HART_LAND_LOGS"  # why: ship_merge.land_dir(): <N>.log and <N>.result of make land
LOG_FRESH = (
    7200  # why: make land-wait gives up after 1 h on the checks and 1 h on the merge, and writes the log as it goes
)
# why: CANCELLED and STALE never pass on their own, and land_wait.py would wait on them until it stalls
FAILING = frozenset({"FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED", "ERROR", "CANCELLED", "STALE"})
Run = Callable[..., "subprocess.CompletedProcess[str]"]


def land_dir() -> Path:
    return Path(os.environ.get(LAND_ENV) or Path.home() / ".cache" / "hart" / "land")


def run_cmd(args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, check=False, **kw)


def landing(pr: int) -> bool:
    # why: make land writes <N>.log at its start and <N>.result at its end
    # why: a log nobody wrote to for LOG_FRESH seconds is a killed or abandoned job, not a landing PR
    log = land_dir() / f"{pr}.log"
    try:
        return not log.with_suffix(".result").exists() and time.time() - log.stat().st_mtime < LOG_FRESH
    except FileNotFoundError:
        return False
