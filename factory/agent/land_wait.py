from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

import land_queue

CHECK, WORKFLOW = "check", "check.yml"
HEARTBEAT = 180  # seconds between "still waiting" lines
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
REFUSED_EXIT, MAIN_RED_EXIT, UNWATCHED_EXIT = 1, 4, 5
SHA = re.compile(r"[0-9a-f]{40}")
MAIN_RED_RULE = (
    "Main red: give no go and deploy nothing until main is green again. The PR that broke it fixes forward "
    "(one per red run), or one PR reverts it (.claude/skills/coordinate/merging.md, After a merge)."
)


HOLD = "hold"  # why: the owner's hold as a label, so make land stops on it (D1214-05bf)


def held(number: int, pr: dict[str, Any]) -> str:
    names = {str(label.get("name", "")) for label in pr.get("labels") or [] if isinstance(label, dict)}
    return f"PR #{number} is held: remove the label only on a recorded owner decision" if HOLD in names else ""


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


def check_state(pr: dict[str, Any]) -> tuple[str, str]:
    runs = [r for r in pr.get("statusCheckRollup") or [] if isinstance(r, dict) and r.get("name") == CHECK]
    if not runs:
        return "", ""
    newest = max(runs, key=lambda r: str(r.get("completedAt") or r.get("startedAt") or ""))
    return str(newest.get("status") or "").upper(), str(newest.get("conclusion") or "").upper()


class Waits:
    # why: Lander (land.py) holds these fields and the methods given here without a body
    gh: Callable[[list[str]], str]
    sleep: Callable[[float], None]
    clock: Callable[[], float]
    poll: float
    queue: land_queue.Queue | None
    pid: int
    armed: bool
    method: str
    merges: int
    moves: int
    fails: int
    clean_since: float | None
    red_run: dict[str, Any]

    def say(self, line: str) -> None: ...

    def view(self, number: int, *, waiting: bool = False) -> dict[str, Any] | None: ...

    def refuse(self, number: int, why: str) -> LandError:
        raise NotImplementedError

    def act(self, number: int, args: list[str]) -> LandError | None: ...

    def conflict(self, number: int, pr: dict[str, Any]) -> str:
        raise NotImplementedError

    def check_reviewed(self, number: int, pr: dict[str, Any], *, waiting: bool = False) -> bool:
        raise NotImplementedError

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
        if hold := held(number, pr):  # why: a hold set after arming turns auto-merge off too
            raise self.refuse(number, hold)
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
                self.red_run = run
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
