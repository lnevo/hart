from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_workflows import FLOWS, HARNESS

LANE = {"id": "F-L1", "title": "t", "brief": "Build it.", "agentType": "process-engineer"}


def built(files: list[str], verdict: dict) -> dict:
    return {"pr": 9, "head": "b" * 40, "files": files, "summary": "s", "left": "", **verdict}


SAFE, RISKY, NONE = {"risky": False}, {"risky": True}, {}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneDepth(unittest.TestCase):
    def effort(self, paths: list[str], verdict: dict = SAFE, **fields: object) -> str:
        read = built(paths, verdict)
        answers = {"build": read, "head PR": read, "review": {"findings": [], "head": "b" * 40}}
        done = subprocess.run(
            [
                "node",
                "-e",
                HARNESS,
                str(FLOWS / "lane.js"),
                json.dumps(answers),
                json.dumps({"lanes": [{**LANE, "files": paths, **fields}]}),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        out = json.loads(done.stdout)
        review = next(c for c in out["calls"] if c["label"].startswith("review"))
        if out["result"][0]["ready"]:
            self.assertEqual(review["effort"], out["result"][0]["review"])
        self.assertIn("python3 factory/ship.py risky --pr", out["calls"][0]["prompt"])
        return review["effort"]

    def test_review_high_on_a_low_risk_path_is_deep(self) -> None:
        self.assertEqual("high", self.effort(["www/a.html"], review="high"))

    def test_review_high_wins_over_risky_false(self) -> None:
        self.assertEqual("high", self.effort(["www/a.html"], review="high", risky=False))

    def test_an_unknown_review_value_is_deep(self) -> None:
        for value in ("medium", "HIGH", ""):
            with self.subTest(value=value):
                self.assertEqual("high", self.effort(["www/a.html"], review=value))

    def test_review_low_on_a_risky_path_is_still_deep(self) -> None:
        self.assertEqual("high", self.effort(["www/a.html", "tools/hosts/x.sh"], RISKY, review="low"))

    def test_review_low_on_low_risk_paths_is_low(self) -> None:
        self.assertEqual("low", self.effort(["www/a.html"], review="low"))

    def test_a_guard_path_is_deep_whatever_the_lane_says(self) -> None:
        for path in (".claude/hooks/subagent_guard.py", "factory/ci/guards.sh"):
            for fields in ({"review": "low"}, {"risky": False}, {"review": "low", "risky": False}):
                with self.subTest(path=path, fields=fields):
                    self.assertEqual("high", self.effort([path], **fields))

    def test_risky_works_as_before_off_the_guards(self) -> None:
        self.assertEqual("high", self.effort(["www/a.html"], risky=True))
        self.assertEqual("low", self.effort(["tools/hosts/x.sh"], RISKY, risky=False))

    def test_the_agents_verdict_decides_and_a_missing_one_is_deep(self) -> None:
        for verdict, depth in ((SAFE, "low"), (RISKY, "high"), (NONE, "high"), ({"risky": "false"}, "high")):
            with self.subTest(verdict=verdict):
                self.assertEqual(depth, self.effort(["www/a.html"], verdict))
        self.assertEqual("high", self.effort([], SAFE))

    def test_an_apply_lane_takes_the_verdict_of_the_agent_that_reads_its_head(self) -> None:
        for verdict, depth in ((SAFE, "low"), (NONE, "high")):
            with self.subTest(verdict=verdict):
                self.assertEqual(depth, self.effort(["www/a.html"], verdict, pr=9, apply=True))

    def test_an_apply_lane_checks_the_guards_on_the_paths_read_now(self) -> None:
        old = {"pr": 9, "apply": True, "risky": False, "files": ["www/a.html"]}
        self.assertEqual("high", self.effort([".claude/hooks/subagent_guard.py"], **old))


if __name__ == "__main__":
    unittest.main()
