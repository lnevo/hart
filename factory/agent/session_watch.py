#!/usr/bin/env hart-python
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
import plistlib
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402

hartlib.root.use("factory/agent")
import clear_session  # noqa: E402
import context_monitor  # noqa: E402
import pr_owner  # noqa: E402
import pr_unlanded  # noqa: E402
import session_inbox  # noqa: E402
import session_line  # noqa: E402
import session_registry  # noqa: E402

LABEL = "com.hartrailroad.sessionwatch"
INTERVAL = 180
BAND_FROM = context_monitor.NAME_HANDOFF
FIRM_FROM = context_monitor.HANDOFF
FRESH = timedelta(minutes=30)  # why: a statusline file nobody rewrote this long belongs to a session that is gone
DESK_STALE = timedelta(minutes=60)
BUDGET = 200.0
BUDGET_STEPS = (50, 75, 90)
BUDGET_ZONE = ZoneInfo("America/New_York")
WEEK_START = (3, 19)  # why: the budget week starts Thursday (weekday 3) at 19:00 local to BUDGET_ZONE
DONE = ("success", "error_max_budget_usd", "error_max_turns", "no result event")
PLAN_EVERY = timedelta(minutes=30)  # why: the plan token scan reads today's transcripts; twice an hour is enough
ID_TIME = re.compile(r"\A(\d{8}-\d{6})")
HANDOFF_DROP = 30  # why: a context that falls this many points between two runs was cleared, i.e. handed off
DESK = "desk"
SUPER = "superintendent"
COVERS = {"lead": DESK, DESK: SUPER, "other": DESK}
GH_TIMEOUT = 8.0
CLEAR_SELF = "write the handover and run make clear-self HANDOVER=<file> TASKS=closed as the last action of the turn"


@dataclass(frozen=True)
class Session:
    sid: str
    name: str
    role: str
    pct: int
    pid: int = 0

    @property
    def key(self) -> str:
        return session_inbox.slug(self.role if self.role in (DESK, SUPER) else self.name)


@dataclass(frozen=True)
class Alert:
    key: str
    to: str
    text: str


@dataclass
class Ctx:
    base: Path
    now: datetime
    root: Path = field(default_factory=lambda: hartlib.root.REPO_ROOT)
    sessions: list[Session] = field(default_factory=list)
    state: dict[str, Any] = field(default_factory=dict)
    gh: Callable[[], list[dict[str, Any]]] = lambda: pr_unlanded.list_open(GH_TIMEOUT)
    view: Callable[[int], str] = lambda n: gh_state(n)


def gh_state(number: int) -> str:
    done = pr_owner.run_cmd(["gh", "pr", "view", str(number), "--json", "state"], timeout=GH_TIMEOUT)
    try:
        return str(json.loads(done.stdout).get("state") or "")
    except (ValueError, AttributeError):
        return ""


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def parse_at(text: Any) -> datetime | None:
    try:
        at = datetime.fromisoformat(str(text))
    except ValueError:
        return None
    return at if at.tzinfo else None


def event_states(log: Path) -> dict[str, tuple[str, str]]:
    # why: lines are <ts> <8-char id> <name> <new|cleared|ended ...>; the last line of an id says whether it lives
    out: dict[str, tuple[str, str]] = {}
    try:
        rows = log.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for row in rows:
        f = row.split("\t")
        if len(f) >= 4:
            out[f[1]] = (f[2], f[3])
    return out


def desk_holders(base: Path) -> dict[str, str]:
    # why: desk-state.md names the holder by registry name or hart-xx id; both are kept, slugged, so either matches
    try:
        head = (base / "desk-state.md").read_text(encoding="utf-8")[:600]
    except OSError:
        return {}
    found: dict[str, str] = {}
    if m := re.search(r"Holder:\s*([^(\n.]+?)\s*(?:[(.\n]|$)", head):
        found[session_inbox.slug(m.group(1))] = DESK
    if m := re.search(r"Holder:[^\n]*?\((hart-[0-9a-f]+)", head):
        found[session_inbox.slug(m.group(1))] = DESK
    if m := re.search(r"Superintendent:\s*([^\s(,.]+)", head):
        found[session_inbox.slug(m.group(1))] = SUPER
    return found


