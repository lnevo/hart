"""A done project's unfinished lanes show as closed on the status portal (wiki/projects/ux-eight.md, U-L7)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/status", "factory/agent", "factory/audit/tests")
import close_rules  # noqa: E402
import summary  # noqa: E402
import work  # noqa: E402
from test_status_job_lanes import job, pr, projects  # noqa: E402

DONE = "# Mast sheets\n\nStatus: done (2026-12-07)\n"
ACTIVE = "# Mast sheets\n\nStatus: active\n"


JOBS = [
    job("l1", "L1", project="p"),
    job("l3", "L3", project="p", blocked_on={"kind": "owner", "why": "a pick"}),
    job("l5", "L5", project="p", state="ended"),
    job("l6", "L6", project="p", state="review", pr=6),
    job("l7", "L7", project="p", state="review", pr=7),
]
PRS = [pr(6, "MERGED"), pr(7)]
EVS = [{"at": "2026-12-26T09:07:00-05:00", "kind": "note", "project": "p", "lane": "L1", "eta": "13:00"}]


class ClosedLanes(unittest.TestCase):
    def states(self, pages: dict[str, str], archived: dict[str, str] | None = None) -> dict[str, str]:
        return {ln.id: ln.status for ln in projects(PRS, pages, JOBS, archived=archived)["p"].lanes}

    def test_a_done_page_closes_every_lane_not_merged_done_failed_or_with_an_open_pr(self) -> None:
        want = {"L1": "closed", "L3": "closed", "L5": "done", "L6": "merged", "L7": "review"}
        self.assertEqual(self.states({"p": DONE}), want)
        p = work.Project("p", "P", "done", "", lanes=[work.Lane("L2"), work.Lane("L4", "failed")])
        close_rules.close(p)
        self.assertEqual([ln.status for ln in p.lanes], ["closed", "failed"])

    def test_an_archived_page_closes_them_too(self) -> None:
        self.assertEqual(self.states({}, {"p": ACTIVE})["L1"], "closed")

    def test_an_active_page_keeps_its_lanes_as_the_jobs_and_prs_say(self) -> None:
        want = {"L1": "running", "L3": "blocked", "L5": "done", "L6": "merged", "L7": "review"}
        self.assertEqual(self.states({"p": ACTIVE}), want)

    def test_a_closed_lane_keeps_no_eta_or_blocker_and_the_events_stay(self) -> None:
        p = projects(PRS, {"p": DONE}, JOBS, EVS)["p"]
        closed = [(ln.eta, ln.eta_at, ln.blocker) for ln in p.lanes if ln.status == "closed"]
        self.assertEqual(closed, [("", "", "")] * 2)
        self.assertEqual(p.timeline, EVS, "the timeline keeps every event")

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


if __name__ == "__main__":
    unittest.main()
