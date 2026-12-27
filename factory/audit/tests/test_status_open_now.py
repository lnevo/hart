from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/status", "factory/agent", "factory/audit/tests")
import job_lanes  # noqa: E402
import lane_waits  # noqa: E402
import unowned  # noqa: E402
import work  # noqa: E402
import work_check  # noqa: E402
from test_status_job_lanes import job  # noqa: E402

TZ = timezone(timedelta(hours=-5))


def lane(lid: str, status: str, **fields: Any) -> dict[str, Any]:
    return {"id": lid, "status": status, "what": "", "text": "", "prs": [], "blocker": "", "updated": "", **fields}


def rollup(word: str) -> list[dict[str, Any]]:
    if word == "PENDING":
        return [{"__typename": "CheckRun", "name": "check", "status": "IN_PROGRESS"}]
    return [{"__typename": "CheckRun", "name": "check", "status": "COMPLETED", "conclusion": word}]


def open_pr(number: int, word: str, branch: str = "") -> dict[str, Any]:
    return {
        "number": number,
        "title": f"PR {number}",
        "state": "OPEN",
        "headRefName": branch or f"agent/claude/b{number}",
        "createdAt": "2026-12-09T05:00:00Z",
        "url": f"https://example.invalid/pull/{number}",
        "statusCheckRollup": rollup(word) if word else [],
    }


class WaitsOn(unittest.TestCase):
    def waits(self, ln: dict[str, Any], checks: dict[int, str] | None = None) -> str:
        return lane_waits.waits_on(ln, checks or {})

    def test_blocked_waits_on_its_blocker(self) -> None:
        self.assertEqual(self.waits(lane("a", "blocked", blocker="owner picks the colour")), "owner picks the colour")
        self.assertEqual(self.waits(lane("a", "blocked")), "blocked")

    def test_running_is_the_agent_with_its_latest_note(self) -> None:
        self.assertEqual(self.waits(lane("a", "running")), "agent working")
        self.assertEqual(self.waits(lane("a", "running", text="tests pass")), "agent working: tests pass")
        self.assertEqual(self.waits(lane("a", "running", what="Fix it", text="Fix it")), "agent working")

    def test_queued_remote_and_ci_name_their_step(self) -> None:
        self.assertEqual(self.waits(lane("a", "queued")), "not started")
        self.assertEqual(self.waits(lane("a", "remote")), "remote run")
        self.assertEqual(self.waits(lane("a", "ci")), "CI check")

    def test_review_reads_its_open_prs_check(self) -> None:
        ln = lane("a", "review", prs=[5, 6])
        self.assertEqual(self.waits(ln), "review")
        self.assertEqual(self.waits(ln, {6: "pass"}), "landing / merge queue")
        self.assertEqual(self.waits(ln, {5: "pass", 6: "pending"}), "CI check")
        self.assertEqual(self.waits(ln, {6: ""}), "CI check")
        self.assertEqual(self.waits(ln, {5: "pass", 6: "fail"}), "CI check failed")

    def test_a_running_lane_with_a_blocker_says_it(self) -> None:
        self.assertEqual(self.waits(lane("a", "running", text="tests pass", blocker="lost")), "lost")
        self.assertEqual(self.waits(lane("a", "running", blocker="")), "agent working")

    def test_a_lane_that_is_not_open_waits_on_nothing(self) -> None:
        for status in ("merged", "done", "failed", "closed", "paused"):
            self.assertEqual(self.waits(lane("a", status, blocker="x")), "", status)

    def test_every_open_state_has_a_waits_text(self) -> None:
        for status in unowned.OPEN:
            self.assertTrue(self.waits(lane("a", status)), status)


