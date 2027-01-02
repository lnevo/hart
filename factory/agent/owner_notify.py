#!/usr/bin/env hart-python
"""Owner alarms: lane P-L29 of archive/history/wiki/projects/process-reset.md and decision 5 of archive/history/wiki/projects/housekeeping-rest.md."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory", "factory/status", root=hartlib.root.find_root(__file__))
import events  # noqa: E402
import merge_stops  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402
from context_monitor import write_text_atomic  # noqa: E402

SEEN_DAYS = 7
SHOW_FOR = timedelta(days=1)  # why: a session started later is told of an alarm raised within the last day only
# why: the alarms left once the GitHub issue was retired (decision 5); old guard-repeat or lane-late events stay unshown
SITE_FAILED = "site-deploy-failed"  # why: land_site.TRIGGER
ALARMS = ("portal-stale", SITE_FAILED, "api-balance-old")
PORTAL_STAMP = Path.home() / ".cache" / "hart" / "status" / "last-build.json"
PORTAL_SEEN = PORTAL_STAMP.with_name("stale-seen.json")  # why: the stale stamp the last hourly check read
PORTAL_STALE = timedelta(minutes=10)  # why: cron builds every minute; ten missed runs is a stopped build
# why: the codes of factory/ship_report.py that are live work; the lead hears of a worktree that stays past WAITED, or
# why: that has no readable time, but not of an open PR nor of one the sweep kept for another reason
LIVE_WORK = frozenset({"open-pr", "no-pr-ahead", "no-pr-dirty", "reused"})  # why: the report card counts none either
WAITED = timedelta(days=7)
HOUSEKEEPING = Path.home() / ".cache" / "hart" / "housekeeping"
REPORT_FRESH = timedelta(hours=3)  # why: hourly runs; an older report names worktrees that may be gone
SHOWN_HEAD = "Owner alarms (shown once in this session; tell the owner, they are not questions; check it is still so before repeating one):"


class Notice(NamedTuple):
    trigger: str
    key: str
    text: str


def read_stamp(path: Path) -> dict[str, Any] | None:
    try:
        stamp = json.loads(path.read_text(encoding="utf-8"))
        datetime.fromisoformat(str(stamp["built"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return stamp if isinstance(stamp, dict) else None


def stale(stamp: Mapping[str, Any] | None, now: datetime) -> bool:
    return stamp is not None and now - datetime.fromisoformat(str(stamp["built"])) > PORTAL_STALE


def read_seen(path: Path) -> dict[str, Any] | None:
    seen = read_stamp(path)
    try:
        datetime.fromisoformat(str((seen or {})["at"]))
    except (ValueError, KeyError, TypeError):
        return None
    return seen


def portal_stale(stamp: Mapping[str, Any] | None, now: datetime, seen: Mapping[str, Any] | None) -> list[Notice]:
    # why: one stale reading can be a check after a Mac wake that ran before cron's next minute build
    if stamp is None or seen is None or not stale(stamp, now) or seen.get("built") != stamp["built"]:
        return []
    if now - datetime.fromisoformat(str(seen["at"])) < PORTAL_STALE:
        return []
    last = datetime.fromisoformat(str(stamp["built"]))
    return [Notice("portal-stale", f"portal-stale:{stamp['built']}",
                   f"The status portal's minute build has not run since {last:%Y-%m-%d %H:%M}: the portal is stale. "
                   "Check the cron line for deploy_hartrailroad.sh --portal on the Mac.")]  # fmt: skip


def stale_reading(
    now: datetime, path: Path = PORTAL_STAMP, seen_path: Path = PORTAL_SEEN, dry_run: bool = False
) -> list[Notice]:
    stamp, seen = read_stamp(path), read_seen(seen_path)
    found = portal_stale(stamp, now, seen)
    if (
        not dry_run
        and stamp is not None
        and stale(stamp, now)
        and (seen is None or seen.get("built") != stamp["built"])
    ):
        write_text_atomic(seen_path, json.dumps({"built": stamp["built"], "at": now.isoformat(timespec="seconds")}))
    return found


def after_build(github: bool, now: datetime, path: Path = PORTAL_STAMP) -> list[str]:
    # why: the minute build's stamp, which check reads twice an hour apart to raise portal-stale
    write_text_atomic(path, json.dumps({"built": now.isoformat(timespec="seconds"), "github": github}))
    return []


def read_report(path: Path, now: datetime) -> list[Any]:
    try:
        if now - datetime.fromtimestamp(path.stat().st_mtime, now.tzinfo) > REPORT_FRESH:
            return []
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return entries if isinstance(entries, list) else []


def overdue(entries: Iterable[Any], now: datetime) -> list[str]:
    found = []
    for e in entries:
        if not isinstance(e, Mapping) or e.get("action") not in ("kept", "waiting") or e.get("reason") == "open-pr":
            continue
        try:
            age = now - datetime.fromisoformat(str(e.get("since")))
            late = age >= WAITED and (e["action"] == "waiting" or e.get("reason") in LIVE_WORK)
        except (TypeError, ValueError):
            late = True
        if late:
            found.append(f"{os.path.basename(str(e.get('path', '')).rstrip('/'))} ({e.get('reason')})")
    return found


def lead_lines(entries: Iterable[Any], now: datetime) -> list[str]:
    names = overdue(entries, now)
    said = f"{len(names)} worktree(s) stay over {WAITED.days} days or have no readable time: {', '.join(names)}"
    return [f"For the lead: {said}; see ~/.cache/hart/housekeeping/housekeeping.log"] if names else []


def sweep_stops(now: datetime, folder: Path = HOUSEKEEPING) -> list[dict[str, str]]:
    """For the admin pages' bell: the last sweep failed, or it refuses a worktree, which then stays for good."""
    found, page = [], "/admin/eng/"
    try:
        last = json.loads((folder / "last.json").read_text(encoding="utf-8"))["steps"]["sweep"]
        if not last["ok"]:
            # why: an acknowledged alert stays quiet by its id, so a sweep that fails on another day has a new one
            found.append(
                merge_stops.stop(
                    f"sweep-failed-{last['time'][:10]}", "The worktree sweep failed", last["time"], "", page
                )
            )
    except (OSError, ValueError, KeyError, TypeError):
        pass  # why: no record is a computer where housekeeping never ran
    for e in read_report(folder / "sweep.json", now):
        if isinstance(e, Mapping) and e.get("action") == "kept" and e.get("reason") not in LIVE_WORK:
            name = os.path.basename(str(e.get("path", "")).rstrip("/"))
            what = f"The sweep cannot clear worktree {str(e.get('branch') or name).rpartition('/')[2]}"
            at = str(e.get("since") or now.isoformat())
            found.append(merge_stops.stop(f"sweep-{name}", what, at, "", page))
    return found


