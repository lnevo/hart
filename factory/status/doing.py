"""The rows of the Projects page's "Who is doing what" table: each Engineer, then each Claude session of this Mac."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import engineer
import github_prs
import job_lanes
import job_record
import session_registry
import sessions
import summary
import unowned

Told = tuple[list[Any], dict[str, dict[str, Any]]]
Hides = Callable[[str], bool]
UNSURE = "not sure"
TITLE_MOST, PRS_MOST = 140, 4
ORDERS_PR = 2780
NAMED = "|".join(map(re.escape, engineer.NAMES))
BRIEF = re.compile(rf"JOB (\d+) BRIEF: ({NAMED})\s*(?::\s*(.+)|\((.+)\))?")
RESULT = re.compile(r"JOB (\d+) RESULT\b")
NUMBERS = r"(?:S \d+(?:(?:\s*(?:,|&|and\b))+\s*\d+)*| \d+)\b"
ACK = re.compile(rf"(?:(?:{NAMED}): )?(?:ACK (JOB{NUMBERS})|(JOB{NUMBERS})(?: [a-z ]{{1,30}})? ACK\b)")
HEAD_SHA = re.compile(r",? head [0-9a-f]{7,40}\b")
OPEN_JOBS = re.compile(r"(?:- )?Open jobs:(.*)", re.I)
LATEST = re.compile(r"(?:- )?Latest result:(.*)", re.I)
JOBS = re.compile(rf"\bJOB{NUMBERS}")
OWN_PR = re.compile(r"(?:^|[.;] )Draft(?: PRs?)? #(\d{2,6})\b", re.M)
NOTED_PR = re.compile(r"#(\d{2,6})\b")
SENTENCE_END = re.compile(r"\.\s|\bJOBS? (\d+)")
ETA = re.compile(r"(?<!\bno )\bETAs?\b|\bpush by\b", re.I)
ETA_END = re.compile(r"\n\s*\n|\.(?:\s|$)|\bCrew report\b|\b(?:started|began)\b", re.I)
CLOCK = re.compile(r"(?:\b(20\d\d-\d\d-\d\d) )?\b([01]\d|2[0-3]):([0-5]\d)\b(?: (UTC)\b)?")
LENGTH = re.compile(r"\b(?:(\d{1,3}(?:\.\d+)?) hours?\b(?:,? (?:and )?)?)?(?:\b(\d{1,3}(?:\.\d+)?) minutes?\b)?")
PRIVATE = re.compile(
    r"(?<![\w.])/(?:Users|Volumes|home|private|srv|var|tmp|etc|opt|root|mnt)\b|~/|\$\{?HOME\b|\b[A-Z]:\\|\\\\|\S@\S"
    r"|\b\d{1,3}(?:\.\d{1,3}){3}\b|(?:[0-9a-f]{0,4}:){4,}[0-9a-f]{0,4}|\b[0-9a-f]{1,4}::",
    re.I,
)
REVIEWED = re.compile(r"^ {0,3}Reviewed:(?![ \t]*(?:pending|not)\b).*\bfindings?\b(?!-)", re.I | re.M)
HIDDEN = re.compile(r"<!--.*?(?:-->|\Z)|<pre\b.*?(?:</pre>|\Z)|^ *```.*?(?:^ *```|\Z)", re.I | re.M | re.S)
CHECKS = {"": "checks not started", "pending": "checks running", "fail": "checks failed"}
COMMENT_URL = re.compile(rf"https://github\.com/{re.escape(github_prs.REPO_SLUG)}/pull/{ORDERS_PR}#issuecomment-\d+")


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
    url: str = ""
    at: str = ""
    why: str = ""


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
    title: str = ""
    again: str = ""
    briefed: datetime | None = None
    began: datetime | None = None
    acked: datetime | None = None
    ack: str = ""
    posted: datetime | None = None
    done: datetime | None = None
    result: dict[str, Any] = field(default_factory=dict)
    result_of: tuple[str, str] = ("", "")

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
    if not words or PRIVATE.search(words) or hides(words):
        return ""
    return words if len(words) <= TITLE_MOST else words[: TITLE_MOST - 1].rstrip() + "…"


def eta(ack: str, at: datetime) -> datetime | None:
    """The last time an ACK gives after the word ETA: a job of several parts ends with its last one."""
    if not (start := ETA.search(ack)):
        return None
    said = ETA_END.split(ack[start.end() :], maxsplit=1)[0]
    here, found = at.astimezone(engineer.NEW_YORK), []
    for day, hour, minute, zone in CLOCK.findall(said):
        base = at if zone else here
        when = base.replace(hour=int(hour), minute=int(minute), second=0, microsecond=0)
        if day:
            try:
                when = datetime.fromisoformat(f"{day}T{hour}:{minute}").replace(tzinfo=base.tzinfo)
            except ValueError:
                continue
        elif when < base - timedelta(hours=1):
            when += timedelta(days=1)
        found.append(when)
    if not found:
        lengths = [(float(h or 0), float(m or 0)) for h, m in LENGTH.findall(said) if h or m]
        found = [at + timedelta(hours=h, minutes=m) for h, m in lengths]
    return max(found, default=None)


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
            job.title, job.again = m[3] or job.title, HEAD_SHA.sub("", m[4] or "")
            job.done = job.posted
        elif m := RESULT.match(line):
            job = out.setdefault(int(m[1]), Order(int(m[1])))
            job.posted, job.result, job.result_of = at, c, (job.title, job.again)
            job.done = max(at, moment(c.get("updatedAt") or c["createdAt"]))
            own(job, line)
        elif m := ACK.match(line):
            for number in numbers(m[0]):
                job = out.setdefault(number, Order(number))
                if not job.working:
                    job.began = at
                job.acked, job.ack = at, c["body"]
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


def pulls(pattern: re.Pattern[str], text: str) -> list[int]:
    found = dict.fromkeys(map(int, pattern.findall(text)))
    return [n for n in found if n != ORDERS_PR][:PRS_MOST]


def latest_in_notes(notes: str) -> tuple[int, list[int]] | None:
    said = noted(notes, LATEST) or ""
    if not (first := JOBS.match(said)):
        return None
    number, rest = numbers(first[0])[0], said[first.end() :]
    end = next((m.start() for m in SENTENCE_END.finditer(rest) if m[1] is None or int(m[1]) != number), len(rest))
    return number, pulls(NOTED_PR, rest[:end])


def heading(words: tuple[str, str], hides: Hides) -> str:
    title, again = (plain(w, hides) for w in words)
    return f"{title} ({again})" if title and again else title or again


def last_result(mine: list[Order], notes: str, written: datetime, hides: Hides) -> Result | None:
    said = latest_in_notes(notes)
    posted = [(j.posted, j) for j in mine if j.posted]
    if not posted:
        return Result(f"JOB {said[0]}", prs=said[1], why="from its notes only") if said else None
    at, done = max(posted, key=lambda p: p[0])
    url = str(done.result.get("url") or "")
    prs = pulls(OWN_PR, done.result["body"])
    out = Result(f"JOB {done.number}", heading(done.result_of, hides), prs, "", shown(at))
    if COMMENT_URL.fullmatch(url):
        out.url = url
    if said and said[0] == done.number:
        out.prs = said[1] or prs
    elif written > at:
        out.why = f"{UNSURE}: its notes name {f'JOB {said[0]}' if said else 'no job'} as the latest"
    return out


def engineer_row(name: str, note: dict[str, Any] | None, mine: list[Order], now: datetime, hides: Hides) -> Row:
    row = Row(name, "engineer")
    going = sorted((j for j in mine if j.open), key=lambda j: j.number)
    for j in going:
        due = eta(j.ack, j.acked) if j.working and j.acked else None
        row.jobs.append(
            Task(f"JOB {j.number}", heading((j.title, j.again), hides), shown(due), bool(due and due < now))
        )
    if note is None or not isinstance(note["body"], str):
        row.why = "its notes were not read"
        return row
    written = moment(note["updatedAt"])
    row.result = last_result(mine, note["body"], written, hides)
    said = open_in_notes(note["body"])
    if said is None:
        row.why = 'its notes have no clear "Open jobs" line'
        return row
    unlike = {j.number for j in mine if j.told and j.told <= written and j.working != (j.number in said)}
    if unlike := unlike | (said - {j.number for j in mine}):
        row.why = "its notes and the comments differ on " + ", ".join(f"JOB {n}" for n in sorted(unlike))
        return row
    if any(j.working for j in going):
        row.state = "late" if any(t.late for t in row.jobs) else "busy"
        row.since = shown(min(j.began for j in going if j.working and j.began))
    elif going:
        row.state, row.why = "ordered", "no ACK yet"
        row.since = shown(min(j.briefed for j in going if j.briefed))
    else:
        row.state, row.since = "idle", shown(max((j.posted for j in mine if j.posted), default=None))
    return row


def engineers(told: Told | None, crew: list[dict[str, Any]], now: datetime, hides: Hides) -> list[Row]:
    if told is None:
        return [Row(name, "engineer", why="GitHub was not read") for name in engineer.NAMES]
    comments, notes = told
    jobs, read, rows = orders(comments).values(), {r["name"]: r for r in crew}, []
    for name in engineer.NAMES:
        row = engineer_row(name, notes.get(name), [j for j in jobs if j.owner == name], now, hides)
        if got := read.get(name):
            row.context, row.at = got["context"], got["at"]
        rows.append(row)
    return sorted(rows, key=lambda r: r.state != "idle")


def registry(folder: Path | None = None) -> list[dict[str, Any]]:
    folder, out = folder or session_registry.sessions_dir(), []
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            pid, sid, stamp = int(data["pid"]), str(data["sessionId"]), data.get("statusUpdatedAt")
            since = datetime.fromtimestamp(stamp / 1000, UTC) if isinstance(stamp, int) else None
        except (OSError, ValueError, LookupError, TypeError, OverflowError):
            continue
        if session_registry.alive(pid):
            out.append({"pid": pid, "session": sid, "status": data.get("status"), "since": since})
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
