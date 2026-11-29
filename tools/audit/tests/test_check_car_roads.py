"""tools/ops/check_car_roads.py: roster_road is roads.csv's code for the painted reporting marks (data review, ruling 15)."""
from __future__ import annotations

import csv
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("check_car_roads", ROOT / "tools/ops/check_car_roads.py")
assert SPEC is not None and SPEC.loader is not None
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)
operations = C.operations

ROADS = operations.Roads(("NW", "BO", "CR"), {"NW": "N&W", "BO": "B&O"}, {"BO": "BO", "B&O": "BO"}, {})


def car(marks: str, road: str, rid: str = "X1", photo: str = "IMG_1.png") -> dict[str, str]:
    return {"reporting_marks": marks, "roster_road": road, "roster_id": rid, "source_image": photo}


class Problems(unittest.TestCase):
    def test_marks_code_and_spelling_all_name_the_road(self) -> None:
        rows = [car("N&W", "NW", "NW1"), car("B&O", "BO", "BO1"), car("BO", "BO", "BO2"), car("CR", "CR", "CR1")]
        self.assertEqual(C.problems(rows, ROADS), [])

    def test_a_road_that_is_not_the_marks_code_fails(self) -> None:
        found = C.problems([car("N&W", "BO", "BO9")], ROADS)
        self.assertEqual(found, [("BO9", "roster_road 'BO' for marks 'N&W': roads.csv gives NW")])

    def test_marks_with_no_road_fail(self) -> None:
        self.assertEqual(C.problems([car("RMLI", "RMLI", "RMLI1")], ROADS),
                         [("RMLI1", "roster_road 'RMLI' for marks 'RMLI': roads.csv gives no roads.csv road")])

    def test_roster_id_and_roster_road_go_together(self) -> None:
        found = C.problems([car("B&O", "", "BO1"), car("B&O", "BO", "", "IMG_2.png"), car("B&O", "", "", "IMG_3.png")],
                           ROADS)
        self.assertEqual([w for w, _ in found], ["BO1", "IMG_2.png"])

    def test_a_repeated_roster_id_fails(self) -> None:
        found = C.problems([car("B&O", "BO", "BO1"), car("B&O", "BO", "BO1", "IMG_2.png")], ROADS)
        self.assertEqual(found, [("BO1", "roster_id is on two rows")])


class TheRepo(unittest.TestCase):
    def test_the_master_has_no_road_name_column(self) -> None:
        with (ROOT / "ops/hart-ops/data/image_metadata.csv").open(newline="", encoding="utf-8") as fh:
            header = next(csv.reader(fh))
        self.assertNotIn("road_name", header)
        self.assertIn("reporting_marks", header)

    def test_the_check_passes_on_the_repo(self) -> None:
        run = subprocess.run([sys.executable, str(ROOT / "tools/ops/check_car_roads.py")], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout)


if __name__ == "__main__":
    unittest.main()
