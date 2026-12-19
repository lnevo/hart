"""The lane workflow's review-round limit (lane L8 of wiki/projects/factory-features.md)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_workflows import FLOWS, HARNESS

from test_workflows_lane_findings import FINDING, RISKY, verdict


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneRounds(unittest.TestCase):
    def run_lane(self, answers: dict, lane: dict) -> dict:
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / "lane.js"), json.dumps(answers), json.dumps({"lanes": [lane]})],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def test_round_three_with_findings_stops_for_the_owner(self) -> None:
        out = self.run_lane({"review": {"findings": [FINDING]}, "verify": verdict("CONFIRMED")}, {**RISKY, "rounds": 2})
        got = out["result"][0]
        self.assertFalse(got["ready"])
        self.assertEqual("round limit: owner decides", got["stop"])
        self.assertTrue(got["ask"]["options"].startswith("Accept the residual findings and land|"))
        self.assertFalse([c for c in out["calls"] if c["label"].startswith(("fix", "re-review"))])

    def test_round_two_still_fixes(self) -> None:
        out = self.run_lane({"review": {"findings": [FINDING]}, "verify": verdict("CONFIRMED")}, {**RISKY, "rounds": 1})
        self.assertTrue([c for c in out["calls"] if c["label"].startswith("fix")])
        self.assertNotEqual("round limit: owner decides", out["result"][0].get("stop"))
