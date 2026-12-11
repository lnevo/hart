"""Lane F6 of wiki/projects/process-followups.md: make ready files page-only and takeover PRs under lane P0."""

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import agent_outcomes as ao  # noqa: E402
import lanes  # noqa: E402
import ready_text as RT  # noqa: E402

ATTR = RT.Attribution(commit=(), pr=("attribution line",))
PAGE = "wiki/projects/process-followups.md"
TAKEOVER = "agent/claude/takeover-process-followups-20261211-084536"


def body_of(body: str, touched: list[str], branch: str = "agent/claude/pf-f6", before: str = "") -> str:
    req = RT.Request(("x",), "msg", body=body, lane_line=RT.page_lane_line(touched, branch))
    return RT.pr_body(req, "full", ATTR, before=before)


def pr(number: int, body: str, merged: str) -> dict[str, object]:
    return {"number": number, "body": body, "mergedAt": merged, "closedAt": merged, "state": "MERGED"}


class PageLaneLine(unittest.TestCase):
    def test_a_page_only_pr_gets_the_p0_line(self) -> None:
        got = body_of("Record F6 as done.", [PAGE])
        self.assertTrue(got.startswith(f"Lane P0 of {PAGE}\n\nRecord F6 as done."), got)

    def test_the_p0_line_names_a_lane_and_page_lanes_py_reads(self) -> None:
        self.assertTrue(re.fullmatch(lanes.ID, RT.PAGE_LANE))
        self.assertEqual(lanes.pr_lane({"body": body_of("x", [PAGE])}), ("process-followups", "P0"))

    def test_a_takeover_pr_gets_the_p0_line(self) -> None:
        got = body_of("Takeover of the lead.", ["wiki/projects/process-followups.md", "other.txt"], TAKEOVER)
        self.assertTrue(got.startswith(f"Lane P0 of {PAGE}\n\n"), got)

    def test_a_pr_with_other_files_gets_no_lane_line(self) -> None:
        for touched in ([PAGE, "factory/agent/ready.py"], ["factory/agent/ready.py"], [PAGE, "wiki/projects/x.md"]):
            with self.subTest(touched=touched):
                self.assertTrue(body_of("Plain body.", touched).startswith("Plain body."))

    def test_a_body_that_starts_with_a_lane_line_is_kept(self) -> None:
        for first in ("Lane F6 of wiki/projects/process-followups.md", "Lane: U-2078 of unowned"):
            with self.subTest(first=first):
                self.assertTrue(body_of(f"{first}\n\nbody", [PAGE]).startswith(first + "\n"))
        own = f"Lane Takeover-20261211084536 of {PAGE}: a takes over as lead."
        self.assertTrue(body_of(own, [PAGE], TAKEOVER).startswith(own))

    def test_prose_that_starts_with_lane_still_gets_the_line(self) -> None:
        self.assertTrue(body_of("Lane-based rows move.", [PAGE]).startswith("Lane P0 of "))

    def test_an_update_to_an_open_pr_keeps_its_first_line(self) -> None:
        got = body_of("New text.", [PAGE], before="Old first line\n\n## Update x\n\n")
        self.assertTrue(got.startswith("Old first line\n"))
        self.assertNotIn("Lane P0", got)


class PageLaneOutcomes(unittest.TestCase):
    def test_two_projects_p0_prs_are_not_a_reland(self) -> None:
        prs = [
            pr(1, "Lane P0 of wiki/projects/repo-trim.md", "2026-12-03T10:00:00Z"),
            {**pr(2, "Lane P0 of wiki/projects/ux-content.md", ""), "closedAt": "2026-12-04T10:00:00Z"},
            pr(3, "Lane P0 of wiki/projects/multi-lead.md", "2026-12-05T10:00:00Z"),
        ]
        lines = ao.timeline([(ao.lane_key_of(p["body"]), p) for p in prs], ao.Reverts({}, set()))
        self.assertEqual(len(lines), 3)
        self.assertEqual(ao.relanded_prs(lines), [])

    def test_one_projects_p0_prs_still_are(self) -> None:
        prs = [
            {**pr(1, "Lane P0 of wiki/projects/repo-trim.md", ""), "closedAt": "2026-12-03T10:00:00Z"},
            pr(2, "Lane P0 of wiki/projects/repo-trim.md", "2026-12-04T10:00:00Z"),
        ]
        lines = ao.timeline([(ao.lane_key_of(p["body"]), p) for p in prs], ao.Reverts({}, set()))
        self.assertEqual(list(lines), [("repo-trim", "p0")])
        self.assertEqual(ao.relanded_prs(lines), [2])


if __name__ == "__main__":
    unittest.main()
