"""hartops.operations readers of the car master, the two card queues and the four STS masters: each reader keeps to
the .columns.csv beside its file (columns, required columns, types, values), and stops on a bad row at its line."""

from __future__ import annotations

import csv
import importlib.util
import io
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartops import operations as ops  # noqa: E402
from hartops.operations import OpsDataError  # noqa: E402

DATA = ops.HART_OPS_DATA
# (file, the reader's column list, the reader)
READERS = [
    (ops.CARS_CSV, ops.CAR_COLUMNS, ops.read_cars),
    (ops.CAR_QUEUE, ops.CAR_QUEUE_COLUMNS, ops.read_car_queue),
    (ops.LOCO_QUEUE, ops.LOCO_QUEUE_COLUMNS, ops.read_loco_queue),
    (ops.STS_STATIONS, ops.STS_STATION_COLUMNS, ops.read_sts_stations),
    (ops.STS_LOCATIONS, ops.STS_LOCATION_COLUMNS, ops.read_sts_locations),
    (ops.STS_SHIPMENTS, ops.STS_SHIPMENT_COLUMNS, ops.read_sts_shipments),
    (ops.STS_JOBS, ops.STS_JOB_COLUMNS, ops.read_sts_jobs),
]
# A cell of each type that the column file's type refuses.
BAD_CELL = {"int": "4x", "float": "four", "bool": "maybe", "enum": "zzz"}


def sidecar(path: Path) -> list[dict[str, str]]:
    with path.with_name(path.stem + ".columns.csv").open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def first_row(path: Path) -> dict[str, str]:
    with path.open(newline="", encoding="utf-8") as fh:
        return next(csv.DictReader(fh))


