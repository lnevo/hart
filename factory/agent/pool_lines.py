# why: lane W9a of wiki/projects/rerail.md; the text of make capacity, one line per pool, from the readers that exist
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", root=hartlib.root.find_root(__file__))  # why: build copy
import api_pace  # noqa: E402
import budget_forecast  # noqa: E402
import doing  # noqa: E402
import engineer  # noqa: E402
import headquarters  # noqa: E402
import launch_log  # noqa: E402
import plan_usage  # noqa: E402

if TYPE_CHECKING:
    from capacity import Remote, Snapshot

FRESH = headquarters.CURSOR_FRESH
# why: what a missing, damaged or locked source raises; that pool then says so and the others still print
UNREADABLE: tuple[type[Exception], ...] = (OSError, ValueError, LookupError, TypeError, AttributeError)
UNREADABLE += (ArithmeticError, RuntimeError, ImportError, subprocess.SubprocessError)

CREW = "outside crew: read-only, from a brief, never the repo"
CREDIT = f"promo credit, lost if not used by {budget_forecast.USE_ALL_BY[:10]}"
SUITS = {
    "edit": {
        "windows": "an agent in the box's WSL, landed from the Mac",
        "mac": "an agent in a worktree here",
        "cloud": "repo-only work, ends in a draft PR",
        "api": CREDIT,
    },
    "review": {"codex": CREW, "grok": CREW, "mac": "an agent here", "cloud": "repo-only work", "api": CREDIT},
    "heavy": {"windows": "takes the load off the Mac", "mac": "runs here in the heavy slot"},
    "measure": {
        "grok": CREW,
        "codex": CREW,
        "windows": "an agent in the box's WSL",
        "mac": "an agent here",
        "cloud": "repo-only work",
        "api": CREDIT,
    },
}
ON_PLAN = ("cloud", "windows", "mac")


class Pool(NamedTuple):
    state: Literal["free", "busy", "blocked", "no reading"]
    why: str
    read: str = ""
    page: str = ""  # why: the words for the public page; `why` can name a host, a path or a command
    at: float | None = None


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or Path.home() / default)


def _ago(at: float | None, now: datetime) -> str:
    return "read at an unknown time" if at is None else f"read {plan_usage.ago(now.timestamp() - at)} ago"


def mac(snap: Snapshot, now: datetime) -> Pool:
    page = f"{snap.free_light} light or {snap.free_edit} editing agents free, {snap.free_heavy} heavy jobs free"
    free = snap.free_light or snap.free_heavy
    return Pool("free" if free else "busy", snap.line(), "read now", page, now.timestamp())


def windows(box: Remote, now: datetime) -> Pool:
    why = box.line().removeprefix("windows: ").removeprefix("unusable: ")
    why += f"; {box.edit_places} editing places, use not known"
    ts = now.timestamp()
    if box.state == "up":
        page = f"{box.free} of {box.slots} job slots free"
        return Pool("free" if box.free else "busy", why, "read under 30 s ago", page, ts)
    if box.state == "unset":
        return Pool("no reading", why, page="not set up")
    if box.state == "operating":
        return Pool("blocked", why, "read now, not probed", "the operating flag is set", ts)
    return Pool("blocked", why, "read under 30 s ago", "it did not answer", ts)


def plan(now: datetime) -> Pool:
    saved = plan_usage.load(plan_usage.usage_path())
    shown = [w for k in plan_usage.WINDOWS if isinstance(w := saved.get(k), dict)]
    if not shown:
        return Pool("no reading", "no session has reported yet (the statusline writes it on each refresh)")
    if not all(math.isfinite(w["percent"]) for w in shown):
        raise ValueError("a percent that is no number")
    ts = now.timestamp()
    live = [w for w in shown if w["resets_at"] > ts]
    why = plan_usage.usage_line(saved, now).removeprefix("plan: ")
    page = ", ".join(f"{'week' if w is saved.get('seven_day') else '5 hours'} {w['percent']:g}% used" for w in live)
    at = max(w["observed_at"] for w in shown)
    # why: use only grows until the reset, so a full window blocks at any age; a low one counts only while fresh
    if any(w["percent"] >= 100 for w in live):
        return Pool("blocked", why, page=page, at=at)
    fresh = any(ts - w["observed_at"] <= plan_usage.STALE.total_seconds() for w in live)
    return Pool("free" if fresh else "no reading", why, page=page, at=at)


