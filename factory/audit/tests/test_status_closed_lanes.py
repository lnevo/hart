"""A done project's unfinished lanes show as closed on the status portal (wiki/projects/ux-eight.md, U-L7)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/status", "factory/agent")
import summary  # noqa: E402
import work  # noqa: E402

DONE = "# Mast sheets\n\nStatus: done (2026-12-07)\n"
ACTIVE = "# Mast sheets\n\nStatus: active\n"


def lane_ev(minute: int, lane: str, status: str, **fields: Any) -> dict[str, Any]:
    return {
        "at": f"2026-12-07T12:{minute:02}:00-05:00",
        "kind": "lane",
        "project": "p",
        "lane": lane,
        "status": status,
        **fields,
    }


def pr(number: int, branch: str, state: str) -> dict[str, Any]:
    merged = "2026-12-07T17:30:00Z" if state == "MERGED" else None
    return {
        "number": number,
        "title": f"PR {number}",
        "state": state,
        "headRefName": branch,
        "createdAt": "2026-12-07T17:00:00Z",
        "mergedAt": merged,
        "closedAt": merged,
    }


EVS = [
    lane_ev(0, "L1", "running", branch="b1"),
    lane_ev(1, "L2", "queued"),
    lane_ev(2, "L3", "blocked"),
    lane_ev(3, "L4", "failed"),
    lane_ev(4, "L5", "done"),
    lane_ev(5, "L6", "running", branch="b6"),
    lane_ev(6, "L7", "running", branch="b7"),
    {"at": "2026-12-07T12:07:00-05:00", "kind": "note", "project": "p", "lane": "L1", "eta": "13:00"},
]
PRS = [pr(6, "b6", "MERGED"), pr(7, "b7", "OPEN")]


class ClosedLanes(unittest.TestCase):
    def states(self, pages: dict[str, str], archived: dict[str, str] | None = None) -> dict[str, str]:
        (p,) = work.build_projects(EVS, PRS, pages, archived)
        return {ln.id: ln.status for ln in p.lanes}

    def test_a_done_page_closes_every_lane_not_merged_done_failed_or_with_an_open_pr(self) -> None:
        self.assertEqual(
            self.states({"p": DONE}),
            {
                "L1": "closed",
                "L2": "closed",
                "L3": "closed",
                "L4": "failed",
                "L5": "done",
                "L6": "merged",
                "L7": "review",
            },
        )

    def test_an_archived_page_closes_them_too(self) -> None:
        self.assertEqual(self.states({}, {"p": ACTIVE})["L1"], "closed")

    def test_an_active_page_keeps_its_lanes_as_the_events_and_prs_say(self) -> None:
        self.assertEqual(
            self.states({"p": ACTIVE}),
            {
                "L1": "running",
                "L2": "queued",
                "L3": "blocked",
                "L4": "failed",
                "L5": "done",
                "L6": "merged",
                "L7": "review",
            },
        )

    def test_a_closed_lane_keeps_no_eta_or_blocker_and_the_events_stay(self) -> None:
        (p,) = work.build_projects(EVS, PRS, {"p": DONE})
        l1 = next(ln for ln in p.lanes if ln.id == "L1")
        self.assertEqual((l1.eta, l1.eta_at, l1.blocker), ("", "", ""))
        self.assertEqual(len(p.timeline), len(EVS), "the timeline keeps every event")

    def test_the_summary_orders_closed_after_done(self) -> None:
        self.assertGreater(summary.state_order("closed"), summary.state_order("done"))
        self.assertLess(summary.state_order("closed"), summary.state_order("unknown-state"))


@unittest.skipUnless(shutil.which("node"), "node not installed")
class ClosedOnThePage(unittest.TestCase):
    def test_a_closed_lane_is_neither_open_nor_done_and_has_its_own_pill(self) -> None:
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        p = {
            "status": "done",
            "ended": "2026-12-07T14:00:00-05:00",
            "eta_at": "",
            "timeline": [{"at": "2026-12-07T12:00:00-05:00", "kind": "lane"}],
            "lanes": [{"id": "A", "status": "merged", "eta_at": ""}, {"id": "B", "status": "closed", "eta_at": ""}],
        }
        script = (
            "global.window={};global.Portal={esc:String,short:String,hm:String,ms:Date.parse,when:String,REPO:'',out:()=>''};"
            + js
            + f";const s=window.Work.runSummary({json.dumps(p)},'2026-12-07T15:00:00-05:00');"
            "console.log(JSON.stringify([s.open,s.done,s.lanes,window.Work.pill('closed')]))"
        )
        got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, [0, 1, 2, '<span class="pill closed">closed</span>'])


class LaneIds(unittest.TestCase):
    def test_a_lane_id_with_no_hyphen_links_its_pr_and_a_removed_worktree_waits_on_it(self) -> None:
        evs = [
            {"at": "2026-12-07T12:00:00-05:00", "kind": "note", "project": "p", "lane": "G7", "text": "build started"},
            {
                "at": "2026-12-07T12:30:00-05:00",
                "kind": "worktree",
                "branch": "agent/claude/g7",
                "text": "removed wf_1",
                "status": "done",
            },
        ]
        prs = [
            {**pr(7, "agent/claude/g7", "OPEN"), "body": "Lane G7 of wiki/projects/p.md\n\nBody"},
            {**pr(8, "agent/claude/x", "MERGED"), "body": "Lane G6b of wiki/projects/p.md"},
        ]
        (p,) = work.build_projects(evs, prs, {"p": ACTIVE})
        got = {ln.id: (ln.status, ln.prs) for ln in p.lanes}
        self.assertEqual(got, {"G7": ("review", [7]), "G6b": ("merged", [8])})


if __name__ == "__main__":
    unittest.main()
