#!/usr/bin/env hart-python
"""Exit 0 to queue the pipeline map's drawing tests, 3 to skip them: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import csv
import fnmatch
import contextlib
import hashlib
import json
import shutil
import tempfile
import os
import subprocess
import sys
from collections.abc import Callable, Iterator, Mapping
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
GRAPH_INPUTS = tuple(
    r["pattern"]
    for r in csv.DictReader(Path(__file__).with_name("map_graph_inputs.csv").read_text("utf-8").splitlines())
)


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


def graph_inputs(paths: list[str]) -> list[str]:
    return [p for p in paths if any(fnmatch.fnmatchcase(p, pat) for pat in GRAPH_INPUTS)]


def submodules(root: Path) -> list[str]:
    gm = root / ".gitmodules"
    text = gm.read_text(encoding="utf-8") if gm.is_file() else ""
    return [line.split("=", 1)[1].strip() for line in text.splitlines() if line.strip().startswith("path")]


def graph_hash(tree: Path) -> str:
    done = subprocess.run(
        [sys.executable, str(tree / "factory/repo/build_pipeline_map.py"), "--json"],
        cwd=tree,
        capture_output=True,
        text=True,
        timeout=600,
        check=True,
    )
    data = json.loads(done.stdout)
    data.pop("updated", None)
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


@contextlib.contextmanager
def tree_at(root: Path, rev: str) -> Iterator[Path]:
    folder = Path(tempfile.mkdtemp(prefix="map-draw-base-"))
    tree = folder / "tree"
    try:
        subprocess.run(
            ["git", "worktree", "add", "-q", "--detach", str(tree), rev], cwd=root, capture_output=True, check=True
        )
        for sub in submodules(root):
            here = tree / sub
            if here.is_dir() and not any(here.iterdir()):
                here.rmdir()
            if not here.exists() and (root / sub).is_dir():
                here.symlink_to(root / sub)
        yield tree
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=root, capture_output=True, check=False)
        shutil.rmtree(folder, ignore_errors=True)


def base_rev(root: Path, ci: bool) -> str:
    if ci:
        return "HEAD^1"
    return subprocess.run(
        ["git", "merge-base", "origin/main", "HEAD"], cwd=root, capture_output=True, text=True, check=True
    ).stdout.strip()


def graph_changed(root: Path, ci: bool) -> tuple[bool, str]:
    try:
        rev = base_rev(root, ci)
        with tree_at(root, rev) as tree:
            before = graph_hash(tree)
        after = graph_hash(root)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        return True, f"cannot derive the graph at the base and here ({e})"
    if before != after:
        return True, f"the derived graph differs from the base's ({rev[:12]})"
    return False, f"the derived graph equals the base's ({rev[:12]})"


def decide(
    env: Mapping[str, str],
    root: Path = ROOT,
    local: Callable[[Path], list[str]] = changed_files,
    pr: Callable[[Path], list[str]] = pr_paths,
    compare: Callable[[Path, bool], tuple[bool, str]] = graph_changed,
) -> tuple[bool, str]:
    if env.get("CHECK_ONLY"):
        return True, "CHECK_ONLY is set"
    for name in ("FULL", "MAP_DRAW"):
        if env.get(name) == "1":
            return True, f"{name}=1"
    event = env.get("GITHUB_EVENT_NAME", "")
    ci = bool(env.get("CI"))
    if ci and event not in ("pull_request", "push"):
        return True, f"a {event or 'CI'} run, not a pull request or push"
    try:
        paths = pr(root) if ci else local(root)
    except ChangedFilesError as e:
        return True, f"cannot tell what changed ({e})"
    found = hits(paths)
    if found:
        return True, f"{found[0]} changed"
    moved = [p for p in paths if p in submodules(root)]
    if moved:
        return True, f"submodule {moved[0]} changed"
    if not graph_inputs(paths):
        return False, f"{len(paths)} changed paths, none the map page's code or an input of the graph"
    return compare(root, ci)


def main() -> int:
    run, why = decide(os.environ)
    print(why)
    return 0 if run else NO_CHANGE


if __name__ == "__main__":
    sys.exit(main())
