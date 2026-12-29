# why: every rule that keeps a worktree (factory/ship_decide.py), as a table; test_ship_*.py try them on real git

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, UTC
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory")
import ship_decide as D  # noqa: E402
import ship_locks  # noqa: E402
from ship_base import ShipError  # noqa: E402
from ship_report import QUIET  # noqa: E402

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
HEAD, BRANCH = "a" * 40, "agent/claude/topic"
LANE, DEAD, LIVE = f"hart: lane branch {BRANCH}", "claude agent x (pid 9)", "claude agent x (pid 8)"
WAS = D.Was(HEAD, BRANCH, None)
CLEAN = D.Facts(
    here=False,
    link=False,
    place="",
    branch=BRANCH,
    inner=(),
    open="",
    stopped="",
    changes=(),
    files="",
    head=(HEAD, f"refs/heads/{BRANCH}"),
    last=NOW - timedelta(days=2),
    lock=None,
    session=None,
    process="",
    quiet="",
    now=NOW,
)
KEEPS: tuple[tuple[dict[str, Any], str], ...] = (  # why: in the order in which one reason hides the next
    ({"here": True}, "it is the current folder"),
    ({"link": True}, "its path is a symbolic link"),
    ({"place": "/w has a symbolic link in it"}, "/w has a symbolic link in it"),
    ({"branch": ""}, "detached HEAD; remove it by hand"),
    ({"inner": ("/w/topic/in", "/w/topic/on")}, "another worktree is inside it (/w/topic/in)"),
    ({"open": "#4, #5"}, "open PR #4, #5"),
    ({"stopped": "a git operation is under way"}, "a git operation is under way"),
    ({"changes": ("?? pr-body.md", " M a.txt")}, "changes:  M a.txt"),
    ({"files": "external/x has a stash"}, "external/x has a stash"),
    ({"lock": LIVE, "session": (8, True)}, f"locked ({LIVE})"),
    ({"process": "process 7 uses it"}, "process 7 uses it"),
)
MOVE_TAKES = ("changes", "files")


def why(facts: D.Facts = CLEAN, **how: Any) -> str:
    return D.decide(facts, **how).why


