#!/usr/bin/env hart-python
"""The lead's half of shipping a PR: `make land PR=N` (the lane's half is `make ready`). GitHub does the merge.

    land.py N [--squash] [--poll S] [--no-watch-main] [--watch | --wait [--main]]

`make land` starts the steps below as a background job (log ~/.cache/hart/land/<N>.log) and returns (0: started).
`--wait` returns at <N>.merged or <N>.result (land_merged.py); `--watch` runs in the foreground. One job per PR.

1. The PR is open, its base is main, its head has a full SHA, no commit is on another open PR (pr_mix.py); main is not red (G0c)
   unless the PR fixes forward, one per red run (land_main_red.py); a RISKY path with no Reviewed: line is a WARNING and a note event. `mergeable` is read until known.
2. Main's strict setting is read (a WARNING when on, ADR-042). It waits its turn (land_queue.py). A draft is marked
   ready. factory/ci/guards.sh, less ruff, runs on the head merged with origin/main unless a CI guards run passed on
   that same merged tree (land_conflict.py; a failed guard STOPs, a ratchet only gives a notice), then
   `gh pr merge N --auto --merge --match-head-commit <head>` arms it (`--squash` if asked; never --admin). Friction events: events.py.
3. The job polls, a line every HEARTBEAT seconds. A PR GitHub reports BEHIND (only while strict is on) gets `gh pr update-branch N`. `check` ending in
   STOPPING, a conflict, a closed PR or auto-merge off on two reads stops it with exit 1 (auto-merge off first).
   READ_FAILS failed gh calls in a row or STALL s with no change stop it with exit 5, auto-merge left as is. A PR clean
   with `check` passed for STUCK_GRACE seconds is merged directly, MERGE_TRIES times at most.
   At the merge: <N>.merged, the merge event, the `land landed` row and main's golden warm (housekeeping.at_merge).
4. Main's push run for the merge commit is watched to the end; red prints MAIN_RED_RULE and raises the owner notice.
5. What the PR ships (hosts in tools/hosts/live_paths.txt, www/, or nothing), a status portal event (events.py), the
   end line, housekeeping.py's after_land, then the result file and the PID file's removal. Deploys the website after main's run passes; never the Pi or Windows.

Every end writes the result and "land of #N ended with exit C": 0 merged and main green, 1 nothing merged, 2 a bad
call or no result for --wait, 4 (MAIN_RED_EXIT) merged and main red, 5 (UNWATCHED_EXIT) armed or merged, unwatched.
"""

from __future__ import annotations

import argparse
import csv
import functools
import importlib
import json
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import FrameType, ModuleType
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import land_conflict  # noqa: E402
from land_job import job_pid  # noqa: E402,F401
import land_main_red  # noqa: E402
import land_merged  # noqa: E402
import land_queue  # noqa: E402
import land_site  # noqa: E402
from hartlib.core.paths import main_checkout  # noqa: E402
import land_resync  # noqa: E402
import pr_mix  # noqa: E402
import pr_watch  # noqa: E402
import run_progress  # noqa: E402
import time_to_land  # noqa: E402
from land_wait import (  # noqa: E402,F401
    CHECK,
    GH_NETWORK_ERROR,
    HEARTBEAT,
    MAIN_RED_EXIT,
    MAIN_RED_RULE,
    MERGE_TRIES,
    READ_FAILS,
    REFUSED_EXIT,
    SHA,
    STALL,
    STOPPING,
    UNWATCHED_EXIT,
    AlreadyMerged,
    held,
    LandError,
    Refused,
    Unwatched,
    Waits,
    check_state,
    merged_oid,
)

ROOT = hartlib.root.REPO_ROOT
LOG_DIR = land_merged.log_dir()
SITE = "www/"
GH_TIMEOUT = 60
POLL = 15  # seconds between polls
MERGEABLE_WAIT = 300  # seconds for GitHub to compute `mergeable`
AUTO_OFF = re.compile(r"not enabled|not in (?:the )?auto.?merge|already (?:disabled|off)", re.I)
VIEW = (
    "state,headRefOid,headRefName,baseRefName,mergeable,mergeStateStatus,isDraft,files,autoMergeRequest,"
    "mergeCommit,statusCheckRollup,body,author,labels"
)
# why: .claude/workflows/lane.js's RISKY holds the same prefixes (test_land_review.py checks it).
RISKY = "factory/agent/risky_paths.csv"
# why: a count before "finding" ("0 finding(s)", "3 findings"); "Reviewed: none" or "Reviewed: yes" does not count.
REVIEWED = re.compile(r"^[ \t]*Reviewed:.*?\b\d+[ \t]+findings?\b.*$", re.I | re.M)
# why: the REST list has no 100-file cap; a rename lists its old path too, so moving a file out of a prefix counts.
FILES_JQ = ".[] | .filename, (.previous_filename // empty)"
REVIEWED_EXAMPLE = "Reviewed: /code-review high, 3 findings, 2 fixed after finding-verifier"
CHECK_FAILED = re.compile(rf"`{CHECK}` on ([0-9a-f]{{7,40}}) ended \w+: not merged")
DEPENDABOT = ("app/dependabot", "dependabot[bot]")  # why: gh says app/dependabot, the REST API dependabot[bot]


