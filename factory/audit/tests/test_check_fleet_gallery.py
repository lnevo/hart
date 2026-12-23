"""www/scripts/check_fleet_gallery.py: each difference it finds between the public rolling-stock gallery and the
car and loco masters, and the repo's gallery passing (lane L6 of ADR-039)."""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import sys
import unittest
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


if __name__ == "__main__":
    unittest.main()
