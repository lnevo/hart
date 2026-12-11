"""make land's mixing rule (wiki/projects/process-reset.md, P-L35): a PR that carries another open PR's commit."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable, Collection
from typing import Any

import hartlib.root

# why: gh pr list --json commits asks for each commit's authors and GitHub refuses it past about 30 PRs (node limit)
QUERY = (
    "query($owner:String!,$name:String!){repository(owner:$owner,name:$name){pullRequests(states:OPEN,first:100)"
    "{nodes{number author{login} commits(first:250){nodes{commit{oid messageHeadline}}}}}}}"
)
JQ = ".data.repository.pullRequests.nodes | map({number, author, commits: [.commits.nodes[].commit]})"
LIST = [*"api graphql -F owner={owner} -F name={repo} -f".split(), f"query={QUERY}", "--jq", JQ]
GIT_TIMEOUT = 60
FROM_MAIN = re.compile(r"^Merge (?:remote-tracking )?branch '(?:origin/)?main'|^Merge origin/main\b")


def commits(pr: dict[str, Any]) -> dict[str, str]:
    found: dict[str, str] = {}
    for c in pr.get("commits") or []:
        if not isinstance(c, dict):
            raise ValueError(f"PR #{pr.get('number')}: a commit gh listed is not an object: {c!r}")
        oid, line = str(c.get("oid") or ""), str(c.get("messageHeadline") or "")
        if oid and not FROM_MAIN.search(line):
            found[oid] = line
    return found


def run_git(args: list[str]) -> int:
    try:
        done = subprocess.run(
            ["git", *args], cwd=hartlib.root.REPO_ROOT, capture_output=True, text=True, timeout=GIT_TIMEOUT
        )
    except (OSError, subprocess.SubprocessError):
        return -1
    return done.returncode


def warn(line: str) -> None:
    print(f"WARNING: {line}", file=sys.stderr, flush=True)


def on_main(oids: Collection[str], git: Callable[[list[str]], int], say: Callable[[str], None]) -> set[str]:
    if not oids:
        return set()
    # why: without a fresh origin/main nothing is dropped, so a really mixed PR still stops
    if git(["fetch", "--quiet", "origin", "main"]) != 0:
        say("git fetch origin main failed: commits already on main count toward the mixing rule this time")
        return set()
    found: set[str] = set()
    for oid in oids:
        if git(["cat-file", "-e", f"{oid}^{{commit}}"]) != 0:
            continue  # why: origin/main was just fetched, so a commit this clone lacks is not on main
        code = git(["merge-base", "--is-ancestor", oid, "origin/main"])
        if code == 0:
            found.add(oid)
        elif code != 1:
            say(f"git could not tell whether {oid[:12]} is on main (exit {code}): it counts toward the mixing rule")
    return found


def mixed(
    number: int,
    listing: str,
    bots: Collection[str],
    git: Callable[[list[str]], int] | None = None,
    say: Callable[[str], None] = warn,
) -> list[str]:
    try:
        prs = [p for p in json.loads(listing) if isinstance(p, dict)]
    except (ValueError, TypeError) as exc:
        raise ValueError(f"gh pr list gave no PR list: {exc}") from exc
    own = next((p for p in prs if p.get("number") == number), None)
    if own is None:
        raise ValueError(f"gh pr list does not list PR #{number} among the open PRs")
    mine = commits(own)
    shared: list[tuple[str, str, Any]] = []
    for other in prs:
        author = other.get("author")
        if other is own or (isinstance(author, dict) and author.get("login") in bots):
            continue
        shared += [(oid, line, other.get("number")) for oid, line in commits(other).items() if oid in mine]
    # why: a PR with a stale base still lists commits already on main; those carry no other PR's work
    landed = on_main({oid for oid, _, _ in shared}, git or run_git, say)
    return [f"{oid[:12]} {line} (also on PR #{n})" for oid, line, n in shared if oid not in landed]
