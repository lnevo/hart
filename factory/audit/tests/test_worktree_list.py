"""factory/agent/worktree_list.py: the scripts that read worktrees load with the old sweep and land code gone."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
GONE = ("worktrees", "worktree_busy", "worktree_mirrors", "land_main_red", "land_wait", "ready", "land")
KEPT = (
    "worktree_list",
    "reconcile",
    "progress_prune",
    "housekeeping",
    "orient_grabs",
    "takeover_ship",
    "takeover_resync",
)
LOAD = """
import importlib, sys
sys.path[:0] = [{agent!r}, {repo!r}, {status!r}]
class Gone:
    def find_spec(self, name, path=None, target=None):
        if name in {gone!r}:
            raise ImportError(name + " is gone")
sys.meta_path.insert(0, Gone())
for name in {kept!r}:
    importlib.import_module(name)
"""


class LoadsWithoutTheOldCode(unittest.TestCase):
    def test_each_kept_script_imports_with_the_worktree_sweep_and_land_modules_blocked(self) -> None:
        code = LOAD.format(
            agent=str(ROOT / "factory/agent"),
            repo=str(ROOT / "factory/repo"),
            status=str(ROOT / "factory/status"),
            gone=GONE,
            kept=KEPT,
        )
        done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)


class Listing(unittest.TestCase):
    def test_the_busy_scan_reads_no_process_when_nothing_asks(self) -> None:
        sys.path[:0] = [str(ROOT / "factory/agent")]
        import worktree_list

        busy = worktree_list.Busy.scan()
        self.assertEqual(busy.scans, 0)
        self.assertTrue(worktree_list.at_or_under(str(ROOT / "factory/agent"), str(ROOT)))


if __name__ == "__main__":
    unittest.main()
