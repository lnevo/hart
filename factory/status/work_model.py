"""The work page's data shapes and settings (split from work.py): Lane, Project and the constants the work_*.py modules share."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from collections.abc import Callable

CODE = Path(__file__).resolve().parents[2]
# the checkout git runs in; build.py sets it when it runs origin/main's code
REPO = Path(os.environ.get("HART_REPO") or CODE)
sys.path.insert(0, str(CODE / "factory" / "agent"))

REF = os.environ.get("HART_STATUS_REF") or "origin/main"  # why: make status-preview reads a merge of branches
DAYS = 14  # how far back the page looks
PROJECTS = "wiki/projects/"
ARCHIVED = "archive/history/wiki/projects/"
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
    eta_at: str = ""  # the ETA as a full time: its next HH:MM after the note that gave it
    eta_cleared: bool = False  # why: reconcile.py cleared a passed ETA; work_check does not count the blank as a gap
    blocker: str = ""
    started: str = ""
    updated: str = ""
    carried: bool = False  # why: an Unowned lane that started on another day than its wave (waves.split_unowned)


@dataclass
class Project:
    id: str
    title: str
    status: str  # running | done | proposed, from the wiki Status line, else from project events
    page: str  # the wiki page's path in the repo
    coordinator: str = ""
    claims: list[str] = field(default_factory=list)  # the page's Claimed: lines, as written
    goal: str = ""
    questions: list[str] = field(default_factory=list)
    started: str = ""
    ended: str = ""
    lanes: list[Lane] = field(default_factory=list)
    eta: str = ""  # the project's own ETA (a note with no lane); the page shows it while it is ahead
    eta_at: str = ""
    waits: str = ""
    lead_context: int | None = None
    lead_context_at: str = ""
    timeline: list[dict[str, Any]] = field(default_factory=list)
    day: str = ""  # why: a wave's local date (waves.py); "" for every other project
    wave: str = ""  # why: unowned or dependabot for a wave (waves.py); the Projects list and Gantt skip a closed one
    # host load over the project's span, at most SAMPLES_SHOWN
    samples: list[dict[str, Any]] = field(default_factory=list)
