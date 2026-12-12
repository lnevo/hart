from __future__ import annotations

import subprocess
from pathlib import Path


def git(cwd: str | Path, *args: str, timeout: float = 10) -> str:
    # why: a hook decides on what git said; "" when git fails, hangs or cannot start, and the caller's rule reads that
    try:
        done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""