def recent_events(now: datetime, folder: Path | None = None) -> list[dict[str, Any]]:
    return list(events.read((now - timedelta(days=SEEN_DAYS)).date(), folder, kinds=("notice",)))


def raise_new(found: list[Notice], evs: Iterable[Mapping[str, Any]], dry_run: bool) -> list[str]:
    raised = {str(e.get("key")) for e in evs if e.get("kind") == "notice"}
    new = [n for n in found if n.key not in raised]
    lines = [f"{'would raise' if dry_run else 'raised'}: {n.trigger}: {n.text}" for n in new]
    if not dry_run:
        for n in new:
            events.append("notice", n.text, trigger=n.trigger, key=n.key)
    return lines or ["owner alarms: none new"]


def check(dry_run: bool, now: datetime) -> list[str]:
    found: list[Notice] = []
    lines: list[str] = []
    try:
        found += stale_reading(now, PORTAL_STAMP, PORTAL_SEEN, dry_run=dry_run)
    except OSError as err:
        lines.append(f"owner alarms: portal stamp not checked: {err}")
    return lines + raise_new(found, recent_events(now), dry_run)


def shown_file(session: str, folder: Path | None = None) -> Path:
    base = folder or Path.home() / ".cache" / "hart" / "owner-alarms" / "shown"
    return base / (re.sub(r"[^\w.-]", "_", session)[:120].lstrip(".") or "unknown")


def resolved_file(shown: Path | None = None) -> Path:
    return shown_file("x", shown).parent.with_name("resolved")


def resolve(trigger: str, now: datetime, folder: Path | None = None, shown: Path | None = None) -> None:
    """Close every alarm of this kind raised so far, so no later session shows it."""
    place = resolved_file(shown)
    keys = {str(e["key"]) for e in recent_events(now, folder) if e.get("trigger") == trigger and e.get("key")}
    if keys - (done := read_keys(place)):
        write_keys(place, done | keys)


