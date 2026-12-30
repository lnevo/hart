"""The lane workflow's finding rule and its Reviewed: line (lanes AX-2 and AX-4 of wiki/projects/pipeline-clarity.md)."""

from __future__ import annotations

import json
import shutil
import unittest

from test_workflows import LaneCase

LANE = {
    "id": "P-L98",
    "title": "t",
    "brief": "Do it.",
    "agentType": "tool-fixer",
    "pr": 5,
    "head": "a" * 40,
    "branch": "agent/claude/p-l98",
}
RISKY = {**LANE, "files": ["factory/agent/x.py"]}
FINDING = {
    "file": "factory/agent/x.py",
    "line": 3,
    "severity": "important",
    "summary": "bad",
    "scenario": "exits 0 on a failed push",
    "input": "make ready FILES=a, from Makefile:12",
    "checked": "ready.py:40 catches only OSError",
    "quote": "except OSError:",
    "intent": "read ready.py:38 comment, test_ready.py and the PR body; none says a failed push may exit 0",
}


def verdict(v: str) -> dict:
    return {"verdict": v, "evidence": "x.py:3"}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneFindings(LaneCase):
    def test_a_finding_with_fields_left_out_still_reaches_the_verifier(self) -> None:
        none = "Quoted at the head: not given. Stated intent the reviewer looked for: not given."
        for left_out, words in ((("input", "checked"), "Input: not given."), (("quote", "intent"), none)):
            with self.subTest(left_out=left_out):
                bare = {k: v for k, v in FINDING.items() if k not in left_out}
                out = self.run_lane({"review": {"findings": [bare]}, "verify": verdict("WRONG")}, RISKY)
                verify = next(c for c in out["calls"] if c["label"].startswith("verify"))
                self.assertIn(words, verify["prompt"])

    def test_a_last_review_that_names_no_full_commit_gives_no_line(self) -> None:
        fix = {"pr": 5, "head": "b" * 40, "files": RISKY["files"], "summary": "s", "left": ""}
        nit = {**FINDING, "severity": "nit"}
        for named in ({}, {"head": ""}, {"head": "a" * 12}):
            first = {"review": {"findings": [FINDING], **named}, "verify": verdict("WRONG")}
            again = {"review": {"findings": [FINDING], "head": "a" * 40}, "verify": verdict("CONFIRMED"), "fix": fix,
                     "re-review": {"findings": [nit], **named}}  # fmt: skip
            for answers in (first, again):
                with self.subTest(named=named, labels=list(answers)):
                    lane = self.run_lane(answers, RISKY)["result"][0]
                    self.assertFalse(lane["ready"], lane)
                    self.assertNotIn("reviewed", lane)
                    self.assertIn("no full commit SHA", lane["stop"])

    # why: lane F43: on F1c, F3 and F1b the builder's own findings were never verified and the line said 0 findings
    BUILD_LANE = {k: v for k, v in RISKY.items() if k not in ("pr", "head")}

    def built(self, own: object) -> dict:
        return {"pr": 5, "head": "a" * 40, "files": RISKY["files"], "summary": "s", "left": "", "review_findings": own}

    def test_builder_findings_a_verifier_did_not_judge_stop_the_lane(self) -> None:
        out = self.run_lane(
            {"build": self.built([FINDING]), "review": {"findings": [], "head": "a" * 40}}, self.BUILD_LANE
        )
        lane = out["result"][0]
        self.assertFalse(lane["ready"])
        self.assertEqual("review incomplete: 1 finding(s) not verified (verifier returned nothing)", lane["stop"])
        self.assertNotIn("reviewed", lane)
        self.assertEqual(["bad"], [f["summary"] for f in lane["open"]])

    def test_builder_findings_that_are_not_a_list_stop_the_lane(self) -> None:
        for own in ("none", [None], {"x": 1}):
            with self.subTest(own=own):
                lane = self.run_lane(
                    {"build": self.built(own), "review": {"findings": [], "head": "a" * 40}}, self.BUILD_LANE
                )["result"][0]
                self.assertFalse(lane["ready"])
                self.assertTrue(lane["stop"].startswith("review incomplete:"), lane["stop"])

    def test_a_fix_agent_with_its_own_unverified_findings_stops_the_lane(self) -> None:
        fixed = {**self.built([FINDING]), "head": "b" * 40}
        out = self.run_lane({"review": {"findings": [FINDING]}, "verify": verdict("CONFIRMED"), "fix": fixed}, RISKY)
        lane = out["result"][0]
        self.assertFalse(lane["ready"])
        self.assertEqual("review incomplete: 1 finding(s) from the fix agent's own review not verified", lane["stop"])

    # why: a Codex review's findings put in an apply lane's brief were work to do, with no finding-verifier
    CLEAN = {"findings": [], "head": "a" * 40}
    LOW = {**LANE, "files": ["wiki/x.md"], "risky": False}

    def test_outside_findings_are_verified_at_any_depth_and_only_verified_ones_are_fixed(self) -> None:
        nit = {**FINDING, "severity": "nit", "summary": "outside nit"}
        wrong = {**FINDING, "summary": "outside wrong"}
        fix = {"pr": 5, "head": "b" * 40, "files": ["wiki/x.md"], "summary": "s", "left": ""}
        for lane in (self.LOW, RISKY):
            with self.subTest(files=lane["files"]):
                out = self.run_lane(
                    {
                        "review": {"findings": [FINDING], "head": "a" * 40},
                        "verify": [verdict("CONFIRMED"), verdict("CONFIRMED"), verdict("WRONG")],
                        "fix": fix,
                        "re-review": {"findings": [], "head": "b" * 40},
                    },
                    {**lane, "findings": [nit, wrong]},
                )
                verify = [c for c in out["calls"] if c["label"].startswith("verify")]
                self.assertEqual(3, len(verify))
                self.assertTrue(all(c["agentType"] == "finding-verifier" for c in verify))
                prompt = next(c for c in out["calls"] if c["label"].startswith("fix"))["prompt"]
                self.assertIn("2. outside nit (", prompt)
                self.assertNotIn("outside wrong", prompt)
                got = out["result"][0]
                self.assertTrue(got["ready"], got)
                self.assertIn("3 finding(s): 2 confirmed, 0 plausible, 1 wrong", got["reviewed"])
                self.assertNotIn("not verified", got["reviewed"])

    def test_an_outside_finding_with_no_verdict_stops_the_lane(self) -> None:
        got = self.run_lane({"review": self.CLEAN}, {**self.LOW, "findings": [FINDING]})["result"][0]
        self.assertFalse(got["ready"])
        self.assertEqual("review incomplete: 1 finding(s) not verified (verifier returned nothing)", got["stop"])

    def test_a_malformed_findings_field_stops_the_lane_before_the_review(self) -> None:
        for bad in ("text", None, [None], [{**FINDING, "severity": "high"}], [{**FINDING, "summary": ""}]):
            with self.subTest(bad=bad):
                out = self.run_lane({"review": self.CLEAN}, {**self.LOW, "findings": bad})
                self.assertEqual([], out["calls"])
                self.assertFalse(out["result"][0]["ready"])
                self.assertIn("findings field is not a list", out["result"][0]["stop"])

    # why: lane LE-10: an empty review that never ran (H-A, #2483) read as 0 findings; its head tells the two apart
    NOT_RUN: tuple[dict, ...] = (
        {"findings": []},
        {"findings": [], "head": ""},
        {"findings": [], "head": "unknown"},
        {"findings": [], "head": None},
        {"findings": [], "head": "deadbeef"},
        {"findings": [], "head": "c" * 40},
    )

    def test_an_empty_review_without_its_head_is_none_returned(self) -> None:
        for lane in (LANE, RISKY, {**LANE, "files": ["wiki/x.md"]}):
            for rev in self.NOT_RUN:
                with self.subTest(files=lane.get("files"), review=rev):
                    out = self.run_lane({"review": rev}, lane)
                    got = out["result"][0]
                    self.assertFalse(got["ready"])
                    self.assertTrue(got["stop"].startswith("review: none returned"), got["stop"])
                    self.assertNotIn("reviewed", got)
                    self.assertNotIn("0 finding", json.dumps(out["result"]))
                    self.assertFalse(any(c["label"].startswith(("verify", "fix")) for c in out["calls"]))

    def test_an_empty_second_review_without_its_head_is_none_returned(self) -> None:
        fixed = {"pr": 5, "head": "b" * 40, "files": RISKY["files"], "summary": "s", "left": ""}
        for again in self.NOT_RUN:
            with self.subTest(again=again):
                answers = {
                    "review": {"findings": [FINDING]},
                    "verify": verdict("CONFIRMED"),
                    "fix": fixed,
                    "re-review": again,
                }
                got = self.run_lane(answers, RISKY)["result"][0]
                self.assertFalse(got["ready"])
                self.assertTrue(got["stop"].startswith("second review: none returned"), got["stop"])
        answers = {**answers, "re-review": {"findings": [], "head": "b" * 40}}
        self.assertTrue(self.run_lane(answers, RISKY)["result"][0]["ready"])

    def test_an_empty_review_of_another_head_is_none_returned(self) -> None:
        got = self.run_lane({"review": {"findings": [], "head": "c" * 40}}, RISKY)["result"][0]
        self.assertFalse(got["ready"])
        self.assertEqual(
            f"review: none returned (an empty findings list for head {'c' * 40}, not the PR's head {'a' * 40})",
            got["stop"],
        )


if __name__ == "__main__":
    unittest.main()
