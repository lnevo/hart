from __future__ import annotations

import shutil
import unittest

from test_workflows import LaneCase

from test_workflows_lane_findings import FINDING, RISKY, verdict


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneRounds(LaneCase):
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
