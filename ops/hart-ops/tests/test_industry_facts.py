"""industry_facts: each island industry's spots, traffic, parties and history from the masters (rulings 7 and 8),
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

MASTER = cm.load()


class RealMasters(unittest.TestCase):
    def test_aristech_spots_come_from_its_sts_locations(self):
        rows = f.spots("aristech")
        self.assertEqual([r.spot for r in rows], ["1-3", "4-5", "6", "7"])
        self.assertEqual(rows[0], f.Spot("1-3", "Pellet Unloading", ("Covered Hopper",), ("Plastic Pellets",), (), ""))
        self.assertEqual(rows[2].outbound, ("Plastic Resins",))
        self.assertEqual(rows[3].idle, "off spot")

    def test_an_industry_with_no_numbered_spots_has_no_spot_table(self):
        with f.SPOTS.open(newline="", encoding="utf-8") as fh:
            self.assertNotIn("shenango", {r["industry_id"] for r in csv.DictReader(fh)})
        with self.assertRaises(f.FactsError) as caught:
            f.spots("shenango")
        name = f._industry("shenango").name
        self.assertIn(f"spot_assignments.csv: shenango ({name}) has no row", str(caught.exception))
        for loc in f.locations("shenango"):
            self.assertIn(f"{loc['code']} (spot {loc['spot']!r})", str(caught.exception))

    def test_every_industry_has_an_sts_location_by_its_name(self):
        # locations() matches sts_locations.csv remarks to industries.csv name; a rename of one alone empties it
        for industry in f._tables()[0]:
            with self.subTest(industry.industry_id):
                self.assertTrue(f.locations(industry.industry_id), f"no STS location has remarks == {industry.name!r}")

    def test_a_supplier_of_the_same_name_is_not_a_location_of_the_industry(self):
        # KOSMOSCE-CEMT is Kosmos Cement (Canton, OH), a McKees Rocks-PA party on a Staging track
        self.assertNotIn("KOSMOSCE-CEMT", [loc["code"] for loc in f.locations("kosmos")])

    def test_traffic_names_each_commodity_once_with_its_car_codes(self):
        self.assertEqual(
            f.traffic("aristech"), "Plastic pellets (HP) and process chemicals (TA) in; plastic resins (XM) out."
        )
        self.assertEqual(f.traffic("ferrellgas"), "LPG (TA) in; empties out.")

    def test_parties_leave_out_interchange_traffic(self):
        suppliers, customers = f.parties("Mckeesport-PA")
        self.assertIn("Dow Chemical (Midland, MI)", suppliers)
        self.assertNotIn("Calgon Corp (Columbus, OH)", suppliers)  # only IX-CARBON-CORP-HOUGHTON ships from it
        self.assertIn("U.S. Steel Edgar Thomson Works (Braddock, PA)", customers)

    def test_unknown_station_is_a_named_error(self):
        with self.assertRaises(f.FactsError):
            f.parties("Nowhere-PA")

    def test_history_prints_only_verified_rows(self):
        with open(f.HISTORY, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        for iid in ("aristech", "stucki", "ferrellgas"):
            want = [r["text"] for r in rows if r["industry_id"] == iid and r["verified"] == "yes"]
            self.assertEqual(f.history(iid), want)
        self.assertEqual(f.history("ferrellgas"), [])  # its three rows come from STS only

    def test_format_spots(self):
        self.assertEqual(f.format_spots([3, 1, 2, 5]), "1-3, 5")

    def test_car_types_name_a_loaded_or_empty_hopper_hopper(self):
        self.assertEqual(f.car_types("Loaded Hopper; Empty Hopper"), ("Hopper",))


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
    def view(self):
        return cm.site_view(MASTER, cm.read_industries(), ("1", "2026-01-01"))

    def test_master_holds_no_history_traffic_or_spots(self):
        for ind in MASTER["spotsheet"]["industries"]:
            self.assertFalse({"history", "traffic"} & set(ind), ind["industry_id"])
            self.assertEqual("spots" in ind, "trackHead" in ind, ind["industry_id"])
        for o in MASTER["spotsheet"]["offline"]:
            self.assertFalse({"inbound", "outbound"} & set(o), o["id"])

    def test_site_industry_takes_its_facts_from_the_masters(self):
        site = next(i for i in self.view()["spotsheet"]["industries"] if i["id"] == "aristech")
        self.assertEqual(site["history"], f.history("aristech"))
        self.assertEqual(site["traffic"], f.traffic("aristech") + " NVL serves the plant.")
        self.assertEqual(
            site["spots"][0], ["1-3", "Pellet Unloading", "Covered Hopper", "Plastic Pellets", "Empty cars"]
        )
        self.assertEqual(site["spots"][-1][3:], ["None: cars wait here off spot", "None"])
        self.assertNotIn("traffic_note", site)

    def test_site_interchange_yard_lists_its_party_station(self):
        site = {o["id"]: o for o in self.view()["spotsheet"]["offline"]}
        self.assertEqual((site["scully"]["inbound"], site["scully"]["outbound"]), f.parties("McKees Rocks-PA"))
        self.assertNotIn("party_station", site["scully"])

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

    def test_brick_and_plane_sheet_names_both_interlockings(self):
        self.assertEqual(MASTER["sheets"]["brick-and-plane"][1], "Brick: Switches 1 and 3; Plane: Switch 5")


if __name__ == "__main__":
    unittest.main()
