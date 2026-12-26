"""factory/agent/run_progress.py: wiki/projects/repo-trim.md, lane P1."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import run_progress as P  # noqa: E402


class Counts(unittest.TestCase):
    def test_tenths_print_once_per_tenth(self) -> None:
        said: list[str] = []
        tenths = P.Tenths("make test t", 20, None, said.append, lambda: 0.0)
        for done in range(21):
            tenths.ran(done)
        self.assertEqual(len(said), 11)
        self.assertEqual(said[1], "progress: make test t 2 of 20 tests (10%); ETA unknown (no past runs)")


if __name__ == "__main__":
    unittest.main()
