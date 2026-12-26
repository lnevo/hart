# why: lane W9a of wiki/projects/rerail.md; the text of make capacity, one line per pool, from the readers that exist
from __future__ import annotations

import json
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

hartlib.root.use("factory/status", "factory/agent")
import api_pace  # noqa: E402
import budget_forecast  # noqa: E402
import headquarters  # noqa: E402
import launch_log  # noqa: E402
import plan_usage  # noqa: E402

if TYPE_CHECKING:
    from capacity import Remote, Snapshot

FRESH = headquarters.CURSOR_FRESH
JOBS = "Documents/Railroad org/jobs"
# why: what a missing, damaged or locked source raises; that pool then says so and the others still print
UNREADABLE = (OSError, ValueError, LookupError, TypeError, AttributeError, ArithmeticError, RuntimeError)
UNREADABLE += (subprocess.SubprocessError,)


class Pool(NamedTuple):
    state: Literal["free", "busy", "blocked", "no reading"]
    why: str
    read: str = ""


def _env_path(name: str, default: str) -> Path:
    return Path(os.environ.get(name) or Path.home() / default)


def _ago(at: float | None, now: datetime) -> str:
    return "read at an unknown time" if at is None else f"read {plan_usage.ago(now.timestamp() - at)} ago"


def mac(snap: Snapshot) -> Pool:
    return Pool("free" if snap.free_light or snap.free_heavy else "busy", snap.line(), "read now")


def windows(box: Remote) -> Pool:
    why = box.line().removeprefix("windows: ").removeprefix("unusable: ")
    why += f"; {box.edit_places} editing places, use not known"
    if box.state == "up":
        return Pool("free" if box.free else "busy", why, "read under 30 s ago")
    if box.state == "unset":
        return Pool("no reading", why)
    return Pool("blocked", why, "read now, not probed" if box.state == "operating" else "read under 30 s ago")


def plan(now: datetime) -> Pool:
    saved = plan_usage.load(plan_usage.usage_path())
    shown = [w for k in plan_usage.WINDOWS if isinstance(w := saved.get(k), dict)]
    if not shown:
        return Pool("no reading", "no session has reported yet (the statusline writes it on each refresh)")
    ts = now.timestamp()
    live = [w for w in shown if w["resets_at"] > ts]
    why = plan_usage.usage_line(saved, now).removeprefix("plan: ")
    # why: use only grows until the reset, so a full window blocks at any age; a low one counts only while fresh
    if any(w["percent"] >= 100 for w in live):
        return Pool("blocked", why)
    fresh = any(ts - w["observed_at"] <= plan_usage.STALE.total_seconds() for w in live)
    return Pool("free" if fresh else "no reading", why)


def api(now: datetime) -> Pool:
    reading = api_pace.reading_now(now)
    if isinstance(reading, str):
        return Pool("no reading", reading)
    read = _ago(reading.at.timestamp(), now)
    checked, launches = api_pace.books(now, reading, launch_log.log_path(), api_pace.jobs_dir())
    if why := api_pace.unusable(now, checked):
        return Pool("blocked", why, read)
    day = budget_forecast.daily(launches, now, reading)
    running = api_pace._running(api_pace.jobs_dir(), now)
    room = min(day.budget, api_pace.default_total_cap()) - day.spent - sum(running.values())
    why = f"{api_pace.usage_line(now, reading, launches).removeprefix('API: ')}; {len(running)} job(s) running"
    if room <= 0:
        return Pool("blocked", f"no room in today's budget; {why}", read)
    return Pool("busy" if len(running) >= api_pace.MAX_RUNNING else "free", why, read)


def _metered(pool: dict[str, int | float], at: float | None, now: datetime) -> Pool:
    used, read = pool["used_percentage"], _ago(at, now)
    reset = datetime.fromtimestamp(pool["resets_at"], now.tzinfo)
    why = f"{used:g}% used, resets {reset:%a %m-%d %H:%M}"
    if used >= 100:
        return Pool("blocked", why, read)
    if at is None or now.timestamp() - at > FRESH.total_seconds():
        return Pool("no reading", f"the last one is over 48 h old ({why})", read)
    return Pool("free", why, read)


def codex(now: datetime) -> Pool:
    folder = _env_path("HART_CODEX_DIR", ".codex/sessions")
    usage = _env_path("HART_CODEX_USAGE", f"{JOBS}/codex-usage/usage.json")
    found = [r for r in (headquarters._session_reading(folder), headquarters._owner_reading(usage, now)) if r]
    if not found:
        return Pool("no reading", "no Codex session log or usage file with a weekly limit in it")
    at = max(r[0] for r in found)
    pool = headquarters.codex_pool(folder, now, usage)
    if pool is None:
        return Pool("no reading", "the last one is past its weekly reset or has no weekly percent", _ago(at, now))
    return _metered(pool, at, now)


def grok(now: datetime) -> Pool:
    usage = _env_path("HART_CURSOR_USAGE", f"{JOBS}/cursor-usage/usage.json")
    if not usage.is_file():
        return Pool("no reading", "no usage file from the Grok meter")
    at = headquarters._stamp(json.loads(usage.read_text(encoding="utf-8"))["checked_at"])
    pool = headquarters.cursor_pool(usage, now)
    if pool is None:
        return Pool("no reading", "the last one is over 48 h old, past its reset or not valid", _ago(at, now))
    return _metered(pool, at, now)


def cloud() -> Pool:
    return Pool("no reading", "no source a script can read; check the cloud sessions by hand")


def _line(name: str, read: Callable[[], Pool]) -> str:
    try:
        pool = read()
    except UNREADABLE as err:
        pool = Pool("no reading", f"its source could not be read ({type(err).__name__})")
    return f"{name}: {pool.state}: {pool.why}" + (f"; {pool.read}" if pool.read else "")


def lines(snapshot: Callable[[], Snapshot], remote: Callable[[], Remote], now: datetime | None = None) -> list[str]:
    at = now or datetime.now().astimezone()
    pools: dict[str, Callable[[], Pool]] = {
        "mac": lambda: mac(snapshot()),
        "windows": lambda: windows(remote()),
        "claude plan": lambda: plan(at),
        "api": lambda: api(at),
        "codex": lambda: codex(at),
        "grok": lambda: grok(at),
        "cloud": cloud,
    }
    return [_line(name, read) for name, read in pools.items()]
