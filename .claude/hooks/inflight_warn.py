"""The edit guard's in-flight warning, rule R54 (wiki/projects/process-reset.md, lane P-L41)."""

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
REFRESH_AFTER = 15 * 60  # why: seconds; a list this old starts one background refresh
# why: W5 of ADR-044 moved tools/agent to factory/agent; an edit in a worktree from before the move finds the old one
SCRIPTS = (os.path.join("factory", "agent", "inflight.py"), os.path.join("tools", "agent", "inflight.py"))
SCRIPT = SCRIPTS[0]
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


def refresh_if_old(top: str, common: str, data: dict | None, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    script = next((p for p in (os.path.join(top, s) for s in SCRIPTS) if os.path.isfile(p)), "")
    if not script:
        return False
    try:
        age = now - os.path.getmtime(os.path.join(common, CACHE)) if data is not None else REFRESH_AFTER
    except OSError:
        age = REFRESH_AFTER
    stamp = os.path.join(common, REFRESH_STAMP)
    try:
        last = now - os.path.getmtime(stamp)
    except OSError:
        last = REFRESH_AFTER
    if age < REFRESH_AFTER or last < REFRESH_AFTER:
        return False
    with open(stamp, "w", encoding="utf-8"):
        pass
    try:
        subprocess.Popen(
            [sys.executable, script, "refresh", "--quiet"],
            cwd=top,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,  # why: the edit goes on; the refresh outlives the hook
        )
    except OSError:
        os.remove(stamp)  # why: a refresh that never started leaves no stamp, so the next edit tries again
        raise
    return True


def warning(payload: dict, path: str, top: str | None) -> str | None:
    if not top:
        return None
    dirs = git_dirs(top)
    if dirs is None:
        return None
    own, common = dirs
    rel = os.path.relpath(path, top).replace(os.sep, "/")
    claim = claim_note(common, payload, rel)
    data = load(common)
    try:
        refresh_if_old(top, common, data)
    except OSError:
        pass  # why: a refresh that cannot start leaves the list as it is; the warning below still reads it
    if data is None:
        return claim
    holders = [p for p in others(data, top, branch_of(own)) if rel in p["files"]]
    if not holders:
        return claim
    seen = seen_file(common, payload)
    if already_named(seen, rel):
        return claim
    remember(seen, rel)
    names = "; ".join(label(p) for p in holders)
    text = (
        f"In flight elsewhere (R54): {rel} is also changed by {names}. Leave the file and name its owner, or go on "
        f"and say why in your report. List from {when(data)}; make inflight shows it all. Said once per file."
    )
    return f"{claim} {text}" if claim else text


def claim_note(common: str, payload: dict, rel: str) -> str | None:
    # why: a warning, never a block (ML-L2): a claim that cannot be read says nothing
    try:
        import hartlib.root

        hartlib.root.use("factory/agent")
        import holds

        pid = os.environ.get("CLAUDE_PID", "")
        held = holds.holder(rel, int(pid) if pid.isdigit() else 0)
    except (ImportError, OSError, ValueError, TypeError, AttributeError):
        return None
    seen = seen_file(common, payload)
    if held is None or already_named(seen, f"claim:{rel}"):
        return None
    remember(seen, f"claim:{rel}")
    return (
        f"Claimed (ML-L2): {held.describe()}. Ask that session or wait for its make unclaim; "
        f"make claim FILE={rel} once it is free. Said once per file."
    )
