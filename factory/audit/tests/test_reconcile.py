"""Lane HK-L4 of wiki/projects/housekeeping-rest.md: reconcile.py and lane_truth.py, a case per unowned rule row."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import events  # noqa: E402
import lane_truth  # noqa: E402
import reconcile  # noqa: E402
import worktrees  # noqa: E402
from lane_truth import Pr, Tree  # noqa: E402

NOW = datetime.now().astimezone().replace(second=0, microsecond=0)


def at(minutes_ago: float) -> str:
    return (NOW - timedelta(minutes=minutes_ago)).isoformat()


def eta(minutes_from_now: float) -> str:
    return f"{NOW + timedelta(minutes=minutes_from_now):%Y-%m-%d %H:%M}"


def note(minutes_ago: float, project: str, lane: str, worktree: str, due: str, **fields: Any) -> dict[str, Any]:
    return {
        "at": at(minutes_ago),
        "kind": "note",
        "text": "build started",
        "project": project,
        "lane": lane,
        "eta": due,
        "worktree": worktree,
        **fields,
    }


def wt(minutes_ago: float, project: str, lane: str, branch: str) -> dict[str, Any]:
    return {"at": at(minutes_ago), "kind": "worktree", "project": project, "lane": lane, "branch": branch}


def project_ev(minutes_ago: float, status: str) -> dict[str, Any]:
    return {"at": at(minutes_ago), "kind": "project", "project": "unowned", "status": status}


def tree(folder: str, branch: str, minutes_old: float, **fields: Any) -> Tree:
    return Tree(folder, branch, **{"ahead": 0, "born": NOW - timedelta(minutes=minutes_old), **fields})


def writes(p: reconcile.Plan, kind: str) -> list[dict[str, Any]]:
    return [{"text": w.text, **dict(w.fields)} for w in p.writes if w.kind == kind]


class UnownedRuleTest(unittest.TestCase):
    def test_a_merged_pr_with_no_merge_event_closes_its_row(self) -> None:
        evs = [wt(300, "p", "L1", "agent/claude/l1"), note(299, "p", "L1", "l1", eta(-200))]
        p = reconcile.plan(evs, [Pr(5, "MERGED", "agent/claude/l1")], [], NOW)
        [end] = writes(p, "lane")
        self.assertEqual((end["lane"], end["status"], end["pr"]), ("L1", "merged", 5))
        self.assertEqual(end["text"], "PR #5 merged")

    def test_a_worktree_two_hours_old_with_nothing_ahead_no_pr_and_no_lock_closes(self) -> None:
        evs = [note(120, "p", "L2", "wf_a-1", eta(-60))]
        p = reconcile.plan(evs, [], [tree("wf_a-1", "worktree-wf_a-1", 120)], NOW)
        [end] = writes(p, "lane")
        self.assertEqual(end["status"], "done")
        self.assertIn("nothing ahead of main", end["text"])

    def test_a_fresh_five_minute_worktree_stays_open(self) -> None:
        evs = [note(5, "p", "L3", "wf_a-2", eta(40))]
        p = reconcile.plan(evs, [], [tree("wf_a-2", "worktree-wf_a-2", 5)], NOW)
        self.assertEqual(p.writes, [])
        self.assertEqual(p.stale_rows, 0)

    def test_github_down_closes_nothing(self) -> None:
        evs = [wt(300, "p", "L1", "agent/claude/l1"), project_ev(400, "running")]
        p = reconcile.plan(evs, None, [], NOW)
        self.assertFalse(p.github)
        self.assertEqual(p.writes, [])

    def test_the_last_unowned_lane_closing_writes_project_done(self) -> None:
        evs = [project_ev(400, "running"), note(300, "unowned", "U-77", "review-77", eta(-200))]
        p = reconcile.plan(evs, [Pr(77, "MERGED", "agent/claude/fix")], [], NOW)
        self.assertEqual([w["lane"] for w in writes(p, "lane")], ["U-77"])
        [done] = writes(p, "project")
        self.assertEqual((done["project"], done["status"]), ("unowned", "done"))

    def test_the_next_carrier_writes_project_running(self) -> None:
        evs = [project_ev(400, "done")]
        p = reconcile.plan(evs, [], [tree("one-off", "agent/claude/one-off", 200, ahead=1)], NOW)
        [running] = writes(p, "project")
        self.assertEqual(running["status"], "running")

    def test_an_eta_past_with_its_session_gone_is_cleared(self) -> None:
        evs = [wt(300, "p", "L4", "agent/claude/l4"), note(299, "p", "L4", "l4", eta(-60))]
        p = reconcile.plan(evs, [Pr(9, "OPEN", "agent/claude/l4")], [], NOW)
        self.assertEqual(writes(p, "lane"), [])
        [cleared] = writes(p, "note")
        self.assertEqual((cleared["lane"], cleared["eta_cleared"]), ("L4", eta(-60)))
        self.assertEqual(p.passed_etas, 1)


def review_notes(lane: str) -> list[dict[str, Any]]:
    # why: the /lane workflow's notes on a one-off PR name no worktree, branch or pr (U-1993, 2026-12-09)
    base = {"kind": "note", "project": "unowned", "lane": lane}
    return [
        {**base, "at": at(600), "text": "review started", "eta": eta(-550)},
        {**base, "at": at(599), "text": "review done, waits on check", "eta": eta(-580)},
    ]


def as_events(p: reconcile.Plan) -> list[dict[str, Any]]:
    return [{"at": at(1), "kind": w.kind, "text": w.text, **dict(w.fields)} for w in p.writes]


class MisfiledNoteTest(unittest.TestCase):
    def test_a_plain_id_eta_under_unowned_ends_with_the_merged_pr_of_its_project(self) -> None:
        evs = [{"at": at(60), "kind": "note", "text": "ETA", "project": "unowned", "lane": "T4", "eta": eta(30)}]
        merged = Pr(9, "MERGED", "agent/claude/t4", ("demo", "T4"))
        [end] = writes(reconcile.plan(evs, [merged], [], NOW), "lane")
        self.assertEqual((end["project"], end["lane"], end["status"], end["pr"]), ("unowned", "T4", "merged", 9))

    def test_the_same_note_stays_while_that_pr_is_open_or_missing(self) -> None:
        evs = [{"at": at(60), "kind": "note", "text": "ETA", "project": "unowned", "lane": "T4", "eta": eta(30)}]
        for prs in ([], [Pr(9, "OPEN", "b", ("demo", "T4"))]):
            self.assertEqual(writes(reconcile.plan(evs, prs, [], NOW), "lane"), [])

    def test_a_note_under_a_real_project_ignores_a_merged_pr_of_another_project_with_the_same_lane_id(self) -> None:
        evs = [{"at": at(60), "kind": "note", "text": "ETA", "project": "alpha", "lane": "L1", "eta": eta(120)}]
        merged = Pr(9, "MERGED", "agent/claude/l1", ("beta", "L1"))
        self.assertEqual(writes(reconcile.plan(evs, [merged], [], NOW), "lane"), [])


class OneOffLaneTest(unittest.TestCase):
    def test_a_note_only_lane_whose_pr_merged_gets_one_merged_event(self) -> None:
        evs, prs = review_notes("U-1993"), [Pr(1993, "MERGED", "agent/claude/x")]
        p = reconcile.plan(evs, prs, [], NOW)
        [end] = writes(p, "lane")
        want = ("unowned", "U-1993", "merged", 1993, "reconcile", "PR #1993 merged")
        self.assertEqual((end["project"], end["lane"], end["status"], end["pr"], end["source"], end["text"]), want)
        self.assertEqual(writes(reconcile.plan(evs + as_events(p), prs, [], NOW), "lane"), [])

    def test_a_note_only_lane_whose_pr_closed_unmerged_gets_done(self) -> None:
        p = reconcile.plan(review_notes("U-50"), [Pr(50, "CLOSED", "agent/claude/x")], [], NOW)
        [end] = writes(p, "lane")
        self.assertEqual((end["status"], end["pr"], end["text"]), ("done", 50, "PR #50 closed unmerged, no worktree"))

    def test_a_lane_with_a_merged_event_gets_none(self) -> None:
        done = {"at": at(100), "kind": "lane", "text": "PR #1999 merged", "project": "unowned", "lane": "U-1999"}
        evs = [*review_notes("U-1999"), {**done, "status": "merged", "pr": 1999}]
        p = reconcile.plan(evs, [Pr(1999, "MERGED", "agent/claude/x")], [], NOW)
        self.assertEqual(writes(p, "lane"), [])

    def test_a_merge_event_naming_the_lane_ends_it(self) -> None:
        merge = {"at": at(100), "kind": "merge", "pr": 2002, "project": "unowned", "lane": "U-2002"}
        p = reconcile.plan([*review_notes("U-2002"), merge], [Pr(2002, "MERGED", "agent/claude/x")], [], NOW)
        self.assertEqual(writes(p, "lane"), [])

    def test_a_merge_event_naming_only_the_pr_still_gets_the_lane_event(self) -> None:
        # why: work.py ties a merge event to a lane by branch or lane, so a bare pr=n leaves U-n queued (U-1993)
        merge = {"at": at(100), "kind": "merge", "pr": 1993}
        p = reconcile.plan([*review_notes("U-1993"), merge], [Pr(1993, "MERGED", "agent/claude/x")], [], NOW)
        self.assertEqual([w["lane"] for w in writes(p, "lane")], ["U-1993"])

    def test_an_open_pr_gets_none(self) -> None:
        p = reconcile.plan(review_notes("U-60"), [Pr(60, "OPEN", "agent/claude/x")], [], NOW)
        self.assertEqual(writes(p, "lane"), [])

    def test_a_pr_not_read_gets_none(self) -> None:
        self.assertEqual(reconcile.plan(review_notes("U-70"), [], [], NOW).writes, [])


class MatchTest(unittest.TestCase):
    def test_a_lane_id_cut_short_matches_its_pr_by_branch(self) -> None:
        evs = [wt(300, "unowned", "U-growth", "agent/claude/growth")]
        prs = [Pr(2009, "MERGED", "agent/claude/growth", ("unowned", "U-growth-test-push"))]
        [end] = writes(reconcile.plan(evs, prs, [], NOW), "lane")
        self.assertEqual((end["lane"], end["pr"]), ("U-growth", 2009))

    def test_a_live_lock_keeps_the_row_and_its_eta(self) -> None:
        evs = [note(300, "p", "L5", "wf_b-1", eta(-120))]
        p = reconcile.plan(evs, [], [tree("wf_b-1", "worktree-wf_b-1", 300, locked=True)], NOW)
        self.assertEqual(p.writes, [])

    def test_uncommitted_changes_keep_an_old_worktree(self) -> None:
        evs = [note(300, "p", "L6", "wf_b-2", eta(-120))]
        p = reconcile.plan(evs, [], [tree("wf_b-2", "worktree-wf_b-2", 300, dirty=True)], NOW)
        self.assertEqual(writes(p, "lane"), [])

    def test_a_lane_already_ended_writes_nothing(self) -> None:
        evs = [
            wt(300, "p", "L7", "agent/claude/l7"),
            {**wt(200, "p", "L7", "agent/claude/l7"), "kind": "lane", "status": "merged"},
        ]
        self.assertEqual(reconcile.plan(evs, [], [], NOW).writes, [])

    def test_a_second_run_over_the_first_runs_events_writes_nothing(self) -> None:
        evs = [
            project_ev(400, "running"),
            wt(300, "unowned", "U-80", "agent/claude/x"),
            note(299, "p", "L8", "l8", eta(-90)),
        ]
        prs = [Pr(80, "MERGED", "agent/claude/x"), Pr(81, "OPEN", "agent/claude/l8", ("p", "L8"))]
        with tempfile.TemporaryDirectory() as tmp:
            first = reconcile.plan(evs, prs, [], NOW)
            self.assertEqual(reconcile.apply(first, Path(tmp)), [])
            self.assertEqual(sorted(w.kind for w in first.writes), ["lane", "note", "project"])
            again = [*evs, *events.read((NOW - timedelta(days=1)).date(), Path(tmp))]
            self.assertEqual(reconcile.plan(again, prs, [], NOW + timedelta(minutes=1)).writes, [])


class QueuedTest(unittest.TestCase):
    def test_a_queued_lane_owes_no_carrier(self) -> None:
        ev = {"at": at(300), "kind": "lane", "project": "p", "lane": "L10", "status": "queued"}
        self.assertEqual(reconcile.plan([ev], [], [], NOW).writes, [])


class BlockedTest(unittest.TestCase):
    def test_a_blocked_lane_event_keeps_the_row_past_an_hour(self) -> None:
        ev = {"at": at(65), "kind": "lane", "project": "p", "lane": "L11", "status": "blocked"}
        self.assertEqual(reconcile.plan([ev], [], [], NOW).writes, [])

    def test_a_note_with_a_blocker_keeps_a_row_whose_worktree_is_gone(self) -> None:
        evs = [wt(300, "p", "L12", "agent/claude/l12"), note(200, "p", "L12", "", "", blocker="owner")]
        self.assertEqual(reconcile.plan(evs, [], [], NOW).writes, [])

    def test_a_new_eta_without_a_blocker_lets_the_row_close(self) -> None:
        evs = [
            wt(300, "p", "L13", "agent/claude/l13"),
            note(250, "p", "L13", "", "", blocker="owner"),
            note(200, "p", "L13", "", eta(-150)),
        ]
        [end] = writes(reconcile.plan(evs, [], [], NOW), "lane")
        self.assertEqual(end["status"], "done")


class MergedTest(unittest.TestCase):
    def test_a_lane_reopened_after_its_merge_stays_open_while_its_new_worktree_carries_work(self) -> None:
        evs = [
            wt(300, "p", "L14", "agent/claude/l14"),
            {**wt(250, "p", "L14", "agent/claude/l14"), "kind": "lane", "status": "merged"},
            wt(200, "p", "L14", "agent/claude/l14-fix"),
        ]
        trees = [tree("l14-fix", "agent/claude/l14-fix", 200, ahead=2)]
        p = reconcile.plan(evs, [Pr(14, "MERGED", "agent/claude/l14")], trees, NOW)
        self.assertEqual(writes(p, "lane"), [])

    def test_a_live_session_on_the_merged_branch_keeps_the_row(self) -> None:
        row = lane_truth.Row("p", "L15", branches=("b",), worktree="w")
        truth = lane_truth.Truth(NOW, True, (Pr(15, "MERGED", "b"),), tree("w", "b", 300, session=True))
        self.assertFalse(lane_truth.judge(row, truth).closes)

    def test_a_squash_merged_branch_left_ahead_of_main_still_closes_as_merged(self) -> None:
        row = lane_truth.Row("p", "L16", branches=("b",), worktree="w")
        truth = lane_truth.Truth(NOW, True, (Pr(16, "MERGED", "b"),), tree("w", "b", 300, ahead=3))
        self.assertEqual(lane_truth.judge(row, truth).state, lane_truth.MERGED)


class ReadTest(unittest.TestCase):
    def test_a_detached_worktree_is_read_and_matches_its_row_by_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            detached = worktrees.Worktree(f"{tmp}/wf_c-1", "abc", None)
            Path(detached.path).mkdir()
            with (
                mock.patch.object(
                    worktrees, "worktrees", return_value=[worktrees.Worktree(tmp, "x", "main"), detached]
                ),
                mock.patch.object(worktrees, "is_dirty", return_value=True),
                mock.patch.object(worktrees, "lock_held", return_value=False),
                mock.patch.object(reconcile, "git_count", return_value=None),
                mock.patch.object(reconcile, "session_folders", return_value=[]),
                mock.patch.object(reconcile.worktree_busy.Busy, "scan", return_value=mock.Mock(why=lambda _: None)),
            ):
                [found] = reconcile.read_trees()
        self.assertEqual((found.folder, found.branch, found.dirty), ("wf_c-1", "", True))
        p = reconcile.plan([note(300, "p", "L17", "wf_c-1", eta(-200))], [], [found], NOW)
        self.assertEqual(writes(p, "lane"), [])

    def test_the_pr_reads_reach_back_over_the_whole_replay_window(self) -> None:
        today = NOW.date()
        reads = reconcile.pr_reads(today)
        windows = [r[-1].removeprefix("updated:").split("..") for r in reads if "--search" in r]
        self.assertEqual(windows[0][0], (today - timedelta(days=reconcile.DAYS)).isoformat())
        self.assertEqual(windows[-1][1], today.isoformat())
        self.assertIn(["--state", "open"], reads)

    def test_a_full_page_of_prs_counts_as_github_not_read(self) -> None:
        page = [{"number": n, "state": "MERGED", "headRefName": f"b{n}", "body": ""} for n in range(reconcile.PR_LIMIT)]
        done = mock.Mock(returncode=0, stdout=json.dumps(page))
        self.assertIsNone(reconcile.read_prs(5, run=lambda *a, **k: done, today=NOW.date()))

    def test_empty_gh_output_counts_as_github_not_read(self) -> None:
        for out in ("", "\n"):
            done = mock.Mock(returncode=0, stdout=out, stderr="")
            self.assertIsNone(reconcile.read_prs(5, run=lambda *a, **k: done, today=NOW.date()))

    def test_an_empty_list_from_gh_is_read_as_no_prs(self) -> None:
        done = mock.Mock(returncode=0, stdout="[]\n", stderr="")
        self.assertEqual(reconcile.read_prs(5, run=lambda *a, **k: done, today=NOW.date()), [])


class MainTest(unittest.TestCase):
    def test_a_write_that_fails_exits_one(self) -> None:
        evs = [note(120, "p", "L18", "gone", eta(-60))]
        with (
            mock.patch.object(reconcile, "read_prs", return_value=[]),
            mock.patch.object(reconcile, "read_trees", return_value=[]),
            mock.patch.object(reconcile.events, "read", return_value=evs),
            mock.patch.object(reconcile.events, "now", return_value=NOW),
            mock.patch.object(reconcile.events, "append", side_effect=OSError("disk full")),
            mock.patch("sys.stdout", new_callable=io.StringIO),
            mock.patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            self.assertEqual(reconcile.main([]), 1)
        self.assertIn("disk full", err.getvalue())


class DetachTest(unittest.TestCase):
    def test_detach_starts_itself_in_a_new_session_writing_to_the_log_and_reads_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "deep/reconcile.log"
            popen = mock.Mock()
            with (
                mock.patch.object(reconcile.subprocess, "Popen", popen),
                mock.patch.object(reconcile, "read_prs") as read_prs,
            ):
                self.assertEqual(reconcile.main(["--detach", str(log), "--gh-timeout", "9"]), 0)
            read_prs.assert_not_called()
            cmd, kw = popen.call_args.args[0], popen.call_args.kwargs
            self.assertEqual(cmd[1:], [str(Path(reconcile.__file__).resolve()), "--gh-timeout", "9.0"])
            self.assertTrue(kw["start_new_session"])
            self.assertIs(kw["stdin"], reconcile.subprocess.DEVNULL)
            self.assertIn("reconcile started", log.read_text())

    def test_detach_that_cannot_start_returns_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            popen = mock.Mock(side_effect=OSError("no python"))
            self.assertEqual(reconcile.detach([], Path(tmp) / "r.log", popen=popen), 1)
        self.assertIn("make housekeeping", err.getvalue())


class JudgeTest(unittest.TestCase):
    def test_a_row_with_no_place_keeps_open_while_its_eta_is_ahead(self) -> None:
        row = lane_truth.Row("p", "L9", eta="x", eta_at=NOW + timedelta(minutes=30), last=NOW - timedelta(hours=3))
        self.assertFalse(lane_truth.judge(row, lane_truth.Truth(NOW, True)).closes)

    def test_a_row_with_no_place_closes_once_its_eta_passed_and_its_last_event_is_old(self) -> None:
        row = lane_truth.Row("p", "L9", eta="x", eta_at=NOW - timedelta(minutes=5), last=NOW - timedelta(hours=3))
        self.assertEqual(lane_truth.judge(row, lane_truth.Truth(NOW, True)).state, lane_truth.DONE)

    def test_a_pr_closed_unmerged_with_no_worktree_closes(self) -> None:
        row = lane_truth.Row("p", "L9", branches=("b",))
        v = lane_truth.judge(row, lane_truth.Truth(NOW, True, (Pr(3, "CLOSED", "b"),)))
        self.assertEqual((v.state, v.pr), (lane_truth.DONE, 3))

    def test_an_eta_with_a_live_session_is_kept(self) -> None:
        row = lane_truth.Row("p", "L9", worktree="w", eta="x", eta_at=NOW - timedelta(hours=2))
        truth = lane_truth.Truth(NOW, True, (Pr(4, "OPEN", "b"),), tree("w", "b", 300, session=True))
        self.assertFalse(lane_truth.judge(row, truth).clear_eta)


if __name__ == "__main__":
    unittest.main()