NAME_ROLES = {"dispatcher": DESK, "desk": DESK, "superintendent": SUPER}


def role_of(name: str, holders: dict[str, str], leads: list[str]) -> str:
    slug = session_inbox.slug(name)
    if role := holders.get(slug) or NAME_ROLES.get(slug):
        return role
    return "lead" if leads or slug.endswith("-lead") else "other"


def live_sessions(base: Path, now: datetime, root: Path, registry: Path | None = None) -> list[Session]:
    events = event_states(Path(os.environ.get("HART_SESSION_EVENTS") or base / "session-events.log"))
    entries = {}
    for f in (registry or session_registry.sessions_dir()).glob("*.json"):
        data = read_json(f)
        if isinstance(data, dict) and isinstance(data.get("sessionId"), str):
            entries[data["sessionId"]] = data
    holders, out = desk_holders(base), []
    for f in sorted((base / "statusline").glob("*.json")):
        data = read_json(f)
        reading = data.get("*") if isinstance(data, dict) else None
        if not isinstance(reading, dict) or not isinstance(reading.get("pct"), int):
            continue
        at = parse_at(reading.get("at"))
        if at is None or now - at > FRESH:
            continue
        entry = entries.get(f.stem, {})
        known = events.get(f.stem[:8], ("", ""))
        name = str(entry.get("name") or "").strip() or known[0]
        pid = int(entry.get("pid") or 0)
        if known[1] == "ended" or not name or name == "-" or (entry and not session_registry.alive(pid)):
            continue
        leads = session_line.lead_of({name}, root / session_line.PAGES)
        role = role_of(name, holders, leads)
        out.append(Session(f.stem, name, role, reading["pct"], pid))
    return out


def context_checks(ctx: Ctx) -> list[Alert]:
    # why: one alert per session per 10-point band; below the first band the memory of it is dropped
    bands: dict[str, int] = ctx.state.setdefault("bands", {})
    out = []
    for s in ctx.sessions:
        if s.pct < BAND_FROM:
            bands.pop(s.sid, None)
            continue
        band = s.pct // 10
        if bands.get(s.sid) == band:
            continue
        bands[s.sid] = band
        cover = COVERS.get(s.role, DESK)
        if s.pct >= FIRM_FROM:
            text = f"Context {s.pct}%. Launch nothing new and hand off now: stop what runs, then {CLEAR_SELF}."
        else:
            text = (
                f"Context {s.pct}%. Name your hand-off point (the next milestone) and work to it; there, {CLEAR_SELF}."
            )
        out.append(Alert(f"ctx:{s.sid}:{band}", s.key, text))
        if s.key != cover:
            out.append(
                Alert(
                    f"ctx-cover:{s.sid}:{band}",
                    cover,
                    f"{s.name} ({s.role}) is at context {s.pct}% and was told to clear itself (make clear-self).",
                )
            )
    return out


def pr_checks(ctx: Ctx) -> list[Alert]:
    try:
        prs = ctx.gh()
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError):
        return []
    out, now_open = [], sorted(p["number"] for p in prs if isinstance(p.get("number"), int))
    for pr in prs:
        n = pr.get("number")
        if isinstance(n, int) and str(pr.get("headRefName", "")).startswith(pr_unlanded.BRANCH_PREFIX):
            if pr_owner.failing(pr.get("statusCheckRollup")):
                out.append(Alert(f"pr-red:{n}", DESK, f"PR #{n} went red: look at its checks."))
    for n, line in pr_unlanded.unlanded(prs, ctx.now):
        out.append(Alert(f"pr-orphan:{n}", DESK, f"{line}"))
    gone = [n for n in ctx.state.get("open_prs", []) if n not in now_open][:10]
    out += [Alert(f"pr-merged:{n}", DESK, f"PR #{n} merged.") for n in gone if ctx.view(n) == "MERGED"]
    ctx.state["open_prs"] = now_open
    return out


