#!/usr/bin/env hart-python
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

hartlib.root.use("factory/agent", "factory", root=hartlib.root.find_root(__file__))
import events  # noqa: E402
from context_monitor import write_text_atomic  # noqa: E402

CHECK_WORKFLOW = "check"
ON_GITHUB = ("main-red", "security-alert")
NOT_RECHECKED = (*ON_GITHUB, "api-balance-old")
ALERT_KINDS = ("code-scanning", "secret-scanning", "dependabot")
SEEN_DAYS = 7
SHOW_FOR = timedelta(days=1)  # why: a session started later is told of an alarm raised within the last day only
GH_TIMEOUT = 60
HOOK_TIMEOUT = 3  # why: the prompt hook has 15 seconds; the first call that fails ends its group
FAILED = ("failure", "timed_out", "startup_failure")
# why: the alarms left once the GitHub issue was retired (decision 5); old guard-repeat or lane-late events stay unshown
SITE_FAILED = "site-deploy-failed"  # why: land_site.TRIGGER
ALARMS = ("main-red", "security-alert", "portal-stale", SITE_FAILED, "api-balance-old")
PORTAL_STAMP = Path.home() / ".cache" / "hart" / "status" / "last-build.json"
PORTAL_SEEN = PORTAL_STAMP.with_name("stale-seen.json")  # why: the stale stamp the last hourly check read
PORTAL_STALE = timedelta(minutes=10)  # why: cron builds every minute; ten missed runs is a stopped build
# why: the codes of factory/ship_report.py that are live work; the lead hears of a worktree that stays past WAITED, or
# why: that has no readable time, but not of an open PR nor of one the sweep kept for another reason
LIVE_WORK = frozenset({"open-pr", "no-pr-ahead", "no-pr-dirty", "reused"})  # why: the report card counts none either
WAITED = timedelta(days=7)
REPORT_FRESH = timedelta(hours=3)  # why: hourly runs; an older report names worktrees that may be gone
SHOWN_HEAD = "Owner alarms (shown once in this session; tell the owner, they are not questions):"

Run = Callable[..., "subprocess.CompletedProcess[str]"]


class Notice(NamedTuple):
    trigger: str
    key: str
    text: str


