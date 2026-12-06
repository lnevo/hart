"""Text-level checks of .github/dependabot.yml and the auto-merge workflow (no YAML parser in the test env)."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github").is_dir())
CONFIG = (ROOT / ".github/dependabot.yml").read_text()
FLOW = (ROOT / ".github/workflows/dependabot-automerge.yml").read_text()


def blocks() -> list[str]:
    return re.split(r"(?m)^  - package-ecosystem:", CONFIG)[1:]


class DependabotConfig(unittest.TestCase):
    def test_ecosystems_weekly_limited_grouped(self):
        found = blocks()
        self.assertEqual(len(found), 2)
        for block in found:
            self.assertIn("interval: weekly", block)
            limit = int(re.search(r"open-pull-requests-limit: (\d+)", block).group(1))
            self.assertLessEqual(limit, 5)
            group = block.split("groups:")[1]
            self.assertRegex(group, r"update-types:\s*\n\s*- minor\s*\n\s*- patch")
            self.assertNotIn("major", group)

    def test_directories_kept(self):
        self.assertIn("- /ops/hart-ops", CONFIG)
        self.assertRegex(CONFIG, r"(?m)^      - /$")


class AutomergeWorkflow(unittest.TestCase):
    def test_only_minor_patch_and_dependabot(self):
        self.assertIn("pull_request_target", FLOW)
        self.assertIn("github.event.pull_request.user.login == 'dependabot[bot]'", FLOW)
        condition = re.search(r"- if: (steps\.metadata.*)", FLOW).group(1)
        self.assertIn("semver-minor", condition)
        self.assertIn("semver-patch", condition)
        self.assertNotIn("major", condition)
        self.assertIn("gh pr merge --auto --merge", FLOW)

    def test_pinned_minimal_no_checkout(self):
        self.assertRegex(FLOW, r"dependabot/fetch-metadata@[0-9a-f]{40}")
        self.assertNotIn("actions/checkout", FLOW)
        self.assertRegex(FLOW, r"(?s)permissions:\s*\n\s*contents: write\s*\n\s*pull-requests: write\s*\n\n")


if __name__ == "__main__":
    unittest.main()
