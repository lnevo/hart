"""Quiet command output: a full log and the result lines (wiki/projects/platform-modularity-retro.md, PMR-L4)."""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

LOG_ENV = "HART_QUIET_LOGS"  # why: read at each call, so a test points it at a temporary folder
SWEEP_NOISE = "waiting "


def log_path(command: str, key: str, log_dir: Path | None = None) -> Path:
    log_dir = log_dir or Path(os.environ.get(LOG_ENV) or Path.home() / ".cache/hart/logs")
    return log_dir / f"{command}-{re.sub(r'[^A-Za-z0-9._-]+', '-', key).strip('-') or 'main'}.log"


class Tee:
    def __init__(self, path: Path, verbose: bool = False, echo: Callable[[str], None] | None = None) -> None:
        self.verbose = verbose
        self.echo = echo or (lambda text: print(text, flush=True))
        self.out: TextIO | None = None
        self.path: Path | None = path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.out = path.open("w", encoding="utf-8")
        except OSError as err:
            self.path = None
            print(f"log {path} not written ({err}); every line prints here", file=sys.stderr)

    def write(self, text: str) -> None:
        if self.out is not None:
            self.out.write(text + "\n")
            self.out.flush()

    def say(self, text: str) -> None:
        self.write(text)
        self.echo(text)

    def detail(self, text: str) -> None:
        self.write(text)
        if self.verbose or self.out is None:
            self.echo(text)

    def close(self) -> None:
        if self.out is not None:
            self.out.close()
            self.out = None

    def __enter__(self) -> Tee:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def sweep_reason(line: str) -> str:
    return line.split("): ", 1)[1] if "): " in line else line.split(": ", 1)[-1]


def brief_sweep(lines: Sequence[str]) -> tuple[list[str], int]:
    # why: a kept line names a worktree the sweep could not remove (the landed one among them); only waiting lines hide
    keep = [line for line in lines if not line.startswith(SWEEP_NOISE) or sweep_reason(line).startswith("merged")]
    return keep, len(lines) - len(keep)


def save_lines(lines: Sequence[str], path: Path) -> str:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    except OSError as err:
        return str(err)
    return ""


def quiet_sweep(lines: Sequence[str], path: Path) -> list[str]:
    keep, left = brief_sweep(lines)
    if not left:
        return list(lines)
    if err := save_lines(lines, path):
        return [*lines, f"(the whole sweep not saved to {path}: {err})"]
    return [*keep, f"{left} waiting worktree line(s) not shown; the whole sweep: {path}"]


def quiet_report(lines: Sequence[str], path: Path) -> list[str]:
    if err := save_lines(lines, path):
        return [*lines, f"(the full report not saved to {path}: {err})"]
    return [*brief_report(lines), f"full report: {path}"]


OVERLAP_SHOWN = 5
DEPLOY_ROUTINE = (  # why: deploy_status.sh compare's routine lines; WARNING, NOTE, cannot lines stay in view
    "Same commit as this checkout.",
    "This checkout is ",
    "None of the commits ahead changes a live artifact",
    "Of them, ",
)


def routine_deploy_line(line: str) -> bool:
    return line.startswith("    ") and line.strip().startswith(DEPLOY_ROUTINE)


def brief_report(lines: Sequence[str]) -> list[str]:
    # why: make orient's tail; the hosts' routine comparison lines, each "nothing waiting" host and overlap past OVERLAP_SHOWN
    out: list[str] = []
    section, overlap, idle, idle_at, more_at = "", 0, list[str](), -1, -1
    for line in lines:
        if line.startswith("Lanes: only the newest"):
            continue
        if not line.startswith(" "):
            section = line
        if section.startswith("Last deploys") and routine_deploy_line(line):
            continue
        if section.startswith("Waiting to ingest") and ": nothing waiting" in line:
            idle_at = len(out) if idle_at < 0 else idle_at
            idle.append(line.strip().split(": nothing waiting")[0])
            continue
        if section.startswith("Overlap") and line.startswith("  "):
            overlap += 1
            more_at = len(out) if overlap == OVERLAP_SHOWN + 1 else more_at
            if overlap > OVERLAP_SHOWN:
                continue
        out.append(line)
    adds = [(idle_at, "  nothing waiting: " + "; ".join(idle))] if idle else []
    adds += [(more_at, f"  and {overlap - OVERLAP_SHOWN} more (VERBOSE=1 or the full report)")] * (
        overlap > OVERLAP_SHOWN
    )
    for at, text in sorted(adds, reverse=True):  # why: the later place first, so the earlier index still holds
        out.insert(at, text)
    return out
