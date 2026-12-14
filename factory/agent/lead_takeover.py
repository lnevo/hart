"""make takeover: a session becomes a project's lead (wiki/projects/process-reset.md, P-L42)."""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from work_state import PROJECTS, ROOT, LaneError, coordinator, coordinator_events, lane_states, limit_notes
from work_state import page_text, pull_requests, save_prs  # why: before orient_pages, which work_state puts on the path
import events
import git_cmd
import home_projects
import orient_pages

BAD_NAME = re.compile(r"[,\x00-\x1f\x7f]")
NEXT_HEADING = re.compile(r"^## Next\b(?! projects)")


class Takeover(NamedTuple):
    slug: str
    name: str
    now: datetime | None = None
    session: str = ""
    title: str = ""


def next_items(text: str) -> list[str]:
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = bool(NEXT_HEADING.match(line))
        if inside and line.strip():
            out.append(line)
    return out


def set_coordinator_line(text: str, name: str, when: datetime) -> str:
    lines = text.splitlines(keepends=True)
    new = f"Lead: {name}, since {when:%Y-%m-%d %H:%M}\n"
    page = orient_pages.parse_page("page.md", text)
    if page.status_line is None:
        raise LaneError("the page has no Status line to put the Lead line under")
    bad = {no for no, why in page.queue_problems if why.startswith("malformed")}
    old = sorted({c.line for c in page.coordinators} | bad) or [page.status_line + 1]
    for no in old[:0:-1]:  # why: two Lead lines on one page leave one line, the new lead's
        del lines[no - 1]
    lines[old[0] - 1 : old[0] - (0 if page.coordinators or bad else 1)] = [new]
    return "".join(lines)


def is_main_checkout(top: Path) -> bool:
    def say(f: git_cmd.GitFailure) -> str:
        return f"git cannot say which checkout {top} is: {git_cmd.raised(f)}"

    common = git_cmd.git(
        "rev-parse", "--path-format=absolute", "--git-common-dir", cwd=top, timeout=10, say=say, error=LaneError
    )
    return Path(common).resolve().parent == top.resolve()


def ship_from_main(slug: str, name: str, when: datetime) -> str:
    import takeover_ship  # why: only the main checkout's takeover starts its job; it imports lanes.py

    return takeover_ship.start(slug, name, when)


def write_page(root: Path, slug: str, new_text: str) -> list[str]:
    try:
        (root / PROJECTS / f"{slug}.md").write_text(new_text, encoding="utf-8")
    except OSError as err:
        raise LaneError(f"the event is logged but {PROJECTS}/{slug}.md was not written: {err}") from err
    out = [f"  wrote the Lead line in {PROJECTS}/{slug}.md; it ships with this worktree's PR"]
    try:  # why: clean-merges CM-5b; the line is generated, so no PR edits it by hand
        if home_projects.write(root):
            out.append(f"  rewrote {home_projects.HOME}'s Active projects line from the pages; it ships with the PR")
    except (OSError, home_projects.HomeError) as err:
        raise LaneError(f"the Lead line is written but {home_projects.HOME} was not: {err}") from err
    return out


def takeover(
    change: Takeover,
    root: Path = ROOT,
    prs: list[dict[str, Any]] | str | None = None,
    ship: Callable[[str, str, datetime], str] = ship_from_main,
) -> list[str]:
    slug, name, now, session, title = change
    if not name.strip() or BAD_NAME.search(name):
        raise LaneError(f"session name {name!r} is empty or holds a comma or a control character")
    now = now or events.now()
    text = page_text(slug, root)
    status = orient_pages.parse_page(f"{slug}.md", text).status
    if status != "active":
        raise LaneError(f"{PROJECTS}/{slug}.md is {status or 'without a Status line'}, not active: it has no lanes")
    before = coordinator(slug, text, coordinator_events())
    lead = title.strip() if title.strip() and not BAD_NAME.search(title) else name  # why: D1214-7363
    out = [f"{slug}: lead {lead} since {now:%Y-%m-%d %H:%M} (was {before.name if before else 'nobody'})"]
    on_main = is_main_checkout(root)
    new_text = text if on_main else set_coordinator_line(text, lead, now)
    try:  # why: the event first, so a failed write never leaves a page line the log does not hold
        events.append(
            "coordinator",
            f"{name} takes over {slug}",
            at=now,
            project=slug,
            name=name,
            title=lead,
            previous=before.name if before else "",
            session=session,
        )
    except OSError as err:
        raise LaneError(f"the lead's takeover event was not logged, so nothing changed: {err}") from err
    if on_main:
        try:
            out.append(ship(slug, lead, now))
        except OSError as err:
            raise LaneError(f"the event is logged but the job that ships the page line did not start: {err}") from err
    else:
        out += write_page(root, slug, new_text)
    if not session:
        out.append(f"  no session id logged: orient finds the lead by the name {name} only, so a /rename reads as gone")
    out += ["", *(next_items(text) or ["(no Next section on the page)"]), ""]
    found = pull_requests() if prs is None else prs
    if prs is None:
        save_prs(found)
    if isinstance(found, str):
        out.append(f"Open lane PRs: not read ({found})")
    else:
        mine = [ln for ln in lane_states(found, []).get(slug, []) if ln.state in ("open", "in review")]
        out += limit_notes(found)
        out.append(f"Open lane PRs ({len(mine)})" + (":" if mine else ": none"))
        out += [f"  {ln.id} {ln.state} " + ", ".join(f"#{n}" for n in ln.prs) for ln in mine]
    return out
