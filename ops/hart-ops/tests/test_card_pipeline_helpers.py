"""Behaviour of the card pipeline's shared helpers: the sticker deck writer, the hartlib path
finder and the STS shipment export the CC/WB labels read."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "card_pipeline"))

from docx import Document  # noqa: E402

import card_template_sheet as cts  # noqa: E402
import hartlib_path  # noqa: E402
from card_errors import CardPipelineError  # noqa: E402

class TempDir(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def write(self, name: str, text: str) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class StickerDeck(TempDir):
    def sheet(self) -> Path:
        path = self.tmp / "sheet.docx"
        doc = Document()
        doc.add_paragraph("template intro")
        doc.add_table(rows=3, cols=3)
        doc.save(path)
        return path

    def test_an_empty_deck_stops_and_writes_nothing(self):
        out = self.tmp / "out" / "deck.docx"
        with self.assertRaisesRegex(CardPipelineError, "no cards to write"):
            cts.write_sticker_deck([], lambda cell, idx, rec: None, sticker_sheet=self.sheet(), output=out)
        self.assertFalse(out.exists())

    def test_a_short_deck_fills_its_slots_in_order_on_one_page(self):
        out = self.tmp / "out" / "deck.docx"
        calls: list[tuple[int, str]] = []

        def fill(cell, idx: int, rec: str) -> None:
            calls.append((idx, rec))
            cell.text = rec

        cts.write_sticker_deck(["a", "b"], fill, sticker_sheet=self.sheet(), output=out)
        self.assertEqual(calls, [(0, "a"), (1, "b")])
        doc = Document(str(out))
        self.assertEqual(len(doc.tables), 1)
        self.assertEqual([c.text for c in doc.tables[0].rows[0].cells], ["a", "b", ""])
        self.assertEqual(sorted(p.name for p in out.parent.iterdir()), ["deck.docx"])

    def test_ten_cards_take_two_pages_and_idx_runs_on(self):
        out = self.tmp / "deck.docx"
        seen: list[int] = []
        cts.write_sticker_deck(list(range(10)), lambda cell, idx, rec: seen.append(idx),
                               sticker_sheet=self.sheet(), output=out)
        self.assertEqual(seen, list(range(10)))
        self.assertEqual(len(Document(str(out)).tables), 2)
        self.assertEqual(cts.page_count(10), 2)
        self.assertEqual(cts.page_count(9), 1)


class HartlibPath(TempDir):
    def test_finds_the_nearest_src_and_puts_it_on_the_path_once(self):
        src = self.tmp / "repo/tools/hartlib/src"
        src.mkdir(parents=True)
        start = self.write("repo/ops/hart-ops/card_pipeline/x.py", "")
        with mock.patch.object(sys, "path", ["other"]):
            self.assertEqual(hartlib_path.ensure_on_path(start), src.resolve())
            hartlib_path.ensure_on_path(start)
            self.assertEqual(sys.path, [str(src.resolve()), "other"])

    def test_no_checkout_above_raises_a_named_error(self):
        start = self.write("loose/x.py", "")
        with self.assertRaises(hartlib_path.HartlibNotFoundError) as cm:
            hartlib_path.find_hartlib_src(start)
        self.assertIsInstance(cm.exception, CardPipelineError)
        self.assertIn("hart checkout", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
