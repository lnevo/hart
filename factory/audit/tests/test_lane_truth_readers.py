"""Lane HK-L5 of wiki/projects/housekeeping-rest.md: the readers share lane_truth's event rules; unowned by the day."""

from __future__ import annotations

import sys
import unittest
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status", "factory/audit/tests")
import lane_truth  # noqa: E402
import lanes  # noqa: E402
import reconcile  # noqa: E402
import waves  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402
from test_status_job_lanes import from_events  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 9, 15, 0, tzinfo=TZ)


def at(hhmm: str, day: int = 9) -> str:
    return f"2026-12-{day:02d}T{hhmm}:00-05:00"


class Ends(unittest.TestCase):
    def test_a_lane_or_worktree_event_with_an_ended_status_ends_the_lane(self) -> None:
        for kind in ("lane", "worktree"):
            for status in lane_truth.ENDED:
                with self.subTest(kind=kind, status=status):
                    self.assertTrue(lane_truth.ends({"kind": kind, "status": status}))

    def test_a_running_queued_or_blocked_status_does_not(self) -> None:
        for status in ("running", "queued", "blocked", "review", ""):
            self.assertFalse(lane_truth.ends({"kind": "lane", "status": status}), status)

    def test_a_merge_ends_its_lane_unless_it_names_another_open_pr(self) -> None:
        self.assertTrue(lane_truth.ends({"kind": "merge", "pr": 4}))
        self.assertFalse(lane_truth.ends({"kind": "merge", "pr": 4, "lane_open": "#5"}))

    def test_a_note_naming_the_lanes_own_merged_pr_ends_it_anywhere_in_the_text(self) -> None:
        own = [lane_truth.Pr(12, "MERGED", "b")]
        self.assertTrue(lane_truth.ends({"kind": "note", "text": "MERGED #12"}, own))
        self.assertTrue(lane_truth.ends({"kind": "note", "text": "landed: merged #12 after review"}, own))
        self.assertFalse(lane_truth.ends({"kind": "note", "text": "merges next"}, own))

    def test_a_note_naming_another_pr_does_not_end_it(self) -> None:
        own = [lane_truth.Pr(12, "MERGED", "b")]
        self.assertFalse(lane_truth.ends({"kind": "note", "text": "merged #13"}, own))

    def test_part_1_merged_does_not_end_a_lane_whose_pr_is_still_open(self) -> None:
        note = {"kind": "note", "text": "part 1 merged #1910"}
        self.assertFalse(lane_truth.ends(note, [lane_truth.Pr(1910, "OPEN", "b")]), "#1910 itself still open")
        two = [lane_truth.Pr(1910, "MERGED", "b"), lane_truth.Pr(1911, "OPEN", "b")]
        self.assertFalse(lane_truth.ends(note, two), "part 2's PR is still open")
        self.assertFalse(lane_truth.ends(note, [lane_truth.Pr(1910, "CLOSED", "b")]), "closed unmerged")

    def test_gh_own_finds_the_lanes_prs_by_branch_logged_number_or_lane_line(self) -> None:
        rows = [
            {"number": 1, "state": "MERGED", "headRefName": "a"},
            {"number": 2, "state": "OPEN", "headRefName": "x"},
            {"number": 3, "state": "MERGED", "headRefName": "y", "lane": ("p", "P-L1")},
            {"number": 4, "state": "MERGED", "headRefName": "z"},
        ]
        own = lane_truth.gh_own(rows, ("p", "p-l1"), {"a": ("p", "P-L1")}, {2}, lambda pr: pr.get("lane"))
        self.assertEqual([pr.number for pr in own], [1, 2, 3])

    def test_nothing_ends_on_a_note_when_github_was_not_read(self) -> None:
        self.assertFalse(lane_truth.ends({"kind": "note", "text": "merged #12"}))
        self.assertFalse(lane_truth.ends({"kind": "note", "text": "merged #12"}, None))

    def test_other_kinds_never_end_a_lane(self) -> None:
        own = [lane_truth.Pr(3, "MERGED", "b")]
        for kind in ("project", "ask", "deploy", "notice", "sample"):
            self.assertFalse(lane_truth.ends({"kind": kind, "status": "done", "text": "merged #3"}, own), kind)

    def test_the_reconciler_and_lanes_share_the_ended_statuses(self) -> None:
        self.assertIs(lanes.ENDED, lane_truth.ENDED)
        self.assertFalse(hasattr(reconcile, "ends"), "reconcile.py reads lane_truth.ends, no copy of its own")


