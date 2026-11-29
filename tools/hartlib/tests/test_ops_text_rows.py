"""hartlib.operations for the scripts that read an ops master and write it back or print its cells: the loco master
(read_locos), the car master as text (read_car_rows), a queue row as text (queue_row), and the train and industry
columns beyond the card and sheet ones (Train's engine, font, runs_job, opspro_name, notes; IndustrySheet's names)."""
from __future__ import annotations

import csv
import dataclasses
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "src")]
from hartlib import operations as ops  # noqa: E402
from hartlib.operations import OpsDataError  # noqa: E402


def sidecar_columns(path: Path) -> list[str]:
    with path.with_name(path.stem + ".columns.csv").open(newline="", encoding="utf-8") as fh:
        return [r["column"] for r in csv.DictReader(fh)]


def raw_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


class Temp(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def write(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path


LOCO_HEADER = ",".join(ops.LOCO_COLUMNS) + "\n"


class Locos(Temp):
    def test_the_column_list_is_the_column_file(self):
        self.assertEqual(ops.LOCO_COLUMNS, sidecar_columns(ops.LOCOS_CSV))

    def test_cells_stay_text_and_an_unfinished_row_reads(self):
        path = self.write("locos.csv", LOCO_HEADER + "NWR 06,NWR,06,6,,,,,59,,,,,,\nX 1,X,1,,,,,,,,,,,,new\n")
        rows = ops.read_locos(path)
        self.assertEqual(list(rows), ["NWR 06", "X 1"])
        self.assertEqual((rows["NWR 06"].road_number, rows["NWR 06"].length_ft), ("06", "59"))
        self.assertEqual(rows["X 1"].loco_type, "")

    def test_a_blank_or_repeated_roster_id_stops_at_its_line(self):
        with self.assertRaisesRegex(OpsDataError, r"locos.csv:2: roster_id is needed"):
            ops.read_locos(self.write("locos.csv", LOCO_HEADER + ",X,1,,,,,,,,,,,,\n"))
        with self.assertRaisesRegex(OpsDataError, r"locos.csv:3: roster_id X 1 is listed twice"):
            ops.read_locos(self.write("locos.csv", LOCO_HEADER + "X 1,X,1" + "," * 12 + "\n" + "X 1,X,1" + "," * 12 + "\n"))

    def test_the_repo_master_reads_as_its_rows(self):
        self.assertEqual([dataclasses.asdict(r) for r in ops.read_locos().values()], raw_rows(ops.LOCOS_CSV))


class TextRows(Temp):
    def test_car_rows_are_the_master_rows_stripped(self):
        want = [{k: v.strip() for k, v in row.items()} for row in raw_rows(ops.CARS_CSV)]
        self.assertEqual(ops.read_car_rows(), want)

    def test_car_rows_stop_where_read_cars_does(self):
        row = dict.fromkeys(ops.CAR_COLUMNS, "")
        path = self.write("cars.csv", ",".join(ops.CAR_COLUMNS) + "\n" + ",".join(row.values()) + "\n")
        with self.assertRaisesRegex(OpsDataError, "cars.csv:2: .*needed"):
            ops.read_car_rows(path)

    def test_queue_rows_read_back_as_the_file_gives_them(self):
        self.assertEqual([ops.queue_row(q, ops.CAR_QUEUE_COLUMNS) for q in ops.read_car_queue()],
                         raw_rows(ops.CAR_QUEUE))
        self.assertEqual([ops.queue_row(q, ops.LOCO_QUEUE_COLUMNS) for q in ops.read_loco_queue().values()],
                         raw_rows(ops.LOCO_QUEUE))


TRAIN_HEADER = "train_symbol,train_name,road_name,card_number,on_desks"


class TrainsAndIndustries(Temp):
    def test_the_more_columns_read_and_default_to_blank(self):
        full = self.write("t.csv", TRAIN_HEADER + ",engine,font,runs_job,opspro_name,notes\n"
                                                  "X1,Extra 1,XR,,yes,XR 42,East,true,Extra One,a note\n")
        t = ops.read_trains(full)["X1"]
        self.assertEqual((t.engine, t.font, t.runs_job, t.opspro_name, t.notes),
                         ("XR 42", "East", "true", "Extra One", "a note"))
        short = ops.read_trains(self.write("s.csv", TRAIN_HEADER + "\nX1,Extra 1,XR,,yes\n"))["X1"]
        self.assertEqual((short.engine, short.font, short.notes), ("", "", ""))

    def test_a_needed_column_must_be_in_the_header(self):
        path = self.write("s.csv", TRAIN_HEADER + "\nX1,Extra 1,XR,,yes\n")
        with self.assertRaisesRegex(OpsDataError, "no column engine, font"):
            ops.read_trains(path, need=("engine", "font"))

    def test_the_repo_trains_keep_every_cell(self):
        rows = {r["train_symbol"]: r for r in raw_rows(ops.TRAINS_CSV)}
        for symbol, t in ops.read_trains().items():
            r = rows[symbol]
            self.assertEqual((t.engine, t.font, t.runs_job, t.opspro_name, t.notes),
                             (r["engine"], r["font"], r["runs_job"], r["opspro_name"], r["notes"]))

    def test_the_repo_industries_keep_their_names(self):
        rows = {r["industry_id"]: r for r in raw_rows(ops.INDUSTRIES)}
        for i in ops.read_industry_sheet():
            r = rows[i.industry_id]
            self.assertEqual((i.name, i.public_name, i.slug, i.blurb),
                             (r["name"], r["public_name"], r["slug"], r["blurb"]))


if __name__ == "__main__":
    unittest.main()
