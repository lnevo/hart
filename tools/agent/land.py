#!/usr/bin/env python3
"""The coordinator's half of shipping a PR: `make land PR=N` (the lane's half is `make ready`). GitHub does the merge.

    land.py N [--squash] [--poll S] [--no-watch-main] [--watch | --wait]

`make land` starts the steps below as a background job writing to ~/.cache/hart/land/<N>.log and returns at once
(exit 0 means started, not merged). The job writes its exit code to <N>.result; `make land-wait PR=N` (--wait) waits
for it. `--watch` (`WATCH=1`) runs the steps in the foreground. A PR whose job still runs is not started again.

1. The PR is open, its base is main, its head has a full SHA and main is not red (ci_pass.py's main_red, gate G0c).
   GitHub's `mergeable` is read until known (MERGEABLE_WAIT); a conflict stops it: merge origin/main in and push.
2. A draft is marked ready (`gh pr ready N`). A PR behind main (mergeStateStatus BEHIND, ADR-042) gets `gh pr
   update-branch N` and a wait for `check` on its new head, UPDATE_ROUNDS times at most; a failed update stops it.
   Then `gh pr merge N --auto --merge --match-head-commit <head>` (`--squash` only when asked; never --admin).
3. The job waits for the merge with no time limit while `check` is queued or running, a line every HEARTBEAT seconds.
   The newest `check` ending failure or timed_out, a conflict, a closed PR or auto-merge off on two reads stops it
   with exit 1 (auto-merge turned off first). A new head is armed again with its own SHA; a PR behind main is
   updated as in step 2 and armed again. A network error is a line and the next poll reads again.
4. Main's push run of check.yml for the merge commit, by its full SHA, is watched to the end; red prints MAIN_RED_RULE.
5. What the PR ships (hosts in tools/hosts/live_paths.txt, www/, or nothing), a status portal event (events.py), the
   end line, housekeeping.py's after_land, then the result file and the PID file's removal. Nothing deploys.

Every end, an exception or a signal included, writes the result and a line "land of #N ended with exit C". Exit 0
merged and main green, 1 stopped with nothing merged, 2 a bad call or no result for --wait, 4 (MAIN_RED_EXIT) merged
and main red, 5 (UNWATCHED_EXIT) auto-merge armed or merged but not watched. Lander.gh runs every gh call.
"""
from __future__ import annotations

import argparse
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

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
LOG_DIR = Path(os.environ.get("HART_LAND_LOGS") or Path.home() / ".cache/hart/land")
CHECK, WORKFLOW, SITE = "check", "check.yml", "www/"
GH_TIMEOUT = 60
POLL = 15                   # seconds between polls
HEARTBEAT = 180             # seconds between "still waiting" lines
MERGEABLE_WAIT = 300        # seconds for GitHub to compute `mergeable`
REGISTER_WAIT = 600         # seconds for main's push run, or `check` on an updated head, to appear
RUN_WAIT = 3600             # seconds for main's push run to finish once it exists
UPDATE_ROUNDS = 5
GH_RETRIES = 3
STATE_READS = 4
STUCK_GRACE, REARMS = 180, 3
GH_NETWORK_ERROR = re.compile(r"i/o timeout|connection refused|connection reset|error connecting to|TLS handshake "
                              r"timeout|no such host|network is unreachable|temporary failure in name resolution", re.I)
HEAD_MOVED = re.compile(r"head branch was modified|expected head|head (?:sha|oid|commit)? ?(?:does not|did not) match",
                        re.I)
RETRY = re.compile(f"{HEAD_MOVED.pattern}|{GH_NETWORK_ERROR.pattern}", re.I)
CONFLICT_WORDS = re.compile(r"conflict|not mergeable|cannot be merged|could not (?:be )?merge", re.I)
AUTO_OFF = re.compile(r"not enabled|not in (?:the )?auto.?merge|already (?:disabled|off)", re.I)
REFUSED_EXIT, MAIN_RED_EXIT, UNWATCHED_EXIT = 1, 4, 5
FAILED = ("FAILURE", "TIMED_OUT")
SHA = re.compile(r"[0-9a-f]{40}")
MAIN_RED_RULE = ("Main red: give no go and deploy nothing until main is green again. The PR that broke it fixes "
                 "forward, or one PR reverts it (.claude/skills/coordinate/merging.md, After a merge).")