class Table(unittest.TestCase):
    def test_a_tree_with_nothing_in_the_way_goes(self) -> None:
        for how in ({}, {"hold": True}, {"any_lock": True}, {"was": WAS}):
            with self.subTest(how):
                self.assertEqual(D.decide(CLEAN, **how), D.Verdict(""))

    def test_each_rule_keeps_the_tree_and_hides_the_rules_after_it(self) -> None:
        hows: tuple[dict[str, Any], ...] = ({}, {"any_lock": True}, {"was": WAS}, {"hold": True})
        for how in hows:
            for n, (fact, words) in enumerate(KEEPS):
                if how.get("hold") and set(fact) <= set(MOVE_TAKES):
                    continue
                want = "changes: ?? pr-body.md" if "was" in how and "changes" in fact else words
                want = "its lock changed after the check" if "was" in how and "lock" in fact else want
                later = {key: value for more, _ in reversed(KEEPS[n:]) for key, value in more.items()}
                with self.subTest(words, how=how):
                    self.assertEqual(why(CLEAN._replace(**fact), **how), want)
                    self.assertEqual(why(CLEAN._replace(**later), **how), want)

    def test_a_fact_that_was_not_read_or_could_not_be_read_never_lets_the_tree_go(self) -> None:
        for how, spare in (({}, {"head", "quiet"}), ({"was": WAS}, {"quiet"}), ({"hold": True}, {"head", *MOVE_TAKES})):
            for name in set(D.Facts._fields) - spare - {"now", "process"}:
                facts = CLEAN._replace(lock=DEAD, session=(9, False)) if name == "session" else CLEAN
                if name == "session" and "was" in how:
                    how = {"was": WAS._replace(lock=DEAD)}
                with self.subTest(name, how=how):
                    with self.assertRaisesRegex(ShipError, "did not run"):
                        why(facts._replace(**{name: D.UNREAD}), **how)
                    failed = facts._replace(**{name: ShipError("git said no")})
                    try:
                        said = why(failed, **how)
                    except ShipError as exc:
                        said = str(exc)
                    self.assertEqual(said, "git said no")
        self.assertRaises(ShipError, D.decide, D.Facts())

    def test_a_tree_no_process_check_was_run_on_is_not_let_go(self) -> None:
        for how in ({}, {"hold": True}, {"was": WAS}, {"any_lock": True}):
            self.assertEqual(why(CLEAN._replace(process=None), **how), D.ASK_AGAIN)
        self.assertEqual(why(CLEAN._replace(process=None, changes=("?? x",))), "changes: ?? x")

    def test_a_slow_walk_is_asked_for_only_when_nothing_before_it_keeps_the_tree(self) -> None:
        later = {"files": None, "quiet": None, "process": None}
        self.assertEqual(why(CLEAN._replace(**later)), D.READ_FILES)
        self.assertEqual(why(CLEAN._replace(**later), hold=True), D.READ_QUIET)
        for fact, words in KEEPS[:8]:
            self.assertEqual(why(CLEAN._replace(**{**later, **fact})), words)
        self.assertEqual(why(CLEAN._replace(**later, lock="live"), hold=True), "locked (live)")

    def test_an_earlier_reason_is_given_before_a_later_check_that_failed(self) -> None:
        shut = ShipError("shut")
        self.assertEqual(why(CLEAN._replace(open="#4", stopped=shut, changes=shut, lock=shut)), "open PR #4")

    def test_a_draft_counts_only_in_the_last_look(self) -> None:
        for draft in ("?? pr-body.md", "?? pr-body-x.md"):
            facts = CLEAN._replace(changes=(draft,))
            self.assertEqual((why(facts), why(facts, was=WAS)), ("", f"changes: {draft}"))
        for other in ("?? x/pr-body.md", " M pr-body.md", "?? pr-body.txt", '?? "pr-body \\303.md"'):
            self.assertEqual(why(CLEAN._replace(changes=(other,))), f"changes: {other}")

    def test_a_tree_to_be_moved_takes_its_changes_and_files_along_but_must_be_quiet(self) -> None:
        facts = CLEAN._replace(changes=("?? x",), files="external/x has a stash")
        self.assertEqual(why(facts, hold=True), "")
        self.assertEqual(why(facts._replace(quiet=QUIET), hold=True), QUIET)
        self.assertEqual(why(facts._replace(quiet=QUIET, process=None), hold=True), QUIET)
        self.assertEqual(why(facts._replace(quiet=QUIET, process="process 7 uses it"), hold=True), "process 7 uses it")

    def test_the_lock_of_a_stopped_sweep_is_taken_over_only_for_a_move(self) -> None:
        facts = CLEAN._replace(lock=f"{D.HELD_LOCK} was /w/topic")
        self.assertEqual(why(facts, hold=True), "")
        self.assertEqual(why(facts), f"locked ({D.HELD_LOCK} was /w/topic)")

    def test_the_last_look_keeps_a_tree_whose_head_branch_or_lock_is_another(self) -> None:
        moved, unsure = "its HEAD moved after the check", "cannot tell if its HEAD moved after the check"
        for head, words in (
            (("b" * 40, f"refs/heads/{BRANCH}"), moved),
            ((HEAD, "refs/heads/other"), moved),
            ((HEAD, "HEAD"), moved),
            ((), moved),
            (("?",), unsure),
        ):
            self.assertEqual(why(CLEAN._replace(head=head), was=WAS), words)
        for old, new in ((None, LANE), (LANE, None), (LANE, f"{LANE}x"), (None, "")):
            with self.subTest(old=old, new=new):
                self.assertEqual(
                    why(CLEAN._replace(lock=new), was=WAS._replace(lock=old)), "its lock changed after the check"
                )
        self.assertEqual(why(CLEAN._replace(lock=LANE), was=WAS._replace(lock=LANE)), "")


