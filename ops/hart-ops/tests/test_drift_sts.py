"""Tests of make drift against the STS snapshot, and of its cars.json (docs/data/drift.md)."""

import csv
import json
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, UTC
from pathlib import Path
from typing import Any, cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline", "ops/hart-ops/sts")

import drift  # noqa: E402
import sts_snapshot  # noqa: E402
from car_live_sts import LiveCar, live_sts_diffs  # noqa: E402
from car_records import CarRow  # noqa: E402
from car_repo import row_id  # noqa: E402
from drift_kinds import sts  # noqa: E402

PASSENGERS = frozenset({"Caboose", "Coach"})


def car_row(road: str, number: str, car_type: str = "Boxcar", length: str = "40") -> CarRow:
    return cast(
        CarRow,
        {
            "roster_id": f"{road}{number}",
            "roster_road": road,
            "road_number": number,
            "car_type": car_type,
            "roster_length_ft": length,
        },
    )


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def write_json(path: Path, value: Any) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.snap = self.dir / "snap"
        self.snap.mkdir()
        write_json(self.snap / "meta.json", {"stack": "live", "taken_at": "2026-12-08T10:00:00Z"})


class MasterSideTests(Fixture):
    def setUp(self) -> None:
        super().setUp()
        self.master = write_csv(
            self.dir / "locations.csv",
            ["code", "track", "color"],
            [["SCULLY-1", "1", "orange"], ["NEV-1", "2", "blue"], ["GONE-1", "3", "red"]],
        )
        write_json(
            self.snap / "locations.json",
            [
                {"id": 1, "code": "SCULLY-1", "track": "1", "color": "orange", "station": 2},
                {"id": 2, "code": "NEV-1", "track": "2", "color": "green", "station": 3},
                {"id": 3, "code": "NEW-1", "track": "9", "color": "", "station": 3},
                {"id": 4, "code": "NEW-1", "track": "9", "color": "", "station": 3},
                {"id": 5, "code": "", "track": "", "color": "", "station": 3},
            ],
        )

    def side(self, master: Path | None = None) -> drift.Side:
        return sts.master_side(self.snap, "locations", master or self.master, "code")

    def test_missing_extra_fields_and_duplicates_as_sts_compare_reports_them(self) -> None:
        side = self.side()
        report = sts_snapshot.compare_kind(
            "locations", self.master, sts_snapshot.read_snapshot_kind(self.snap, "locations")
        )
        self.assertEqual((side.kind, side.compared, side.count), ("STS location", True, 5))
        self.assertEqual(side.missing, report.only_master)
        self.assertEqual(side.missing, ["GONE-1"])
        self.assertEqual(side.extra, ["NEW-1"])
        self.assertEqual(side.mismatches, [{"car_id": "NEV-1", "field": "color", "repo": "blue", "tool": "green"}])
        self.assertEqual(side.duplicates, ["(no id)", "NEW-1"])
        self.assertTrue(side.path.endswith("snap/locations.json"))

    def test_a_master_column_the_snapshot_lacks_is_named_not_compared(self) -> None:
        master = write_csv(self.dir / "m.csv", ["code", "track", "notes"], [["SCULLY-1", "1", "x"]])
        self.assertIn("not compared (no such field in the snapshot): notes", self.side(master).note)

    def test_no_master_yet_is_not_compared(self) -> None:
        side = self.side(self.dir / "absent.csv")
        self.assertFalse(side.compared)
        self.assertIn("no master yet", side.note)

    def test_a_snapshot_kind_file_missing_is_not_compared(self) -> None:
        side = sts.master_side(self.snap, "jobs", self.master, "name")
        self.assertFalse(side.compared)
        self.assertIn("jobs.json", side.note)

    def test_a_repeated_master_key_is_not_compared_and_does_not_stop_the_report(self) -> None:
        master = write_csv(self.dir / "m.csv", ["code", "track"], [["SCULLY-1", "1"], ["SCULLY-1", "2"]])
        side = self.side(master)
        self.assertFalse(side.compared)
        self.assertIn("repeated", side.note)

    def test_the_kinds_and_totals_reach_the_json_summary(self) -> None:
        masters = [("locations", self.master, "code")]
        sides = sts.sts_sides(self.snap, masters, car_rows=list, passenger_types=lambda: (PASSENGERS, ""))
        summary = drift.summary(sides)
        self.assertEqual(
            summary["STS location"], {"not_compared": 0, "duplicates": 2, "missing": 1, "extra": 1, "mismatches": 1}
        )
        self.assertIn("Total STS locations: 1 missing, 1 not in the master", "\n".join(drift.report(sides)))
        json.dumps(summary)

    def test_without_meta_json_every_sts_side_is_not_compared(self) -> None:
        (self.snap / "meta.json").unlink()
        sides = sts.sts_sides(self.snap, [("locations", self.master, "code")], car_rows=list)
        self.assertEqual(
            [(s.kind, s.compared) for s in sides],
            [(k, False) for k in ("loco", "car", "STS location", "STS shipment", "STS station", "STS job")],
        )

    def test_the_default_masters_are_the_ones_sts_compare_reads(self) -> None:
        with unittest.mock.patch.object(sts, "master_side", lambda snap, kind, master, key: (kind, master)):
            sides = sts.sts_sides(self.snap, car_rows=list, passenger_types=lambda: (PASSENGERS, ""))
        self.assertEqual(sides[2:], [(kind, master) for kind, master, _ in sts_snapshot.master_kinds()])