def ledger_rows(base: Path) -> list[dict[str, str]]:
    try:
        lines = (base / "api-jobs" / "ledger.tsv").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    names = ("id", "agent", "status", "cost_usd", "turns", "seconds")
    return [dict(zip(names, ln.split("\t"), strict=False)) for ln in lines[1:] if ln.count("\t") >= 3]


def job_checks(ctx: Ctx) -> list[Alert]:
    # why: the first run only records the finished jobs; the ledger holds days of history that is not news
    first = "jobs_seen" not in ctx.state
    seen: list[str] = ctx.state.setdefault("jobs_seen", [])
    out = []
    for row in ledger_rows(ctx.base):
        if row["id"] in seen or row.get("status") not in DONE:
            continue
        seen.append(row["id"])
        if first:
            continue
        what = "hit its cap" if row["status"].startswith("error_max") else "finished"
        out.append(
            Alert(
                f"job:{row['id']}",
                DESK,
                f"API job {row['id']} ({row.get('agent', '?')}) {what}: {row['status']}, ${float(row.get('cost_usd') or 0):.2f}.",
            )
        )
    return out


def week_start(now: datetime) -> datetime:
    local = now.astimezone(BUDGET_ZONE)
    start = local.replace(hour=WEEK_START[1], minute=0, second=0, microsecond=0)
    start -= timedelta(days=(local.weekday() - WEEK_START[0]) % 7)
    return start - timedelta(days=7) if start > local else start


def job_time(job_id: str) -> datetime | None:
    m = ID_TIME.match(job_id)
    if not m:
        return None
    return datetime.strptime(m.group(1), "%Y%m%d-%H%M%S").astimezone()


def week_spend(base: Path, now: datetime) -> tuple[float, int]:
    start, total, jobs = week_start(now), 0.0, 0
    for row in ledger_rows(base):
        at = job_time(row["id"])
        if at is not None and at >= start:
            try:
                total += float(row.get("cost_usd") or 0)
            except ValueError:
                continue
            jobs += 1
    return total, jobs


def budget_checks(ctx: Ctx) -> list[Alert]:
    spend, _ = week_spend(ctx.base, ctx.now)
    week = week_start(ctx.now).date().isoformat()
    sent: list[str] = ctx.state.setdefault("budget_sent", [])
    due = [t for t in BUDGET_STEPS if spend >= BUDGET * t / 100]
    fresh = [t for t in due if f"{week}:{t}" not in sent]
    sent += [f"{week}:{t}" for t in due]
    if not fresh:
        return []
    return [
        Alert(
            f"budget:{week}:{max(fresh)}",
            SUPER,
            f"API spend this budget week is ${spend:.0f} of ${BUDGET:.0f} ({max(fresh)}% crossed; week began Thursday {week} 19:00 ET).",
        )
    ]


def desk_checks(ctx: Ctx) -> list[Alert]:
    try:
        mtime = (ctx.base / "desk-state.md").stat().st_mtime
    except OSError:
        return []
    age = ctx.now - datetime.fromtimestamp(mtime).astimezone()
    if age < DESK_STALE or not any(s.role == "lead" for s in ctx.sessions):
        return []
    return [
        Alert(
            f"desk-stale:{int(mtime)}",
            DESK,
            f"desk-state.md has not changed in {int(age.total_seconds() // 60)} min while leads are live: update it.",
        )
    ]


CHECKS: list[Callable[[Ctx], list[Alert]]] = [context_checks, pr_checks, job_checks, budget_checks, desk_checks]


def clearing_itself(pid: int, w: clear_session.World) -> bool:
    # why: an unused marker past READY_TTL (dry run, plain clear-ready, dead waiter) clears nothing; alerts type
    marker = clear_session.read_json(clear_session.marker_path(pid, w.env))
    if marker is None or marker.get("used") or marker.get("why"):
        return False
    at = clear_session.parse_at(marker.get("at"))
    return at is not None and at.tzinfo is not None and timedelta(0) <= w.now() - at <= clear_session.READY_TTL


