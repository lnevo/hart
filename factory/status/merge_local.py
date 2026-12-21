"""Merged PRs from local merge commits: wiki/decisions/ADR-040-site-deploys-recorded-current-one-at-a-time.md"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import git_batch
import git_cmd
import github_prs

SUBJECT = re.compile(r"Merge pull request #(\d+) from [^/\s]+/(\S+)")
REMOTE = "origin"
TIMEOUT = 20
SEP, END = "\x1f", "\x1e"


def parse(log: str) -> list[dict[str, Any]]:
    # why: the records `merge_flow.fetch_merged` gave, from `git log --format=%H<US>%ct<US>%s<US>%b<RS>` text
    out = []
    for rec in log.split(END):
        parts = rec.strip("\n").split(SEP)
        m = SUBJECT.fullmatch(parts[2]) if len(parts) == 4 else None
        if m is None:
            continue
        lines = [ln for ln in parts[3].splitlines() if ln.strip()]
        out.append(
            {
                "number": int(m.group(1)),
                "title": lines[0].strip() if lines else "",
                "headRefName": m.group(2),
                "mergedAt": github_prs.stamp(datetime.fromtimestamp(int(parts[1]), UTC)),
                "url": f"https://github.com/{github_prs.REPO_SLUG}/pull/{m.group(1)}",
                "mergeCommit": {"oid": parts[0]},
            }
        )
    return out


def merged(repo: str | Path, ref: str, since: date) -> list[dict[str, Any]] | None:
    # why: PRs merged into `ref` on or after `since` (UTC days); None when git cannot answer
    try:
        reader = git_batch.shared(repo, ref)
        # why: the log of one sha never changes, so the reader keeps it for the next run at the same sha
        log = reader.memo(
            f"merged:{since.isoformat()}",
            lambda: git_cmd.git(
                *("log", "--first-parent", "--merges", f"--since={(since - timedelta(days=1)).isoformat()}"),
                f"--format=%H{SEP}%ct{SEP}%s{SEP}%b{END}",
                reader.sha,
                cwd=reader.repo,
                say=git_cmd.raised,
                timeout=git_batch.TIMEOUT,
                binary=True,
            ).decode("utf-8", "replace"),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return parse(str(log))


def remote_moved(repo: str | Path, ref_name: str = "main", run: Callable[..., Any] = subprocess.run) -> bool:
    # why: whether `git ls-remote origin refs/heads/<name>` shows a commit other than origin/<name> here
    try:
        theirs = run(
            ["git", "-C", str(repo), "ls-remote", REMOTE, f"refs/heads/{ref_name}"],
            capture_output=True,
            text=True,
            check=True,
            timeout=TIMEOUT,
        ).stdout.split()
        ours = run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", f"{REMOTE}/{ref_name}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=TIMEOUT,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(theirs) and theirs[0] != ours


def adopt(local: list[dict[str, Any]], prs: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    # why: a merge commit's message can be edited at merge time; the PR's own title and merge time win when GitHub was read
    known = {
        int(p["number"]): p for p in prs or [] if p.get("state") == "MERGED" and p.get("title") and p.get("mergedAt")
    }
    return [
        {**m, "title": known[m["number"]]["title"], "mergedAt": known[m["number"]]["mergedAt"]}
        if m["number"] in known
        else m
        for m in local
    ]
