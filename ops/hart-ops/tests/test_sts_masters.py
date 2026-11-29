"""The STS-shaped masters against the committed STS snapshot: seeded from it, so the comparison is empty (data review R2).

A difference here after a new make sts-snapshot is a change made in STS (or in a master) that the owner decides:
take it into the master, or leave the master and let the push tool (R2b) set STS back.
"""

import csv
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sts"))

import sts_snapshot  # noqa: E402

DATA = sts_snapshot.OPS_DATA
SNAP = sts_snapshot.SNAPSHOT_DIR
# Master columns that have no snapshot field of the same name, by kind. Every other column is compared.
NOT_COMPARED: dict[str, list[str]] = {"locations": [], "shipments": [], "stations": [], "jobs": []}
# The master's fields that STS does not carry yet, by kind: {(key, column): what the snapshot holds}. The accurate
# industry names and the coke customers' names (rulings 33 and 34 of the data review plan) wait for the push
# tool; after the push, a new make sts-snapshot agrees with the master and this list is emptied.
PENDING_PUSH: dict[str, dict[tuple[str, str], str]] = {
    "locations": {
        ("SHEN-COKE-SHIPPING", "rpt_station"): "Neville Island",
        ("SHEN-COKE-SHIPPING", "remarks"): "Shenango Coke Works",
        ("USSTEELE-COKE", "rpt_station"): "U.S. Steel Edgar Thomson Works",
        ("CLEVWORK-COKE", "rpt_station"): "USS Cleveland Works, Cleveland, OH",
        ("CLEVWORK-COKE", "remarks"): "USS Cleveland Works",
        ("STUK-CRANE", "rpt_station"): "A Stucki Co, Crane Track",
        ("STUK-CRANE", "remarks"): "A Stucki Co",
        ("STUK-TEAM", "rpt_station"): "A Stucki Co, Team Track",
        ("STUK-TEAM", "remarks"): "A Stucki Co",
        ("ARIS-CHEMICAL", "rpt_station"): "Aristech Plastics, Chemical Unload",
        ("ARIS-CHEMICAL", "remarks"): "Aristech Plastics",
        ("ARIS-PELLETS", "rpt_station"): "Aristech Plastics, Pellet Unload",
        ("ARIS-PELLETS", "remarks"): "Aristech Plastics",
        ("ARIS-SHIPPING", "rpt_station"): "Aristech Plastics, Shipping Door",
        ("ARIS-SHIPPING", "remarks"): "Aristech Plastics",
        ("CALG-CARBON", "rpt_station"): "Calgon Carbon, Carbon Load",
        ("CALG-CARBON", "remarks"): "Calgon Carbon",
        ("CALG-CHEMICAL", "rpt_station"): "Calgon Carbon, Chemical Unload",
        ("CALG-CHEMICAL", "remarks"): "Calgon Carbon",
        ("CALG-COAL", "rpt_station"): "Calgon Carbon, Coal Unload",
        ("CALG-COAL", "remarks"): "Calgon Carbon",
        ("FERR-LPG", "rpt_station"): "Ferrel Gas, LPG Unload",
        ("FERR-LPG", "remarks"): "Ferrel Gas",
        ("KOSM-AGGREGATE", "rpt_station"): "Kosmos Cement, Aggregate Unload",
        ("KOSM-AGGREGATE", "remarks"): "Kosmos Cement",
        ("KOSM-CEMENT", "rpt_station"): "Kosmos Cement, Cement Unload",
        ("KOSM-CEMENT", "remarks"): "Kosmos Cement",
    },
    "shipments": {
        ("ARIS-PELLETS-IN-DOW", "description"): "Dow Chemical (Midland, MI) to Aristech Plastics",
        ("ARIS-PELLETS-IN-BASF", "description"): "BASF (Wyandotte, MI) to Aristech Plastics",
        ("ARIS-PELLETS-IN-NOVACOR", "description"): "Novacor (Indian Orchard, MA) to Aristech Plastics",
        ("ARIS-CHEM-IN-DOW-EA", "description"): "Dow Chemical (Midland, MI) to Aristech Plastics",
        ("ARIS-CHEM-IN-EXXON", "description"): "Exxon Chemical (Bayonne, NJ) to Aristech Plastics",
        ("ARIS-CHEM-IN-DOW-STY", "description"): "Dow Chemical (Midland, MI) to Aristech Plastics",
        ("ARIS-RESIN-OUT-BEMIS", "description"): "Aristech Plastics to Bemis Company (Flemington, NJ)",
        ("ARIS-RESIN-OUT-OI-TOLEDO", "description"): "Aristech Plastics to Owens-Illinois (Toledo, OH)",
        ("ARIS-RESIN-OUT-OI-OTTAWA", "description"): "Aristech Plastics to Owens-Illinois (Ottawa, IL)",
        ("STUK-STEEL-IN-METAL-SVC", "description"): "Metal Service Co. (Apollo, PA) to A Stucki Co",
        ("STUK-STEEL-IN-ALLEGHENY", "description"): "Allegheny Ludlum (Brackenridge, PA) to A Stucki Co",
        ("STUK-STEEL-IN-REP-STEEL", "description"): "Republic Steel (Cleveland, OH) to A Stucki Co",
        ("STUK-COILS-IN-RYERSON", "description"): "Ryerson Steel Service to A Stucki Co",
        ("STUK-PLATE-IN-WASH-STL", "description"): "Washington Steel (Washington, PA) to A Stucki Co",
        ("STUK-BILLETS-IN-MCCONWAY", "description"): "McConway & Torley (Pittsburgh, PA) to A Stucki Co",
        ("STUK-PARTS-OUT-METAL-SVC", "description"): "A Stucki Co to Metal Service Co. (Apollo, PA)",
        ("STUK-SPRINGS-OUT-PITTS-FORGE", "description"): "A Stucki Co to Pittsburgh Forge (McKees Rocks, PA)",
        ("STUK-COILS-OUT-RYERSON", "description"): "A Stucki Co to Ryerson Steel Service",
        ("CALG-COAL-IN-CONSOL", "description"): "Consol Energy (Pittsburgh, PA) to Calgon Carbon",
        ("CALG-COAL-IN-RP", "description"): "R&P Coal (Brady Twp, PA) to Calgon Carbon",
        ("CALG-COAL-IN-HILLMAN", "description"): "Hillman Coal (Canton Twp, PA) to Calgon Carbon",
        ("CALG-CARBON-OUT-UNIVAR", "description"): "Calgon Carbon to Univar (Salem, MA)",
        ("CALG-CARBON-OUT-CORP", "description"): "Calgon Carbon to Calgon Corp (Columbus, OH)",
        ("CALG-CARBON-OUT-HOUGHTON", "description"): "Calgon Carbon to Houghton Chemical (Allston, MA)",
        ("CALG-CHEM-IN-HOUGHTON", "description"): "Houghton Chemical (Allston, MA) to Calgon Carbon",
        ("CALG-CHEM-IN-GEN-CHEM", "description"): "General Chemical (Parsippany, NJ) to Calgon Carbon",
        ("CALG-CHEM-IN-DOW", "description"): "Dow Chemical (Midland, MI) to Calgon Carbon",
        ("FERR-LPG-IN-TANEYTOWN", "description"): "Ferrellgas Co (Taneytown, MD) to Ferrel Gas",
        ("FERR-LPG-IN-PIPE", "description"): "Ferrellgas pipeline terminal to Ferrel Gas",
        ("KOSM-CEMENT-IN-KOSMOS", "description"): "Kosmos Cement (Canton, OH) to Kosmos Cement",
        ("KOSM-CEMENT-IN-MEDUSA", "description"): "Medusa Cement (Charlevoix, MI) to Kosmos Cement",
        ("KOSM-CEMENT-IN-LEHIGH", "description"): "Lehigh Cement (Mitchell, IN) to Kosmos Cement",
        ("KOSM-AGG-IN-MI-LIME", "description"): "Michigan Limestone (Rogers City, MI) to Kosmos Cement",
        ("KOSM-AGG-IN-US-AGG", "description"): "US Aggregates (Indianapolis, IN) to Kosmos Cement",
        ("KOSM-AGG-IN-MARTIN", "description"): "Martin Marietta (Clairton, PA) to Kosmos Cement",
        ("COKE-USS", "description"): "Shenango Coke Works to U.S. Steel Edgar Thomson Works",
        ("COKE-CLEV", "description"): "Shenango Coke Works to Cleveland Works, Cleveland, OH",
        ("COKE-USS-BULK", "description"): "Shenango Coke Works to U.S. Steel Edgar Thomson Works",
        ("COKE-CLEV-BULK", "description"): "Shenango Coke Works to Cleveland Works, Cleveland, OH",
        ("COKE-RELOAD-SHEN", "description"): "South Yard Scale to Shenango Coke Works",
        ("COAL-SHEN-CONSOL", "description"): "Consol Energy (Pittsburgh, PA) to Shenango Coke Works",
        ("COAL-SHEN-BAILEY", "description"): "Consol Bailey Mine (Greene Co, PA) to Shenango Coke Works",
    },
}