class CarSideTests(Fixture):
    def setUp(self) -> None:
        super().setUp()
        self.rows = [
            car_row("NW", "123"),
            car_row("PRR", "5", "Gondola", "52"),
            car_row("WM", "7"),
            car_row("RDG", "92800", "Caboose"),
            car_row("BO", "2235", "Locomotive"),
        ]

    def side(
        self,
        cars: list[dict[str, Any]] | None,
        passengers: frozenset[str] | None = PASSENGERS,
        ready: frozenset[str] | None = None,
    ) -> drift.Side:
        if cars is not None:
            write_json(self.snap / "cars.json", cars)
        everyone = frozenset(row_id(r) for r in self.rows)
        return sts.car_side(
            self.snap,
            self.rows,
            lambda: (passengers, "no seed here"),
            lambda: (everyone if ready is None else ready, ""),
        )

    def test_identity_drift_and_session_state_left_out(self) -> None:
        side = self.side(
            [
                {
                    "id": 1,
                    "reporting_marks": "NW123",
                    "remarks": "Boxcar 40ft",
                    "current_location_id": 9,
                    "status": "Loaded",
                },
                {"id": 2, "reporting_marks": "PRR5", "remarks": "Gondola 50ft", "car_code_id": 3},
                {"id": 3, "reporting_marks": "LV1", "remarks": "Boxcar 40ft"},
                {"id": 4, "reporting_marks": "LV1", "remarks": "Boxcar 40ft"},
                {"id": 5, "reporting_marks": "", "remarks": ""},
            ]
        )
        self.assertEqual((side.kind, side.name, side.compared, side.count), ("car", "STS cars", True, 5))
        self.assertEqual(side.missing, ["WM7"])
        self.assertEqual(side.extra, ["LV1"])
        self.assertEqual(
            side.mismatches, [{"car_id": "PRR5", "field": "remarks", "repo": "Gondola 52ft", "tool": "Gondola 50ft"}]
        )
        self.assertEqual(side.duplicates, ["(no id)", "LV1"])
        self.assertIn("car code is not compared", side.note)

    def test_passenger_cars_and_locomotives_are_not_expected_in_sts(self) -> None:
        side = self.side([])
        self.assertNotIn("RDG92800", side.missing)
        self.assertNotIn("BO2235", side.missing)
        self.assertIn("RDG92800", self.side([], frozenset()).missing)

    def test_the_same_remarks_rule_as_compare_live_sts(self) -> None:
        cars = [{"id": 2, "reporting_marks": "PRR5", "remarks": "Gondola 50ft"}]
        live = [LiveCar.from_api(c, "x") for c in cars]
        diffs = [d._asdict() for d in live_sts_diffs(self.rows, live, PASSENGERS)]
        self.assertEqual(self.side(cars).mismatches, diffs)

    def test_a_master_car_not_ready_for_sts_is_not_expected_there(self) -> None:
        """The seed sends a car with a photo; NW123 has none in this fixture, so STS lacking it is no drift."""
        side = self.side([], ready=frozenset({"PRR5", "WM7"}))
        self.assertEqual(sorted(side.missing), ["PRR5", "WM7"])
        self.assertIn("1 master cars are not ready for STS and are left out", side.note)

    def test_a_car_in_sts_that_is_not_ready_is_still_listed(self) -> None:
        side = self.side([{"id": 1, "reporting_marks": "NW123", "remarks": "Boxcar 40ft"}], ready=frozenset())
        self.assertEqual(side.extra, ["NW123"])

    def test_no_rule_for_which_cars_go_to_sts_is_not_compared(self) -> None:
        write_json(self.snap / "cars.json", [])
        side = sts.car_side(self.snap, self.rows, lambda: (PASSENGERS, ""), lambda: (None, "no photos here"))
        self.assertFalse(side.compared)
        self.assertIn("no photos here", side.note)

    def test_no_cars_json_is_not_compared(self) -> None:
        side = self.side(None)
        self.assertFalse(side.compared)
        self.assertIn("make sts-snapshot", side.note)

    def test_no_seed_helpers_is_not_compared(self) -> None:
        side = self.side([], None)
        self.assertFalse(side.compared)
        self.assertIn("no seed here", side.note)

    def test_a_cars_file_that_is_not_a_list_is_not_compared(self) -> None:
        self.assertFalse(self.side(cast(Any, {"data": []})).compared)

    def test_locos_stay_not_compared(self) -> None:
        sides = sts.sts_sides(self.snap, [], car_rows=lambda: self.rows, passenger_types=lambda: (PASSENGERS, ""))
        self.assertEqual([(s.kind, s.compared) for s in sides], [("loco", False), ("car", False)])
        self.assertEqual(sides[0].note, "STS holds no locos")


