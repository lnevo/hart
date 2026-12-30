"""The unlanded-PR sweep (factory/agent/pr_owner.py, pr_unlanded.py; wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import job_record  # noqa: E402
import pr_unlanded as U  # noqa: E402

PASSED = [{"name": "check", "__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS"}]


def listed(number: int, rollup: list[dict[str, str]], branch: str = "", **more: Any) -> dict[str, Any]:
    return {
        "number": number,
        "title": f"t{number}",
        "headRefName": branch or f"agent/claude/t{number}",
        "statusCheckRollup": rollup,
        "mergeable": "MERGEABLE",
        "labels": [],
        "body": "Lane: W1 of rerail",
    } | more


def known(**more: Any) -> U.Facts:
    return U.Facts(frozenset({"live"}), frozenset({"me"}), [], [], [])._replace(**more)


def job(session: str, **more: Any) -> dict[str, Any]:
    return job_record.BLANK | {"id": "a", "state": "review", "pr": 7, "who": {"session": session}} | more


class Sweep(unittest.TestCase):
    def setUp(self) -> None:
        self.land = Path(self.enterContext(tempfile.TemporaryDirectory())) / "land"
        self.enterContext(mock.patch.dict(os.environ, {"HART_LAND_LOGS": str(self.land)}))

    def said(self, pr: dict[str, Any], **more: Any) -> str:
        return "\n".join(U.lines([pr], known(**more))[1:])

    def test_an_orphan_with_a_passed_check_is_ready_with_its_command(self) -> None:
        ready = "  Ready and nobody is landing it: #7 t7: make land PR=7"
        self.assertEqual(ready, self.said(listed(7, PASSED, isDraft=True)))
        self.assertEqual(ready, self.said(listed(7, PASSED), jobs=[job("gone")]))

    def test_landing_armed_fork_or_non_agent_prs_are_not_listed(self) -> None:
        self.land.mkdir()
        (self.land / "3.log").write_text("x")
        armed = listed(4, PASSED, autoMergeRequest={"mergeMethod": "MERGE"})
        fork = listed(5, PASSED, isCrossRepository=True)
        self.assertEqual([], U.lines([listed(3, PASSED), armed, fork, listed(6, PASSED, "dependabot/x")], known()))

    def test_a_pr_of_another_live_session_is_not_listed(self) -> None:
        self.assertEqual("", self.said(listed(7, PASSED), jobs=[job("live")]))
        lead = job_record.Lead("rerail", "Lead", "2026-12-09T17:00:00-05:00", "live")
        self.assertEqual("", self.said(listed(7, PASSED), leads=[lead]))
        self.assertIn("Ready and nobody", self.said(listed(7, PASSED), leads=[lead._replace(session="gone")]))

    def test_an_owner_question_of_the_pr_its_lane_or_its_project_keeps_it_waiting(self) -> None:
        def asked(**more: Any) -> Any:
            return [{"id": "D1", "project": "rerail", "lane": "", "card": {}} | more]

        for q in (asked(), asked(lane="w1"), asked(project="x", card={"links": ["pr:7"]})):
            self.assertIn("waits on owner question D1", self.said(listed(7, PASSED), questions=q), q)
        for q in (asked(lane="W2"), asked(project="x")):
            self.assertIn("Ready", self.said(listed(7, PASSED), questions=q), q)


if __name__ == "__main__":
    unittest.main()
