"""make ready's overlap warning: files another worktree or open PR also changes (wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path

PR_LIST = ("pr", "list", "--state", "open", "--limit", "200", "--json", "number,headRefName,files")
AFTER = "Nothing to do now; the one that lands second runs make ready again, which merges main."
HEADING = "## Overlap"

GhCall = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]


def place_text(label: str) -> str:
    if label.startswith("PR #"):
        return label
    if " (PR #" in label:
        branch, _, number = label.partition(" (PR #")
        return f"PR #{number.rstrip(')')} ({branch})"
    return "worktree " + label.removeprefix("detached ")


def line_for(path: str, places: Iterable[str], auto_merge: bool) -> str:
    where = ", ".join(place_text(p) for p in places)
    driver = " (a .gitattributes merge driver joins both sides)" if auto_merge else ""
    return f"Overlap: {path} also changed in {where}{driver}. {AFTER}"


def open_prs(gh: GhCall, branch: str, parse: Callable[[object], list]) -> tuple[list, list[str]]:
    try:
        done = gh(list(PR_LIST))
    except Exception as exc:  # why: the overlap warning never stops make ready; any failure is a note
        return [], [f"Overlap: open PRs not read ({type(exc).__name__}: {exc}); worktrees only"]
    if done.returncode != 0:
        why = (done.stderr or done.stdout).strip().splitlines()[:1] or [f"exit {done.returncode}"]
        return [], [f"Overlap: open PRs not read (gh pr list: {why[0]}); worktrees only"]
    try:
        raw = json.loads(done.stdout)
    except ValueError as exc:
        return [], [f"Overlap: open PRs not read (gh pr list printed no JSON: {exc}); worktrees only"]
    return [p for p in parse(raw) if p.branch != branch], []


def overlap_lines(
    repo: Path, touched: Iterable[str], branch: str, gh: GhCall, root: Path
) -> tuple[list[str], list[str]]:
    try:
        import hartlib.root

        hartlib.root.use("factory/repo")
        import orient_overlap
    except Exception as exc:  # why: the overlap warning never stops make ready; any failure is a note
        return [], [f"Overlap: not checked (orient_overlap not loaded: {exc})"]
    prs, notes = open_prs(gh, branch, orient_overlap.parse_prs)
    try:
        found = orient_overlap.overlaps_for(sorted(touched), repo, root=root, prs=prs)
    except Exception as exc:  # why: the overlap warning never stops make ready; any failure is a note
        return [], [*notes, f"Overlap: not checked ({type(exc).__name__}: {exc})"]
    return [line_for(o.path, o.places, o.auto_merge) for o in found], notes


def body_section(found: Sequence[str]) -> str:
    return f"{HEADING}\n\n" + "\n".join(f"- {line.removeprefix('Overlap: ')}" for line in found) if found else ""
