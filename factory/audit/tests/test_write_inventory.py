"""write_inventory.py --check: a changed cell makes the committed v86 stale."""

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
    def test_a_changed_cell_is_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wb = load_workbook(WI.OUT)
            wb["DNOU8"]["E2"] = "moved"
            wb.save(stale := Path(tmp) / WI.OUT.name)
            with mock.patch.object(WI, "OUT", stale), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(WI.main(["--check"]), 1)


if __name__ == "__main__":
    unittest.main()