def snapshot_rows(kind: str) -> list[dict]:
    return json.loads((SNAP / f"{kind}.json").read_text(encoding="utf-8"))


def master_rows(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


class TheMastersAgreeWithTheSnapshot(unittest.TestCase):
    def test_compare_shows_only_the_pending_push(self):
        out = io.StringIO()
        code = sts_snapshot.compare(SNAP, sts_snapshot.LOCATIONS_MASTER, sts_snapshot.SHIPMENTS_MASTER,
                                    sts_snapshot.STATIONS_MASTER, sts_snapshot.JOBS_MASTER, out=out)
        self.assertEqual(code, 1 if PENDING_PUSH else 0, out.getvalue())
        for kind in NOT_COMPARED:
            self.assertIn(f"{kind}: ", out.getvalue())
        self.assertNotIn("no master yet", out.getvalue())

    def test_each_kind_compares_every_column(self):
        for kind, master, key in sts_snapshot.master_kinds():
            with self.subTest(kind=kind):
                report = sts_snapshot.compare_kind(kind, master, snapshot_rows(kind), key)
                self.assertFalse(report.missing_master)
                self.assertEqual(report.not_compared, NOT_COMPARED[kind])
                self.assertEqual((report.only_master, report.only_sts), ([], []))
                want = PENDING_PUSH.get(kind, {})
                self.assertEqual({(c, col): sts for c, col, _, sts in report.diffs}, want)

    def test_each_master_has_every_snapshot_row(self):
        for kind, master, key in sts_snapshot.master_kinds():
            with self.subTest(kind=kind):
                names = [r[key] for r in master_rows(master.name)]
                self.assertEqual(sorted(names), sorted(str(r[key]) for r in snapshot_rows(kind)))

    def test_station_name_is_the_station_sts_gives(self):
        """station_name stands for STS's station id: each name is one snapshot station, the one the id names."""
        ids = {s["name"]: s["id"] for s in snapshot_rows("stations")}
        live = {r["code"]: r["station"] for r in snapshot_rows("locations")}
        for row in master_rows("sts_locations.csv"):
            self.assertEqual(ids[row["station_name"]], live[row["code"]], row["code"])


class TheShipments(unittest.TestCase):
    def setUp(self):
        self.rows = master_rows("sts_shipments.csv")

    def test_commodity_and_car_code_are_in_sts(self):
        commodities = {c["code"] for c in snapshot_rows("commodities")}
        car_codes = {c["code"] for c in snapshot_rows("car_codes")}
        for row in self.rows:
            self.assertIn(row["commodity"], commodities, row["code"])
            self.assertIn(row["car_code"], car_codes, row["code"])

    def test_interchange_is_one_kind_of_shipment_row(self):
        """Ruling 3: the 30 IX- shipments sit in the same file, each between two locations of sts_locations.csv."""
        codes = {r["code"] for r in master_rows("sts_locations.csv")}
        ix = [r for r in self.rows if r["code"].startswith("IX-")]
        self.assertEqual(len(ix), 30)
        for row in ix:
            self.assertIn(row["loading_location"], codes)
            self.assertIn(row["unloading_location"], codes)

    def test_amounts_and_intervals_are_in_order(self):
        for row in self.rows:
            self.assertLessEqual(float(row["min_interval"]), float(row["max_interval"]), row["code"])
            self.assertLessEqual(int(row["min_amount"]), int(row["max_amount"]), row["code"])


class TheText(unittest.TestCase):
    def test_job_and_station_text_is_kept_as_sts_gives_it(self):
        jobs = {j["name"]: j["description"] for j in snapshot_rows("jobs")}
        self.assertEqual({r["name"]: r["description"] for r in master_rows("sts_jobs.csv")}, jobs)
        stations = {s["name"]: s["instructions"] or "" for s in snapshot_rows("stations")}
        self.assertEqual({r["name"]: r["instructions"] for r in master_rows("sts_stations.csv")}, stations)

    def test_no_owner_or_token_column(self):
        for name in ("sts_locations.csv", "sts_shipments.csv", "sts_stations.csv", "sts_jobs.csv"):
            with (DATA / name).open(encoding="utf-8", newline="") as fh:
                header = next(csv.reader(fh))
            self.assertEqual([c for c in header if sts_snapshot.secret_name(c)], [], name)


if __name__ == "__main__":
    unittest.main()
