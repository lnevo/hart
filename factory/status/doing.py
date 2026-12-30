"""The Projects page's "Who is doing what" rows, one per Claude session of this Mac; and each Engineer's state for make capacity."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import decisions
import engineer
import job_lanes
import job_record
import session_registry
import sessions
import summary
import unowned

Told = tuple[list[Any], dict[str, dict[str, Any]]]
Hides = Callable[[str], bool]
UNSURE = "not sure"
TITLE_MOST = 140
NAMED = "|".join(map(re.escape, engineer.NAMES))
BRIEF = re.compile(rf"JOB (\d+) BRIEF: ({NAMED})")
RESULT = re.compile(r"JOB (\d+) RESULT\b")
NUMBERS = r"(?:S \d+(?:(?:\s*(?:,|&|and\b))+\s*\d+)*| \d+)\b"
ACK = re.compile(rf"(?:(?:{NAMED}): )?(?:ACK (JOB{NUMBERS})|(JOB{NUMBERS})(?: [a-z ]{{1,30}})? ACK\b)")
OPEN_JOBS = re.compile(r"(?:- )?Open jobs:(.*)", re.I)
JOBS = re.compile(rf"\bJOB{NUMBERS}")
PRIVATE = re.compile(
    r"(?<![\w.])/(?:Users|Volumes|home|private|srv|var|tmp|etc|opt|root|mnt)\b|~/|\$\{?HOME\b|\b[A-Z]:\\|\\\\|\S@\S"
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b|(?:[0-9a-f]{0,4}:){4,}[0-9a-f]{0,4}|\b[0-9a-f]{1,4}::",
    re.I,
)
REVIEWED = re.compile(r"^ {0,3}Reviewed:(?![ \t]*(?:pending|not)\b).*\bfindings?\b(?!-)", re.I | re.M)
HIDDEN = re.compile(r"<!--.*?(?:-->|\Z)|<pre\b.*?(?:</pre>|\Z)|^ *```.*?(?:^ *```|\Z)", re.I | re.M | re.S)
CHECKS = {"": "checks not started", "pending": "checks running", "fail": "checks failed"}


@dataclass
class Task:
    job: str
    text: str = ""
    eta: str = ""
    late: bool = False
    blocked: str = ""
    stage: str = ""
    prs: list[int] = field(default_factory=list)


@dataclass
class Result:
    job: str
    text: str = ""
    prs: list[int] = field(default_factory=list)
    at: str = ""


@dataclass
class Row:
    name: str
    kind: str
    state: str = UNSURE
    since: str = ""
    why: str = ""
    jobs: list[Task] = field(default_factory=list)
    result: Result | None = None
    projects: list[str] = field(default_factory=list)
    context: int | None = None
    at: str = ""


@dataclass
class Order:
    """One JOB number on the orders PR, from its newest BRIEF, ACK and RESULT comments."""

    number: int
    owner: str = ""
    briefed: datetime | None = None
    began: datetime | None = None
    acked: datetime | None = None
    posted: datetime | None = None
    done: datetime | None = None

    @property
    def open(self) -> bool:
        last = max((t for t in (self.briefed, self.acked) if t), default=None)
        return last is not None and (self.done is None or last > self.done)

    @property
    def working(self) -> bool:
        return self.open and self.acked is not None and (self.briefed is None or self.acked >= self.briefed)

    @property
    def told(self) -> datetime | None:
        return max((t for t in (self.acked, self.done) if t), default=None)


def moment(text: Any) -> datetime:
    return datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(UTC)


def shown(when: datetime | None) -> str:
    return when.astimezone(engineer.NEW_YORK).isoformat(timespec="seconds") if when else ""


def plain(text: str, hides: Hides) -> str:
    words = " ".join(re.sub(r"[*`]", "", text).split())
    if not words or PRIVATE.search(decisions.without_lan(words)) or hides(words):
        return ""
    return words if len(words) <= TITLE_MOST else words[: TITLE_MOST - 1].rstrip() + "…"


def own(job: Order, line: str) -> None:
    if not job.owner and (named := re.search(NAMED, line)):
        job.owner = named[0]


def orders(comments: Iterable[Any]) -> dict[int, Order]:
    out: dict[int, Order] = {}
    mine = [
        c
        for c in comments
        if isinstance(c, dict)
        and isinstance(c.get("author"), dict)
        and c["author"].get("login") == engineer.OWNER
        and isinstance(c.get("body"), str)
    ]
    for c in sorted(mine, key=lambda c: moment(c["createdAt"])):
        line, at = c["body"].split("\n", 1)[0].strip().lstrip("#* "), moment(c["createdAt"])
        if m := BRIEF.match(line):
            job = out.setdefault(int(m[1]), Order(int(m[1])))
            job.owner, job.briefed = m[2], at
            job.done = job.posted
        elif m := RESULT.match(line):
            job = out.setdefault(int(m[1]), Order(int(m[1])))
            job.posted = at
            job.done = max(at, moment(c.get("updatedAt") or c["createdAt"]))
            own(job, line)
        elif m := ACK.match(line):
            for number in numbers(m[0]):
                job = out.setdefault(number, Order(number))
                if not job.working:
                    job.began = at
                job.acked = at
                own(job, line)
    return out


def noted(notes: str, line: re.Pattern[str]) -> str | None:
    found = [m[1].strip() for s in notes.splitlines() if (m := line.fullmatch(s.strip()))]
    return found[0] if len(found) == 1 else None


def numbers(text: str) -> list[int]:
    return [int(n) for m in JOBS.finditer(text) for n in re.findall(r"\d+", m[0])]


def open_in_notes(notes: str) -> set[int] | None:
    said = noted(notes, OPEN_JOBS)
    if said is None:
        return None
    return set() if re.match(r"none\b", said, re.I) else set(numbers(said)) or None


def engineer_row(name: str, note: dict[str, Any] | None, mine: list[Order]) -> Row:
    row = Row(name, "engineer")
    going = sorted((j for j in mine if j.open), key=lambda j: j.number)
    row.jobs = [Task(f"JOB {j.number}") for j in going]
    if note is None or not isinstance(note["body"], str):
        row.why = "its notes were not read"
        return row
    written = moment(note["updatedAt"])
    said = open_in_notes(note["body"])
    if said is None:
        row.why = 'its notes have no clear "Open jobs" line'
        return row
    unlike = {j.number for j in mine if j.told and j.told <= written and j.working != (j.number in said)}
    if unlike := unlike | (said - {j.number for j in mine}):
        row.why = "its notes and the comments differ on " + ", ".join(f"JOB {n}" for n in sorted(unlike))
        return row
    if any(j.working for j in going):
        row.state = "busy"
        row.since = shown(min(j.began for j in going if j.working and j.began))
    elif going:
        row.state, row.why = "ordered", "no ACK yet"
        row.since = shown(min(j.briefed for j in going if j.briefed))
    else:
        row.state, row.since = "idle", shown(max((j.posted for j in mine if j.posted), default=None))
    return row


def engineers(told: Told) -> list[Row]:
    comments, notes = told
    jobs = orders(comments).values()
    return [engineer_row(n, notes.get(n), [j for j in jobs if j.owner == n]) for n in engineer.NAMES]


def registry(folder: Path | None = None) -> list[dict[str, Any]]:
    out = []
    for s in session_registry.sessions(folder) or ():
        stamp = s.entry.get("statusUpdatedAt")
        try:
            since = datetime.fromtimestamp(stamp / 1000, UTC) if isinstance(stamp, int) else None
        except (OSError, ValueError, OverflowError):
            continue
        if s.id and session_registry.alive(s.pid):
            out.append({"pid": s.pid, "session": s.id, "status": s.entry.get("status"), "since": since})
    return out


def stage(pr: dict[str, Any] | None) -> str:
    """Where an open PR stands: held or in conflict, its checks, then whether its description records a review."""
    if pr is None:
        return "PR not read"
    if any(label.get("name") == "hold" for label in pr.get("labels") or []):
        return "on hold"
    if pr.get("mergeable") == "CONFLICTING":
        return "conflicts with main"
    checks = CHECKS.get(summary.checks_state(pr.get("statusCheckRollup")))
    reviewed = REVIEWED.search(HIDDEN.sub("", str(pr.get("body") or "")))
    return checks or ("waiting to land" if reviewed else "checks passed")


def helper(job: dict[str, Any], prs: dict[int, dict[str, Any]], now: datetime, hides: Hides) -> Task:
    lane = "" if job["project"] == unowned.ID else f"{job['project']} {job['lane']}"
    due = job_record.local(job["due"])
    text = plain(str(prs.get(job["pr"], {}).get("title") or job["title"]), hides)
    blocked = str(job["blocked_on"].get("kind") or "")
    at = stage(prs.get(job["pr"])) if job["pr"] and not blocked else ""
    late = due < now and not blocked and not job["pr"]
    return Task(plain(lane, hides), text, shown(due), late, blocked, at, [job["pr"]] if job["pr"] else [])


def mac(
    entries: list[dict[str, Any]],
    read: list[dict[str, Any]],
    jobs: job_lanes.Jobs,
    prs: list[dict[str, Any]],
    now: datetime,
    hides: Hides,
) -> list[Row]:
    pids = jobs.live if isinstance(jobs.live, dict) else {}
    by_number = {p["number"]: p for p in prs}
    records, rows = job_record.with_prs(jobs.rows, prs), []
    for e in entries:
        ids = {e["session"], *(i for i, pid in pids.items() if pid == e["pid"])}
        got = next((r for r in read if r["session"] in ids), {})
        name = next((jobs.names[i] for i in (e["session"], *sorted(ids)) if i in jobs.names), "")
        row = Row(plain(name, hides) or sessions.UNTITLED, "mac", projects=got.get("projects", []))
        row.context, row.at = got.get("context"), got.get("at", "")
        if e["status"] in ("busy", "idle", "shell"):  # why: shell is a turn over with a command still running
            row.state, row.since = "idle" if e["status"] == "idle" else "busy", shown(e["since"])
        elif e["status"] == "waiting":
            row.state, row.since, row.why = "waiting", shown(e["since"]), "for an answer in its window"
        else:
            row.why = "the session gives no busy or idle status"
        its = [j for j in records if j["who"].get("session") in ids]
        row.jobs = [
            helper(j, by_number, now, hides)
            for j in its
            if j["state"] in job_record.OPEN
            and job_record.condition(j, (), jobs.places, now) != "lost"
            and (j["pr"] or j["blocked_on"] or now - job_record.local(j["due"]) < job_record.IDLE_END)
        ]
        merged = [(job_record.local(j["ended"]), j) for j in its if j["state"] == "merged" and j["pr"] and j["ended"]]
        if merged:
            at, last = max(merged, key=lambda m: m[0])
            done = helper(last, by_number, now, hides)
            row.result = Result(done.job, done.text, done.prs, at=shown(at))
        rows.append(row)
    return sorted(rows, key=lambda r: r.name.casefold())


def as_json(rows: list[Row]) -> list[dict[str, Any]]:
    return [asdict(r) for r in rows]
