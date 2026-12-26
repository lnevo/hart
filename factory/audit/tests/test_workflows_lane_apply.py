from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_workflows import FLOWS, HARNESS

OLD = "a" * 40
NEW = "b" * 40
FILES = ["data/x.csv"]
LANE = {"id": "D-L3", "title": "t", "brief": "Apply the owner's decisions to data/x.csv.", "agentType": "data-keeper"}
BRANCH = "agent/claude/d-l3"
APPLY = {**LANE, "pr": 7, "head": OLD, "files": FILES, "apply": True, "branch": BRANCH, "risky": False}
FINDING = {"file": "data/x.csv", "line": 2, "severity": "important", "summary": "bad", "scenario": "s"}


def pr(head: str, number: int = 7) -> dict:
    return {"pr": number, "head": head, "files": FILES, "summary": "s", "left": ""}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class ApplyLane(unittest.TestCase):
    def run_lane(self, answers: dict, lane: dict) -> dict:
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / "lane.js"), json.dumps(answers), json.dumps({"lanes": [lane]})],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def labels(self, out: dict) -> list[str]:
        return [c["label"].split(" ")[0] for c in out["calls"]]

    def test_an_apply_lane_with_no_findings_still_applies_its_brief(self) -> None:
        out = self.run_lane(
            {
                "review": {"findings": [], "head": "a" * 40},
                "apply": pr(NEW),
                "re-review": {"findings": [], "head": NEW},
            },
            APPLY,
        )
        self.assertEqual(["review", "apply", "re-review"], self.labels(out))
        apply = out["calls"][1]
        self.assertEqual(("data-keeper", "worktree"), (apply["agentType"], apply["isolation"]))
        self.assertIn("make sync-main PR=7", apply["prompt"])
        self.assertIn("make ready PR=7", apply["prompt"])
        self.assertIn("Apply the owner's decisions to data/x.csv.", apply["prompt"])
        self.assertIn("No verified finding remains: the brief is the whole job.", apply["prompt"])
        self.assertIn("apply round: the brief and 0 finding(s)", apply["prompt"])
        self.assertIn("review done, apply round next", out["calls"][0]["prompt"])
        self.assertNotIn("apply round next", out["calls"][2]["prompt"])
        self.assertIn("applied the lane's brief", out["calls"][2]["prompt"])
        lane = out["result"][0]
        self.assertEqual((True, NEW, False), (lane["ready"], lane["head"], lane["unchanged"]))
        self.assertIn("brief applied", lane["reviewed"])

    def test_dropped_findings_do_not_skip_the_brief_and_verified_ones_go_with_it(self) -> None:
        for verdict, listed in (("WRONG", False), ("CONFIRMED", True)):
            with self.subTest(verdict=verdict):
                out = self.run_lane(
                    {
                        "review": {"findings": [FINDING]},
                        "verify": {"verdict": verdict, "evidence": "x.csv:2"},
                        "apply": pr(NEW),
                        "re-review": {"findings": [], "head": NEW},
                    },
                    APPLY,
                )
                self.assertEqual(["review", "verify", "apply", "re-review"], self.labels(out))
                prompt = out["calls"][2]["prompt"]
                self.assertIn("Apply the owner's decisions", prompt)
                self.assertEqual(listed, "1. bad (data/x.csv:2). Verifier CONFIRMED" in prompt)
                self.assertTrue(out["result"][0]["ready"])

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

    def test_an_apply_lane_with_no_brief_stops_before_review(self) -> None:
        out = self.run_lane({"review": {"findings": [], "head": "a" * 40}}, {**APPLY, "brief": " "})
        self.assertEqual([], self.labels(out))
        self.assertIn("apply: true and no brief", out["result"][0]["stop"])

    def test_a_stop_before_the_apply_round_says_the_brief_was_not_applied(self) -> None:
        out = self.run_lane({}, APPLY)
        self.assertEqual("review: none returned (no findings list)", out["result"][0]["stop"])
        self.assertIn(
            "The brief's work was not applied to PR #7 (review: none returned (no findings list)).",
            out["result"][0]["left"],
        )

    def test_a_plain_review_of_a_finished_pr_stays_a_review_and_reports_no_change(self) -> None:
        for apply in (None, False, "yes"):
            with self.subTest(apply=apply):
                lane = {**APPLY, "apply": apply}
                out = self.run_lane({"review": {"findings": [], "head": "a" * 40}, "apply": pr(NEW)}, lane)
                self.assertEqual(["review"], self.labels(out))
                result = out["result"][0]
                self.assertEqual((True, OLD, True), (result["ready"], result["head"], result["unchanged"]))
                self.assertIn(f"Head {OLD} is the head this run started from", result["left"])
                self.assertIn("unchanged in this run (head as given, nothing pushed): D-L3 PR #7", out["logs"][-1])

    def test_a_pr_lane_given_no_head_is_not_called_unchanged_after_a_fix_push(self) -> None:
        lane = {**APPLY, "apply": None, "head": ""}
        review = {"findings": [FINDING], "head": OLD}
        answers = {"review": review, "verify": {"verdict": "CONFIRMED", "evidence": "x.csv:2"}}
        out = self.run_lane({**answers, "head PR": pr(OLD), "fix": pr(NEW)}, lane)
        self.assertEqual(["review", "verify", "head", "fix"], self.labels(out))
        result = out["result"][0]
        self.assertEqual((True, NEW, False), (result["ready"], result["head"], result["unchanged"]))
        self.assertNotIn("started from", result["left"])
        self.assertFalse(any("unchanged in this run" in line for line in out["logs"]))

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

    def test_apply_on_a_lane_without_a_pr_builds_as_before(self) -> None:
        lane = {**LANE, "apply": True}
        out = self.run_lane({"build": pr(NEW), "review": {"findings": [], "head": NEW}}, lane)
        self.assertEqual(["build", "review"], self.labels(out))
        result = out["result"][0]
        self.assertEqual((True, False), (result["ready"], result["unchanged"]))
        self.assertNotIn("started from", result["left"])


if __name__ == "__main__":
    unittest.main()
