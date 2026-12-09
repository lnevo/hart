from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/speedmatch/dashboard")
import dashparse as dp  # noqa: E402


class DashParseTest(unittest.TestCase):
    def test_parse_line(self) -> None:
        self.assertEqual(dp.parse_line("12.5 STEP step=4 from=A"), (12.5, "STEP", "step=4 from=A"))
        self.assertEqual(dp.parse_line("3 NO GUARD block 2"), (3.0, "NO_GUARD", "block 2"))
        self.assertIsNone(dp.parse_line("not a time"))
        self.assertIsNone(dp.parse_line("   "))

    def test_kv_and_num(self) -> None:
        self.assertEqual(dp.kv(["a=b_c", "plain", "n=1"]), {"a": "b c", "n": "1"})
        self.assertEqual(dp.num("4.0"), 4)
        self.assertEqual(dp.num("2.5"), 2.5)
        self.assertEqual(dp.num("nan", 0), 0)
        self.assertIsNone(dp.num(None))

    def test_names_speeds_and_log_kinds(self) -> None:
        self.assertEqual(dp.norm("  Block_1  West "), "block 1 west")
        self.assertIsNone(dp.mph_ho(None))
        self.assertAlmostEqual(dp.mph_ho(100), 100 * dp.MM_S_TO_MPH_HO)
        self.assertEqual(dp.kind_of_log("/x/steprun_2026.log"), "steprun")
        self.assertEqual(dp.kind_of_log("notes.log"), "other")


if __name__ == "__main__":
    unittest.main()
