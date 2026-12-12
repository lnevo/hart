"""www/scripts/check_fleet_gallery.py: each difference it finds between the public rolling-stock gallery and the
car and loco masters, and the repo's gallery passing (lane L6 of ADR-039)."""

from __future__ import annotations

import contextlib
import dataclasses
import io
import importlib.util
import json
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")

ROOT = hartlib.root.REPO_ROOT
SPEC = importlib.util.spec_from_file_location("check_fleet_gallery", ROOT / "www/scripts/check_fleet_gallery.py")
F = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(F)
from hartops import operations  # noqa: E402  (on sys.path once the check is loaded)


def car(photo: str, number: str, kind: str = "Hopper", rid: str = "") -> dict:
    return {"source_image": photo, "road_name": "B&O", "road_number": number, "car_type": kind, "roster_id": rid}


def loco(photo: str, number: str) -> dict:
    return {"source_image": photo, "road_name": "CSX", "road_number": number, "roster_id": f"CSX {number}"}


def item(photo: str, number: str, kind: str = "Hopper", album: str = "freight", **extra) -> dict:
    return {
        "id": f"x-{number}",
        "album": album,
        "src": f"../ops/car-cards/car-images/CarImagesFinal/{photo}.png",
        "title": f"X {number}",
        "number": number,
        "type": kind,
        **extra,
    }


def gallery(*items: dict) -> dict:
    albums = sorted({i["album"] for i in items})
    return {"albums": [{"id": a, "count": sum(i["album"] == a for i in items)} for a in albums], "items": list(items)}


class CheckTests(unittest.TestCase):
    def test_a_gallery_of_every_photo_passes(self) -> None:
        g = gallery(item("IMG_1", "10"), item("loco_CSX_1_left", "1", "Locomotive", "locos"))
        self.assertEqual(F.check(g, [car("IMG_1.png", "10")], [loco("loco_CSX_1_left.jpg", "1")]), [])

    def test_an_item_whose_photo_is_no_master_row_fails(self) -> None:
        (problem,) = F.check(gallery(item("IMG_9", "10")), [], [])
        self.assertIn("is no master row's source_image", problem)

    def test_a_photo_from_elsewhere_names_its_row_by_roster_id(self) -> None:
        cars = [car("IMG_1.png", "10", rid="BO10")]
        g = gallery(item("IMG_1", "10"), {**item("21", "10"), "id": "x-10-2", "roster_id": "BO10"})
        self.assertEqual(F.check(g, cars, []), [])
        g["items"][1]["roster_id"] = "BO11"
        self.assertIn("is in neither master", F.check(g, cars, [])[0])

    def test_two_rows_with_one_photo_and_a_wrong_roster_id_fail(self) -> None:
        cars = [car("IMG_1.png", "10", rid="BO10"), car("IMG_1.jpg", "11")]
        self.assertIn("2 car rows share the photo 'IMG_1'", F.check(gallery(item("IMG_1", "10")), cars, [])[0])
        problems = F.check(gallery(item("IMG_1", "10", roster_id="BO99")), cars[:1], [])
        self.assertEqual(problems, ["item x-10: roster_id 'BO99'; its photo's row has BO10"])

    def test_a_wrong_number_or_type_fails_and_a_blank_number_does_not(self) -> None:
        cars = [car("IMG_1.png", "10")]
        self.assertIn("number '11'", F.check(gallery(item("IMG_1", "11")), cars, [])[0])
        self.assertIn("type 'Boxcar'", F.check(gallery(item("IMG_1", "10", "Boxcar")), cars, [])[0])
        self.assertEqual(F.check(gallery(item("IMG_1", "")), cars, []), [])

    def test_locomotives_and_only_locomotives_are_in_the_locos_album(self) -> None:
        problems = F.check(gallery(item("IMG_1", "10", album="locos")), [car("IMG_1.png", "10")], [])
        self.assertTrue(any("goes in 'locos'" in p for p in problems), problems)

    def test_one_type_in_two_albums_fails(self) -> None:
        g = gallery(item("IMG_1", "10"), item("IMG_2", "11", album="mow"))
        problems = F.check(g, [car("IMG_1.png", "10"), car("IMG_2.png", "11")], [])
        self.assertEqual(problems, ["type 'Hopper' is in several albums: freight, mow"])

    def test_a_stale_album_count_and_a_shared_id_fail(self) -> None:
        g = gallery(item("IMG_1", "10"), item("IMG_2", "11"))
        g["albums"][0]["count"] = 3
        g["items"][1]["id"] = "x-10"
        problems = F.check(g, [car("IMG_1.png", "10"), car("IMG_2.png", "11")], [])
        self.assertEqual(problems, ["album 'freight' count is 3; it has 2 items", "id 'x-10' is given to 2 items"])

    def test_a_photographed_row_missing_from_the_gallery_fails(self) -> None:
        problems = F.check(
            gallery(item("IMG_1", "10")),
            [car("IMG_1.png", "10"), car("IMG_2.png", "11")],
            [loco("loco_CSX_1_left.jpg", "1")],
        )
        self.assertEqual(len(problems), 2, problems)
        self.assertTrue(all("has a photo but no gallery item" in p for p in problems))

    def test_a_row_with_the_private_name_is_not_expected(self) -> None:
        F.contains_private_name, real = (lambda text: "SECRET" in text), F.contains_private_name
        try:
            self.assertEqual(
                F.check(gallery(item("IMG_1", "10")), [car("IMG_1.png", "10"), car("IMG_2.png", "SECRET")], []), []
            )
        finally:
            F.contains_private_name = real

    def test_the_repo_gallery_matches_the_masters(self) -> None:
        g = json.loads(F.GALLERY.read_text(encoding="utf-8"))
        locos = [dataclasses.asdict(r) for r in operations.read_locos(F.LOCOS).values()]
        self.assertEqual(F.check(g, operations.read_car_rows(F.CARS), locos), [])


