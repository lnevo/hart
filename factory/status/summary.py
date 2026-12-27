#!/usr/bin/env hart-python
"""Lane P-L32 of wiki/projects/process-reset.md: the work page's executive summary."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal, TypedDict

import cards_read
import work_check

SCHEMA = 1
GOAL_CHARS = 220
GOAL_ENOUGH = 60
UNFINISHED = ("running", "blocked", "review", "queued")
LANE_STATES = ("running", "blocked", "review", "queued", "failed", "merged", "done", "closed", "paused")
QUESTION_HEADINGS = re.compile(r"^##+\s+(?:waiting on the owner|questions for the owner|open for the owner)\s*$", re.I)
NOT_PROSE = re.compile(r"(#|-|\||\*|>|Status:|Lead:|Claimed:|ETA:|Goal:)")
BULLET = re.compile(r"^(?:-|\d+\.)\s+")
CHECK_FAILED = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"}
CHECK_PASSED = {"SUCCESS", "NEUTRAL", "SKIPPED"}
# why: check.yml's job "check" is the required status check; another failed check only warns
REQUIRED_CHECK = "check"
Trend = Literal["up", "down", "flat", "first"]
GITHUB_NOTICE_TEXT = (
    "The status portal could not read GitHub: PR and check states here are behind. "
    "Check gh's file login (dashboard skill)."
)


class Card(TypedDict):
    id: str
    title: str
    letter: str
    value: float
    scale: int
    trend: Trend
    before: str
    date: str
    mark: str


class Question(TypedDict):
    project: str
    title: str
    text: str


class Attention(TypedDict):
    kind: Literal["decision", "notice"]
    text: str
    url: str


class Handling(TypedDict):
    kind: Literal["main", "checks", "land", "data"]
    text: str
    url: str


def plain(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)).strip()


def page_field(text: str, name: str) -> str:
    m = re.search(rf"^(?:-\s+)?(?:\*\*)?{name}:(?:\*\*)?\s*(.+)$", text, re.M | re.I)
    return plain(m.group(1)) if m else ""


def first_prose(text: str) -> str:
    head = re.split(r"^## ", text, maxsplit=1, flags=re.M)[0]
    paras = (p.strip() for p in re.split(r"\n\s*\n", head))
    return plain(" ".join(next((p for p in paras if p and not NOT_PROSE.match(p)), "").split()))


def page_goal(text: str) -> str:
    field_goal = page_field(text, "Goal")
    if field_goal:
        return field_goal  # why: a Goal: line is the owner's own words, read whole
    goal = first_prose(text)
    out = ""
    for sentence in re.findall(r".+?(?:[.!?](?=\s|$)|$)", goal):
        out += sentence
        if len(out.strip()) >= GOAL_ENOUGH:
            break
    out = out.strip()
    return out if len(out) <= GOAL_CHARS else out[:GOAL_CHARS].rsplit(" ", 1)[0] + "…"


def owner_questions(text: str) -> list[str]:
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("#"):
            inside = bool(QUESTION_HEADINGS.match(line))
        elif inside and BULLET.match(line):
            out.append(plain(BULLET.sub("", line)))
    return out


def check_word(c: dict[str, Any]) -> str:
    if c.get("__typename") == "StatusContext":
        return str(c.get("state") or "PENDING").upper()
    if str(c.get("status") or "").upper() != "COMPLETED":
        return "PENDING"
    return str(c.get("conclusion") or "").upper()


def check_name(c: dict[str, Any]) -> str:
    return str(c.get("name") or c.get("context") or "")


def checks_state(rollup: list[dict[str, Any]] | None) -> Literal["fail", "pending", "pass", ""]:
    if not rollup:
        return ""
    words = {check_word(c) for c in rollup if check_name(c) == REQUIRED_CHECK}
    if words & CHECK_FAILED:
        return "fail"
    return "pending" if not words or words - CHECK_PASSED else "pass"


def checks_warned(rollup: list[dict[str, Any]] | None) -> list[str]:
    return sorted(
        {
            check_name(c) or "unnamed"
            for c in rollup or []
            if check_name(c) != REQUIRED_CHECK and check_word(c) in CHECK_FAILED
        }
    )


def main_state(main: dict[str, Any] | None) -> dict[str, Any]:
    if not main:
        return {"state": "unknown", "at": "", "url": "", "running": False}
    conclusion = main.get("done_conclusion")
    return {
        "state": "unknown" if conclusion is None else "green" if conclusion == "success" else "red",
        "at": main.get("done_at", ""),
        "url": main.get("done_url", ""),
        "running": main.get("status") != "completed",
    }


def card_grades(scores: dict[str, Any] | None) -> list[Card]:
    out: list[Card] = []
    for cat in (scores or {}).get("categories", []):
        s, scale = cat.get("scores") or [], cat.get("scale")
        if not s or scale not in cards_read.CUTOFFS or "current" not in cat:
            continue
        head = cat["current"]
        now = head["value"]
        # why: a change is counted over at least a day, so a second score the same day is not a trend of its own
        earlier = [x for x in s if x.get("date", "") < head["date"]]
        # why: a change is never worked out between two lines; the first point of a new one is "first"
        before = earlier[-1]["value"] if earlier and earlier[-1]["line"] == head["line"] else None
        d = 0.0 if before is None else round(now - before, 3)
        trend: Trend = "first" if before is None else "up" if d > 0 else "down" if d < 0 else "flat"
        out.append(
            Card(
                id=cat["id"],
                title=cat["title"],
                letter=cards_read.letter(now, scale),
                value=now,
                scale=scale,
                trend=trend,
                before="" if before is None else cards_read.letter(before, scale),
                date=head["date"],
                mark=head["mark"],
            )
        )
    return out


def state_order(state: str) -> tuple[int, str]:
    return (LANE_STATES.index(state) if state in LANE_STATES else len(LANE_STATES), state)


def status_text(finished: int, total: int, blocked: int) -> str:
    # why: total is the started lanes that are not closed plus the page rows nobody started
    if not total:
        return ""
    if finished == total:
        return "Done - closing out"
    return f"{finished}/{total}" + (" \u00b7 waiting" if blocked else "")


def lane_counts(p: dict[str, Any]) -> tuple[int, int]:
    """A project's finished lanes and all it counts: work.py writes both, so every page shows these."""
    states = [ln["status"] for ln in p["lanes"]]
    finished, total = states.count("merged") + states.count("done"), len(states) - states.count("closed")
    if p.get("status") == "done":  # why: the page rows a done project never started are not waited on
        return finished, total
    return finished + p.get("page_done", 0), total + p.get("unstarted", 0)


