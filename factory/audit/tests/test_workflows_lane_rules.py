from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from test_workflows import FLOWS, HARNESS

HEAD = "b" * 40
LANE = {"id": "R-L1", "title": "t", "brief": "Build it.", "agentType": "process-engineer"}
BUILT = {"pr": 9, "head": HEAD, "files": ["www/a.html"], "summary": "s", "left": ""}
FINDING = {"file": "www/a.html", "line": 2, "severity": "important", "summary": "bad", "scenario": "s"}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class LaneRules(unittest.TestCase):
    def prompts(self, lane: dict, answers: dict | None = None) -> list[str]:
        answers = answers or {"build": BUILT, "review": {"findings": [], "head": "a" * 40}}
        done = subprocess.run(
            ["node", "-e", HARNESS, str(FLOWS / "lane.js"), json.dumps(answers), json.dumps({"lanes": [lane]})],
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(0, done.returncode, done.stderr)
        return [c["prompt"] for c in json.loads(done.stdout)["calls"]]

    def test_the_lead_pasted_rules_go_into_the_build_brief(self) -> None:
        text = "Rulings for DOMAIN=website: 2 active\n- R2 (safety): No MQTT.\n- R25 (owner): The premise."
        build = self.prompts({**LANE, "rules": text})[0]
        self.assertIn("- Rulings for this lane (wiki/rulings.toml holds", build)
        self.assertIn("- R25 (owner): The premise.", build)
        self.assertNotIn("read the active rows", build)

    def test_without_rules_the_brief_names_the_rulings_file(self) -> None:
        for lane in (LANE, {**LANE, "domain": "site"}, {**LANE, "files": ["www/a.html"]}):
            self.assertIn("read the active rows of wiki/rulings.toml", self.prompts(lane)[0])

    def test_a_fix_round_gets_the_rules_for_the_prs_files(self) -> None:
        lane = {**LANE, "pr": 9, "head": "a" * 40, "files": ["www/a.html"], "branch": "agent/claude/r-l1"}
        answers = {
            "review": {"findings": [FINDING]},
            "verify": {"verdict": "CONFIRMED", "evidence": "a.html:2"},
            "fix": BUILT,
            "re-review": {"findings": [], "head": "a" * 40},
        }
        fix = next(p for p in self.prompts(lane, answers) if p.startswith("You continue lane"))
        self.assertIn("read the active rows of wiki/rulings.toml", fix)


if __name__ == "__main__":
    unittest.main()
