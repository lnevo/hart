"""process_car_images: roster rows, the metadata row of one photo, duplicates and the command guard."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline")

import process_car_images as proc  # noqa: E402

ROSTER = """<?xml version="1.0" encoding="UTF-8"?>
<operations-config><cars>
  <car id="NW32800" roadName="NW" roadNumber="32800" type="Hopper" length="40" weight="2.5" weightTons="30" />
  <car id="BO600409" roadName="BO" roadNumber="600409" />
</cars></operations-config>
"""

NW = proc.RosterCar(
    roster_id="NW32800",
    roster_road="NW",
    road_number="32800",
    car_type="Hopper",
    roster_length_ft="40",
    roster_weight_oz="2.5",
    roster_weight_tons="30",
)


def photo_read(roster_car=None, confidence="none", marks="N&W", number="32800", text="N&W 32800"):
    return proc.PhotoRead(text, Image.new("L", (4, 4)), {"capy_lbs": "70000"}, marks, number, roster_car, confidence)


class Roster(unittest.TestCase):
    def test_roster_rows_use_the_metadata_column_names_and_blank_for_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "OperationsCarRoster.xml"
            path.write_text(ROSTER, encoding="utf-8")
            with mock.patch.object(proc, "ROSTER_XML", path):
                cars = proc.load_roster()
        self.assertEqual(cars[0], NW)
        self.assertEqual(cars[1]["car_type"], "")
        self.assertEqual(cars[1]["roster_weight_tons"], "")

    def test_norm_text_keeps_capital_letters_and_digits(self):
        self.assertEqual(proc.norm_text("n&w 32-800"), "NW32800")


class MetadataRow(unittest.TestCase):
    def test_unmatched_photo_keeps_what_ocr_read(self):
        row = proc._metadata_row(Path("Images/IMG_1.png"), photo_read(), "review")
        self.assertEqual(row["cropped_image"], "CarImages/IMG_1.png")
        self.assertEqual(row["ocr_zoom_image"], "OcrZoom/OCR_IMG_1.png")
        self.assertEqual(row["crop_status"], "review")
        self.assertEqual((row["reporting_marks"], row["road_number"]), ("N&W", "32800"))
        self.assertNotIn("road_name", row)  # the road name comes from roads.csv (data review ruling 15)
        self.assertEqual(row["capy_lbs"], "70000")
        self.assertEqual(row["roster_id"], "")
        self.assertEqual(row["match_confidence"], "none")
        self.assertEqual(set(row), set(proc.CSV_COLUMNS) - {"out_of_service"})

    def test_matched_photo_takes_the_roster_columns(self):
        row = proc._metadata_row(Path("IMG_1.png"), photo_read(NW, "road_number", number="3280"), "ok")
        self.assertEqual(row["roster_id"], "NW32800")
        self.assertEqual(row["road_number"], "32800")
        self.assertEqual(row["car_type"], "Hopper")
        self.assertEqual(row["roster_weight_tons"], "30")

    def test_ocr_text_is_one_line_of_at_most_400_characters(self):
        row = proc._metadata_row(Path("IMG_1.png"), photo_read(text="A\nB" + "C" * 500), "ok")
        self.assertEqual(len(row["ocr_text"]), 400)
        self.assertTrue(row["ocr_text"].startswith("A B"))


class Duplicates(unittest.TestCase):
    def test_second_photo_of_a_roster_car_is_flagged(self):
        seen: dict[str, str] = {}
        first = proc._metadata_row(Path("IMG_1.png"), photo_read(NW, "road_number"), "ok")
        second = proc._metadata_row(Path("IMG_2.png"), photo_read(NW, "road_number"), "ok")
        proc._flag_duplicate(first, seen)
        proc._flag_duplicate(second, seen)
        self.assertEqual(first["duplicate_of"], "")
        self.assertEqual(second["duplicate_of"], "IMG_1.png")
        self.assertTrue(second["notes"].endswith("duplicate photo of same car"))

    def test_photo_with_no_identity_is_never_a_duplicate(self):
        seen: dict[str, str] = {}
        for name in ("IMG_1.png", "IMG_2.png"):
            row = proc._metadata_row(Path(name), photo_read(marks="", number=""), "ok")
            proc._flag_duplicate(row, seen)
            self.assertEqual(row["duplicate_of"], "")
        self.assertEqual(seen, {})


class Command(unittest.TestCase):
    def test_main_refuses_without_the_rebuild_flag(self):
        with mock.patch.object(sys, "argv", ["process_car_images.py"]), mock.patch.object(proc, "process_all") as run:
            with self.assertRaises(SystemExit):
                proc.main()
        run.assert_not_called()


def roster_car(roster_id, road, number):
    return proc.RosterCar(
        roster_id=roster_id,
        roster_road=road,
        road_number=number,
        car_type="Hopper",
        roster_length_ft="",
        roster_weight_oz="",
        roster_weight_tons="",
    )


FLEET = [
    roster_car("NW32800", "NW", "32800"),
    roster_car("BO600409", "BO", "600409"),
    roster_car("KR7777", "KR", "7777"),
    roster_car("PRR1234", "PRR", "123456"),
]


class FindRoadMark(unittest.TestCase):
    def test_lettering_read_as_text(self):
        cases = {
            "N W 32800": ("N&W", "32800"),
            "KSMX 123": ("KSMX", "123"),
            "K S M 45": ("KSMX", "45"),
            "UNION 123456": ("UNION", "123456"),
            "UNION 123 456": ("UNION", "123456"),
            "ABC D 4567": ("ABC D", "4567"),
            "XX 12": ("XX", "12"),
            "ABC 123 456": ("ABC", "123"),
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(proc._find_road_mark(text, []), want)

    def test_a_road_name_in_the_text_picks_the_roster_number(self):
        self.assertEqual(proc._find_road_mark("BALTIMORE x 600409", FLEET), ("B&O", "600409"))
        self.assertEqual(proc._find_road_mark("PENNSY 123456", FLEET), ("PRR", "123456"))

    def test_marks_and_number_run_together_are_found_in_the_roster(self):
        self.assertEqual(proc._find_road_mark("KR7777", FLEET), ("KR", "7777"))

    def test_weights_and_invalid_marks_are_not_a_road(self):
        for text in ("CHESAPEAKE", "B&O LT WT 600409", "B & X 123", "LD LMT 100000 AB 99", "LTWT 1234"):
            with self.subTest(text=text):
                self.assertEqual(proc._find_road_mark(text, FLEET), ("", ""))


class MatchRoster(unittest.TestCase):
    PARSED = {"capy_lbs": "70000"}

    def match(self, text, marks="", number="", fleet=FLEET):
        car, how = proc._match_roster(text, fleet, marks, number, self.PARSED)
        return (car["roster_id"] if car else None), how

    def test_a_number_that_names_one_car(self):
        self.assertEqual(self.match("N&W 32800", "N&W", "32800"), ("NW32800", "road_number"))

    def test_a_number_in_a_weight_line_is_not_a_car(self):
        self.assertEqual(self.match("LT WT 32800", "N&W", "32800"), (None, "none"))

    def test_a_number_on_two_cars_is_settled_by_the_marks(self):
        fleet = [*FLEET, roster_car("NW600409", "NW", "600409")]
        self.assertEqual(self.match("x", "B&O", "600409", fleet), ("BO600409", "road_number+marks"))
        self.assertEqual(self.match("x", "ZZZ", "600409", fleet), ("BO600409", "road_number_ambiguous"))
        self.assertEqual(self.match("x", "", "600409", fleet), (None, "none"))

    def test_a_roster_number_found_in_the_text(self):
        self.assertEqual(self.match("KR 7777 and 600409"), ("BO600409", "road_number_in_text"))
        self.assertEqual(self.match("NW32800", number="1"), ("NW32800", "road_number_in_text"))
        self.assertEqual(self.match("xx", number="99999"), (None, "none"))


if __name__ == "__main__":
    unittest.main()
