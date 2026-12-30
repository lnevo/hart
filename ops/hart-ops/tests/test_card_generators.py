"""Behaviour of the CC/WB label generator: the shipment reader, the labels a shipment gives and the STS export's
errors. Each run writes to a temp directory against a stand-in sticker sheet."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/card_pipeline")

from docx import Document  # noqa: E402

import generate_cc_waybill_labels as gcl  # noqa: E402
from card_errors import CardPipelineError  # noqa: E402


def shipment(**fields: str) -> gcl.Shipment:
    """A Shipment row: every field blank except FIELDS."""
    row = dict.fromkeys(gcl.SHIPMENT_FIELDS, "")
    row.update(fields)
    return cast("gcl.Shipment", row)  # the keys are SHIPMENT_FIELDS, the TypedDict's own


def stand_in_sheet(path: Path) -> Path:
    doc = Document()
    doc.add_table(rows=3, cols=3)
    doc.save(str(path))
    return path


class TempDir(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)


class ReadShipments(TempDir):
    def write(self, data: object) -> Path:
        path = self.tmp / "cc.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_a_full_list_reads(self) -> None:
        rows = [shipment(code="S1")]
        self.assertEqual(gcl.read_shipments(self.write(rows)), rows)

    def test_a_missing_field_is_named_with_the_shipment(self) -> None:
        row = dict(shipment(code="S9"))  # as the JSON may hold it: a plain object, one field short
        del row["unload_trk"]
        with self.assertRaisesRegex(CardPipelineError, r"shipment 0 \(S9\) has no unload_trk"):
            gcl.read_shipments(self.write([row]))

    def test_not_a_list_or_not_objects_is_refused(self) -> None:
        with self.assertRaisesRegex(CardPipelineError, "expected a list of shipments, found dict"):
            gcl.read_shipments(self.write({"code": "S1"}))
        with self.assertRaisesRegex(CardPipelineError, "shipment 0 is str"):
            gcl.read_shipments(self.write(["S1"]))

    def test_bad_json_is_named_with_its_cause(self) -> None:
        path = self.tmp / "cc.json"
        path.write_text("[", encoding="utf-8")
        with self.assertRaisesRegex(CardPipelineError, "cannot read the shipments") as cm:
            gcl.read_shipments(path)
        self.assertIsInstance(cm.exception.__cause__, ValueError)


class Labels(unittest.TestCase):
    def test_one_shipment_gives_an_empty_then_a_freight_label(self) -> None:
        s = shipment(
            code=" S1 ",
            consignment="Coal",
            car_code="HT",
            load_loc="MINE",
            load_sta="Mine",
            load_trk="Staging",
            load_spot="OUT",
            unload_loc="AEP",
            unload_rpt="AEP plant",
            unload_sta="Columbus",
            unload_trk="T4",
            unload_spot="in",
            special=" hold ",
            load_color="pink",
        )
        with mock.patch.object(gcl, "logo_for_party", lambda party: f"logo:{party}"):
            empty, freight = gcl.labels_from_shipments([s])
        self.assertEqual(
            empty,
            {
                "BillKind": "empty",
                "ShipmentCode": "S1",
                "ToLocation": "MINE",
                "Station": "Mine",
                "Track": "STAGING",
                "Spot": "IN",
                "Flow": "IN",
                "CarCode": "HT",
                "Consignment": "Coal",
                "Color": "pink",
                "Description": "",
                "LogoParty": "Mine",
                "LogoPath": "logo:Mine",
            },
        )
        self.assertEqual(freight["Station"], "AEP plant")  # the reporting station wins over the routing one
        self.assertEqual((freight["Track"], freight["Spot"], freight["Flow"]), ("T4", "in", "IN"))
        self.assertEqual((freight["FromLocation"], freight["FromStation"]), ("MINE", "Mine"))
        self.assertEqual(freight["Special"], "hold")

    def test_a_null_field_reads_as_blank(self) -> None:
        s = shipment(code="S1")
        s["special"] = None  # type: ignore[typeddict-item]  # what the STS JSON holds for an empty column
        with mock.patch.object(gcl, "logo_for_party", lambda party: ""):
            self.assertEqual(gcl.labels_from_shipments([s])[1]["Special"], "")

    def test_padding_fills_the_last_page_with_blank_freight_labels(self) -> None:
        padded = gcl.pad_to_page([{"BillKind": "empty"}] * 10)
        self.assertEqual(len(padded), 18)
        self.assertEqual(padded[-1], gcl.FILLER)
        self.assertIsNot(padded[-1], gcl.FILLER)
        self.assertEqual(len(gcl.pad_to_page([{"BillKind": "empty"}] * 9)), 9)


class CcMain(TempDir):
    def test_main_writes_two_labels_a_shipment_on_whole_pages(self) -> None:
        sheet = stand_in_sheet(self.tmp / "sheet.docx")
        data = self.tmp / "cc.json"
        data.write_text(json.dumps([shipment(code=f"S{i}") for i in range(5)]), encoding="utf-8")
        out = self.tmp / "out" / "labels.docx"
        built: list[int] = []
        with (
            mock.patch.object(gcl.car_paths, "require_sticker_sheet", lambda: sheet),
            mock.patch.object(gcl.g, "build_cc_waybill_label", lambda cell, *, idx, record: built.append(idx)),
            contextlib.redirect_stdout(io.StringIO()) as stdout,
        ):
            gcl.main(["--json", str(data), "--output", str(out)])
        self.assertEqual(built, list(range(18)))
        self.assertEqual(len(Document(str(out)).tables), 2)
        self.assertIn("5 shipments → 5 empty + 5 freight labels · 2 sticker pages", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
