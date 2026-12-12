from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartlib.core.errors import HartlibError  # noqa: E402
from hartops import spot_waybills as sw  # noqa: E402

HEADER = ",".join(sw.NEEDED)


class RealMaster(unittest.TestCase):
    def test_the_committed_file_reads_by_card(self) -> None:
        cards = sw.read()
        self.assertGreater(len(cards), 0)
        self.assertTrue(all(card == row["card_id"] for card, row in cards.items()))

    def test_path_is_the_master_beside_its_sidecar(self) -> None:
        self.assertTrue(sw.path().is_file())
        self.assertTrue(sw.path().with_name(sw.path().stem + ".columns.csv").is_file())


class BadFiles(unittest.TestCase):
    def write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "waybills.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_good_file_keeps_file_order(self) -> None:
        cells = ",,interchange,INTERCHANGE,interchange,,,,Coal,Hopper,A,B,CSX"
        path = self.write(f"{HEADER}\n2{cells}\n1{cells}\n")
        self.assertEqual(list(sw.read(path)), ["2", "1"])

    def test_a_missing_column_stops(self) -> None:
        with self.assertRaisesRegex(HartlibError, "no via column"):
            sw.read(self.write(HEADER.replace(",via", "") + "\n"))

    def test_a_repeated_card_stops(self) -> None:
        row = "7" + "," * (len(sw.NEEDED) - 1)
        with self.assertRaisesRegex(HartlibError, "already on line 2"):
            sw.read(self.write(f"{HEADER}\n{row}\n{row}\n"))

    def test_a_card_that_is_not_a_number_stops(self) -> None:
        with self.assertRaisesRegex(HartlibError, "not a whole number"):
            sw.read(self.write(f"{HEADER}\nx{',' * (len(sw.NEEDED) - 1)}\n"))

    def test_a_card_with_a_leading_zero_stops(self) -> None:
        with self.assertRaisesRegex(HartlibError, "not a whole number"):
            sw.read(self.write(f"{HEADER}\n07{',' * (len(sw.NEEDED) - 1)}\n"))

    def test_a_long_row_stops(self) -> None:
        with self.assertRaisesRegex(HartlibError, "more cells"):
            sw.read(self.write(f"{HEADER}\n1{',' * len(sw.NEEDED)}\n"))

    def test_a_missing_file_is_a_value_error(self) -> None:
        with self.assertRaises(ValueError):
            sw.read(Path("/nonexistent/waybills.csv"))


if __name__ == "__main__":
    unittest.main()
