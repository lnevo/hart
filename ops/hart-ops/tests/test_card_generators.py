"""Behaviour of the CC/WB label generator: the shipment reader, the row a shipment gives the plugin and the docx it
writes. Each run writes to a temp directory."""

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
from docx.oxml.ns import qn  # noqa: E402

import generate_cc_waybill_labels as gcl  # noqa: E402
from card_errors import CardPipelineError  # noqa: E402


def shipment(**fields: str) -> gcl.Shipment:
    """A Shipment row: every field blank except FIELDS."""
    row = dict.fromkeys(gcl.SHIPMENT_FIELDS, "")
    row.update(fields)
    return cast("gcl.Shipment", row)  # the keys are SHIPMENT_FIELDS, the TypedDict's own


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


class WaybillRow(unittest.TestCase):
    def test_a_shipment_in_the_plugins_columns(self) -> None:
        row = gcl.waybill_row(
            shipment(
                code=" S1 ",
                consignment="Coal",
                car_code="HT",
                load_loc="MINE",
                load_sta="Mine",
                unload_rpt="AEP plant",
                unload_sta="Columbus",
                load_color="Pink",
                unload_color="no-such-colour",
            )
        )
        self.assertEqual(
            (row["code"], row["commodity"], row["car_type"], row["load_location"]), ("S1", "Coal", "HT", "MINE")
        )
        self.assertEqual(row["load_station"], "Mine")
        self.assertEqual(row["unload_station"], "AEP plant")  # the reporting station wins over the routing one
        self.assertEqual((row["load_color"], row["unload_color"]), ("pink", ""))

    def test_a_null_field_reads_as_blank(self) -> None:
        s = shipment(code="S1")
        s["description"] = None  # type: ignore[typeddict-item]  # what the STS JSON holds for an empty column
        self.assertEqual(gcl.waybill_row(s)["description"], "")

    def test_a_party_whose_logo_file_is_missing_is_left_out(self) -> None:
        logos = {"Here": "operator_logos/hart.png", "Gone": "operator_logos/no-such.png"}
        with mock.patch.object(gcl, "party_logos", lambda: logos):
            settings = gcl.waybill_settings()
        self.assertEqual(settings["logos"], {"Here": str(gcl.BASE / "operator_logos/hart.png")})
        self.assertEqual(settings["logo"], str(gcl.HART_LOGO))


class CcMain(TempDir):
    def test_main_writes_two_labels_a_shipment_on_whole_pages(self) -> None:
        rows = [
            shipment(code=f"S{i}", load_loc="MINE", unload_loc="AEP", load_trk="Staging", load_spot="OUT")
            for i in range(5)
        ]
        data = self.tmp / "cc.json"
        data.write_text(json.dumps(rows), encoding="utf-8")
        out = self.tmp / "out" / "labels.docx"
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            gcl.main(["--json", str(data), "--output", str(out)])
        pages = Document(str(out)).tables
        text = ["".join(t.text or "" for t in page._tbl.iter(qn("w:t"))) for page in pages]
        self.assertEqual(len(pages), 2)
        self.assertEqual("".join(text).count("Form HART-CCWB-001"), 18)
        self.assertEqual((text[0].count("EMPTY"), text[0].count("FREIGHT")), (5, 4))
        self.assertEqual("".join(text).count("STAGING  ·  IN"), 5)
        self.assertIn("5 shipments → 5 empty + 5 freight labels · 2 sticker pages", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
