"""Tests for factory/agent/lanes.py; the design is in wiki/projects/process-reset.md (P-L28)."""

from __future__ import annotations

import json
import os
import re
import subprocess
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

hartlib.root.use("factory/agent", "factory/repo", "factory/status")
import events  # noqa: E402
import job_lanes  # noqa: E402
import job_record  # noqa: E402
import lanes  # noqa: E402
import project_idle  # noqa: E402
import project_pages  # noqa: E402
import proposed  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
NOW = datetime(2026, 12, 5, 20, 0).astimezone()
PAGE = """# Process reset

Status: active
Lead: hart-43, since 2026-12-05 19:20

Goal: x.

## Next projects

- not this one

## Next (hand-off, 2026-12-05 18:00)

1. Land P-L16.
2. Wave 5.

## Done when

- later
"""


def pr(number: int, body: str, state: str = "OPEN", draft: bool = False, merged: str = "") -> dict[str, Any]:
    return {"number": number, "body": body, "state": state, "isDraft": draft, "mergedAt": merged, "headRefName": "b"}


def job(lane: str, minutes: int = 60, project: str = "process-reset", **more: Any) -> dict[str, Any]:
    at = {k: (NOW + timedelta(minutes=m)).isoformat() for k, m in (("started", -60), ("updated", -5), ("due", minutes))}
    names = {"id": lane.lower(), "project": project, "lane": lane, "state": "running", "who": {"session": "s"}}
    return job_record.BLANK | names | at | more


def ev(kind: str, minutes_ago: int = 10, **fields: Any) -> dict[str, Any]:
    return {"at": (NOW - timedelta(minutes=minutes_ago)).isoformat(), "kind": kind, **fields}


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        (self.root / "wiki/projects").mkdir(parents=True)
        (self.root / "wiki/projects/process-reset.md").write_text(PAGE, encoding="utf-8")
        (self.root / "wiki/projects/slim-down.md").write_text("# Slim\n\nStatus: done\n", encoding="utf-8")
        self.events = self.root / "events"
        self.jobs = self.root / "jobs"
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.events), "HART_JOBS_DIR": str(self.jobs)})
        env.start()
        self.addCleanup(env.stop)

    def logged(self) -> list[dict[str, Any]]:
        return list(events.read(NOW.date() - timedelta(days=1), self.events))