def run_gh(args: list[str]) -> str:
    """gh's stdout; LandError naming the call when it fails. No prompts."""
    call = f"gh {' '.join(args[:2])}"
    env = {**os.environ, "GH_PROMPT_DISABLED": "1"}
    try:
        done = subprocess.run(["gh", *args], cwd=ROOT, capture_output=True, text=True, timeout=GH_TIMEOUT, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        raise LandError(f"{call} could not run: {e}") from e
    if done.returncode:
        tail = (done.stderr.strip().splitlines() or ["no message"])[-1]
        raise LandError(f"{call} failed (exit {done.returncode}): {tail}")
    return done.stdout


def load_tool(path: Path, name: str) -> ModuleType | None:
    """A repo script imported by path, or None when it is not there."""
    if not path.is_file():
        return None
    hartlib.root.use(path.parent.name, root=path.parent.parent)
    return importlib.import_module(name)


def risky_paths(root: Path) -> tuple[str, ...]:
    try:
        with (root / RISKY).open(encoding="utf-8", newline="") as f:
            prefixes = tuple(row["prefix"].strip() for row in csv.DictReader(f) if (row.get("prefix") or "").strip())
    except (OSError, KeyError, csv.Error) as e:
        raise Refused(f"{RISKY} cannot be read ({e}): no PR lands until it can") from e
    if not prefixes:
        raise Refused(f"{RISKY} names no path: no PR lands until it does")
    return prefixes


def unreviewed(pr: dict[str, Any], files: list[str], risky_prefixes: tuple[str, ...]) -> list[str]:
    # why: Dependabot's PRs bump pinned package versions and GitHub's `check` is their gate, except under .github/:
    # why: an action bump changes what runs in CI, so it needs a review like any other PR.
    # why: a Markdown file runs nowhere, so docs need no review and a docs-only PR is exempt, except agent
    # why: definitions (.claude/agents/*.md): agents run by them.
    author: Any = pr.get("author")
    bot = isinstance(author, dict) and author.get("login") in DEPENDABOT
    risky = sorted(
        {
            f
            for f in files
            if f.startswith(risky_prefixes)
            and (not f.endswith(".md") or f.startswith(".claude/agents/"))
            and (not bot or f.startswith(".github/"))
        }
    )
    lines = [m.group(0).strip() for m in REVIEWED.finditer(str(pr.get("body") or ""))]
    return [] if any(line != REVIEWED_EXAMPLE for line in lines) else risky


def conflicting(pr: dict[str, Any]) -> bool:
    return pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY"


def check_open(number: int, pr: dict[str, Any]) -> None:
    if hold := held(number, pr):
        raise Refused(hold)
    if pr.get("state") != "OPEN":
        raise Refused(f"PR #{number} is {pr.get('state') or 'in no known state'}, not open")
    if pr.get("baseRefName") != "main":
        raise Refused(f"PR #{number} targets {pr.get('baseRefName')!r}, not main")
    if not SHA.fullmatch(str(pr.get("headRefOid", ""))):
        raise Refused(f"PR #{number} has no full head SHA ({pr.get('headRefOid')!r})")


@dataclass
class Lander(Waits):
    gh: Callable[[list[str]], str] = run_gh
    root: Path = ROOT
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    poll: float = POLL
    events: bool = False  # write the status portal event (main sets it; the tests leave it off)
    events_folder: Path | None = None  # None: events.py's own folder
    eta: str = ""
    lane: tuple[str, str] | None = None
    housekeeping: Callable[..., list[str]] | None = None
    queue: land_queue.Queue | None = None
    pid: int = field(default_factory=os.getpid)
    out: list[str] = field(default_factory=list)
    armed: bool = False
    merged_sha: str = ""
    merge_logged: bool = False
    branch: str = ""
    stop_head: str = ""  # why: merge_flow counts one break per PR and head, however often the STOP repeats
    diagnose: Callable[[str, str, int], str] | None = None
    merged_check: Callable[[int, str, str], land_conflict.GuardRun] | None = None  # why: None in tests; main sets it
    resync: Callable[[str, str], land_resync.Outcome] | None = None  # why: None in tests; main sets it
    resynced: list[str] = field(default_factory=list)
    method: str = "--merge"
    merges: int = 0
    moves: int = 0
    fails: int = 0
    slug: str = ""
    fixes: int = 0
    clean_since: float | None = None
    warned: list[str] = field(default_factory=list)
    merged_at: float | None = None  # why: self.clock() when the merge was seen; the post-merge row counts from it
    merged_file: Path | None = None  # why: <N>.merged, which run_job names; land-wait returns at it
    warm: Callable[[], list[str]] | None = None  # why: housekeeping.at_merge in the job; None in tests
    lander: str = ""  # why: the session that ran make land, named in the main-red notice
    red_run: dict[str, Any] = field(default_factory=dict)  # why: watch_main's red run, for the notice
    landed_row: bool = False
    site: Callable[[int, str, list[str]], str] | None = None  # why: land_site.SiteDeploy in the job (D1222-2def)
    files: list[str] = field(default_factory=list)

    def phase(self, number: int, step: str, began: float, result: str = "ok") -> None:
        # why: lane T6b; the stretches of make land around its two wait rows (wait land-queue, wait land-ci) as land rows
        # why: (gates, merge, post-merge), so land-total splits by phase; pr= joins them to one land, run_progress adds host=
        run_progress.note(step, detail=f"pr={number}", runner="land")
        run_progress.record("land", step, self.clock() - began, result)

    def queued(self, number: int, began: float) -> tuple[bool, float]:
        # why: the gates row, then the queue wait (its wait row has carried pr= since lane T6b); (moved, when it ended)
        self.phase(number, "gates", began)
        run_progress.note("land-queue", detail=f"pr={number}", runner="wait")
        with run_progress.timed("wait", "land-queue"):
            moved = self.wait_turn(number)
        return moved, self.clock()

    def ci_merged(self, number: int, head: str, began: float) -> str:
        # why: the merge row (after the queue to auto-merge armed), then the CI wait to the merge; the merge commit
        self.phase(number, "merge", began)
        run_progress.note("land-ci", detail=f"pr={number}", runner="wait")
        with run_progress.timed("wait", "land-ci"):
            return self.wait_merged(number, head)

    def conflict(self, number: int, pr: dict[str, Any]) -> str:
        self.branch, self.stop_head = str(pr.get("headRefName") or self.branch), str(pr.get("headRefOid") or "")
        known = self.diagnose(self.branch, self.stop_head, number) if self.diagnose and self.stop_head else ""
        return (
            f"PR #{number} conflicts with main: merge origin/main into {self.branch} and push (make sync-main; "
            f"gh pr update-branch {number} once nothing conflicts){known}"
        )

    def say(self, line: str) -> None:
        print(line, flush=True)
        self.out.append(line)

    def view(self, number: int, *, waiting: bool = False) -> dict[str, Any] | None:
        try:
            obj = json.loads(self.gh(["pr", "view", str(number), "--json", VIEW]))
        except LandError as e:
            if not waiting or not GH_NETWORK_ERROR.search(str(e)):
                raise
            self.say(f"{e}; reading again at the next poll")
            return None
        if not isinstance(obj, dict):
            raise LandError(f"PR #{number} is not a JSON object")
        return obj

    def refuse(self, number: int, why: str) -> LandError:
        if self.armed:
            error = self.act(number, ["pr", "merge", str(number), "--disable-auto"])
            if error is not None and not AUTO_OFF.search(str(error)):
                return Unwatched(f"{why}; auto-merge could NOT be turned off ({error})")
            self.armed = False
            why += "; auto-merge turned off"
        return Refused(why)

    def act(self, number: int, args: list[str]) -> LandError | None:
        try:
            self.gh(args)
            return None
        except LandError as e:
            if oid := merged_oid(self.view(number, waiting=True)):
                self.say(f"{e}; PR #{number} is merged")
                raise AlreadyMerged(oid) from e
            return e

    def open_pr(self, number: int, *, resync: bool = True) -> dict[str, Any]:
        start = self.clock()
        while True:
            pr = self.view(number, waiting=True)
            if pr is None:  # why: a network or GitHub-side error at the start is read again, not a refusal
                if self.clock() - start > MERGEABLE_WAIT:
                    raise Refused(f"PR #{number} could not be read for {MERGEABLE_WAIT} s")
                self.sleep(self.poll)
                continue
            check_open(number, pr)
            if pr.get("headRefOid") in self.resynced:  # why: GitHub has not yet read the resync's push
                pass
            elif conflicting(pr):
                if not resync:
                    return pr
                self.resync_or_stop(number, pr)
                start = self.clock()
            elif pr.get("mergeable") == "MERGEABLE":
                return pr
            if self.clock() - start > MERGEABLE_WAIT:
                raise Refused(f"GitHub has not said whether PR #{number} merges cleanly after {MERGEABLE_WAIT} s")
            self.sleep(self.poll)

    def resynced_pr(self, number: int, pr: dict[str, Any]) -> dict[str, Any]:
        if not conflicting(pr):
            return pr
        pr = self.open_pr(number)
        self.check_reviewed(number, pr)  # why: the resync's merge commit is a new head
        return pr

    def resync_or_stop(self, number: int, pr: dict[str, Any]) -> None:
        head, self.branch = str(pr.get("headRefOid") or ""), str(pr.get("headRefName") or self.branch)
        if self.resync is None:
            raise Refused(self.conflict(number, pr))
        if len(self.resynced) >= land_resync.LIMIT:
            got = land_resync.Outcome(why=f"it was resynced {land_resync.LIMIT} times in this land run already")
        else:
            got = self.resync(self.branch, head)
        if got.why:
            text = f"{self.conflict(number, pr)}; land did not resync: {got.why}"
            self.friction("conflict", text, pr=number, head=head, tool="land", once=False)
            raise Refused(text)
        self.resynced.append(head)
        place = f"in {got.where}" if got.where else f"with git merge-tree, no worktree used ({got.note})"
        line = f"land resynced PR #{number}: merged origin/main at {got.main[:12]} {place}, pushed {got.head[:12]}"
        self.friction("resync", line, pr=number, head=head, new_head=got.head, main=got.main, once=False)
        self.say(line)

    def check_reviewed(self, number: int, pr: dict[str, Any], *, waiting: bool = False) -> bool:
        call = ["api", "--paginate", f"repos/{{owner}}/{{repo}}/pulls/{number}/files", "--jq", FILES_JQ]
        try:
            files = [line for line in self.gh(call).splitlines() if line.strip()]
            prefixes = risky_paths(self.root)
            shared = pr_mix.mixed(number, self.gh(pr_mix.LIST), DEPENDABOT)
        except LandError as e:
            if waiting and GH_NETWORK_ERROR.search(str(e)):
                self.say(f"the file list could not be read ({e}); the review rule is checked again at the next poll")
                return False
            raise self.refuse(number, f"the review rule cannot be checked on PR #{number}: {e}") from e
        except ValueError as e:
            raise self.refuse(number, f"the mixing rule cannot be checked on PR #{number}: {e}") from e
        if not files:
            raise self.refuse(number, f"gh listed no changed file for PR #{number}: the review rule cannot be checked")
        if shared:
            raise self.refuse(
                number,
                f"PR #{number} carries {len(shared)} commit(s) of another open PR: {'; '.join(shared)}. One PR's "
                "work would ride the other's to main: take the commits off one branch (or close that PR), then "
                "make land again",
            )
        if (risky := unreviewed(pr, files, prefixes)) and risky != self.warned:
            self.warned = risky
            self.warn(number, f"PR #{number} changes {', '.join(risky)} and its description has no review line")
        return True

    def check_eta(self, number: int, pr: dict[str, Any]) -> None:
        if not self.events:
            return
        tool = load_tool(self.root / "factory/agent/eta.py", "eta")
        if tool is None:
            raise Refused("factory/agent/eta.py is missing: the ETA rule cannot be checked")
        if problem := tool.lane_line_problem(str(pr.get("body") or "")):
            raise Refused(f"PR #{number}: {problem}")
        self.lane = tool.lane_of(str(pr.get("body") or ""))
        try:  # why: a passed ETA moves forward and the land goes on (R56); only a bad ETA= stops
            lines = tool.gate(self.lane, self.eta, folder=self.events_folder, left=tool.typical_left("land"))
        except tool.EtaError as e:
            raise Refused(str(e)) from e
        for line in lines:
            self.say(line)

    def lane_open(self, number: int) -> str:
        # why: a lane with another open PR keeps its ETA (lanes.open_etas); "unknown" keeps it too
        tool = load_tool(self.root / "factory/agent/eta.py", "eta")
        if self.lane is None or tool is None:
            return ""
        mine = tuple(x.casefold() for x in self.lane)
        try:
            prs = json.loads(self.gh(["pr", "list", "--state", "open", "--limit", "300", "--json", "number,body"]))
            return " ".join(
                f"#{p['number']}"
                for p in prs
                if p.get("number") != number
                and (lane := tool.lane_of(str(p.get("body") or "")))
                and tuple(x.casefold() for x in lane) == mine
            )
        except (LandError, ValueError, TypeError, KeyError, AttributeError) as e:
            self.say(f"the lane's other open PRs cannot be listed ({e}); its ETA stays")
            return "unknown"

    def warn(self, number: int, text: str) -> None:
        self.say(f"WARNING: {text}; it lands anyway (a review line looks like '{REVIEWED_EXAMPLE}')")
        self.note(number, text)

    def note(self, number: int, text: str) -> None:
        try:
            events = load_tool(self.root / "factory/agent/events.py", "events") if self.events else None
            if events is not None:
                events.append("note", f"make land: {text}", pr=number, folder=self.events_folder)
        except (OSError, ValueError, ImportError) as e:
            self.say(f"status event not written: {e}")

    def check_main(self, number: int, pr: dict[str, Any]) -> None:
        ci = load_tool(self.root / "tools/hosts/deploy/ci_pass.py", "ci_pass")
        if ci is None:
            raise LandError(f"tools/hosts/deploy/ci_pass.py is missing in {self.root}")
        try:
            self.slug, line, self.fixes = land_main_red.gate(
                ci, self.root, self.gh, LandError, land_main_red.Pr(number, str(pr.get("body") or ""))
            )
        except land_main_red.Refusal as e:
            self.friction("main_red", f"main is red; PR #{number} refused: {e}", pr=number)
            raise Refused(f"main is red: only a fix-forward PR lands, and {e}. {MAIN_RED_RULE}") from e
        if self.fixes:
            self.friction("main_red", line, pr=number, run=self.fixes)
        self.say(line)

    def check_merged(self, number: int, pr: dict[str, Any]) -> None:
        if self.merged_check is None:
            return
        head = str(pr["headRefOid"])
        got = self.merged_check(number, head, str(pr.get("body") or ""))
        # why: its own row beside land-queue and land-ci; mode ran, or hit when a CI run passed the same merged tree
        run_progress.note("merged-tree", "ran" if got.ran else "hit", f"pr={number}", runner="land")
        run_progress.record("land", "merged-tree", got.seconds, "ok" if got.ok else "failed")
        if got.note:
            self.say(got.note)
        if not got.ok:
            self.friction("merged_tree", got.why, pr=number, head=head, guards=" ".join(got.failed), once=False)
            raise self.refuse(number, got.why)
        if got.ran:
            self.say(f"guards passed on the merge of {head[:12]} with origin/main ({got.seconds:.0f} s)")

    def friction(self, sub: str, text: str, *, pr: int, once: bool = True, **fields: Any) -> None:
        try:
            events = load_tool(self.root / "factory/agent/events.py", "events") if self.events else None
            if events is not None:
                events.friction(sub, f"make land: {text}", pr=pr, folder=self.events_folder, once=once, **fields)
        except (OSError, ValueError, ImportError) as e:
            self.say(f"friction event not written: {e}")

    def check_strict(self) -> None:
        call = ["api", f"repos/{self.slug}/branches/main/protection/required_status_checks"]
        try:
            strict = json.loads(self.gh(call)).get("strict")
        except (LandError, ValueError, AttributeError) as e:
            self.say(f"WARNING: could not read main's strict setting ({e})")
            return
        if strict is True:
            self.say(
                "WARNING: main's required_status_checks.strict is True: GitHub makes every PR catch up to main "
                "before it merges, which R52 no longer asks for (ADR-042, 2026-12-18). Turn it off: gh api -X PATCH "
                f"repos/{self.slug}/branches/main/protection/required_status_checks -F strict=false"
            )

    def join(self, number: int) -> None:
        if self.queue is not None:
            try:
                self.queue.join(number, self.pid)
            except land_queue.QueueError as e:
                raise Refused(str(e)) from e

    def leave(self, number: int) -> None:
        if self.queue is not None:
            try:
                self.queue.leave(number, self.pid)
            except land_queue.QueueError as e:
                self.say(f"this job's place in the land queue could not be given up ({e}); it lapses when it ends")

    def ships(self, files: list[str]) -> str:
        live = load_tool(self.root / "tools/hosts/live_paths.py", "live_paths")
        listed = list(live.shipped()) if live is not None else []
        hosts = sorted(f for f in files if live is not None and live.live(f, listed))
        site = land_site.site_files(files)
        parts = ([f"layout hosts ({', '.join(hosts)})"] if hosts else []) + (
            [f"site ({', '.join(site)})"] if site else []
        )
        return "ships: " + ("; ".join(parts) + ". A deploy is due; land does not deploy." if parts else "nothing")

    def land(self, number: int, *, squash: bool = False, watch_main: bool = True) -> int:
        """Steps 1 to 4 and the ships line; the exit code. Raises only what it did not expect."""
        began = self.clock()
        try:
            self.join(number)
            pr = self.open_pr(number, resync=False)  # why: the gates run before a resync pushes to the PR
            self.check_reviewed(number, pr)
            self.branch, self.method = str(pr.get("headRefName", "")), "--squash" if squash else "--merge"
            self.check_eta(number, pr)
            self.check_main(number, pr)
            pr = self.resynced_pr(number, pr)
            self.check_strict()
            moved, began = self.queued(number, began)
            if moved:  # why: main and the PR moved while it waited
                pr = self.open_pr(number, resync=False)
                self.check_reviewed(number, pr)
                self.check_main(number, pr)
                pr = self.resynced_pr(number, pr)
            if pr.get("isDraft") is True:
                self.gh(["pr", "ready", str(number)])
                self.say(f"PR #{number} marked ready")
                self.check_reviewed(number, pr := self.open_pr(number))  # why: a push may land at `gh pr ready`
            self.check_merged(number, pr)
            self.arm(number, str(pr["headRefOid"]))
            self.merged_sha = self.ci_merged(number, str(pr["headRefOid"]), began)
        except AlreadyMerged as e:
            self.merged_sha = str(e)
        except LandError as e:
            if failed := CHECK_FAILED.search(str(e)):
                self.friction("check_failed", str(e), pr=number, head=failed.group(1))
            unsure = self.armed or isinstance(e, Unwatched)
            tail = f" Auto-merge may be armed: check PR #{number} on GitHub." if unsure else " Nothing was merged."
            self.say(f"STOP: {e}.{tail}")
            return UNWATCHED_EXIT if unsure else REFUSED_EXIT
        finally:
            self.leave(number)  # why: the next in line goes once this one merges or stops, before main's run
        self.merged_at = self.clock()
        self.say(f"Merged #{number}: {self.merged_sha}")
        # why: the merge event ends the lane's ETA; after main's run it came minutes late (S-L17, #1838)
        self.log_merge(number, f"merged {self.merged_sha}, main's push run not yet read")
        if self.fixes:  # why: one fix-forward PR per red run (merging.md, Main red)
            self.say(text := land_main_red.record(self.fixes, number))
            self.note(number, text)
        self.at_merge(number)
        code = self.watch_main(self.merged_sha) if watch_main else 0
        if code == MAIN_RED_EXIT:
            self.alert_red(number)
        self.files = [str(f.get("path")) for f in pr.get("files") or [] if isinstance(f, dict)]
        self.say(self.ships(self.files))
        return code

    def at_merge(self, number: int) -> None:
        # why: ADR-042 decision 5; land-wait returns at the mark, the landed row ends here and main's golden warm starts
        if self.merged_file is not None and (line := land_merged.mark(self.merged_file, self.merged_sha)):
            self.say(line)
        time_to_land.landed(number, True, "")
        self.landed_row = True
        try:
            lines = self.warm() if self.warm is not None else []
        except Exception as e:  # noqa: BLE001  # why: the merge stands; main's watch runs after it
            lines = [f"golden warm not started ({type(e).__name__}: {e})"]
        for line in lines:
            self.say(line)

    def alert_red(self, number: int) -> None:
        # why: owner_notify.main_red waits for two reds in a row; land-wait returned at the merge, so the job raises it
        try:
            if why := land_merged.red_notice(self.gh, self.red_run):
                self.say(why)
                return
            events = load_tool(self.root / "factory/agent/events.py", "events") if self.events else None
            if events is not None:
                text = land_merged.alert_red(events, number, self.lander, self.red_run, self.events_folder)
                self.say(f"owner notice raised: {text}")
        except Exception as e:  # noqa: BLE001  # why: the merge stands; the result is still written
            self.say(f"main-red notice not written: {e}")

    def finish(self, number: int, code: int) -> None:
        ends = {0: "main green", MAIN_RED_EXIT: "main red", UNWATCHED_EXIT: "main's run not watched to the end"}
        stop = next((line for line in reversed(self.out) if line.startswith("STOP")), "no output")
        reason = f"merged {self.merged_sha}, {ends.get(code, f'exit {code}')}" if self.merged_sha else stop
        if self.merged_sha and not self.merge_logged:
            self.log_merge(number, reason)
        elif self.events:  # why: after a merge event, the job's end (main green or red) is a land event
            try:
                if (events := load_tool(self.root / "factory/agent/events.py", "events")) is not None:
                    events.append("land", reason, pr=number, exit=code, head=self.stop_head, folder=self.events_folder)
            except (OSError, ValueError, ImportError) as e:
                self.say(f"status event not written: {e}")
        # why: lane agents leave project pages to the lead (P-L43); unowned (one-off work) has no page
        if self.merged_sha and self.lane and self.lane[0] != "unowned":
            self.say(f"Lane {self.lane[1]} merged: update its row in wiki/projects/{self.lane[0]}.md")
        if not self.landed_row:  # why: a merge wrote it at the merge (at_merge)
            time_to_land.landed(number, False, time_to_land.cause_of(reason))
        self.say(f"land of #{number} ended with exit {code}: {reason}")

    def log_merge(self, number: int, text: str) -> None:
        if not self.events or self.merge_logged:
            return
        try:
            if (events := load_tool(self.root / "factory/agent/events.py", "events")) is not None:
                lane = dict(zip(("project", "lane"), self.lane or ()))  # why: a merged lane needs no ETA (eta.py)
                lane_open = self.lane_open(number) if lane else ""
                events.append(
                    "merge",
                    text,
                    pr=number,
                    commit=self.merged_sha,
                    folder=self.events_folder,
                    lane_open=lane_open,
                    **lane,
                )
                self.merge_logged = True
        except Exception as e:  # noqa: BLE001  # why: best effort; main's watch runs after it whatever it raises
            self.say(f"status event not written: {e}")


def on_signal(signum: int, _frame: FrameType | None) -> None:
    raise LandError(f"stopped by signal {signal.Signals(signum).name}")


def run_job(
    lander: Lander, number: int, *, squash: bool = False, watch_main: bool = True, log_dir: Path = LOG_DIR
) -> int:
    code = REFUSED_EXIT
    lander.merged_file = log_dir / f"{number}{land_merged.MERGED}"
    try:
        lander.merged_file.unlink(missing_ok=True)  # why: a mark from an earlier land of the PR is not this merge
        (log_dir / f"{number}{land_merged.RESULT}").unlink(missing_ok=True)  # why: nor is an old result (WATCH=1)
        try:
            code = lander.land(number, squash=squash, watch_main=watch_main)
        except BaseException as e:  # every end gets its result line
            code = UNWATCHED_EXIT if lander.armed or lander.merged_sha else REFUSED_EXIT
            tail = (
                f"Auto-merge is armed: check PR #{number} on GitHub." if code != REFUSED_EXIT else "Nothing was merged."
            )
            lander.say(f"STOP: {type(e).__name__}: {e}. {tail}")
        lander.finish(number, code)
        if lander.merged_sha and lander.housekeeping is not None:
            try:
                landed = {"landed": lander.branch} if code == 0 and watch_main and lander.branch else {}
                lines = lander.housekeeping(lander.root, **landed)
            except Exception as e:  # the merge stands
                lines = [f"housekeeping not run ({type(e).__name__}: {e})"]
            for line in lines:
                lander.say(line)
        if code == 0 and watch_main and lander.site is not None:  # why: after the fast-forward; layout hosts never
            try:
                line = lander.site(number, lander.merged_sha, lander.files)
            except Exception as e:  # noqa: BLE001  # why: the merge stands; the result is still written
                line = f"site deploy not run ({type(e).__name__}: {e})"
            if line:
                lander.say(line)
        if lander.merged_sha and lander.merged_at is not None:  # why: main's watch, the end events and housekeeping
            lander.phase(number, "post-merge", lander.merged_at, "ok" if code == 0 else "failed")
    finally:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / f"{number}.result").write_text(json.dumps({"code": code, "at": time.time()}), encoding="utf-8")
            (log_dir / f"{number}.pid").unlink(missing_ok=True)
        except OSError as e:
            lander.say(f"result not written: {e}")
    return code


