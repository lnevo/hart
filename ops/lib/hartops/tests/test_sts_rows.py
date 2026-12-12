"""hartops.sts_rows, kept importable from hartops.operations (wiki/decisions/ADR-039-data-masters-in-git.md)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartops import operations, sts_rows  # noqa: E402

NAMES = ("StsStation", "StsLocation", "StsShipment", "StsJob", "StsMasters")


class StsRowsTest(unittest.TestCase):
    def test_operations_names_are_the_sts_rows_types(self) -> None:
        for name in NAMES:
            with self.subTest(name=name):
                self.assertIs(getattr(operations, name), getattr(sts_rows, name))

    def test_rows_are_frozen(self) -> None:
        job = operations.StsJob("CR-1", "a job")
        with self.assertRaises(AttributeError):
            job.name = "CR-2"  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