class FakeApiError(RuntimeError):
    pass


class FakeApi:
    ApiError = FakeApiError

    def __init__(self) -> None:
        self.calls: list[str] = []

    def base_url(self) -> str:
        return "http://localhost:8980/sts/api/v1"

    def get(self, path: str) -> Any:
        self.calls.append(path)
        return {"/health": {"stack": "uat"}, "/settings": []}[path]

    def get_all(self, path: str) -> Any:
        self.calls.append(path)
        cars = [
            {"id": 9, "reporting_marks": "NW123", "owner": "A Person", "remarks": "Boxcar 40ft"},
            {"id": 2, "reporting_marks": "PRR5", "api_token": "x", "remarks": "Gondola 52ft"},
        ]
        return {"/stations": [{"id": 1, "name": "Neville", "instructions": ""}], "/cars": cars}.get(path, [])


class FakeSync:
    def fetch_job_details(self) -> list[Any]:
        return []

    def fetch_jobs(self, details: list[Any]) -> list[Any]:
        return []

    def fetch_pickup_criteria(self, details: list[Any]) -> list[Any]:
        return []

    def fetch_locations(self) -> list[Any]:
        return []

    def fetch_lookup_maps(self) -> tuple[dict[int, str], ...]:
        return {}, {}, {}

    def fetch_shipments(self, *maps: Any) -> list[Any]:
        return []


class PullCarsTests(unittest.TestCase):
    def test_pull_writes_cars_json_from_get_cars_by_id_without_owners_or_tokens(self) -> None:
        api = FakeApi()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "snap"
            counts = sts_snapshot.pull(
                out,
                helpers=lambda: (api, FakeSync()),
                operating=lambda: None,
                now=lambda: datetime(2026, 12, 8, tzinfo=UTC),
            )
            cars = json.loads((out / "cars.json").read_text(encoding="utf-8"))
            meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
        self.assertIn("/cars", api.calls)
        self.assertEqual([c["id"] for c in cars], [2, 9])
        self.assertNotIn("owner", json.dumps(cars))
        self.assertNotIn("api_token", json.dumps(cars))
        self.assertEqual((counts["cars"], meta["counts"]["cars"]), (2, 2))

    def test_cars_is_a_snapshot_kind_and_the_pull_stays_get_only(self) -> None:
        self.assertIn("cars", sts_snapshot.KINDS)
        with sts_snapshot.read_only_requests(), self.assertRaises(sts_snapshot.SnapshotError):
            import urllib.request

            urllib.request.urlopen(urllib.request.Request("http://localhost/cars/1", method="PATCH"))


if __name__ == "__main__":
    unittest.main()
