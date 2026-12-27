from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from collections.abc import Callable

REPO = Path(
    os.environ.get("HART_REPO") or "."
)  # why: work.py sets the checkout git runs in (HART_REPO or its own tree)

REF = os.environ.get("HART_STATUS_REF") or "origin/main"  # why: make status-preview reads a merge of branches
DAYS = 14  # why: how far back the page looks
PROJECTS = "wiki/projects/"
Run = Callable[..., Any]


@dataclass
class Lane:
    id: str
    status: str = "queued"
    what: str = ""
    text: str = ""
    branch: str = ""
    prs: list[int] = field(default_factory=list)
    eta: str = ""
    eta_at: str = ""  # why: the ETA as a full time: its next HH:MM after the note that gave it
    eta_cleared: bool = False  # why: reconcile.py cleared a passed ETA; work_check does not count the blank as a gap
    blocker: str = ""
    prio: int | None = None  # why: the desk's rank from make note PRIO=; the GM page's Up next sorts by it
    started: str = ""
    updated: str = ""
    carried: bool = False  # why: projects.js reads it; no lane sets it since the job records
    state: str = ""  # why: one word for the page (lane_waits.state_of); fill() sets it when a job waits on the owner
    who: str = ""  # why: an agent type or a sessions.names() name; the page is public


@dataclass
class Project:
    id: str
    title: str
    status: str  # why: running | done | proposed, from the wiki Status line, else from project events
    page: str  # why: the wiki page's path in the repo
    coordinator: str = ""
    claims: list[str] = field(default_factory=list)  # why: the page's Claimed: lines, as written
    goal: str = ""
    questions: list[str] = field(default_factory=list)
    started: str = ""
    ended: str = ""
    lanes: list[Lane] = field(default_factory=list)
    eta: str = ""  # why: the project's own ETA (a note with no lane); the page shows it while it is ahead
    eta_at: str = ""
    waits: str = ""
    unstarted: int = 0  # why: page table rows with no lane yet (no event, no PR); finish() sets it
    page_done: int = 0  # why: of those, rows whose State says Done (an advisor job); they count as finished
    lead_context: int | None = None
    lead_context_at: str = ""
    timeline: list[dict[str, Any]] = field(default_factory=list)
    day: str = ""  # why: a wave's local date (waves.py); "" for every other project
    wave: str = ""  # why: unowned or dependabot for a wave (waves.py); the Projects list and Gantt skip a closed one
    # why: [from, to] in epoch ms; the project page takes its host-load samples from data/samples.json inside it
    samples_span: list[int] = field(default_factory=list)
