from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_workflows import FLOWS, HARNESS

OLD = "a" * 40
NEW = "b" * 40
FILES = ["data/x.csv"]
MINE = "agent/claude/u-7"
CLOUD = "agent/cloud/u-7"
LANE = {"id": "U-7", "title": "t", "brief": "Review the PR and fix what is wrong.", "agentType": "process-engineer"}
CHECK = {**LANE, "pr": 7, "head": OLD, "files": FILES, "apply": True, "checkOnly": True, "branch": MINE, "risky": False}
FINDING = {"file": "data/x.csv", "line": 2, "severity": "important", "summary": "bad", "scenario": "s"}
EMPTY = {"findings": [], "head": OLD}


def pr(head: str, branch: str | None = None) -> dict:
    out = {"pr": 7, "head": head, "files": FILES, "risky": False, "summary": "s", "left": ""}
    return out if branch is None else {**out, "branch": branch}


def found(verdict: str = "CONFIRMED", branch: str | None = None) -> dict:
    review = {"findings": [FINDING]} if branch is None else {"findings": [FINDING], "branch": branch}
    return {"review": review, "verify": {"verdict": verdict, "evidence": "x.csv:2"}}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneRun(unittest.TestCase):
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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class CheckOnly(LaneRun):
    def test_a_check_only_lane_with_no_finding_spends_no_apply_agent(self) -> None:
        for lane in (CHECK, {**CHECK, "apply": None}, {**CHECK, "brief": " "}):
            with self.subTest(lane=lane):
                out = self.run_lane({"review": EMPTY, "apply": pr(NEW), "fix": pr(NEW)}, lane)
                self.assertEqual(["review"], self.labels(out))
                self.assertIn("waits on check", out["calls"][0]["prompt"])
                self.assertNotIn("apply round next", out["calls"][0]["prompt"])
                got = out["result"][0]
                self.assertEqual((True, True, True), (got["ready"], got["unchanged"], got["noChange"]))
                self.assertTrue(got["left"].startswith("Reviewed, no change needed."))
                self.assertTrue(got["reviewed"].endswith(", no change needed"))
                self.assertNotIn("brief applied", got["reviewed"])

    def test_a_check_only_lane_whose_findings_are_dropped_is_ready_with_no_change(self) -> None:
        out = self.run_lane({**found("WRONG"), "fix": pr(NEW)}, CHECK)
        self.assertEqual(["review", "verify"], self.labels(out))
        got = out["result"][0]
        self.assertTrue(got["ready"])
        self.assertTrue(got["noChange"])
        self.assertIn("0 fixed after finding-verifier, no change needed", got["reviewed"])

    def test_a_check_only_lane_fixes_a_verified_finding_and_its_head_must_move(self) -> None:
        out = self.run_lane({**found(), "fix": pr(NEW), "re-review": {"findings": [], "head": NEW}}, CHECK)
        self.assertEqual(["review", "verify", "fix"], self.labels(out))
        fix = out["calls"][2]["prompt"]
        self.assertIn("fix round: 1 finding(s)", fix)
        self.assertIn("given for context (it adds no work beyond these findings):\nReview the PR and fix", fix)
        self.assertNotIn("No verified finding remains", fix)
        got = out["result"][0]
        self.assertEqual((True, NEW, False), (got["ready"], got["head"], got["unchanged"]))
        self.assertNotIn("noChange", got)
        self.assertNotIn("no change needed", got["reviewed"])
        out = self.run_lane({**found(), "fix": pr(OLD)}, CHECK)
        self.assertFalse(out["result"][0]["ready"])
        self.assertIn("fix agent's result shows PR #7's head did not move", out["result"][0]["stop"])

    def test_without_check_only_an_apply_lane_still_runs_its_apply_round(self) -> None:
        lane = {**CHECK, "checkOnly": None}
        out = self.run_lane({"review": EMPTY, "apply": pr(OLD)}, lane)
        self.assertEqual(["review", "apply"], self.labels(out))
        self.assertFalse(out["result"][0]["ready"])
        self.assertIn("head did not move", out["result"][0]["stop"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class FixRoute(LaneRun):
    def test_a_branch_off_the_route_gets_no_apply_agent(self) -> None:
        lane = {**CHECK, "checkOnly": None, "branch": CLOUD}
        out = self.run_lane({"review": EMPTY, "apply": pr(NEW)}, lane)
        self.assertEqual(["review"], self.labels(out))
        got = out["result"][0]
        self.assertFalse(got["ready"])
        self.assertIn(f"review only: PR #7's branch {CLOUD} is outside the Mac's fix route", got["stop"])
        self.assertIn("The brief's work was not applied to PR #7", got["left"])

    def test_findings_on_a_branch_off_the_route_come_back_unfixed(self) -> None:
        for lane, review_branch in (
            ({**CHECK, "branch": CLOUD}, None),
            ({**CHECK, "branch": None, "apply": None, "checkOnly": None}, CLOUD),
            ({**CHECK, "branch": MINE}, CLOUD),
            ({**CHECK, "branch": CLOUD}, MINE),
            ({**CHECK, "branch": "agent/claude/"}, None),
        ):
            with self.subTest(lane=lane["branch"], review=review_branch):
                out = self.run_lane({**found(branch=review_branch), "fix": pr(NEW), "head PR": pr(OLD, MINE)}, lane)
                self.assertEqual(["review", "verify"], self.labels(out))
                got = out["result"][0]
                self.assertFalse(got["ready"])
                self.assertIn("review only", got["stop"])
                self.assertIn("1 verified finding(s) in open for the PR's own author", got["stop"])
                self.assertEqual("bad", got["open"][0]["f"]["summary"])

    def test_a_plain_review_off_the_route_with_nothing_to_fix_is_ready(self) -> None:
        lane = {**CHECK, "branch": CLOUD, "apply": None, "checkOnly": None}
        out = self.run_lane({"review": EMPTY}, lane)
        self.assertEqual(["review"], self.labels(out))
        self.assertTrue(out["result"][0]["ready"])

    def test_a_branch_no_source_gives_is_read_and_one_not_read_stops(self) -> None:
        lane = {**CHECK, "branch": None}
        out = self.run_lane(
            {**found(), "head PR": pr(OLD, MINE), "fix": pr(NEW), "re-review": EMPTY | {"head": NEW}}, lane
        )
        self.assertEqual(["review", "verify", "head", "fix"], self.labels(out))
        self.assertIn("headRefName", out["calls"][2]["prompt"])
        self.assertTrue(out["result"][0]["ready"])
        for read in (pr(OLD), pr(OLD, ""), pr(OLD, CLOUD)):
            with self.subTest(read=read):
                out = self.run_lane({**found(), "head PR": read, "fix": pr(NEW)}, lane)
                self.assertEqual(["review", "verify", "head"], self.labels(out))
                self.assertIn("review only", out["result"][0]["stop"])
        out = self.run_lane({**found(), "head PR": pr(OLD, CLOUD)}, lane)
        self.assertIn(f"branch {CLOUD} is outside", out["result"][0]["stop"])
        out = self.run_lane({**found(), "head PR": pr(OLD)}, lane)
        self.assertIn("branch could not be read", out["result"][0]["stop"])

    def test_a_failed_branch_read_keeps_the_findings_and_names_the_branch(self) -> None:
        for read in (None, pr("not-a-sha", MINE), {**pr(OLD, MINE), "pr": 8}):
            with self.subTest(read=read):
                out = self.run_lane({**found(), "head PR": read, "fix": pr(NEW)}, {**CHECK, "branch": None})
                self.assertEqual(["review", "verify", "head"], self.labels(out))
                got = out["result"][0]
                self.assertEqual("PR #7's branch could not be read, so the fix route could not be checked", got["stop"])
                self.assertEqual("bad", got["open"][0]["f"]["summary"])

    def test_a_pr_found_on_github_after_a_silent_build_is_checked(self) -> None:
        lane = {**LANE, "files": FILES}
        for find, labels, words in (
            (pr(OLD, CLOUD), ["build", "find", "review", "verify"], f"branch {CLOUD} is outside"),
            (pr(OLD), ["build", "find", "review", "verify", "head"], f"branch {CLOUD} is outside"),
            (pr(OLD, MINE), ["build", "find", "review", "verify", "fix"], ""),
        ):
            with self.subTest(find=find):
                answers = {"build": None, "find PR": find, **found(), "head PR": pr(OLD, CLOUD), "fix": pr(NEW)}
                out = self.run_lane(answers, lane)
                self.assertEqual(labels, self.labels(out))
                self.assertIn("branch (its headRefName)", out["calls"][1]["prompt"])
                got = out["result"][0]
                if words:
                    self.assertIn(words, got["stop"])
                    self.assertEqual("bad", got["open"][0]["f"]["summary"])
                else:
                    self.assertTrue(got["ready"])

    def test_the_review_is_asked_for_the_branch(self) -> None:
        out = self.run_lane({"review": EMPTY}, CHECK)
        self.assertIn("Return branch: the PR's headRefName", out["calls"][0]["prompt"])

    def test_a_lane_the_workflow_built_needs_no_branch_read(self) -> None:
        lane = {**LANE, "checkOnly": True}
        out = self.run_lane({"build": pr(OLD), **found(), "fix": pr(NEW), "re-review": EMPTY | {"head": NEW}}, lane)
        self.assertEqual(["build", "review", "verify", "fix"], self.labels(out))
        self.assertTrue(out["result"][0]["ready"])
        self.assertNotIn("noChange", out["result"][0])


if __name__ == "__main__":
    unittest.main()
