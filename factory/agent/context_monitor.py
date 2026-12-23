"""Context gauge, forecast and recap draft: lane L1 of wiki/projects/factory-features.md."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

MILESTONE = 30  # why: ladder.md: at a milestone the session may clear
NAME_HANDOFF = 50  # why: ladder.md: the session names its hand-off point
HANDOFF = 70  # why: ladder.md: launch nothing new, hand off now
FORECAST_AT = 60  # why: factory-features L1: say the forecast line when it crosses this
HORIZON = timedelta(minutes=30)
WINDOW = timedelta(minutes=60)
MIN_SPAN = timedelta(minutes=10)  # why: a rate over less than this is noise
FRESH = timedelta(minutes=30)
KEEP = 12
SESSION = re.compile(r"\A[A-Za-z0-9_-]{1,128}\Z")
MAX_RECAP = 1400  # why: clear_session.MAX_HANDOVER; the recap shows inline at session start
CLEAR_STEPS = (NAME_HANDOFF, HANDOFF)
REARM = 10  # why: a step is said again only after the reading fell this far under it, so a 50-49-50 wobble stays quiet
CLEAR_SELF = "write the handover and run make clear-self HANDOVER=<file> TASKS=closed as the last action of the turn"
DRAFT_FRESH_SECONDS = 600  # why: a Stop within 10 minutes of an untouched draft skips the git and gh rebuild


def base_dir() -> Path:
    return Path(os.environ.get("HART_CACHE") or Path.home() / ".cache" / "hart")


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def reading(session: str, now: datetime, base: Path | None = None) -> int | None:
    # why: a reading nobody rewrote for FRESH belongs to a session that stopped, so no gauge
    if not SESSION.match(session):
        return None
    data = read_json((base or base_dir()) / "statusline" / f"{session}.json")
    entry = data.get("*") if isinstance(data, dict) else None
    if not isinstance(entry, dict) or not isinstance(entry.get("pct"), int):
        return None
    try:
        at = datetime.fromisoformat(str(entry.get("at")))
    except ValueError:
        return None
    return entry["pct"] if at.tzinfo and now - at <= FRESH else None


def step(pct: int) -> str:
    if pct >= HANDOFF:
        return f"{HANDOFF}% or more: launch nothing new, hand off now with make clear-self"
    if pct >= NAME_HANDOFF:
        return f"{NAME_HANDOFF}% or more: name the hand-off point and work to it, then make clear-self"
    if pct >= MILESTONE:
        return f"{MILESTONE}% or more: clear at the next milestone with make clear-self"
    return "below the first step"


def gauge_line(pct: int | None) -> str:
    if pct is None:
        return "Context gauge: no reading yet (the status line writes one after the first reply)."
    return f"Context gauge: {pct}% of the window ({step(pct)}; ladder in .claude/skills/session-lifecycle/ladder.md)."


def forecast(points: list[tuple[datetime, int]], now: datetime) -> int | None:
    recent = [(at, p) for at, p in points if now - at <= WINDOW]
    if len(recent) < 2 or recent[-1][0] - recent[0][0] < MIN_SPAN:
        return None
    minutes = (recent[-1][0] - recent[0][0]).total_seconds() / 60
    rate = max(0.0, (recent[-1][1] - recent[0][1]) / minutes)
    return round(recent[-1][1] + rate * HORIZON.total_seconds() / 60)


def trend_path(session: str, base: Path) -> Path:
    return base / "context-monitor" / f"{session}.json"


def load_trend(path: Path) -> tuple[list[tuple[datetime, int]], bool, set[int]]:
    data = read_json(path)
    data = data if isinstance(data, dict) else {}
    points: list[tuple[datetime, int]] = []
    for row in data.get("points", []) if isinstance(data.get("points"), list) else []:
        try:
            points.append((datetime.fromisoformat(row[0]), int(row[1])))
        except (TypeError, IndexError, ValueError):
            continue
    told = data.get("told")
    steps = {t for t in told if t in CLEAR_STEPS} if isinstance(told, list) else set()
    return points, bool(data.get("notified")), steps


def save_trend(path: Path, points: list[tuple[datetime, int]], notified: bool, told: set[int] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    rows = [[at.isoformat(), p] for at, p in points[-KEEP:]]
    body = {"points": rows, "notified": notified, "told": sorted(told or ())}
    tmp.write_text(json.dumps(body), encoding="utf-8")
    os.replace(tmp, path)


def clear_order(pct: int, told: set[int]) -> str:
    # why: owner rule 2026-12-21: from 50% clear at the next milestone, from 70% clear at once; each said once per climb
    due = [t for t in CLEAR_STEPS if pct >= t]
    if not due or max(due) in told:
        return ""
    told.update(due)
    if max(due) >= HANDOFF:
        return (
            f"Context is {pct}% ({HANDOFF}% or more): clear this session now. Launch nothing new, stop what runs, "
            f"then {CLEAR_SELF}."
        )
    return (
        f"Context is {pct}% ({NAME_HANDOFF}% or more): clear this session at the next milestone. Name that milestone, "
        f"start nothing that outlasts it, and there {CLEAR_SELF}."
    )


def check_forecast(session: str, now: datetime, base: Path | None = None, cwd: Path | None = None) -> str:
    # why: one forecast line and one clear order per step per climb; a clear (the reading falls by MILESTONE) arms them again
    base = base or base_dir()
    pct = reading(session, now, base)
    if pct is None:
        return ""
    path = trend_path(session, base)
    points, notified, told = load_trend(path)
    if points and pct < points[-1][1] - MILESTONE:
        points, notified, told = [], False, set()
    told = {t for t in told if pct > t - REARM}  # why: a compact that lands at 30% or so arms the steps above it again
    if not points or points[-1][1] != pct:
        points.append((now, pct))
    ahead = forecast(points, now)
    parts = [clear_order(pct, told)]
    if not notified and (pct >= FORECAST_AT or (ahead is not None and ahead >= FORECAST_AT)):
        notified = True
        # why: the line names a draft, so the draft exists before the line is sent; no PushNotification (owner, 2026-12-23)
        draft = write_draft(cwd or Path("."), session, base)
        where = f" and the recap draft path {draft}" if draft else ""
        parts.append(
            f"Context is {pct}% and forecast to reach {max(pct, ahead or 0)}% within "
            f"{int(HORIZON.total_seconds() // 60)} minutes (said at {FORECAST_AT}%). "
            f"Keep that line{where} for the /clear recap. {step(pct)}."
        )
    save_trend(path, points, notified, told)
    return " ".join(p for p in parts if p)


def draft_dir(base: Path | None = None) -> Path:
    return (base or base_dir()) / "recap-drafts"


def tail_line(text: str) -> str:
    lines = [ln.strip("-* ").strip() for ln in text.splitlines() if ln.strip() and not ln.startswith("#")]
    return lines[-1] if lines else "none"


def newest_note(cwd: Path) -> Path | None:
    notes = sorted((cwd / ".claude" / "progress").glob("*.md"), key=lambda p: p.stat().st_mtime)
    return notes[-1] if notes else None


def open_prs(cwd: Path) -> str:
    head = branch(cwd)
    if not head:
        return "none known (no branch)"  # why: gh treats an empty --head as no filter and lists every open PR
    try:
        done = subprocess.run(
            ["gh", "pr", "list", "--head", head, "--state", "open", "--json", "number,title"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        rows = json.loads(done.stdout or "[]")
    except (OSError, ValueError, subprocess.SubprocessError):
        return "none known (gh did not answer)"
    return "; ".join(f"#{r['number']} {r['title']}" for r in rows if isinstance(r, dict)) or "none"


def branch(cwd: Path) -> str:
    try:
        done = subprocess.run(
            ["git", "branch", "--show-current"], cwd=cwd, capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip()


def draft_recap(cwd: Path, session: str, prs: str | None = None) -> str:
    note = newest_note(cwd)
    text = note.read_text(encoding="utf-8", errors="replace") if note else ""
    goal = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.strip()), "none")
    body = (
        f"## Goal\n{goal}\n\n## Decisions\nnone (edit before use)\n\n"
        f"## Open PRs\n{open_prs(cwd) if prs is None else prs}\n\n## Next step\n{tail_line(text)}\n"
    )
    return body[:MAX_RECAP]


def write_draft(
    cwd: Path,
    session: str,
    base: Path | None = None,
    prs: str | None = None,
    rebuild: bool = False,
) -> Path | None:
    # why: the session edits the draft; a later Stop must not wipe it, so a changed file is left alone
    if not SESSION.match(session):
        return None
    path = draft_dir(base) / f"{session}.md"
    mark = path.with_suffix(".sha")
    if path.exists():
        try:
            current = hashlib.sha256(path.read_bytes()).hexdigest()
            if not mark.exists() or mark.read_text(encoding="utf-8").strip() != current:
                return path
            # why: Stop fires often; git and gh cost seconds, so an untouched fresh draft is kept
            if not rebuild and time.time() - path.stat().st_mtime < DRAFT_FRESH_SECONDS:
                return path
        except OSError:
            return path
    path.parent.mkdir(parents=True, exist_ok=True)
    text = draft_recap(cwd, session, prs)
    path.write_text(text, encoding="utf-8")
    mark.write_text(hashlib.sha256(text.encode("utf-8")).hexdigest(), encoding="utf-8")
    return path
