"""The running make land job of a PR, read by land.py and the Stop hook's pr_owner.py: wiki/AGENTS_GIT.md."""

from __future__ import annotations

import subprocess
from pathlib import Path

PS_TIMEOUT = 60
JOB_SCRIPT = "land.py"  # why: the job runs land.py --watch; a reused pid running anything else is not the job


def job_pid(number: int, log_dir: Path, timeout: float = PS_TIMEOUT) -> int | None:
    try:
        pid = int((log_dir / f"{number}.pid").read_text(encoding="utf-8"))
        command = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=timeout
        ).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return pid if JOB_SCRIPT in command else None