def merged_today_lanes(p: dict[str, Any], merged_at: dict[int, str], today: str) -> list[str]:
    return [
        ln["id"]
        for ln in p["lanes"]
        if ln["status"] in ("merged", "done") and any(merged_at.get(n, "")[:10] == today for n in ln["prs"])
    ]


def project_line(p: dict[str, Any], merged_at: dict[int, str], today: str) -> dict[str, Any]:
    by_state: dict[str, list[str]] = {}
    for ln in p["lanes"]:
        by_state.setdefault(ln["status"], []).append(ln["id"])
    finished, total = lane_counts(p)
    blocked = len(by_state.get("blocked", []))
    return {
        "id": p["id"],
        "title": p["title"],
        "page": p["page"],
        "finished": finished,
        "total": total,
        "status_text": status_text(finished, total, blocked),
        "goal": p.get("goal", ""),
        "lanes": {k: by_state[k] for k in sorted(by_state, key=state_order)},
        "running": len(by_state.get("running", [])),
        "review": len(by_state.get("review", [])),
        "blocked": len(by_state.get("blocked", [])),
        "merged_today": merged_today_lanes(p, merged_at, today),
    }


def next_eta(projects: list[dict[str, Any]]) -> str:
    return min(
        (ln["eta_at"] for p in projects for ln in p["lanes"] if ln["status"] in UNFINISHED and ln.get("eta_at")),
        default="",
    )


def waiting_on_owner(projects: list[dict[str, Any]]) -> list[Question]:
    return [
        Question(project=p["id"], title=p["title"], text=q)
        for p in projects
        if p["status"] == "running"
        for q in p.get("questions", [])
    ]


def decision_url(did: str) -> str:
    return f"#decision-{did}"


def attention(decisions: list[dict[str, Any]]) -> list[Attention]:
    return [
        Attention(
            kind="decision",
            text=f"{' '.join(filter(None, (d['title'], d.get('lane', ''))))}: {d['text']}",
            url=decision_url(d["id"]),
        )
        for d in decisions
    ]


def handling(work: dict[str, Any], main: dict[str, Any]) -> list[Handling]:
    out: list[Handling] = []
    if work.get("github") is False:  # why: Needs attention holds only owner questions (decision 4, housekeeping-rest)
        out.append(Handling(kind="data", text=GITHUB_NOTICE_TEXT, url=""))
    if main["state"] == "red":
        out.append(Handling(kind="main", text="main's last check run failed", url=main["url"]))
    out.extend(
        Handling(kind="checks", text=f"#{pr['number']} check failed: {pr['title']}", url=pr["url"])
        for pr in work.get("open_prs", [])
        if pr.get("checks") == "fail"
    )
    out.extend(
        Handling(kind="land", text=f"land of #{stop['pr']} stopped: {stop['text']}", url=stop["url"])
        for stop in work.get("lands_stopped", [])
    )
    gaps = work_check.line(work_check.gaps(work))
    if gaps:
        out.append(Handling(kind="data", text=gaps, url=""))
    return out


def build(work: dict[str, Any], scores: dict[str, Any] | None, now: datetime) -> dict[str, Any]:
    today = now.date().isoformat()
    merged_at = {m["number"]: m["at"] for m in work.get("merged", [])}
    lines = [project_line(p, merged_at, today) for p in work.get("projects", []) if p["status"] == "running"]
    main = main_state(work.get("main"))
    decisions = decisions_waiting(work)
    return {
        "schema": SCHEMA,
        "built": now.isoformat(timespec="seconds"),
        "github": work.get("github", False),
        "main": main,
        "cards": card_grades(scores),
        "projects": lines,
        "totals": {
            "running": sum(ln["running"] for ln in lines),
            "review": sum(ln["review"] for ln in lines),
            "blocked": sum(ln["blocked"] for ln in lines),
            # why: work.py counts finished projects' lanes too; an older work.json has no such count
            "merged_today": work.get("merged_today_lanes", sum(len(ln["merged_today"]) for ln in lines)),
        },
        "next_eta": next_eta([p for p in work.get("projects", []) if p["status"] == "running"]),
        "waiting": waiting_on_owner(work.get("projects", [])),
        "decisions": decisions,
        "attention": attention(decisions),
        "handling": handling(work, main),
    }


def decisions_waiting(work: dict[str, Any]) -> list[dict[str, Any]]:
    titles = {p["id"]: p["title"] for p in work.get("projects", [])}
    return [d | {"title": titles.get(d["project"], d["project"])} for d in work.get("decisions", [])]
