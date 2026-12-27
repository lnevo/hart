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
from hartlib.core.paths import main_checkout  # noqa: E402
import pr_owner  # noqa: E402
import ship_locks  # noqa: E402

CHECK_WORKFLOW = "check"
NOT_RECHECKED = ("main-red", "api-balance-old")
SEEN_DAYS = 7
SHOW_FOR = timedelta(days=1)  # why: a session started later is told of an alarm raised within the last day only
GH_TIMEOUT = 60
FAILED = ("failure", "timed_out", "startup_failure")
# why: the alarms left once the GitHub issue was retired (decision 5); old guard-repeat or lane-late events stay unshown
SITE_FAILED = "site-deploy-failed"  # why: land_site.TRIGGER
ALARMS = ("main-red", "portal-stale", "worktree-kept", "pr-unlanded", SITE_FAILED, "api-balance-old")
PORTAL_STAMP = Path.home() / ".cache" / "hart" / "status" / "last-build.json"
PORTAL_SEEN = PORTAL_STAMP.with_name("stale-seen.json")  # why: the stale stamp the last hourly check read
PORTAL_STALE = timedelta(minutes=10)  # why: cron builds every minute; ten missed runs is a stopped build
SWEEP_REPORT = Path.home() / ".cache" / "hart" / "housekeeping" / "sweep.json"  # why: housekeeping.save_report
KEPT_AFTER = timedelta(hours=24)  # why: wiki/projects/housekeeping-rest.md: a leftover over a day raises a notice
MOVED_AFTER = timedelta(hours=26)  # why: a merged tree with changes is moved by the first hourly sweep after 24 hours
# why: who hears of a worktree the sweep left (its codes are in factory/ship_report.py). Nobody: an open PR. The owner,
# why: after KEPT_AFTER: a "kept" one that is no live work. The lead: any other after WAITED, or at once with no time
LIVE_WORK = frozenset({"open-pr", "no-pr-ahead", "no-pr-dirty", "reused"})  # why: the report card counts none either
WAITED = timedelta(days=7)
REPORT_FRESH = timedelta(hours=3)  # why: hourly runs; an older report names worktrees that may be gone
LIST_TIMEOUT = 3  # why: git worktree list runs in the UserPromptSubmit hook; a slower answer keeps the alarm shown
SHOWN_HEAD = "Owner alarms (shown once in this session; tell the owner, they are not questions):"

Run = Callable[..., "subprocess.CompletedProcess[str]"]


class Notice(NamedTuple):
    trigger: str
    key: str
    text: str
    where: str = ""  # why: a kept worktree's path relative to the main checkout, so the show-time recheck can stat it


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


def overdue(entries: Iterable[Any], now: datetime, who: str) -> list[tuple[str, Mapping[str, Any]]]:
    found = []
    for e in entries:
        if not isinstance(e, Mapping) or e.get("action") not in ("kept", "waiting") or e.get("reason") == "open-pr":
            continue
        hears, limit = "lead", WAITED
        if e["action"] == "kept" and e.get("reason") not in LIVE_WORK:
            hears, limit = "owner", MOVED_AFTER if e.get("reason") == "dirty" else KEPT_AFTER
        try:
            late = now - datetime.fromisoformat(str(e.get("since"))) >= limit
        except (TypeError, ValueError):
            hears, late = "lead", True
        if late and hears == who:
            found.append((os.path.basename(str(e.get("path", "")).rstrip("/")), e))
    return found


def worktrees_kept(entries: Iterable[Any], now: datetime, checkout: Path | None = None) -> list[Notice]:
    found = []
    base = checkout or main_checkout()
    for name, e in overdue(entries, now, "owner"):  # why: a name, no path; the portal reads the event log
        text = f"Worktree {name} has been kept over 24 hours ({e.get('reason')}); the sweep's kept line says why."
        where = under(str(e.get("path", "")), base)
        found.append(Notice("worktree-kept", f"worktree-kept:{name}:{e.get('since')}", text, where))
    return found


def lead_lines(entries: Iterable[Any], now: datetime) -> list[str]:
    names = [f"{name} ({e.get('reason')})" for name, e in overdue(entries, now, "lead")]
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


def resolved_file(shown: Path | None = None) -> Path:
    return shown_file("x", shown).parent.with_name("resolved")


class Recheck(NamedTuple):
    # why: HK-L8: an alarm is read again at show time with a path stat, a small file read or one git worktree list
    checkout: Path
    stamp: Path
    run: Run = run_cmd


Listed = Callable[[], "frozenset[str] | None"]