ROADS = operations.Roads(
    ("NW", "BO", "CR"), {"NW": "N&W", "BO": "B&O"}, {"NW": "NW", "N&W": "NW", "BO": "BO", "B&O": "BO"}
)
CAR = operations.Car(
    line=2,
    source_image="",
    cropped_image="",
    ocr_zoom_image="",
    crop_status="",
    duplicate_of="",
    reporting_marks="",
    road_number="1",
    full_name="",
    car_type="Hopper",
    car_class="",
    color="",
    capy_lbs=None,
    ld_lmt_lbs=None,
    lt_wt_lbs=None,
    built="",
    roster_id="",
    roster_road="",
    roster_length_ft=None,
    roster_weight_oz=None,
    roster_weight_tons=None,
    ocr_text="",
    match_confidence="intake",
    notes="",
    out_of_service=False,
)


def road_car(marks: str, road: str, rid: str = "X1", photo: str = "IMG_1.png") -> operations.Car:
    return dataclasses.replace(CAR, reporting_marks=marks, roster_road=road, roster_id=rid, source_image=photo)


class CarRoads(unittest.TestCase):
    """road_problems: roster_road is roads.csv's code for the painted reporting marks (data review, ruling 15)."""

    def problems(self, cars: list[operations.Car]) -> list[str]:
        return F.road_problems(cars, ROADS)

    def test_marks_code_and_spelling_all_name_the_road(self) -> None:
        self.assertEqual(
            self.problems(
                [
                    road_car("N&W", "NW", "NW1"),
                    road_car("B&O", "BO", "BO1"),
                    road_car("BO", "BO", "BO2"),
                    road_car("CR", "CR", "CR1"),
                ]
            ),
            [],
        )

    def test_a_road_that_is_not_the_marks_code_fails(self) -> None:
        self.assertEqual(
            self.problems([road_car("N&W", "BO", "BO9")]),
            ["car master row BO9: roster_road 'BO' for marks 'N&W'; roads.csv: NW"],
        )

    def test_a_photo_with_no_roster_car_is_not_checked(self) -> None:
        self.assertEqual(self.problems([road_car("N&W", "", "")]), [])

    def test_a_road_missing_from_roads_csv_fails(self) -> None:
        self.assertEqual(
            self.problems([road_car("RMP", "RMP", "RMP50")]),
            ["car master row RMP50: roster_road 'RMP' for marks 'RMP'; roads.csv: -"],
        )

    def test_a_gap_is_reported_and_a_settled_gap_fails(self) -> None:
        gaps = {"RMLI2018": "roads.csv has no road RMLI", "RMP50": "roads.csv has no road RMP"}
        with mock.patch.object(F, "ROAD_GAPS", gaps):
            self.assertEqual(
                F.road_problems([road_car("RMLI", "RMLI", "RMLI2018"), road_car("RMP", "RMP", "RMP50")], ROADS), []
            )
            self.assertEqual(
                F.road_problems([road_car("RMP", "RMP", "RMP50")], ROADS), ["ROAD_GAPS: RMLI2018 is settled; remove it"]
            )

    def test_the_car_master_has_no_road_gaps(self) -> None:
        """RMLI and RMP have roads.csv rows (data review ruling 23), so every car road in the master checks."""
        self.assertEqual(F.ROAD_GAPS, {})
        self.assertEqual(F.road_problems(operations.read_cars(F.CARS), operations.read_roads(F.ROADS)), [])

    def test_the_car_master_has_no_road_name_column(self) -> None:
        with F.CARS.open(newline="", encoding="utf-8") as fh:
            header = fh.readline().strip().split(",")
        self.assertNotIn("road_name", header)
        self.assertIn("reporting_marks", header)


class Main(unittest.TestCase):
    def test_a_master_row_out_of_shape_is_one_line_and_exit_1(self) -> None:
        """read_cars stops on a repeated roster_id: main prints it as one FAIL line, no traceback (R7b review)."""
        bad = operations.OpsDataError("image_metadata.csv:3: roster_id NW32800 is on line 2 too")
        out = io.StringIO()
        with mock.patch.object(operations, "read_cars", side_effect=bad), contextlib.redirect_stdout(out):
            self.assertEqual(F.main(), 1)
        self.assertEqual(out.getvalue(), f"FAIL     check_fleet_gallery: {bad}\n")


if __name__ == "__main__":
    unittest.main()
