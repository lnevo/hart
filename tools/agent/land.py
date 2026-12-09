#!/usr/bin/env python3
"""The coordinator's half of shipping a PR: `make land PR=N` (the lane's half is `make ready`). GitHub does the merge.

    land.py N [--squash] [--poll S] [--no-watch-main] [--watch | --wait]

`make land` starts the steps below as a background job writing to ~/.cache/hart/land/<N>.log and returns at once
(exit 0 means started, not merged). The job writes its exit code to <N>.result; `make land-wait PR=N` (--wait) waits
for it. `--watch` (`WATCH=1`) runs the steps in the foreground. A PR whose job still runs is not started again.

1. The PR is open, its base is main, its head has a full SHA, no commit is on another open PR (pr_mix.py); main is not red (G0c)
   unless the PR fixes forward, one per red run (land_main_red.py); a RISKY path with no Reviewed: line is a WARNING and a note event. `mergeable` is read until known.
2. Main's strict setting is read (a WARNING when off, ADR-042). It waits its turn (land_queue.py). A draft is marked
   ready, the PR read again. `gh pr merge N --auto --merge --match-head-commit <head>` arms it on the head read
   (`--squash` only when asked; never --admin); a moved branch is read again. GitHub merges once it holds main and `check` passed.
3. The job polls, a line every HEARTBEAT seconds. A PR behind main gets `gh pr update-branch N`. `check` ending in
   STOPPING, a conflict, a closed PR or auto-merge off on two reads stops it with exit 1 (auto-merge off first).
   READ_FAILS failed gh calls in a row or STALL s with no change stop it with exit 5, auto-merge left as is. A PR clean
   with `check` passed for STUCK_GRACE seconds is merged directly, MERGE_TRIES times at most.
4. Main's push run of check.yml for the merge commit, by its full SHA, is watched to the end; red prints MAIN_RED_RULE.
5. What the PR ships (hosts in tools/hosts/live_paths.txt, www/, or nothing), a status portal event (events.py), the
   end line, housekeeping.py's after_land, then the result file and the PID file's removal. Nothing deploys.

Every end, an exception or a signal included, writes the result and a line "land of #N ended with exit C". Exit 0
merged and main green, 1 stopped with nothing merged, 2 a bad call or no result for --wait, 4 (MAIN_RED_EXIT) merged
and main red, 5 (UNWATCHED_EXIT) auto-merge armed or merged but not watched. Lander.gh runs every gh call.
"""

from __future__ import annotations

import argparse
import csv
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

