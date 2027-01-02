"""The edit guard's in-flight warning, rule R6 (archive/history/wiki/projects/process-reset.md, lane P-L41)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime

CACHE = "hart-inflight.json"
SEEN_DIR = "hart-inflight-seen"
REFRESH_STAMP = "hart-inflight-refresh"
REFRESH_AFTER = 2 * 60  # why: seconds; a list, or a fetch of main (stale_copy.py), this old is read anew at an edit
REFRESH_WAIT = 5  # why: seconds an edit waits for the refresh, which takes about 2; a slower one ends in the background
SCRIPT = os.path.join("factory", "agent", "inflight.py")
VERSION = 1


def git_dirs(top: str) -> tuple[str, str] | None:
    dot = os.path.join(top, ".git")
    if os.path.isdir(dot):
        return dot, dot
    try:
        with open(dot, encoding="utf-8") as fh:
            first = fh.readline().strip()
    except OSError:
        return None
    if not first.startswith("gitdir:"):
        return None
    own = os.path.normpath(os.path.join(top, first[len("gitdir:") :].strip()))
    try:
        with open(os.path.join(own, "commondir"), encoding="utf-8") as fh:
            common = os.path.normpath(os.path.join(own, fh.readline().strip()))
    except OSError:
        common = own
    return own, common


def branch_of(own_git_dir: str) -> str | None:
    for name in (
        "HEAD",  # why: a rebase detaches HEAD; head-name keeps the branch being rebased
        os.path.join("rebase-merge", "head-name"),
        os.path.join("rebase-apply", "head-name"),
    ):
        try:
            with open(os.path.join(own_git_dir, name), encoding="utf-8") as fh:
                head = fh.readline().strip()
        except OSError:
            continue
        head = head[len("ref: ") :] if head.startswith("ref: ") else head
        if head.startswith("refs/heads/"):
            return head[len("refs/heads/") :]
    return None


def load(common: str) -> dict | None:
    try:
        with open(os.path.join(common, CACHE), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != VERSION or not isinstance(data.get("places"), list):
        return None
    return data


def same(a: str, b: str) -> bool:
    return os.path.realpath(a) == os.path.realpath(b)


def others(data: dict, top: str | None, branch: str | None) -> list[dict]:
    out = []
    for place in data["places"]:
        if not isinstance(place, dict) or not isinstance(place.get("files"), list):
            continue
        tree = place.get("worktree")
        if top and isinstance(tree, str) and same(tree, top):
            continue
        if branch and place.get("branch") == branch:
            continue
        out.append(place)
    return out


def label(place: dict) -> str:
    branch = place.get("branch") or "detached"
    what = place.get("what") or ""
    if place.get("pr"):
        return f"PR #{place['pr']} ({branch})" + (f": {what}" if what else "")
    return f"worktree {branch}" + (f" (topic {what})" if what else "")


def when(data: dict) -> str:
    try:
        return datetime.fromisoformat(str(data.get("written"))).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return "an unknown time"


def seen_file(common: str, payload: dict) -> str:
    key = f"{payload.get('session_id') or 'no-session'}/{payload.get('agent_id') or ''}"
    return os.path.join(common, SEEN_DIR, hashlib.sha256(key.encode()).hexdigest()[:20])


def already_named(path: str, rel: str) -> bool:
    try:
        with open(path, encoding="utf-8") as fh:
            return rel in fh.read().splitlines()
    except OSError:
        return False


def remember(path: str, rel: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(rel + "\n")


def recent(path: str) -> bool:
    try:
        return time.time() - os.path.getmtime(path) < REFRESH_AFTER
    except OSError:
        return False


def claim(stamp: str) -> bool:
    """True, with the stamp set, for the one caller per REFRESH_AFTER that does the stamp's job."""
    if recent(stamp):
        return False
    with open(stamp, "w", encoding="utf-8"):
        pass
    return True


def refresh_if_old(top: str, common: str, data: dict | None) -> bool:
    script = os.path.join(top, SCRIPT)
    if not os.path.isfile(script) or (data is not None and recent(os.path.join(common, CACHE))):
        return False
    stamp = os.path.join(common, REFRESH_STAMP)
    if not claim(stamp):
        return False
    try:
        run = subprocess.Popen(
            [sys.executable, script, "refresh", "--quiet"],
            cwd=top,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # why: the edit goes on; a slow refresh outlives the hook
        )
    except OSError:
        os.remove(stamp)  # why: a refresh that never started leaves no stamp, so the next edit tries again
        raise
    try:
        return run.wait(REFRESH_WAIT) == 0
    except subprocess.TimeoutExpired:
        return False


def warning(payload: dict, path: str, top: str | None) -> str | None:
    if not top:
        return None
    dirs = git_dirs(top)
    if dirs is None:
        return None
    own, common = dirs
    rel = os.path.relpath(path, top).replace(os.sep, "/")
    data = load(common)
    try:
        if refresh_if_old(top, common, data):
            data = load(common)
    except OSError:
        pass  # why: a refresh that cannot start leaves the list as it is; the warning below still reads it
    if data is None:
        return None
    holders = [p for p in others(data, top, branch_of(own)) if rel in p["files"]]
    if not holders:
        return None
    seen = seen_file(common, payload)
    if already_named(seen, rel):
        return None
    remember(seen, rel)
    names = "; ".join(label(p) for p in holders)
    return (
        f"In flight elsewhere (R6): {rel} is also changed by {names}. Leave the file and name its owner, or go on "
        f"and say why in your report: whichever ships first lands first, and your make ready merges the other in. "
        f"List from {when(data)}; make inflight shows it all. Said once per file."
    )