def tree_names(porcelain: str) -> set[str]:
    # why: a worktree is known by its folder's name or its branch's last part (agent/claude/<topic>)
    names = set()
    for block in porcelain.split("\n\n")[1:]:
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        if "prunable" in fields or ship_locks.held(fields.get("worktree", "")):
            continue  # why: git lists a worktree whose folder is gone as prunable until it is pruned
        names.add(os.path.basename(fields.get("worktree", "").rstrip("/")))
        names.add(fields.get("branch", "").rsplit("/", 1)[-1])
    return names - {""}


def submodule_trees(checkout: Path) -> set[str]:
    # why: the main checkout's list leaves out submodule worktrees; .git/modules/<path>/worktrees/<id>/ names them
    names = set()
    modules = checkout / ".git" / "modules"
    for meta in [*modules.glob("*/worktrees/*"), *modules.glob("*/*/worktrees/*")]:
        try:
            gitdir = Path((meta / "gitdir").read_text(encoding="utf-8").strip())
            head = (meta / "HEAD").read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            names.add(meta.name)  # why: an unreadable entry keeps its alarm, as a failed git list does
            continue
        if not os.path.lexists(gitdir.parent):
            continue  # why: the folder is gone, as git's prunable mark says for the main checkout's worktrees
        names |= {meta.name, gitdir.parent.name, head.rsplit("/", 1)[-1] if head.startswith("ref: ") else ""}
    return names - {""}


def listed_trees(checkout: Path, run: Run = run_cmd) -> frozenset[str] | None:
    # why: None when git cannot answer; the caller then shows the alarm and does not resolve it
    try:
        done = run(["git", "-C", str(checkout), "worktree", "list", "--porcelain"], timeout=LIST_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return frozenset(tree_names(done.stdout or "") | submodule_trees(checkout))


def once(listed: Listed) -> Listed:
    kept: list[frozenset[str] | None] = []

    def first() -> frozenset[str] | None:
        if not kept:
            kept.append(listed())
        return kept[0]

    return first


def pathless_holds(key: str, checkout: Path, listed: Listed) -> bool:
    # why: an event from before #2050 or a worktree outside the checkout has no path; git's list names it instead
    parts = key.split(":", 2)
    name = parts[1] if len(parts) == 3 else ""
    if not name or os.path.lexists(checkout / ".claude" / "worktrees" / name):
        return True
    names = listed()
    # why: the sweep's name can be a stray file's (le-l6-static.log); its stem is matched as well
    return names is None or bool({name, Path(name).stem} & names)


def still_holds(ev: Mapping[str, Any], where: Recheck, now: datetime, listed: Listed | None = None) -> bool:
    checkout, stamp, run = where
    key, trigger = str(ev.get("key") or ""), ev.get("trigger")
    if trigger == "worktree-kept":
        rel = str(ev.get("where") or "")
        parts = Path(rel).parts
        if not parts or Path(rel).is_absolute() or any(p in (".", "..") for p in parts):
            return pathless_holds(key, checkout, listed or (lambda: listed_trees(checkout, run)))
        return os.path.lexists(checkout / rel)
    if trigger == "pr-unlanded":
        number = key.rsplit(":", 1)[-1]
        at = events_at(ev)
        # why: a key or time it cannot read keeps the alarm, as an unreadable stamp does
        return not number.isdigit() or at is None or pr_owner.still_unlanded(int(number), at)
    if trigger == "portal-stale":
        built = key.split(":", 1)[1] if ":" in key else ""
        now_stamp = read_stamp(stamp)
        # why: an unreadable stamp cannot clear the alarm; a newer build or a fresh one does
        return now_stamp is None or (now_stamp["built"] == built and stale(now_stamp, now))
    # why: main-red needs GitHub to recheck, api-balance-old a TOML reader; their text says when it was seen
    return True


def shown_text(ev: Mapping[str, Any], at: datetime) -> str:
    text = str(ev.get("text") or "")
    return f"{text} (seen {at:%Y-%m-%d %H:%M}, not rechecked)" if ev.get("trigger") in NOT_RECHECKED else text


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
    recheck = where or Recheck(main_checkout(), PORTAL_STAMP)
    listed = once(lambda: listed_trees(recheck.checkout, recheck.run))  # why: one git call per run at most
    for e in recent_events(now, folder):
        at = events_at(e)
        key = str(e.get("key") or "")
        if e.get("trigger") not in ALARMS or not key or key in seen | resolved or at is None or now - at > SHOW_FOR:
            continue
        if still_holds(e, recheck, now, listed):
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