hartlib.root.use("tools/agent")
import land_conflict  # noqa: E402
import land_main_red  # noqa: E402
import land_queue  # noqa: E402
import pr_mix  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LOG_DIR = Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land")
CHECK, WORKFLOW, SITE = "check", "check.yml", "www/"
GH_TIMEOUT = 60
POLL = 15  # seconds between polls
HEARTBEAT = 180  # seconds between "still waiting" lines
MERGEABLE_WAIT = 300  # seconds for GitHub to compute `mergeable`
REGISTER_WAIT = 600  # seconds for main's push run to appear
RUN_WAIT = 3600  # seconds for main's push run to finish once it exists
STUCK_GRACE, MERGE_TRIES, READ_FAILS, STALL = 180, 3, 20, 7200
STOPPING = ("FAILURE", "TIMED_OUT", "STARTUP_FAILURE", "ACTION_REQUIRED")
PASSING = ("SUCCESS", "SKIPPED", "NEUTRAL")
GH_NETWORK_ERROR = re.compile(
    r"i/o timeout|connection refused|connection reset|error connecting to|TLS handshake "
    r"timeout|no such host|network is unreachable|temporary failure in name resolution|HTTP 50[234]\b"
    # why: GitHub's passing GraphQL error, and gh's last stderr line when it cannot connect (#1577, #1790, #1845)
    r"|something went wrong while executing your query|check your internet connection",
    re.I,
)
HEAD_MOVED = re.compile(
    r"head branch was modified|expected head|head (?:sha|oid|commit)? ?(?:does not|did not) match", re.I
)
CONFLICT_WORDS = re.compile(r"conflict|not mergeable|cannot be merged|could not (?:be )?merge", re.I)
AUTO_OFF = re.compile(r"not enabled|not in (?:the )?auto.?merge|already (?:disabled|off)", re.I)
REFUSED_EXIT, MAIN_RED_EXIT, UNWATCHED_EXIT = 1, 4, 5
SHA = re.compile(r"[0-9a-f]{40}")
MAIN_RED_RULE = (
    "Main red: give no go and deploy nothing until main is green again. The PR that broke it fixes forward "
    "(one per red run), or one PR reverts it (.claude/skills/coordinate/merging.md, After a merge)."
)
VIEW = (
    "state,headRefOid,headRefName,baseRefName,mergeable,mergeStateStatus,isDraft,files,autoMergeRequest,"
    "mergeCommit,statusCheckRollup,body,author"
)
# why: .claude/workflows/lane.js's RISKY holds the same prefixes (test_land_review.py checks it).
RISKY = "tools/agent/risky_paths.csv"
# why: a count before "finding" ("0 finding(s)", "3 findings"); "Reviewed: none" or "Reviewed: yes" does not count.
REVIEWED = re.compile(r"^[ \t]*Reviewed:.*?\b\d+[ \t]+findings?\b.*$", re.I | re.M)
# why: the REST list has no 100-file cap; a rename lists its old path too, so moving a file out of a prefix counts.
FILES_JQ = ".[] | .filename, (.previous_filename // empty)"
REVIEWED_EXAMPLE = "Reviewed: /code-review high, 3 findings, 2 fixed after finding-verifier"
DEPENDABOT = ("app/dependabot", "dependabot[bot]")  # why: gh says app/dependabot, the REST API dependabot[bot]


class LandError(Exception):
    """A reason to stop, said in one line."""


class Refused(LandError):
    """Stopped with nothing merged (auto-merge, if armed, turned off)."""


class Unwatched(LandError):
    pass


class AlreadyMerged(Exception):
    pass


def merged_oid(pr: dict[str, Any] | None) -> str:
    commit: Any = (pr or {}).get("mergeCommit")
    oid = str(commit.get("oid", "")) if isinstance(commit, dict) else ""
    return oid if (pr or {}).get("state") == "MERGED" and SHA.fullmatch(oid) else ""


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


def check_state(pr: dict[str, Any]) -> tuple[str, str]:
    runs = [r for r in pr.get("statusCheckRollup") or [] if isinstance(r, dict) and r.get("name") == CHECK]
    if not runs:
        return "", ""
    newest = max(runs, key=lambda r: str(r.get("completedAt") or r.get("startedAt") or ""))
    return str(newest.get("status") or "").upper(), str(newest.get("conclusion") or "").upper()


