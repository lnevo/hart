"""Lane U-L13 of wiki/projects/ux-eight.md: the portal states that close by rule; the map desc says which."""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any, Protocol

ENDED = ("merged", "done", "failed")
KEEPS = (*ENDED, "review")
TAKEOVER = re.compile(r"\ATakeover-\d{8,14}\Z")
# why: factory/agent/takeover_ship.py names its branch f"{BRANCH_PREFIX}{slug}-{at:{STAMP}}"; a test holds the two equal
TAKEOVER_BRANCH = re.compile(r"\Aagent/claude/takeover-(?P<slug>.+)-\d{8}-\d{6}\Z")
WAITS = re.compile(r"\b(?:waits?|waiting|blocked)\s+(?:on|for)\b", re.I)
SENTENCE = re.compile(r"[^.!?]*[.!?](?=\s|\Z)")
NOT_PROSE = re.compile(r"\s*(?:#|\||-|\*|>|\d+\.|Status:|Lead:|Claimed:|ETA:|Goal:)")
STATUS_REST = re.compile(r"^Status:\s*\w+\s*\((?:\d{4}-\d{2}-\d{2},\s*)?(.+)\)\s*$", re.M)
HEADING = re.compile(r"^##\s", re.M)
NEXT_ITEM = re.compile(r"^##\s+Next\s*\n+\s*(?:\d+\.|-)\s+(.+)$", re.M)
WAITS_CHARS = 200

DEPENDABOT_BRANCH = "dependabot/"
DEPENDABOT_ID = "dependabot"
DEPENDABOT_LANE = "weekly"
DEPENDABOT_PAGE = ".github/dependabot.yml"
DEPENDABOT_WHAT = (
    "Every Monday from 09:00 the hourly housekeeping run lands the Dependabot PRs whose check passed and lists "
    "the rest here: a failed check, or an action bump that needs a review (make dependabot-batch)."
)
BATCH_DAY = 0  # why: datetime.weekday() of Monday, the owner's batch day
BATCH_HOUR = 9


class LaneLike(Protocol):
    id: str
    status: str
    eta: str
    eta_at: str
    blocker: str


class ProjectLike(Protocol):
    status: str
    coordinator: str
    eta: str
    eta_at: str
    lanes: Any
    timeline: Any


def close(p: ProjectLike, open_pr: Collection[str] = ()) -> None:
    to = {"done": "closed", "paused": "paused"}.get(p.status)
    if to is None:
        return
    if p.status == "done":
        p.coordinator, p.eta, p.eta_at = "", "", ""
    shut = set()
    for ln in p.lanes:
        if ln.status not in KEEPS and ln.id not in open_pr:  # why: a blocked lane with an open PR waits for it too
            ln.status, ln.eta, ln.eta_at = to, "", ""
            shut.add(ln.id)
            if to == "closed":
                ln.blocker = ""
    last = {e["lane"]: e for e in p.timeline if e.get("lane")}
    # why: a lane's last row logged queued never ran; its lane shows closed, so its row says closed too
    if to == "closed":
        p.timeline = [
            e | {"status": "closed"}
            if e.get("status") == "queued" and e.get("lane") in shut and last[e["lane"]] is e
            else e
            for e in p.timeline
        ]


def event_lane(lid: str) -> bool:
    return bool(TAKEOVER.match(lid))


def takeover_project(branch: str, pages: Collection[str]) -> str:
    m = TAKEOVER_BRANCH.match(branch)
    return m["slug"] if m and m["slug"] in pages else ""


def first_line(text: str, limit: int = WAITS_CHARS) -> str:
    text = re.sub(r"\s+", " ", text.replace("`", "").replace("**", "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def waits_on(text: str, questions: Sequence[str] = ()) -> str:
    head = HEADING.search(text)  # why: a sentence under a later heading can be an old lane's past state
    for line in text[: head.start() if head else len(text)].splitlines():
        if not line.strip() or NOT_PROSE.match(line):
            continue
        for sentence in SENTENCE.findall(line):
            if WAITS.search(sentence):
                return first_line(sentence)
    if questions:  # why: the page's "Waiting on the owner" list, as summary.owner_questions reads it
        return first_line("Waits on the owner: " + questions[0])
    for pattern, prefix in ((STATUS_REST, ""), (NEXT_ITEM, "Next: ")):
        m = pattern.search(text)
        if m:
            return prefix + first_line(m.group(1))
    return ""


def next_batch(now: datetime) -> datetime:
    # why: now carries a fixed offset; the date sum runs on the local date so a DST change keeps 09:00 local
    local = now.astimezone()
    date = local.date() + timedelta(days=(BATCH_DAY - local.weekday()) % 7)
    day = datetime.combine(date, time(BATCH_HOUR)).astimezone()
    return day if day > now else datetime.combine(date + timedelta(days=7), time(BATCH_HOUR)).astimezone()


def dependabot_prs(prs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        pr for pr in prs if pr.get("state") == "OPEN" and str(pr.get("headRefName", "")).startswith(DEPENDABOT_BRANCH)
    ]


@dataclass
class Batch:
    prs: list[int] = field(default_factory=list)
    eta: str = ""
    eta_at: str = ""
    started: str = ""


def dependabot(prs: list[dict[str, Any]], now: datetime) -> Batch:
    found = sorted(int(pr["number"]) for pr in dependabot_prs(prs))
    due = next_batch(now)
    return Batch(found, f"{due:%a %H:%M}", due.isoformat(timespec="seconds"))


def unowned(open_prs: list[dict[str, Any]], owned: set[int]) -> list[dict[str, Any]]:
    return [pr for pr in open_prs if pr.get("number") not in owned]
