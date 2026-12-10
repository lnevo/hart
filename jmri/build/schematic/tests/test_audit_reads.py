from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths  # noqa: E402

AUDIT = paths.REPO_ROOT / "jmri/build/schematic/audit_reads.py"

# why: sys.__stdout__ is None only when the process starts with fd 1 closed; setting it to None stands in for that.
NO_STDOUT = """
import runpy, sys
sys.__stdout__ = None
sys.argv = [sys.argv[1], sys.argv[2]]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


def _run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, check=False)


class NoStdoutTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.script = Path(tmp.name) / "noop.py"
        self.script.write_text("pass\n", encoding="utf-8")

    def test_no_stdout_exits_1_with_message(self) -> None:
        proc = _run(["-c", NO_STDOUT, str(AUDIT), str(self.script)])
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("audit_reads: no stdout, cannot report reads", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_with_stdout_exits_0(self) -> None:
        proc = _run([str(AUDIT), str(self.script)])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("no stdout", proc.stderr)


if __name__ == "__main__":
    unittest.main()
