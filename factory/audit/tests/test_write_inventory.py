"""write_inventory.py --check: the committed v86 is what the sources give, and a changed cell makes it stale.

The committed workbook is the golden copy of the wiring model's sheets, which the deck and the viewer data read too."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from openpyxl import load_workbook

SCRIPT = Path(__file__).resolve().parents[3] / "docs/wiring/scripts/write_inventory.py"
SPEC = importlib.util.spec_from_file_location("write_inventory", SCRIPT)
WI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WI)


class Check(unittest.TestCase):
    def check(self) -> int:
        with contextlib.redirect_stdout(io.StringIO()):
            return WI.main(["--check"])

    def test_the_committed_workbook_is_current(self) -> None:
        self.assertEqual(self.check(), 0)

    def test_a_changed_cell_is_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wb = load_workbook(WI.OUT)
            wb["DNOU8"]["E2"] = "moved"
            wb.save(stale := Path(tmp) / WI.OUT.name)
            with mock.patch.object(WI, "OUT", stale):
                self.assertEqual(self.check(), 1)


if __name__ == "__main__":
    unittest.main()
