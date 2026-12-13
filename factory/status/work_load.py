from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

Run = Callable[..., Any]


def mac_cores() -> int:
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
    out["subagents"] = subagents(datetime.now().timestamp() - 180)
    if (minute if minute is not None else datetime.now().minute) % 5 == 0:
        out.update(win_load(run, repo))
    return out


# why: workflow agents have no task link under /private/tmp, and one dangling link there made the whole count None
TRANSCRIPTS = ("*/*/subagents/agent-*.jsonl", "*/*/subagents/workflows/*/agent-*.jsonl")


def subagents(cutoff: float) -> int | None:
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    if not root.is_dir():
        return None
    return sum(fresh(f, cutoff) for pattern in TRANSCRIPTS for f in root.glob(pattern))


def fresh(f: Path, cutoff: float) -> bool:
    try:
        return f.stat().st_mtime >= cutoff
    except OSError:
        return False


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
