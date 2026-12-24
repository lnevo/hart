#!/usr/bin/env hart-python
"""Closed-unmerged agent branches on origin that no worktree holds, report only; the sweep in wiki/AGENTS_GIT.md."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.files import write_atomic  # noqa: E402
from hartlib.core.paths import cache_dir, main_checkout  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
from git_cmd import git_try  # noqa: E402
from github_prs import PrListError, pr_list  # noqa: E402

GIT_TIMEOUT = 60
CLOSED_TIMEOUT = 60
OPEN_TIMEOUT = 30
PR_LIMIT = 1000
PREFIX = "refs/heads/agent/"
CACHE = "closed-branches.json"
MAX_AGE = timedelta(hours=6)
CHUNK = 200  # why: refs/pull/<N>/head names per ls-remote call, so the command line stays short
KEEP = "commits on no PR ref: keep"
UNFETCHED = "commits not fetched here, not compared: keep"


@dataclass(frozen=True)
class Found:
    branch: str
    number: int
    closed: str
    safe: bool
    why: str = ""


def ok(done: subprocess.CompletedProcess[str] | None) -> bool:
    return done is not None and done.returncode == 0


def closed_by_branch(main: str, limit: int = PR_LIMIT) -> dict[str, list[dict]] | None:
    try:
        prs = pr_list(
            *("--state", "closed", "--search", "is:unmerged", "--limit", str(limit)),
            fields="headRefName,headRefOid,number,closedAt,state",
            cwd=main,
            timeout=CLOSED_TIMEOUT,
        )
    except PrListError:
        return None
    grouped: dict[str, list[dict]] = {}
    try:
        for pr in prs:
            if pr["state"] == "CLOSED":  # why: gh's closed state also lists merged PRs
                grouped.setdefault(pr["headRefName"], []).append(pr)
    except (ValueError, KeyError, TypeError):
        return None
    return grouped


def open_branches(main: str, limit: int = PR_LIMIT) -> frozenset[str] | None:
    # why: the head branch of every open PR, in one call; None when GitHub can't be asked, or when the list is full
    # why: (`limit` PRs), since a branch past the limit may have one
    try:
        prs = pr_list("--state", "open", "--limit", str(limit), fields="headRefName", cwd=main, timeout=OPEN_TIMEOUT)
    except PrListError:
        return None
    if len(prs) >= limit:
        return None
    return frozenset(str(p.get("headRefName", "")) for p in prs if isinstance(p, dict))


def ls_remote(main: str, patterns: list[str]) -> dict[str, str] | None:
    done = git_try("ls-remote", "origin", *patterns, cwd=main, timeout=GIT_TIMEOUT)
    if not ok(done):
        return None
    return {name: oid for oid, _, name in (line.partition("\t") for line in done.stdout.splitlines()) if name}


def remote_heads(main: str) -> dict[str, str] | None:
    refs = ls_remote(main, [f"{PREFIX}*"])
    return None if refs is None else {name.removeprefix("refs/heads/"): oid for name, oid in refs.items()}


def pull_heads(main: str, numbers: Iterable[int]) -> dict[int, str] | None:
    wanted = sorted(set(numbers))
    out: dict[int, str] = {}
    for start in range(0, len(wanted), CHUNK):
        refs = ls_remote(main, [f"refs/pull/{n}/head" for n in wanted[start : start + CHUNK]])
        if refs is None:
            return None
        out.update({int(name.split("/")[2]): oid for name, oid in refs.items()})
    return out


def held_branches(main: str) -> set[str] | None:
    done = git_try("worktree", "list", "--porcelain", cwd=main, timeout=GIT_TIMEOUT)
    if not ok(done):
        return None
    return {line.removeprefix("branch refs/heads/") for line in done.stdout.splitlines() if line.startswith("branch ")}


def candidates(
    heads: dict[str, str], closed: dict[str, list[dict]], live: frozenset[str]
) -> list[tuple[str, str, list[dict]]]:
    return [(b, heads[b], closed[b]) for b in sorted(heads) if closed.get(b) and b not in live]


def has(main: str, oid: str) -> bool:
    return ok(git_try("cat-file", "-e", f"{oid}^{{commit}}", cwd=main, timeout=GIT_TIMEOUT))


def verdict(main: str, head: str, pulls: list[str]) -> tuple[bool, str]:
    # why: GitHub keeps a closed PR's head as refs/pull/<N>/head after its branch is deleted
    if head in pulls:
        return True, ""
    if not pulls:
        return False, KEEP
    if not has(main, head) or not all(has(main, p) for p in pulls):
        return False, UNFETCHED
    for pull in pulls:
        if ok(git_try("merge-base", "--is-ancestor", head, pull, cwd=main, timeout=GIT_TIMEOUT)):
            return True, ""
    return False, KEEP


def scan(main: str) -> list[Found] | str:
    heads = remote_heads(main)
    if heads is None:
        return "origin could not be read"
    closed = closed_by_branch(main)
    if closed is None:
        return "GitHub did not list the closed PRs"
    live = open_branches(main)
    if live is None:
        return "GitHub did not list the open PRs"
    found = candidates(heads, closed, live)
    pulls = pull_heads(main, [pr["number"] for _, _, prs in found for pr in prs])
    if pulls is None:
        return "origin's PR refs could not be read"
    out = []
    for branch, head, prs in found:
        safe, why = verdict(main, head, [pulls[p["number"]] for p in prs if p["number"] in pulls])
        last = max(prs, key=lambda p: p["closedAt"])
        out.append(Found(branch, int(last["number"]), str(last["closedAt"])[:10], safe, why))
    return out


def lines(found: list[Found], held: set[str]) -> list[str]:
    out = []
    for f in found:
        if f.branch not in held:
            tag = f"{f.branch} (PR #{f.number} closed {f.closed})"
            out.append(f"safe to delete: {tag}" if f.safe else f"{f.why}: {tag}")
    return out or ["no closed-unmerged agent branch on origin without a worktree"]


def summary_line(found: list[Found], held: set[str], when: datetime) -> str | None:
    mine = [f for f in found if f.branch not in held]
    if not mine:
        return None
    safe = sum(f.safe for f in mine)
    return (
        f"Closed-PR branches on origin, no worktree: {safe} safe to delete, {len(mine) - safe} kept "
        f"(as of {when:%Y-%m-%d %H:%M}): python3 factory/agent/closed_branches.py"
    )


def save(path: Path, found: list[Found], now: datetime) -> bool:
    # why: every worktree shares the cache; write_atomic gives each run its own temporary file
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps({"at": now.isoformat(), "found": [asdict(f) for f in found]}))
    except OSError:
        return False
    return True


def load(path: Path) -> tuple[datetime, list[Found]] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return datetime.fromisoformat(data["at"]), [Found(**f) for f in data["found"]]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def cached(main: str, path: Path, now: datetime, read: Callable[[str], list[Found] | str] = scan) -> list[str]:
    got = load(path)
    if got is None or now - got[0] > MAX_AGE:
        fresh = read(main)
        if isinstance(fresh, str):
            return [f"Closed-PR branches on origin: not read ({fresh})"]
        save(path, fresh, now)
        got = (now, fresh)
    held = held_branches(main)
    if held is None:
        return ["Closed-PR branches on origin: not read (git worktree list failed)"]
    line = summary_line(got[1], held, got[0])
    return [line] if line else []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--summary", action="store_true", help="one line from the cache, for make orient")
    args = ap.parse_args(argv)
    main_dir = str(main_checkout(hartlib.root.REPO_ROOT))
    path, now = cache_dir(CACHE), datetime.now()
    if args.summary:
        print("\n".join(cached(main_dir, path, now)))
        return 0
    found = scan(main_dir)
    held = held_branches(main_dir)
    if isinstance(found, str) or held is None:
        print(f"closed_branches: {found if isinstance(found, str) else 'git worktree list failed'}", file=sys.stderr)
        return 2
    save(path, found, now)
    print("\n".join(lines(found, held)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
