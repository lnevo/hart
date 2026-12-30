"""hartlib.layout.levels: levels.csv gives the levels of each sheet, its plan graph and each level's line code."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")

from hartlib.layout import levels  # noqa: E402


class LevelsFile(unittest.TestCase):
    def test_the_sheets_come_lower_first(self) -> None:
        self.assertEqual(list(levels.SHEET_LEVELS.items()), [("lower", (1,)), ("main_upper", (2, 3))])
        self.assertEqual(
            list(levels.PLAN_GRAPHS.items()), [("lower", "inputs/lower.json"), ("main_upper", "inputs/main.json")]
        )

    def test_the_line_codes(self) -> None:
        self.assertEqual(levels.LINE_CODES, {1: "", 2: "A", 3: "B"})


if __name__ == "__main__":
    unittest.main()
