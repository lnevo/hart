from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from project_pages import ID, project_page
import session_registry

UNOWNED = "unowned"
LANE_LINE = re.compile(
    r"\ALane:?[ \t]+(" + ID + r")\b(?:(?!\bof\b)[^\n])*\bof "
    r"(?:wiki/projects/([a-z0-9][\w-]*)\.md\b|([a-z0-9][\w-]*?)(?:\.md)?(?=[:;,)]|\.(?:\s|$)|[ \t]+\(|[ \t]*(?:\n|$)))"
)
LANE_SLUG_FIRST = re.compile(r"\ALane:[ \t]+([a-z0-9][\w-]*)[ \t]+(" + ID + r")\b(?!-)")
LINE = re.compile(r"^Proposed:[ \t]+([\w.-]+)[ \t]*$", re.M)
CLAIM = re.compile(r"^Proposed as:[ \t]+([\w.-]+)[ \t]*$", re.M)
AGENT_BRANCH = re.compile(r"agent/[^/]+/(?P<topic>[\w.-]+)")
# why: harness folder names (wf_<run>-<n>, agent-<hex>) name no work, so they propose nothing
HARNESS_TOPIC = re.compile(r"wf_.*|agent-[0-9a-f]{6,}|worktree-.*")
OPENING_LANE = re.compile(r"\ALane:?[ \t]+(\S+)[^\n]*\n*")
SESSION = re.compile(r"session_[A-Za-z0-9]+")
STALE_HOURS = 48
ENDED = ("MERGED", "CLOSED")


def pr_lane(pr: dict[str, Any]) -> tuple[str, str] | None:
    body = str(pr.get("body") or "").lstrip()
    if m := LANE_LINE.match(body):
        return m.group(2) or m.group(3), m.group(1)
    m = LANE_SLUG_FIRST.match(body)  # why: lane briefs give "Lane: <slug> <id>" as the Lane line
    return (m.group(1), m.group(2)) if m and project_page(m.group(1)) else None


def listed_lane(pr: dict[str, Any]) -> tuple[str, str] | None:
    # why: a closed PR names no lane
    return pr_lane(pr) if pr.get("state") in ("OPEN", "MERGED") else None


def topic_of(branch: str) -> str:
    found = AGENT_BRANCH.fullmatch(branch)
    topic = found.group("topic") if found else ""
    return "" if HARNESS_TOPIC.fullmatch(topic) else topic


def line_for(branch: str) -> str:
    return f"Proposed: {topic}" if (topic := topic_of(branch)) else ""


def with_line(body: str, branch: str) -> str:
    line = line_for(branch)
    if not line or not body.strip() or LINE.search(body):
        return body
    return f"{body.rstrip()}\n\n{line}"


def topic_in(body: str) -> str:
    found = LINE.search(body or "")
    return found.group(1) if found else ""


def adopters(pages: Mapping[str, str]) -> dict[str, str]:
    out = {slug: slug for slug in pages}
    for slug, text in sorted(pages.items()):
        for claimed in CLAIM.findall(text or ""):
            out.setdefault(claimed, slug)
    return out


def adopt(prs: Iterable[dict[str, Any]], pages: Mapping[str, str]) -> list[dict[str, Any]]:
    owners = adopters(pages)
    out = []
    for pr in prs:
        body = str(pr.get("body") or "")
        slug = owners.get(topic_in(body), "")
        named = pr_lane(pr) if slug else None
        if not slug or (named is not None and named[0] != UNOWNED):
            out.append(pr)
            continue
        lane = named[1] if named else f"U-{pr.get('number')}"
        rest = OPENING_LANE.sub("", body.lstrip(), count=1) if named else body
        out.append({**pr, "body": f"Lane {lane} of wiki/projects/{slug}.md\n\n{rest}"})
    return out


def gh_time(ts: str) -> datetime | None:
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (AttributeError, ValueError):
        return None


def started(path: Path) -> datetime | None:
    try:
        st = path.stat()
    except OSError:
        return None
    at = getattr(st, "st_birthtime", st.st_ctime)  # why: macOS keeps the creation time; elsewhere the inode change
    return datetime.fromtimestamp(at, timezone.utc)


def cleared_since(session: str, since: datetime, sessions: Path | None = None, transcripts: Path | None = None) -> bool:
    if not SESSION.fullmatch(session):
        return False
    base = transcripts or session_registry.projects_dir()
    for entry in sorted((sessions or session_registry.sessions_dir()).glob("*.json")):
        try:
            data = json.loads(entry.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or data.get("bridgeSessionId") != session:
            continue
        sid = str(data.get("sessionId") or "")
        if not session_registry.cleared_from(sid, base):
            continue
        for path in base.glob(f"*/{sid}.jsonl"):
            if (at := started(path)) is not None and at > since:
                return True
    return False


@dataclass
class Topic:
    topic: str
    open: list[int] = field(default_factory=list)
    ended: list[int] = field(default_factory=list)
    stale: list[str] = field(default_factory=list)  # why: one reason per open PR found stale
    project: str = ""

    @property
    def state(self) -> str:
        if self.project:
            return "project"
        if not self.open:
            return "one-off"
        return "stale proposed" if len(self.stale) == len(self.open) else "proposed"

    def label(self) -> str:
        return f"{self.state}: {self.topic}"


Cleared = Callable[[str, datetime], bool]


def stale_reason(pr: Mapping[str, Any], now: datetime, cleared: Cleared) -> str:
    body = str(pr.get("body") or "")
    seen = gh_time(str(pr.get("updatedAt") or ""))
    if seen is not None and now - seen >= timedelta(hours=STALE_HOURS):
        return f"#{pr.get('number')} idle {STALE_HOURS} h"
    opened = gh_time(str(pr.get("createdAt") or "")) or seen
    sessions = sorted(set(SESSION.findall(body)))
    if opened is not None and any(cleared(s, opened) for s in sessions):
        return f"#{pr.get('number')} session cleared"
    return ""


def topics(
    prs: Iterable[Mapping[str, Any]],
    pages: Mapping[str, str],
    now: datetime,
    cleared: Cleared = cleared_since,
) -> list[Topic]:
    owners = adopters(pages)
    found: dict[str, Topic] = {}
    for pr in sorted(prs, key=lambda p: int(p.get("number") or 0)):
        topic = topic_in(str(pr.get("body") or ""))
        if not topic:
            continue
        t = found.setdefault(topic, Topic(topic, project=owners.get(topic, "")))
        number = int(pr.get("number") or 0)
        if str(pr.get("state") or "").upper() in ENDED:
            t.ended.append(number)
            continue
        t.open.append(number)
        if not t.project and (why := stale_reason(pr, now, cleared)):
            t.stale.append(why)
    return sorted(found.values(), key=lambda t: t.topic)


def orient_lines(found: Iterable[Topic]) -> list[str]:
    shown = [t for t in found if t.state in ("proposed", "stale proposed")]
    out = []
    for t in shown:
        prs = ", ".join(f"#{n}" for n in t.open)
        why = f" ({'; '.join(t.stale)}): ask the owner once whether {t.topic} is a project" if t.stale else ""
        out.append(f"  {t.label()}: {prs}{why}")
    return ["Proposed (Unowned PRs grouped by branch topic):", *out] if out else []


def by_pr(found: Iterable[Topic]) -> dict[int, str]:
    return {n: t.label() for t in found if t.state in ("proposed", "stale proposed") for n in t.open}
