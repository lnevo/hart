"""Behaviour tests for the shared OOXML helpers (publications/hart_ooxml.py), the master's destination colours
(crew_master.swatches) where the cards and publications read them, and hart_pub_helpers."""

from __future__ import annotations

import importlib
import sys
import unittest
import unittest.mock as mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

HERE = REPO_ROOT / "ops/hart-ops"
use("ops/hart-ops/card_pipeline")
use("ops/hart-ops/publications")

from docx import Document  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402

import card_template_cc_label as ctcc  # noqa: E402
import crew_master  # noqa: E402
import hart_ooxml  # noqa: E402
import hart_pub_colorkey  # noqa: E402
import hart_pub_helpers as hph  # noqa: E402
import rebuild_operator_primer as primer  # noqa: E402

MASTER = crew_master.load()


def cell():
    return Document().add_table(rows=1, cols=1).rows[0].cells[0]


class Ooxml(unittest.TestCase):
    def test_shade_cell_keeps_each_attribute_order(self):
        c = cell()
        hart_ooxml.shade_cell(c, "AABBCC")
        hart_ooxml.shade_cell(c, "112233", auto_color=True)
        shd = c._tc.tcPr.findall(qn("w:shd"))
        self.assertEqual([a.split("}")[1] for a in shd[0].attrib], ["fill", "val"])
        self.assertEqual([a.split("}")[1] for a in shd[1].attrib], ["val", "color", "fill"])
        self.assertEqual(shd[1].get(qn("w:color")), "auto")

    def test_shade_cell_rejects_a_fill_that_is_not_rrggbb(self):
        with self.assertRaisesRegex(ValueError, "#FFC0CB"):
            hart_ooxml.shade_cell(cell(), "#FFC0CB")

    def test_set_row_height_leaves_one_exact_height_in_whole_twips(self):
        row = Document().add_table(rows=1, cols=1).rows[0]
        hart_ooxml.set_row_height(row, 16)
        hart_ooxml.set_row_height(row, 17.33)
        heights = row._tr.trPr.findall(qn("w:trHeight"))
        self.assertEqual(len(heights), 1)
        self.assertEqual((heights[0].get(qn("w:val")), heights[0].get(qn("w:hRule"))), ("346", "exact"))


class MasterColours(unittest.TestCase):
    def test_fill_hex_names_a_missing_colour(self):
        with self.assertRaisesRegex(KeyError, "no color 'mauve'"):
            crew_master.fill_hex(MASTER, "mauve")

    def test_cards_take_the_master_fill(self):
        sw = crew_master.swatches(MASTER)
        self.assertEqual(ctcc.sts_color_hex()["pink"], sw["pink"].fill)
        self.assertEqual(ctcc.sts_color_hex()["mediumblue"], sw["blue"].fill)
        self.assertEqual(ctcc.sts_color_hex()["white"], "FFFFFF")  # STS-only

    def test_primer_legend_is_the_master_colours(self):
        sw = crew_master.swatches(MASTER)
        self.assertEqual(
            [(r[0], r[1], r[2], r[3]) for r in primer.BLOCK_LEGEND],
            [(s.label, s.fill, s.ink, s.dest) for s in sw.values()],
        )


class PubHelpers(unittest.TestCase):
    def test_import_reads_no_file(self):
        hph._master.cache_clear()
        with mock.patch.object(crew_master, "load", side_effect=AssertionError("read at import")):
            importlib.reload(hph)
        hph._master.cache_clear()

    def test_back_page_without_the_map_names_it(self):
        with self.assertRaisesRegex(FileNotFoundError, "nope.png"):
            hph.add_diagram_and_timetable_page(Document(), map_path="/nonexistent/nope.png")

    def test_missing_map_is_a_publication_asset_error(self):
        with self.assertRaises(hph.PublicationAssetError):
            hph.add_station_map_page(Document(), map_path="/nonexistent/nope.png")

    def test_unpinned_color_key_has_a_heading_and_every_swatch(self):
        doc = Document()
        hph.add_abridged_color_key(doc, heading="Colors")
        self.assertEqual(doc.paragraphs[0].text, "COLORS")
        offline, island = crew_master.color_key(MASTER)
        table = doc.tables[0]
        self.assertEqual(len(table.rows), 1 + len(island))
        fills = [
            [shd.get(qn("w:fill")) for shd in row.cells[0]._tc.tcPr.findall(qn("w:shd"))][-1]
            for row in table.rows[1 : 1 + len(offline)]
        ]
        self.assertEqual(fills, [fill for fill, _ in offline])
        self.assertEqual([row.cells[3].text for row in table.rows[1:]], [dest for _, dest in island])

    def test_more_interchange_than_island_colours_is_refused(self):
        groups = ([("FF0000", "A"), ("00FF00", "B")], [("0000FF", "C")])
        with mock.patch.object(crew_master, "color_key", lambda m: groups):
            with self.assertRaisesRegex(hph.ColorKeyError, "2 interchange colours and 1 island"):
                hph.add_abridged_color_key(Document())


class PubHelperGroups(unittest.TestCase):
    def test_masthead_prints_its_words(self):
        doc = Document()
        hph.add_masthead(doc, hph.Masthead("Crew Sheet", "Sub line", "CI-9", revision="B", effective="1 May 2026"))
        texts = [p.text for p in doc.paragraphs]
        self.assertIn("Crew Sheet  ·  Revision B", texts)
        self.assertIn("Sub line", texts)
        self.assertIn("Publication CI-9", texts)
        self.assertIn("Effective 1 May 2026", texts)
        self.assertEqual(texts.count("Revision B"), 1)

    def test_the_colour_key_lives_in_its_module_and_helpers_re_export_it(self):
        self.assertIs(hph.add_abridged_color_key, hart_pub_colorkey.add_abridged_color_key)
        self.assertIs(hph._master, hart_pub_colorkey._master)
        self.assertIs(hph.ColorKeyError, hart_pub_colorkey.ColorKeyError)
        self.assertIs(hph.float_table_to_page_y, hart_ooxml.float_table_to_page_y)
        self.assertEqual(hart_pub_colorkey.KeyPin(), (8.0, 0.42))


if __name__ == "__main__":
    unittest.main()