def detach(a: argparse.Namespace, log_dir: Path = LOG_DIR, spawn: Callable[..., Any] = subprocess.Popen) -> int:
    """Start the land as a background job in a session of its own; exit 0 means started, not merged."""
    log, result = log_dir / f"{a.pr}.log", log_dir / f"{a.pr}.result"
    pid = job_pid(a.pr, log_dir)
    if pid is not None and not result.exists():
        print(f"#{a.pr} already has a land job (PID {pid}); log: {log}. Nothing new was started.")
        return 0
    log_dir.mkdir(parents=True, exist_ok=True)
    result.unlink(missing_ok=True)
    (log_dir / f"{a.pr}{land_merged.MERGED}").unlink(missing_ok=True)  # why: land-wait must not return at an old mark
    args = (
        (
            [str(a.pr), "--watch", "--poll", str(a.poll)]
            + ["--squash"] * a.squash
            + ["--no-watch-main"] * a.no_watch_main
        )
        + (["--eta", a.eta] if a.eta else [])
        + ["--verbose"] * a.verbose
    )
    with log.open("a", encoding="utf-8") as out:
        out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} make land PR={a.pr}\n")
        out.flush()
        job = spawn(
            [sys.executable, str(Path(__file__).resolve()), *args],
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    (log_dir / f"{a.pr}.pid").write_text(str(job.pid), encoding="utf-8")
    print(
        f"landing #{a.pr} in the background (PID {job.pid}); log: {log}. Exit 0 means started, not merged: "
        f"make land-wait PR={a.pr} waits for the merge."
    )
    return 0


def wait(
    number: int, log_dir: Path = LOG_DIR, sleep: Callable[[float], None] = time.sleep, *, main: bool = False
) -> int:
    job = land_merged.Job(
        log_dir, lambda: job_pid(number, log_dir) is not None, lambda: pr_watch.watch(number, run_gh, sleep), sleep
    )
    return land_merged.wait(number, job, main=main)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="land.py",
        description="Merge one PR through GitHub's auto-merge and watch "
        "main's push run. A background job unless --watch. Deploys the website after main's run passes; never the Pi or Windows.",
    )
    ap.add_argument("pr", type=int, help="the PR number")
    ap.add_argument("--squash", action="store_true", help="squash-merge (the lead's choice only)")
    ap.add_argument("--poll", type=float, default=POLL, help=f"seconds between polls (default {POLL})")
    ap.add_argument("--no-watch-main", action="store_true", help="tests only: skip watching main's push run")
    ap.add_argument("--watch", action="store_true", help="run in the foreground to the end")
    ap.add_argument("--wait", action="store_true", help="wait for the merge or the job's exit code (make land-wait)")
    ap.add_argument("--main", action="store_true", help="with --wait: wait for main's push run too (MAIN=1)")
    ap.add_argument("--eta", default="", help="HH:MM or +Nm: the lane's new ETA, posted before the land (ETA=)")
    ap.add_argument("--verbose", action="store_true", help="every sweep line in the land log (VERBOSE=1)")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    if a.wait:
        return wait(a.pr, main=a.main)
    if a.eta.strip() and not resolve_eta(a):
        return 2
    return foreground(a) if a.watch else detach(a)


