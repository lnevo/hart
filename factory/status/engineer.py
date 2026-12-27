from __future__ import annotations

import json
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import gh_gate
import github_prs
from work_model import Run

PR = 2780  # why: each crew session keeps one comment of its own on this PR and edits it
OWNER = github_prs.REPO_SLUG.split("/")[0]  # why: the PR is public; a comment from any other login is not read
NAMES = ("Cloud Engineer 1", "Cloud Engineer 2", "Cloud Engineer 3", "Windows Engineer")
# why: a number shows for 2 h (as sessions.STALE); comments are asked for over 6 h, so a quiet session keeps its row
# without a number until then. 6, not more: #2780 had 66 changed comments in 6 h and 106 in 8, and one call takes 100
STALE = timedelta(hours=2)
WINDOW = timedelta(hours=6)
PAGE = 100  # why: the most GitHub gives in one call; the oldest come first, so the long-lived crew comments lead
TIMEOUT = 20
NEW_YORK = ZoneInfo("America/New_York")
ZONES = {"UTC": UTC, "EST": timezone(timedelta(hours=-5)), "EDT": timezone(timedelta(hours=-4))}
# why: "Context: 52% at 2026-12-19 12:40 EST, Cloud Engineer 2", then optionally ", model claude-opus-5"
LINE = re.compile(
    r"Context: (100|[1-9]?[0-9])% at (20[0-9]{2}-[0-9]{2}-[0-9]{2}) ([0-9]{2}:[0-9]{2}) (UTC|EST|EDT), "
    rf"({'|'.join(map(re.escape, NAMES))})(?:, model ([A-Za-z0-9][A-Za-z0-9.-]{{0,39}}))?"
)
MODEL_ID = re.compile(r"claude-([a-z]+)-(\d+)[-.](\d{1,2})(?!\d)")


def reading(comment: Any, now: datetime) -> tuple[datetime, dict[str, Any]] | None:
    if not isinstance(comment, dict) or not isinstance(user := comment.get("user"), dict):
        return None
    body = comment.get("body")
    if user.get("login") != OWNER or not isinstance(body, str):
        return None
    m = LINE.fullmatch(body.split("\n", 1)[0].removesuffix("\r"))
    if not m:
        return None
    try:
        when = datetime.fromisoformat(f"{m[2]}T{m[3]}").replace(tzinfo=ZONES[m[4]])
    except ValueError:
        return None
    # why: EST in summer or EDT in winter is a wrong time, not a reading
    if when > now or (m[4] != "UTC" and when.astimezone(NEW_YORK).tzname() != m[4]):
        return None
    return when, {
        "session": m[5].lower().replace(" ", "-"),
        "name": m[5],
        "model": f"{got[1].title()} {got[2]}.{got[3]}" if (got := MODEL_ID.match(m[6] or "")) else m[6] or "",
        "projects": [],
        "context": int(m[1]) if now - when <= STALE else None,  # why: a stale reading keeps the row with no number
        "at": when.astimezone(NEW_YORK).isoformat(),
    }


def rows(comments: Any, now: datetime) -> list[dict[str, Any]]:
    newest: dict[str, tuple[datetime, dict[str, Any]]] = {}
    for comment in comments if isinstance(comments, list) else ():
        got = reading(comment, now)
        if got and (got[1]["name"] not in newest or got[0] >= newest[got[1]["name"]][0]):
            newest[got[1]["name"]] = got
    return [newest[name][1] for name in NAMES if name in newest]


def read(now: datetime, real: Run | None = None) -> list[dict[str, Any]]:
    def alone(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        # why: these rows are extra; their late or offline answer must not mark GitHub down for the build's other reads
        try:
            done = (real or subprocess.run)(cmd, **kw)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(cmd, 1, "", "")
        return subprocess.CompletedProcess(cmd, done.returncode, done.stdout, "")

    query = f"since={github_prs.stamp(now - WINDOW)}&per_page={PAGE}"
    try:
        done = gh_gate.run(
            ["gh", "api", f"repos/{github_prs.REPO_SLUG}/issues/{PR}/comments?{query}"],
            real=alone,
            capture_output=True,
            text=True,
            check=False,
            timeout=TIMEOUT,
        )
        comments = json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        comments = None
    if not isinstance(comments, list):
        # why: fixed words only; the answer and gh's error may hold text from a public PR
        print("work: crew comments not read", file=sys.stderr)
        return []
    if len(comments) >= PAGE:
        print(f"work: {PAGE} crew comments read, newer ones may be missing", file=sys.stderr)
    return rows(comments, now)