def api(now: datetime) -> Pool:
    reading = api_pace.reading_now(now)
    if isinstance(reading, str):
        return Pool("no reading", reading)
    at = reading.at.timestamp()
    typed = f"${reading.balance:.2f} typed by hand {reading.at:%a %m-%d %H:%M}"
    checked, launches = api_pace.books(now, reading, launch_log.log_path(), api_pace.jobs_dir())
    if why := api_pace.unusable(now, checked):
        return Pool("blocked", why, typed, "the balance or the launch log cannot be used", at)
    day = budget_forecast.daily(launches, now, reading)
    typed += f" ({plan_usage.ago(now.timestamp() - at)} ago)"
    read = f"{typed}, less the ${reading.balance - day.left:.2f} the launcher logged since then, counted now"
    running = api_pace._running(api_pace.jobs_dir(), now)
    room = min(day.budget, api_pace.default_total_cap()) - day.spent - sum(running.values())
    why = f"{api_pace.usage_line(now, reading, launches).removeprefix('API: ')}; {len(running)} job(s) running"
    if room <= 0:
        return Pool("blocked", f"no room in today's budget; {why}", read, "no room in today's budget", at)
    page = f"${day.spent:.2f} of ${day.budget:.2f} spent today, {len(running)} jobs running"
    return Pool("busy" if len(running) >= api_pace.MAX_RUNNING else "free", why, read, page, at)


def _metered(pool: dict[str, int | float], at: float | None, now: datetime) -> Pool:
    used, read = pool["used_percentage"], _ago(at, now)
    reset = datetime.fromtimestamp(pool["resets_at"], now.tzinfo)
    why = f"{used:g}% used, resets {reset:%a %m-%d %H:%M}"
    if used >= 100:
        return Pool("blocked", why, read, why, at)
    if at is None or now.timestamp() - at > FRESH.total_seconds():
        return Pool("no reading", f"the last one is over 48 h old ({why})", read, why, at)
    return Pool("free", why, read, why, at)


def codex(now: datetime) -> Pool:
    folder = _env_path("HART_CODEX_DIR", ".codex/sessions")
    usage = headquarters.usage_file("HART_CODEX_USAGE", "codex.json")
    found = [r for r in (headquarters._session_reading(folder), headquarters._owner_reading(usage, now)) if r]
    if not found:
        return Pool("no reading", "no Codex session log or usage file with a weekly limit in it")
    at = max(r[0] for r in found)
    pool = headquarters.codex_pool(folder, now, usage)
    if pool is None:
        return Pool("no reading", "the last one is past its weekly reset or has no weekly percent", _ago(at, now))
    return _metered(pool, at, now)


def grok(now: datetime) -> Pool:
    usage = headquarters.usage_file("HART_CURSOR_USAGE", "cursor.json")
    if not usage.is_file():
        return Pool("no reading", "no usage file from the Grok meter")
    at = headquarters._stamp(json.loads(usage.read_text(encoding="utf-8"))["checked_at"])
    pool = headquarters.cursor_pool(usage, now)
    if pool is None:
        return Pool("no reading", "the last one is over 48 h old, past its reset or not valid", _ago(at, now))
    return _metered(pool, at, now)


def cloud(now: datetime) -> Pool:
    told = engineer.ask(now)
    if told is None:
        return Pool("no reading", "GitHub was not read", page="GitHub was not read")
    groups: dict[str, list[str]] = {"idle": [], "with a job": [], "not sure": []}
    last: dict[str, list[float]] = {name: [] for name in groups}
    for row in doing.engineers(told):
        if row.name != "Cloud Engineer 1":  # why: the only one kept (owner, 2026-12-29)
            continue
        group = row.state if row.state in ("idle", doing.UNSURE) else "with a job"
        note = told[1].get(row.name)
        words = [doing.moment(t).timestamp() for t in (row.since, note and note["updatedAt"]) if t]
        about = [row.jobs[0].job] if group == "with a job" else [row.why] if row.why else []
        if words:
            last[group].append(max(words))
            about.append(f"last word {plan_usage.ago(now.timestamp() - max(words))} ago")
        groups[group].append(f"{row.name} ({', '.join(about)})")
    why = "; ".join(f"{group}: {', '.join(names)}" for group, names in groups.items() if names)
    page = ", ".join(f"{len(names)} {group}" for group, names in groups.items() if names)
    known = "idle" if groups["idle"] else "with a job" if groups["with a job"] else ""
    state: Literal["free", "busy", "no reading"] = {"idle": "free", "with a job": "busy"}.get(known, "no reading")
    at = max(last[known], default=None) if known else None
    return Pool(state, why, "from their notes and job comments, GitHub read now", page, at)