VIEW = ("state,headRefOid,headRefName,baseRefName,mergeable,mergeStateStatus,isDraft,files,autoMergeRequest,"
        "mergeCommit,statusCheckRollup")


class LandError(Exception):
    """A reason to stop, said in one line."""


class Refused(LandError):
    """Stopped with nothing merged (auto-merge, if armed, turned off)."""


def run_gh(args: list[str]) -> str:
    """gh's stdout; LandError naming the call when it fails. No prompts."""
    call = f"gh {' '.join(args[:2])}"
    try:
        done = subprocess.run(["gh", *args], cwd=ROOT, capture_output=True, text=True, timeout=GH_TIMEOUT,
                              env={**os.environ, "GH_PROMPT_DISABLED": "1"})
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
    if str(path.parent) not in sys.path:
        sys.path.insert(0, str(path.parent))
    return importlib.import_module(name)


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
    events: bool = False                # write the status portal event (main sets it; the tests leave it off)
    events_folder: Path | None = None   # None: events.py's own folder
    housekeeping: Callable[..., list[str]] | None = None
    out: list[str] = field(default_factory=list)
    armed: bool = False
    merged_sha: str = ""
    branch: str = ""
    method: str = "--merge"
    updates: int = 0
    rearms: int = 0
    clean_since: float | None = None

    def conflict(self, number: int) -> str:
        return (f"PR #{number} conflicts with main: merge origin/main into {self.branch} and push (make sync-main; "
                f"gh pr update-branch {number} once nothing conflicts)")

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

    def refuse(self, number: int, why: str) -> Refused:
        if self.armed:
            self.disable_auto(number)
            why += "; auto-merge turned off"
        return Refused(why)

    def open_pr(self, number: int) -> dict[str, Any]:
        start = self.clock()
        while True:
            pr = self.view(number) or {}
            if pr.get("state") != "OPEN":
                raise Refused(f"PR #{number} is {pr.get('state') or 'in no known state'}, not open")
            if pr.get("baseRefName") != "main":
                raise Refused(f"PR #{number} targets {pr.get('baseRefName')!r}, not main")
            if not SHA.fullmatch(str(pr.get("headRefOid", ""))):
                raise Refused(f"PR #{number} has no full head SHA ({pr.get('headRefOid')!r})")
            if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
                self.branch = str(pr.get("headRefName", ""))
                raise Refused(self.conflict(number))
            if pr.get("mergeable") == "MERGEABLE":
                return pr
            if self.clock() - start > MERGEABLE_WAIT:
                raise Refused(f"GitHub has not said whether PR #{number} merges cleanly after {MERGEABLE_WAIT} s")
            self.sleep(self.poll)

    def check_main(self) -> None:
        ci = load_tool(self.root / "tools/hosts/deploy/ci_pass.py", "ci_pass")
        if ci is None:
            raise LandError(f"tools/hosts/deploy/ci_pass.py is missing in {self.root}")

        def gh(args: list[str], _timeout: int) -> str:
            try:
                return self.gh(args)
            except LandError as e:
                raise ci.Unreadable(str(e)) from e

        try:
            main = json.loads(self.gh(["api", f"repos/{ci.repo_slug(self.root)}/commits/main"])).get("sha", "")
        except ci.CiPassError as e:
            raise LandError(f"cannot name the GitHub repository: {e}") from e
        red, line = ci.main_red(str(main), self.root, gh)
        if red:
            raise Refused(f"main is red ({str(main)[:12]}): no merges. {MAIN_RED_RULE}")
        self.say(line)

    def disable_auto(self, number: int) -> None:
        try:
            self.gh(["pr", "merge", str(number), "--disable-auto"])
        except LandError as e:
            if not AUTO_OFF.search(str(e)):
                raise
        self.armed = False

    def reread(self, number: int, pr: dict[str, Any]) -> dict[str, Any]:
        self.sleep(self.poll)
        return self.view(number, waiting=True) or pr

    def catch_up(self, number: int, pr: dict[str, Any]) -> dict[str, Any]:
        reads = retries = 0
        while True:
            if pr.get("mergeStateStatus") == "UNKNOWN" and reads < STATE_READS:
                reads += 1
                pr = self.reread(number, pr)
                continue
            if pr.get("mergeStateStatus") != "BEHIND":
                return pr
            if self.updates >= UPDATE_ROUNDS:
                raise self.refuse(number, f"main moved again after {UPDATE_ROUNDS} updates of PR #{number}: not "
                                  f"merged; make land PR={number} again once main is quiet")
            if self.armed:
                self.disable_auto(number)
                self.say(f"auto-merge on #{number} turned off while it is brought up to date")
            old = str(pr.get("headRefOid"))
            try:
                self.gh(["pr", "update-branch", str(number)])
            except LandError as e:
                if RETRY.search(str(e)) and retries < GH_RETRIES:
                    retries += 1
                    self.say(f"{e}; reading PR #{number} again")
                    pr = self.reread(number, pr)
                    continue
                advice = f". {self.conflict(number)}" if CONFLICT_WORDS.search(str(e)) else ""
                raise self.refuse(number, f"{e}{advice}") from e
            self.updates += 1
            self.say(f"PR #{number} was behind main: update-branch {self.updates} of at most {UPDATE_ROUNDS}")
            pr, reads = self.updated(number, old), 0

    def updated(self, number: int, old: str) -> dict[str, Any]:
        start = said = self.clock()
        seen, since = old, start
        while True:
            pr = self.view(number, waiting=True)
            if pr is not None:
                head = str(pr.get("headRefOid"))
                status, conclusion = check_state(pr)
                seen, since = (seen, since) if head == seen else (head, self.clock())
                if pr.get("state") != "OPEN":
                    raise self.refuse(number, f"PR #{number} is {pr.get('state')}, not merged")
                if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
                    raise self.refuse(number, self.conflict(number))
                if head == old and self.clock() - start > MERGEABLE_WAIT:
                    raise self.refuse(number, f"PR #{number} has no new head {MERGEABLE_WAIT} s after update-branch")
                if head != old and not status and self.clock() - since > REGISTER_WAIT:
                    raise self.refuse(number, f"`{CHECK}` has not started on {head[:12]} after {REGISTER_WAIT} s: "
                                      "not merged; see the PR's checks on GitHub")
                if head != old and status == "COMPLETED" and conclusion == "SUCCESS":
                    self.say(f"`{CHECK}` passed on the updated head {head[:12]}")
                    return pr
                if head != old and status == "COMPLETED":
                    raise self.refuse(number, f"`{CHECK}` on {head[:12]} ended {conclusion.lower() or 'with no '
                                      'conclusion'}: not merged")
                if self.clock() - said >= HEARTBEAT:
                    said = self.clock()
                    self.say(f"{time.strftime('%H:%M')} #{number} waiting for `{CHECK}` on the updated head: "
                             f"{(status or 'not registered').lower()} on {head[:12]}")
            self.sleep(self.poll)

    def arm(self, number: int, head: str) -> str:
        for attempt in range(GH_RETRIES + 1):
            try:
                self.gh(["pr", "merge", str(number), "--auto", self.method, "--match-head-commit", head])
            except LandError as e:
                if not HEAD_MOVED.search(str(e)) or attempt == GH_RETRIES:
                    raise
                head = str((self.view(number, waiting=True) or {}).get("headRefOid") or head)
                self.say(f"{e}; arming the head GitHub has now, {head[:12]}")
                continue
            break
        self.armed = True
        self.say(f"auto-merge armed on #{number} at {head[:12]}; GitHub merges once `{CHECK}` passes")
        return head

    def nudge(self, number: int, head: str, ready: bool) -> str:
        self.clean_since = (self.clock() if self.clean_since is None else self.clean_since) if ready else None
        if self.clean_since is None or self.clock() - self.clean_since <= STUCK_GRACE:
            return head
        if self.rearms >= REARMS:
            raise self.refuse(number, f"GitHub has not merged PR #{number}, clean with `{CHECK}` passed on "
                              f"{head[:12]}, after {REARMS} re-arms: not merged; see the PR on GitHub")
        self.rearms += 1
        self.say(f"#{number} clean with `{CHECK}` passed on {head[:12]} but not merged for {STUCK_GRACE} s: "
                 f"auto-merge off and on again ({self.rearms} of at most {REARMS})")
        self.disable_auto(number)
        head = self.arm(number, head)
        self.clean_since = self.clock()
        return head

    def wait_merged(self, number: int, head: str) -> str:
        said, unarmed, since = self.clock(), 0, self.clock()
        while True:
            pr = self.view(number, waiting=True)
            if pr is not None:
                commit: Any = pr.get("mergeCommit")
                oid = str(commit.get("oid", "")) if isinstance(commit, dict) else ""
                if pr.get("state") == "MERGED" and SHA.fullmatch(oid):
                    return oid
                if pr.get("state") != "OPEN":
                    raise self.refuse(number, f"PR #{number} is {pr.get('state')}, not merged")
                status, conclusion = check_state(pr)
                now = str(pr.get("headRefOid"))
                if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
                    raise self.refuse(number, self.conflict(number))
                if status == "COMPLETED" and conclusion in FAILED:
                    raise self.refuse(number, f"`{CHECK}` on {now[:12]} ended {conclusion.lower()}: not merged")
                if pr.get("mergeStateStatus") == "BEHIND" or now != head:
                    if now != head and pr.get("mergeStateStatus") != "BEHIND":
                        self.say(f"head moved to {now[:12]}")
                    head = self.arm(number, str(self.catch_up(number, pr).get("headRefOid")))
                    unarmed, since = 0, self.clock()
                    self.sleep(self.poll)
                    continue
                if not status and self.clock() - since > REGISTER_WAIT:
                    raise self.refuse(number, f"`{CHECK}` has not started on {head[:12]} after {REGISTER_WAIT} s: "
                                      "not merged; see the PR's checks on GitHub")
                unarmed = 0 if pr.get("autoMergeRequest") or oid else unarmed + 1
                if unarmed > 1:         # one read may race a direct merge
                    self.armed = False
                    raise Refused(f"auto-merge on PR #{number} was turned off on GitHub: not merged")
                head = self.nudge(number, head, pr.get("mergeStateStatus") == "CLEAN" and conclusion == "SUCCESS")
                if self.clock() - said >= HEARTBEAT:
                    said = self.clock()
                    self.say(f"{time.strftime('%H:%M')} #{number} waiting for the merge: `{CHECK}` "
                             f"{(status or 'not registered').lower()} on {head[:12]}")
            self.sleep(self.poll)

    def watch_main(self, sha: str) -> int:
        start, seen = self.clock(), 0.0
        while True:
            try:
                runs = json.loads(self.gh(["run", "list", "--workflow", WORKFLOW, "--branch", "main", "--event",
                                           "push", "--commit", sha, "--json", "databaseId,status,conclusion,url,headSha"]))
            except LandError as e:
                self.say(f"{e}; reading again at the next poll")
                runs = []
            mine = [r for r in runs if r.get("headSha") == sha]
            run = max(mine, key=lambda r: int(r.get("databaseId", 0))) if mine else None
            if run is not None and run.get("status") == "completed":
                if run.get("conclusion") == "success":
                    self.say(f"main's push run {run['databaseId']} passed ({run.get('url')})")
                    return 0
                self.say(f"main's push run {run['databaseId']} ended {run.get('conclusion')} ({run.get('url')}). "
                         f"{MAIN_RED_RULE}")
                return MAIN_RED_EXIT
            seen = seen or (self.clock() if run is not None else 0.0)
            if self.clock() - (seen or start) > (RUN_WAIT if seen else REGISTER_WAIT):
                self.say(f"main's push run not watched to the end. Watch it by hand: gh run list --workflow "
                         f"{WORKFLOW} --branch main --event push --commit {sha}")
                return UNWATCHED_EXIT
            self.sleep(self.poll)

    def ships(self, files: list[str]) -> str:
        live = load_tool(self.root / "tools/hosts/live_paths.py", "live_paths")
        listed = list(live.shipped()) if live is not None else []
        hosts = sorted(f for f in files if any(f == p or f.startswith(p + "/") for p in listed))
        site = sorted(f for f in files if f.startswith(SITE))
        parts = ([f"layout hosts ({', '.join(hosts)})"] if hosts else []) + ([f"site ({', '.join(site)})"] if site else [])
        return "ships: " + ("; ".join(parts) + ". A deploy is due; land does not deploy." if parts else "nothing")

    def land(self, number: int, *, squash: bool = False, watch_main: bool = True) -> int:
        """Steps 1 to 4 and the ships line; the exit code. Raises only what it did not expect."""
        try:
            pr = self.open_pr(number)
            self.branch, self.method = str(pr.get("headRefName", "")), "--squash" if squash else "--merge"
            self.check_main()
            if pr.get("isDraft") is True:
                self.gh(["pr", "ready", str(number)])
                self.say(f"PR #{number} marked ready")
            head = self.arm(number, str(self.catch_up(number, pr)["headRefOid"]))
            self.merged_sha = self.wait_merged(number, head)
        except LandError as e:
            tail = f" Auto-merge is armed: check PR #{number} on GitHub." if self.armed else " Nothing was merged."
            self.say(f"STOP: {e}.{tail}")
            return UNWATCHED_EXIT if self.armed else REFUSED_EXIT
        self.say(f"Merged #{number}: {self.merged_sha}")
        code = self.watch_main(self.merged_sha) if watch_main else 0
        self.say(self.ships([str(f.get("path")) for f in pr.get("files") or [] if isinstance(f, dict)]))
        return code

    def finish(self, number: int, code: int) -> None:
        ends = {0: "main green", MAIN_RED_EXIT: "main red", UNWATCHED_EXIT: "main's run not watched to the end"}
        stop = next((line for line in reversed(self.out) if line.startswith("STOP")), "no output")
        reason = f"merged {self.merged_sha}, {ends.get(code, f'exit {code}')}" if self.merged_sha else stop
        try:
            events = load_tool(self.root / "tools/agent/events.py", "events") if self.events else None
            if events is not None and self.merged_sha:
                events.append("merge", reason, pr=number, commit=self.merged_sha, folder=self.events_folder)
            elif events is not None:
                events.append("land", reason, pr=number, exit=code, folder=self.events_folder)
        except (OSError, ValueError, ImportError) as e:
            self.say(f"status event not written: {e}")
        self.say(f"land of #{number} ended with exit {code}: {reason}")


