#!/usr/bin/env python3
"""Owner alarms: lane P-L29 of wiki/projects/process-reset.md and decision 5 of wiki/projects/housekeeping-rest.md."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
import events  # noqa: E402

CHECK_WORKFLOW = "check"
SEEN_DAYS = 7
SHOW_FOR = timedelta(days=1)  # why: a session started later is told of an alarm raised within the last day only
GH_TIMEOUT = 60
FAILED = ("failure", "timed_out", "startup_failure")
# why: the alarms left once the GitHub issue was retired (decision 5); old guard-repeat or lane-late events stay unshown
ALARMS = ("main-red", "portal-stale", "worktree-kept")
PORTAL_STAMP = Path.home() / ".cache" / "hart" / "status" / "last-build.json"
PORTAL_SEEN = PORTAL_STAMP.with_name("stale-seen.json")  # why: the stale stamp the last hourly check read
PORTAL_STALE = timedelta(minutes=10)  # why: cron builds every minute; ten missed runs is a stopped build
SWEEP_REPORT = Path.home() / ".cache" / "hart" / "housekeeping" / "sweep.json"  # why: housekeeping.save_report
KEPT_AFTER = timedelta(hours=24)  # why: wiki/projects/housekeeping-rest.md: a leftover over a day raises a notice
LIVE_WORK = frozenset({"open-pr", "no-pr-ahead", "no-pr-dirty"})  # why: worktree_rules.LIVE_WORK; a test matches them
REPORT_FRESH = timedelta(hours=3)  # why: hourly runs; an older report names worktrees that may be gone
SHOWN_HEAD = "Owner alarms (shown once in this session; tell the owner, they are not questions):"

Run = Callable[..., "subprocess.CompletedProcess[str]"]


class Notice(NamedTuple):
    trigger: str
    key: str
    text: str
    where: str = ""  # why: a kept worktree's path relative to the main checkout, so the show-time recheck can stat it


def run_cmd(args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=GH_TIMEOUT, check=False, **kw)


def main_red(runs: Iterable[Mapping[str, Any]]) -> list[Notice]:
    finished = [
        r
        for r in runs
        if r.get("conclusion") in ("success", *FAILED) and r.get("event", "push") in ("push", "schedule")
    ]
    streak = []
    for r in finished:
        if r["conclusion"] not in FAILED:
            break
        streak.append(r)
    if len(streak) < 2:
        return []
    first = streak[-1]
    return [
        Notice(
            "main-red",
            f"main-red:{first.get('databaseId')}",
            f"main's check failed {len(streak)} times in a row (since run {first.get('databaseId')}): "
            "main needs a fix before more lands.",
        )
    ]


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
        tmp = seen_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"built": stamp["built"], "at": now.isoformat(timespec="seconds")}), encoding="utf-8")
        os.replace(tmp, seen_path)
    return found


def after_build(github: bool, now: datetime, path: Path = PORTAL_STAMP) -> list[str]:
    # why: the minute build's stamp, which check reads twice an hour apart to raise portal-stale
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"built": now.isoformat(timespec="seconds"), "github": github}), encoding="utf-8")
    os.replace(tmp, path)
    return []


def read_report(path: Path, now: datetime) -> list[Any]:
    try:
        if now - datetime.fromtimestamp(path.stat().st_mtime, now.tzinfo) > REPORT_FRESH:
            return []
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return entries if isinstance(entries, list) else []


def under(path: str, checkout: Path) -> str:
    # why: the sweep also keeps submodule worktrees and worktrees outside .claude/worktrees; outside the checkout is ""
    try:
        return Path(path).relative_to(checkout).as_posix()
    except ValueError:
        return ""


def worktrees_kept(entries: Iterable[Any], now: datetime, checkout: Path | None = None) -> list[Notice]:
    found = []
    base = checkout or main_checkout()
    for e in entries:
        if not isinstance(e, Mapping) or e.get("action") != "kept" or e.get("reason") in LIVE_WORK:
            continue
        try:
            since = datetime.fromisoformat(str(e.get("since")))
            late = now - since >= KEPT_AFTER
        except (TypeError, ValueError):
            continue
        if late:
            name = os.path.basename(str(e.get("path", "")).rstrip("/"))  # why: the event log is read on the portal
            text = f"Worktree {name} has been kept over 24 hours ({e.get('reason')}); the sweep's kept line says why."
            where = under(str(e.get("path", "")), base)
            found.append(Notice("worktree-kept", f"worktree-kept:{name}:{e.get('since')}", text, where))
    return found


def recent_events(now: datetime, folder: Path | None = None) -> list[dict[str, Any]]:
    return list(events.read((now - timedelta(days=SEEN_DAYS)).date(), folder, kinds=("notice",)))


def check_runs(run: Run = run_cmd) -> list[dict[str, Any]]:
    done = run(["gh", "run", "list", "--workflow", CHECK_WORKFLOW, "--branch", "main", "--limit", "20",
                "--json", "databaseId,conclusion,status,event"])  # fmt: skip
    if done.returncode != 0:
        raise RuntimeError(f"gh run list: {done.stderr.strip() or done.returncode}")
    runs = json.loads(done.stdout or "null")
    return runs if isinstance(runs, list) else []


def raise_new(found: list[Notice], evs: Iterable[Mapping[str, Any]], dry_run: bool) -> list[str]:
    raised = {str(e.get("key")) for e in evs if e.get("kind") == "notice"}
    new = [n for n in found if n.key not in raised]
    lines = [f"{'would raise' if dry_run else 'raised'}: {n.trigger}: {n.text}" for n in new]
    if not dry_run:
        for n in new:
            events.append("notice", n.text, trigger=n.trigger, key=n.key, where=n.where)
    return lines or ["owner alarms: none new"]


def check(dry_run: bool, now: datetime, run: Run = run_cmd) -> list[str]:
    found: list[Notice] = []
    lines: list[str] = []
    found += worktrees_kept(read_report(SWEEP_REPORT, now), now)
    try:
        found += stale_reading(now, PORTAL_STAMP, PORTAL_SEEN, dry_run=dry_run)
    except OSError as err:
        lines.append(f"owner alarms: portal stamp not checked: {err}")
    try:
        found += main_red(check_runs(run))
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as err:
        lines.append(f"owner alarms: main not checked: {err}")
    return lines + raise_new(found, recent_events(now), dry_run)


def shown_file(session: str, folder: Path | None = None) -> Path:
    base = folder or Path.home() / ".cache" / "hart" / "owner-alarms" / "shown"
    return base / (re.sub(r"[^\w.-]", "_", session)[:120].lstrip(".") or "unknown")


def main_checkout(here: Path = hartlib.root.REPO_ROOT) -> Path:
    # why: the sweep lists the main checkout's .claude/worktrees/; this file may run from a worktree inside it
    parts = here.parts
    cut = next((i for i in range(len(parts) - 1) if parts[i : i + 2] == (".claude", "worktrees")), len(parts))
    return Path(*parts[:cut])


def resolved_file(shown: Path | None = None) -> Path:
    return shown_file("x", shown).parent.with_name("resolved")


class Recheck(NamedTuple):
    # why: HK-L8: an alarm is read again at show time with a path stat or one small file read, no git or network
    checkout: Path
    stamp: Path


def still_holds(ev: Mapping[str, Any], where: Recheck, now: datetime) -> bool:
    checkout, stamp = where
    key, trigger = str(ev.get("key") or ""), ev.get("trigger")
    if trigger == "worktree-kept":
        rel = str(ev.get("where") or "")
        parts = Path(rel).parts
        # why: with no path under the checkout (an older event, a worktree elsewhere) the alarm is shown, not dropped
        if not parts or Path(rel).is_absolute() or any(p in (".", "..") for p in parts):
            return True
        return os.path.lexists(checkout / rel)
    if trigger == "portal-stale":
        built = key.split(":", 1)[1] if ":" in key else ""
        now_stamp = read_stamp(stamp)
        # why: an unreadable stamp cannot clear the alarm; a newer build or a fresh one does
        return now_stamp is None or (now_stamp["built"] == built and stale(now_stamp, now))
    # why: main-red needs GitHub to recheck; its text says when it was seen
    return True


def shown_text(ev: Mapping[str, Any], at: datetime) -> str:
    text = str(ev.get("text") or "")
    return f"{text} (seen {at:%Y-%m-%d %H:%M}, not rechecked)" if ev.get("trigger") == "main-red" else text


def read_keys(path: Path) -> set[str]:
    try:
        return set(path.read_text(encoding="utf-8").split())
    except OSError:
        return set()


def write_keys(path: Path, keys: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # why: the resolved file is shared by every session; a temp name per process keeps two writers apart
    tmp = path.with_name(f"{path.name}.{os.getpid()}.part")
    tmp.write_text("".join(f"{k}\n" for k in sorted(keys)), encoding="utf-8")
    os.replace(tmp, path)


def session_lines(
    session: str,
    now: datetime,
    folder: Path | None = None,
    shown: Path | None = None,
    where: Recheck | None = None,
) -> list[str]:
    place, done_place = shown_file(session, shown), resolved_file(shown)
    seen, resolved = read_keys(place), read_keys(done_place)
    new: dict[str, str] = {}
    gone: set[str] = set()
    for e in recent_events(now, folder):
        at = events_at(e)
        key = str(e.get("key") or "")
        if e.get("trigger") not in ALARMS or not key or key in seen | resolved or at is None or now - at > SHOW_FOR:
            continue
        if still_holds(e, where or Recheck(main_checkout(), PORTAL_STAMP), now):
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