class KnownProject(Repo):
    def test_a_slug_or_a_page_path_is_known(self) -> None:
        self.assertEqual(lanes.require_project("process-reset", self.root), "process-reset")
        self.assertEqual(lanes.require_project("wiki/projects/process-reset.md", self.root), "process-reset")

    def test_an_unknown_name_is_refused_with_the_slugs(self) -> None:
        for name in ("process reset", "nope", ""):
            with self.assertRaises(lanes.LaneError) as caught:
                lanes.require_project(name, self.root)
            self.assertIn("the projects are: process-reset, slim-down", str(caught.exception))

    def test_make_note_refuses_an_unknown_project_and_writes_nothing(self) -> None:
        env = {**os.environ, "HART_EVENTS_DIR": str(self.events), "PROJECT": "nope", "TEXT": "x"}
        done = subprocess.run(["make", "-s", "note"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("no project page wiki/projects/nope.md", done.stderr)
        self.assertFalse(self.events.exists())
        env["PROJECT"] = "process-reset"
        done = subprocess.run(["make", "-s", "note"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_note_or_eta_may_name_unowned_but_no_other_command_may(self) -> None:
        with self.assertRaises(lanes.LaneError):
            lanes.require_project("unowned", self.root)  # why: make wt, takeover and close-project need a page
        self.assertEqual(lanes.require_project("unowned", self.root, unowned=True), "unowned")
        lanes.post_note(lanes.Note("review started", "unowned", "U-1987", "+30m", "", "audit"))
        lanes.post_etas(lanes.require_project("unowned", self.root, unowned=True), ["U-1988"], "+20m")
        got = [(e["project"], e["lane"], bool(e["eta"])) for e in self.logged()]
        self.assertEqual(got, [("unowned", "U-1987", True), ("unowned", "U-1988", True)])


class LaneLine(unittest.TestCase):
    def test_a_one_off_lane_line_names_unowned_and_a_u_pr_id(self) -> None:
        self.assertEqual(proposed.pr_lane(pr(1, "Lane U-1987 of unowned\n\nBody")), ("unowned", "U-1987"))
        self.assertTrue(lanes.LANE_ID.match("U-1987"))

    def test_a_lane_id_with_several_hyphens_is_read_whole(self) -> None:
        for body, want in (
            ("Lane U-fix-forward of wiki/projects/unowned.md\n\nBody", ("unowned", "U-fix-forward")),
            ("Lane U-growth-test-push of unowned: x", ("unowned", "U-growth-test-push")),
            ("Lane U-lane-ids, of unowned", ("unowned", "U-lane-ids")),
            ("Lane U-lane-ids: the fix of unowned", ("unowned", "U-lane-ids")),
            ("Lane P-L2b of process-reset", ("process-reset", "P-L2b")),
            ("Lane U-2004 of unowned", ("unowned", "U-2004")),
            ("Lane U-fix- of unowned", ("unowned", "U-fix")),
            ("Lane: process-reset P-L2b-c\n\nBody", ("process-reset", "P-L2b-c")),
        ):
            self.assertEqual(proposed.pr_lane(pr(1, body)), want, body)
        self.assertIsNone(proposed.pr_lane(pr(1, "Lane-based routing of unowned")))

    def test_every_lane_id_is_a_plain_lane_for_the_event_log(self) -> None:
        # why: events.LANE_ID checks a stored lane name and also takes names make note logs (1-L4, guard-fp)
        for lid in ("U-fix-forward", "U-growth-test-push", "P-L2b", "U-2004", "G6b"):
            self.assertTrue(re.fullmatch(project_pages.ID, lid), lid)
            self.assertTrue(lanes.LANE_ID.match(lid), lid)

    def test_the_slug_and_the_page_path_forms(self) -> None:
        self.assertEqual(proposed.pr_lane(pr(1, "Lane P-L28 of process-reset\n\nBody")), ("process-reset", "P-L28"))
        self.assertEqual(
            proposed.pr_lane(pr(1, "Lane P-L28 of process-reset: one hand-off")), ("process-reset", "P-L28")
        )
        self.assertEqual(proposed.pr_lane(pr(1, "Lane P-L28 of process-reset.")), ("process-reset", "P-L28"))
        self.assertEqual(
            proposed.pr_lane(pr(1, "Lane P-L7 (stage 2) of wiki/projects/process-reset.md: x")),
            ("process-reset", "P-L7"),
        )

    def test_a_page_path_then_a_bracket_and_a_later_of(self) -> None:
        for body, lane in (
            ("Lane P-L32 of wiki/projects/process-reset.md (fix): x", "P-L32"),
            ("Lane P-L1 of wiki/projects/process-reset.md (PR #1622 holds the page)", "P-L1"),
            ("Lane P-L2a of wiki/projects/process-reset.md (PR 1 of 2: measurements).", "P-L2a"),
            ("Lane P-L2a of process-reset (PR 1 of 2: measurements).", "P-L2a"),
        ):
            self.assertEqual(proposed.pr_lane(pr(1, body)), ("process-reset", lane), body)

    def test_the_brief_lane_line_with_a_colon(self) -> None:
        for body, want in (
            ("Lane: process-reset P-L47\n\nBody", ("process-reset", "P-L47")),
            ("Lane: session-host SH-L3", ("session-host", "SH-L3")),
            ("Lane: P-L44 of wiki/projects/process-reset.md", ("process-reset", "P-L44")),
        ):
            self.assertEqual(proposed.pr_lane(pr(1, body)), want, body)
        for body in (
            "Lane: P-L44\n\n## Why",
            "Lane: the P-L1-x",
            "Lane: process-reset\n",
            "Lane: see P-L1 for details",
            "Lane: fix P-L1",
        ):
            self.assertIsNone(proposed.pr_lane(pr(1, body)), body)
        archived = next((ROOT / project_pages.ARCHIVED).glob("*.md")).stem
        self.assertEqual(proposed.pr_lane(pr(1, f"Lane: {archived} X-L1")), (archived, "X-L1"))

    def test_a_tree_with_no_wiki_takes_the_slug_as_given(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(project_pages.project_page("see", Path(d)))
            (Path(d) / lanes.PROJECTS).mkdir(parents=True)
            self.assertFalse(project_pages.project_page("see", Path(d)))
            (Path(d) / lanes.PROJECTS / "see.md").write_text("# See\n", encoding="utf-8")
            self.assertTrue(project_pages.project_page("wiki/projects/see.md", Path(d)))

    def test_an_id_with_no_hyphen_holds_a_digit(self) -> None:
        for body, want in (
            ("Lane G7 of wiki/projects/data-phase2.md\n\nBody", ("data-phase2", "G7")),
            ("Lane G6b of wiki/projects/data-phase2.md: hand-kept lists", ("data-phase2", "G6b")),
            ("Lane G10 of data-phase2.", ("data-phase2", "G10")),
            ("Lane: data-phase2 G2b\n", ("data-phase2", "G2b")),
            ("Lane P-L16 of wiki/projects/process-reset.md", ("process-reset", "P-L16")),
        ):
            self.assertEqual(proposed.pr_lane(pr(1, body)), want, body)
        for body in (
            "Lane changes of the plan",
            "Lane Gx of wiki/projects/data-phase2.md",
            "Lane g7 of wiki/projects/data-phase2.md",
            "Fixes a bug.\n\nLane G7 of wiki/projects/data-phase2.md",
        ):
            self.assertIsNone(proposed.pr_lane(pr(1, body)), body)
        table = "## Lanes\n\n| Lane | What |\n|---|---|\n| G1 | a |\n| G6b | b |\n| CQ-L2 | c |\n| Done | d |\n"
        self.assertEqual(lanes.page_lane_ids(table), {"g1", "g6b", "cq-l2"})
        titled = (
            "## Lanes\n\n| Lane | Job |\n|---|---|\n| G1 Catalogue fix | a |\n| G2c Engine snapshot retired | b |\n"
            "| G6a Stable node ids: master | c |\n| P-L16 Retire it | d |\n| Lane changes | e |\n| Gx Thing 2 | f |\n"
        )
        self.assertEqual(lanes.page_lane_ids(titled), {"g1", "g2c", "g6a", "p-l16"})

    def test_prose_is_no_lane_line(self) -> None:
        self.assertIsNone(proposed.pr_lane(pr(1, "Lane P-L1 of the process reset (draft of 2: x)")))
        self.assertIsNone(proposed.pr_lane(pr(1, "Lane P-L1 of the process reset")))
        self.assertIsNone(proposed.pr_lane(pr(1, "Fixes a bug.\n\nLane P-L1 of process-reset")))
        self.assertIsNone(proposed.pr_lane(pr(1, "")))


class States(unittest.TestCase):
    def test_draft_open_review_and_merged(self) -> None:
        prs = [
            pr(1, "Lane P-L1 of process-reset", "MERGED", merged="2026-12-05T20:00:00Z"),
            pr(2, "Lane P-L2 of process-reset", draft=True),
            pr(3, "Lane P-L3 of process-reset"),
            pr(4, "Lane P-L4 of process-reset", "CLOSED"),
            pr(5, "Lane P-L1 of process-reset", draft=True),
        ]
        found = {ln.id: ln for ln in lanes.lane_states(prs, [], NOW)["process-reset"]}
        self.assertEqual(sorted(found), ["P-L1", "P-L2", "P-L3"])
        self.assertEqual((found["P-L1"].state, found["P-L1"].prs), ("open", [1, 5]))
        self.assertEqual(found["P-L2"].state, "open")
        self.assertEqual(found["P-L3"].state, "in review")

    def test_events_start_a_lane_and_give_its_eta(self) -> None:
        evs = [
            ev("worktree", project="process-reset", lane="P-L9", branch="agent/claude/p-l9"),
            ev("worktree", 60 * 30, project="process-reset", lane="P-L8"),
            ev("note", 5, project="process-reset", lane="P-L9", eta="21:00"),
        ]
        found = {ln.id: ln for ln in lanes.lane_states([], evs, NOW)["process-reset"]}
        self.assertEqual(list(found), ["P-L9"])
        self.assertEqual((found["P-L9"].state, found["P-L9"].eta), ("running", "21:00"))

    def test_an_eta_noted_before_the_lanes_first_event_holds(self) -> None:
        evs = [
            ev("worktree", 5, project="process-reset", lane="P-L9"),
            ev("note", 20, project="process-reset", lane="P-L9", eta="21:00"),
            ev("note", 30, project="process-reset", lane="P-L5", eta="22:00", worktree="wf_1-5"),
            ev("note", 30, project="process-reset", lane="P-L4", eta="22:00"),
        ]
        found = {ln.id: ln for ln in lanes.lane_states([], evs, NOW)["process-reset"]}
        # why: P-L5's note came from a lane agent's worktree (its build note); P-L4's is the coordinator's plan
        self.assertEqual(
            [(k, v.state, v.eta) for k, v in found.items()],
            [("P-L5", "running", "22:00"), ("P-L9", "running", "21:00")],
        )

    def test_a_coordinators_planning_eta_starts_no_lane(self) -> None:
        evs = [
            # why: the real 2026-12-08 notes: make note from the main checkout before H4 began
            ev("note", 60, project="data-phase3", lane="H4", eta="21:00", text="starts when H1-H3 land"),
            ev("note", 60, project="data-phase3", lane="H5", eta="21:30", text="docs and rescore after H4"),
        ]
        self.assertEqual({}, lanes.lane_states([], evs, NOW))
        evs.append(ev("note", 5, project="data-phase3", lane="H4", eta="21:00", text="build", worktree="wf_2-4"))
        found = {ln.id: ln.state for ln in lanes.lane_states([], evs, NOW)["data-phase3"]}
        self.assertEqual(found, {"H4": "running"})

    def test_a_build_note_starts_a_lane_but_not_after_it_ended_or_as_a_blocker(self) -> None:
        evs = [
            ev("worktree", 50, project="process-reset", lane="P-L1", branch="b1"),
            ev("worktree", 40, branch="b1", status="done"),
            ev("note", 30, project="process-reset", lane="P-L1", eta="21:00", worktree="wf_1-1"),
            ev("note", 20, project="process-reset", lane="P-L2", eta="21:00", blocker="waits on #1", worktree="wf_1-1"),
            ev("note", 10, project="process-reset", lane="P-L3", eta="21:00", source="eta", worktree="wf_1-1"),
        ]
        self.assertEqual({}, lanes.lane_states([], evs, NOW))

    def test_a_build_notes_lane_ends_by_the_reconcilers_event_or_its_merge_not_at_its_eta(self) -> None:
        # why: lane HK-L5: lane_truth.judge keeps a lane whose worktree is live past its ETA; reconcile.py ends it
        evs = [
            ev("note", 120, project="code-sweep", lane="S9", eta="19:30", worktree="wf_1-1"),
            ev("worktree", 100, branch="worktree-wf_1-1", status="done"),  # why: the sweep, unmapped
            ev("lane", 20, project="code-sweep", lane="S9", status="done", source="reconcile"),
            ev("note", 110, project="code-sweep", lane="S4", eta="19:40", worktree="wf_1-2"),
            ev("note", 90, project="code-sweep", lane="S8", eta="21:00", worktree="wf_1-1"),
            ev("merge", 60, project="code-sweep", lane="S8", pr=41),
            ev("note", 30, project="code-sweep", lane="S8", eta="21:30", text="review done", worktree="wf_1-1"),
            ev("note", 90, project="code-sweep", lane="S7", eta="21:00", worktree="wf_1-1"),
            ev("merge", 60, project="code-sweep", lane="S7", pr=42, lane_open="#43"),
            ev("note", 90, project="code-sweep", lane="S6", eta="21:00", worktree="wf_1-1"),
            ev("worktree", 120, project="code-sweep", lane="S5"),
            ev("note", 110, project="code-sweep", lane="S5", eta="19:30", worktree="wf_1-1"),
        ]
        found = {ln.id: (ln.state, ln.eta) for ln in lanes.lane_states([], evs, NOW)["code-sweep"]}
        # why: S5 has a make wt event, so its passed ETA shows it late; S7's merge names another open PR
        want = {"S5": ("running", "19:30"), "S6": ("running", "21:00"), "S7": ("running", "21:00")}
        self.assertEqual(found, want | {"S4": ("running", "19:40")}, "S4: past its ETA, no end event yet")

    def test_an_eta_the_reconciler_cleared_is_gone_from_the_lane_and_the_late_list(self) -> None:
        evs = [
            ev("worktree", 120, project="code-sweep", lane="S5"),
            ev("note", 110, project="code-sweep", lane="S5", eta="19:00", worktree="wf_1-1"),
            ev("note", 5, project="code-sweep", lane="S5", eta_cleared="19:00", source="reconcile"),
        ]
        found = {ln.id: (ln.state, ln.eta) for ln in lanes.lane_states([], evs, NOW)["code-sweep"]}
        self.assertEqual(found, {"S5": ("running", "")})
        self.assertEqual(lanes.open_etas(evs, NOW), {})

    def test_the_late_line_for_unowned_names_no_project_page(self) -> None:
        p = lanes.ProjectEtas(
            "unowned",
            lanes=lanes.open_etas([ev("note", 90, project="unowned", lane="U-7", eta="19:00")], NOW)["unowned"].lanes,
        )
        line = lanes.late_line(p, NOW)
        self.assertIn('"Lane <id> of unowned"', line)
        self.assertNotIn("wiki/projects/unowned.md", line)

    def test_make_wt_takes_project_unowned(self) -> None:
        self.assertEqual(lanes.main(["known", "unowned"]), 0)

    def test_a_merge_event_leaves_a_lane_the_pr_list_shows(self) -> None:
        prs = [pr(41, "Lane S8 of code-sweep")]
        evs = [ev("merge", 5, project="code-sweep", lane="S8", pr=41)]
        found = {ln.id: ln.state for ln in lanes.lane_states(prs, evs, NOW)["code-sweep"]}
        self.assertEqual(found, {"S8": "in review"})

    def test_a_lane_id_with_a_space_is_no_lane(self) -> None:
        evs = [ev("note", 5, project="process-reset", lane="S1b 2", eta="21:00")]
        self.assertEqual({}, lanes.lane_states([], evs, NOW))
        with self.assertRaises(lanes.LaneError):
            lanes.post_note(lanes.Note("build started", "process-reset", "S1b 2", "+5m"))

    def test_a_note_names_the_worktree_it_came_from(self) -> None:
        self.assertEqual("wf_1-1", events.lane_worktree(Path("/r/.claude/worktrees/wf_1-1/tools")))
        self.assertEqual("", events.lane_worktree(Path("/r/hart")))
        self.assertEqual("", events.lane_worktree(Path("/r/.claude/worktrees")))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_EVENTS_DIR": tmp}):
            for cwd, lane in (("/r/.claude/worktrees/wf_1-1", "S9"), ("/r/hart", "S8"), ("/r/.claude/worktrees/x", "")):
                with mock.patch.object(events, "lane_worktree", return_value=events.lane_worktree(Path(cwd))):
                    lanes.post_note(lanes.Note("build started", "", lane, ""))
            got = [json.loads(line) for line in next(Path(tmp).glob("*.jsonl")).read_text().splitlines()]
        self.assertEqual([e.get("worktree") for e in got], ["wf_1-1", None, None])

    def test_a_lane_event_ends_or_blocks_a_lane_with_no_pr(self) -> None:
        evs = [
            ev("worktree", 40, project="process-reset", lane="P-L1"),
            ev("lane", 5, project="process-reset", lane="P-L1", status="done"),
            ev("worktree", 40, project="process-reset", lane="P-L2"),
            ev("lane", 5, project="process-reset", lane="P-L2", status="failed"),
            ev("worktree", 40, project="process-reset", lane="P-L3"),
            ev("lane", 5, project="process-reset", lane="P-L3", status="blocked"),
            ev("lane", 50, project="process-reset", lane="P-L4", status="done"),
            ev("lane", 30, project="process-reset", lane="P-L4", status="running"),
            ev("lane", 5, project="process-reset", lane="P-L7", status="done"),
        ]
        prs = [pr(7, "Lane P-L7 of process-reset", draft=True)]
        found = {ln.id: ln.state for ln in lanes.lane_states(prs, evs, NOW)["process-reset"]}
        self.assertEqual(found, {"P-L7": "open", "P-L3": "blocked", "P-L4": "running"})

    def test_a_removed_worktree_ends_its_lane_with_no_pr(self) -> None:
        evs = [
            ev("worktree", 40, project="process-reset", lane="P-L1", branch="agent/claude/p-l1"),
            ev("worktree", 5, branch="agent/claude/p-l1", status="done"),
            ev("worktree", 40, project="process-reset", lane="P-L2", branch="agent/claude/p-l2"),
            ev("worktree", 5, branch="agent/claude/other", status="done"),
        ]
        found = {ln.id: ln.state for ln in lanes.lane_states([], evs, NOW)["process-reset"]}
        self.assertEqual(found, {"P-L2": "running"})

    def test_a_lane_id_in_another_case_is_the_same_lane(self) -> None:
        evs = [
            ev("worktree", 40, project="process-reset", lane="p-l28"),
            ev("note", 5, project="process-reset", lane="p-l28", eta="21:00"),
        ]
        prs = [pr(9, "Lane P-L28 of process-reset", draft=True)]
        found = [(ln.id, ln.state, ln.eta) for ln in lanes.lane_states(prs, evs, NOW)["process-reset"]]
        self.assertEqual(found, [("P-L28", "open", "21:00")])


class Warnings(unittest.TestCase):
    def lines(self, page: str, prs: Any, evs: list[dict[str, Any]], running: Any, *rows: dict[str, Any]) -> list[str]:
        jobs = job_lanes.Jobs(list(rows), {"s"})
        return lanes.status_lines(lanes.Snapshot({"process-reset": page}, prs, evs, running, NOW, jobs))

    def test_open_lanes_and_no_coordinator(self) -> None:
        out = self.lines("# P\n\nStatus: active\n", [pr(2, "Lane P-L2 of process-reset", draft=True)], [], {})
        self.assertIn(
            "  warning: process-reset has 1 open lane(s) and no Lead line; make takeover PROJECT=process-reset",
            out,
        )

    def test_a_coordinator_no_longer_running(self) -> None:
        prs = [pr(3, "Lane P-L3 of process-reset")]
        out = self.lines(PAGE, prs, [], {"hart-a7": 1})
        self.assertIn(
            "  warning: process-reset's lead hart-43 is no longer running; make takeover PROJECT=process-reset",
            out,
        )
        self.assertFalse([l for l in self.lines(PAGE, prs, [], {"hart-43": 1}) if "warning" in l])
        self.assertFalse([l for l in self.lines(PAGE, prs, [], None) if "warning" in l])

    def test_a_takeover_event_newer_than_the_page_line_names_the_coordinator(self) -> None:
        evs = [ev("coordinator", project="process-reset", name="hart-a7")]
        prs = [pr(3, "Lane P-L3 of process-reset")]
        self.assertFalse([l for l in self.lines(PAGE, prs, evs, {"hart-a7": 1}) if "warning" in l])
        old = [ev("coordinator", 60 * 24, project="process-reset", name="hart-a7")]
        self.assertTrue([l for l in self.lines(PAGE, prs, old, {"hart-a7": 1}) if "hart-43" in l])

    def test_an_open_pr_with_no_record_has_no_eta_and_a_record_gives_one(self) -> None:
        prs = [pr(2, "Lane P-L2 of process-reset", draft=True), pr(3, "Lane P-L3 of process-reset")]
        out = self.lines(PAGE, prs, [], {"hart-43": 1})
        self.assertEqual(
            [l for l in out if "warning" in l],
            [
                "  warning: process-reset P-L2 is open with no ETA; in its worktree, "
                'make job-start PROJECT=process-reset LANE=P-L2 WHAT="..."'
            ],
        )
        out = self.lines(PAGE, prs, [], {"hart-43": 1}, job("P-L2", pr=2, state="review"))
        self.assertEqual(out[1:], ["  process-reset: P-L2 open #2 (ETA 21:00); P-L3 in review #3"])

    def test_the_lanes_come_from_the_job_records(self) -> None:
        rows = [
            job("P-L1"),
            job("P-L2", blocked_on={"kind": "owner", "why": "a pick"}),
            job("P-L3", who={"session": "gone"}),
            job("P-L4", state="review", pr=4),
            job("P-L5", state="merged", pr=5, ended=NOW.isoformat()),
            job("P-L6", state="ended", ended=NOW.isoformat()),
        ]
        out = self.lines(PAGE, [], [], {"hart-43": 1}, *rows)
        self.assertEqual(
            out[1:],
            [
                "  process-reset: P-L1 running (ETA 21:00); P-L2 blocked (ETA 21:00; a pick); "
                "P-L3 running (ETA 21:00; lost); P-L4 in review #4 (ETA 21:00); P-L5 merged #5"
            ],
        )

    def test_a_closed_pr_ends_its_job_and_is_no_lanes_last_pr(self) -> None:
        rows = [job("P-L1", pr=1, state="review"), job("P-L2", pr=2, state="review")]
        prs = [
            pr(2, "Lane P-L2 of process-reset", "CLOSED"),
            pr(1, "Lane P-L1 of process-reset"),
            pr(9, "Lane P-L1 of process-reset", "CLOSED"),
        ]
        self.assertEqual(
            self.lines(PAGE, prs, [], {"hart-43": 1}, *rows)[1:], ["  process-reset: P-L1 in review #1 (ETA 21:00)"]
        )

    def test_a_lane_typed_with_and_without_a_capital_is_one_job(self) -> None:
        rows = [job("p-l2", id="a", project="Process-Reset"), job("P-L2", id="b", pr=2, state="review")]
        out = self.lines(PAGE, [pr(2, "Lane P-L2 of process-reset")], [], {"hart-43": 1}, *rows)
        self.assertEqual(out[1:], ["  process-reset: p-l2 in review #2 (ETA 21:00)"])

    def test_an_active_page_whose_lanes_all_merged_long_ago_is_told_to_close(self) -> None:
        old = (NOW - timedelta(hours=7)).isoformat()
        prs = [
            pr(1, "Lane P-L1 of process-reset", "MERGED", merged=old),
            pr(2, "Lane P-L2 of process-reset", "MERGED", merged=old),
        ]
        want = (
            "  warning: process-reset's 2 lane(s) all merged, no PR open and no lane event for 6 h; "
            "make close-project PROJECT=process-reset"
        )
        self.assertIn(want, self.lines(PAGE, prs, [], {"hart-43": 1}))

        def told(prs: list[dict[str, Any]], evs: list[dict[str, Any]]) -> list[str]:
            return [l for l in self.lines(PAGE, prs, evs, {"hart-43": 1}) if "close-project" in l]

        self.assertEqual([], told(prs, [ev("note", 60, project="process-reset", lane="P-L3", text="started")]))
        just = [pr(3, "Lane P-L3 of process-reset", "MERGED", merged=(NOW - timedelta(hours=1)).isoformat())]
        self.assertEqual([], told(prs + just, []), "a merge in the last 6 h")
        self.assertEqual([], told(prs + [pr(4, "Lane P-L4 of process-reset")], []), "a PR still open")

    def test_an_active_page_with_lanes_not_started_is_not_told_to_close(self) -> None:
        old = (NOW - timedelta(hours=7)).isoformat()
        prs = [pr(n, f"Lane P-L{n} of process-reset", "MERGED", merged=old) for n in (1, 2)]
        table = "## Lanes\n\n| Lane | Work |\n|---|---|\n| P-L1 | a |\n| p-l2 | b |\n"
        page = PAGE.replace("## Next (", table + "\n## Next (")
        told = [l for l in self.lines(page, prs, [], {"hart-43": 1}) if "close-project" in l]
        self.assertEqual(len(told), 1, "every lane in the table merged")
        later = page.replace("| p-l2 | b |\n", "| p-l2 | b |\n| P-L3 | not started |\n")
        self.assertEqual([], [l for l in self.lines(later, prs, [], {"hart-43": 1}) if "close-project" in l])
        self.assertEqual(lanes.page_lane_ids(later), {"p-l1", "p-l2", "p-l3"})

    def test_an_in_progress_page_whose_lanes_all_merged_is_told_to_close_and_a_held_page_is_not(self) -> None:
        old = (NOW - timedelta(hours=7)).isoformat()
        prs = [pr(n, f"Lane P-L{n} of process-reset", "MERGED", merged=old) for n in (1, 2)]

        def told(status: str) -> list[str]:
            page = PAGE.replace("Status: active\nLead: hart-43, since 2026-12-05 19:20\n", status + "\n")
            return [l for l in self.lines(page, prs, [], {"hart-43": 1}) if "warning" in l]

        want = (
            "  warning: process-reset's 2 lane(s) all merged, no PR open and no lane event for 6 h; "
            "make close-project PROJECT=process-reset"
        )
        self.assertEqual(told("Status: in progress (all lanes merged; waits on the first daily run)"), [want])
        self.assertEqual(told("Status: shipping, one check left"), [want], "any other free text")
        for held in (
            "Status: paused (2026-12-08, by the owner)",
            "Status: parked",
            "Status: proposed (not started)",
            "Status: done",
        ):
            self.assertEqual(told(held), [], held)

    def test_a_page_not_active_gets_no_takeover_or_eta_warning(self) -> None:
        page = "# P\n\nStatus: in progress (one lane left)\n"
        out = self.lines(page, [pr(2, "Lane P-L2 of process-reset", draft=True)], [], {})
        self.assertEqual(out[1:], ["  process-reset: P-L2 open #2"])

    def test_a_watching_page_is_told_to_close_once_its_date_has_passed(self) -> None:
        old = (NOW - timedelta(hours=7)).isoformat()
        prs = [pr(1, "Lane P-L1 of process-reset", "MERGED", merged=old)]

        def told(status: str) -> list[str]:
            page = f"# P\n\n{status}\n"
            return [l for l in self.lines(page, prs, [], {}) if "warning" in l]

        due = "Status: watching (all lanes merged 2026-11-20; closes after 14 daily runs, about 2026-12-04)"
        self.assertEqual(
            told(due),
            [
                "  warning: process-reset is watching until 2026-12-04, which has passed; "
                "make close-project PROJECT=process-reset"
            ],
        )
        self.assertEqual(told(due.replace("2026-12-04", "2026-12-05")), [], "the day itself is not past")
        self.assertEqual(told(due.replace("2026-12-04", "2026-12-23")), [])
        self.assertEqual(told("Status: watching (closes after 14 daily runs)"), [], "no date, no warning")

    def test_open_pages_keeps_active_free_text_and_watching_pages(self) -> None:
        texts = {
            "a": "Status: active\n",
            "b": "Status: in progress (x)\n",
            "c": "Status: watching (until 2026-12-23)\n",
            "d": "Status: paused (owner)\n",
            "e": "Status: proposed\n",
            "f": "Status: done (2026-12-01)\n",
            "g": "# no status line\n",
            "h": "```\nStatus: active\n```\n",
        }
        self.assertEqual(sorted(project_idle.open_pages(texts, texts.__getitem__)), ["a", "b", "c"])

        def unreadable(slug: str) -> str:
            raise OSError(slug)

        self.assertEqual(project_idle.open_pages(["a"], unreadable), {})

    def test_no_lanes_says_nothing_and_a_gh_failure_says_so(self) -> None:
        self.assertEqual(self.lines(PAGE, [], [], {}), [])
        out = self.lines(PAGE, None, [], {"hart-43": 1}, job("P-L1"))
        self.assertEqual(
            out[1:],
            ["Lanes: GitHub not read; the job records as last written", "  process-reset: P-L1 running (ETA 21:00)"],
        )

    def test_a_page_is_not_told_to_close_while_github_is_not_read(self) -> None:
        old = (NOW - timedelta(hours=7)).isoformat()
        merged = job("P-L1", pr=1, state="merged", updated=old, ended=old)
        reads: tuple[list[dict[str, Any]] | None, ...] = ([], None)
        told = [[l for l in self.lines(PAGE, prs, [], {"hart-43": 1}, merged) if "close" in l] for prs in reads]
        self.assertEqual([len(lines) for lines in told], [1, 0], "a PR with no record may still be open")
        self.assertIn("no PR open", told[0][0])

    def test_short_counts_the_merged_lanes(self) -> None:
        prs = [pr(1, "Lane P-L1 of process-reset", "MERGED", merged=NOW.isoformat())]
        self.assertEqual(self.lines(PAGE, prs, [], {})[1], "  process-reset: P-L1 merged #1")
        short = lanes.status_lines(lanes.Snapshot({"process-reset": PAGE}, prs, [], {}, NOW), limit=10)
        self.assertEqual(short[1], "  process-reset: 1 merged in the last day")

    def test_short_holds_ten_lines_with_many_warnings(self) -> None:
        prs = [pr(n, f"Lane P-L{n} of process-reset", draft=True) for n in range(1, 13)]
        short = lanes.status_lines(lanes.Snapshot({"process-reset": PAGE}, prs, [], {"hart-43": 1}, NOW), limit=10)
        self.assertEqual(len(short), 10)
        self.assertEqual(short[1], "  and 5 more: python3 factory/agent/lanes.py status")
        self.assertEqual(sum("warning" in l for l in short), 8)

    def test_short_counts_the_more_line_toward_the_limit(self) -> None:
        pages = {f"p{n:02}": PAGE.replace("Process", f"P{n}") for n in range(10)}
        prs = [pr(n, f"Lane X-{n} of p{n:02}", draft=n < 3) for n in range(10)]
        short = lanes.status_lines(lanes.Snapshot(pages, prs, [], {"hart-43": 1}, NOW), limit=10)
        self.assertEqual(len(short), 10)
        self.assertEqual(short[6], "  and 5 more: python3 factory/agent/lanes.py status")
        self.assertEqual(sum("warning" in l for l in short), 3)


class Report(Repo):
    def report(self, short: bool, **github: Any) -> list[str]:
        self.jobs.mkdir(exist_ok=True)
        (self.jobs / "x-1.json").write_text(json.dumps(job("X-1", project="p")))
        page = {"p": "# P\n\nStatus: active\n"}
        with (
            mock.patch.object(lanes.project_pages, "all_pages", return_value=page),
            mock.patch.object(lanes, "running_sessions", return_value={}),
            mock.patch.object(lanes.job_lanes.session_registry, "running_sessions", return_value={"s": 1}),
            mock.patch.object(lanes.events, "now", return_value=NOW),
            mock.patch.multiple(lanes.github_prs, **github),
        ):
            return lanes.report(short)

    def test_the_full_status_reads_github_and_shows_the_warnings_and_the_proposed_topics(self) -> None:
        prs = [pr(9, "Lane X-9 of p", draft=True), pr(8, "Lane: U-8 of unowned\n\nProposed: tab-reset")]
        out = self.report(False, cached=mock.Mock(return_value=None), read=mock.Mock(return_value=prs))
        self.assertEqual(
            out,
            [
                "Lanes (from the job records):",
                "  p: X-1 running (ETA 21:00); X-9 open #9",
                "  warning: p has 2 open lane(s) and no Lead line; make takeover PROJECT=p",
                '  warning: p X-9 is open with no ETA; in its worktree, make job-start PROJECT=p LANE=X-9 WHAT="..."',
                "Proposed (Unowned PRs grouped by branch topic):",
                "  proposed: tab-reset: #8",
            ],
        )

    def test_the_session_start_calls_no_github(self) -> None:
        read = mock.Mock(side_effect=AssertionError("the session start waits for no network"))
        want = ["Lanes (from the job records):", "Lanes: GitHub not read; the job records as last written"]
        want += ["  p: X-1 running (ETA 21:00)"]
        want += ["  warning: p has 1 open lane(s) and no Lead line; make takeover PROJECT=p"]
        self.assertEqual(self.report(True, cached=mock.Mock(return_value=None), read=read), want)
        self.assertIn("X-9 in review #9", self.report(True, cached=lambda _: [pr(9, "Lane X-9 of p")], read=read)[1])

    def test_the_session_start_command_runs_no_gh(self) -> None:
        called = self.root / "called"
        gh = self.root / "bin/gh"
        gh.parent.mkdir()
        gh.write_text(f"#!/bin/sh\necho x >> {called}\nexit 1\n")
        gh.chmod(0o755)
        env = {**os.environ, "HOME": str(self.root), "PATH": f"{gh.parent}:{os.environ['PATH']}"}
        cmd = [sys.executable, str(ROOT / "factory/agent/lanes.py"), "status"]
        done = subprocess.run([*cmd, "--short"], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, called.exists()), (0, False), done.stderr)
        subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=60)
        self.assertTrue(called.exists(), "the full status asks GitHub")


if __name__ == "__main__":
    unittest.main()
