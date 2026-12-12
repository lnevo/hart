"""The GitHub half of the worktree sweep (factory/agent/worktrees.py), and its rule for a worktree with nothing of its own.

merged_prs and merged_by_branch read the merged PRs that judge a branch; open_branches reads the head branches of
the open PRs. nothing_unique_since is the second way a worktree goes: its commit is on origin/main or a remote branch
(nothing is lost, PR or not, also when its PR closed unmerged or went out under another branch name), no rebase,
bisect or merge is stopped in it, it is untouched for idle_limit (IDLE_AGENT for a SHORT_LIVED folder: Claude Code's
agent-<id>, the workflow harness's wf_<run>-<n> and the lane reviews' review-<pr>; IDLE_OTHER for any other, such
as make wt), its branch has no open PR, and it has no uncommitted or untracked changes. no_pr is the third (map
desc). The sweep's plan then still keeps a worktree a live session holds, the caller's own and the main checkout.
worktrees.py hands this module the git reads as a Probe.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from github_prs import PrListError, pr_list
from lane_truth import FRESH  # why: the reconciler's fresh-worktree age (factory/status/lane_truth.py), reused here
from worktree_closed import Verdict

IDLE_AGENT = timedelta(hours=1)  # a SHORT_LIVED worktree: a subagent's or a workflow's; a live lock keeps it longer
IDLE_OTHER = timedelta(hours=6)
AGENT_PREFIX = "agent-"
SHORT_LIVED = (AGENT_PREFIX, "wf_", "review-")
GH_TIMEOUT = 30
PR_LIMIT = 1000


def merged_prs(branch: str, main: str) -> list[dict] | None:
    """Merged PRs for `branch` from GitHub, or None when GitHub can't be asked."""
    try:
        done = subprocess.run(
            [
                "gh",
                "pr",
                "list",
                "--state",
                "merged",
                "--head",
                branch,
                "--limit",
                "20",
                "--json",
                "headRefOid,mergedAt",
            ],
            cwd=main,
            capture_output=True,
            text=True,
            timeout=30,
        )
        prs = json.loads(done.stdout or "[]") if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return prs if isinstance(prs, list) else None