@dataclass
class Lander:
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
    method: str = "--merge"
    merges: int = 0
    moves: int = 0
    fails: int = 0
    slug: str = ""
    fixes: int = 0
    clean_since: float | None = None
    warned: list[str] = field(default_factory=list)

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

    def open_pr(self, number: int) -> dict[str, Any]:
        start = self.clock()
        while True:
            pr = self.view(number, waiting=True)
            if pr is None:  # why: a network or GitHub-side error at the start is read again, not a refusal
                if self.clock() - start > MERGEABLE_WAIT:
                    raise Refused(f"PR #{number} could not be read for {MERGEABLE_WAIT} s")
                self.sleep(self.poll)
                continue
            if pr.get("state") != "OPEN":
                raise Refused(f"PR #{number} is {pr.get('state') or 'in no known state'}, not open")
            if pr.get("baseRefName") != "main":
                raise Refused(f"PR #{number} targets {pr.get('baseRefName')!r}, not main")
            if not SHA.fullmatch(str(pr.get("headRefOid", ""))):
                raise Refused(f"PR #{number} has no full head SHA ({pr.get('headRefOid')!r})")
            if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
                raise Refused(self.conflict(number, pr))
            if pr.get("mergeable") == "MERGEABLE":
                return pr
            if self.clock() - start > MERGEABLE_WAIT:
                raise Refused(f"GitHub has not said whether PR #{number} merges cleanly after {MERGEABLE_WAIT} s")
            self.sleep(self.poll)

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
        tool = load_tool(self.root / "tools/agent/eta.py", "eta")
        if tool is None:
            raise Refused("tools/agent/eta.py is missing: the ETA rule cannot be checked")
        if problem := tool.lane_line_problem(str(pr.get("body") or "")):
            raise Refused(f"PR #{number}: {problem}")
        self.lane = tool.lane_of(str(pr.get("body") or ""))
        rerun = tool.make_command("land", {"PR": number, "SQUASH": self.method == "--squash"})
        try:
            lines = tool.gate(self.lane, self.eta, rerun, folder=self.events_folder)
        except tool.EtaError as e:
            raise Refused(str(e)) from e
        for line in lines:
            self.say(line)

    def lane_open(self, number: int) -> str:
        # why: a lane with another open PR keeps its ETA (lanes.open_etas); "unknown" keeps it too
        tool = load_tool(self.root / "tools/agent/eta.py", "eta")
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
            events = load_tool(self.root / "tools/agent/events.py", "events") if self.events else None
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
            raise Refused(f"main is red: only a fix-forward PR lands, and {e}. {MAIN_RED_RULE}") from e
        self.say(line)

    def check_strict(self) -> None:
        call = ["api", f"repos/{self.slug}/branches/main/protection/required_status_checks"]
        try:
            strict = json.loads(self.gh(call)).get("strict")
        except (LandError, ValueError, AttributeError) as e:
            strict = f"unreadable ({e})"
        if strict is not True:
            self.say(
                f"WARNING: main's required_status_checks.strict is {strict}: GitHub does not require branches to "
                "be up to date, so R52 is not enforced (ADR-042). Turn it on: gh api -X PATCH "
                f"repos/{self.slug}/branches/main/protection/required_status_checks -F strict=true"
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

    def wait_turn(self, number: int) -> bool:
        # why: unarmed and not updated while it waits, so a merge ahead does not rerun its `check` (P-L38)
        if self.queue is None:
            return False
        said, shown = self.clock(), list[int]()
        while True:
            ahead = self.queue_ahead(self.queue, number)
            if not ahead:
                if shown:
                    self.say(f"{time.strftime('%H:%M')} #{number}'s turn: the landings ahead of it ended")
                return bool(shown)
            if ahead != shown or self.clock() - said >= HEARTBEAT:
                if shown:  # why: a PR merged or closed by hand while it waited needs no turn
                    self.check_still_open(number)
                said, shown = self.clock(), ahead
                self.say(f"{time.strftime('%H:%M')} #{number} {land_queue.waiting_line(ahead)}")
            self.sleep(self.poll)

    def queue_ahead(self, queue: land_queue.Queue, number: int) -> list[int]:
        try:
            ahead, rejoined = queue.turn(number, self.pid)
        except land_queue.QueueError as e:
            raise Refused(str(e)) from e
        if rejoined:
            self.say(f"#{number}'s place in the land queue was gone: it joins again at the back")
        for gone in queue.dropped:
            self.say(f"#{gone.pr}'s land job (PID {gone.pid}) is gone: it leaves the queue")
        queue.dropped.clear()
        return ahead

    def check_still_open(self, number: int) -> None:
        pr = self.view(number, waiting=True) or {}
        if oid := merged_oid(pr):
            raise AlreadyMerged(oid)
        if pr and pr.get("state") != "OPEN":
            raise Refused(f"PR #{number} is {pr.get('state')} while it waited its turn, not merged")

    def arm(self, number: int, head: str) -> None:
        error = self.act(number, ["pr", "merge", str(number), "--auto", self.method, "--match-head-commit", head])
        if error is None:
            self.armed = True
            self.say(f"auto-merge armed on #{number} at {head[:12]}; GitHub merges once `{CHECK}` passes")
        elif HEAD_MOVED.search(str(error)):
            # why: wait_merged reads the new head and checks its review and mixing rules before it arms it (#1635)
            self.moves += 1
            moved = f"the branch moved from {head[:12]} before auto-merge was armed"
            if self.moves > MERGE_TRIES:
                raise Refused(f"{moved}, {self.moves} times: make land PR={number} once it stops moving") from error
            self.say(f"{moved}: arming its new head")
        elif GH_NETWORK_ERROR.search(str(error)):
            self.fails += 1
            self.say(f"{error}; reading at the next poll whether auto-merge is on")
        else:
            raise error

    def update(self, number: int, pr: dict[str, Any]) -> bool:
        error = self.act(number, ["pr", "update-branch", str(number)])
        if error is None:
            self.say(f"PR #{number} is behind main: gh pr update-branch (auto-merge stays on)")
            return True
        if CONFLICT_WORDS.search(str(error)):
            raise self.refuse(number, f"{error}. {self.conflict(number, pr)}") from error
        if not (GH_NETWORK_ERROR.search(str(error)) or HEAD_MOVED.search(str(error))):
            raise self.refuse(number, str(error)) from error
        self.say(f"{error}; trying again at the next poll")
        return False

    def stuck(self, number: int, pr: dict[str, Any], head: str, ready: bool) -> None:
        self.clean_since = (self.clock() if self.clean_since is None else self.clean_since) if ready else None
        if self.clean_since is None or self.clock() - self.clean_since <= STUCK_GRACE:
            return
        if self.merges >= MERGE_TRIES:
            raise self.refuse(
                number,
                f"GitHub has not merged PR #{number}, clean with `{CHECK}` passed on "
                f"{head[:12]}, after {MERGE_TRIES} direct merges: not merged; see the PR on GitHub",
            )
        self.check_reviewed(number, pr)
        self.merges += 1
        self.say(
            f"#{number} clean with `{CHECK}` passed on {head[:12]} but not merged for {STUCK_GRACE} s: merging "
            f"it directly ({self.merges} of at most {MERGE_TRIES})"
        )
        error = self.act(number, ["pr", "merge", str(number), self.method, "--match-head-commit", head])
        self.say(f"direct merge: {error}" if error else "direct merge sent")
        self.clean_since = self.clock()

    def wait_merged(self, number: int, target: str) -> str:
        said = progress = self.clock()
        unarmed, updated_from, head = 0, "", target
        last: tuple[Any, ...] = ()
        while True:
            self.check_watched(number, progress)
            pr = self.view(number, waiting=True)
            if pr is None:
                self.fails += 1
                self.sleep(self.poll)
                continue
            self.fails = 0 if self.armed else self.fails
            if oid := merged_oid(pr):
                return oid
            self.check_mergeable(number, pr)
            now, (status, conclusion) = str(pr.get("headRefOid")), check_state(pr)
            state = (now, status, conclusion, pr.get("mergeStateStatus"), bool(pr.get("autoMergeRequest")))
            last, progress = (last, progress) if state == last else (state, self.clock())
            if now != head:
                head = self.moved_head(number, pr, head, updated_from)
            if not self.armed and pr.get("autoMergeRequest"):
                self.armed = True
                self.say(f"auto-merge on #{number} is on")
            elif not self.armed:
                self.arm(number, head)
                self.sleep(self.poll)
                continue
            unarmed = 0 if pr.get("autoMergeRequest") else unarmed + 1
            if unarmed > 1:  # one read may race a direct merge
                self.armed = False
                raise Refused(f"auto-merge on PR #{number} was turned off on GitHub: not merged")
            if status == "COMPLETED" and conclusion in STOPPING:
                raise self.refuse(number, f"`{CHECK}` on {now[:12]} ended {conclusion.lower()}: not merged")
            if pr.get("mergeStateStatus") == "BEHIND" and now != updated_from and self.update(number, pr):
                updated_from = now
            passed = status == "COMPLETED" and conclusion in PASSING
            self.stuck(number, pr, now, pr.get("mergeStateStatus") == "CLEAN" and passed)
            said = self.heartbeat(number, said, f"`{CHECK}` {(status or 'not registered').lower()} on {now[:12]}")
            self.sleep(self.poll)

    def heartbeat(self, number: int, said: float, check: str) -> float:
        if self.clock() - said < HEARTBEAT:
            return said
        self.say(f"{time.strftime('%H:%M')} #{number} waiting for the merge: {check}")
        return self.clock()

    def check_watched(self, number: int, progress: float) -> None:
        if self.fails >= READ_FAILS or self.clock() - progress > STALL:
            why = f"{READ_FAILS} failed gh calls in a row" if self.fails >= READ_FAILS else f"no change, {STALL} s"
            left = "armed" if self.armed else "not armed"
            raise Unwatched(f"PR #{number}: {why}; auto-merge is left as it is ({left})")

    def check_mergeable(self, number: int, pr: dict[str, Any]) -> None:
        if pr.get("state") != "OPEN":
            raise self.refuse(number, f"PR #{number} is {pr.get('state')}, not merged")
        if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
            raise self.refuse(number, self.conflict(number, pr))

    def moved_head(self, number: int, pr: dict[str, Any], head: str, updated_from: str) -> str:
        now = str(pr.get("headRefOid"))
        by = "update-branch" if head == updated_from else "pushed by someone else"
        self.say(f"head moved to {now[:12]} ({by})")
        # why: a head whose files could not be read is checked again next poll
        return now if self.check_reviewed(number, pr, waiting=True) else head

    def watch_main(self, sha: str) -> int:
        start, seen = self.clock(), 0.0
        while True:
            pushes = ["run", "list", "--workflow", WORKFLOW, "--branch", "main", "--event", "push", "--commit", sha]
            try:
                runs = json.loads(self.gh([*pushes, "--json", "databaseId,status,conclusion,url,headSha"]))
            except LandError as e:
                self.say(f"{e}; reading again at the next poll")
                runs = []
            mine = [r for r in runs if r.get("headSha") == sha]
            run = max(mine, key=lambda r: int(r.get("databaseId", 0))) if mine else None
            if run is not None and run.get("status") == "completed":
                if run.get("conclusion") == "success":
                    self.say(f"main's push run {run['databaseId']} passed ({run.get('url')})")
                    return 0
                self.say(
                    f"main's push run {run['databaseId']} ended {run.get('conclusion')} ({run.get('url')}). "
                    f"{MAIN_RED_RULE}"
                )
                return MAIN_RED_EXIT
            seen = seen or (self.clock() if run is not None else 0.0)
            if self.clock() - (seen or start) > (RUN_WAIT if seen else REGISTER_WAIT):
                self.say(
                    f"main's push run not watched to the end. Watch it by hand: gh run list --workflow "
                    f"{WORKFLOW} --branch main --event push --commit {sha}"
                )
                return UNWATCHED_EXIT
            self.sleep(self.poll)

    def ships(self, files: list[str]) -> str:
        live = load_tool(self.root / "tools/hosts/live_paths.py", "live_paths")
        listed = list(live.shipped()) if live is not None else []
        hosts = sorted(f for f in files if any(f == p or f.startswith(p + "/") for p in listed))
        site = sorted(f for f in files if f.startswith(SITE))
        parts = ([f"layout hosts ({', '.join(hosts)})"] if hosts else []) + (
            [f"site ({', '.join(site)})"] if site else []
        )
        return "ships: " + ("; ".join(parts) + ". A deploy is due; land does not deploy." if parts else "nothing")

    def land(self, number: int, *, squash: bool = False, watch_main: bool = True) -> int:
        """Steps 1 to 4 and the ships line; the exit code. Raises only what it did not expect."""
        try:
            self.join(number)
            pr = self.open_pr(number)
            self.check_reviewed(number, pr)
            self.branch, self.method = str(pr.get("headRefName", "")), "--squash" if squash else "--merge"
            self.check_eta(number, pr)
            self.check_main(number, pr)
            self.check_strict()
            if self.wait_turn(number):  # why: main and the PR moved while it waited
                pr = self.open_pr(number)
                self.check_reviewed(number, pr)
                self.check_main(number, pr)
            if pr.get("isDraft") is True:
                self.gh(["pr", "ready", str(number)])
                self.say(f"PR #{number} marked ready")
                self.check_reviewed(number, pr := self.open_pr(number))  # why: a push may land at `gh pr ready`
            self.arm(number, str(pr["headRefOid"]))
            self.merged_sha = self.wait_merged(number, str(pr["headRefOid"]))
        except AlreadyMerged as e:
            self.merged_sha = str(e)
        except LandError as e:
            unsure = self.armed or isinstance(e, Unwatched)
            tail = f" Auto-merge may be armed: check PR #{number} on GitHub." if unsure else " Nothing was merged."
            self.say(f"STOP: {e}.{tail}")
            return UNWATCHED_EXIT if unsure else REFUSED_EXIT
        finally:
            self.leave(number)  # why: the next in line goes once this one merges or stops, before main's run
        self.say(f"Merged #{number}: {self.merged_sha}")
        # why: the merge event ends the lane's ETA; after main's run it came minutes late (S-L17, #1838)
        self.log_merge(number, f"merged {self.merged_sha}, main's push run not yet read")
        if self.fixes:  # why: one fix-forward PR per red run (merging.md, Main red)
            self.say(text := land_main_red.record(self.fixes, number))
            self.note(number, text)
        code = self.watch_main(self.merged_sha) if watch_main else 0
        self.say(self.ships([str(f.get("path")) for f in pr.get("files") or [] if isinstance(f, dict)]))
        return code

    def finish(self, number: int, code: int) -> None:
        ends = {0: "main green", MAIN_RED_EXIT: "main red", UNWATCHED_EXIT: "main's run not watched to the end"}
        stop = next((line for line in reversed(self.out) if line.startswith("STOP")), "no output")
        reason = f"merged {self.merged_sha}, {ends.get(code, f'exit {code}')}" if self.merged_sha else stop
        if self.merged_sha and not self.merge_logged:
            self.log_merge(number, reason)
        elif self.events:  # why: after a merge event, the job's end (main green or red) is a land event
            try:
                if (events := load_tool(self.root / "tools/agent/events.py", "events")) is not None:
                    events.append("land", reason, pr=number, exit=code, head=self.stop_head, folder=self.events_folder)
            except (OSError, ValueError, ImportError) as e:
                self.say(f"status event not written: {e}")
        if self.merged_sha and self.lane:  # why: lane agents leave project pages to the coordinator (P-L43)
            self.say(f"Lane {self.lane[1]} merged: update its row in wiki/projects/{self.lane[0]}.md")
        self.say(f"land of #{number} ended with exit {code}: {reason}")

    def log_merge(self, number: int, text: str) -> None:
        if not self.events or self.merge_logged:
            return
        try:
            if (events := load_tool(self.root / "tools/agent/events.py", "events")) is not None:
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
    try:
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
    finally:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            (log_dir / f"{number}.result").write_text(json.dumps({"code": code, "at": time.time()}), encoding="utf-8")
            (log_dir / f"{number}.pid").unlink(missing_ok=True)
        except OSError as e:
            lander.say(f"result not written: {e}")
    return code


def job_pid(number: int, log_dir: Path) -> int | None:
    try:
        pid = int((log_dir / f"{number}.pid").read_text(encoding="utf-8"))
        command = subprocess.run(
            ["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=GH_TIMEOUT
        ).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return pid if Path(__file__).name in command else None


def detach(a: argparse.Namespace, log_dir: Path = LOG_DIR, spawn: Callable[..., Any] = subprocess.Popen) -> int:
    """Start the land as a background job in a session of its own; exit 0 means started, not merged."""
    log, result = log_dir / f"{a.pr}.log", log_dir / f"{a.pr}.result"
    pid = job_pid(a.pr, log_dir)
    if pid is not None and not result.exists():
        print(f"#{a.pr} already has a land job (PID {pid}); log: {log}. Nothing new was started.")
        return 0
    log_dir.mkdir(parents=True, exist_ok=True)
    result.unlink(missing_ok=True)
    args = (
        [str(a.pr), "--watch", "--poll", str(a.poll)] + ["--squash"] * a.squash + ["--no-watch-main"] * a.no_watch_main
    ) + (["--eta", a.eta] if a.eta else [])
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
        f"make land-wait PR={a.pr} waits for the result."
    )
    return 0


def wait(number: int, log_dir: Path = LOG_DIR, sleep: Callable[[float], None] = time.sleep) -> int:
    result, log = log_dir / f"{number}.result", log_dir / f"{number}.log"
    while not result.exists() and job_pid(number, log_dir) is not None:
        sleep(5)
    try:
        code = int(json.loads(result.read_text(encoding="utf-8"))["code"])
    except (OSError, ValueError, KeyError, TypeError):
        print(f"no result for a land of #{number} in {result}: see {log}")
        return 2
    print(f"the land of #{number} ended with exit {code}; log: {log}")
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="land.py",
        description="Merge one PR through GitHub's auto-merge and watch "
        "main's push run. A background job unless --watch. Never deploys.",
    )
    ap.add_argument("pr", type=int, help="the PR number")
    ap.add_argument("--squash", action="store_true", help="squash-merge (the coordinator's choice only)")
    ap.add_argument("--poll", type=float, default=POLL, help=f"seconds between polls (default {POLL})")
    ap.add_argument("--no-watch-main", action="store_true", help="tests only: skip watching main's push run")
    ap.add_argument("--watch", action="store_true", help="run in the foreground to the end")
    ap.add_argument("--wait", action="store_true", help="wait for the background job's exit code (make land-wait)")
    ap.add_argument("--eta", default="", help="HH:MM or +Nm: the lane's new ETA, posted before the land (ETA=)")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    if a.wait:
        return wait(a.pr)
    if a.eta.strip():
        tool = load_tool(ROOT / "tools/agent/eta.py", "eta")
        if tool is None:
            print("make land: tools/agent/eta.py is missing, so ETA= cannot be posted; nothing was started")
            return 2
        try:
            a.eta = tool.resolve(a.eta, tool.events.now(), dated=True)  # why: +Nm counts from make land, not the job
        except tool.EtaError as e:
            print(f"make land: {e}; nothing was started", file=sys.stderr)
            return 2
    if not a.watch:
        return detach(a)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, on_signal)
    housekeeping = load_tool(ROOT / "tools/agent/housekeeping.py", "housekeeping")
    lander = Lander(
        poll=a.poll,
        events=True,
        housekeeping=getattr(housekeeping, "after_land", None),
        eta=a.eta,
        queue=land_queue.Queue(LOG_DIR / "queue"),
        diagnose=land_conflict.diagnose(ROOT),
    )
    return run_job(lander, a.pr, squash=a.squash, watch_main=not a.no_watch_main)


if __name__ == "__main__":
    sys.exit(main())
