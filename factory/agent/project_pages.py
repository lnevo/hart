"""The project pages in wiki/projects/: which there are, their lanes and their lead (wiki/projects/rerail.md, W3b)."""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use(
    "factory/agent", "factory/repo", "factory/status", root=hartlib.root.find_root(__file__)
)  # why: build copy
from decisions import PROJECT_FOLDERS  # noqa: E402
import events  # noqa: E402
import orient_pages  # noqa: E402
import session_registry  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PROJECTS = Path("wiki/projects")
ARCHIVED = Path(PROJECT_FOLDERS[1])  # why: decisions.py names the archive folder, so one file reaches into archive/
# why: P-L16, U-fix-forward, G7, G6b, and capitals-only E, SW, D (case-sensitive in re.I), so "Lane changes" is prose
ID = r"(?:[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+|[A-Z](?=[A-Za-z]*\d)[A-Za-z0-9]+|(?-i:[A-Z]{1,4}))"
LANES_HEADING = re.compile(r"^## Lanes\b")
# why: a row may put a title after the id, "| G1 Catalogue fix |"
LANE_ROW = re.compile(r"^\|\s*(" + ID + r")(?![\w-])[^|]*\|", re.I)


class LaneError(Exception):
    pass


@dataclass(frozen=True)
class Coordinator:
    name: str
    since: datetime
    source: Literal["page", "event"]
    session: str = ""


def slugs(root: Path = ROOT) -> list[str]:
    return sorted(p.stem for p in (root / PROJECTS).glob("*.md"))


def page_text(slug: str, root: Path = ROOT) -> str:
    return (root / PROJECTS / f"{slug}.md").read_text(encoding="utf-8")


def pages_with_status(status: str, root: Path = ROOT) -> dict[str, str]:
    out = {}
    for slug in slugs(root):
        try:
            text = page_text(slug, root)
        except (OSError, UnicodeDecodeError):
            continue
        if orient_pages.parse_page(f"{slug}.md", text).status == status:
            out[slug] = text
    return out


def active(root: Path = ROOT) -> dict[str, str]:
    return pages_with_status("active", root)


def done_slugs(root: Path = ROOT) -> set[str]:
    return set(pages_with_status("done", root))


def all_pages(root: Path = ROOT) -> dict[str, str]:
    pages: dict[str, str] = {}
    for slug in slugs(root):
        try:
            pages[slug] = page_text(slug, root)
        except (OSError, UnicodeDecodeError):
            continue
    return pages


def page_lane_ids(text: str) -> set[str]:
    out: set[str] = set()  # why: casefolded like lane_key, so a page row matches its PR's Lane line
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = bool(LANES_HEADING.match(line))
        elif inside and (m := LANE_ROW.match(line)):
            out.add(m.group(1).casefold())
    return out


def require_project(name: str, root: Path = ROOT, unowned: bool = False) -> str:
    slug = events.project_slug(name.strip()) if name.strip() else ""
    known = slugs(root)
    if slug in known or (unowned and slug == events.UNOWNED):  # why: a note or ETA on one-off work, which has no page
        return str(slug)
    raise LaneError(f"no project page {PROJECTS}/{slug or '<empty>'}.md; the projects are: {', '.join(known)}")


def project_page(name: str, root: Path = ROOT) -> bool:
    if not (root / PROJECTS).is_dir():
        return True  # why: the status build's code-only copy has no wiki; its lanes come from the pages it reads
    slug = events.project_slug(name)
    return any((root / folder / f"{slug}.md").is_file() for folder in (PROJECTS, ARCHIVED))


def lead_running(coord: Coordinator, running: Mapping[str, int]) -> bool:
    # why: by the event's session id alone, since /rename changes a name and a later session may reuse it
    return coord.session in running if coord.session else coord.name in running


def is_lead(coord: Coordinator, name: str, session: str) -> bool:
    return coord.session in session_registry.lineage(session) if coord.session else coord.name == name


def page_coordinator(text: str, slug: str) -> Coordinator | None:
    page = orient_pages.parse_page(f"{slug}.md", text)
    if not page.coordinators:
        return None
    c = page.coordinators[0]
    return Coordinator(c.name, datetime.strptime(c.since, "%Y-%m-%d %H:%M").astimezone(), "page")


def coordinator(slug: str, text: str, evs: Iterable[dict[str, Any]]) -> Coordinator | None:
    best = page_coordinator(text, slug)
    for ev in evs:
        if ev.get("kind") != "coordinator" or ev.get("project") != slug or not ev.get("name"):
            continue
        try:
            at = datetime.fromisoformat(ev["at"]).astimezone()
        except (TypeError, ValueError):
            continue
        if best is None or at >= best.since:
            best = Coordinator(str(ev["name"]), at, "event", str(ev.get("session") or ""))
    return best


def coordinator_events(folder: Path | None = None) -> list[dict[str, Any]]:
    # why: every age, since a takeover from the main checkout is recorded only in its event
    return list(events.read(date.min, folder, kinds=("coordinator",)))