def merged_by_branch(main: str, limit: int = PR_LIMIT) -> dict[str, list[dict]] | None:
    """Every merged PR on GitHub, grouped by head branch, in one call; None when GitHub can't be asked.

    One call instead of one per worktree keeps a sweep of many worktrees inside the hook's timeout. A branch
    whose PR is older than the newest `limit` merges is missing here, so it counts as open work and is kept.
    """
    try:
        done = subprocess.run(
            [
                "gh",
                "pr",
                "list",
                "--state",
                "merged",
                "--limit",
                str(limit),
                "--json",
                "headRefName,headRefOid,mergedAt",
            ],
            cwd=main,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    grouped: dict[str, list[dict]] = {}
    try:
        for pr in json.loads(done.stdout or "[]"):
            grouped.setdefault(pr["headRefName"], []).append(pr)
    except (ValueError, KeyError, TypeError):  # not gh's JSON list: GitHub gave no usable answer
        return None
    return grouped


def open_branches(main: str, limit: int = PR_LIMIT) -> frozenset[str] | None:
    """The head branch of every open PR, in one call; None when GitHub can't be asked, or when the list is full
    (`limit` PRs), since a branch past the limit may have one."""
    try:
        prs = pr_list("--state", "open", "--limit", str(limit), fields="headRefName", cwd=main, timeout=GH_TIMEOUT)
    except PrListError:
        return None
    if len(prs) >= limit:
        return None
    return frozenset(str(p.get("headRefName", "")) for p in prs if isinstance(p, dict))


def idle_limit(path: str) -> timedelta:
    """How long a worktree with nothing of its own must sit untouched before the sweep removes it."""
    return IDLE_AGENT if os.path.basename(os.path.normpath(path)).startswith(SHORT_LIVED) else IDLE_OTHER


def idle_words(path: str) -> str:
    limit = idle_limit(path)
    return f"{limit.days} day(s)" if limit.days else f"{int(limit.total_seconds() // 3600)} hour(s)"


@dataclass(frozen=True)
class Probe:
    """The git reads of one worktree, each made only when the rule gets to it (cheapest first)."""

    on_base: Callable[[], bool]  # its commit is on the default branch
    stopped: Callable[[], bool]  # a rebase, bisect or merge is stopped part way
    touched: Callable[[], datetime]  # when it was last used
    dirty: Callable[[], bool]  # uncommitted or untracked changes (also when git cannot read it)
    pushed: Callable[[], bool] = lambda: False  # every commit is on some remote-tracking branch


def nothing_unique_since(
    path: str, branch: str | None, probe: Probe, opened: Callable[[], frozenset[str] | None], now: datetime
) -> datetime | None:
    """When a worktree that holds nothing of its own (its commit is on the default branch or a remote branch) was
    last used, once it qualifies for removal (see the module docstring); None while it holds anything, is too fresh, or GitHub cannot say whether its
    branch has an open PR (`opened`, asked only for a branch that got this far)."""
    if not os.path.isdir(path) or not (probe.on_base() or probe.pushed()) or probe.stopped():
        return None
    touched = probe.touched()
    if now - touched < idle_limit(path):
        return None
    if branch:
        live = opened()
        if live is None or branch in live:
            return None
    return None if probe.dirty() else touched


def unless_open(
    branch: str | None, prs: list[dict] | None, searched: frozenset[str], opened: Callable[[], frozenset[str] | None]
) -> list[dict] | None:
    # why: while the branch has an open PR, its merged PRs are an earlier task's under a reused name (F38)
    if branch and prs != [] and (branch in searched or branch in (opened() or ())):
        return []
    return prs


def pr_state(
    branch: str, merged: list[dict] | None, closed: dict[str, list[dict]] | None, opened: frozenset[str] | None
) -> str | None:
    if opened is not None and branch in opened:
        return "open"
    if merged is None or closed is None or opened is None:
        return None
    return "earlier" if merged or closed.get(branch) else "none"


def no_pr(path: str, base: str | None, state: str | None, probe: Probe, now: datetime) -> Verdict:
    if not os.path.isdir(path):
        return Verdict(code="open")  # why: a missing folder is git's to prune
    if state is None:
        return Verdict(why="GitHub did not say whether its branch has a PR", wait=True, code="unknown")
    if state == "open":
        return Verdict(why="its PR is open; it goes once the PR is merged", wait=True, code="open-pr")
    if state == "earlier" and probe.on_base() and not probe.dirty():
        why = f"its branch's earlier PR is closed or merged; it goes once untouched for {idle_words(path)}"
        return Verdict(why=why, wait=True, code="idle")
    if state == "earlier":
        return Verdict(why="its branch's earlier PR did not take this work, and no PR is open", code="reused")
    if not probe.on_base():
        return Verdict(why=f"no PR yet, and commits not on {base or 'the default branch'}", code="no-pr-ahead")
    if probe.stopped():
        return Verdict(why="no PR yet, and a rebase, bisect or merge is stopped part way", code="stopped")
    if probe.dirty():
        return Verdict(why="no PR yet, and uncommitted or untracked changes", code="no-pr-dirty")
    touched, words = probe.touched(), f"{int(FRESH.total_seconds() // 3600)} hour(s)"
    if now - touched < FRESH:
        return Verdict(why=f"fresh, no PR yet; removed once untouched for {words}", wait=True, code="fresh")
    return Verdict(touched, f"no PR, nothing beyond {base}, untouched {words}", code=NO_PR)


NO_PR = "no-pr"  # why: the removal deletes such a branch with -D only once its commit is on origin/main
# why: live work, no leftover (decision 2); report_cards_v2_measures and owner_notify copy these codes
LIVE_WORK = frozenset({"open-pr", "no-pr-ahead", "no-pr-dirty"})


def note_code(note: Note | None) -> str:
    return NO_PR if note is not None and note.code == NO_PR else "merged"


RESCUE_AFTER = timedelta(hours=24)  # why: owner decision 1 of wiki/projects/housekeeping-rest.md
RESCUE_IDLE = timedelta(hours=1)
ARCHIVE = Path(".claude/progress/archive")


@dataclass(frozen=True)
class Note:
    code: str
    since: datetime | None = None


def entry(action: str, path: str, label: str, note: Note, text: str) -> dict:
    since = note.since.isoformat(timespec="seconds") if note.since else None
    return {"action": action, "path": path, "branch": label, "reason": note.code, "since": since, "text": text}


def strays(home: str, known: Iterable[str]) -> list[tuple[str, datetime]]:
    try:
        names = sorted(os.listdir(home))
    except OSError:
        return []
    trees = {os.path.realpath(p) for p in known}
    found = []
    for name in names:
        path = os.path.join(home, name)
        if name.startswith(".") or os.path.realpath(path) in trees:
            continue
        try:
            found.append((path, datetime.fromtimestamp(os.lstat(path).st_mtime, timezone.utc)))
        except OSError:
            continue  # why: gone since the listing
    return found


class RescueError(RuntimeError):
    pass


@dataclass(frozen=True)
class Rescue:
    ref: str
    patch: Path
    tree: str  # why: the removal checks the worktree still holds this saved state


def _git_bytes(args: list[str], cwd: str, env: dict[str, str] | None = None) -> bytes:
    try:  # why: any failure, a ValueError included, is a RescueError, so the sweep keeps the worktree and goes on
        done = subprocess.run(["git", "-C", cwd, *args], capture_output=True, timeout=120, env=env)
        if done.returncode != 0:
            said = done.stderr.decode("utf-8", "replace").strip()
            raise RescueError(f"git {args[0]}: {said or f'exit {done.returncode}'}")
    except (OSError, subprocess.SubprocessError, ValueError) as err:
        raise RescueError(f"git {args[0]}: {err}") from err
    return done.stdout


def _git(args: list[str], cwd: str, env: dict[str, str] | None = None) -> str:
    # why: file names and commit text need not be UTF-8; surrogateescape keeps their bytes for os calls
    return _git_bytes(args, cwd, env).decode("utf-8", "surrogateescape").strip()


def last_change(path: str) -> datetime | None:
    # why: a session may still be writing in a worktree whose branch merged long ago (a reused topic name)
    try:
        listed = _git(["status", "--porcelain", "-z", "--untracked-files=all"], path).split("\0")
        stamps = [os.path.getmtime(path)]
    except (RescueError, OSError):
        return None
    for item in listed:
        try:
            stamps.append(os.lstat(os.path.join(path, item[3:])).st_mtime)
        except OSError:
            continue  # why: a deleted file, or the old name after a rename (-z lists it without a status)
    return datetime.fromtimestamp(max(stamps), timezone.utc)


def working_tree(path: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:  # why: a temporary index leaves the worktree's index and the stash alone
        env = {**os.environ, "GIT_INDEX_FILE": os.path.join(tmp, "index")}
        _git(["read-tree", "HEAD"], path, env)
        _git(["add", "-A"], path, env)
        return _git(["write-tree"], path, env)


PATCH_LINE = "patch: "  # why: an earlier rescue's commit names its patch, so a repeat save can point at it


def saved_before(topic: str, tree: str, main: str) -> Rescue | None:
    base = f"refs/rescue/{topic}"
    for line in _git(["for-each-ref", "--format=%(refname) %(tree)", "refs/rescue/"], main).splitlines():
        ref, _, held = line.partition(" ")
        if held != tree or not (ref == base or re.fullmatch(re.escape(base) + r"-\d{8}-\d{6}", ref)):
            continue
        body = _git(["show", "-s", "--format=%B", ref], main).splitlines()
        names = [b.removeprefix(PATCH_LINE) for b in body if b.startswith(PATCH_LINE)]
        if names and (patch := Path(main) / ARCHIVE / names[0]).is_file():
            return Rescue(ref, patch, tree)
    return None


def rescue(path: str, main: str, merged: datetime, now: datetime) -> Rescue:
    topic = os.path.basename(os.path.normpath(path))
    stamp = now.strftime("%Y%m%d-%H%M%S")
    tree = working_tree(path)
    if earlier := saved_before(topic, tree, main):  # why: a refused removal must not save again each sweep
        return earlier
    message = f"rescue {topic}: uncommitted and untracked changes, merged {merged.isoformat(timespec='minutes')}"
    message += f"\n\n{PATCH_LINE}rescue-{topic}-{stamp}.patch"
    commit = _git(["commit-tree", tree, "-p", "HEAD", "-m", message], path)
    patch = Path(main) / ARCHIVE / f"rescue-{topic}-{stamp}.patch"
    try:
        patch.parent.mkdir(parents=True, exist_ok=True)
        patch.write_bytes(_git_bytes(["diff", "--binary", "HEAD", commit], path))  # why: a patch keeps raw bytes
    except OSError as err:
        raise RescueError(f"writing {patch}: {err}") from err
    for ref in (f"refs/rescue/{topic}", f"refs/rescue/{topic}-{stamp}"):
        try:
            _git(["update-ref", ref, commit, ""], main)  # why: the empty old value refuses a ref that exists
        except RescueError:
            continue
        return Rescue(ref, patch, tree)
    raise RescueError(f"refs/rescue/{topic} and refs/rescue/{topic}-{stamp} both exist; the patch is {patch}")
