"""The copies of ops/hart-ops/data/industries.csv agree with it (ADR-039).

check_data.py checks each industry_id exists. This checks what a single-column ref cannot: that a row's name
is its id's name (the accurate name, which STS prints; R34) and that a waybill's spots are spots of its industry.
"""

import csv
import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
DATA = ROOT / "ops" / "hart-ops" / "data"
INTERCHANGE_HEADER = "INTERCHANGE"  # the industry cell of the interchange rows of HART_Spot_Waybills.csv


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _spots(label: str) -> set[int]:
    """1-3,5 -> {1, 2, 3, 5}; the ranges the spots column of HART_Spot_Waybills.csv holds."""
    out: set[int] = set()
    for part in re.split(r"[,\s]+", label.strip()):
        if "-" in part:
            lo, hi = part.split("-", 1)
            out.update(range(int(lo), int(hi) + 1))
        elif part:
            out.add(int(part))
    return out


class IndustryCopies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master = {r["industry_id"]: r for r in _rows(DATA / "industries.csv")}
        cls.spots = _rows(DATA / "spot_assignments.csv")
        cls.waybills = _rows(DATA / "HART_Spot_Waybills.csv")

    def test_ids_and_slugs_are_lower_case_and_slugs_unique(self):
        for iid, row in self.master.items():
            self.assertRegex(iid, r"^[a-z][a-z0-9-]*$")
            self.assertRegex(row["slug"], r"^[a-z][a-z0-9-]*$")
        slugs = [r["slug"] for r in self.master.values()]
        self.assertEqual(len(slugs), len(set(slugs)), slugs)

    def test_spot_names_match_their_id(self):
        bad = [
            (r["industry_id"], r["Industry"])
            for r in self.spots
            if self.master[r["industry_id"]]["name"] != r["Industry"]
        ]
        self.assertEqual(bad, [])

    def test_waybill_names_match_their_id(self):
        """Interchange traffic belongs to no industry: no id, INTERCHANGE on the card."""

        def ok(r: dict[str, str]) -> bool:
            if r["traffic"] == "interchange":
                return r["industry_id"] == "" and r["industry"] == INTERCHANGE_HEADER
            return self.master[r["industry_id"]]["name"] == r["industry"]

        bad = [(r["card_id"], r["traffic"], r["industry_id"], r["industry"]) for r in self.waybills if not ok(r)]
        self.assertEqual(bad, [])

    def test_interchange_traffic_is_the_interchange_cards(self):
        self.assertEqual(
            [r["card_id"] for r in self.waybills if r["traffic"] == "interchange"],
            [r["card_id"] for r in self.waybills if r["card_kind"] == "interchange"],
        )

    def test_waybill_spots_are_spots_of_their_industry(self):
        have = {(r["industry_id"], int(r["Spot #"])) for r in self.spots}
        bad = [
            (r["card_id"], r["industry_id"], n)
            for r in self.waybills
            if r["card_kind"] in ("loaded", "inbound_empty")
            for n in sorted(_spots(r["spots"]))
            if (r["industry_id"], n) not in have
        ]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