def on_signal(signum: int, _frame: FrameType | None) -> None:
    raise LandError(f"stopped by signal {signal.Signals(signum).name}")


def run_job(lander: Lander, number: int, *, squash: bool = False, watch_main: bool = True,
            log_dir: Path = LOG_DIR) -> int:
    code = REFUSED_EXIT
    try:
        try:
            code = lander.land(number, squash=squash, watch_main=watch_main)
        except BaseException as e:  # every end gets its result line
            code = UNWATCHED_EXIT if lander.armed or lander.merged_sha else REFUSED_EXIT
            tail = f"Auto-merge is armed: check PR #{number} on GitHub." if code != REFUSED_EXIT else "Nothing was merged."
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
        command = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True,
                                 timeout=GH_TIMEOUT).stdout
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
    args = [str(a.pr), "--watch", "--poll", str(a.poll)] + ["--squash"] * a.squash + ["--no-watch-main"] * a.no_watch_main
    with log.open("a", encoding="utf-8") as out:
        out.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} make land PR={a.pr}\n")
        out.flush()
        job = spawn([sys.executable, str(Path(__file__).resolve()), *args], cwd=ROOT, stdin=subprocess.DEVNULL,
                    stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
    (log_dir / f"{a.pr}.pid").write_text(str(job.pid), encoding="utf-8")
    print(f"landing #{a.pr} in the background (PID {job.pid}); log: {log}. Exit 0 means started, not merged: "
          f"make land-wait PR={a.pr} waits for the result.")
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
    ap = argparse.ArgumentParser(prog="land.py", description="Merge one PR through GitHub's auto-merge and watch "
                                 "main's push run. A background job unless --watch. Never deploys.")
    ap.add_argument("pr", type=int, help="the PR number")
    ap.add_argument("--squash", action="store_true", help="squash-merge (the coordinator's choice only)")
    ap.add_argument("--poll", type=float, default=POLL, help=f"seconds between polls (default {POLL})")
    ap.add_argument("--no-watch-main", action="store_true", help="tests only: skip watching main's push run")
    ap.add_argument("--watch", action="store_true", help="run in the foreground to the end")
    ap.add_argument("--wait", action="store_true", help="wait for the background job's exit code (make land-wait)")
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    if a.wait:
        return wait(a.pr)
    if not a.watch:
        return detach(a)
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, on_signal)
    housekeeping = load_tool(ROOT / "tools/agent/housekeeping.py", "housekeeping")
    lander = Lander(poll=a.poll, events=True, housekeeping=getattr(housekeeping, "after_land", None))
    return run_job(lander, a.pr, squash=a.squash, watch_main=not a.no_watch_main)


if __name__ == "__main__":
    sys.exit(main())
