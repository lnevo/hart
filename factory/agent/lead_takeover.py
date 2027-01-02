"""make takeover: a session becomes a project's lead (archive/history/wiki/projects/process-reset.md, P-L42)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from project_pages import PROJECTS, ROOT, LaneError, page_text
import github_prs
import job_lanes
import job_record
import orient_pages
from work_model import DAYS

NEXT_HEADING = re.compile(r"^## Next\b(?! projects)")


def next_items(text: str) -> list[str]:
    out: list[str] = []
    inside = False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = bool(NEXT_HEADING.match(line))
        if inside and line.strip():
            out.append(line)
    return out


def takeover(lead: job_record.Lead, root: Path = ROOT, prs: list[dict[str, Any]] | None = None) -> list[str]:
    slug, now = lead.project, job_record.local(lead.since)
    text = page_text(slug, root)
    status = orient_pages.parse_page(text).status
    if status != "active":
        raise LaneError(f"{PROJECTS}/{slug}.md is {status or 'without a Status line'}, not active: it has no lanes")
    before = job_record.take_lead(lead)
    was = before.name if before else "nobody"
    out = [f"{lead.words(slug)}: lead {lead.name} since {now:%Y-%m-%d %H:%M} (was {was})"]
    if not lead.session:
        out.append(f"  no session id: orient finds the lead by the name {lead.name} only, so a /rename reads as gone")
    out += ["", *(next_items(text) or ["(no Next section on the page)"]), ""]
    found = github_prs.latest(now, DAYS, str(ROOT)) if prs is None else prs
    jobs = job_lanes.read(ROOT)
    lanes = job_lanes.by_page(jobs, found or [], {slug: text}, now).get(slug, [])
    seen = {p["number"]: p["state"] == "OPEN" for p in found or []}
    shut = {j["pr"] for j in jobs.rows if j["state"] in job_lanes.ENDED and not seen.get(j["pr"])}
    shut |= {n for n, still_open in seen.items() if not still_open}
    still = [(ln, [n for n in ln.prs if n not in shut]) for ln in lanes]
    mine = [(ln, prs) for ln, prs in still if prs and ln.status in ("open", "in review", "blocked")]
    unread = " (GitHub not read; from the job records)" if found is None else ""
    out.append(f"Open lane PRs ({len(mine)}){unread}" + (":" if mine else ": none"))
    return out + [f"  {ln.id} {ln.status} " + ", ".join(f"#{n}" for n in prs) for ln, prs in mine]
