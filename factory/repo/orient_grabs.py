"""Orient's Desk line and Up-for-grabs list (wiki/projects/multi-lead.md, ML-L2)."""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import events
import owner_notify
import pr_owner
import pr_unlanded
from land_main_red import FIX_LINE
from land_wait import MAIN_RED_EXIT
from report_cards_cadence import drop_lines

DESK_ENV = "HART_DESK_QUEUE"  # why: the tests point the Desk line at a temporary file
DESK_FRESH = timedelta(
    minutes=90
)  # why: the desk rewrites its queue at each launch or merge; 90 minutes unchanged is a desk gone
DESK_LINES = 4
DESK_WIDTH = 110
DESK_NONE = "Desk: none (first-come on make capacity)"
HOLDER = re.compile(r"^\s*(?:Holder|Desk):\s*(\S.*?)\s*$", re.I)
EVENTS_BACK = timedelta(days=2)


def desk_path() -> Path:
    return Path(os.environ.get(DESK_ENV) or Path.home() / ".cache" / "hart" / "desk-queue.md")


def short(text: str, width: int = DESK_WIDTH) -> str:
    return text if len(text) <= width else text[: width - 3] + "..."


def desk_lines(path: Path | None = None, now: datetime | None = None) -> list[str]:
    path = path or desk_path()
    now = now or datetime.now().astimezone()
    try:
        changed = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return [DESK_NONE]
    if now - changed > DESK_FRESH:
        return [DESK_NONE]
    holder, queue = "Dispatch", []
    for line in text.splitlines():
        if m := HOLDER.match(line):
            holder = m.group(1)
        elif line.strip() and not line.lstrip().startswith(("#", "```", "<!--")):
            queue.append(line.strip())
    if not queue:
        return [DESK_NONE]
    more = [f"  and {len(queue) - DESK_LINES} more: {path}"] if len(queue) > DESK_LINES else []
    head = f"Desk: {short(holder, 40)}, queue of {changed:%H:%M} (leads ask the desk for a launch go):"
    return [head, *[f"  {short(q)}" for q in queue[:DESK_LINES]], *more]


def main_red(evs: Iterable[Mapping[str, Any]]) -> str:
    state = ""
    for ev in sorted(evs, key=lambda e: str(e.get("at"))):
        if ev.get("kind") == "land" and ev.get("exit") in (0, MAIN_RED_EXIT):
            state = "" if ev.get("exit") == 0 else f"land of #{ev.get('pr')} at {str(ev.get('at'))[11:16]}"
        elif ev.get("kind") == "notice" and ev.get("trigger") == "main-red":
            state = f"{ev.get('text') or 'main-red notice'}"
    return state


def fixing(prs: list[dict]) -> bool:
    return any(FIX_LINE.search(str(p.get("body") or "")) for p in prs)


def unlanded(
    evs: Iterable[Mapping[str, Any]],
    prs: list[dict],
    now: datetime,
    gone: Callable[[pr_owner.Owner | None, datetime], str] = pr_unlanded.owner_gone,
    is_landing: Callable[[int], bool] = pr_owner.landing,
) -> list[str]:
    open_prs = {p.get("number"): p for p in prs}
    out, seen = [], set()
    for ev in evs:
        key = str(ev.get("key") or "")
        if ev.get("trigger") != "pr-unlanded" or not key.startswith("pr-unlanded:"):
            continue
        n = int(key.split(":", 1)[1]) if key.split(":", 1)[1].isdigit() else 0
        if n in seen or n not in open_prs or is_landing(n):
            continue
        seen.add(n)
        why = gone(pr_owner.read(n), now)
        if why:
            out.append(f"  PR #{n} {open_prs[n].get('headRefName', '?')}: {why}: make land PR={n}, or hand it off")
    return out


def main_green(runs: Callable[[], list[dict[str, Any]]] = owner_notify.check_runs) -> bool:
    """True when the newest finished push or scheduled check run on main passed; a gh error keeps main red."""
    try:
        done = [r for r in runs() if r.get("status") == "completed" and r.get("event") in ("push", "schedule")]
    except (OSError, RuntimeError, ValueError):
        return False
    return bool(done) and done[0].get("conclusion") == "success"


def kept_worktrees(entries: Iterable[Any]) -> list[str]:
    out = []
    for e in entries:
        if not isinstance(e, Mapping) or e.get("action") != "kept" or e.get("reason") in owner_notify.LIVE_WORK:
            continue
        name = os.path.basename(str(e.get("path", "")).rstrip("/"))
        out.append(f"  worktree {name} kept by the sweep ({e.get('reason')}): look, then make wt-rm WT={name}")
    return out


def grab_lines(
    prs: list[dict] | str,
    now: datetime | None = None,
    folder: Path | None = None,
    green: Callable[[], bool] = main_green,
) -> list[str]:
    now = now or datetime.now().astimezone()
    try:
        evs = list(events.read((now - EVENTS_BACK).date(), folder, kinds=("land", "notice")))
    except (OSError, ValueError):
        evs = []
    try:
        # why: the sweep raises a pr-unlanded notice once per 7 days, so a 2-day read drops an abandoned PR
        notices = owner_notify.recent_events(now, folder)
    except (OSError, ValueError):
        notices = []
    items = []
    red = main_red(evs)
    # why: main can turn green with no land event (a re-run, a merge outside make land); gh is asked only then
    if red and isinstance(prs, list) and not fixing(prs) and not green():
        items.append(
            f"  main is red ({short(red, 80)}) and no open PR says so: fix it in a PR whose body has Fixes main red: <run URL>"
        )
    if isinstance(prs, list):
        items += unlanded(notices, prs, now)
    items += ["  " + line for line in drop_lines()]
    items += kept_worktrees(owner_notify.read_report(owner_notify.SWEEP_REPORT, now))
    if not items:
        return ["Up for grabs: none"]
    return [f"Up for grabs ({len(items)}; cross-project work nobody owns, first to claim it takes it):", *items]
