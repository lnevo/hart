# why: the merge steps of make sync-main: start, continue and abort, with uncommitted work kept

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

from ship_base import ShipError, git, paths, say

NEXT = "run make sync-main, edit the files it lists, run make sync-main CONTINUE=1, then run make ready again"
MARKERS = re.compile(r"^(<{7}|>{7})( |$)|^\|{7} \S", re.M)
NAMED = re.compile(r"^(?:\t| {2})(\S.*)$", re.M)


def record_file(repo: Path) -> Path:
    return Path(git(repo, "rev-parse", "--absolute-git-dir")) / "hart-sync-main2.json"


def read_record(repo: Path) -> dict:
    try:
        return json.loads(record_file(repo).read_text())
    except (OSError, ValueError):
        return {}


def staged(repo: Path) -> list[str]:
    return paths(repo, "diff", "--cached", "--name-only", "--no-renames", "HEAD")


def digests(repo: Path, files: list[str]) -> dict[str, str | None]:
    return {f: hashlib.sha256((repo / f).read_bytes()).hexdigest() if (repo / f).is_file() else None for f in files}


def unresolved(repo: Path, found: list[str], keep: tuple[str, ...]) -> list[str]:
    record = read_record(repo)
    before = record.get("conflicts", record)
    now = digests(repo, found)
    marked = [f for f in found if (repo / f).is_file() and MARKERS.search((repo / f).read_text(errors="replace"))]
    same = [f for f in found if f not in marked and f not in keep and (f not in before or before[f] == now[f])]
    return [f"{f}: conflict markers are still in it" for f in marked] + [
        f"{f}: unchanged since the merge stopped; edit or delete it, or pass KEEP={f} once it is right as it is"
        for f in same
    ]


def abort_merge(repo: Path, branch: str) -> int:
    record = read_record(repo)
    if record.get("theirs") == git(repo, "rev-parse", "MERGE_HEAD"):
        if own := sorted(set(staged(repo)) - set(record["merged"])):
            git(repo, "--literal-pathspecs", "reset", "-q", "--", *own)
    git(repo, "merge", "--abort")
    say(f"merge aborted; {branch} is back at {git(repo, 'rev-parse', 'HEAD')}")
    return 0


def continue_merge(repo: Path, branch: str, keep: tuple[str, ...]) -> int:
    found = paths(repo, "diff", "--name-only", "--diff-filter=U")
    if left := unresolved(repo, found, keep):
        say("not resolved, so nothing was staged:\n  " + "\n  ".join(left))
        return 1
    for f in found:
        git(repo, *(("add", "--", f) if (repo / f).exists() else ("rm", "-q", "--cached", "--", f)))
    git(repo, "commit", "--no-edit", "-q")
    say(f"merge committed on {branch}: {git(repo, 'rev-parse', 'HEAD')}")
    return 0


def start_merge(repo: Path, head: str, branch: str) -> int:
    upstream = f"origin/{head}"
    git(repo, "fetch", "-q", "origin", f"+refs/heads/{head}:refs/remotes/{upstream}")
    done = subprocess.run(["git", "merge", "--no-edit", upstream], cwd=repo, capture_output=True, text=True)
    if done.returncode == 0:
        say(f"merged {upstream} into {branch}: {git(repo, 'rev-parse', 'HEAD')}")
        return 0
    if found := paths(repo, "diff", "--name-only", "--diff-filter=U"):
        theirs = git(repo, "rev-parse", "MERGE_HEAD")
        record = {"conflicts": digests(repo, found), "merged": staged(repo), "theirs": theirs}
        record_file(repo).write_text(json.dumps(record))
        say(f"merge of {upstream} stopped on {len(found)} conflicted file(s):\n  " + "\n  ".join(found))
        say("edit them, then run make sync-main CONTINUE=1 (or ABORT=1 to give up the merge)")
        return 1
    subprocess.run(["git", "merge", "--abort"], cwd=repo, capture_output=True)
    text = (done.stdout + done.stderr).strip()
    if "would be overwritten by merge" in text and (names := NAMED.findall(text)):
        raise ShipError(
            f"git refused to merge {upstream} over uncommitted work, and nothing changed; commit these files, or set "
            f"them aside with git stash push -u -- <files>, then run make sync-main again:\n  " + "\n  ".join(names)
        )
    raise ShipError(f"git merge {upstream} failed:\n{text}")