class LaneOrder(unittest.TestCase):
    def test_open_lanes_come_first_then_the_rest_newest_first(self) -> None:
        lanes = [
            lane("m1", "merged", updated="2026-12-09T01:00:00-05:00"),
            lane("r1", "review", started="2026-12-09T00:10:00-05:00"),
            lane("d1", "done", updated="2026-12-09T03:00:00-05:00"),
            lane("c1", "closed"),
            lane("q1", "queued"),
            lane("m2", "merged", updated="2026-12-09T07:00:00Z"),
        ]
        got = [ln["id"] for ln in lane_waits.lane_order(lanes)]
        self.assertEqual(got, ["r1", "q1", "d1", "m2", "m1", "c1"])

    def test_build_writes_waits_and_the_order_into_work_json(self) -> None:
        def ended(lid: str, minute: int) -> dict[str, Any]:
            return job(lid, lid, project="p", state="merged", ended=f"2026-12-09T00:{minute:02}:00-05:00")

        jobs = [
            job("L1", "L1", project="p", state="review", pr=1),
            ended("L2", 1),
            job("L3", "L3", project="p", title="writing tests", started="2026-12-26T09:02:00-05:00"),
            ended("L4", 3),
        ]
        prs = [open_pr(1, "SUCCESS", "agent/claude/b1")]
        page = "# P\n\nStatus: active\n\n| Lane | What |\n|---|---|\n| L3 | Tests. |\n"
        logs = work.Logs([], prs, {"p": page}, [], jobs=job_lanes.Jobs(jobs))
        d = work.build(logs, datetime(2026, 12, 9, 1, 0, tzinfo=TZ))
        p = next(x for x in d["projects"] if x["id"] == "p")
        got = [(ln["id"], ln["status"], ln["waits"]) for ln in p["lanes"]]
        self.assertEqual(
            got,
            [
                ("L1", "review", "landing / merge queue"),
                ("L3", "running", "agent working: writing tests"),
                ("L4", "merged", ""),
                ("L2", "merged", ""),
            ],
        )


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Page(unittest.TestCase):
    def run_js(self, expr: str) -> Any:
        js = (ROOT / "factory/status/site/work/projects.js").read_text()
        script = (
            "global.window={};global.Portal={esc:s=>String(s).replace(/</g,'&lt;'),short:String,hm:String,"
            "ms:Date.parse,when:String,REPO:'',out:()=>''};" + js + f";console.log(JSON.stringify({expr}))"
        )
        return json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)

    def test_the_page_keeps_the_open_set_work_py_uses(self) -> None:
        self.assertEqual(self.run_js("window.Work.OPEN"), list(unowned.OPEN))

    def test_the_page_keeps_the_no_eta_projects_work_check_uses(self) -> None:
        self.assertEqual(self.run_js("window.Work.NO_ETA"), list(work_check.NO_ETA_PROJECTS))

    def test_a_failed_check_shows_in_the_warning_colour(self) -> None:
        p = {"id": "p", "lanes": [lane("L1", "review", prs=[7], waits=lane_waits.CI_FAILED)]}
        html = self.run_js(f"window.Work.openTable({json.dumps(p)},'')")
        self.assertIn(f'<td class="warn-t">{lane_waits.CI_FAILED}</td>', html)

    def test_a_running_lane_with_a_blocker_shows_in_the_warning_colour(self) -> None:
        lanes = [
            lane("a", "running", blocker="job lost", waits="job lost"),
            lane("b", "running", waits="agent working"),
        ]
        html = self.run_js(f"window.Work.openTable({json.dumps({'id': 'p', 'lanes': lanes})},'')")
        self.assertIn('<td class="warn-t">job lost</td>', html)
        self.assertIn("<td>agent working</td>", html)

    def test_the_panel_lists_open_lanes_with_what_they_wait_on(self) -> None:
        p = {
            "id": "p",
            "lanes": [
                lane("L1", "review", what="Fix <it>", prs=[7], waits="CI check", updated="2026-12-09T00:30:00-05:00"),
                lane("L2", "merged", what="Old", waits=""),
                lane("L3", "blocked", waits="owner", blocker="owner"),
            ],
        }
        html = self.run_js(f"window.Work.openTable({json.dumps(p)},'2026-12-09T01:00:00-05:00')")
        self.assertEqual(html.count("<tr>"), 3)
        self.assertIn("Fix &lt;it>", html)
        self.assertIn("#7", html)
        self.assertIn("CI check", html)
        self.assertIn("30 min ago", html)
        self.assertIn('<td class="warn-t">owner</td>', html)
        self.assertNotIn("Old", html)

    def test_with_nothing_open_the_panel_says_so_in_one_line(self) -> None:
        p = {"id": "p", "lanes": [lane("L2", "merged")]}
        self.assertEqual(self.run_js(f"window.Work.openTable({json.dumps(p)},'')"), '<p class="note">Nothing open.</p>')

    def test_unowned_work_shows_no_eta_without_the_warning_colour(self) -> None:
        def line(pid: str) -> str:
            p = {"id": pid, "status": "running", "timeline": [], "lanes": [lane("a", "running")], "eta_at": ""}
            return str(self.run_js(f"window.Work.statusLine({json.dumps(p)},'2026-12-09T01:00:00-05:00')"))

        self.assertIn("no ETA logged", line("unowned"))
        self.assertNotIn("warn-t", line("unowned"))
        self.assertIn('<span class="warn-t">no ETA logged</span>', line("other"))


if __name__ == "__main__":
    unittest.main()
