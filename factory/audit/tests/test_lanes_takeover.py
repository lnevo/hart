from __future__ import annotations


import json
import sys
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import job_record  # noqa: E402
import lanes  # noqa: E402
import lead_takeover  # noqa: E402
from job_record import JobError, Lead, end_leads, leads
from test_lanes import LEAD, NOW, Repo, job, pr  # noqa: E402

NEW = Lead("process-reset", "hart-a7", NOW.isoformat())


class Takeover(Repo):
    def test_the_lead_is_recorded_and_next_and_open_prs_print(self) -> None:
        lanes.takeover(LEAD, self.root, [])
        prs = [pr(7, "Lane P-L7 of process-reset", draft=True), pr(8, "Lane P-L8 of slim-down")]
        out = lanes.takeover(NEW, self.root, prs)
        self.assertEqual(out[0], "process-reset: lead hart-a7 since 2026-12-05 20:00 (was hart-43)")
        self.assertIn("## Next (hand-off, 2026-12-05 18:00)", out)
        self.assertIn("1. Land P-L16.", out)
        self.assertIn(
            "  no session id: orient finds the lead by the name hart-a7 only, so a /rename reads as gone", out
        )
        self.assertNotIn("- not this one", out)
        self.assertEqual(out[-2:], ["Open lane PRs (1):", "  P-L7 open #7"])
        self.assertEqual(leads(), [NEW])

    def test_a_part_has_its_own_lead_and_an_older_takeover_displaces_no_newer_one(self) -> None:
        rules, data = NEW._replace(part="rules, tests", session="sid-a7"), NEW._replace(name="hart-b2", part="data")
        for lead in (rules, data):
            out = lanes.takeover(lead, self.root, [])
        self.assertEqual(out[0], "process-reset (data): lead hart-b2 since 2026-12-05 20:00 (was nobody)")
        with self.assertRaises(JobError):
            lanes.takeover(LEAD._replace(part="data"), self.root, [])
        self.assertEqual(sorted(leads()), sorted([rules, data]))
        self.assertEqual(job_record.records(), ([], []))
        end_leads("process-reset")
        self.assertEqual(leads(), [])

    def test_the_open_prs_come_from_the_records_when_github_is_not_read(self) -> None:
        self.jobs.mkdir()
        for row in (job("P-L1", pr=7, state="review"), job("p-l2"), job("P-L3", pr=8, state="review", project="x")):
            (self.jobs / f"{row['id']}.json").write_text(json.dumps(row))
        with mock.patch.object(lead_takeover.github_prs, "latest", return_value=None):
            out = lanes.takeover(NEW, self.root)
        self.assertEqual(
            out[-2:], ["Open lane PRs (1) (GitHub not read; from the job records):", "  P-L1 in review #7"]
        )

    def test_a_blocked_lane_is_listed_only_for_the_prs_still_open(self) -> None:
        self.jobs.mkdir()
        stuck = {"blocked_on": {"kind": "ci", "why": "red"}}
        for row in (
            job("P-L1", id="a", pr=5, state="merged", ended=NOW.isoformat()),
            job("P-L1", id="b", **stuck),
            job("P-L2", id="c", pr=6, state="merged", ended=NOW.isoformat()),
            job("P-L2", id="d", pr=7, state="review", **stuck),
        ):
            (self.jobs / f"{row['id']}.json").write_text(json.dumps(row))
        prs = [
            pr(5, "Lane P-L1 of process-reset", "MERGED", merged=NOW.isoformat()),
            pr(6, "Lane P-L2 of process-reset", "MERGED", merged=NOW.isoformat()),
            pr(7, "Lane P-L2 of process-reset"),
        ]
        for found in (prs, None):
            with mock.patch.object(lead_takeover.github_prs, "latest", return_value=found):
                out = lanes.takeover(NEW, self.root)
            self.assertEqual(out[-1], "  P-L2 blocked #7", out)

    def test_a_page_that_is_not_active_is_refused_and_nothing_changes(self) -> None:
        (self.root / "wiki/projects/slim-down.md").write_text("# Slim\n\nStatus: done\n", encoding="utf-8")
        with self.assertRaises(lanes.LaneError):
            lanes.takeover(NEW._replace(project="slim-down"), self.root, [])
        self.assertEqual(
            (self.root / "wiki/projects/slim-down.md").read_text(encoding="utf-8"), "# Slim\n\nStatus: done\n"
        )
        self.assertEqual(leads(), [])
