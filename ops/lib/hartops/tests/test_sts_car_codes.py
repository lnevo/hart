from __future__ import annotations

import json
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
from hartops import sts_car_codes as cc  # noqa: E402

SNAPSHOT = cc.PATH.parent / "sts_snapshot/car_codes.json"


class RealMaster(unittest.TestCase):
    def test_path_is_the_master_beside_its_sidecar(self) -> None:
        self.assertTrue(cc.path().is_file())
        self.assertTrue(cc.path().with_name(cc.path().stem + ".columns.csv").is_file())

    def test_the_master_holds_the_snapshot_codes_and_descriptions(self) -> None:
        snap = {r["code"]: r["description"] for r in json.loads(SNAPSHOT.read_text(encoding="utf-8"))}
        self.assertEqual({code: row["description"] for code, row in cc.read().items()}, snap)

    def test_fc_is_the_coil_car(self) -> None:
        self.assertEqual(cc.car_types()["FC"], "Coil Car")

    def test_the_mow_codes_have_no_car_type(self) -> None:
        types = cc.car_types()
        for code in ("WF", "WC", "MS"):
            self.assertIn(code, cc.read())
            self.assertNotIn(code, types)


class BadFiles(unittest.TestCase):
    def write(self, text: str) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "codes.csv"
        path.write_text(text, encoding="utf-8")
        return path

    def test_a_good_file_reads_by_code(self) -> None:
        path = self.write("code,description,car_type\nXM,boxcar,Boxcar\nWF,work flat,\n")
        self.assertEqual(list(cc.read(path)), ["XM", "WF"])
        self.assertEqual(cc.car_types(path), {"XM": "Boxcar"})

    def test_a_missing_column_is_named(self) -> None:
        with self.assertRaisesRegex(HartlibError, "car_type"):
            cc.read(self.write("code,description\nXM,boxcar\n"))

    def test_a_repeated_code_names_its_first_line(self) -> None:
        with self.assertRaisesRegex(HartlibError, "line 2"):
            cc.read(self.write("code,description,car_type\nXM,a,Boxcar\nXM,b,Boxcar\n"))

    def test_an_empty_code_stops(self) -> None:
        with self.assertRaisesRegex(HartlibError, "empty"):
            cc.read(self.write("code,description,car_type\n,a,Boxcar\n"))

    def test_extra_cells_stop(self) -> None:
        with self.assertRaisesRegex(HartlibError, "more cells"):
            cc.read(self.write("code,description,car_type\nXM,a,Boxcar,x\n"))

    def test_a_missing_file_is_a_hartlib_error(self) -> None:
        with self.assertRaises(HartlibError):
            cc.read(Path(tempfile.gettempdir()) / "no-such-car-codes.csv")


if __name__ == "__main__":
    unittest.main()
