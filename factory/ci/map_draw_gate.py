#!/usr/bin/env hart-python
"""Exit 0 to queue the pipeline map's drawing tests, 3 to skip them: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import csv
import fnmatch
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
from portal_inputs import ChangedFilesError, changed_files, git_paths

NO_CHANGE = 3
CODE = tuple(
    r["pattern"] for r in csv.DictReader(Path(__file__).with_name("map_draw_code.csv").read_text("utf-8").splitlines())
)
INPUTS = tuple(p for p in CODE if not p.startswith("!"))
EXCLUDED = tuple(p[1:] for p in CODE if p.startswith("!"))


EXACT = frozenset(p for p in INPUTS if not any(c in p for c in "*?["))


def hits(paths: list[str]) -> list[str]:
    return [
        p
        for p in paths
        if p in EXACT
        or (not any(fnmatch.fnmatchcase(p, x) for x in EXCLUDED) and any(fnmatch.fnmatchcase(p, pat) for pat in INPUTS))
    ]


def pr_paths(root: Path) -> list[str]:
    try:
        return git_paths(root, "diff", "--name-only", "--no-renames", "HEAD^1", "HEAD")
    except (ChangedFilesError, OSError, subprocess.SubprocessError) as e:
        raise ChangedFilesError(str(e)) from e


def decide(
    env: Mapping[str, str],
    root: Path = ROOT,
    local: Callable[[Path], list[str]] = changed_files,
    pr: Callable[[Path], list[str]] = pr_paths,
) -> tuple[bool, str]:
    if env.get("CHECK_ONLY"):
        return True, "CHECK_ONLY is set"
    for name in ("FULL", "MAP_DRAW"):
        if env.get(name) == "1":
            return True, f"{name}=1"
    event = env.get("GITHUB_EVENT_NAME", "")
    if env.get("CI") and event not in ("pull_request", "push"):
        return True, f"a {event or 'CI'} run, not a pull request or push"
    try:
        paths = pr(root) if env.get("CI") else local(root)
    except ChangedFilesError as e:
        return True, f"cannot tell what changed ({e})"
    found = hits(paths)
    if found:
        return True, f"{found[0]} changed"
    return False, f"{len(paths)} changed paths, none the map page's code or the graph's inputs"


def main() -> int:
    run, why = decide(os.environ)
    print(why)
    return 0 if run else NO_CHANGE


if __name__ == "__main__":
    sys.exit(main())
