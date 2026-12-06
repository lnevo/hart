"""make land's mixing rule (wiki/projects/process-reset.md, P-L35): a PR that carries another open PR's commit."""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from typing import Any

# why: gh pr list --json commits asks for each commit's authors and GitHub refuses it past about 30 PRs (node limit)
QUERY = (
    "query($owner:String!,$name:String!){repository(owner:$owner,name:$name){pullRequests(states:OPEN,first:100)"
    "{nodes{number author{login} commits(first:250){nodes{commit{oid messageHeadline}}}}}}}"
)
LIST = [
    "api",
    "graphql",
    "-F",
    "owner={owner}",
    "-F",
    "name={repo}",
    "-f",
    f"query={QUERY}",
    "--jq",
    ".data.repository.pullRequests.nodes | map({number, author, commits: [.commits.nodes[].commit]})",
]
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


def mixed(number: int, listing: str, bots: Collection[str]) -> list[str]:
    try:
        prs = [p for p in json.loads(listing) if isinstance(p, dict)]
    except (ValueError, TypeError) as exc:
        raise ValueError(f"gh pr list gave no PR list: {exc}") from exc
    own = next((p for p in prs if p.get("number") == number), None)
    if own is None:
        raise ValueError(f"gh pr list does not list PR #{number} among the open PRs")
    mine = commits(own)
    found: list[str] = []
    for other in prs:
        author = other.get("author")
        if other is own or (isinstance(author, dict) and author.get("login") in bots):
            continue
        found += [
            f"{oid[:12]} {line} (also on PR #{other.get('number')})"
            for oid, line in commits(other).items()
            if oid in mine
        ]
    return found
