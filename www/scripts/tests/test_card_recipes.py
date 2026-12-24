"""The share-card recipes' guards that no card drawn on this repo reaches: the composites' document steps and the
page figures' checks."""

import sys
import tempfile
import unittest
import zipfile
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts")
import make_share_cards  # noqa: E402,F401  (loads the kit before the recipes, as the package does)
from share_card_recipes import CardError  # noqa: E402
from share_card_recipes import composites, editor_view, forms, page_figures, panel_image  # noqa: E402


SOURCE = """#include "x.h"
static bool helper(void);

/**
 * Map appearance name to aspect.
 */
static bool appearanceToLcosAspect(const char *name, byte *aspect_out) {
  if (name == NULL) {
    return false;
  }
  return true;
}

static bool helper(void) { return true; }
""".splitlines()


class FunctionLines(unittest.TestCase):
    def test_doc_comment_to_closing_brace(self) -> None:
        self.assertEqual(editor_view.shown_lines(SOURCE, editor_view.SHOWN_FUNCTION), (4, 12))

    def test_lines_move_with_the_source(self) -> None:
        self.assertEqual(editor_view.shown_lines(["// new line", ""] + SOURCE, editor_view.SHOWN_FUNCTION), (6, 14))

    def test_a_function_without_a_doc_comment_starts_at_its_definition(self) -> None:
        self.assertEqual(editor_view.shown_lines(SOURCE[6:], editor_view.SHOWN_FUNCTION), (1, 6))

    def test_missing_function_is_a_card_error(self) -> None:
        with self.assertRaisesRegex(CardError, "0 times"):
            editor_view.shown_lines(SOURCE, "noSuchFunction")

    def test_unclosed_function_is_a_card_error(self) -> None:
        with self.assertRaisesRegex(CardError, "no closing brace"):
            editor_view.shown_lines(SOURCE[:9], editor_view.SHOWN_FUNCTION)


class ShownLines(unittest.TestCase):
    def test_a_function_longer_than_the_code_area_is_cut_at_its_last_row(self):
        self.assertEqual(editor_view.shown_lines(SOURCE, editor_view.SHOWN_FUNCTION, rows=5), (4, 8))

    def test_a_function_that_fits_is_shown_whole(self):
        self.assertEqual(editor_view.shown_lines(SOURCE, editor_view.SHOWN_FUNCTION, rows=25), (4, 12))


class PaperworkForms(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        patch = mock.patch.object(forms, "PAPERWORK", self.dir)
        patch.start()
        self.addCleanup(patch.stop)

    def _write(self, text: str) -> None:
        (self.dir / "x.html").write_text(text, encoding="utf-8")

    def test_style_and_body_split_with_the_site_filled_in(self) -> None:
        self._write('<style>\nbody{a:1}\n.b{c:2}\n</style>\n<div>\n<img src="{site}play/x.svg"></div>\n')
        self.assertEqual(
            forms.form("x", "http://s/www/"),
            ('<div>\n<img src="http://s/www/play/x.svg"></div>', "body{a:1}\n.b{c:2}\n"),
        )

    def test_a_missing_form_is_named(self) -> None:
        with self.assertRaisesRegex(CardError, "x: no form at"):
            forms.form("x", "")

    def test_a_form_without_its_style_block_first_is_a_card_error(self) -> None:
        for text in (
            "<div></div>\n",
            "<style>body{}</style>\n<div></div>\n",
            "<style>\na{}\n</style>\n<style>\nb{}\n</style>\n<div></div>\n",
        ):
            self._write(text)
            with self.subTest(text=text), self.assertRaisesRegex(CardError, "one <style> block"):
                forms.form("x", "")


class RosterCard(unittest.TestCase):
    def test_a_missing_card_is_a_card_error(self) -> None:
        with (
            mock.patch.object(panel_image.share_cards, "load", return_value={}),
            self.assertRaisesRegex(CardError, f"{panel_image.ROSTER_PAGE}: no such card"),
        ):
            panel_image.roster()


class TrackPlanFigures(unittest.TestCase):
    FIG = '<div class="plan"><svg viewBox="0 0 200 100" role="img" aria-label="L">{}</svg></div>'

    def test_each_level_is_captioned_and_the_scale_bar_dropped(self) -> None:
        text = "".join(self.FIG.format(f'<path d="M{i}"/><line class="scale" x1="0"/>') for i in range(3))
        out = composites._plan_figures(text)
        self.assertEqual(out.count('style="width:880px"'), 3)
        self.assertNotIn("scale", out)
        self.assertLess(out.index("Staging"), out.index("Main level"))
        self.assertLess(out.index("Main level"), out.index("Upper level"))

    def test_a_missing_level_is_a_card_error(self) -> None:
        with self.assertRaisesRegex(CardError, "has 2 plan drawings"):
            composites._plan_figures(self.FIG.format("") * 2)


class SlideSwap(unittest.TestCase):
    def _deck(self, folder: Path, presentation: str) -> Path:
        doc = folder / "deck.pptx"
        with zipfile.ZipFile(doc, "w") as z:
            z.writestr("ppt/presentation.xml", presentation)
            z.writestr("ppt/slides/slide1.xml", "<one/>")
        return doc

    def test_the_first_two_slides_change_places(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            doc = self._deck(Path(tmp), '<p:sldIdLst><p:sldId id="1"/><p:sldId id="2"/><p:sldId id="3"/></p:sldIdLst>')
            composites._swap_first_slides(doc, Path(tmp) / "copy.pptx")
            with zipfile.ZipFile(Path(tmp) / "copy.pptx") as z:
                self.assertEqual(
                    z.read("ppt/presentation.xml").decode(),
                    '<p:sldIdLst><p:sldId id="2"/><p:sldId id="1"/><p:sldId id="3"/></p:sldIdLst>',
                )
                self.assertEqual(z.read("ppt/slides/slide1.xml"), b"<one/>")

    def test_a_deck_of_one_slide_is_a_card_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            doc = self._deck(Path(tmp), '<p:sldIdLst><p:sldId id="1"/></p:sldIdLst>')
            with self.assertRaisesRegex(CardError, "1 slide ids"):
                composites._swap_first_slides(doc, Path(tmp) / "copy.pptx")

    def test_slides_apart_in_the_list_are_a_card_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            doc = self._deck(Path(tmp), '<p:sldIdLst><p:sldId id="1"/>\n<p:sldId id="2"/></p:sldIdLst>')
            with self.assertRaisesRegex(CardError, "side by side"):
                composites._swap_first_slides(doc, Path(tmp) / "copy.pptx")


class QuickLook(unittest.TestCase):
    def test_no_qlmanage_is_a_card_error(self) -> None:
        with (
            mock.patch.object(composites.subprocess, "run", side_effect=FileNotFoundError("qlmanage")),
            self.assertRaisesRegex(CardError, "crew-tt23: qlmanage not found"),
        ):
            composites._quicklook("crew-tt23", Path("deck.pptx"))


class PageStyle(unittest.TestCase):
    def test_a_page_without_style_is_a_card_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "p.html").write_text("<p>x</p>", encoding="utf-8")
            with (
                mock.patch.object(page_figures, "PORTAL", Path(tmp)),
                self.assertRaisesRegex(CardError, "p.html has no <style> block"),
            ):
                page_figures._page_style("p.html")


class FillBand(unittest.TestCase):
    def test_no_band_is_a_card_error(self) -> None:
        from PIL import Image

        with self.assertRaisesRegex(CardError, "no lane band"):
            page_figures._fill_band(Image.new("RGB", (100, 630), (250, 250, 250)))


if __name__ == "__main__":
    unittest.main()
