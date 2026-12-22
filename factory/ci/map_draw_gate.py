#!/usr/bin/env hart-python
"""Exit 0 to queue the pipeline map's drawing tests, 3 to skip them: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import csv
import importlib.util
import fnmatch
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from typing import Any
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
from portal_inputs import ChangedFilesError, changed_files, git_paths

NO_CHANGE = 3
FINGERPRINT = Path(__file__).with_name("map_graph.sha256")
CODE = tuple(
    r["pattern"] for r in csv.DictReader(Path(__file__).with_name("map_draw_code.csv").read_text("utf-8").splitlines())
)
INPUTS = tuple(p for p in CODE if not p.startswith("!"))
EXCLUDED = tuple(p[1:] for p in CODE if p.startswith("!"))


def hits(paths: list[str]) -> list[str]:
    return [
        p
        for p in paths
        if not any(fnmatch.fnmatchcase(p, x) for x in EXCLUDED) and any(fnmatch.fnmatchcase(p, pat) for pat in INPUTS)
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
    return False, f"{len(paths)} changed paths, none the map page's code or the graph fingerprint"


def fingerprint(graph: Mapping[str, Any]) -> str:
    drawn = {k: v for k, v in graph.items() if k != "updated"}
    return hashlib.sha256(json.dumps(drawn, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def real_graph() -> Mapping[str, Any]:
    spec = importlib.util.spec_from_file_location("build_pipeline_map", ROOT / "factory/repo/build_pipeline_map.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    graph: Mapping[str, Any] = mod.graph()
    return graph


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args == ["--write-fingerprint"]:
        FINGERPRINT.write_text(fingerprint(real_graph()) + "\n", encoding="utf-8")
        print(f"wrote {FINGERPRINT.relative_to(ROOT)}")
        return 0
    if args:
        print("usage: map_draw_gate.py [--write-fingerprint]", file=sys.stderr)
        return 2
    run, why = decide(os.environ)
    print(why)
    return 0 if run else NO_CHANGE


if __name__ == "__main__":
    sys.exit(main())
