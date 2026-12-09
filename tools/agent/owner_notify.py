#!/usr/bin/env python3
"""Notify the owner only when they must act: lane P-L29 of wiki/projects/process-reset.md; the map desc says how."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/agent")
hartlib.root.use("tools/status")
import events  # noqa: E402
import lanes  # noqa: E402
import summary  # noqa: E402
import work  # noqa: E402

OWNER_LOGIN = "lnevo"
BOT = "github-actions[bot]"
ISSUE_TITLE = "Owner notices"
WORKFLOW = "owner-notice.yml"
CHECK_WORKFLOW = "check"
LATE_GRACE = timedelta(minutes=30)
SEEN_DAYS = 7
RESEND_AFTER = timedelta(hours=1)  # why: a workflow run can be cancelled or fail after gh accepts it
RETRY_AFTER = timedelta(minutes=15)  # why: a portal notice whose write failed is tried again, not every minute
GH_TIMEOUT = 60
MARK = re.compile(r"<!-- owner-notice key=(\S+) -->")
UNSAFE = re.compile(r"[@<>`\r\n]+")  # why: the issue is public; text never mentions, marks or quotes
KEY_UNSAFE = re.compile(r"[\s<>]+")  # why: keys travel space-separated and sit inside an HTML comment marker
TEXT_CHARS = 300
DONE = ("done", "merged", "failed")
FAILED = ("failure", "timed_out", "startup_failure")
PROJECTS = hartlib.root.REPO_ROOT / "wiki/projects"
PORTAL_STAMP = Path.home() / ".cache" / "hart" / "status" / "last-build.json"
PORTAL_SEEN = PORTAL_STAMP.with_name("stale-seen.json")  # why: the stale stamp the last hourly check read
PORTAL_STALE = timedelta(
    minutes=10
)  # why: cron builds every minute; ten missed runs is a stopped build, not a slow one
PORTAL_TRIGGERS = ("portal-stale", "portal-github")
SWEEP_REPORT = Path.home() / ".cache" / "hart" / "housekeeping" / "sweep.json"  # why: housekeeping.save_report
KEPT_AFTER = timedelta(hours=24)  # why: wiki/projects/housekeeping-rest.md: a leftover over a day raises a notice
REPORT_FRESH = timedelta(hours=3)  # why: hourly runs; an older report names worktrees that may be gone

Run = Callable[..., "subprocess.CompletedProcess[str]"]


class Notice(NamedTuple):
    trigger: str
    key: str
    text: str
    project: str = ""
    lane: str = ""


def run_cmd(args: list[str], **kw: Any) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=GH_TIMEOUT, check=False, **kw)


def decisions_waiting(items: Iterable[Any] | None) -> list[Notice]:
    found = []
    for item in items or ():
        ident = str(item.get("id") or item.get("key") or "") if isinstance(item, Mapping) else str(item)
        if ident:
            found.append(Notice("decision", f"decision:{ident}", f"An owner decision waits: {ident}."))
    return found


def load_decisions(now: datetime) -> list[Any] | None:
    try:
        module = importlib.import_module("decisions")
    except ModuleNotFoundError as err:
        if err.name != "decisions":
            raise
        return None
    waiting = getattr(module, "waiting", None)
    if not callable(waiting):
        return None
    # why: make answer takes a decision asked within LOOKBACK_DAYS, so it waits that long, as on the status portal
    days = getattr(module, "LOOKBACK_DAYS", SEEN_DAYS)
    return list(waiting(list(events.read((now - timedelta(days=days)).date()))))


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


def guard_repeats(rows: Iterable[Mapping[str, Any]], now: datetime) -> list[Notice]:
    since = now.replace(hour=0, minute=0, second=0, microsecond=0)
    seen: Counter[tuple[str, str, str]] = Counter()
    for row in rows:
        try:
            at = datetime.fromisoformat(str(row["at"]))
            key = (str(row["session"]), str(row["hook"]), str(row["rule"]))
        except (KeyError, ValueError, TypeError):
            continue
        if at.tzinfo is not None and at >= since and all(key):
            seen[key] += 1
    return [
        Notice(
            "guard-repeat",
            f"guard:{now.date().isoformat()}:{hook}:{rule}",
            f"{hook} blocked rule {rule} twice or more in {sessions} session(s) today: check whether it blocks "
            "legitimate work.",
        )
        for (hook, rule), sessions in sorted(Counter((h, r) for (_, h, r), n in seen.items() if n >= 2).items())
    ]


@dataclass
class LaneState:
    lane: str = ""
    eta_at: str = ""
    done: bool = False


def event_lane(ev: Mapping[str, Any], branches: dict[str, tuple[str, str]]) -> tuple[str, str] | None:
    kind, branch = ev.get("kind"), str(ev.get("branch") or "")
    named = (str(ev.get("project") or ""), str(ev.get("lane") or ""))
    if all(named):
        key = lanes.lane_key(*named)
        if kind == "worktree" and branch:
            branches[branch] = key
        if kind not in ("lane", "note") and not (kind == "worktree" and ev.get("status") in DONE):
            return None
        return key
    if kind in ("worktree", "lane") and branch in branches and ev.get("status") in DONE:
        return branches[branch]
    return None


def apply_event(ln: LaneState, ev: Mapping[str, Any]) -> None:
    kind = ev.get("kind")
    if kind in ("lane", "worktree") and ev.get("status"):
        ln.done = ev["status"] in DONE
    if kind == "note":
        if ev.get("eta"):
            ln.eta_at = work.eta_at(str(ev["eta"]), str(ev["at"]))  # why: an ETA note never reopens an ended lane
        if work.MERGED_NOTE.match(str(ev.get("text", ""))):
            ln.done = True


def merged_pr_lanes(prs: Iterable[Mapping[str, Any]]) -> set[tuple[str, str]]:
    states: dict[tuple[str, str], set[str]] = {}
    for pr in prs:
        named_pr = lanes.pr_lane(dict(pr))
        if named_pr:
            states.setdefault(lanes.lane_key(*named_pr), set()).add(str(pr.get("state")))
    return {key for key, seen in states.items() if "MERGED" in seen and "OPEN" not in seen}


def lane_states(evs: Iterable[Mapping[str, Any]], prs: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], LaneState]:
    found: dict[tuple[str, str], LaneState] = {}  # why: keyed by lanes.lane_key, as make lanes keys a lane
    branches: dict[str, tuple[str, str]] = {}  # why: the sweep logs a worktree's removal by branch only
    for ev in evs:
        key = event_lane(ev, branches)
        if key is not None:
            apply_event(found.setdefault(key, LaneState(str(ev.get("lane") or "") or key[1])), ev)
    for key in merged_pr_lanes(prs):
        if key in found:
            found[key].done = True
    return found


def running_projects(folder: Path = PROJECTS) -> set[str]:
    return {
        page.stem
        for page in folder.glob("*.md")
        if work.wiki_status(page.read_text(encoding="utf-8", errors="replace"))[1] == "running"
    }


def lanes_late(
    evs: Iterable[Mapping[str, Any]], prs: Iterable[Mapping[str, Any]], now: datetime, running: set[str]
) -> list[Notice]:
    found = []
    for (project, key), ln in sorted(lane_states(evs, prs).items()):
        if project not in running or ln.done or not ln.eta_at:
            continue
        eta = datetime.fromisoformat(ln.eta_at)
        if now >= eta + LATE_GRACE:
            text = f"Lane {ln.lane} of {project} is past its ETA {eta:%H:%M} and not merged: is it stuck?"
            found.append(Notice("lane-late", f"lane-late:{project}:{key}:{ln.eta_at}", text, project, ln.lane))
    return found


def lanes_running(evs: Iterable[Mapping[str, Any]], prs: Iterable[Mapping[str, Any]], running: set[str]) -> bool:
    return any(not ln.done and project in running for (project, _), ln in lane_states(evs, prs).items())


def compaction(payload: Any, running: bool, now: datetime) -> list[Notice]:
    if not isinstance(payload, Mapping) or payload.get("trigger") != "auto" or payload.get("agent_id"):
        return []
    session = str(payload.get("session_id") or "")
    if not session or not running:
        return []
    return [
        Notice(
            "compaction",
            f"compaction:{session[:8]}:{now.strftime('%Y%m%dT%H%M')}",
            "A coordinator session is compacting mid-task: check its hand-off once it resumes.",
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


def portal_github(github: bool, now: datetime) -> list[Notice]:
    if github:
        return []
    return [Notice("portal-github", work.GITHUB_NOTICE.format(date=now.date().isoformat()), summary.GITHUB_NOTICE_TEXT)]


def raised_keys(evs: Iterable[Mapping[str, Any]], now: datetime) -> set[str]:
    found = set()  # why: a key is held back once delivered, or for RETRY_AFTER after a failed delivery
    for e in evs:
        if e.get("kind") != "notice" or e.get("trigger") not in PORTAL_TRIGGERS:
            continue
        if work.notice_delivered(e) or not unconfirmed(e, now, RETRY_AFTER):
            found.add(str(e.get("key")))
    return found


def after_build(github: bool, now: datetime, show: Callable[[Notice], None], path: Path = PORTAL_STAMP) -> list[str]:
    # why: no portal-stale here; this build's own gap is a Mac sleep, and the hourly check reads the stamp twice
    found = portal_github(github, now)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"built": now.isoformat(timespec="seconds"), "github": github}), encoding="utf-8")
    os.replace(tmp, path)
    if not found:
        return []
    raised = raised_keys(recent_events(now), now)
    lines = []
    for n in found:
        if n.key in raised:
            continue
        try:
            show(n)  # why: the notice reports GitHub unread, so its delivery never goes through GitHub
            shown, why = "shown", ""
        except Exception as err:  # noqa: BLE001 - a failed write is logged as failed and tried again after RETRY_AFTER
            shown, why = "failed", str(err) or type(err).__name__
        events.append("notice", n.text, trigger=n.trigger, key=n.key, project=n.project, lane=n.lane, portal=shown)
        lines.append(f"notice: {n.trigger}: on the portal's Needs attention" if not why else
                     f"owner notices: {n.trigger} not written to the portal ({why}); the build tries again after "
                     f"{RETRY_AFTER.seconds // 60} min")  # fmt: skip
    return lines


def read_report(path: Path, now: datetime) -> list[Any]:
    try:
        if now - datetime.fromtimestamp(path.stat().st_mtime, now.tzinfo) > REPORT_FRESH:
            return []
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return entries if isinstance(entries, list) else []


def worktrees_kept(entries: Iterable[Any], now: datetime) -> list[Notice]:
    found = []
    for e in entries:
        if not isinstance(e, Mapping) or e.get("action") != "kept":
            continue
        try:
            since = datetime.fromisoformat(str(e.get("since")))
            late = now - since >= KEPT_AFTER
        except (TypeError, ValueError):
            continue
        if late:
            name = os.path.basename(str(e.get("path", "")).rstrip("/"))  # why: the issue is public; no local paths
            text = f"Worktree {name} has been kept over 24 hours ({e.get('reason')}); the sweep's kept line says why."
            found.append(Notice("worktree-kept", f"worktree-kept:{name}:{e.get('since')}", text))
    return found


def block_rows(path: Path | None = None) -> list[dict[str, Any]]:
    rows = []
    try:
        with (path or Path(os.path.expanduser(os.environ.get("HART_BLOCK_LOG") or work.HOOK_BLOCKS))).open() as f:
            for line in f:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
    except OSError:
        return []
    return rows


def recent_events(now: datetime) -> list[dict[str, Any]]:
    return list(events.read((now - timedelta(days=SEEN_DAYS)).date()))


def gh_json(args: list[str], run: Run = run_cmd) -> Any:
    done = run(["gh", *args])
    if done.returncode != 0:
        raise RuntimeError(f"gh {args[0]} {args[1]}: {done.stderr.strip() or done.returncode}")
    return json.loads(done.stdout or "null")


def lane_prs(run: Run = run_cmd) -> list[dict[str, Any]]:
    return gh_json(["pr", "list", "--state", "all", "--search", "Lane in:body sort:updated-desc", "--limit", "200",
                    "--json", "number,state,body"], run)  # fmt: skip


def check_runs(run: Run = run_cmd) -> list[dict[str, Any]]:
    return gh_json(["run", "list", "--workflow", CHECK_WORKFLOW, "--branch", "main", "--limit", "20",
                    "--json", "databaseId,conclusion,status,event"], run)  # fmt: skip


def unconfirmed(ev: Mapping[str, Any], now: datetime, after: timedelta = RESEND_AFTER) -> bool:
    try:
        return now - datetime.fromisoformat(str(ev.get("at"))) >= after
    except (TypeError, ValueError):
        return True


def given(evs: Iterable[Mapping[str, Any]], posted: set[str] | None = None, now: datetime | None = None) -> set[str]:
    last = {str(e.get("key")): e for e in evs if e.get("kind") == "notice"}
    seen = set(posted or ())
    for key, ev in last.items():
        github = ev.get("github")
        if github == "failed":
            continue
        if github == "sent" and posted is not None and now is not None and key not in posted and unconfirmed(ev, now):
            continue
        seen.add(key)
    return seen


def safe(text: str) -> str:
    return UNSAFE.sub(" ", text).strip()[:TEXT_CHARS]


def keyed(key: str) -> str:
    return KEY_UNSAFE.sub("_", key)


def fitting(new: list[Notice]) -> list[Notice]:
    batch: list[Notice] = []
    size = 0
    for n in new:
        size += len(safe(n.text)) + (3 if batch else 0)
        if batch and size > TEXT_CHARS * 3:
            break
        batch.append(n)
    return batch


def deliver(found: list[Notice], seen: set[str], dry_run: bool, run: Run = run_cmd) -> list[str]:
    new = [n._replace(key=keyed(n.key)) for n in found if keyed(n.key) not in seen]
    lines = [f"{'would notify' if dry_run else 'notice'}: {n.trigger}: {n.text}" for n in new]
    if dry_run or not new:
        return lines or ["owner notices: none new"]
    batch = fitting(new)
    text = " | ".join(safe(n.text) for n in batch)
    keys = " ".join(n.key for n in batch)
    try:
        done = run(["gh", "workflow", "run", WORKFLOW, "-f", f"text={text}", "-f", f"keys={keys}"])
        why = "" if done.returncode == 0 else (done.stderr.strip() or f"exit {done.returncode}")
    except (OSError, subprocess.TimeoutExpired) as err:
        why = str(err)
    lines.append(f"owner notices: GitHub not reached ({why}); the next run tries again" if why else
                 "owner notices: GitHub workflow started")  # fmt: skip
    if len(batch) < len(new):
        lines.append(f"owner notices: {len(new) - len(batch)} more wait for the next run (one comment is full)")
    for n in batch:
        github = "failed" if why else "sent"
        events.append("notice", n.text, trigger=n.trigger, key=n.key, project=n.project, lane=n.lane, github=github)
    return lines


def find_issue(repo: str, run: Run) -> int | None:
    # why: state=all, so a closed issue still holds the keys already posted and takes the next comment
    done = run(["gh", "api", f"repos/{repo}/issues?state=all&per_page=100", "--paginate", "--jq",
                f'.[] | select(.title == "{ISSUE_TITLE}" and .user.login == "{BOT}" and (.pull_request | not))'
                " | .number"])  # fmt: skip
    if done.returncode != 0:
        raise RuntimeError(f"gh api issues: {done.stderr.strip() or done.returncode}")
    found = done.stdout.split()
    return min(int(n) for n in found) if found else None


def tracking_issue(repo: str, run: Run) -> int:
    number = find_issue(repo, run)
    if number is not None:
        return number
    body = "Comments here come from tools/agent/owner_notify.py: only what the owner must act on."
    return int(gh_json(["api", f"repos/{repo}/issues", "-f", f"title={ISSUE_TITLE}", "-f", f"body={body}",
                        "--jq", ".number"], run))  # fmt: skip


def issue_keys(repo: str, number: int, run: Run) -> set[str]:
    done = run(["gh", "api", f"repos/{repo}/issues/{number}/comments?per_page=100", "--paginate",
                "--jq", f'.[] | select(.user.login == "{BOT}") | .body'])  # fmt: skip
    if done.returncode != 0:
        raise RuntimeError(f"gh api comments: {done.stderr.strip() or done.returncode}")
    return set(MARK.findall(done.stdout))


def posted_keys(repo: str, run: Run = run_cmd) -> set[str] | None:
    number = find_issue(repo, run)
    return None if number is None else issue_keys(repo, number, run)


def post(text: str, keys: list[str], repo: str, run: Run = run_cmd) -> str:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        # why: find_issue matches only the bot's issue, and GitHub never notifies the owner of their own comment
        raise RuntimeError("post runs only in the owner-notice workflow; on the Mac run owner_notify.py check")
    number = tracking_issue(repo, run)
    posted = issue_keys(repo, number, run)
    keys = [keyed(k) for k in keys if k and keyed(k) not in posted]
    if not keys:
        return f"already on #{number}"
    marks = "\n".join(f"<!-- owner-notice key={k} -->" for k in keys)
    body = f"@{OWNER_LOGIN} {UNSAFE.sub(' ', text).strip()[: TEXT_CHARS * 3]}"
    gh_json(["api", f"repos/{repo}/issues/{number}/comments", "-f", f"body={body}\n\n{marks}", "--jq", ".id"], run)
    return f"posted on #{number}"


def check(dry_run: bool, now: datetime, run: Run = run_cmd, repo: str = "") -> list[str]:
    evs = recent_events(now)
    found: list[Notice] = []
    lines: list[str] = []
    posted: set[str] | None
    try:
        posted = posted_keys(repo or default_repo(), run)
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as err:
        posted = None
        lines.append(f"owner notices: issue not read ({err}); a sent notice counts as delivered")
    try:
        decisions = load_decisions(now)
        read = True
    except Exception as err:  # noqa: BLE001 - another lane's module; its failure skips one trigger only
        decisions, read = None, False
        lines.append(f"owner notices: decisions not read: {err}")
    if decisions is None and read:
        lines.append("owner notices: no decision list (tools/agent/decisions.py waiting) yet; skipped")
    found += decisions_waiting(decisions)
    found += guard_repeats(block_rows(), now)
    found += worktrees_kept(read_report(SWEEP_REPORT, now), now)
    try:
        found += stale_reading(now, dry_run=dry_run)
    except OSError as err:
        lines.append(f"owner notices: portal stamp not checked: {err}")
    try:
        found += lanes_late(evs, lane_prs(run), now, running_projects())
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as err:
        lines.append(f"owner notices: lanes not checked: {err}")
    try:
        found += main_red(check_runs(run))
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as err:
        lines.append(f"owner notices: main not checked: {err}")
    return lines + deliver(found, given(evs, posted, now), dry_run, run)


def precompact(raw: str, now: datetime, run: Run = run_cmd) -> list[str]:
    try:
        payload = json.loads(raw)
        evs = recent_events(now)
        found = compaction(payload, lanes_running(evs, lane_prs(run), running_projects()), now)
        return deliver(found, given(evs), False, run) if found else []
    except Exception as err:  # noqa: BLE001 - a hook that only notifies never stops a compaction
        return [f"owner notices: compaction not checked: {err}"]


def default_repo() -> str:
    return os.environ.get("GITHUB_REPOSITORY") or f"{OWNER_LOGIN}/hart"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check").add_argument("--dry-run", action="store_true", help="name the new notices, send nothing")
    sub.add_parser("precompact")
    sub.add_parser("main-red").add_argument("--post", action="store_true", help="comment on the notices issue")
    p = sub.add_parser("post")
    p.add_argument("--text", required=True)
    p.add_argument("--keys", required=True, help="space-separated notice keys")
    a = ap.parse_args(argv)
    now = events.now()
    repo = default_repo()
    if a.cmd == "check":
        print("\n".join(check(a.dry_run, now)))
        return 0
    if a.cmd == "precompact":
        for line in precompact(sys.stdin.read(), now):
            print(line, file=sys.stderr)
        return 0
    try:
        if a.cmd == "post":
            print(post(a.text, a.keys.split(), repo))
            return 0
        found = main_red(check_runs())
        for n in found:
            print(post(n.text, [n.key], repo) if a.post else f"would post: {n.text}")
        if not found:
            print("main is not red twice in a row")
    except RuntimeError as err:
        print(f"owner notices: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
