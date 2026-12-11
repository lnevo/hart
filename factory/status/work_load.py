from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

Run = Callable[..., Any]


def mac_cores() -> int:
    """The core count `make capacity` uses: HART_CORES when set, else os.cpu_count()."""
    raw = os.environ.get("HART_CORES", "").strip()
    try:
        return int(raw) if raw else (os.cpu_count() or 1)
    except ValueError:
        return os.cpu_count() or 1


def sample(repo: Path, run: Run = subprocess.run, minute: int | None = None) -> dict[str, Any]:
    """This Mac's load and Claude counts, and every 5 minutes the Windows box's (an ssh round trip)."""
    load = os.getloadavg()[0]
    ps = run(["ps", "-axo", "comm"], capture_output=True, text=True, timeout=10).stdout.split("\n")
    out: dict[str, Any] = {
        "mac_load1": round(load, 2),
        "mac_cpus": mac_cores(),
        "sessions": sum(1 for c in ps if c.strip() == "claude"),
    }
    tasks = Path(os.environ.get("CLAUDE_TASKS_ROOT") or f"/private/tmp/claude-{os.getuid()}")
    cutoff = datetime.now().timestamp() - 180
    try:
        out["subagents"] = sum(1 for f in tasks.glob("*/*/tasks/a*.output") if f.stat().st_mtime >= cutoff)
    except OSError:
        out["subagents"] = None
    if (minute if minute is not None else datetime.now().minute) % 5 == 0:
        out.update(win_load(run, repo))
    return out


def win_load(run: Run, repo: Path) -> dict[str, Any]:
    env = run(
        ["bash", "-c", 'source tools/env/load_env.sh && echo "$HART_WIN_SSH ${HART_WIN_SSH_PORT:-2222}"'],
        capture_output=True,
        text=True,
        cwd=str(repo),
        timeout=10,
    ).stdout.split()
    if len(env) != 2:
        return {}
    try:
        got = (
            run(
                [
                    "ssh",
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "ConnectTimeout=8",
                    "-o",
                    "LogLevel=ERROR",
                    "-p",
                    env[1],
                    env[0],
                    "wsl.exe -d Ubuntu-24.04 -- bash -s",
                ],
                input='cut -d" " -f1 /proc/loadavg; nproc; ls -d ~/wt/*/ 2>/dev/null | wc -l\n',
                capture_output=True,
                text=True,
                timeout=30,
            )
            .stdout.replace("\r", " ")
            .split()
        )
        return {"win_load1": float(got[0]), "win_cpus": int(got[1]), "win_remote_runs": int(got[2])}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return {}
