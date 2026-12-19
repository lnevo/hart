"""Tests for factory/agent/lanes.py; the design is in wiki/projects/process-reset.md (P-L28)."""

from __future__ import annotations

import importlib.util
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

hartlib.root.use("factory/agent", "factory/repo")
import events  # noqa: E402
import lanes  # noqa: E402
import project_idle  # noqa: E402
import wt_place  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "hart_orient_for_lanes_test", hartlib.root.REPO_ROOT / "factory/repo/orient.py"
)
assert _spec is not None and _spec.loader is not None
orient = sys.modules[_spec.name] = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(orient)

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
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.events)})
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

    def test_make_wt_refuses_before_making_a_worktree(self) -> None:
        if wt_place.problem(ROOT):  # why: in a subagent's own worktree make wt stops at wt_place.py, before PROJECT
            self.skipTest("make wt is refused in a subagent's own worktree")
        env = {**os.environ, "HART_EVENTS_DIR": str(self.events)}
        done = subprocess.run(
            ["make", "-s", "wt", "TOPIC=zz-lanes-test", "PROJECT=nope"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("no project page wiki/projects/nope.md; the projects are:", done.stderr)
        self.assertFalse(self.events.exists())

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
        self.assertEqual(lanes.pr_lane(pr(1, "Lane U-1987 of unowned\n\nBody")), ("unowned", "U-1987"))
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
            self.assertEqual(lanes.pr_lane(pr(1, body)), want, body)
        self.assertIsNone(lanes.pr_lane(pr(1, "Lane-based routing of unowned")))

    def test_every_lane_id_is_a_plain_lane_for_the_event_log(self) -> None:
        # why: events.LANE_ID checks a stored lane name and also takes names make note logs (1-L4, guard-fp)
        for lid in ("U-fix-forward", "U-growth-test-push", "P-L2b", "U-2004", "G6b"):
            self.assertTrue(re.fullmatch(lanes.ID, lid), lid)
            self.assertTrue(lanes.LANE_ID.match(lid), lid)

    def test_the_slug_and_the_page_path_forms(self) -> None:
        self.assertEqual(lanes.pr_lane(pr(1, "Lane P-L28 of process-reset\n\nBody")), ("process-reset", "P-L28"))
        self.assertEqual(lanes.pr_lane(pr(1, "Lane P-L28 of process-reset: one hand-off")), ("process-reset", "P-L28"))
        self.assertEqual(lanes.pr_lane(pr(1, "Lane P-L28 of process-reset.")), ("process-reset", "P-L28"))
        self.assertEqual(
            lanes.pr_lane(pr(1, "Lane P-L7 (stage 2) of wiki/projects/process-reset.md: x")), ("process-reset", "P-L7")
        )

    def test_a_page_path_then_a_bracket_and_a_later_of(self) -> None:
        for body, lane in (
            ("Lane P-L32 of wiki/projects/process-reset.md (fix): x", "P-L32"),
            ("Lane P-L1 of wiki/projects/process-reset.md (PR #1622 holds the page)", "P-L1"),
            ("Lane P-L2a of wiki/projects/process-reset.md (PR 1 of 2: measurements).", "P-L2a"),
            ("Lane P-L2a of process-reset (PR 1 of 2: measurements).", "P-L2a"),
        ):
            self.assertEqual(lanes.pr_lane(pr(1, body)), ("process-reset", lane), body)

    def test_the_brief_lane_line_with_a_colon(self) -> None:
        for body, want in (
            ("Lane: process-reset P-L47\n\nBody", ("process-reset", "P-L47")),
            ("Lane: session-host SH-L3", ("session-host", "SH-L3")),
            ("Lane: P-L44 of wiki/projects/process-reset.md", ("process-reset", "P-L44")),
        ):
            self.assertEqual(lanes.pr_lane(pr(1, body)), want, body)
        for body in (
            "Lane: P-L44\n\n## Why",
            "Lane: the P-L1-x",
            "Lane: process-reset\n",
            "Lane: see P-L1 for details",
            "Lane: fix P-L1",
        ):
            self.assertIsNone(lanes.pr_lane(pr(1, body)), body)
        archived = next((ROOT / lanes.ARCHIVED).glob("*.md")).stem
        self.assertEqual(lanes.pr_lane(pr(1, f"Lane: {archived} X-L1")), (archived, "X-L1"))

    def test_a_tree_with_no_wiki_takes_the_slug_as_given(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(lanes.project_page("see", Path(d)))
            (Path(d) / lanes.PROJECTS).mkdir(parents=True)
            self.assertFalse(lanes.project_page("see", Path(d)))
            (Path(d) / lanes.PROJECTS / "see.md").write_text("# See\n", encoding="utf-8")
            self.assertTrue(lanes.project_page("wiki/projects/see.md", Path(d)))

    def test_an_id_with_no_hyphen_holds_a_digit(self) -> None:
        for body, want in (
            ("Lane G7 of wiki/projects/data-phase2.md\n\nBody", ("data-phase2", "G7")),
            ("Lane G6b of wiki/projects/data-phase2.md: hand-kept lists", ("data-phase2", "G6b")),
            ("Lane G10 of data-phase2.", ("data-phase2", "G10")),
            ("Lane: data-phase2 G2b\n", ("data-phase2", "G2b")),
            ("Lane P-L16 of wiki/projects/process-reset.md", ("process-reset", "P-L16")),
        ):
            self.assertEqual(lanes.pr_lane(pr(1, body)), want, body)
        for body in (
            "Lane changes of the plan",
            "Lane Gx of wiki/projects/data-phase2.md",
            "Lane g7 of wiki/projects/data-phase2.md",
            "Fixes a bug.\n\nLane G7 of wiki/projects/data-phase2.md",
        ):
            self.assertIsNone(lanes.pr_lane(pr(1, body)), body)
        table = "## Lanes\n\n| Lane | What |\n|---|---|\n| G1 | a |\n| G6b | b |\n| CQ-L2 | c |\n| Done | d |\n"
        self.assertEqual(lanes.page_lane_ids(table), {"g1", "g6b", "cq-l2"})
        titled = (
            "## Lanes\n\n| Lane | Job |\n|---|---|\n| G1 Catalogue fix | a |\n| G2c Engine snapshot retired | b |\n"
            "| G6a Stable node ids: master | c |\n| P-L16 Retire it | d |\n| Lane changes | e |\n| Gx Thing 2 | f |\n"
        )
        self.assertEqual(lanes.page_lane_ids(titled), {"g1", "g2c", "g6a", "p-l16"})

    def test_prose_is_no_lane_line(self) -> None:
        self.assertIsNone(lanes.pr_lane(pr(1, "Lane P-L1 of the process reset (draft of 2: x)")))
        self.assertIsNone(lanes.pr_lane(pr(1, "Lane P-L1 of the process reset")))
        self.assertIsNone(lanes.pr_lane(pr(1, "Fixes a bug.\n\nLane P-L1 of process-reset")))
        self.assertIsNone(lanes.pr_lane(pr(1, "")))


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
        out = "\n".join(lanes.status_lines(lanes.Snapshot({"process-reset": PAGE}, [], evs[:2], {"hart-43": 1}, NOW)))
        self.assertNotIn("P-L1", out)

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
    def lines(self, page: str, prs: Any, evs: list[dict[str, Any]], running: Any) -> list[str]:
        return lanes.status_lines(lanes.Snapshot({"process-reset": page}, prs, evs, running, NOW))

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

    def test_a_running_lane_with_no_eta(self) -> None:
        prs = [pr(2, "Lane P-L2 of process-reset", draft=True), pr(3, "Lane P-L3 of process-reset")]
        out = self.lines(PAGE, prs, [], {"hart-43": 1})
        self.assertEqual(
            [l for l in out if "warning" in l],
            [
                '  warning: process-reset P-L2 is open with no ETA; make note PROJECT=process-reset LANE="P-L2" '
                "ETA=HH:MM"
            ],
        )
        evs = [ev("note", project="process-reset", lane="P-L2", eta="21:00")]
        out = self.lines(PAGE, prs, evs, {"hart-43": 1})
        self.assertEqual(out[1], "  process-reset: P-L2 open #2 (ETA 21:00); P-L3 in review #3")
        self.assertFalse([l for l in out if "warning" in l])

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
        self.assertEqual(
            self.lines(PAGE, "gh pr list failed: offline", [], {})[1:2],
            ["Lanes: PRs not read (gh pr list failed: offline); lanes from events only"],
        )

    def test_short_counts_the_merged_lanes(self) -> None:
        prs = [pr(1, "Lane P-L1 of process-reset", "MERGED", merged=NOW.isoformat())]
        self.assertEqual(self.lines(PAGE, prs, [], {})[1], "  process-reset: P-L1 merged #1")
        short = lanes.status_lines(lanes.Snapshot({"process-reset": PAGE}, prs, [], {}, NOW), limit=10)
        self.assertEqual(short[1], "  process-reset: 1 merged in the last day")

    def test_short_holds_ten_lines_with_many_warnings(self) -> None:
        prs = [pr(n, f"Lane P-L{n} of process-reset", draft=True) for n in range(1, 13)]
        short = lanes.status_lines(lanes.Snapshot({"process-reset": PAGE}, prs, [], {"hart-43": 1}, NOW), limit=10)
        self.assertEqual(len(short), 10)
        self.assertEqual(short[1], "  and 5 more: make orient")
        self.assertEqual(sum("warning" in l for l in short), 8)

    def test_short_counts_the_more_line_toward_the_limit(self) -> None:
        pages = {f"p{n:02}": PAGE.replace("Process", f"P{n}") for n in range(10)}
        prs = [pr(n, f"Lane X-{n} of p{n:02}", draft=n < 3) for n in range(10)]
        short = lanes.status_lines(lanes.Snapshot(pages, prs, [], {"hart-43": 1}, NOW), limit=10)
        self.assertEqual(len(short), 10)
        self.assertEqual(short[6], "  and 5 more: make orient")
        self.assertEqual(sum("warning" in l for l in short), 3)


class Orient(unittest.TestCase):
    def test_make_orient_runs_lanes_status_and_shows_its_lines(self) -> None:
        calls: list[list[str]] = []

        def fake(cmd: list[str], timeout: int) -> tuple[int, str, str]:
            calls.append(cmd)
            return 0, "Lanes (from the PRs' Lane lines):\n  p: X-1 open #9\n", ""

        with mock.patch.object(orient, "run", side_effect=fake):
            out = orient.lane_lines()
        self.assertEqual(calls, [[sys.executable, str(ROOT / "factory/agent/lanes.py"), "status"]])
        self.assertEqual(out, ["Lanes (from the PRs' Lane lines):", "  p: X-1 open #9"])

    def test_a_failure_is_one_line(self) -> None:
        with mock.patch.object(orient, "run", return_value=(2, "", "lanes: boom")):
            self.assertEqual(orient.lane_lines(), ["Lanes: not read (lanes: boom); run lanes.py status"])

    def test_report_reads_the_prs_once_and_shows_the_warnings(self) -> None:
        prs = [pr(9, "Lane X-1 of p", draft=True)]
        with (
            mock.patch.object(lanes.project_idle, "open_pages", return_value={"p": "# P\n\nStatus: active\n"}),
            mock.patch.object(lanes, "running_sessions", return_value={}),
            mock.patch.object(lanes.events, "read", return_value=iter([])),
        ):
            out = lanes.report(prs=prs)
        self.assertEqual(
            out,
            [
                "Lanes (from the PRs' Lane lines):",
                "  p: X-1 open #9",
                "  warning: p has 1 open lane(s) and no Lead line; make takeover PROJECT=p",
                '  warning: p X-1 is open with no ETA; make note PROJECT=p LANE="X-1" ETA=HH:MM',
            ],
        )
        self.assertEqual(lanes.read_prs(1, "", "x\noffline"), "gh pr list failed: offline")


class PullRequests(unittest.TestCase):
    def fake(self, by_state: dict[str, list[dict[str, Any]]], code: int = 0) -> Any:
        self.calls: list[list[str]] = []

        def run(cmd: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
            self.calls.append(cmd)
            state = cmd[cmd.index("--state") + 1]
            return subprocess.CompletedProcess(cmd, code, json.dumps(by_state[state]), "offline")

        return run

    def test_open_and_merged_are_read_apart(self) -> None:
        old_open = pr(5, "Lane P-L1 of process-reset")
        merged = pr(9, "Lane P-L2 of process-reset", "MERGED", merged=NOW.isoformat())
        found = lanes.pull_requests(self.fake({"open": [old_open], "merged": [merged]}))
        self.assertEqual(found, [old_open, merged])
        states = [c[c.index("--state") + 1] for c in self.calls]
        limits = [c[c.index("--limit") + 1] for c in self.calls]
        self.assertEqual(states, ["open", "merged"])
        self.assertEqual(limits, [str(lanes.OPEN_LIMIT), str(lanes.MERGED_LIMIT)])
        self.assertEqual(lanes.limit_notes(found), [])

    def test_a_full_list_says_so(self) -> None:
        many = [pr(n, "x", "MERGED") for n in range(lanes.MERGED_LIMIT)]
        found = lanes.pull_requests(self.fake({"open": [], "merged": many}))
        note = f"Lanes: only the newest {lanes.MERGED_LIMIT} merged PRs were read; older merged lanes are not shown"
        self.assertEqual(lanes.limit_notes(found), [note])
        out = lanes.status_lines(lanes.Snapshot({"process-reset": PAGE}, found, [], {}, NOW))
        self.assertEqual(out[1], note)

    def test_a_failed_call_is_a_message(self) -> None:
        self.assertEqual(lanes.pull_requests(self.fake({"open": []}, code=1)), "gh pr list failed: offline")


class Takeover(Repo):
    def git_worktree(self) -> None:
        git = ["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.root)], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        tree = self.root / "wt"
        subprocess.run([*git, "worktree", "add", "-q", "-b", "agent/claude/x", str(tree)], check=True)
        (tree / "wiki/projects").mkdir(parents=True)
        (tree / "wiki/projects/process-reset.md").write_text(PAGE, encoding="utf-8")
        self.tree = tree

    def test_in_a_worktree_the_line_moves_the_event_is_logged_and_next_and_open_prs_print(self) -> None:
        self.git_worktree()
        prs = [pr(7, "Lane P-L7 of process-reset", draft=True), pr(8, "Lane P-L8 of slim-down")]
        out = lanes.takeover(lanes.Takeover("process-reset", "hart-a7", NOW), self.tree, prs)
        text = (self.tree / "wiki/projects/process-reset.md").read_text(encoding="utf-8")
        self.assertIn("Status: active\nLead: hart-a7, since 2026-12-05 20:00\n\nGoal", text)
        self.assertEqual(out[0], "process-reset: lead hart-a7 since 2026-12-05 20:00 (was hart-43)")
        self.assertIn("## Next (hand-off, 2026-12-05 18:00)", out)
        self.assertIn("1. Land P-L16.", out)
        self.assertIn(
            "  no session id logged: orient finds the lead by the name hart-a7 only, so a /rename reads as gone", out
        )
        self.assertNotIn("- not this one", out)
        self.assertEqual(out[-2:], ["Open lane PRs (1):", "  P-L7 open #7"])
        logged = self.logged()
        self.assertEqual(
            [(e["kind"], e["project"], e["name"], e["previous"]) for e in logged],
            [("coordinator", "process-reset", "hart-a7", "hart-43")],
        )
        self.assertNotIn("session", logged[0])

    def test_a_takeover_logs_the_session_id_and_the_lead_line_stays_plain(self) -> None:
        self.git_worktree()
        out = lanes.takeover(lanes.Takeover("process-reset", "hart-a7", NOW, "sid-a7"), self.tree, [])
        self.assertFalse([line for line in out if "no session id" in line])
        self.assertEqual(self.logged()[0]["session"], "sid-a7")
        text = (self.tree / "wiki/projects/process-reset.md").read_text(encoding="utf-8")
        self.assertIn("\nLead: hart-a7, since 2026-12-05 20:00\n", text)
        found = lanes.coordinator("process-reset", text, lanes.coordinator_events())
        self.assertEqual((found.name, found.source, found.session), ("hart-a7", "event", "sid-a7"))

    def test_the_main_checkout_keeps_its_page_logs_the_event_and_starts_the_job_that_ships_the_line(self) -> None:
        self.git_worktree()
        shipped: list[tuple[str, str, datetime]] = []

        def ship(slug: str, name: str, when: datetime) -> str:
            self.assertEqual(len(self.logged()), 1)
            shipped.append((slug, name, when))
            return "  page line: log /x.log"

        out = lanes.takeover(
            lanes.Takeover("process-reset", "hart-a7", NOW), self.root, "gh pr list failed: offline", ship
        )
        self.assertEqual((self.root / "wiki/projects/process-reset.md").read_text(encoding="utf-8"), PAGE)
        self.assertEqual(shipped, [("process-reset", "hart-a7", NOW)])
        self.assertEqual(out[1], "  page line: log /x.log")
        self.assertEqual(out[-1], "Open lane PRs: not read (gh pr list failed: offline)")

    def test_in_a_worktree_no_job_starts(self) -> None:
        self.git_worktree()
        lanes.takeover(
            lanes.Takeover("process-reset", "hart-a7", NOW), self.tree, [], ship=mock.Mock(side_effect=AssertionError)
        )

    def test_a_job_that_cannot_start_is_an_error_after_the_event(self) -> None:
        self.git_worktree()
        with self.assertRaisesRegex(lanes.LaneError, "did not start"):
            lanes.takeover(
                lanes.Takeover("process-reset", "hart-a7", NOW), self.root, [], ship=mock.Mock(side_effect=OSError("x"))
            )
        self.assertEqual(len(self.logged()), 1)

    def test_a_takeover_from_the_main_checkout_holds_past_two_weeks(self) -> None:
        self.git_worktree()
        lanes.takeover(lanes.Takeover("process-reset", "hart-a7", NOW), self.root, [], ship=lambda *_: "")
        later = NOW + timedelta(days=20)
        self.assertEqual(lanes.coordinator("process-reset", PAGE, lanes.coordinator_events()).name, "hart-a7")
        out = lanes.takeover(lanes.Takeover("process-reset", "hart-b2", later), self.tree, [])
        self.assertTrue(out[0].endswith("(was hart-a7)"), out[0])

    def test_a_page_that_is_not_active_is_refused_and_nothing_changes(self) -> None:
        self.git_worktree()
        (self.tree / "wiki/projects/slim-down.md").write_text("# Slim\n\nStatus: done\n", encoding="utf-8")
        with self.assertRaises(lanes.LaneError):
            lanes.takeover(lanes.Takeover("slim-down", "hart-a7", NOW), self.tree, [])
        self.assertEqual(
            (self.tree / "wiki/projects/slim-down.md").read_text(encoding="utf-8"), "# Slim\n\nStatus: done\n"
        )
        self.assertFalse(self.events.exists())

    def test_an_event_that_cannot_be_logged_leaves_the_page(self) -> None:
        self.git_worktree()
        with mock.patch.object(lanes.events, "append", side_effect=OSError("disk full")):
            with self.assertRaises(lanes.LaneError):
                lanes.takeover(lanes.Takeover("process-reset", "hart-a7", NOW), self.tree, [])
        self.assertEqual((self.tree / "wiki/projects/process-reset.md").read_text(encoding="utf-8"), PAGE)

    def test_a_name_with_a_comma_or_a_newline_is_refused(self) -> None:
        self.git_worktree()
        for name in ("a, b", "hart-1\nStatus: done", " "):
            with self.assertRaises(lanes.LaneError):
                lanes.takeover(lanes.Takeover("process-reset", name, NOW), self.tree, [])
        self.assertEqual((self.tree / "wiki/projects/process-reset.md").read_text(encoding="utf-8"), PAGE)
        self.assertFalse(self.events.exists())

    def test_the_line_is_added_under_status_or_replaces_a_malformed_one(self) -> None:
        when = NOW
        self.assertEqual(
            lanes.set_coordinator_line("# P\n\nStatus: active\n\nText\n", "hart-1", when),
            "# P\n\nStatus: active\nLead: hart-1, since 2026-12-05 20:00\n\nText\n",
        )
        self.assertEqual(
            lanes.set_coordinator_line("# P\n\nStatus: active\nLead: hart-0\n", "hart-1", when),
            "# P\n\nStatus: active\nLead: hart-1, since 2026-12-05 20:00\n",
        )
        for old in (
            "Lead: hart-0, since 2026-12-01 10:00",
            "Lead: hart-0, since 2026-12-01 10:00\nLead: hart-2, since 2026-12-02 10:00",
            "Lead: hart-2\nLead: hart-0, since 2026-12-01 10:00\nClaimed: b, /x, since 2026-12-01 10:00",
        ):
            if "Claimed" in old:
                want = "# P\n\nStatus: active\nLead: hart-1, since 2026-12-05 20:00\n"
                want += "Claimed: b, /x, since 2026-12-01 10:00\n\nText\n"
                self.assertEqual(
                    lanes.set_coordinator_line(f"# P\n\nStatus: active\n{old}\n\nText\n", "hart-1", when), want
                )
                continue
            self.assertEqual(
                lanes.set_coordinator_line(f"# P\n\nStatus: active\n{old}\n\nText\n", "hart-1", when),
                "# P\n\nStatus: active\nLead: hart-1, since 2026-12-05 20:00\n\nText\n",
                "a takeover writes its Lead line in place of the old one",
            )
        with self.assertRaises(lanes.LaneError):
            lanes.set_coordinator_line("# P\n", "hart-1", when)


class Etas(Repo):
    def test_one_note_per_lane(self) -> None:
        self.assertEqual(
            lanes.post_etas("process-reset", ["P-L1", "P-L2"], "23:30"),
            ["process-reset P-L1: ETA 23:30", "process-reset P-L2: ETA 23:30"],
        )
        self.assertEqual(
            [(e["kind"], e["lane"], e["eta"]) for e in self.logged()],
            [("note", "P-L1", "23:30"), ("note", "P-L2", "23:30")],
        )

    def test_a_note_with_several_lanes_posts_one_eta_each(self) -> None:
        got = lanes.post_note(lanes.Note("", "process-reset", "P-L1 P-L2", "23:30"))
        self.assertEqual(got, ["process-reset P-L1: ETA 23:30", "process-reset P-L2: ETA 23:30"])
        for note in (("", "process-reset", "P-L1 P-L2"), ("words", "process-reset", "P-L1 P-L2", "23:30")):
            self.assertRaises(lanes.LaneError, lanes.post_note, lanes.Note(*note))
        self.assertEqual(len(self.logged()), 2)

    def test_prio_is_logged_as_a_number_for_one_lane(self) -> None:
        got = lanes.post_note(lanes.Note("", "process-reset", "P-L1", "", "", "", "", "2"))
        self.assertEqual(got, ["noted process-reset P-L1: PRIO 2"])
        self.assertEqual([(e["lane"], e["prio"]) for e in self.logged()], [("P-L1", 2)])
        for note in (("", "process-reset", "P-L1", "", "", "", "", "first"), ("", "process-reset", "", "", "", "", "", "1")):
            self.assertRaises(lanes.LaneError, lanes.post_note, lanes.Note(*note))

    def test_a_bad_eta_or_lane_writes_nothing(self) -> None:
        bad = ("soon", "25:99", "2360", "Foo 14:00", "2026-02-30 08:00", "2026-12-06 24:00")
        for lanes_given, eta in [([], "23:30"), (["P L1;x"], "23:30"), *((["P-L1"], b) for b in bad)]:
            with self.assertRaises(lanes.LaneError):
                lanes.post_etas("process-reset", lanes_given, eta)
        self.assertFalse(self.events.exists())
        for eta in ("2330", "Thu 14:00", "thursday 9:05", "2026-12-06 08:15"):
            lanes.post_etas("process-reset", ["P-L1"], eta)


if __name__ == "__main__":
    unittest.main()
