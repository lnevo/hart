from __future__ import annotations

import dataclasses
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import operations, sts_rows  # noqa: E402


class StsRowsTest(unittest.TestCase):
    def test_each_row_type_has_its_columns_in_order(self) -> None:
        for kind, cols in (
            (sts_rows.StsStation, sts_rows.STS_STATION_COLUMNS),
            (sts_rows.StsLocation, sts_rows.STS_LOCATION_COLUMNS),
            (sts_rows.StsShipment, sts_rows.STS_SHIPMENT_COLUMNS),
            (sts_rows.StsJob, sts_rows.STS_JOB_COLUMNS),
        ):
            self.assertEqual([f.name for f in dataclasses.fields(kind)], cols, kind.__name__)

    def test_operations_names_the_same_objects(self) -> None:
        for name in ("StsStation", "StsShipment", "STS_SHIPMENT_COLUMNS", "SHIPMENT_TIMES", "SHIPMENT_WHOLE"):
            self.assertIs(getattr(operations, name), getattr(sts_rows, name), name)
        self.assertTrue(set(sts_rows.SHIPMENT_WHOLE + sts_rows.SHIPMENT_TIMES) <= set(sts_rows.STS_SHIPMENT_COLUMNS))


if __name__ == "__main__":
    unittest.main()
