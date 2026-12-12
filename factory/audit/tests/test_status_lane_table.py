"""lane_table: the Lanes table reader split out of work.py keeps its names there."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "status"))
import lane_table
import work

PAGE = "| Lane | What | Starts after |\n|---|---|---|\n| A1 | First thing. More. | B1 |\n"


class LaneTableTest(unittest.TestCase):
    def test_reads_what_and_starts(self):
        self.assertEqual(lane_table.lane_whats(PAGE), {"A1": "First thing."})
        self.assertEqual(lane_table.lane_cells(PAGE, lane_table.STARTS_COLUMNS), {"A1": "B1"})

    def test_work_keeps_the_names(self):
        for name in ("plain", "first_sentence", "lane_cells", "lane_whats", "lane_what", "STARTS_COLUMNS", "WHAT_CHARS"):
            self.assertIs(getattr(work, name), getattr(lane_table, name))


if __name__ == "__main__":
    unittest.main()
