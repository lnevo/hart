"""make ready's Lane line for a new PR: lane F12 of wiki/projects/process-followups.md."""

from __future__ import annotations

import re
import sys
from collections.abc import Collection, Iterable, Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import eta  # noqa: E402
import events  # noqa: E402
import lanes  # noqa: E402
from ready_text import PAGE_LANE, PROJECT_PAGE, TAKEOVER_BRANCH  # noqa: E402

UNOWNED_NOTE = (
    "filed under Unowned; for project work, start the worktree with make wt PROJECT=<slug>, "
    "or begin the body with 'Lane <id> of wiki/projects/<slug>.md'"
)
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


def unowned_note(body: str, line: str) -> str:
    return UNOWNED_NOTE if body.strip() and not line and not eta.LANE_START.match(body.lstrip()) else ""
