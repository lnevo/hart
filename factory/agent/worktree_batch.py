"""Batched reads for the worktree sweep (worktrees.py); the sweep in wiki/AGENTS_GIT.md."""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass

GH_TIMEOUT = 60
GIT_TIMEOUT = 60
CHUNK = 25
LIMIT = 1000  # why: a full answer may hide a PR, so it counts as no answer
FIELDS = "headRefName,headRefOid,number,state,mergedAt,closedAt"
SAFE_BRANCH = re.compile(r"[A-Za-z0-9._/-]+")  # why: other characters could read as search syntax
FULL_SHA = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")


@dataclass(frozen=True)
class PrLists:
    merged: dict[str, list[dict]]
    closed: dict[str, list[dict]]
    opened: frozenset[str]


class PrSearch:
    def __init__(self, main: str, branches, chunk: int = CHUNK, limit: int = LIMIT) -> None:
        wanted = sorted({b for b in branches if b})
        self.wanted, self.limit, self.done = frozenset(wanted), limit, False
        self.answer: PrLists | None = None
        self.procs: list[subprocess.Popen] | None = []
        if not all(SAFE_BRANCH.fullmatch(b) for b in wanted):
            self.procs = None  # why: a name the search could read as syntax; the sweep asks the old way
            return
        try:
            for i in range(0, len(wanted), chunk):
                query = " ".join(f"head:{b}" for b in wanted[i : i + chunk])
                cmd = ["gh", "pr", "list", "--state", "all", "--search", query, "--limit", str(limit), "--json", FIELDS]
                self.procs.append(
                    subprocess.Popen(cmd, cwd=main, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
                )
        except OSError:
            self._stop()

    def _stop(self) -> None:
        for proc in self.procs or []:
            proc.kill()
            proc.wait()
        self.procs = None

    def result(self, timeout: float = GH_TIMEOUT) -> PrLists | None:
        if not self.done:
            self.done, self.answer = True, self._collect(timeout)
            if self.answer is None:
                self._stop()  # why: one bad chunk leaves the others running
        return self.answer

    def _collect(self, timeout: float) -> PrLists | None:
        if self.procs is None:
            return None
        merged: dict[str, list[dict]] = {}
        closed: dict[str, list[dict]] = {}
        opened: set[str] = set()
        deadline = time.monotonic() + timeout
        for proc in self.procs:
            try:
                out, _ = proc.communicate(timeout=max(0.0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                self._stop()
                return None
            try:
                prs = json.loads(out or "[]") if proc.returncode == 0 else None
                if not isinstance(prs, list) or len(prs) >= self.limit:
                    return None
                for pr in prs:
                    name, state = pr["headRefName"], pr["state"]
                    if name not in self.wanted:  # why: head: matches by prefix
                        continue
                    if state == "MERGED":
                        merged.setdefault(name, []).append(pr)
                    elif state == "CLOSED":
                        closed.setdefault(name, []).append(pr)
                    elif state == "OPEN":
                        opened.add(name)
            except (ValueError, KeyError, TypeError):
                return None
        return PrLists(merged, closed, frozenset(opened))


def reachable(main: str, heads, *exclude: str) -> dict[str, bool] | None:
    heads = sorted({h for h in heads if FULL_SHA.fullmatch(h or "")})
    if not heads:
        return {}
    try:
        done = subprocess.run(
            ["git", "-C", main, "rev-list", *heads, "--not", *exclude],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    listed = set(done.stdout.split())  # why: a head the walk lists is not reachable from exclude
    return {h: h not in listed for h in heads}


def warm(main: str, heads: list[str], base: str | None, on_base: dict, on_remote: dict) -> None:
    on_base.update({(main, h, base): on for h, on in ((reachable(main, heads, base) if base else None) or {}).items()})
    on_remote.update({(main, h): on for h, on in (reachable(main, heads, "--remotes") or {}).items()})


def git_dir(path: str) -> str:
    if found := read_git_dir(path):
        return found
    try:
        done = subprocess.run(
            ["git", "-C", path, "rev-parse", "--path-format=absolute", "--git-dir"],
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


# why: each file in a worktree's git dir means an operation is stopped part way; such a worktree is never removed
IN_PROGRESS = ("rebase-merge", "rebase-apply", "BISECT_LOG", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")


def in_progress(path: str) -> bool:
    gitdir = git_dir(path)
    return bool(gitdir) and any(os.path.exists(os.path.join(gitdir, name)) for name in IN_PROGRESS)


def read_git_dir(path: str) -> str | None:
    dot = os.path.join(path, ".git")
    if os.path.isdir(dot):
        return os.path.abspath(dot)
    try:
        with open(dot, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError):
        return None
    if not text.startswith("gitdir: "):
        return None
    target = os.path.normpath(os.path.join(path, text[len("gitdir: ") :].strip()))
    return target if os.path.isabs(target) and os.path.isdir(target) else None