def deployed_since(sha: str, at: datetime | None, main: Path) -> bool:
    """Whether a website deploy that holds commit `sha` finished after `at`, by the deploy's own record."""
    try:
        last = json.loads((main / ".deploy-manifest.json").read_text(encoding="utf-8"))["deploy"]
        if at is None or datetime.fromisoformat(last["finished"].replace("Z", "+00:00")) <= at:
            return False
        asked = ["git", "-C", str(main), "merge-base", "--is-ancestor", sha, last["commit"]]
        return subprocess.run(asked, capture_output=True, timeout=5).returncode == 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        return False


def still_holds(ev: Mapping[str, Any], stamp: Path, now: datetime) -> bool:
    key, trigger = str(ev.get("key") or ""), ev.get("trigger")
    if trigger == "portal-stale":
        built = key.split(":", 1)[1] if ":" in key else ""
        now_stamp = read_stamp(stamp)
        # why: an unreadable stamp cannot clear the alarm; a newer build or a fresh one does
        return now_stamp is None or (now_stamp["built"] == built and stale(now_stamp, now))
    if trigger == SITE_FAILED:
        return not deployed_since(key.rpartition(":")[2], events_at(ev), main_checkout())
    # why: api-balance-old is closed by api_pace.py when a balance is set
    return True


def shown_text(ev: Mapping[str, Any], at: datetime) -> str:
    text = str(ev.get("text") or "")
    return f"{text} (seen {at:%Y-%m-%d %H:%M}, not rechecked)" if ev.get("trigger") == "api-balance-old" else text


def open_stops(cache: Path) -> dict[str, str]:
    """What GitHub had open when the portal's bell last read it, by id."""
    at, stops = merge_stops.saved(cache)
    asked = datetime.fromtimestamp(at)
    return {
        s["id"]: f"{s['what']}, open on GitHub at {asked:%H:%M}. {s['url']} "
        + (
            "It stops no merge."
            if s["id"].startswith("dependabot-")
            else "Start no fix unasked: make land gives it to one session as a job."
        )
        for s in stops
        if not s["ended"]
    }


def read_keys(path: Path) -> set[str]:
    try:
        return set(path.read_text(encoding="utf-8").split())
    except OSError:
        return set()


def write_keys(path: Path, keys: set[str]) -> None:
    write_text_atomic(path, "".join(f"{k}\n" for k in sorted(keys)))


def session_lines(
    session: str,
    now: datetime,
    folder: Path | None = None,
    shown: Path | None = None,
    stamp: Path | None = None,
    stops: Path = merge_stops.CACHE,
) -> list[str]:
    place, done_place = shown_file(session, shown), resolved_file(shown)
    seen, resolved = read_keys(place), read_keys(done_place)
    new = {key: text for key, text in open_stops(stops).items() if key not in seen}
    gone: set[str] = set()
    for e in recent_events(now, folder):
        at = events_at(e)
        key = str(e.get("key") or "")
        if e.get("trigger") not in ALARMS or not key or key in seen | resolved or at is None or now - at > SHOW_FOR:
            continue
        if still_holds(e, stamp or PORTAL_STAMP, now):
            new[key] = shown_text(e, at)
        else:
            gone.add(key)  # why: dropped silently; the resolved list keeps every later session from showing it
    if gone:
        write_keys(done_place, resolved | gone)
    if not new:
        return []
    write_keys(place, seen | set(new))
    return [SHOWN_HEAD, *(f"  {text}" for text in new.values())]


def events_at(ev: Mapping[str, Any]) -> datetime | None:
    try:
        return datetime.fromisoformat(str(ev.get("at")))
    except ValueError:
        return None


def hook(raw: str) -> int:
    # why: the UserPromptSubmit path of .claude/hooks/owner_questions.py; it fires only for the owner's own prompts
    try:
        payload = json.loads(raw or "{}")
    except ValueError:
        payload = {}
    session = str(payload.get("session_id") or "") if isinstance(payload, dict) else ""
    lines = session_lines(session, events.now())
    print("\n".join(lines), end="\n" if lines else "")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").add_argument("--dry-run", action="store_true", help="name the new alarms, log nothing")
    a = ap.parse_args(argv)
    print("\n".join(check(a.dry_run, events.now())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
