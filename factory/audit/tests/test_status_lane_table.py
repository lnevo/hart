# why: lane F13b of wiki/projects/process-followups.md split the Lanes table reader out of work.py

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import lane_table  # noqa: E402
import work  # noqa: E402

PAGE = "| Lane | What | Starts after |\n|---|---|---|\n| A1 | First thing. More. | B1 |\n"


class LaneTableTest(unittest.TestCase):
    def test_reads_what_and_starts(self):
        self.assertEqual(lane_table.lane_whats(PAGE), {"A1": "First thing."})
        self.assertEqual(lane_table.lane_cells(PAGE, lane_table.STARTS_COLUMNS), {"A1": "B1"})

    def test_an_id_headed_table_is_read(self):
        page = "| Id | What | State |\n|---|---|---|\n| S | A script. | built |\n"
        self.assertEqual(lane_table.lane_whats(page), {"S": "A script."})

    def test_work_keeps_the_names(self):
        for name in (
            "plain",
            "first_sentence",
            "lane_cells",
            "lane_whats",
            "lane_what",
            "STARTS_COLUMNS",
            "WHAT_CHARS",
        ):
            self.assertIs(getattr(work, name), getattr(lane_table, name))


if __name__ == "__main__":
    unittest.main()
