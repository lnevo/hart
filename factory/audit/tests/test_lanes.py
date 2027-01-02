"""Tests for factory/agent/lanes.py; the design is in archive/history/wiki/projects/process-reset.md (P-L28)."""

from __future__ import annotations

import json
import os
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
import job_lanes  # noqa: E402
import job_record  # noqa: E402
import lanes  # noqa: E402
import project_pages  # noqa: E402
import proposed  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
NOW = datetime(2026, 12, 5, 20, 0).astimezone()
PAGE = """# Process reset

Status: active

Goal: x.
"""

LEAD = job_record.Lead("process-reset", "hart-43", (NOW - timedelta(minutes=40)).isoformat())


def pr(number: int, body: str) -> dict[str, Any]:
    return {"number": number, "body": body, "state": "OPEN", "isDraft": False, "mergedAt": "", "headRefName": "b"}


def job(lane: str, project: str = "process-reset", **more: Any) -> dict[str, Any]:
    at = {k: (NOW + timedelta(minutes=m)).isoformat() for k, m in (("started", -60), ("updated", -5), ("due", 60))}
    names = {"id": lane.lower(), "project": project, "lane": lane, "state": "running", "who": {"session": "s"}}
    return job_record.BLANK | names | at | more


class Repo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        (self.root / "wiki/projects").mkdir(parents=True)
        (self.root / "wiki/projects/process-reset.md").write_text(PAGE, encoding="utf-8")
        self.events = self.root / "events"
        self.jobs = self.root / "jobs"
        env = mock.patch.dict(os.environ, {"HART_EVENTS_DIR": str(self.events), "HART_JOBS_DIR": str(self.jobs)})
        env.start()
        self.addCleanup(env.stop)


class LaneLine(unittest.TestCase):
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

    def test_prose_is_no_lane_line(self) -> None:
        self.assertIsNone(proposed.pr_lane(pr(1, "Lane P-L1 of the process reset (draft of 2: x)")))
        self.assertIsNone(proposed.pr_lane(pr(1, "Lane P-L1 of the process reset")))
        self.assertIsNone(proposed.pr_lane(pr(1, "Fixes a bug.\n\nLane P-L1 of process-reset")))
        self.assertIsNone(proposed.pr_lane(pr(1, "")))


class Warnings(unittest.TestCase):
    def lines(
        self, page: str, prs: Any, evs: list[dict[str, Any]], running: Any, *rows: dict[str, Any], leads: Any = (LEAD,)
    ) -> list[str]:
        jobs = job_lanes.Jobs(list(rows), {"s"})
        return lanes.status_lines(lanes.Snapshot({"process-reset": page}, prs, evs, running, NOW, jobs, leads))

    def test_a_lead_no_longer_running(self) -> None:
        prs = [pr(3, "Lane P-L3 of process-reset")]
        out = self.lines(PAGE, prs, [], {"hart-a7": 1})
        self.assertIn(
            "  warning: process-reset's lead hart-43 is no longer running; make takeover PROJECT=process-reset",
            out,
        )
        self.assertFalse([l for l in self.lines(PAGE, prs, [], {"hart-43": 1}) if "warning" in l])
        self.assertFalse([l for l in self.lines(PAGE, prs, [], None) if "warning" in l])
        two = [LEAD._replace(part="rules"), LEAD._replace(name="hart-a7", part="data")]
        self.assertEqual(
            [l for l in self.lines(PAGE, prs, [], {"hart-a7": 1}, leads=two) if "no longer" in l],
            [
                "  warning: process-reset's lead hart-43 (rules) is no longer running; "
                'make takeover PROJECT=process-reset PART="rules"'
            ],
        )

    def test_no_lanes_says_nothing_and_a_gh_failure_says_so(self) -> None:
        self.assertEqual(self.lines(PAGE, [], [], {}), [])
        out = self.lines(PAGE, None, [], {"hart-43": 1}, job("P-L1"))
        self.assertEqual(
            out[1:],
            ["Lanes: GitHub not read; the job records as last written", "  process-reset: P-L1 running (ETA 21:00)"],
        )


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
            mock.patch.object(lanes, "own_projects", return_value={"p"}),
            mock.patch.multiple(lanes.github_prs, **github),
        ):
            return lanes.report(short)

    def test_the_session_start_calls_no_github(self) -> None:
        read = mock.Mock(side_effect=AssertionError("the session start waits for no network"))
        want = ["Lanes (from the job records):", "Lanes: GitHub not read; the job records as last written"]
        want += ["  p: X-1 running (ETA 21:00)"]
        want += ["  warning: p has 1 open lane(s) and no lead; make takeover PROJECT=p"]
        self.assertEqual(self.report(True, cached=mock.Mock(return_value=None), read=read), want)
        self.assertIn("X-9 in review #9", self.report(True, cached=lambda _: [pr(9, "Lane X-9 of p")], read=read)[1])


if __name__ == "__main__":
    unittest.main()
