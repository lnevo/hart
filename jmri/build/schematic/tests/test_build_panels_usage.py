"""build_panels.sh at its path since W4: wiki/decisions/ADR-044-platform-domains.md"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
SCRIPT = "jmri/build/schematic/build_panels.sh"


class BuildPanelsUsage(unittest.TestCase):
    def test_the_script_is_executable(self) -> None:
        # why: make panels runs it by path through factory/agent/bgjob.py, not through bash
        self.assertTrue(os.access(ROOT / SCRIPT, os.X_OK))

    def test_an_unknown_argument_prints_usage_and_runs_no_step(self) -> None:
        for arg in ("--help", "-h", "nonsense"):
            with self.subTest(arg=arg):
                done = subprocess.run(
                    ["bash", str(ROOT / SCRIPT), arg], capture_output=True, text=True, timeout=30, cwd=ROOT
                )
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertRegex(done.stderr, r"^usage: \S*build_panels\.sh \[--check\] \[--full\]\n$")
                self.assertEqual(done.stdout, "")


if __name__ == "__main__":
    unittest.main()