def run_cmd(args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    kw.setdefault("timeout", GH_TIMEOUT)
    return subprocess.run(args, capture_output=True, text=True, check=False, **kw)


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
            "make land gives the fix to one session as a job (make jobs); start no other.",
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


def recent_events(now: datetime, folder: Path | None = None) -> list[dict[str, Any]]:
    return list(events.read((now - timedelta(days=SEEN_DAYS)).date(), folder, kinds=("notice",)))


def check_runs(run: Run = run_cmd) -> list[dict[str, Any]]:
    done = run(["gh", "run", "list", "--workflow", CHECK_WORKFLOW, "--branch", "main", "--limit", "20",
                "--json", "databaseId,conclusion,status,event"])  # fmt: skip
    if done.returncode != 0:
        raise RuntimeError(f"gh run list: {done.stderr.strip() or done.returncode}")
    runs = json.loads(done.stdout or "null")
    return runs if isinstance(runs, list) else []


def security_alerts(run: Run = run_cmd) -> list[Notice]:
    """One notice for each alert open on GitHub; raise_new() says it again after SEEN_DAYS while it stays open."""
    words = ".rule.description // .secret_type_display_name // .security_advisory.summary"
    found = []
    for kind in ALERT_KINDS:
        url = f"repos/{{owner}}/{{repo}}/{kind}/alerts?state=open&per_page=100"
        done = run(["gh", "api", url, "--jq", f'.[] | "\\(.number) \\(.html_url) \\({words})"'])
        if done.returncode != 0:
            raise RuntimeError(f"gh api {kind}: {done.stderr.strip() or done.returncode}")
        for number, url, what in (line.split(" ", 2) for line in done.stdout.splitlines()):
            text = f"GitHub {kind} alert {number} is open: {what}. {url} Start no fix unasked: make land gives a serious one to one session as a job."
            found.append(Notice("security-alert", f"security-alert:{kind}:{number}", text))
    return found


def raise_new(found: list[Notice], evs: Iterable[Mapping[str, Any]], dry_run: bool) -> list[str]:
    raised = {str(e.get("key")) for e in evs if e.get("kind") == "notice"}
    new = [n for n in found if n.key not in raised]
    lines = [f"{'would raise' if dry_run else 'raised'}: {n.trigger}: {n.text}" for n in new]
    if not dry_run:
        for n in new:
            events.append("notice", n.text, trigger=n.trigger, key=n.key)
    return lines or ["owner alarms: none new"]


def check(dry_run: bool, now: datetime, run: Run = run_cmd) -> list[str]:
    found: list[Notice] = []
    lines: list[str] = []
    try:
        found += stale_reading(now, PORTAL_STAMP, PORTAL_SEEN, dry_run=dry_run)
    except OSError as err:
        lines.append(f"owner alarms: portal stamp not checked: {err}")
    try:
        found += main_red(check_runs(run))
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as err:
        lines.append(f"owner alarms: main not checked: {err}")
    try:
        found += security_alerts(run)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as err:
        lines.append(f"owner alarms: security alerts not checked: {err}")
    return lines + raise_new(found, recent_events(now), dry_run)


def shown_file(session: str, folder: Path | None = None) -> Path:
    base = folder or Path.home() / ".cache" / "hart" / "owner-alarms" / "shown"
    return base / (re.sub(r"[^\w.-]", "_", session)[:120].lstrip(".") or "unknown")


def resolved_file(shown: Path | None = None) -> Path:
    return shown_file("x", shown).parent.with_name("resolved")


def hook_run(args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return run_cmd(args, timeout=HOOK_TIMEOUT, cwd=str(hartlib.root.REPO_ROOT), **kw)


def open_on_github(triggers: set[str], run: Run) -> dict[str, set[str]]:
    """The keys GitHub still has open, for each trigger it answered for."""
    readers: dict[str, Callable[[], list[Notice]]] = {
        "main-red": lambda: main_red(check_runs(run)),
        "security-alert": lambda: security_alerts(run),
    }
    found: dict[str, set[str]] = {}
    for trigger in triggers & set(readers):
        try:
            found[trigger] = {n.key for n in readers[trigger]()}
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
            continue  # why: an alarm must not look closed because GitHub did not answer
    return found


def still_holds(ev: Mapping[str, Any], stamp: Path, now: datetime, github: Mapping[str, set[str]]) -> bool:
    key, trigger = str(ev.get("key") or ""), ev.get("trigger")
    if trigger == "portal-stale":
        built = key.split(":", 1)[1] if ":" in key else ""
        now_stamp = read_stamp(stamp)
        # why: an unreadable stamp cannot clear the alarm; a newer build or a fresh one does
        return now_stamp is None or (now_stamp["built"] == built and stale(now_stamp, now))
    # why: api-balance-old needs a TOML reader, and GitHub may not answer; the text then says when it was seen
    return trigger not in github or key in github[trigger]


def shown_text(ev: Mapping[str, Any], at: datetime, now: datetime, github: Mapping[str, set[str]]) -> str:
    text = str(ev.get("text") or "")
    if ev.get("trigger") in github:
        return f"{text} (still open at {now:%H:%M}; check GitHub again before you repeat this later)"
    return f"{text} (seen {at:%Y-%m-%d %H:%M}, not rechecked)" if ev.get("trigger") in NOT_RECHECKED else text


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
    run: Run = hook_run,
) -> list[str]:
    place, done_place = shown_file(session, shown), resolved_file(shown)
    seen, resolved = read_keys(place), read_keys(done_place)
    new: dict[str, str] = {}
    gone: set[str] = set()
    fresh: list[tuple[dict[str, Any], datetime]] = []
    for e in recent_events(now, folder):
        at = events_at(e)
        key = str(e.get("key") or "")
        if e.get("trigger") not in ALARMS or not key or at is None or now - at > SHOW_FOR:
            continue
        if key not in seen and closed_key(e) not in resolved:
            fresh.append((e, at))
    github = open_on_github({str(e["trigger"]) for e, _ in fresh}, run)
    for e, at in fresh:
        if still_holds(e, stamp or PORTAL_STAMP, now, github):
            new[str(e["key"])] = shown_text(e, at, now, github)
        else:
            gone.add(
                closed_key(e)
            )  # why: dropped silently; the resolved list keeps every later session from showing it
    if gone:
        write_keys(done_place, resolved | gone)
    if not new:
        return []
    write_keys(place, seen | set(new))
    return [SHOWN_HEAD, *(f"  {text}" for text in new.values())]


def closed_key(ev: Mapping[str, Any]) -> str:
    # why: with the time it was raised, so an alert that opens again is shown again
    return f"{ev.get('key')}@{ev.get('at')}"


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