def csv_text(cols: list[str], *rows: dict[str, str]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=cols, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


class Temp(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name: str, cols: list[str], *rows: dict[str, str]) -> Path:
        path = self.dir / name
        path.write_text(csv_text(cols, *rows), encoding="utf-8")
        return path


class ColumnFileContract(Temp):
    """The column lists, the required columns and the types follow each file's .columns.csv."""

    def test_the_column_lists_are_the_column_files(self):
        for path, cols, _ in READERS:
            with self.subTest(path.name):
                self.assertEqual([r["column"] for r in sidecar(path)], cols)

    def test_a_blank_required_column_stops_at_its_line(self):
        for path, cols, read in READERS:
            for col in (r["column"] for r in sidecar(path) if r["required"] == "yes"):
                with self.subTest(f"{path.name} {col}"):
                    row = first_row(path) | {col: ""}
                    # the line is the record's first (read_rows): a job's description runs over several
                    with self.assertRaisesRegex(OpsDataError, rf"{path.name}:[0-9]+: .*{col}"):
                        read(self.write(path.name, cols, row))

    def test_a_cell_its_type_refuses_stops(self):
        for path, cols, read in READERS:
            for spec in sidecar(path):
                if spec["type"] not in BAD_CELL:
                    continue
                with self.subTest(f"{path.name} {spec['column']}"):
                    row = first_row(path) | {spec["column"]: BAD_CELL[spec["type"]]}
                    with self.assertRaisesRegex(OpsDataError, rf"{path.name}:[0-9]+: {spec['column']} "):
                        read(self.write(path.name, cols, row))

    def test_the_first_repo_row_reads_alone(self):
        for path, cols, read in READERS:
            with self.subTest(path.name):
                self.assertEqual(len(read(self.write(path.name, cols, first_row(path)))), 1)


def car(**cells: str) -> dict[str, str]:
    base = dict.fromkeys(ops.CAR_COLUMNS, "")
    base.update(
        source_image="IMG_1.png",
        crop_status="ok",
        reporting_marks="N&W",
        road_number="32800",
        car_type="Flatcar",
        roster_id="NW32800",
        roster_road="NW",
        match_confidence="visual_review",
        capy_lbs="54000",
        roster_length_ft="52",
    )
    base.update(cells)
    return base


class Cars(Temp):
    def read(self, *rows: dict[str, str]) -> list[ops.Car]:
        return ops.read_cars(self.write("image_metadata.csv", ops.CAR_COLUMNS, *rows))

    def test_typed_rows_in_file_order(self):
        cars = self.read(
            car(),
            car(
                source_image="",
                crop_status="",
                roster_id="BO1",
                roster_road="BO",
                reporting_marks="B&O",
                road_number="1",
                capy_lbs="",
                out_of_service="yes",
            ),
        )
        self.assertEqual([c.roster_id for c in cars], ["NW32800", "BO1"])
        self.assertEqual(
            (cars[0].line, cars[0].capy_lbs, cars[0].roster_length_ft, cars[0].out_of_service), (2, 54000, 52.0, False)
        )
        self.assertEqual((cars[1].capy_lbs, cars[1].roster_weight_oz, cars[1].out_of_service), (None, None, True))

    def test_a_questionnaire_row_reads(self):
        """cars.py add writes match_confidence questionnaire on a car with no photo yet."""
        (added,) = self.read(car(source_image="", crop_status="", match_confidence="questionnaire"))
        self.assertEqual((added.roster_id, added.match_confidence), ("NW32800", "questionnaire"))

    def test_a_photo_with_no_roster_car_reads(self):
        (photo,) = self.read(car(roster_id="", roster_road="", car_type="Locomotive"))
        self.assertEqual((photo.source_image, photo.roster_id), ("IMG_1.png", ""))

    def test_bad_rows_stop_at_their_line(self):
        cases = {
            "crop_status 'bad'": car(crop_status="bad"),
            "source_image is needed": car(source_image=""),
            "roster_id is needed": car(crop_status="", source_image="", roster_id="", roster_road=""),
            "go together": car(roster_road=""),
            "not roster_road NW and road_number 32801": car(road_number="32801"),
            "is not one of": car(match_confidence="guess"),
            "roster_length_ft 'inf'": car(roster_length_ft="inf"),
        }
        for message, row in cases.items():
            with self.subTest(message), self.assertRaisesRegex(OpsDataError, rf"image_metadata.csv:3: .*{message}"):
                self.read(car(source_image="IMG_0.png", roster_id="CSX5", roster_road="CSX", road_number="5"), row)

    def test_a_repeated_photo_or_roster_id_names_both_lines(self):
        for repeat in (car(roster_id="BO1", roster_road="BO", road_number="1"), car(source_image="IMG_2.png")):
            with self.subTest(repeat["source_image"]), self.assertRaisesRegex(OpsDataError, r":3: .* on line 2 too"):
                self.read(car(), repeat)


class CarRoads(Temp):
    def setUp(self) -> None:
        super().setUp()
        path = self.dir / "roads.csv"
        path.write_text("road,marks,car_spellings,engine_spellings,notes\nNW,N&W,NW;N W,,\nCSX,,,,\n", encoding="utf-8")
        self.roads = ops.read_roads(path)

    def test_marks_road_by_marks_code_or_spelling(self):
        self.assertEqual(
            [ops.marks_road(self.roads, m) for m in ("N&W", "NW", "n w", "CSX", "RMP")], ["NW", "NW", "NW", "CSX", ""]
        )

    def test_road_mismatches_are_the_roster_cars_off_their_marks(self):
        cars = ops.read_cars(
            self.write(
                "image_metadata.csv",
                ops.CAR_COLUMNS,
                car(),
                car(
                    source_image="IMG_2.png",
                    reporting_marks="RMP",
                    roster_id="RMP50",
                    roster_road="RMP",
                    road_number="50",
                ),
                car(source_image="IMG_3.png", roster_id="", roster_road="", reporting_marks="XYZ"),
            )
        )
        self.assertEqual([c.roster_id for c in ops.road_mismatches(cars, self.roads)], ["RMP50"])


class Queues(Temp):
    def test_car_queue_steps_and_open_steps(self):
        path = self.write(
            "car_queue.csv",
            ops.CAR_QUEUE_COLUMNS,
            {"roster_id": "NW1", "reason": "new car", "queued": "2026-11-08", "card_built": "2026-11-08"},
        )
        (item,) = ops.read_car_queue(path)
        self.assertEqual((item.line, item.reason, item.queued), (2, "new car", "2026-11-08"))
        self.assertEqual(list(item.steps), ["card_built", "card_printed", "sts", "ops"])
        self.assertEqual(item.open_steps, ["card_printed", "sts", "ops"])

    def test_a_car_queued_again_after_printing_reads_but_not_twice_open(self):
        printed = {"roster_id": "NW1", "reason": "new car", "queued": "2026-11-08", "card_printed": "2026-11-09"}
        again = {"roster_id": "NW1", "reason": "photo added", "queued": "2026-11-10"}
        self.assertEqual(len(ops.read_car_queue(self.write("car_queue.csv", ops.CAR_QUEUE_COLUMNS, printed, again))), 2)
        with self.assertRaisesRegex(OpsDataError, r"car_queue.csv:3: NW1 .* line 2 too"):
            ops.read_car_queue(self.write("car_queue.csv", ops.CAR_QUEUE_COLUMNS, again, again))

    def test_loco_queue_by_roster_id_with_traininfo_not_needed(self):
        row = {"roster_id": "CSX 2121", "queued": "2026-11-08", "traininfo": "n/a"}
        items = ops.read_loco_queue(self.write("loco_queue.csv", ops.LOCO_QUEUE_COLUMNS, row))
        self.assertEqual(items["CSX 2121"].reason, "")
        self.assertEqual(
            items["CSX 2121"].open_steps, ["published", "card_built", "card_printed", "jmri_roster", "cs105"]
        )
        with self.assertRaisesRegex(OpsDataError, r"loco_queue.csv:3: CSX 2121 is on line 2 too"):
            ops.read_loco_queue(self.write("loco_queue.csv", ops.LOCO_QUEUE_COLUMNS, row, row))

    def test_a_step_that_is_not_a_date_stops(self):
        cases = [
            ("loco_queue.csv", ops.LOCO_QUEUE_COLUMNS, ops.read_loco_queue, {"card_built": "n/a"}, "card_built"),
            ("loco_queue.csv", ops.LOCO_QUEUE_COLUMNS, ops.read_loco_queue, {"queued": "11/8/26"}, "queued"),
            ("car_queue.csv", ops.CAR_QUEUE_COLUMNS, ops.read_car_queue, {"sts": "yes"}, "sts"),
            ("car_queue.csv", ops.CAR_QUEUE_COLUMNS, ops.read_car_queue, {"card_built": "2026-11-31"}, "card_built"),
            ("loco_queue.csv", ops.LOCO_QUEUE_COLUMNS, ops.read_loco_queue, {"queued": "2026-13-01"}, "queued"),
        ]
        for name, cols, read, cells, col in cases:
            row = {"roster_id": "X1", "reason": "new car", "queued": "2026-11-08"} | cells
            with self.subTest(f"{name} {col}"), self.assertRaisesRegex(OpsDataError, rf"{name}:2: {col} .* a date"):
                read(self.write(name, [c for c in cols], {c: row.get(c, "") for c in cols}))


def sts_copy(folder: Path) -> None:
    """The four repo STS masters copied into `folder`, with a trains.csv of their job names only: whether each job is
    a real train is check_data.py's (sts_jobs.columns.csv refs), and the unit job does not read trains.csv."""
    for path in (ops.STS_STATIONS, ops.STS_LOCATIONS, ops.STS_SHIPMENTS, ops.STS_JOBS):
        shutil.copy(path, folder / path.name)
    trains = [
        dict.fromkeys(ops.TRAIN_COLUMNS, "") | {"train_symbol": name, "on_desks": "no"}
        for name in ops.read_sts_jobs(folder / ops.STS_JOBS.name)
    ]
    (folder / ops.TRAINS_CSV.name).write_text(csv_text(ops.TRAIN_COLUMNS, *trains), encoding="utf-8")


class StsMasters(Temp):
    def setUp(self) -> None:
        super().setUp()
        sts_copy(self.dir)

    def test_the_masters_read_together(self):
        masters = ops.read_sts_masters(self.dir)
        ship = next(iter(masters.shipments.values()))
        self.assertIn(ship.loading_location, masters.locations)
        self.assertIsInstance(ship.consignment_id, int)
        self.assertIsInstance(ship.min_interval, float)
        self.assertTrue(all(isinstance(s.station_nbr, int) for s in masters.stations.values()))

    def test_a_blank_load_time_is_none(self):
        row = first_row(ops.STS_SHIPMENTS) | {"min_load_time": "", "max_unload_time": ""}
        (ship,) = ops.read_sts_shipments(self.write("sts_shipments.csv", ops.STS_SHIPMENT_COLUMNS, row)).values()
        self.assertEqual((ship.min_load_time, ship.max_unload_time), (None, None))

    def test_a_repeated_key_stops(self):
        row = first_row(ops.STS_LOCATIONS)
        with self.assertRaisesRegex(OpsDataError, rf"sts_locations.csv:3: code {row['code']} is on line 2 too"):
            ops.read_sts_locations(self.write("sts_locations.csv", ops.STS_LOCATION_COLUMNS, row, row))

    def test_a_code_the_other_master_lacks_stops(self):
        cases = [
            ("sts_locations.csv", ops.STS_LOCATION_COLUMNS, "station_name", "Nowhere Yard"),
            ("sts_shipments.csv", ops.STS_SHIPMENT_COLUMNS, "unloading_location", "NO-SUCH-SPOT"),
            ("sts_jobs.csv", ops.STS_JOB_COLUMNS, "name", "NO-SUCH-TRAIN"),
        ]
        for name, cols, col, value in cases:
            with self.subTest(name):
                saved = (self.dir / name).read_text(encoding="utf-8")
                self.write(name, cols, first_row(DATA / name) | {col: value})
                with self.assertRaisesRegex(OpsDataError, rf"{name}: .*{value}"):
                    ops.read_sts_masters(self.dir)
                (self.dir / name).write_text(saved, encoding="utf-8")


class RepoFiles(unittest.TestCase):
    def test_the_repo_masters_read(self):
        cars = ops.read_cars()
        self.assertTrue(cars)
        ops.read_car_queue()
        ops.read_loco_queue()
        with tempfile.TemporaryDirectory() as tmp:
            sts_copy(Path(tmp))
            masters = ops.read_sts_masters(Path(tmp))
        self.assertTrue(masters.shipments and masters.jobs)

    def test_only_the_unsettled_car_roads_are_off_their_marks(self):
        # only the roads roads.csv has yet to hold, which check_fleet_gallery.py lists in ROAD_GAPS; a settled one
        # leaves both
        spec = importlib.util.spec_from_file_location(
            "check_fleet_gallery", ops.paths.REPO_ROOT / "www/scripts/check_fleet_gallery.py"
        )
        gallery = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gallery)
        mismatched = {c.roster_id for c in ops.road_mismatches(ops.read_cars(), ops.read_roads())}
        self.assertLessEqual(mismatched, set(gallery.ROAD_GAPS))


if __name__ == "__main__":
    unittest.main()
