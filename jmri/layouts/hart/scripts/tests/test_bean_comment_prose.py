from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts")
import bean_comment_prose as BP  # noqa: E402


class BeanCommentProseTest(unittest.TestCase):
    def test_old_plant_numbers_become_switches(self) -> None:
        self.assertEqual(
            BP.refresh_block_prose(" lead east of 110/112 to 103 "), "lead east of Switch 31/33 to Switch 15"
        )
        self.assertEqual(BP.refresh_block_prose("crossover 117b"), "crossover Switch 7b")

    def test_block_sensor_and_node_names_are_kept(self) -> None:
        text = "occupancy Block 1-10 / M2S110; Node: 110 | DCC: 111"
        self.assertEqual(BP.refresh_block_prose(text), text)
        self.assertEqual(BP.refresh_block_prose(""), "")

    def test_the_tables_hold_no_old_plant_number(self) -> None:
        self.assertEqual(
            BP.BLOCK_COMMENTS["Track East Lead"].split(";")[0], "South Yard lead east of Switch 31/33 toward Princess"
        )
        for table in (BP.BLOCK_COMMENTS, BP.TURNOUT_COMMENTS):
            for text in table.values():
                self.assertEqual(BP.refresh_block_prose(text), text)


if __name__ == "__main__":
    unittest.main()
