"""tools/promo/tiktok_promo.py's frame formats and tools/promo/promo_shots.py's tables, without rendering."""

from __future__ import annotations

import dataclasses
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
spec = importlib.util.spec_from_file_location("tiktok_promo_fmt_test", ROOT / "tools/promo/tiktok_promo.py")
assert spec is not None and spec.loader is not None
TP = importlib.util.module_from_spec(spec)
sys.modules["tiktok_promo_fmt_test"] = TP  # dataclasses look the module up by name
spec.loader.exec_module(TP)
import promo_shots  # noqa: E402  (tiktok_promo put tools/promo on sys.path)


class Formats(unittest.TestCase):
    def test_each_format_is_its_size_with_the_stage_inside_it(self) -> None:
        self.assertEqual(
            {k: (f.w, f.h) for k, f in TP.FORMATS.items()}, {"vertical": (1080, 1920), "landscape": (1920, 1080)}
        )
        for f in TP.FORMATS.values():
            x0, y0, x1, y1 = f.stage
            self.assertTrue(0 <= x0 < x1 <= f.w and 0 <= y0 < y1 <= f.h, f.name)

    def test_landscape_puts_the_stage_right_of_the_caption_column(self) -> None:
        land, vert = TP.FORMATS["landscape"], TP.FORMATS["vertical"]
        self.assertTrue(land.land)
        self.assertFalse(vert.land)
        self.assertEqual(land.centre(), (1290, 540))
        self.assertEqual(vert.centre(), (540, 960))

    def test_a_format_cannot_change_under_a_render(self) -> None:
        with self.assertRaises(dataclasses.FrozenInstanceError):
            TP.FORMATS["vertical"].w = 1920  # type: ignore[misc]


class Tables(unittest.TestCase):
    def test_every_site_region_is_a_page_the_site_cut_captures(self) -> None:
        pages = set(promo_shots.PAGES.values())
        for sec in promo_shots.SITE_SECTIONS:
            for r in sec.regions:
                self.assertIn(r.page, promo_shots.CUT_PAGES["site"], (sec.name, r))
                self.assertIn(r.page, pages)
                self.assertTrue(0 <= r.x0 < r.x1 <= 1080 and 0 <= r.y0 < r.y1, (sec.name, r))

    def test_every_cut_reads_only_pages_that_are_captured(self) -> None:
        pages = set(promo_shots.PAGES.values())
        self.assertEqual(set(promo_shots.CUT_PAGES), set(TP.CUT_NAMES))
        for cut, stems in promo_shots.CUT_PAGES.items():
            self.assertLessEqual(stems, pages, cut)

    def test_quick_photo_focus_lies_inside_the_photo(self) -> None:
        for q in promo_shots.BUILD_QUICK:
            self.assertTrue(0 <= q.focus.x <= 1 and 0 <= q.focus.y <= 1, q)


class Cards(unittest.TestCase):
    """page_shot and phone_scroll on a plain capture, without the site captures."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.shot = Path(tmp.name) / "page.png"
        TP.Image.new("RGB", (1080, 4000), (200, 10, 10)).save(self.shot)
        self.fmt = TP.FORMATS["vertical"]

    def test_page_shot_reads_the_region_from_its_page(self) -> None:
        gen = TP.page_shot(self.fmt, {"page": self.shot}, promo_shots.Region("page", 100, 900, 0, 1080, 0))
        frames = list(gen(6))
        self.assertEqual([f.size for f in frames], [(1080, 1920)] * 6)
        self.assertEqual(frames[-1].getpixel((540, 960)), (200, 10, 10))

    def test_page_shot_of_a_page_not_captured_is_a_key_error(self) -> None:
        with self.assertRaises(KeyError):
            TP.page_shot(self.fmt, {}, promo_shots.Region("page", 0, 10, 0, 1080, 0))

    def test_a_tilted_card_differs_from_a_level_one(self) -> None:
        shots = {"page": self.shot}
        level = next(TP.page_shot(self.fmt, shots, promo_shots.Region("page", 0, 900, 0, 1080, 0))(4))
        tilted = next(TP.page_shot(self.fmt, shots, promo_shots.Region("page", 0, 900, 0, 1080, 3))(4))
        self.assertNotEqual(level.tobytes(), tilted.tobytes())

    def test_phone_scroll_holds_then_scrolls(self) -> None:
        TP.Image.new("RGB", (1080, 2000), (0, 0, 0)).save(self.shot)
        page = TP.Image.open(self.shot)
        page.paste((255, 255, 255), (0, 1000, 1080, 2000))
        page.save(self.shot)
        frames = list(TP.phone_scroll(self.fmt, self.shot, TP.Scroll(travel=2000, start=0, hold=0.5))(4))
        self.assertEqual(frames[0].tobytes(), frames[1].tobytes())
        self.assertNotEqual(frames[0].tobytes(), frames[-1].tobytes())
        self.assertEqual(frames[-1].size, (1080, 1920))


if __name__ == "__main__":
    unittest.main()
