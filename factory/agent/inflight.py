#!/usr/bin/env python3
"""What other live work changes, for rule R54 (wiki/projects/process-reset.md, lane P-L41)."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import tempfile
import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.find_root(__file__)
hartlib.root.use("factory/repo", root=ROOT)
import orient  # noqa: E402
import orient_overlap  # noqa: E402

hartlib.root.use("factory/agent", root=ROOT)
import holds  # noqa: E402

SEEN_KEEP = 2 * 24 * 3600  # why: a session's once-per-file record outlives no session by more than two days
FILES_SHOWN = 8


@dataclass(frozen=True)
class Place:
    branch: str | None
    pr: int | None
    what: str
    worktree: str | None
    files: list[str]


def load_warn() -> ModuleType:
    spec = importlib.util.spec_from_file_location("hart_inflight_warn", ROOT / ".claude/hooks/inflight_warn.py")
    if spec is None or spec.loader is None:
        raise ImportError("cannot load .claude/hooks/inflight_warn.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


WARN = load_warn()


def live_trees(trees: Sequence, main: str) -> list:
    home = os.path.realpath(os.path.join(main, ".claude", "worktrees")) + os.sep
    return [t for t in trees[1:] if os.path.isdir(t.path) and (os.path.realpath(t.path).startswith(home) or t.locked)]


def places(trees: Sequence, prs: Sequence[dict], line: set[str] | None) -> tuple[list[Place], list[str]]:
    notes: list[str] = []
    by_branch = {str(p.get("headRefName", "")): p for p in prs}

    def read(tree) -> set[str] | str | None:
        try:
            return orient_overlap.tree_changes(tree, line)
        except orient_overlap.OverlapError as err:
            return str(err)

    with ThreadPoolExecutor(max_workers=orient_overlap.WORKERS) as pool:
        results = list(pool.map(read, trees))
    out: list[Place] = []
    local: set[str] = set()
    detached: dict[frozenset[str], int] = {}
    for tree, got in zip(trees, results):
        if isinstance(got, str):
            notes.append(f"worktree {tree.path} not read: {got}")
            continue
        if not got:
            continue
        pr = by_branch.get(tree.branch or "")
        if tree.branch:
            local.add(tree.branch)
        else:
            detached[frozenset(got)] = len(out)
        what = str(pr.get("title", "")) if pr else os.path.basename(tree.path)
        out.append(Place(tree.branch, pr["number"] if pr else None, what, tree.path, sorted(got)))
    for pr in orient_overlap.parse_prs(list(prs)):
        if pr.branch in local or not pr.files:
            continue
        title = str(by_branch.get(pr.branch, {}).get("title", ""))
        mine = detached.pop(frozenset(pr.files), None)
        if mine is not None:  # why: a detached worktree (a rebase) whose changes are this PR's files holds the PR
            out[mine] = Place(pr.branch, pr.number, title, out[mine].worktree, out[mine].files)
            continue
        out.append(Place(pr.branch, pr.number, title, None, sorted(set(pr.files))))
    return out, notes


def write(common: str, found: list[Place], notes: list[str], now: datetime) -> str:
    data = {
        "version": WARN.VERSION,
        "written": now.isoformat(timespec="seconds"),
        "places": [asdict(p) for p in found],
        "notes": notes,
    }
    target = os.path.join(common, WARN.CACHE)
    fd, tmp = tempfile.mkstemp(dir=common, prefix=".hart-inflight-")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp, target)
    return target


def prune_seen(common: str, now: float) -> None:
    folder = os.path.join(common, WARN.SEEN_DIR)
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        path = os.path.join(folder, name)
        try:
            if now - os.path.getmtime(path) > SEEN_KEEP:
                os.remove(path)
        except OSError:
            continue


def refresh(
    root: Path = ROOT, get_prs: Callable[[], list[dict] | str] = orient.open_prs, now: datetime | None = None
) -> tuple[str, int, list[str]]:
    wt = orient.load_worktrees_module()
    try:
        trees = wt.worktrees(root)
    except wt.GitCommandError as err:
        raise orient.OrientError(str(err)) from err
    main = trees[0].path
    notes = []
    try:
        line = orient_overlap.base_line(main)
    except orient_overlap.OverlapError as err:
        line, notes = None, [f"cannot read {orient_overlap.BASE} ({err}); only uncommitted changes read"]
    else:
        notes += [] if line is not None else [f"{orient_overlap.BASE} not found; only uncommitted changes read"]
    prs = get_prs()
    if isinstance(prs, str):
        notes.append(f"open PRs not read: {prs}")
        prs = []
    found, more = places(live_trees(trees, main), prs, line)
    dirs = WARN.git_dirs(main)
    if dirs is None:
        raise OSError(f"{main} holds no git dir")
    target = write(dirs[1], found, notes + more, now or datetime.now())
    prune_seen(dirs[1], time.time())
    return target, len(found), notes + more


def own(cwd: str) -> tuple[str | None, str | None, str | None]:
    top = cwd
    while top and not os.path.lexists(os.path.join(top, ".git")):
        parent = os.path.dirname(top)
        top = "" if parent == top else parent
    dirs = WARN.git_dirs(top) if top else None
    if dirs is None:
        return None, None, None
    return top, WARN.branch_of(dirs[0]), dirs[1]


def under(path: str, wanted: str) -> bool:
    wanted = wanted.strip("/")
    return not wanted or path == wanted or path.startswith(wanted + "/")


def repo_path(token: str, cwd: str, tops: Iterable[str]) -> str | None:
    full = os.path.realpath(os.path.join(cwd, token))
    for top in tops:
        rel = os.path.relpath(full, os.path.realpath(top))
        if rel != os.pardir and not rel.startswith(os.pardir + os.sep):
            return "" if rel == os.curdir else rel.replace(os.sep, "/")
    return None


def show_lines(data: dict, top: str | None, branch: str | None) -> list[str]:
    rest = WARN.others(data, top, branch)
    head = f"In flight elsewhere ({len(rest)} place(s), list from {WARN.when(data)})"
    notes = [f"  NOTE: {n}" for n in data.get("notes") or []]  # why: a failed PR read must not read as an all-clear
    if not rest:
        return [head + ": none", *notes]
    out = [head + ". Leave these files alone unless your brief names them (R54):"]
    for p in rest:
        files = p["files"]
        more = f" and {len(files) - FILES_SHOWN} more" if len(files) > FILES_SHOWN else ""
        out.append(f"  {WARN.label(p)}: {', '.join(files[:FILES_SHOWN])}{more}")
    return out + notes


def claim_section(pid: int) -> list[str]:
    lines = holds.claim_lines(pid)
    if not lines:
        return ["Shared-file claims by other sessions: none"]
    return ["Shared-file claims by other sessions (edit those files after make unclaim, or ask the holder):", *lines]


def path_lines(
    data: dict, wanted: Iterable[str], top: str | None, branch: str | None, cwd: str | None = None
) -> list[str]:
    rest = WARN.others(data, top, branch)
    tops = [t for t in (top, str(ROOT)) if t]
    out = []
    for w in wanted:
        rel = repo_path(w, cwd or os.getcwd(), tops)
        if rel is None:
            out.append(f"{w}: not a path in this repo; give it from the repo root")
            continue
        hits = [(p, [f for f in p["files"] if under(f, rel)]) for p in rest]
        hits = [(p, fs) for p, fs in hits if fs]
        if not hits:
            out.append(f"{w}: no live work changes it")
            continue
        for p, fs in hits:
            more = f" and {len(fs) - FILES_SHOWN} more" if len(fs) > FILES_SHOWN else ""
            out.append(f"{w}: {WARN.label(p)} changes {', '.join(fs[:FILES_SHOWN])}{more}")
    out.append(f"(list from {WARN.when(data)}; R54: leave those files or name their owner in your report)")
    return out + [f"NOTE: {n}" for n in data.get("notes") or []]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("refresh", help="read the live worktrees and open PRs (one gh call) and write the list")
    r.add_argument("--quiet", action="store_true")
    s = sub.add_parser("show", help="refresh, then print what other live work changes")
    s.add_argument("--offline", action="store_true", help="print the last list, no gh call")
    p = sub.add_parser("paths", help="refresh, then print the live work on these paths (files or folders)")
    p.add_argument("--offline", action="store_true")
    p.add_argument("paths", nargs="+")
    args = ap.parse_args(argv)
    if args.cmd == "refresh" or not args.offline:
        try:
            target, count, notes = refresh()
        except (OSError, orient.OrientError) as err:
            print(f"inflight: list not refreshed ({err})", file=sys.stderr)
            if args.cmd == "refresh":
                return 1
        else:
            if args.cmd == "refresh":
                if not args.quiet:
                    print("\n".join([f"in-flight list: {count} place(s) written to {target}"] + notes))
                return 0
    if args.cmd == "show":
        pid = os.environ.get("CLAUDE_PID", "")
        print("\n".join(claim_section(int(pid) if pid.isdigit() else 0)))
    top, branch, common = own(os.getcwd())
    data = WARN.load(common) if common else None
    if data is None:
        print("inflight: no in-flight list yet; make orient or make inflight writes it", file=sys.stderr)
        return 0
    split = [w for item in getattr(args, "paths", []) for w in item.split()]
    print("\n".join(show_lines(data, top, branch) if args.cmd == "show" else path_lines(data, split, top, branch)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
