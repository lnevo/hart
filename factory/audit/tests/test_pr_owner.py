"""The land-log readers and the unlanded-PR sweep (factory/agent/pr_owner.py, pr_unlanded.py; wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
hartlib.root.use("factory/audit/tests")
import job_record  # noqa: E402
import pr_owner as P  # noqa: E402
import pr_unlanded as U  # noqa: E402


def done(stdout: Any = None, code: int = 0) -> subprocess.CompletedProcess[str]:
    text = stdout if isinstance(stdout, str) else json.dumps(stdout)
    return subprocess.CompletedProcess([], code, text, "" if code == 0 else "gh failed")


class Gh:
    def __init__(self, answer: subprocess.CompletedProcess[str]) -> None:
        self.answer = answer

    def __call__(self, args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        return self.answer


PASSED = [{"name": "check", "__typename": "CheckRun", "status": "COMPLETED", "conclusion": "SUCCESS"}]
RED = [{"name": "check", "__typename": "CheckRun", "status": "COMPLETED", "conclusion": "FAILURE"}]


class Folders(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.land = self.tmp / "land"
        env = {
            "HART_LAND_LOGS": str(self.land),
        }
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)


class LandLog(Folders):
    def test_a_land_log_without_a_result_is_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        self.assertTrue(P.landing(7))

    def test_a_land_log_nobody_wrote_to_for_hours_is_not_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        old = time.time() - P.LOG_FRESH - 60
        os.utime(self.land / "7.log", (old, old))
        self.assertFalse(P.landing(7))

    def test_a_land_log_with_a_result_is_not_landing(self) -> None:
        self.land.mkdir()
        (self.land / "7.log").write_text("x")
        (self.land / "7.result").write_text("{}")
        self.assertFalse(P.landing(7))

    def test_no_log_is_not_landing(self) -> None:
        self.land.mkdir()
        self.assertFalse(P.landing(7))

    def test_a_log_pruned_between_the_two_reads_is_not_landing(self) -> None:
        self.land.mkdir()
        log = self.land / "7.log"
        log.write_text("x")
        exists = Path.exists

        def pruned(path: Path) -> bool:
            if path.suffix == ".result":
                log.unlink()
            return exists(path)

        with mock.patch.object(Path, "exists", pruned):
            self.assertFalse(P.landing(7))
        self.assertFalse(log.exists())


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


class Sweep(Folders):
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

    def test_the_starting_session_is_told_of_its_own_pr(self) -> None:
        self.assertIn("Yours and ready: #7", self.said(listed(7, PASSED), jobs=[job("me")]))

    def test_an_orphan_that_is_not_ready_says_what_it_waits_on(self) -> None:
        red = [*RED, RED[0] | {"name": "guards"}]
        self.assertIn("waits on a red check (guards)", self.said(listed(7, red)))
        self.assertIn("not finished yet", self.said(listed(7, [])))
        self.assertIn("a merge conflict", self.said(listed(7, PASSED, mergeable="CONFLICTING")))
        self.assertIn("its hold label", self.said(listed(7, PASSED, labels=[{"name": "hold"}])))
        blocked = job("gone", blocked_on={"kind": "owner", "why": "his look first"})
        self.assertIn("waits on his look first", self.said(listed(7, PASSED), jobs=[blocked]))

    def test_an_owner_question_of_the_pr_its_lane_or_its_project_keeps_it_waiting(self) -> None:
        def asked(**more: Any) -> Any:
            return [{"id": "D1", "project": "rerail", "lane": "", "card": {}} | more]

        for q in (asked(), asked(lane="w1"), asked(project="x", card={"links": ["pr:7"]})):
            self.assertIn("waits on owner question D1", self.said(listed(7, PASSED), questions=q), q)
        for q in (asked(lane="W2"), asked(project="x")):
            self.assertIn("Ready", self.said(listed(7, PASSED), questions=q), q)

    def test_a_failed_pr_list_is_one_line(self) -> None:
        self.assertIn("not read", U.sweep(8, Gh(done("", code=1)))[0])


if __name__ == "__main__":
    unittest.main()
