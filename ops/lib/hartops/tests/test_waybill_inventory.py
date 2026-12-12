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
from hartops import waybill_inventory as wi  # noqa: E402


class RealInventory(unittest.TestCase):
    def test_the_committed_file_reads_by_code(self) -> None:
        fields, rows = wi.read_table()
        self.assertEqual(fields[:3], ["shipment_code", "first_seen_session", "on_hand_pairs"])
        by_code = wi.read()
        self.assertEqual(list(by_code), [r["shipment_code"] for r in rows])
        self.assertGreater(len(by_code), 0)
        self.assertTrue(all(code and row["shipment_code"] == code for code, row in by_code.items()))

    def test_path_is_the_master_beside_its_sidecar(self) -> None:
        self.assertTrue(wi.path().is_file())
        self.assertTrue(wi.path().with_name(wi.path().stem + ".columns.csv").is_file())


class BadFiles(unittest.TestCase):
    def write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / "inv.csv"
        p.write_bytes(text.encode())
        return p

    def assert_stops(self, text: str, message: str) -> None:
        p = self.write(text)
        with self.assertRaisesRegex(wi.InventoryError, message) as cm:
            wi.read(p)
        self.assertIn(str(p), str(cm.exception))
        self.assertIsInstance(cm.exception, HartlibError)
        self.assertIsInstance(cm.exception, ValueError)

    def test_cells_are_kept_as_written(self) -> None:
        p = self.write("shipment_code,on_hand_pairs,status\r\nA,2, printed \r\nB,,not_printed\r\n")
        fields, rows = wi.read_table(p)
        self.assertEqual(fields, ["shipment_code", "on_hand_pairs", "status"])
        self.assertEqual(rows[0]["status"], " printed ")
        self.assertEqual(wi.read(p)["B"]["on_hand_pairs"], "")

    def test_a_repeated_code_names_both_lines(self) -> None:
        self.assert_stops("shipment_code,on_hand_pairs\nA,1\nB,0\nA,2\n", r":4: shipment_code A is already on line 2")

    def test_an_empty_code(self) -> None:
        self.assert_stops("shipment_code,on_hand_pairs\nA,1\n ,0\n", r":3: shipment_code is empty")

    def test_a_code_with_spaces_around_it(self) -> None:
        self.assert_stops("shipment_code,on_hand_pairs\nA ,1\n", r":2: shipment_code 'A ' has spaces around it")

    def test_a_missing_column(self) -> None:
        self.assert_stops("shipment_code,status\nA,ok\n", "has no on_hand_pairs column")

    def test_a_long_row(self) -> None:
        self.assert_stops("shipment_code,on_hand_pairs\nA,1,extra\n", r":2: more cells than the header")

    def test_a_missing_file(self) -> None:
        with self.assertRaisesRegex(wi.InventoryError, "cannot read the waybill inventory"):
            wi.read(Path(tempfile.gettempdir()) / "no-such-inventory.csv")


if __name__ == "__main__":
    unittest.main()