def type_line(key: str, ctx: Ctx, w: clear_session.World) -> str:
    # why: reuses clear_session's tty lookup, screen read and refusal on a non-empty input line; typed text is a pointer only
    pid = next((s.pid for s in ctx.sessions if s.key == key and s.pid), 0)
    if not pid:
        return "no live session"
    if clearing_itself(pid, w):
        return "clearing itself"  # why: typing would make it busy, and its clear-self waiter would give up
    try:
        tty = clear_session.tty_of(pid, w)
        if not clear_session.screen_input_empty(tty, w):
            return "input line not empty"
        clear_session.iterm(tty, "type", w, f"Session watch: unread alerts, run make inbox-wait ROLE={key}")
    except clear_session.Refused as err:
        return str(err)
    return ""


def deliver(alerts: list[Alert], ctx: Ctx, type_into_tabs: bool, w: clear_session.World | None = None) -> list[str]:
    sent: list[str] = ctx.state.setdefault("sent", [])
    log, typed = [], set()
    for a in alerts:
        if a.key in sent:
            continue
        sent.append(a.key)
        session_inbox.append(a.to, f"[session-watch {ctx.now:%H:%M}] {a.text}", ctx.base)
        log.append(f"{a.to}: {a.text}")
        if type_into_tabs and a.to not in typed and not session_inbox.waiting(a.to, ctx.base):
            typed.add(a.to)
            if why := type_line(a.to, ctx, w or clear_session.World()):
                log.append(f"  not typed into {a.to}: {why}")
    del sent[:-500]
    return log


def run_once(ctx: Ctx, type_into_tabs: bool = False, w: clear_session.World | None = None) -> list[str]:
    alerts: list[Alert] = []
    for check in CHECKS:
        try:
            alerts += check(ctx)
        except Exception as err:  # noqa: BLE001  # why: one failing check never stops the others or the usage line
            print(f"session-watch: {check.__name__} failed: {err}", file=sys.stderr)
    return deliver(alerts, ctx, type_into_tabs, w)


def state_path(base: Path) -> Path:
    return base / "session-watch" / "state.json"


def usage_path(base: Path) -> Path:
    return base / "session-watch" / "usage.jsonl"


def plan_tokens(ctx: Ctx) -> dict[str, dict[str, int]] | None:
    # why: ctx_measure scans transcripts; only today's files, and only when the last scan is older than PLAN_EVERY
    import ctx_measure

    last = parse_at(ctx.state.get("plan_at"))
    if last and ctx.now - last < PLAN_EVERY:
        return None
    lo = ctx.now.replace(hour=0, minute=0, second=0, microsecond=0)
    days: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for path in sorted(ctx_measure.PROJECTS.glob("*.jsonl")):
        if datetime.fromtimestamp(path.stat().st_mtime).astimezone() >= lo:
            ctx_measure.scan(path, lo, lo + timedelta(days=1), days)
    ctx.state["plan_at"] = ctx.now.isoformat(timespec="seconds")
    return {d: {k: round(v) for k, v in c.items() if k in ("turns", "tokens")} for d, c in days.items()}


def record_usage(ctx: Ctx, plan: bool = True) -> dict[str, Any]:
    spend, jobs = week_spend(ctx.base, ctx.now)
    line: dict[str, Any] = {
        "at": ctx.now.isoformat(timespec="seconds"),
        "sessions": [{"name": s.name, "role": s.role, "pct": s.pct} for s in ctx.sessions],
        "week": {"start": week_start(ctx.now).isoformat(timespec="minutes"), "spend": round(spend, 2), "jobs": jobs},
    }
    try:
        tokens = plan_tokens(ctx) if plan else None
    except (OSError, ImportError):
        tokens = None
    if tokens:
        line["plan_tokens"] = tokens
    path = usage_path(ctx.base)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(line) + "\n")
    return line


