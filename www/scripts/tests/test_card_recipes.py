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
from share_card_recipes import composites, editor_view, forms, page_figures  # noqa: E402


class ShownLines(unittest.TestCase):
    def test_from_the_doc_comment_cut_to_the_code_area(self) -> None:
        src = ["x;", "/**", " * f", " */", "static int f(void) {", "  return 1;", "}"]
        self.assertEqual(editor_view.shown_lines(src, "f"), (2, 7))
        self.assertEqual(editor_view.shown_lines(src, "f", rows=4), (2, 5))


class PaperworkForm(unittest.TestCase):
    def test_the_style_block_is_split_from_the_body_and_the_site_filled_in(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(forms, "PAPERWORK", Path(tmp)):
            (Path(tmp) / "x.html").write_text("<style>\na{}\n</style>\n<p>{site}y</p>\n", encoding="utf-8")
            self.assertEqual(forms.form("x", "http://s/"), ("<p>http://s/y</p>", "a{}\n"))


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
