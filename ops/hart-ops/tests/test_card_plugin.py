"""The car-cards plugin behind bin/cars: the crop picker on the review page, sheet-import, the card writer and errors."""

import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline")

from docx import Document  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402

import card_plugin  # noqa: E402
import intake_stages as stages  # noqa: E402

VIEW = {"kind": "car", "view": "picker/a.car.jpg", "scale": 1.0, "w": 400, "h": 300, "auto_box": [1, 2, 300, 100]}


def row(photo, **fields):
    r = dict.fromkeys(stages.REVIEW_COLUMNS, "")
    r.update({"photo": photo, "kind": "car", "status": "pending", "blur": "100", **fields})
    return r


def batch_with_a_view(root):
    batch = Path(root) / "b1"
    (batch / "picker").mkdir(parents=True)
    (batch / "picker/a.car.jpg").write_bytes(b"x")
    card_plugin.picker.write_data(batch, {"a.jpg": VIEW})
    return batch


class Errors(unittest.TestCase):
    def test_a_missing_submodule_names_the_command_that_fixes_it(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(stages.CardPipelineError) as caught:
            card_plugin.require_plugin(Path(tmp))
        self.assertIn("git submodule update --init external/model-railroad-skills", str(caught.exception))

    def test_a_bad_box_is_a_pipeline_error(self):
        ctx = SimpleNamespace(IMAGES_DIR=Path("/nowhere"), FINAL_DIR=Path("/nowhere"))
        for box in ("1,2,3", "a,b,c,d", "0,0,10,10"):
            with self.subTest(box=box), self.assertRaises(stages.CardPipelineError):
                card_plugin.recut(Path("/nowhere"), row("a.jpg", crop=box), ctx)


class Page(unittest.TestCase):
    def test_buttons_only_for_photos_with_a_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            batch = batch_with_a_view(tmp)
            rows = [row("a.jpg", image="/x/a.png"), row("b.jpg", image="/x/b.png")]
            stages.contact_sheet(batch / "review.html", rows)
            text = (batch / "review.html").read_text(encoding="utf-8")
        self.assertEqual(text.count("Adjust crop</button>"), 1)
        self.assertIn('data-f="crop"', text)
        self.assertIn("Use this crop", text)
        self.assertEqual(text.count("'bin/cars crop '"), 2)
        self.assertNotIn("'cards crop '", text)

    def test_no_picker_without_views(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "b1" / "review.html"
            path.parent.mkdir()
            stages.contact_sheet(path, [row("a.jpg", image="/x/a.png")])
            text = path.read_text(encoding="utf-8")
        self.assertNotIn("Adjust crop</button>", text)

    def test_view_for_other_kind_is_not_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            *_, views = card_plugin.picker_page(batch_with_a_view(tmp), [row("a.jpg", kind="loco")])
        self.assertEqual(views, set())


class SheetImport(unittest.TestCase):
    def test_only_changed_crops_are_cut(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            batch = root / "b1"
            batch.mkdir()
            old = [row("a.jpg", crop="1,1,100,100"), row("b.jpg"), row("c.jpg", crop="5,5,100,100")]
            new = [dict(r) for r in old]
            new[1]["crop"] = "2,2,200,100"  # newly picked
            new[2]["crop"] = "6,6,100,100"  # changed
            stages.write_csv(batch / "review.csv", stages.REVIEW_COLUMNS, old)
            stages.write_csv(root / "down.csv", stages.REVIEW_COLUMNS, new)
            cut = []
            with (
                mock.patch.object(stages, "BATCH_ROOT", root),
                mock.patch.object(card_plugin, "recut", side_effect=lambda b, r, ctx: cut.append(r["photo"])),
                mock.patch.object(stages, "refresh_rows"),
            ):
                stages.cmd_sheet_import(SimpleNamespace(batch="b1", file=str(root / "down.csv")), None)
            saved = stages.read_csv(batch / "review.csv")
        self.assertEqual(cut, ["b.jpg", "c.jpg"])
        self.assertEqual([r["crop"] for r in saved], ["1,1,100,100", "2,2,200,100", "6,6,100,100"])

    def test_sheet_without_crop_column_still_imports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "b1").mkdir()
            cols = [c for c in stages.REVIEW_COLUMNS if c != "crop"]
            stages.write_csv(root / "b1" / "review.csv", cols, [row("a.jpg")])
            stages.write_csv(root / "down.csv", cols, [row("a.jpg")])
            with mock.patch.object(stages, "BATCH_ROOT", root), mock.patch.object(stages, "refresh_rows"):
                stages.cmd_sheet_import(SimpleNamespace(batch="b1", file=str(root / "down.csv")), None)
            self.assertEqual(stages.read_csv(root / "b1" / "review.csv")[0]["crop"], "")


def record(number: str, **fields) -> dict:
    return {"Type": "Hopper", "RoadName": "CSX", "RoadNumber": number, "Description": "Black", **fields}


class WriteCards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "out" / "deck.docx"

    def test_cards_and_trains_run_on_in_order_nine_to_a_page(self):
        cards = [(record(f"N{i}"), None) for i in range(9)] + [(record("EXTRA", Type="Train", Orders=[]), None)]
        card_plugin.write_cards(cards, self.out)
        pages = ["".join(t.text or "" for t in page._tbl.iter(qn("w:t"))) for page in Document(str(self.out)).tables]
        self.assertEqual(len(pages), card_plugin.page_count(10))
        self.assertEqual(re.findall(r"N\d", pages[0]), [f"N{i}" for i in range(9)])
        self.assertIn("Form HART-CC-001    Rev A", pages[0])
        self.assertIn("TRAINWORK ORDERS", pages[1])
        self.assertEqual([p.name for p in self.out.parent.iterdir()], ["deck.docx"])

    def test_no_cards_stop_and_write_nothing(self):
        with self.assertRaisesRegex(stages.CardPipelineError, "no cards to write"):
            card_plugin.write_cards([], self.out)
        self.assertFalse(self.out.exists())

    def test_a_refused_waybill_is_a_pipeline_error_and_leaves_the_old_file(self):
        self.out.parent.mkdir()
        self.out.write_bytes(b"old")
        with self.assertRaisesRegex(stages.CardPipelineError, "load_location is missing or blank"):
            card_plugin.write_waybills([{"code": "S1"}], {}, self.out)
        self.assertEqual(self.out.read_bytes(), b"old")


if __name__ == "__main__":
    unittest.main()
