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
JOB = "unit-guards test_pipeline_map_draw"
CODE = (
    "factory/repo/build_pipeline_map.py",
    "factory/repo/pipeline_map*",
    "factory/repo/agent_docs_map.py",
    "factory/pipeline/map/*",
    "factory/pipeline/map_*.py",
    "factory/pipeline/domains.py",
    ".gitmodules",
    "factory/audit/tests/pipeline_map_fixtures.py",
    "factory/audit/tests/test_pipeline_map_draw.py",
    "factory/ci/map_draw_gate.py",
    "factory/ci/unit_extra.csv",
)


def declared() -> tuple[str, ...]:
    rows = csv.DictReader((Path(__file__).with_name("unit_extra.csv")).read_text(encoding="utf-8").splitlines())
    return tuple(r["pattern"].replace("/**/", "/") for r in rows if r["job"] == JOB)


INPUTS = (*CODE, *declared())


def hits(paths: list[str]) -> list[str]:
    return [p for p in paths if any(fnmatch.fnmatchcase(p, pat) for pat in INPUTS)]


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
    if env.get("CI") and event != "pull_request":
        return True, f"a {event or 'CI'} run, not a pull request"
    try:
        paths = pr(root) if env.get("CI") else local(root)
    except ChangedFilesError as e:
        return True, f"cannot tell what changed ({e})"
    found = hits(paths)
    if found:
        return True, f"{found[0]} changed"
    return False, f"{len(paths)} changed paths, none the map page's code"


def main() -> int:
    run, why = decide(os.environ)
    print(why)
    return 0 if run else NO_CHANGE


if __name__ == "__main__":
    sys.exit(main())