class ClearsEta(unittest.TestCase):
    def test_the_reconcilers_eta_cleared_note_clears_it(self) -> None:
        self.assertTrue(lane_truth.clears_eta({"kind": "note", "eta_cleared": "14:00", "source": "reconcile"}))

    def test_a_note_with_a_new_eta_or_no_mark_does_not(self) -> None:
        self.assertFalse(lane_truth.clears_eta({"kind": "note", "eta_cleared": "14:00", "eta": "15:00"}))
        self.assertFalse(lane_truth.clears_eta({"kind": "note", "eta": "15:00"}))
        self.assertFalse(lane_truth.clears_eta({"kind": "lane", "eta_cleared": "14:00"}))

    def test_a_cleared_eta_is_dropped_from_the_late_list(self) -> None:
        evs = [
            {"at": at("12:00"), "kind": "note", "project": "p", "lane": "P-L1", "eta": "13:00"},
            {"at": at("14:00"), "kind": "note", "project": "p", "lane": "P-L1", "eta_cleared": "13:00"},
        ]
        self.assertEqual(lanes.open_etas(evs, NOW), {})
        self.assertIn("p", lanes.open_etas(evs[:1], NOW), "without the clear the ETA is late")

    def test_a_new_eta_after_a_clear_is_the_lanes_eta_again(self) -> None:
        evs = [
            {"at": at("12:00"), "kind": "worktree", "project": "p", "lane": "P-L1", "branch": "agent/claude/p-l1"},
            {"at": at("12:01"), "kind": "note", "project": "p", "lane": "P-L1", "eta": "13:00"},
            {"at": at("14:00"), "kind": "note", "project": "p", "lane": "P-L1", "eta_cleared": "13:00"},
            {"at": at("14:30"), "kind": "note", "project": "p", "lane": "P-L1", "eta": "16:00"},
        ]
        found = {ln.id: ln.eta for ln in lanes.lane_states([], evs, NOW)["p"]}
        self.assertEqual(found, {"P-L1": "16:00"})


class MergedNoteReaders(unittest.TestCase):
    NOTE = {
        "at": at("14:00"),
        "kind": "note",
        "project": "p",
        "lane": "P-L1",
        "text": "docs merged #19; rescore running",
    }

    START = {"at": at("12:00"), "kind": "worktree", "project": "p", "lane": "P-L1", "branch": "agent/claude/p-l1"}

    @staticmethod
    def pr(number: int, state: str = "MERGED", branch: str = "agent/claude/p-l1") -> dict[str, Any]:
        return {"number": number, "state": state, "body": "", "headRefName": branch, "mergedAt": at("13:00")}

    def test_lane_states_ends_a_lane_on_a_note_naming_its_own_merged_pr(self) -> None:
        self.assertIn("p", lanes.lane_states([self.pr(19)], [self.START], NOW))
        self.assertNotIn("p", lanes.lane_states([self.pr(19)], [self.START, self.NOTE], NOW))
        logged = {**self.START, "kind": "lane", "status": "running", "pr": 19, "branch": ""}
        other_branch = [self.pr(19, branch="agent/claude/elsewhere")]
        self.assertNotIn("p", lanes.lane_states(other_branch, [self.START, logged, self.NOTE], NOW), "recorded pr")

    def test_lane_states_keeps_a_lane_on_a_note_naming_another_pr(self) -> None:
        other = [self.pr(19, branch="agent/claude/elsewhere")]
        self.assertIn("p", lanes.lane_states(other, [self.START, self.NOTE], NOW))

    def test_lane_states_keeps_a_lane_when_github_lists_no_pr_of_it(self) -> None:
        self.assertIn("p", lanes.lane_states([], [self.START, self.NOTE], NOW))

    def test_reconcile_keeps_a_row_on_a_note_naming_another_merged_pr(self) -> None:
        evs = [self.START, {**self.NOTE, "text": "part 1 merged #19"}]
        prs = [lane_truth.Pr(19, "MERGED", "agent/claude/other"), lane_truth.Pr(20, "OPEN", "agent/claude/p-l1")]
        self.assertTrue(reconcile.replay(evs, NOW, prs).drafts[("p", "p-l1")].open)
        self.assertTrue(reconcile.replay(evs, NOW, prs[:1]).drafts[("p", "p-l1")].open, "#19 is another lane's")
        own_open = [lane_truth.Pr(19, "OPEN", "agent/claude/p-l1")]
        self.assertTrue(reconcile.replay(evs, NOW, own_open).drafts[("p", "p-l1")].open, "its own PR still open")

    def test_reconcile_ends_a_row_on_a_note_naming_its_own_merged_pr(self) -> None:
        evs = [self.START, self.NOTE]
        self.assertFalse(
            reconcile.replay(evs, NOW, [lane_truth.Pr(19, "MERGED", "agent/claude/p-l1")]).drafts[("p", "p-l1")].open
        )
        self.assertTrue(
            reconcile.replay(evs, NOW).drafts[("p", "p-l1")].open, "GitHub not read: the note closes nothing"
        )

    def test_lane_states_keeps_a_lane_whose_pr_is_still_open(self) -> None:
        pr = {"number": 7, "state": "OPEN", "body": "Lane P-L1 of p\n\npart 2", "headRefName": "agent/claude/p-l1"}
        found = lanes.lane_states([pr], [{**self.NOTE, "text": "part 1 merged #6"}], NOW)
        self.assertEqual([(ln.id, ln.prs) for ln in found["p"]], [("P-L1", [7])])

    def test_work_marks_the_lane_merged_on_the_same_note(self) -> None:
        own = [lane_truth.Pr(19, "MERGED", "agent/claude/p-l1")]
        ln = work.Lane("P-L1", status="running")
        work.apply_lane_note(ln, dict(self.NOTE), own)
        self.assertEqual(ln.status, "merged")
        for text, prs in (("merges next", own), ("merged #18", own), (self.NOTE["text"], None)):
            other = work.Lane("P-L1", status="running")
            work.apply_lane_note(other, {**self.NOTE, "text": text}, prs)
            self.assertEqual(other.status, "running", text)

    def test_work_ends_the_lane_on_a_note_naming_a_pr_only_an_event_logged(self) -> None:
        logged = {**self.START, "kind": "lane", "status": "running", "pr": 19, "branch": ""}
        prs = [self.pr(19, branch="agent/claude/elsewhere")]
        for evs, status in (([self.START, logged, self.NOTE], "merged"), ([self.START, self.NOTE], "running")):
            lane = {ln.id: ln.status for ln in from_events(evs, {}, prs)["p"].lanes}
            self.assertEqual(lane.get("P-L1"), status, f"{len(evs)} events")


