from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github").is_dir())
CONFIG = (ROOT / ".github/dependabot.yml").read_text()
CHECK = (ROOT / ".github/workflows/check.yml").read_text()
# why: the auto-merge job is a job of check.yml (a workflow of its own made a skipped run for every pull request event)
_FLOW = re.search(r"(?ms)^  dependabot-automerge:\n.*?(?=^  \S|\Z)", CHECK)
assert _FLOW, "dependabot-automerge job missing from check.yml"
FLOW = _FLOW.group(0)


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

    def test_torch_family_one_group_first(self):
        pip = next(b for b in blocks() if b.lstrip().startswith("pip"))
        groups = pip.split("groups:")[1]
        names = re.findall(r"(?m)^      ([\w-]+):$", groups)
        self.assertEqual(names[0], "torch")
        torch = groups.split("pip-minor-patch:")[0]
        for name in ("torch", "torchvision", "torchaudio"):
            self.assertRegex(torch, rf"(?m)^          - {name}$")
        self.assertNotIn("update-types", torch)
        rest = groups.split("pip-minor-patch:")[1].split("update-types:")[0]
        for name in ("torch", "torchvision", "torchaudio"):
            self.assertRegex(rest, rf"(?m)^          - {name}$", "pip-minor-patch must exclude the torch family")

    def test_directories_kept(self):
        self.assertIn("- /ops/hart-ops", CONFIG)
        self.assertRegex(CONFIG, r"(?m)^      - /$")


class AutomergeWorkflow(unittest.TestCase):
    def test_only_minor_patch_and_dependabot(self):
        self.assertRegex(CHECK, r"(?m)^on:\n  pull_request:")
        self.assertFalse((ROOT / ".github/workflows/dependabot-automerge.yml").exists())
        self.assertIn("github.event.pull_request.user.login == 'dependabot[bot]'", FLOW)
        condition = re.search(r"- if: (steps\.metadata.*)", FLOW).group(1)
        self.assertIn("semver-minor", condition)
        self.assertIn("semver-patch", condition)
        self.assertNotIn("major", condition)
        self.assertIn("gh pr merge --auto --merge", FLOW)

    def test_pinned_minimal_no_checkout(self):
        self.assertRegex(FLOW, r"dependabot/fetch-metadata@[0-9a-f]{40}")
        self.assertNotIn("actions/checkout", FLOW)
        self.assertRegex(FLOW, r"(?s)permissions:\s*\n\s*contents: write\s*\n\s*pull-requests: write\s*\n\s*steps:")


if __name__ == "__main__":
    unittest.main()
