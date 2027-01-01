"""industry_facts: what stops the build of its spots, traffic, parties and history (rulings 7 and 8),
and the crew master and operator sheet views built from them."""

import copy
import csv
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

PUB = REPO_ROOT / "ops/hart-ops/publications"
use("ops/hart-ops/publications")

import crew_master as cm  # noqa: E402
import industry_facts as f  # noqa: E402
from crew_schema import problems  # noqa: E402
from hartops import operations  # noqa: E402

MASTER = cm.load()


class RealMasters(unittest.TestCase):
    def test_unknown_station_is_a_named_error(self):
        with self.assertRaises(f.FactsError):
            f.parties("Nowhere-PA")

    def test_format_spots(self):
        self.assertEqual(f.format_spots([3, 1, 2, 5]), "1-3, 5")


class Customers(unittest.TestCase):
    """The cards on the Destinations page."""

    def test_every_offsite_name_has_a_card_with_waybills(self):
        cards = f.customers()
        names = {n for s in ("Mckeesport-PA", "McKees Rocks-PA") for side in f.parties(s) for n in side}
        self.assertEqual(names - set(cards), set())
        self.assertTrue(all(c["bills"] for c in cards.values()))

    def test_every_logo_is_on_the_site(self):
        logos = REPO_ROOT / "www/assets/logos/customers"
        self.assertEqual({c["logo"] for c in f.customers().values() if "logo" in c}, {p.stem for p in logos.glob("*")})

    def test_every_row_of_facts_names_a_customer(self):
        self.assertEqual(set(operations.read_customers()) - set(f.customers()), set())


class Mismatch(unittest.TestCase):
    """A location whose spot disagrees with spot_assignments.csv stops the build and names both files."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.spots = Path(tmp.name) / "spot_assignments.csv"
        shutil.copy(f.SPOTS, self.spots)
        f._tables.cache_clear()
        self.addCleanup(f._tables.cache_clear)

    def rewrite(self, edit):
        with self.spots.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        rows = edit(rows)
        with self.spots.open("w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    def test_an_industry_with_no_numbered_spots_has_no_spot_table(self):
        self.rewrite(lambda rows: [r for r in rows if r["industry_id"] != "shenango"])
        with mock.patch.object(f, "SPOTS", self.spots), self.assertRaises(f.FactsError) as caught:
            f.spots("shenango")
        name = f._industry("shenango").name
        self.assertIn(f"spot_assignments.csv: shenango ({name}) has no row", str(caught.exception))
        for loc in f.locations("shenango"):
            self.assertIn(f"{loc['code']} (spot {loc['spot']!r})", str(caught.exception))

    def test_a_spot_missing_from_spot_assignments(self):
        self.rewrite(lambda rows: [r for r in rows if not (r["industry_id"] == "aristech" and r["Spot #"] == "3")])
        with mock.patch.object(f, "SPOTS", self.spots), self.assertRaises(f.FactsError) as caught:
            f.spots("aristech")
        self.assertIn("ARIS-PELLETS", str(caught.exception))

    def test_a_working_usage_with_no_sts_location(self):
        def edit(rows):
            rows.append({**rows[0], "industry_id": "aristech", "Spot #": "8", "Usage": "Coal Unload"})
            return rows

        self.rewrite(edit)
        with mock.patch.object(f, "SPOTS", self.spots), self.assertRaises(f.FactsError) as caught:
            f.spots("aristech")
        self.assertIn("Coal Unload has no STS location", str(caught.exception))

    def test_a_blank_spot_number_in_spot_assignments(self):
        def edit(rows):
            next(r for r in rows if r["industry_id"] == "aristech")["Spot #"] = ""
            return rows

        self.rewrite(edit)
        with mock.patch.object(f, "SPOTS", self.spots), self.assertRaises(f.FactsError) as caught:
            f.spots("aristech")
        self.assertIn(
            "spot_assignments.csv: aristech Pellet Unload has Spot # '', not a whole number", str(caught.exception)
        )

    def edited_locations(self, edit):
        """f._tables with edit(locations) applied to a copy of sts_locations.csv's rows."""
        tables = list(f._tables())
        tables[1] = copy.deepcopy(tables[1])
        edit(tables[1])
        return mock.patch.object(f, "_tables", lambda: tuple(tables))

    def test_two_locations_with_one_usage(self):
        def edit(locs):
            loc = next(r for r in locs if r["code"] == "ARIS-CHEMICAL")
            loc["rpt_station"] = "Aristech Plastics, Pellet Unload"

        with self.edited_locations(edit), self.assertRaises(f.FactsError) as caught:
            f.spots("aristech")
        self.assertIn(
            "ARIS-CHEMICAL and ARIS-PELLETS both give aristech the usage Pellet Unload", str(caught.exception)
        )

    def test_a_blank_spot_in_sts_locations(self):
        def edit(locs):
            next(r for r in locs if r["code"] == "ARIS-PELLETS")["spot"] = " "

        with self.edited_locations(edit), self.assertRaises(f.FactsError) as caught:
            f.spots("aristech")
        self.assertIn("ARIS-PELLETS has spot ' ', which names no spot number", str(caught.exception))


class CrewMasterView(unittest.TestCase):
    def test_schema_refuses_facts_in_the_master(self):
        m = copy.deepcopy(MASTER)
        m["spotsheet"]["industries"][0]["traffic"] = "Pellets in."
        m["spotsheet"]["industries"][1]["spots"] = [["1", "x", "y", "z", "w"]]
        m["spotsheet"]["offline"][0]["inbound"] = ["Acme"]
        del m["spotsheet"]["offline"][1]["party_station"]
        out = problems(m, cm.read_industries())
        self.assertIn("spot sheet industry 'aristech': traffic comes from sts_shipments.csv, not the crew master", out)
        self.assertTrue(any(p.startswith("spot sheet industry 'stucki': spots come from") for p in out), out)
        self.assertIn(
            "spot sheet interchange 'scully': inbound come from the STS party station's shipments, not the crew master",
            out,
        )
        self.assertIn(
            "spot sheet interchange 'demmler': no party_station (the STS station of its offline shippers "
            "and receivers)",
            out,
        )


if __name__ == "__main__":
    unittest.main()
