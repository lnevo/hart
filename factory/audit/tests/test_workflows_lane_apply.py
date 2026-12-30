from __future__ import annotations

import shutil
import unittest

from test_workflows import LaneCase

OLD = "a" * 40
NEW = "b" * 40
FILES = ["data/x.csv"]
APPLY = {
    "id": "D-L3",
    "title": "t",
    "brief": "Apply the owner's decisions to data/x.csv.",
    "agentType": "data-keeper",
    "pr": 7,
    "head": OLD,
    "files": FILES,
    "apply": True,
    "branch": "agent/claude/d-l3",
    "risky": False,
}


def pr(head: str, number: int = 7) -> dict:
    return {"pr": number, "head": head, "files": FILES, "summary": "s", "left": ""}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ApplyLane(LaneCase):
    def labels(self, out: dict) -> list[str]:
        return [c["label"].split(" ")[0] for c in out["calls"]]

    def test_an_apply_round_that_leaves_the_head_where_it_was_is_not_ready(self) -> None:
        for answer, words in (
            ({"apply": pr(OLD)}, "head did not move"),
            ({"apply": pr(OLD[:9].upper())}, "head did not move"),
            ({"apply": pr("not-a-sha")}, "head did not move"),
            ({"read PR": pr(OLD)}, "head did not move"),
            ({}, "could not be read"),
        ):
            with self.subTest(answer=answer):
                out = self.run_lane({"review": {"findings": [], "head": "a" * 40}, **answer}, APPLY)
                lane = out["result"][0]
                self.assertFalse(lane["ready"])
                self.assertIn(words, lane["stop"])
                self.assertIn("The brief's work was not applied to PR #7", lane["left"])
                self.assertNotIn("re-review", self.labels(out))

    def test_an_apply_lane_with_no_head_reads_it_first_and_stops_when_it_cannot(self) -> None:
        lane = {**APPLY, "head": ""}
        out = self.run_lane(
            {
                "head PR": pr(OLD),
                "review": {"findings": [], "head": "a" * 40},
                "apply": pr(NEW),
                "re-review": {"findings": [], "head": NEW},
            },
            lane,
        )
        self.assertEqual(["head", "review", "apply", "re-review"], self.labels(out))
        self.assertEqual("", out["calls"][0]["isolation"])
        self.assertIn("gh pr view 7", out["calls"][0]["prompt"])
        self.assertTrue(out["result"][0]["ready"])
        for read in (None, pr("not-a-sha"), pr(NEW, number=8)):
            with self.subTest(read=read):
                out = self.run_lane(
                    {"head PR": read, "review": {"findings": [], "head": "a" * 40}, "apply": pr(NEW)}, lane
                )
                self.assertEqual(["head"], self.labels(out))
                self.assertFalse(out["result"][0]["ready"])
                self.assertIn("head could not be read", out["result"][0]["stop"])
                self.assertIn("The brief's work was not applied", out["result"][0]["left"])

    def test_a_stop_before_the_apply_round_says_the_brief_was_not_applied(self) -> None:
        out = self.run_lane({}, APPLY)
        self.assertEqual("review: none returned (no findings list)", out["result"][0]["stop"])
        self.assertIn(
            "The brief's work was not applied to PR #7 (review: none returned (no findings list)).",
            out["result"][0]["left"],
        )

    def test_the_apply_rounds_second_review_is_high_on_low_risk_paths(self) -> None:
        out = self.run_lane(
            {
                "review": {"findings": [], "head": "a" * 40},
                "apply": pr(NEW),
                "re-review": {"findings": [], "head": NEW},
            },
            APPLY,
        )
        self.assertIn("Low-risk paths", out["calls"][0]["prompt"])
        again = out["calls"][2]
        self.assertEqual("high", again["effort"])
        self.assertIn("read the changed functions whole and their callers", again["prompt"])
        self.assertNotIn("Low-risk paths", again["prompt"])
        lane = out["result"][0]
        self.assertEqual("high", lane["review"])
        self.assertIn("Reviewed: high review", lane["reviewed"])


if __name__ == "__main__":
    unittest.main()
