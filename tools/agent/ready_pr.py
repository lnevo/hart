"""make ready PR=N and make sync-main PR=N: the open PR whose branch a fix agent continues (wiki/projects/process-reset.md, P-L31)."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

Gh = Callable[[Path, Sequence[str]], "subprocess.CompletedProcess[str]"]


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
    git(repo, "fetch", "-q", "origin", f"+refs/heads/{head}:refs/remotes/origin/{head}")
    return f"origin/{head}"


def continued(repo: Path, gh: Gh, number: int, valid: Callable[[str], object]) -> str:
    head = open_head(repo, gh, number, valid)
    base = git(repo, "merge-base", "HEAD", fetch(repo, head))
    on_main = subprocess.run(["git", "merge-base", "--is-ancestor", base, "origin/main"], cwd=repo).returncode == 0
    if on_main:
        raise ValueError(f"HEAD holds no commit of PR #{number}: run make sync-main PR={number} before editing")
    return head
