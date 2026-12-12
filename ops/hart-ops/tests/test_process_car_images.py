"""process_car_images: roster rows, the road mark found in lettering and the roster match."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        excluded = {self.PARSED["capy_lbs"]}
        car, how = (
            proc._match_by_number(text, fleet, marks, number)
            or proc._match_in_text(text, fleet, excluded)
            or (None, "none")
        )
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