class ClearedEtaNoGap(unittest.TestCase):
    CLEAR = {
        "at": at("14:00"),
        "kind": "note",
        "project": "p",
        "lane": "P-L1",
        "eta_cleared": "13:00",
        "source": "reconcile",
    }

    def gaps(self, ln: work.Lane, status: str) -> list[str]:
        p, row = {"id": "p", "status": "running"}, {**asdict(ln), "status": status}
        return [c.name for c in work_check.CHECKS if c.scope == "lane" and c.gap(p, row)]

    def test_a_cleared_eta_is_not_a_data_gap(self) -> None:
        ln = work.Lane("P-L1", status="running", what="x")
        work.apply_lane_note(ln, {"at": at("12:00"), "kind": "note", "eta": "13:00"})
        work.apply_lane_note(ln, dict(self.CLEAR))
        self.assertEqual((ln.eta, ln.eta_at, ln.eta_cleared), ("", "", True))
        for status in ("running", "review", "ci"):
            with self.subTest(status=status):
                self.assertEqual([g for g in self.gaps(ln, status) if "eta" in g], [])

    def test_a_lane_that_never_had_an_eta_is_still_a_gap(self) -> None:
        ln = work.Lane("P-L1", status="running", what="x")
        self.assertIn("eta", self.gaps(ln, "running"))
        self.assertIn("step_eta", self.gaps(ln, "review"))

    def test_a_new_eta_after_the_clear_resets_the_mark(self) -> None:
        ln = work.Lane("P-L1", status="running", what="x")
        work.apply_lane_note(ln, dict(self.CLEAR))
        work.apply_lane_note(ln, {"at": at("14:30"), "kind": "note", "eta": "16:00"})
        self.assertFalse(ln.eta_cleared)
        self.assertTrue(ln.eta_at)

    def test_a_rank_only_note_leaves_a_blocked_lane_blocked(self) -> None:
        ln = work.Lane("P-L1", status="blocked", blocker="waits on P-L0", what="x")
        work.apply_lane_note(ln, {"at": at("12:00"), "kind": "note", "prio": 1})
        self.assertEqual((ln.status, ln.blocker, ln.prio), ("blocked", "waits on P-L0", 1))


class Known(unittest.TestCase):
    def test_make_wt_still_refuses_a_project_with_no_page(self) -> None:
        with self.assertRaises(lanes.LaneError):
            lanes.require_project("no-such-page-here", unowned=True)


def t(hhmm: str, day: int = 9) -> datetime:
    return datetime.fromisoformat(at(hhmm, day))


class Group(unittest.TestCase):
    # why: F31 of wiki/projects/process-followups.md replaced the Unowned day view (unowned.settle) with waves
    def test_overlapping_spans_are_one_wave_and_a_start_after_the_end_opens_the_next(self) -> None:
        spans = [(t("08:00"), t("09:00"), "a"), (t("08:30"), t("10:00"), "b"), (t("10:00"), None, "c")]
        got = waves.group([*spans, (t("11:00"), t("11:30"), "d")], NOW)
        self.assertEqual([(w.items, w.n, w.end) for w in got], [(["a", "b"], 1, t("10:00")), (["c", "d"], 2, None)])

    def test_numbers_restart_on_each_local_day(self) -> None:
        got = waves.group([(t("23:00", 8), t("23:30", 8), "a"), (t("08:00"), t("08:10"), "b")], NOW)
        self.assertEqual([(w.day.isoformat(), w.n) for w in got], [("2026-12-08", 1), ("2026-12-09", 1)])
        self.assertEqual([waves.title("Unowned", w) for w in got], ["Unowned · 8 Dec #1", "Unowned · 9 Dec #1"])

    def test_no_spans_is_no_wave(self) -> None:
        self.assertEqual(waves.group([], NOW), [])


if __name__ == "__main__":
    unittest.main()
