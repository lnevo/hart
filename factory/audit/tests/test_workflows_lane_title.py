from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_workflows import FLOWS, HARNESS

OLD = "a" * 40
NEW = "b" * 40
FILES = ["wiki/x.md"]
FINDING = {"file": "wiki/x.md", "line": 2, "severity": "important", "summary": "bad", "scenario": "s"}
FOUND = {"review": {"findings": [FINDING], "head": "a" * 40}, "verify": {"verdict": "CONFIRMED", "evidence": "x.md:2"}}


def pr(head: str, number: int = 7) -> dict:
    return {"pr": number, "head": head, "files": FILES, "summary": "s", "left": ""}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneTitle(unittest.TestCase):
    def run_lane(self, answers: dict, lane: dict) -> dict:
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / "lane.js"), json.dumps(answers), json.dumps({"lanes": [lane]})],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        return json.loads(done.stdout)

    def prompts(self, out: dict) -> dict[str, str]:
        return {c["label"].split(" ")[0]: c["prompt"] for c in out["calls"]}

    def test_a_pr_lane_with_no_title_builds_no_undefined_prompt(self) -> None:
        lane = {
            "id": "U-7",
            "pr": 7,
            "branch": "agent/claude/u-7",
            "head": OLD,
            "files": FILES,
            "risky": False,
            "brief": "Review it.",
            "agentType": "process-engineer",
        }
        out = self.run_lane({**FOUND, "fix": pr(NEW)}, lane)
        prompts = self.prompts(out)
        self.assertEqual(["review", "verify", "fix"], list(prompts))
        for label, prompt in prompts.items():
            with self.subTest(label=label):
                self.assertNotIn("undefined", prompt)
        self.assertIn("Lane: Review it.", prompts["review"])
        fix = prompts["fix"]
        self.assertIn('make ready PR=7 MSG="U-7 fix: ', fix)
        self.assertNotIn('TITLE="', fix)
        self.assertIn("The round is done only when make ready PR=7 has pushed", fix)
        self.assertIn(f"a head other than {OLD}", fix)
        self.assertTrue(out["result"][0]["ready"])

    def test_a_build_lane_with_no_title_ships_with_its_description(self) -> None:
        for lane, title in (
            ({"id": "F-L9", "what": "Do the thing", "brief": "Build it."}, "Do the thing"),
            ({"id": "F-L9", "brief": "Build it. More words."}, "Build it."),
            ({"id": "F-L9", "title": 'say "hi" $x', "brief": "b"}, "say hi x"),
        ):
            with self.subTest(title=title):
                out = self.run_lane({}, {**lane, "agentType": "process-engineer"})
                build = self.prompts(out)["build"]
                self.assertIn(f'make ready TITLE="{title}" BODY_FILE=<file>. Never merge.', build)
                self.assertNotIn("undefined", build)

    def test_a_fix_round_whose_head_did_not_move_is_not_ready(self) -> None:
        lane = {
            "id": "U-7",
            "pr": 7,
            "branch": "agent/claude/u-7",
            "head": OLD,
            "files": FILES,
            "brief": "Review it.",
            "agentType": "process-engineer",
        }
        for fix in (pr(OLD), pr(OLD[:9].upper()), pr("not-a-sha")):
            with self.subTest(head=fix["head"]):
                out = self.run_lane({**FOUND, "fix": fix}, lane)
                result = out["result"][0]
                self.assertFalse(result["ready"])
                self.assertIn("fix agent's result shows PR #7's head did not move", result["stop"])
                self.assertNotIn("re-review", self.prompts(out))

    def test_a_fix_round_reads_an_unknown_start_head_first(self) -> None:
        lane = {
            "id": "U-7",
            "pr": 7,
            "branch": "agent/claude/u-7",
            "files": FILES,
            "brief": "Review it.",
            "agentType": "process-engineer",
        }
        out = self.run_lane({**FOUND, "head PR": pr(OLD), "fix": pr(OLD)}, lane)
        self.assertEqual(["review", "verify", "head", "fix"], list(self.prompts(out)))
        self.assertIn("fixes verified findings on PR #7", self.prompts(out)["head"])
        self.assertIn("head did not move", out["result"][0]["stop"])
        out = self.run_lane({**FOUND, "fix": pr(NEW)}, lane)
        self.assertEqual(["review", "verify", "head"], list(self.prompts(out)))
        self.assertIn("head could not be read", out["result"][0]["stop"])


if __name__ == "__main__":
    unittest.main()
