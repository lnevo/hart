#!/usr/bin/env python3
"""merge_drivers.py

Set the repo's git merge drivers in its git config (shared by every worktree of the clone).

    merge_drivers.py --install [--repo PATH]        set them; prints only what it changed

One driver is set: hand-tables, for tools/audit/hand_tables.csv (tools/ops/merge_hand_tables.py, merged by file and
table; .gitattributes names it). make wt and the session-start hook run --install. In a checkout without the
driver's script (a branch from before it) the configured driver runs git's union line merge.

--install also removes the config section of each RETIRED driver: the map pages' "keep ours" driver (the pages
stopped being committed, ADR-036). The pipeline map's own driver (merge.pipeline-map) is left set: the map is no
longer committed (ADR-037, 2026-11-29 amendment), but branches from before that still name it in their
.gitattributes, and their copy of tools/ops/merge_pipeline_map.py runs it.

Exit 0 when set, 2 when git config cannot be read or written (the message says why).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HAND_TABLES_SCRIPT = "tools/ops/merge_hand_tables.py"


def driver_command(script: str, without: str = "") -> str:
    """The driver line for git config. git runs it through the shell from the top of the worktree being merged, so
    each worktree runs its own copy; a branch from before `script` has none and runs git's own line merge
    (git merge-file; `without` adds merge-file flags, such as --union)."""
    return (f"if [ -f {script} ]; then exec python3 {script} %O %A %B %P; "
            f"else exec git merge-file{without} -L ours -L base -L theirs %A %O %B; fi")


DRIVERS = {
    "hand-tables": ("hand_tables.csv, merged by file and table", driver_command(HAND_TABLES_SCRIPT, " --union")),
}
# drivers no script provides any more: --install removes their config section
RETIRED = ("pipeline-map-page",)


class DriverError(Exception):
    """git config cannot be read or written (exit 2)."""


def git_config(repo: Path, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", "-C", str(repo), "config", *args], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as err:
        raise DriverError(f"cannot run git config in {repo}: {err}") from err


def install(repo: Path) -> list[str]:
    """Set DRIVERS in the repo's git config and remove the RETIRED ones' sections; return what it changed, as the
    lines to print."""
    try:
        top = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-dir"], capture_output=True, text=True,
                             timeout=30)
    except (OSError, subprocess.SubprocessError) as err:
        raise DriverError(f"cannot run git in {repo}: {err}") from err
    if top.returncode != 0:
        raise DriverError(f"{repo} is not a git checkout: {top.stderr.strip()}")
    changed = []
    for driver, (label, command) in DRIVERS.items():
        for field, value in (("name", label), ("driver", command)):
            key = f"merge.{driver}.{field}"
            got = git_config(repo, "--local", "--get", key)
            if got.returncode not in (0, 1):  # 1: not set
                raise DriverError(f"git config --get {key} failed in {repo}: {got.stderr.strip()}")
            if got.returncode == 0 and got.stdout.rstrip("\n") == value:
                continue
            put = git_config(repo, "--local", key, value)
            if put.returncode != 0:
                raise DriverError(f"git config {key} failed in {repo}: {put.stderr.strip()}")
            changed.append(f"set git config {key}")
    for driver in RETIRED:
        section = f"merge.{driver}"
        got = git_config(repo, "--local", "--get-regexp", rf"^{re.escape(section)}\.")
        if got.returncode == 1:  # nothing set
            continue
        if got.returncode != 0:
            raise DriverError(f"git config --get-regexp {section} failed in {repo}: {got.stderr.strip()}")
        gone = git_config(repo, "--local", "--remove-section", section)
        if gone.returncode != 0:
            raise DriverError(f"git config --remove-section {section} failed in {repo}: {gone.stderr.strip()}")
        left = git_config(repo, "--local", "--get-regexp", rf"^{re.escape(section)}\.")
        if left.returncode != 1:
            raise DriverError(f"git config still holds {section} in {repo} after removing it: {left.stdout.strip()}")
        changed.append(f"removed git config {section} (a retired driver)")
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[2])
    ap.add_argument("--install", action="store_true", required=True, help="set the merge drivers in git config")
    ap.add_argument("--repo", type=Path, default=ROOT, help="the repo (default: this checkout)")
    args = ap.parse_args(argv)
    try:
        for line in install(args.repo):
            print(line)
    except DriverError as err:
        print(f"merge_drivers: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
