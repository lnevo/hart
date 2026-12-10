"""The wrapper W4 left at tools/schematic/build_panels.sh runs the moved script: wiki/decisions/ADR-044-platform-domains.md"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

ROOT = root.REPO_ROOT
OLD = "tools/schematic/build_panels.sh"
NEW = "jmri/build/schematic/build_panels.sh"


def fake_tree(tmp: Path, body: str) -> Path:
    """A copy of the wrapper at its old path, and a stand-in for the moved script at its new one."""
    (tmp / OLD).parent.mkdir(parents=True)
    shutil.copy2(ROOT / OLD, tmp / OLD)
    (tmp / NEW).parent.mkdir(parents=True)
    (tmp / NEW).write_text(body, encoding="utf-8")
    (tmp / NEW).chmod(0o755)
    return tmp / OLD


class MovedWrapper(unittest.TestCase):
    def test_both_paths_are_there_and_runnable(self) -> None:
        for path in (OLD, NEW):
            with self.subTest(path=path):
                self.assertTrue((ROOT / path).is_file() and os.access(ROOT / path, os.X_OK))

    def test_the_wrapper_runs_the_moved_script_with_the_same_arguments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            old = fake_tree(Path(tmp), 'echo "moved $*"\n')
            done = subprocess.run(["bash", str(old), "--check", "a b"], capture_output=True, text=True, timeout=30)
            self.assertEqual((done.returncode, done.stdout), (0, "moved --check a b\n"), done.stderr)

    def test_help_prints_the_moved_scripts_header_and_runs_nothing(self) -> None:
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag), tempfile.TemporaryDirectory() as tmp:
                ran = Path(tmp) / "ran"
                old = fake_tree(Path(tmp), f"#!/usr/bin/env bash\n# usage: the moved script.\ntouch {ran}\n")
                done = subprocess.run(["bash", str(old), flag], capture_output=True, text=True, timeout=30)
                self.assertEqual((done.returncode, done.stdout), (0, "usage: the moved script.\n"), done.stderr)
                self.assertFalse(ran.exists())

    def test_help_on_the_real_script_prints_its_usage_line(self) -> None:
        done = subprocess.run(["bash", str(ROOT / OLD), "--help"], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("usage: build_panels.sh [--check] [--full]", done.stdout)


if __name__ == "__main__":
    unittest.main()