class Locks(unittest.TestCase):
    def lock(self, text: str, session: tuple[int, bool] | None, hours: float | None = 48, **how: Any) -> D.Verdict:
        last = None if hours is None else NOW - timedelta(hours=hours)
        return D.decide(CLEAN._replace(lock=text, session=session, last=last), **how)

    def test_which_locks_hold_and_which_a_sweep_releases(self) -> None:
        gone, young = "its session pid 9 is gone", "; its session is gone but the worktree changed in the last hour"
        for text, session, hours, want, rule in (
            (LANE, None, 0, "", ""),
            (f"{LANE}; was: {LIVE}", (8, True), 48, "locked", ""),
            (f"{LANE}; was: the owner reads it", None, 48, "locked", ""),
            (f"{LANE}; was: {DEAD}", (9, False), 0.9, f"locked{young}", ""),
            (f"{LANE}; was: {DEAD}", (9, False), 1.1, "", gone),
            (LIVE, (8, True), 48, "locked", ""),
            (DEAD, (9, False), 0.9, f"locked{young}", ""),
            (DEAD, (9, False), None, f"locked{young}", ""),
            (DEAD, (9, False), 1.1, "", gone),
            ("live", None, 48, "locked", ""),
            ("", None, 48, "locked", ""),
        ):
            with self.subTest(text, hours=hours):
                want = want.replace("locked", f"locked ({text[:80]})")
                self.assertEqual(self.lock(text, session, hours), D.Verdict(want, rule))
                self.assertEqual(self.lock(text, session, hours, any_lock=True).why, f"locked ({text[:80]})")

    def test_a_process_id_that_another_process_has_now_is_a_gone_session(self) -> None:
        pid, stamp, begun = os.getpid(), "%a %b %d %H:%M:%S %Y", datetime(2026, 11, 24, 23, 8, 5)
        said = subprocess.CompletedProcess([], 0, f"{begun:{stamp}}\n", "")
        with mock.patch.object(subprocess, "run", return_value=said):
            for then, alive in (  # why: a lock has local time or UTC
                (begun, True),
                (begun.astimezone(UTC), True),
                (begun - timedelta(hours=30), False),
            ):
                self.assertEqual(ship_locks.session(f"claude agent x (pid {pid} start {then:{stamp}})"), (pid, alive))

    def test_an_idle_hour_is_enough_for_a_tree_one_job_made_and_six_for_another(self) -> None:
        for name, limit in (("agent-1", 1), ("wf_1", 1), ("review-1", 1), ("other", 6), ("my-agent-1", 6)):
            for hours in (limit - 0.1, limit + 0.1):
                last = datetime.now(UTC) - timedelta(hours=hours)
                with self.subTest(name, hours=hours), mock.patch.object(ship_locks, "touched", return_value=last):
                    want = last.isoformat() if hours > limit else ""
                    self.assertEqual(ship_locks.idle_stamp(Path("/w", name), Path("/g")), want)

    def test_the_part_of_a_lane_lock_that_names_its_owner(self) -> None:
        for text, part in (
            (LANE, ""),
            (f"{LANE}; was: {DEAD}", DEAD),
            (DEAD, DEAD),
            (f"x; was: {DEAD}", f"x; was: {DEAD}"),
        ):
            self.assertEqual(ship_locks.owner_part(text), part)


class Grace(unittest.TestCase):
    def test_a_merge_waits_half_an_hour(self) -> None:
        for minutes, words in ((0, "merged 0 minutes ago"), (29.9, "merged 29 minutes ago"), (30, ""), (600, "")):
            merged = NOW - timedelta(minutes=minutes)
            for stamp in (merged.isoformat(), f"{merged:%Y-%m-%dT%H:%M:%SZ}"):
                with self.subTest(stamp):
                    self.assertRegex(D.waiting(stamp, NOW.timestamp()), f"^{words}" if words else "^$")
        self.assertEqual(D.waiting("unknown", NOW.timestamp()), "")
        self.assertIsNone(D.age_of("unknown", NOW.timestamp()))


if __name__ == "__main__":
    unittest.main()
