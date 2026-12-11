"""Lane HK-L5 of wiki/projects/housekeeping-rest.md: the readers share lane_truth's event rules; unowned by the day."""

from __future__ import annotations

import sys
import unittest
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import lane_truth  # noqa: E402
import lanes  # noqa: E402
import reconcile  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402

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
            found = work.build_projects(evs, prs, {}, now=NOW)
            lane = {ln.id: ln.status for p in found if p.id == "p" for ln in p.lanes}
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


class Known(unittest.TestCase):
    def test_make_wt_still_refuses_a_project_with_no_page(self) -> None:
        with self.assertRaises(lanes.LaneError):
            lanes.require_project("no-such-page-here", unowned=True)


@dataclass
class Ln:
    id: str
    status: str = "merged"
    updated: str = ""
    started: str = ""
    branch: str = ""
    prs: list[int] = field(default_factory=list)
    carried: bool = False


@dataclass
class Proj:
    id: str = unowned.ID
    status: str = "running"
    ended: str = ""
    title: str = ""
    page: str = ""
    goal: str = ""
    coordinator: str = "x"
    claims: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    waits: str = ""
    lanes: list[Ln] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    started: str = ""
    day: str = ""


def closed(ended: str = at("11:00"), opened: str = at("09:00")) -> Proj:
    timeline = [
        {"kind": "project", "status": "running", "at": opened},
        {"kind": "project", "status": "done", "at": ended},
    ]
    lanes_ = [Ln("U-1", updated=at("08:00")), Ln("U-2", updated=at("10:00")), Ln("U-3", "closed", at("10:30"))]
    return Proj(status="done", ended=ended, lanes=lanes_, timeline=timeline)


class Settle(unittest.TestCase):
    def settle(self, p: Proj, now: datetime = NOW) -> list[Proj]:
        projects = [p]
        unowned.settle(projects, now)
        return projects

    def test_closed_today_it_shows_done_with_the_episodes_lanes(self) -> None:
        (p,) = self.settle(closed())
        self.assertEqual((p.status, [ln.id for ln in p.lanes]), ("done", ["U-2", "U-3"]))
        self.assertEqual((p.title, p.day, p.coordinator), (f"{unowned.TITLE} 2026-12-09", "2026-12-09", ""))

    def test_closed_yesterday_it_is_hidden(self) -> None:
        self.assertEqual(self.settle(closed(at("23:00", 8), at("20:00", 8))), [])

    def test_the_local_day_decides_not_the_utc_day(self) -> None:
        late = closed(at("22:00"), at("21:00"))  # why: 03:00 UTC on the 10th, still the 9th here
        late.lanes.append(Ln("U-4", updated=at("21:30")))  # why: a done day with no lane of its own has no entry
        (p,) = self.settle(late, datetime(2026, 12, 9, 23, 30, tzinfo=TZ))
        self.assertEqual(p.status, "done")

    def test_an_open_lane_makes_it_running_whatever_its_last_event(self) -> None:
        p = closed()
        p.lanes.append(Ln("U-4", "review", at("14:00")))
        (p,) = self.settle(p)
        self.assertEqual(p.status, "running")

    def test_no_done_event_and_no_open_lane_hides_it(self) -> None:
        self.assertEqual(self.settle(Proj(lanes=[Ln("U-1", updated=at("10:00"))])), [])

    def test_with_no_running_event_every_lane_is_the_episode(self) -> None:
        p = closed()
        p.timeline = p.timeline[1:]
        (p,) = self.settle(p)
        self.assertEqual([ln.id for ln in p.lanes], ["U-1", "U-2", "U-3"])

    def test_a_lane_with_no_time_is_left_out_of_a_closed_episode(self) -> None:
        p = closed()
        p.lanes.append(Ln("U-5", updated=""))
        (p,) = self.settle(p)
        self.assertNotIn("U-5", [ln.id for ln in p.lanes])

    def test_no_unowned_project_is_left_alone(self) -> None:
        other = Proj(id="p")
        self.assertEqual(self.settle(other), [other])


if __name__ == "__main__":
    unittest.main()
