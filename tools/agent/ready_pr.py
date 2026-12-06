"""make ready PR=N and make sync-main PR=N: the open PR whose branch a fix agent continues (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

Gh = Callable[[Path, Sequence[str]], "subprocess.CompletedProcess[str]"]
MAIN_REFSPEC = "+refs/heads/main:refs/remotes/origin/main"


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if done.returncode != 0:
        raise ValueError(f"git {' '.join(args)} failed: {(done.stdout + done.stderr).strip()}")
    return done.stdout.strip()


def open_head(repo: Path, gh: Gh, number: int, valid: Callable[[str], object]) -> str:
    view = gh(
        repo, ["pr", "view", str(number), "--json", "number,url,state,headRefName,isDraft,body,isCrossRepository"]
    )
    if view.returncode != 0:
        raise ValueError(f"gh pr view {number} failed: {(view.stdout + view.stderr).strip()}")
    try:
        data = json.loads(view.stdout)
        state, head = str(data["state"]), str(data["headRefName"])
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"gh pr view {number} gave no state and head: {view.stdout.strip()}") from exc
    if state != "OPEN" or data.get("isCrossRepository") or not valid(head):
        raise ValueError(f"PR #{number} is {state.lower()}, head {head}: only an open agent/claude/* PR here")
    return head


def fetch(repo: Path, head: str) -> str:
    if not git(repo, "ls-remote", "--heads", "origin", f"refs/heads/{head}"):
        raise ValueError(f"{head} is not on origin")
    git(repo, "fetch", "-q", "origin", f"+refs/heads/{head}:refs/remotes/origin/{head}", MAIN_REFSPEC)
    return f"origin/{head}"


def lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def on_main(repo: Path, commit: str) -> bool:
    return subprocess.run(["git", "merge-base", "--is-ancestor", commit, "origin/main"], cwd=repo).returncode == 0


def foreign(repo: Path, ref: str) -> list[str]:
    # why: a commit on neither main nor the PR, made before HEAD took in the PR, is another PR's work (#1723)
    listed = lines(git(repo, "rev-list", "--no-merges", "HEAD", "^origin/main", f"^{ref}"))
    found = subprocess.run(["git", "merge-base", "HEAD", ref], cwd=repo, capture_output=True, text=True)
    base = found.stdout.strip() if found.returncode == 0 else ""
    if not listed or not base or on_main(repo, base):
        return listed
    after = set(lines(git(repo, "rev-list", "--ancestry-path", f"{base}..HEAD")))
    return [c for c in listed if c not in after]


def holder(repo: Path, head: str) -> str:
    folder = ""
    for line in lines(git(repo, "worktree", "list", "--porcelain")):
        if line.startswith("worktree "):
            folder = line.removeprefix("worktree ")
        elif line == f"branch refs/heads/{head}":
            return folder
    return ""


def check_own(repo: Path, number: int, head: str, ref: str) -> None:
    extra = foreign(repo, ref)
    if not extra:
        return
    branch = git(repo, "branch", "--show-current") or "a detached HEAD"
    shown = "; ".join(git(repo, "log", "-1", "--format=%h %s", c) for c in extra[:3])
    more = f" and {len(extra) - 3} more" if len(extra) > 3 else ""
    there = holder(repo, head)
    where = f"; {head} is checked out in {there}" if there else ""
    raise ValueError(
        f"this folder's branch {branch} holds {len(extra)} commit(s) on neither main nor PR #{number} "
        f"({shown}{more}): they would ride PR #{number} to main. Continue PR #{number} from a worktree that holds "
        f"no other work (make wt TOPIC=<topic>){where}"
    )


def continued(repo: Path, gh: Gh, number: int, valid: Callable[[str], object]) -> str:
    head = open_head(repo, gh, number, valid)
    ref = fetch(repo, head)
    if on_main(repo, git(repo, "merge-base", "HEAD", ref)):
        raise ValueError(f"HEAD holds no commit of PR #{number}: run make sync-main PR={number} before editing")
    check_own(repo, number, head, ref)
    return head
