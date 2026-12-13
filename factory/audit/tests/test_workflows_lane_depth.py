from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_workflows import FLOWS, HARNESS

LANE = {"id": "F-L1", "title": "t", "brief": "Build it.", "agentType": "process-engineer"}


def built(files: list[str]) -> dict:
    return {"pr": 9, "head": "b" * 40, "files": files, "summary": "s", "left": ""}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneDepth(unittest.TestCase):
    def effort(self, files: list[str], **fields: object) -> str:
        answers = {"build": built(files), "review": {"findings": [], "head": "b" * 40}}
        done = subprocess.run(
            [
                "node",
                "-e",
                HARNESS,
                str(FLOWS / "lane.js"),
                json.dumps(answers),
                json.dumps({"lanes": [{**LANE, **fields}]}),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        out = json.loads(done.stdout)
        review = next(c for c in out["calls"] if c["label"].startswith("review"))
        self.assertEqual(review["effort"], out["result"][0]["review"])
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
        for path in ("factory/agent/ready.py", "factory/pipeline/map/domains.toml"):
            with self.subTest(path=path):
                self.assertEqual("high", self.effort(["www/a.html", path], review="low"))

    def test_review_low_on_low_risk_paths_is_low(self) -> None:
        self.assertEqual("low", self.effort(["www/a.html"], review="low"))

    def test_a_guard_path_is_deep_whatever_the_lane_says(self) -> None:
        for path in (".claude/hooks/subagent_guard.py", "factory/ci/guards.sh"):
            for fields in ({"review": "low"}, {"risky": False}, {"review": "low", "risky": False}):
                with self.subTest(path=path, fields=fields):
                    self.assertEqual("high", self.effort([path], **fields))

    def test_risky_works_as_before_off_the_guards(self) -> None:
        self.assertEqual("high", self.effort(["www/a.html"], risky=True))
        self.assertEqual("low", self.effort(["factory/agent/ready.py"], risky=False))

    def test_the_boundary_and_check_files_are_risky(self) -> None:
        for path in (
            "factory/pipeline/map/domains.toml",
            "factory/pipeline/map/site.toml",
            "factory/pipeline/domains.py",
            "factory/audit/boundaries_baseline.csv",
            "factory/audit/boundary_writes.py",
            "factory/audit/check_boundaries.py",
            "factory/pipeline/checks.toml",
            "factory/check.sh",
        ):
            with self.subTest(path=path):
                self.assertEqual("high", self.effort([path]))

    def test_the_site_view_of_the_map_is_not_risky(self) -> None:
        # why: P-10's files draw the map on the site; no check reads them
        self.assertEqual("low", self.effort(["factory/repo/pipeline_map_site.py", "factory/repo/pipeline_map_view.js"]))


if __name__ == "__main__":
    unittest.main()
