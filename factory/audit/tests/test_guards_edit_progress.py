from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import GIT_ONLY_PATH, ROOT  # noqa: E402

EDIT_GUARD = ROOT / ".claude/hooks/edit_guard.py"


def sh(*args: str, cwd: str) -> None:
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class EditGuardFailsClosed(unittest.TestCase):
    def guard(self, payload: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(EDIT_GUARD)],
            input=payload,
            capture_output=True,
            text=True,
            env=dict(os.environ, PATH=GIT_ONLY_PATH),
        )

    def test_an_edit_with_no_path_is_refused(self) -> None:
        for tool_input in ({}, {"file_path": ""}, {"file_path": ["a"]}):
            with self.subTest(tool_input=tool_input):
                done = self.guard(json.dumps({"tool_name": "Write", "tool_input": tool_input, "cwd": "/"}))
                self.assertEqual(done.returncode, 2)
                self.assertIn("BLOCKED [guard-error]", done.stderr)
                self.assertIn("names no file path", done.stderr)

    def test_a_crash_blocks(self) -> None:
        for payload in ("not json", json.dumps({"tool_input": {"file_path": "a.py"}, "cwd": 7})):
            with self.subTest(payload=payload):
                done = self.guard(payload)
                self.assertEqual(done.returncode, 2)
                self.assertIn("guard-error", done.stderr)


if __name__ == "__main__":
    unittest.main()