def resolve_eta(a: argparse.Namespace) -> bool:
    tool = load_tool(ROOT / "factory/agent/eta.py", "eta")
    if tool is None:
        print("make land: factory/agent/eta.py is missing, so ETA= cannot be posted; nothing was started")
        return False
    try:
        a.eta = tool.resolve(a.eta, tool.events.now(), dated=True)  # why: +Nm counts from make land, not the job
    except tool.EtaError as e:
        print(f"make land: {e}; nothing was started", file=sys.stderr)
        return False
    return True


def foreground(a: argparse.Namespace) -> int:
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, on_signal)
    housekeeping = load_tool(ROOT / "factory/agent/housekeeping.py", "housekeeping")
    after_land = getattr(housekeeping, "after_land", None)
    if after_land is not None and not a.verbose:
        after_land = functools.partial(after_land, quiet=LOG_DIR / f"{a.pr}.sweep.log")
    lander = Lander(
        poll=a.poll,
        events=True,
        housekeeping=after_land,
        eta=a.eta,
        queue=land_queue.Queue(LOG_DIR / "queue"),
        diagnose=land_conflict.diagnose(ROOT),
        merged_check=land_conflict.MergedCheck(land_conflict.git_in(ROOT), passed=land_conflict.guards_passed),
        resync=land_resync.Resync(land_conflict.git_in(ROOT)),
        warm=functools.partial(housekeeping.at_merge, ROOT) if hasattr(housekeeping, "at_merge") else None,
        lander=land_merged.lander_name(load_tool(ROOT / "factory/agent/holds.py", "holds")),
        site=land_site.SiteDeploy(main_checkout(ROOT), load_tool(ROOT / "factory/agent/events.py", "events")),
    )
    return run_job(lander, a.pr, squash=a.squash, watch_main=not a.no_watch_main)


if __name__ == "__main__":
    sys.exit(main())