def usage_summary(base: Path, since: date | None) -> list[str]:
    peaks: dict[str, int] = {}
    handoffs: dict[str, int] = {}
    last: dict[str, int] = {}
    try:
        rows = usage_path(base).read_text(encoding="utf-8").splitlines()
    except OSError:
        rows = []
    for row in rows:
        try:
            rec = json.loads(row)
            at = datetime.fromisoformat(rec["at"])
        except (ValueError, KeyError):
            continue
        if since and at.date() < since:
            continue
        for s in rec.get("sessions", []):
            role, name, pct = s["role"], s["name"], s["pct"]
            peaks[role] = max(peaks.get(role, 0), pct)
            if name in last and last[name] - pct >= HANDOFF_DROP:
                handoffs[role] = handoffs.get(role, 0) + 1
            last[name] = pct
    out = [f"{r}: peak context {p}%, hand-offs {handoffs.get(r, 0)}" for r, p in sorted(peaks.items())]
    spend: dict[str, float] = {}
    for job in ledger_rows(base):
        done = job_time(job["id"])
        if done is not None and (since is None or done.date() >= since):
            day = done.date().isoformat()
            spend[day] = spend.get(day, 0.0) + float(job.get("cost_usd") or 0)
    return out + [f"API {d}: ${c:.2f}" for d, c in sorted(spend.items())] or ["no usage recorded"]


def plist(main: Path, path_env: str, base: Path) -> bytes:
    log = str(base / "session-watch" / "session-watch.log")
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": ["/usr/bin/make", "-C", str(main), "session-watch"],
            "WorkingDirectory": str(main),
            "StartInterval": INTERVAL,
            "RunAtLoad": True,
            "ProcessType": "Background",
            "LowPriorityIO": True,
            "EnvironmentVariables": {"PATH": path_env},
            "StandardOutPath": log,
            "StandardErrorPath": log,
        }
    )


def base_dir() -> Path:
    return Path(os.environ.get("HART_CACHE") or Path.home() / ".cache" / "hart")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="session watch: context alerts, housekeeping alerts, usage record")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="one pass (launchd runs it every few minutes)")
    r.add_argument(
        "--type-into-tabs", action="store_true", help="type a pointer into the tab of a role with no inbox-wait"
    )
    r.add_argument("--dry-run", action="store_true", help="print the alerts; write no inbox line, state or usage line")
    u = sub.add_parser("usage", help="peak context and hand-offs per role, API spend by day")
    u.add_argument("--since", type=date.fromisoformat)
    sub.add_parser("plist", help="print the launchd agent's plist (not installed or loaded)")
    a = ap.parse_args(argv)
    base = base_dir()
    if a.cmd == "usage":
        print("\n".join(usage_summary(base, a.since)))
        return 0
    if a.cmd == "plist":
        out = plist(main_checkout(hartlib.root.REPO_ROOT), os.environ.get("PATH", "/usr/bin:/bin"), base)
        sys.stdout.write(out.decode())
        return 0
    now = datetime.now().astimezone().replace(microsecond=0)
    state = read_json(state_path(base))
    ctx = Ctx(base, now, state=state if isinstance(state, dict) else {})
    ctx.sessions = live_sessions(base, now, ctx.root)
    if a.dry_run:
        print("\n".join(dry(ctx)))
        return 0
    print("\n".join(run_once(ctx, a.type_into_tabs)))
    record_usage(ctx)
    state_path(base).parent.mkdir(parents=True, exist_ok=True)
    state_path(base).write_text(json.dumps(ctx.state), encoding="utf-8")
    return 0


def dry(ctx: Ctx) -> list[str]:
    ctx.state = json.loads(json.dumps(ctx.state))
    alerts: list[Alert] = []
    for check in CHECKS:
        alerts += check(ctx)
    return [f"{a.to}: {a.text}" for a in alerts]


if __name__ == "__main__":
    sys.exit(main())
