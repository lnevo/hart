"""Callers of hartlib.ops read through the subpackage (wiki/decisions/ADR-044-platform-domains.md)."""

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline", "ops/hart-ops/publications")

import hartlib.operations  # noqa: E402
import operator_sheet_data  # noqa: E402
from drift_kinds import loco  # noqa: E402
from hartlib.ops import operations  # noqa: E402


class OpsLibraryCallersTest(unittest.TestCase):
    def test_the_old_name_is_the_subpackage_module(self) -> None:
        self.assertIs(hartlib.operations, operations)
        self.assertEqual(operations.__name__, "hartlib.ops.operations")

    def test_loco_drift_reads_the_loco_master_and_engine_roster_through_operations(self) -> None:
        self.assertIs(loco.operations, operations)
        self.assertEqual(loco.LOCO_MASTER, operations.LOCOS_CSV)
        self.assertEqual(loco.ENGINE_ROSTERS, (operations.ROSTERS["engines"],))

    def test_the_operator_sheet_reads_the_industry_sheet_through_operations(self) -> None:
        self.assertIs(operator_sheet_data.operations, operations)
        self.assertEqual(operator_sheet_data._SHEET, operations.read_industry_sheet())


if __name__ == "__main__":
    unittest.main()
