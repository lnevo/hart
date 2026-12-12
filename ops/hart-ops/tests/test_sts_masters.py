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

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/sts")

import sts_snapshot  # noqa: E402

DATA = sts_snapshot.OPS_DATA
SNAP = sts_snapshot.SNAPSHOT_DIR
# Master columns that have no snapshot field of the same name, by kind. Every other column is compared.
NOT_COMPARED: dict[str, list[str]] = {"locations": [], "shipments": [], "stations": [], "jobs": []}
# The master's fields that STS does not carry yet, by kind: {(key, column): what the snapshot holds}. Empty
# since the 2026-11-29 push of rulings 33 and 34; a master change waiting for sts_push goes here until it is sent.
PENDING_PUSH: dict[str, dict[tuple[str, str], str]] = {}


def snapshot_rows(kind: str) -> list[dict]:
    return json.loads((SNAP / f"{kind}.json").read_text(encoding="utf-8"))


def master_rows(name: str) -> list[dict]:
    with (DATA / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


class TheMastersAgreeWithTheSnapshot(unittest.TestCase):
    def test_compare_shows_only_the_pending_push(self):
        out = io.StringIO()
        masters = sts_snapshot.master_kinds(
            sts_snapshot.LOCATIONS_MASTER,
            sts_snapshot.SHIPMENTS_MASTER,
            sts_snapshot.STATIONS_MASTER,
            sts_snapshot.JOBS_MASTER,
        )
        code = sts_snapshot.compare(SNAP, masters, out=out)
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
