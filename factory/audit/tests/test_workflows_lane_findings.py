"""The lane workflow's finding rule and its Reviewed: line (lane AX-2 of wiki/projects/pipeline-clarity.md)."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_workflows import FLOWS, HARNESS

import hartlib.root

hartlib.root.use("factory/agent")
import agent_outcomes  # noqa: E402

LANE = {"id": "P-L98", "title": "t", "brief": "Do it.", "agentType": "tool-fixer", "pr": 5, "head": "a" * 40}
RISKY = {**LANE, "files": ["factory/agent/x.py"]}
FINDING = {
    "file": "factory/agent/x.py",
    "line": 3,
    "severity": "important",
    "summary": "bad",
    "scenario": "exits 0 on a failed push",
    "input": "make ready FILES=a, from Makefile:12",
    "checked": "ready.py:40 catches only OSError",
}


def verdict(v: str) -> dict:
    return {"verdict": v, "evidence": "x.py:3"}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneFindings(unittest.TestCase):
    def run_lane(self, answers: dict, lane: dict) -> dict:
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / "lane.js"), json.dumps(answers), json.dumps({"lanes": [lane]})],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def test_every_review_asks_for_the_input_and_what_was_checked(self) -> None:
        out = self.run_lane(
            {"review": {"findings": [FINDING]}, "verify": verdict("CONFIRMED"), "fix": None, "read": None}, RISKY
        )
        review = out["calls"][0]
        self.assertEqual(
            ["file", "severity", "summary", "scenario", "input", "checked"],
            review["schema"]["properties"]["findings"]["items"]["required"],
        )
        for words in (
            "already prevents the input",
            "says the behaviour is intended",
            "no caller, command or data file",
            "style, naming, duplication",
            "any command an agent could type is a real input",
        ):
            self.assertIn(words, review["prompt"])

    def test_the_verifier_gets_the_reviewers_input_and_checks(self) -> None:
        out = self.run_lane({"review": {"findings": [FINDING]}, "verify": verdict("WRONG")}, RISKY)
        verify = next(c for c in out["calls"] if c["label"].startswith("verify"))
        self.assertIn("Input: make ready FILES=a, from Makefile:12.", verify["prompt"])
        self.assertIn("The reviewer checked: ready.py:40 catches only OSError.", verify["prompt"])

    def test_a_finding_without_an_input_still_reaches_the_verifier(self) -> None:
        bare = {k: v for k, v in FINDING.items() if k not in ("input", "checked")}
        out = self.run_lane({"review": {"findings": [bare]}, "verify": verdict("WRONG")}, RISKY)
        verify = next(c for c in out["calls"] if c["label"].startswith("verify"))
        self.assertIn("Input: not given.", verify["prompt"])

    def test_a_reviewer_full_stop_is_not_doubled_in_the_verify_prompt(self) -> None:
        dotted = {**FINDING, "scenario": "exits 0. ", "input": "make ready FILES=a (Makefile:12).", "checked": "."}
        out = self.run_lane({"review": {"findings": [dotted]}, "verify": verdict("WRONG")}, RISKY)
        verify = next(c for c in out["calls"] if c["label"].startswith("verify"))["prompt"]
        self.assertIn("Failure scenario: exits 0. Input: make ready FILES=a (Makefile:12). The reviewer", verify)
        self.assertIn("The reviewer checked: not given.", verify)
        self.assertNotIn("..", verify.replace("...", ""))

    def test_the_reviewed_line_counts_a_plausible_nit_as_verified(self) -> None:
        nit = {**FINDING, "severity": "nit"}
        out = self.run_lane(
            {
                "review": {"findings": [FINDING, nit, nit]},
                "verify": [verdict("CONFIRMED"), verdict("PLAUSIBLE"), verdict("WRONG")],
                "fix": {"pr": 5, "head": "b" * 40, "files": RISKY["files"], "summary": "s", "left": ""},
                "re-review": {"findings": []},
            },
            RISKY,
        )
        lane = out["result"][0]
        self.assertTrue(lane["ready"], lane)
        self.assertIn(
            "3 finding(s): 1 confirmed, 1 plausible, 1 wrong by finding-verifier, 1 fixed after finding-verifier",
            lane["reviewed"],
        )
        # why: the PLAUSIBLE nit is verified but not fixed; agent_outcomes reads 2 of 3, not 1
        self.assertEqual((3, 2), agent_outcomes.review_counts(lane["reviewed"]))

    def test_a_review_with_no_findings_reads_as_zero_of_zero(self) -> None:
        out = self.run_lane({"review": {"findings": []}}, RISKY)
        line = out["result"][0]["reviewed"]
        self.assertIn("0 finding(s): 0 confirmed, 0 plausible, 0 wrong by finding-verifier", line)
        self.assertEqual((0, 0), agent_outcomes.review_counts(line))


if __name__ == "__main__":
    unittest.main()
