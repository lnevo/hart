"""Behaviour tests for publications/generate_operator_sheet.py: the colours it takes and the sheet it writes.

The sheet build reads the repo's STS-shaped masters, spot_assignments.csv, industry_history.csv and logos. Each
industry's colour is the colour of its STS locations in sts_locations.csv; a test passes its own colours to check the
errors.
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

HERE = REPO_ROOT / "ops/hart-ops"
use("ops/hart-ops/card_pipeline", "ops/hart-ops/publications")

from docx import Document  # noqa: E402

import generate_operator_sheet as gos  # noqa: E402
import industry_facts  # noqa: E402  (on sys.path through car_paths)


def body_text(path: Path) -> str:
    return "\n".join(el.text for el in Document(str(path)).element.body.iter() if el.tag.endswith("}t") and el.text)


class SheetTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_each_sheet_industry_takes_the_colour_of_its_sts_locations(self):
        self.assertEqual(
            gos.industry_colours(),
            {
                "Aristech Chemical Corp.": "yellow",
                "A. Stucki Company": "green",
                "Calgon Carbon Corporation": "purple",
                "Ferrellgas": "red",
                "Kosmos Cement Co.": "pink",
                "Shenango Inc.": "black",
            },
        )

    def test_styles_come_back_for_each_sheet_industry(self):
        styles = gos.load_industry_styles()
        self.assertEqual(sorted(styles), sorted(gos.SHEET_INDUSTRY_ORDER))
        self.assertEqual(styles["Aristech Chemical Corp."]["accent"], "FFD400")
        self.assertEqual(styles["Aristech Chemical Corp."]["text"], "000000")
        self.assertEqual(styles["Calgon Carbon Corporation"]["logo"], "calgon.png")
        self.assertEqual(styles["Calgon Carbon Corporation"]["logo_width"], 2.05)

    def test_an_unknown_colour_is_a_named_error(self):
        with self.assertRaises(gos.IndustryColourMissingError) as caught:
            gos.load_industry_styles({"Nowhere Works": "Chartreuse"})
        self.assertIn("Nowhere Works", str(caught.exception))
        self.assertIsInstance(caught.exception, gos.CardPipelineError)

    def test_locations_of_two_colours_are_a_named_error(self):
        real = industry_facts.locations

        def two(industry_id):
            return [{"color": "pink"}, {"color": "red"}] if industry_id == "kosmos" else real(industry_id)

        with mock.patch.object(industry_facts, "locations", two):
            with self.assertRaises(gos.IndustryColourMissingError) as caught:
                gos.industry_colours()
        self.assertIn(
            "Kosmos Cement Co.: its STS locations in sts_locations.csv give the colours ['pink', 'red']",
            str(caught.exception),
        )

    def test_industry_without_a_logo_gets_none(self):
        styles = gos.load_industry_styles({"Test Works": "Blue"})
        self.assertEqual(
            styles["Test Works"],
            {"accent": styles["Test Works"]["accent"], "text": "0000CD", "logo": None, "logo_width": 0.0},
        )

    def test_generate_writes_industry_and_yard_pages(self):
        out = self.tmp / "sheet.docx"
        pages = gos.generate(out)
        text = body_text(out)
        self.assertEqual(pages, len(gos.SHEET_INDUSTRY_ORDER) + len(gos.YARD_PAGES))
        for yard in gos.YARD_PAGES:
            self.assertIn(yard["title"], text)
        self.assertIn("No numbered spots.", text)
        self.assertIn("TRACKS & SPOTS", text)

    def test_industry_pages_print_the_accurate_names_and_sts_traffic(self):
        out = self.tmp / "sheet.docx"
        gos.generate(out)
        text = body_text(out)
        for name in gos.SHEET_INDUSTRY_ORDER:  # industries.csv's name (ruling 33), not STS's old spelling
            self.assertIn(name, text)
        self.assertNotIn("A Stucki Co", text)
        self.assertNotIn("Ferrel Gas", text)
        self.assertIn("Traffic: " + industry_facts.traffic("aristech")[:1].lower(), text)
        for line in industry_facts.history("aristech"):
            self.assertIn(line, text)
        self.assertNotIn("Founded 1939 as A.C. Ferrell", text)  # Ferrellgas's rows come from STS only
        self.assertIn("Consol Bailey Mine (Greene Co, PA)", text)  # a McKees Rocks-PA supplier in sts_shipments.csv

    def test_generate_without_an_industry_colour_is_a_named_error(self):
        colours = {n: c for n, c in gos.industry_colours().items() if n != "Kosmos Cement Co."}
        with self.assertRaises(gos.IndustryColourMissingError) as caught:
            gos.generate(self.tmp / "sheet.docx", colours)
        self.assertIn("Kosmos Cement Co.", str(caught.exception))
        self.assertFalse((self.tmp / "sheet.docx").exists())


if __name__ == "__main__":
    unittest.main()
