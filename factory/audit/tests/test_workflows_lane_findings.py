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
    def test_every_review_asks_for_the_input_and_what_was_checked(self) -> None:
        out = self.run_lane(
            {"review": {"findings": [FINDING]}, "verify": verdict("CONFIRMED"), "fix": None, "read": None}, RISKY
        )
        review = out["calls"][0]
        self.assertEqual(
            ["file", "line", "quote", "severity", "summary", "scenario", "input", "checked", "intent"],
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

    def test_a_finding_with_fields_left_out_still_reaches_the_verifier(self) -> None:
        none = "Quoted at the head: not given. Stated intent the reviewer looked for: not given."
        for left_out, words in ((("input", "checked"), "Input: not given."), (("quote", "intent"), none)):
            with self.subTest(left_out=left_out):
                bare = {k: v for k, v in FINDING.items() if k not in left_out}
                out = self.run_lane({"review": {"findings": [bare]}, "verify": verdict("WRONG")}, RISKY)
                verify = next(c for c in out["calls"] if c["label"].startswith("verify"))
                self.assertIn(words, verify["prompt"])

    def test_a_finding_quotes_its_head_line_and_says_where_it_looked_for_intent(self) -> None:
        # why: AX-4: most WRONG verdicts were stated intent, an earlier commit's text or a later lane's work
        page = "wiki/projects/pipeline-clarity.md"
        out = self.run_lane({"review": {"findings": [FINDING]}, "verify": verdict("WRONG")}, RISKY, page)
        review = out["calls"][0]["prompt"]
        for words in (
            "copy the line at file:line into quote",
            "not an earlier commit's diff",
            "A deleted line is not itself a finding; a surviving caller or test the deletion breaks is, quoting that "
            "caller's line",
            f"the PR body (gh pr view), {page} (its Lanes table and decisions), wiki/rulings.toml",
            "say none of the base-branch sources states the behaviour as intended",
            "when the project page on the base branch gives the missing work to a later lane, leave the finding out",
        ):
            self.assertIn(words, review)
        verify = next(c for c in out["calls"] if c["label"].startswith("verify"))["prompt"]
        self.assertIn("Quoted at the head: except OSError:.", verify)
        self.assertIn("Stated intent the reviewer looked for: read ready.py:38 comment,", verify)
        self.assertIn("not in the file at the head (ignoring whitespace and a truncated end) is WRONG", verify)
        self.assertIn("and work the project page on the base branch gives a later lane, is WRONG", verify)

    def test_intent_the_pr_adds_itself_does_not_count(self) -> None:
        # why: a comment, test or PR-body line the PR adds is the PR's own claim, not base-branch intent
        out = self.run_lane(
            {"review": {"findings": [FINDING]}, "verify": verdict("WRONG")}, RISKY, "wiki/projects/x.md"
        )
        verify = next(c for c in out["calls"] if c["label"].startswith("verify"))["prompt"]
        for prompt in (out["calls"][0]["prompt"], verify):
            self.assertIn(
                "Only intent already on the base branch counts: an ADR, a ruling in wiki/rulings.toml,", prompt
            )
            self.assertIn("a comment or test this PR does not add or change.", prompt)
            self.assertIn("never grounds on its own to leave a finding out or to call it WRONG", prompt)

    def test_a_one_off_lane_names_no_project_page(self) -> None:
        out = self.run_lane({"review": {"findings": [FINDING]}, "verify": verdict("WRONG")}, RISKY)
        review = out["calls"][0]["prompt"]
        verify = next(c for c in out["calls"] if c["label"].startswith("verify"))["prompt"]
        for prompt in (review, verify):
            self.assertNotIn("project page", prompt)
        self.assertIn("a later lane named only in the PR body goes in intent; the finding stays.", review)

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
                "re-review": {"findings": [], "head": "b" * 40},
            },
            RISKY,
        )
        lane = out["result"][0]
        self.assertTrue(lane["ready"], lane)
        self.assertIn(
            "3 finding(s): 1 confirmed, 1 plausible, 1 wrong by finding-verifier, 1 fixed after finding-verifier",
            lane["reviewed"],
        )
        self.assertIn(f"Reviewed: high review in the lane workflow at {'b' * 40}, 3 finding(s)", lane["reviewed"])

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

    def test_a_review_with_no_findings_reads_as_zero_of_zero(self) -> None:
        out = self.run_lane({"review": {"findings": [], "head": "a" * 40}}, RISKY)
        line = out["result"][0]["reviewed"]
        self.assertIn(f"at {'a' * 40}, 0 finding(s)", line)
        self.assertIn("0 finding(s): 0 confirmed, 0 plausible, 0 wrong by finding-verifier", line)

    # why: lane F43: on F1c, F3 and F1b the builder's own findings were never verified and the line said 0 findings
    BUILD_LANE = {k: v for k, v in RISKY.items() if k not in ("pr", "head")}

    def built(self, own: object) -> dict:
        return {"pr": 5, "head": "a" * 40, "files": RISKY["files"], "summary": "s", "left": "", "review_findings": own}

    def test_the_builder_is_told_the_workflow_reviews_and_verifies(self) -> None:
        out = self.run_lane({"build": self.built([]), "review": {"findings": [], "head": "a" * 40}}, self.BUILD_LANE)
        build = out["calls"][0]
        self.assertIn("Do not run /code-review", build["prompt"])
        self.assertIn("review_findings", build["schema"]["properties"])
        fix = self.run_lane(
            {"review": {"findings": [FINDING]}, "verify": verdict("CONFIRMED"), "fix": None, "read": None}, RISKY
        )
        self.assertIn(
            "Do not run /code-review",
            next(c for c in fix["calls"] if c["label"].startswith("fix"))["prompt"],
        )

    def test_builder_findings_a_verifier_did_not_judge_stop_the_lane(self) -> None:
        out = self.run_lane(
            {"build": self.built([FINDING]), "review": {"findings": [], "head": "a" * 40}}, self.BUILD_LANE
        )
        lane = out["result"][0]
        self.assertFalse(lane["ready"])
        self.assertEqual("review incomplete: 1 finding(s) not verified (verifier returned nothing)", lane["stop"])
        self.assertNotIn("reviewed", lane)
        self.assertEqual(["bad"], [f["summary"] for f in lane["open"]])

    def test_builder_findings_are_verified_in_the_lane_and_counted(self) -> None:
        review = {"findings": [FINDING], "head": "a" * 40}
        out = self.run_lane(
            {"build": self.built([FINDING]), "review": review, "verify": verdict("WRONG")}, self.BUILD_LANE
        )
        lane = out["result"][0]
        self.assertTrue(lane["ready"], lane)
        self.assertEqual(2, sum(c["label"].startswith("verify") for c in out["calls"]))
        self.assertIn("2 finding(s): 0 confirmed, 0 plausible, 2 wrong by finding-verifier", lane["reviewed"])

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

    def test_a_low_review_counts_the_nits_it_did_not_verify(self) -> None:
        nit = {**FINDING, "severity": "nit"}
        low = {**LANE, "files": ["wiki/x.md"], "risky": False}
        lane = self.run_lane({"review": {"findings": [nit, nit], "head": "a" * 40}}, low)["result"][0]
        self.assertTrue(lane["ready"], lane)
        self.assertIn(
            "2 finding(s): 0 confirmed, 0 plausible, 0 wrong by finding-verifier, 2 nits not verified", lane["reviewed"]
        )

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

    def test_a_check_only_lane_whose_outside_findings_are_all_wrong_needs_no_change(self) -> None:
        lane = {**self.LOW, "checkOnly": True, "findings": [FINDING]}
        out = self.run_lane({"review": self.CLEAN, "verify": verdict("WRONG")}, lane)
        self.assertEqual(["review", "verify"], [c["label"].split(" ")[0] for c in out["calls"]])
        got = out["result"][0]
        self.assertTrue(got["ready"] and got["noChange"], got)
        self.assertIn("Reviewed, no change needed.", got["left"])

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

    def test_a_review_that_ran_and_found_nothing_reads_as_0_findings(self) -> None:
        for lane in (LANE, RISKY, {**LANE, "files": ["wiki/x.md"]}):
            with self.subTest(files=lane.get("files")):
                got = self.run_lane({"review": {"findings": [], "head": "a" * 40}}, lane)["result"][0]
                self.assertTrue(got["ready"], got)
                self.assertIn("0 finding(s)", got["reviewed"])

    def test_a_review_with_findings_is_output_without_a_head(self) -> None:
        out = self.run_lane({"review": {"findings": [FINDING]}, "verify": verdict("WRONG")}, RISKY)
        self.assertEqual(1, sum(c["label"].startswith("verify") for c in out["calls"]))
        self.assertNotIn("none returned", out["result"][0]["stop"])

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

    def test_the_review_asks_for_the_head_it_read(self) -> None:
        out = self.run_lane({"review": {"findings": [], "head": "a" * 40}}, RISKY)
        review = out["calls"][0]
        self.assertEqual(["findings", "head"], review["schema"]["required"])
        self.assertEqual("^([0-9a-f]{40})?$", review["schema"]["properties"]["head"]["pattern"])
        self.assertIn("head is still required", review["prompt"])
        self.assertIn('return head ""', review["prompt"])

    def test_an_empty_review_of_another_head_is_none_returned(self) -> None:
        got = self.run_lane({"review": {"findings": [], "head": "c" * 40}}, RISKY)["result"][0]
        self.assertFalse(got["ready"])
        self.assertEqual(
            f"review: none returned (an empty findings list for head {'c' * 40}, not the PR's head {'a' * 40})",
            got["stop"],
        )


if __name__ == "__main__":
    unittest.main()
