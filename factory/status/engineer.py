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

OWNER, REPO = github_prs.REPO_SLUG.split("/")  # why: the PR is public; a comment from any other login is not read
NAMES = ("Cloud Engineer 1", "Cloud Engineer 2", "Cloud Engineer 3", "Windows Engineer")
WINDOW = timedelta(hours=24)  # why: an idle session's context does not change, so its last reading stays for a day
TIMEOUT = 20
NEW_YORK = ZoneInfo("America/New_York")
ZONES = {"UTC": UTC, "EST": timezone(timedelta(hours=-5)), "EDT": timezone(timedelta(hours=-4))}
# why: "Context: 52% at 2026-12-19 12:40 EST, Cloud Engineer 2", then optionally ", model claude-opus-5"
LINE = re.compile(
    r"Context: (100|[1-9]?[0-9])% at (20[0-9]{2}-[0-9]{2}-[0-9]{2}) ([0-9]{2}:[0-9]{2}) (UTC|EST|EDT), "
    rf"({'|'.join(map(re.escape, NAMES))})(?:, model ([A-Za-z0-9][A-Za-z0-9.-]{{0,39}}))?"
)
MODEL_ID = re.compile(r"claude-([a-z]+)-(\d+)[-.](\d{1,2})(?!\d)")
# why: each Engineer's notes on its own branch, and its comment on PR #2780 until the notes have done a full round
NOTES = (
    '{target{... on Commit{history(first:1,path:"NOTES.md"){nodes{committedDate}}'
    'file(path:"NOTES.md"){object{... on Blob{text}}}}}}'
)
QUERY = (
    f'query=query($after:String){{repository(owner:"{OWNER}",name:"{REPO}"){{pullRequest(number:2780){{'
    "comments(first:100,after:$after,orderBy:{field:UPDATED_AT,direction:DESC})"
    "{pageInfo{hasNextPage endCursor} nodes{author{login} body createdAt updatedAt url}}}"
    + "".join(
        f' n{i}:ref(qualifiedName:"refs/heads/agent/cloud/notes-{name.lower().replace(" ", "-")}"){NOTES}'
        for i, name in enumerate(NAMES)
    )
    + "}}"
)


def reading(comment: Any, now: datetime) -> tuple[datetime, dict[str, Any]] | None:
    if not isinstance(comment, dict) or not isinstance(author := comment.get("author"), dict):
        return None
    body = comment.get("body")
    if author.get("login") != OWNER or not isinstance(body, str):
        return None
    m = LINE.fullmatch(body.split("\n", 1)[0].removesuffix("\r"))
    if not m:
        return None
    try:
        when = datetime.fromisoformat(f"{m[2]}T{m[3]}").replace(tzinfo=ZONES[m[4]])
    except ValueError:
        return None
    # why: EST in summer or EDT in winter is a wrong time, not a reading
    if when > now or now - when > WINDOW or (m[4] != "UTC" and when.astimezone(NEW_YORK).tzname() != m[4]):
        return None
    return when, {
        "session": m[5].lower().replace(" ", "-"),
        "name": m[5],
        "model": f"{got[1].title()} {got[2]}.{got[3]}" if (got := MODEL_ID.match(m[6] or "")) else m[6] or "",
        "projects": [],
        "context": int(m[1]),
        "at": when.astimezone(NEW_YORK).isoformat(),
    }


def rows(comments: list[Any], now: datetime) -> list[dict[str, Any]]:
    newest: dict[str, tuple[datetime, dict[str, Any]]] = {}
    for comment in comments:
        got = reading(comment, now)
        if got and (got[1]["name"] not in newest or got[0] >= newest[got[1]["name"]][0]):
            newest[got[1]["name"]] = got
    return [newest[name][1] for name in NAMES if name in newest]


def ask(
    now: datetime, real: Run | None = None, every: bool = False
) -> tuple[list[Any], dict[str, dict[str, Any]]] | None:
    # why: the PR's comments changed in the window, or every one, and by name each notes file in a comment's shape;
    # None when any page was not read
    def alone(cmd: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
        # why: these rows are extra; their late or offline answer must not mark GitHub down for the build's other reads
        try:
            done = (real or subprocess.run)(cmd, **kw)
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(cmd, 1, "", "")
        return subprocess.CompletedProcess(cmd, done.returncode, done.stdout, "")

    comments: list[Any] = []
    after: list[str] = []
    oldest = github_prs.stamp(now - WINDOW)
    try:
        while True:
            cmd = ["gh", "api", "graphql", "-f", QUERY, *after]
            done = gh_gate.run(cmd, real=alone, capture_output=True, text=True, check=False, timeout=TIMEOUT)
            if done.returncode != 0:
                return None
            repo = json.loads(done.stdout)["data"]["repository"]
            page = repo["pullRequest"]["comments"]
            comments += page["nodes"]
            if not page["pageInfo"]["hasNextPage"] or (not every and comments[-1]["updatedAt"] < oldest):
                break
            after = ["-f", f"after={page['pageInfo']['endCursor']}"]
        notes = {}
        for i, name in enumerate(NAMES):
            if (ref := repo.get(f"n{i}")) and (file := ref["target"]["file"]):
                at, text = ref["target"]["history"]["nodes"][0]["committedDate"], file["object"]["text"]
                notes[name] = {"author": {"login": OWNER}, "body": text, "updatedAt": at}
        return comments, notes
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError, LookupError, TypeError, AttributeError):
        return None


def tell(now: datetime, real: Run | None = None) -> tuple[list[Any], dict[str, dict[str, Any]]] | None:
    if (got := ask(now, real)) is None:
        # why: fixed words only; the answer and gh's error may hold text from a public PR
        print("work: crew notes not read", file=sys.stderr)
    return got


def read(now: datetime, real: Run | None = None) -> list[dict[str, Any]]:
    return crew(tell(now, real), now)


def crew(got: tuple[list[Any], dict[str, dict[str, Any]]] | None, now: datetime) -> list[dict[str, Any]]:
    return rows([*got[0], *got[1].values()], now) if got else []
