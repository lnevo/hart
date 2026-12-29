"""Whether the worktree sweep (ship_tidy.py) keeps a worktree: a pure function of the facts that were read about it."""

from __future__ import annotations

from datetime import datetime, UTC
from typing import NamedTuple

import ship_locks
from ship_base import ShipError

HELD_LOCK = "held by the sweep:"  # why: with no pid in it, the other lock readers take it as a lock that binds
ASK_AGAIN, READ_FILES, READ_QUIET = "ask GitHub again", "its files were not looked at", "its age was not looked at"
GRACE = 30 * 60  # why: the session that merged may still read the worktree
UNREAD = ShipError("a check of it did not run")  # why: a fact nobody read keeps the worktree


class Was(NamedTuple):
    """What the first decision saw, for the last look before a removal."""

    head: str
    branch: str
    lock: str | None


class Facts(NamedTuple):
    """One reading of a worktree; a fact that could not be read is the ShipError that says why."""

    here: bool | ShipError = UNREAD
    link: bool | ShipError = UNREAD
    place: str | ShipError = UNREAD
    branch: str | ShipError = UNREAD
    inner: tuple[str, ...] | ShipError = UNREAD
    open: str | ShipError = UNREAD
    stopped: str | ShipError = UNREAD
    changes: tuple[str, ...] | ShipError = UNREAD
    files: str | None | ShipError = UNREAD
    head: tuple[str, ...] | ShipError = UNREAD
    last: datetime | None | ShipError = UNREAD
    lock: str | None | ShipError = UNREAD
    session: tuple[int, bool] | None | ShipError = UNREAD
    process: str | None | ShipError = None
    quiet: str | None | ShipError = UNREAD
    now: datetime = datetime.min.replace(tzinfo=UTC)


class Verdict(NamedTuple):
    why: str
    rule: str = ""


def known[T](fact: T | ShipError) -> T:
    if isinstance(fact, ShipError):
        raise fact
    return fact


def first_change(lines: tuple[str, ...], late: bool = False) -> str:
    """The first change git status shows (a draft counts only once `late`), or an empty string."""
    return next((f"changes: {line}" for line in lines if late or not ship_locks.LEFTOVER.fullmatch(line)), "")


def age_of(stamp: str, now: float) -> float | None:
    try:
        return now - datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(UTC).timestamp()
    except ValueError:
        return None


def waiting(stamp: str, now: float) -> str:
    if (age := age_of(stamp, now)) is None:
        return ""
    return f"merged {int(age // 60)} minutes ago, the {GRACE // 60}-minute grace has not passed" if age < GRACE else ""


def moved_on(head: tuple[str, ...], lock: str | None, was: Was) -> str:
    if head == ("?",):
        return "cannot tell if its HEAD moved after the check"
    if head != (was.head, f"refs/heads/{was.branch}"):
        return "its HEAD moved after the check"
    return "" if lock == was.lock else "its lock changed after the check"


def decide(facts: Facts, hold: bool = False, any_lock: bool = False, was: Was | None = None) -> Verdict:
    """Why the worktree stays, or an empty string and the rule that released its lock. ASK_AGAIN: nothing keeps it so
    far, but no process check ran. READ_FILES, READ_QUIET: the same, but that fact is None, not looked at. With `hold`
    it is to be moved, and a move takes its changes and files along. With `was` its drafts are gone already, so any
    change keeps it. ShipError when a fact it needs could not be read."""
    if known(facts.here):
        return Verdict("it is the current folder")
    if known(facts.link):
        return Verdict("its path is a symbolic link")
    if why := known(facts.place):
        return Verdict(why)
    if not known(facts.branch):
        return Verdict("detached HEAD; remove it by hand")
    if inner := known(facts.inner):
        return Verdict(f"another worktree is inside it ({inner[0]})")
    if numbers := known(facts.open):
        return Verdict(f"open PR {numbers}")
    if why := known(facts.stopped):
        return Verdict(why)
    last: datetime | None = known(facts.last)
    lock: str | None = known(facts.lock)
    rule = ""
    if not hold:
        if isinstance(facts.changes, ShipError) and facts.changes is not UNREAD:
            return Verdict(str(facts.changes))
        if why := first_change(known(facts.changes), was is not None) or known(facts.files):
            return Verdict(why)
        if facts.files is None:
            return Verdict(READ_FILES)
    if was is not None and (why := moved_on(known(facts.head), lock, was)):
        return Verdict(why)
    if hold and (lock or "").startswith(HELD_LOCK):  # why: a stopped sweep's; hold() lets one sweep in at a time
        lock = None
    if lock is not None:
        if any_lock:
            return Verdict(f"locked ({lock[:80]})")
        why, rule = ship_locks.lock_check(lock, known(facts.session), last, facts.now)
        if why:
            return Verdict(why)
    if why := known(facts.process) or (known(facts.quiet) if hold else ""):
        return Verdict(why)
    if hold and facts.quiet is None:
        return Verdict(READ_QUIET)
    return Verdict("" if facts.process is not None else ASK_AGAIN, rule)
