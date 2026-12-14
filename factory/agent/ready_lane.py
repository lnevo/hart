"""make ready's Lane line for a new PR (lane F12 of wiki/projects/process-followups.md) and its scope trigger (F13)."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import subprocess
from dataclasses import dataclass
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import eta  # noqa: E402
import events  # noqa: E402
import lanes  # noqa: E402
import proposed  # noqa: E402
from ready_text import (  # noqa: E402
    PAGE_LANE,
    PROJECT_PAGE,
    SESSION_ID,
    SESSION_LIST_HEAD,
    SESSION_LIST_TAIL,
    BODY_NEEDED,
    TAKEOVER_BRANCH,
    ReadyError,
)

UNOWNED_NOTE = (
    "filed under Unowned; for project work, start the worktree with make wt PROJECT=<slug>, "
    "or begin the body with 'Lane <id> of wiki/projects/<slug>.md'"
)
SCOPE_REFUSAL = "this looks like a project: make takeover PROJECT=<slug> (or make wt PROJECT=<slug>), then rerun"
PROJECT_QUESTION = (
    "Are we working on {topic} as a project? Ask the owner. Yes: add the page wiki/projects/{topic}.md to this PR "
    "(or make takeover PROJECT={topic} once the page exists), then rerun. No: ONEOFF=1 files it as a one-off"
)
ONEOFF_LINE = "One-off (ONEOFF=1): filed under Unowned although "
ADR_DIR = "wiki/decisions/"
SESSION_HOURS = 24  # why: F13: a session's merged Unowned PRs count for a day; older ones are history
U_LANE = re.compile(r"^Lane:?[ \t]+U-", re.M)
PROJECT_LANE = re.compile(r"\s*Lane:?[ \t]+\S+[ \t]+of[ \t]+wiki/projects/")
GhCall = Callable[[Sequence[str]], "subprocess.CompletedProcess[str]"]
EVENT_DAYS = 60  # why: a worktree lives days, rarely weeks; older day files are not read
AGENT_BRANCH = re.compile(r"agent/[^/]+/(?P<topic>[^/]+)")


def lane_line(slug: str, lane: str = "") -> str:
    lane = lane if re.fullmatch(lanes.ID, lane) else PAGE_LANE
    return f"Lane {lane} of wiki/projects/{slug}.md"


def topic_of(branch: str) -> str:
    found = AGENT_BRANCH.fullmatch(branch)
    return found.group("topic") if found else ""


def worktree_events(today: date | None = None) -> list[dict[str, Any]]:
    since = (today or events.now().date()) - timedelta(days=EVENT_DAYS)
    try:
        return list(events.read(since, kinds=("worktree",)))
    except (OSError, ValueError) as exc:  # why: the log is a record, never a reason for make ready to fail
        print(f"make ready: worktree events not read ({exc}); no Lane line from them", file=sys.stderr)
        return []


def from_event(branch: str, evs: Iterable[Mapping[str, Any]], root: Path) -> str:
    topic = topic_of(branch)
    found = ""
    for ev in evs:
        if ev.get("kind") != "worktree" or not (ev.get("branch") == branch or (topic and ev.get("topic") == topic)):
            continue
        slug = str(ev.get("project") or "")
        if slug and (root / lanes.PROJECTS / f"{slug}.md").is_file():
            lane = str(ev.get("lane") or "")
            if lane and not re.fullmatch(lanes.ID, lane):
                print(f"make ready: lane {lane!r} is not a lane id; filed as {PAGE_LANE}", file=sys.stderr)
            found = lane_line(slug, lane)
        elif ev.get("topic"):
            found = ""  # why: a newer worktree on a reused topic, with no project, replaces the older one's
    return found


def initials(slug: str) -> str:
    words = slug.split("-")
    return "".join(w[0] for w in words if w) if len(words) > 1 else ""


def prefixes(slugs: Iterable[str]) -> dict[str, str]:
    by_initials: dict[str, set[str]] = {}
    out: dict[str, str] = {}
    for slug in slugs:
        out[slug] = slug
        if short := initials(slug):
            by_initials.setdefault(short, set()).add(slug)
    for short, owners in by_initials.items():
        if len(owners) == 1 and short not in out:
            out[short] = next(iter(owners))
    return out


def from_prefix(branch: str, slugs: Iterable[str]) -> str:
    topic = topic_of(branch)
    if not topic:
        return ""
    for prefix, slug in sorted(prefixes(slugs).items(), key=lambda kv: -len(kv[0])):
        if topic == prefix or topic.startswith(prefix + "-"):
            return slug
    return ""


def project_lane_line(
    touched: Collection[str], branch: str, root: Path, evs: Iterable[Mapping[str, Any]] | None = None
) -> str:
    if line := from_event(branch, worktree_events() if evs is None else evs, root):
        return line
    active = sorted(lanes.active(root))
    pages = sorted({m.group(1) for path in touched if (m := PROJECT_PAGE.fullmatch(path))})
    if pages:
        picked = from_prefix(branch, sorted({*active, *pages}))
        return lane_line(picked if picked in pages else pages[0])
    if slug := from_prefix(branch, active):
        return lane_line(slug)
    if takeover := TAKEOVER_BRANCH.fullmatch(branch):
        return lane_line(takeover.group("slug"))
    return ""


def files_unowned(body: str, line: str) -> bool:
    return not line and not PROJECT_LANE.match(body)


def new_adrs(added: Iterable[str]) -> list[str]:
    return sorted(p for p in added if p.startswith(ADR_DIR) and Path(p).name != "README.md")


def merged_lately(merged_at: str, now: datetime) -> bool:
    try:
        at = datetime.fromisoformat(merged_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    return now - at <= timedelta(hours=SESSION_HOURS)


def session_prs(prs: Iterable[Mapping[str, Any]], session: str, branch: str, now: datetime) -> list[int]:
    found = []
    for pr in prs:
        body = str(pr.get("body") or "")
        if session not in body or pr.get("headRefName") == branch or not U_LANE.search(body):
            continue
        state = str(pr.get("state") or "").upper()
        if state == "OPEN" or (state == "MERGED" and merged_lately(str(pr.get("mergedAt") or ""), now)):
            found.append(int(pr.get("number") or 0))
    return sorted(found)


def same_session(session: str, branch: str, gh: GhCall, now: datetime, say: Callable[[str], None]) -> list[int]:
    if not SESSION_ID.fullmatch(session):
        return []
    try:
        done = gh([*SESSION_LIST_HEAD, f"{session} in:body", *SESSION_LIST_TAIL])
        if done.returncode != 0:
            raise ValueError((done.stderr or done.stdout).strip().splitlines()[-1:] or "gh failed")
        prs = json.loads(done.stdout or "[]")
        return session_prs(prs if isinstance(prs, list) else [], session, branch, now)
    except (OSError, subprocess.SubprocessError, ReadyError, ValueError, TypeError) as exc:
        # why: F13: a gh or JSON failure is one line, never a refusal
        say(f"make ready: this session's PRs not read ({type(exc).__name__}: {exc}); no same-session check")
        return []


@dataclass(frozen=True)
class Scope:
    body: str
    line: str
    added: tuple[str, ...]
    session: str
    branch: str


# why: F13: an ADR or a second Unowned PR of one session is a project's start; a project-filed PR passes
def scope_gate(scope: Scope, gh: GhCall, oneoff: bool, say: Callable[[str], None], now: datetime | None = None) -> str:
    if not files_unowned(scope.body, scope.line):
        return scope.body
    body = proposed.with_line(scope.body, scope.branch)  # why: D1214-d939: the branch topic names the work
    reasons = [f"it adds {adr}" for adr in new_adrs(scope.added)]
    if not reasons:
        others = same_session(scope.session, scope.branch, gh, now or datetime.now(timezone.utc), say)
        reasons = [f"this session also filed {', '.join(f'#{n}' for n in others)} under Unowned"] if others else []
    if not reasons:
        return body
    why = "; ".join(reasons)
    if not oneoff and (topic := proposed.topic_of(scope.branch)):
        raise ReadyError(f"{PROJECT_QUESTION.format(topic=topic)} ({why})")
    if not oneoff:
        raise ReadyError(f"{SCOPE_REFUSAL} ({why}); ONEOFF=1 files it under Unowned anyway")
    if not scope.body.strip():
        # why: the one-off line alone would pass pr_body's check that a new PR has a body
        raise ReadyError(BODY_NEEDED)
    say(f"make ready: ONEOFF=1: filed under Unowned although {why}")
    return f"{body.rstrip()}\n\n{ONEOFF_LINE}{why}."


def unowned_note(body: str, line: str) -> str:
    return UNOWNED_NOTE if body.strip() and not line and not eta.LANE_START.match(body.lstrip()) else ""
