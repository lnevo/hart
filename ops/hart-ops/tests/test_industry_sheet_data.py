"""The operator sheet's industry columns agree with the spots: every industry of spot_assignments.csv has an
industries.csv row whose name is the spots' Industry and a waybill order (the sheet and the waybill decks key spots
by that name), every sheet industry has its history notes, and every spot usage has a label (spot_usages.csv). A one-sided
rename in one file fails here instead of crashing the sheet build or dropping a page."""

from __future__ import annotations

import csv
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

use("ops/lib")

REPO = REPO_ROOT
from hartops import operations  # noqa: E402

SPOTS = operations.HART_OPS_DATA / "spot_assignments.csv"
# why: industries.columns.csv's waybill_order: Shenango Coke Works has no waybills; its spots are its tracks K-1 and K-2
NO_WAYBILLS = {"shenango"}


def spot_rows() -> list[dict[str, str]]:
    with SPOTS.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class SheetMatchesSpots(unittest.TestCase):
    def setUp(self) -> None:
        self.sheet = {r.industry_id: r for r in operations.read_industry_sheet()}
        self.spots = spot_rows()

    def test_every_spot_industry_is_on_the_sheet_by_the_same_name_with_a_waybill_order(self):
        for row in self.spots:
            r = self.sheet.get(row["industry_id"])
            self.assertIsNotNone(r, f"{row['industry_id']} has spots but no industries.csv row")
            assert r is not None
            self.assertEqual(
                r.name,
                row["Industry"],
                f"{row['industry_id']}: industries.csv's name is {r.name!r}, the spots' "
                f"{row['Industry']!r}; the sheet and the waybills key spots by this name",
            )
            if row["industry_id"] not in NO_WAYBILLS:
                self.assertIsNotNone(r.waybill_order, f"{row['industry_id']} has spots but no waybill_order")

    def test_every_spot_usage_has_a_label(self):
        labels = operations.read_spot_usages()
        self.assertEqual(sorted({r["Usage"].lower() for r in self.spots} - set(labels)), [])


class HistoryOfTheRealFile(unittest.TestCase):
    """industry_history.csv as committed: check_data.py holds it to its sidecar, and the reader's own rules (an era
    that ends before it starts, an industry with no row, a year that is not four digits) are held here."""

    def test_the_reader_takes_the_file(self):
        rows = operations.read_industry_history()
        self.assertEqual(sorted(rows), sorted(self.industries()))

    def test_a_row_its_own_source_doubts_is_not_yes(self):
        doubt = ("in no source", "against it:", "sources differ")
        for rows in operations.read_industry_history().values():
            for r in rows:
                if r.verified == "yes":
                    said = [d for d in doubt if d in r.source or d in r.owner_name]
                    self.assertEqual(said, [], f"{r.industry_id} line {r.line} is yes, but its cells say {said}")

    @staticmethod
    def industries() -> list[str]:
        with operations.INDUSTRIES.open(newline="", encoding="utf-8") as fh:
            return [row["industry_id"] for row in csv.DictReader(fh)]


if __name__ == "__main__":
    unittest.main()
