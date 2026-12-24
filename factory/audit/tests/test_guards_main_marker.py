from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from guards_case import ROOT, load

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"


# why: lane 16 deletes worktrees.py; main_checkout() must still see the main checkout by factory/ship.py
class MainCheckoutMarker(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = os.path.realpath(tmp.name) + "/repo"
        subprocess.run(["git", "init", "-q", "-b", "main", self.top], check=True)
        self.guard = load(MAIN_GUARD, "hart_main_guard_marker")

    def put(self, rel: str) -> None:
        Path(self.top, rel).parent.mkdir(parents=True, exist_ok=True)
        Path(self.top, rel).write_text("# marker\n", encoding="utf-8")

    def test_a_repo_holding_only_factory_ship_py_is_a_main_checkout(self) -> None:
        self.put("factory/ship.py")
        self.assertTrue(self.guard.main_checkout(self.top))

    def test_a_repo_holding_neither_file_is_not_one(self) -> None:
        self.assertFalse(self.guard.main_checkout(self.top))

    def test_the_two_old_markers_still_match(self) -> None:
        for rel in ("factory/agent/worktrees.py", "tools/agent/worktrees.py"):
            with self.subTest(rel=rel):
                self.put(rel)
                self.assertTrue(self.guard.main_checkout(self.top))
                Path(self.top, rel).unlink()


if __name__ == "__main__":
    unittest.main()