def _age_min(at: float | None, now: datetime) -> int | None:
    return None if at is None else max(0, int(now.timestamp() - at) // 60)


def _read(read: Callable[[], Pool], now: datetime) -> Pool:
    try:
        pool = read()
        _age_min(pool.at, now)  # why: a damaged time raises here, where it costs this pool only
        return pool
    except UNREADABLE as err:
        why = f"its source could not be read ({type(err).__name__})"
        return Pool("no reading", why, page="its source could not be read")


def pools(
    snapshot: Callable[[], Snapshot], remote: Callable[[], Remote], at: datetime, only: str = ""
) -> dict[str, Pool]:
    readers: dict[str, Callable[[], Pool]] = {
        "mac": lambda: mac(snapshot(), at),
        "windows": lambda: windows(remote(), at),
        "claude plan": lambda: plan(at),
        "api": lambda: api(at),
        "codex": lambda: codex(at),
        "grok": lambda: grok(at),
        "cloud": lambda: cloud(at),
    }
    return {name: _read(read, at) for name, read in readers.items() if only in ("", name)}


def _room(kind: str, name: str, snapshot: Callable[[], Snapshot], remote: Callable[[], Remote], at: datetime) -> Pool:
    def here() -> Pool:
        snap = snapshot()
        slot = "heavy" if kind == "heavy" else "editing" if kind == "edit" else "light"
        free = {"heavy": snap.free_heavy, "editing": snap.free_edit, "light": snap.free_light}[slot]
        return Pool("free" if free else "busy", "", page=f"{slot} slots free: {free}")

    if name == "mac":
        return _read(here, at)
    pool = pools(snapshot, remote, at, name)[name]
    if name == "windows" and kind != "heavy" and pool.state == "free":
        return pool._replace(page="it answers; use of its editing places not known")
    return pool


def advice(
    kind: str, snapshot: Callable[[], Snapshot], remote: Callable[[], Remote], now: datetime | None = None
) -> list[str]:
    at = now or datetime.now().astimezone()
    suits, order, note = SUITS[kind], list(SUITS[kind]), ""
    if kind != "heavy":
        usage = _read(lambda: plan(at), at)
        try:
            over = plan_usage.week_over(plan_usage.load(plan_usage.usage_path()), at)
        except UNREADABLE:
            over = 0.0
        if usage.state == "blocked":
            order = [name for name in order if name not in ON_PLAN]
            note = f"the Claude plan is used up ({usage.page}), so not {', '.join(ON_PLAN)}"
        elif over > 0:
            order.sort(key=lambda name: name in ON_PLAN)
            note = f"the Claude plan week is {over:.1f} points over its line, so {', '.join(ON_PLAN)} come last"
        elif usage.state == "no reading":
            note = "the Claude plan has no fresh reading"
    picks: list[str] = []
    passed: list[str] = []
    for name in order:
        pool = _room(kind, name, snapshot, remote, at)
        if pool.state == "free":
            picks.append(f"{name}: {suits[name]} ({pool.page})")
        else:
            passed.append(f"{name} {pool.state}" + (f" ({pool.page})" if pool.page else ""))
        if len(picks) == 2:
            break
    first, second = [*picks, "none free now", "none free now"][:2]
    out = [f"{kind}: {first}", f"next best: {second}"]
    if passed:
        out.append(f"passed over: {', '.join(passed)}")
    return [*out, f"why this order: {note}"] if note else out


def lines(snapshot: Callable[[], Snapshot], remote: Callable[[], Remote], now: datetime | None = None) -> list[str]:
    found = pools(snapshot, remote, now or datetime.now().astimezone())
    return [f"{n}: {p.state}: {p.why}" + (f"; {p.read}" if p.read else "") for n, p in found.items()]


def rows(
    snapshot: Callable[[], Snapshot], remote: Callable[[], Remote], now: datetime, only: str = ""
) -> list[dict[str, object]]:
    """The same pools for the public page (headquarters.json)."""
    return [
        {
            "name": name,
            "state": p.state,
            "why": p.page,
            "age_min": _age_min(p.at, now),
        }
        for name, p in pools(snapshot, remote, now, only).items()
    ]
