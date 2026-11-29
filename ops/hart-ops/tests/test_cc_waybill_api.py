"""card_pipeline/cc_waybill_api.py and the label script's API source, shipment list and waybills to print.

The API answers come from tests/fixtures/sts_api_session5.json (cut from R1's snapshot); nothing here calls STS.
"""
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from collections import Counter
from pathlib import Path
from typing import Any, cast
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "card_pipeline"))

from docx import Document  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402

import cc_waybill_api as api  # noqa: E402
import generate_cc_waybill_labels as gcl  # noqa: E402
from card_errors import CardPipelineError  # noqa: E402

FIXTURE = HERE / "tests" / "fixtures" / "sts_api_session5.json"
SESSION5 = HERE / "docs" / "print" / "waybills" / "HART_CC_Waybill_Labels_Session5_Missing.docx"
# The hand-picked list that made the Session 5 sheet, in its order (two codes twice: two pairs each)
SESSION5_CODES = ["STUK-STEEL-IN-METAL-SVC", "STUK-STEEL-IN-METAL-SVC", "COKE-USS-BULK", "ARIS-RESIN-OUT-OI-TOLEDO",
                  "KOSM-CEMENT-IN-MEDUSA", "KOSM-CEMENT-IN-MEDUSA", "ARIS-CHEM-IN-DOW-STY", "KOSM-CEMENT-IN-KOSMOS",
                  "STUK-COILS-OUT-RYERSON"]


def fixture_get_all(extra: dict | None = None):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data.update(extra or {})
    return lambda path: [dict(r) for r in data[path]]


def cell_text(tc) -> list[str]:
    """Every paragraph's text in a sticker slot, blanks included, so the rows and their order count too."""
    return ["".join(t.text or "" for t in p.iter(qn("w:t"))) for p in tc.iter(qn("w:p"))]


def cell_fills(tc) -> list[str]:
    return [s.get(qn("w:fill")) for s in tc.iter(qn("w:shd"))]


def docx_slots(path: Path) -> list:
    return [cell._tc for table in Document(str(path)).tables for row in table.rows for cell in row.cells]


def render(record) -> object:
    cell = Document().add_table(rows=1, cols=1).rows[0].cells[0]
    gcl.g.build_cc_waybill_label(cell, idx=0, record=record)
    return cell._tc


class Session5Sheet(unittest.TestCase):
    """Ruling 17: the API source and the shipment list give the labels of the Session 5 sheet."""

    labels: list[Any]
    slots: list[Any]

    @classmethod
    def setUpClass(cls) -> None:
        shipments = cast(list[gcl.Shipment], api.shipments_from_api(fixture_get_all()))
        cls.labels = gcl.labels_from_shipments(gcl.select_shipments(shipments, SESSION5_CODES))
        cls.slots = docx_slots(SESSION5)

    def test_eighteen_labels_fill_the_two_pages(self) -> None:
        self.assertEqual(len(self.labels), 18)
        self.assertEqual(len(self.slots), 18)

    def test_each_label_has_the_text_of_its_slot(self) -> None:
        for i, (record, slot) in enumerate(zip(self.labels, self.slots)):
            with self.subTest(slot=i, code=record["ShipmentCode"], kind=record["BillKind"]):
                self.assertEqual(cell_text(render(record)), cell_text(slot))

    def test_each_label_has_the_shading_of_its_slot(self) -> None:
        for i, (record, slot) in enumerate(zip(self.labels, self.slots)):
            with self.subTest(slot=i, code=record["ShipmentCode"]):
                self.assertEqual(cell_fills(render(record)), cell_fills(slot))


class ApiShipments(unittest.TestCase):
    def test_rows_are_by_code_with_every_field_the_labels_read(self) -> None:
        rows = api.shipments_from_api(fixture_get_all())
        self.assertEqual([r["code"] for r in rows], sorted(set(SESSION5_CODES)))
        for row in rows:
            self.assertEqual(set(row), set(gcl.SHIPMENT_FIELDS))

    def test_a_blank_reporting_station_falls_back_to_the_station(self) -> None:
        get = fixture_get_all()
        locs = get("/locations")
        for loc in locs:
            loc["rpt_station"] = ""
        rows = api.shipments_from_api(fixture_get_all({"/locations": locs}))
        self.assertTrue(all(r["load_rpt"] == r["load_sta"] for r in rows))

    def test_a_missing_location_reads_blank(self) -> None:
        ships = fixture_get_all()("/shipments")[:1]
        ships[0]["unloading_location_id"] = None
        row = api.shipments_from_api(fixture_get_all({"/shipments": ships}))[0]
        self.assertEqual((row["unload_loc"], row["unload_sta"], row["unload_rpt"]), ("", "", ""))


class ShipmentList(unittest.TestCase):
    def test_an_unknown_code_is_named(self) -> None:
        with self.assertRaisesRegex(CardPipelineError, "NOPE"):
            gcl.select_shipments([cast(gcl.Shipment, {"code": "A"})], ["A", "NOPE"])

    def test_codes_split_on_commas_and_spaces(self) -> None:
        self.assertEqual(gcl.parse_args(["--shipments", "A, B,A"]).shipments, ["A", "B", "A"])


class Shortfall(unittest.TestCase):
    ORDERS = [{"waybill_number": "004-002", "shipment": "A"}, {"waybill_number": "005-001", "shipment": "A"},
              {"waybill_number": "005-003", "shipment": "A"}, {"waybill_number": "005-004", "shipment": "B"}]

    def test_open_waybills_per_shipment_and_per_session(self) -> None:
        self.assertEqual(api.open_waybills(self.ORDERS), Counter(A=3, B=1))
        self.assertEqual(api.open_waybills(self.ORDERS, 5), Counter(A=2, B=1))

    def test_shortfall_and_never_printed(self) -> None:
        rows = api.to_print(Counter(A=3, B=1), {"A": 1, "B": 2, "C": 0}, ["A", "B", "C", "D"])
        self.assertEqual(rows, [api.ToPrint("A", 3, 1, 2), api.ToPrint("C", 0, 0, 1), api.ToPrint("D", 0, 0, 1)])
        self.assertEqual(api.print_list(rows), ["A", "A", "C", "D"])

    def test_record_adds_the_pairs_and_keeps_the_line_ends(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inv = Path(tmp) / "inv.csv"
            inv.write_bytes(b"shipment_code,on_hand_pairs,status,description\r\n"
                            b"A,1,ok,\"x, y\"\r\nC,0,not_printed,z\r\n")
            api.record_printed(["A", "C", "C"], inv)
            self.assertEqual(inv.read_bytes(), b"shipment_code,on_hand_pairs,status,description\r\n"
                                               b"A,2,ok,\"x, y\"\r\nC,2,printed,z\r\n")
            with self.assertRaisesRegex(CardPipelineError, "no row for Q"):
                api.record_printed(["Q"], inv)

    def test_the_real_inventory_reads(self) -> None:
        on_hand = api.read_inventory()
        self.assertIn("COAL-SHEN-BAILEY", on_hand)
        self.assertIn("COAL-SHEN-CONSOL", on_hand)

    def test_to_print_lists_the_shortfall_from_the_car_orders(self) -> None:
        orders = [{"waybill_number": "005-001", "shipment": "COKE-USS-BULK"}] * 3
        with tempfile.TemporaryDirectory() as tmp:
            inv = Path(tmp) / "inv.csv"
            inv.write_text("shipment_code,on_hand_pairs\n" + "".join(
                f"{c},1\n" for c in sorted(set(SESSION5_CODES))), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                gcl.main(["--to-print", "--list-only", "--inventory", str(inv)],
                         get_all=fixture_get_all({"/car-orders": orders}))
        self.assertIn("COKE-USS-BULK", out.getvalue())
        self.assertIn("2 pairs for 1 shipments", out.getvalue())


class Connect(unittest.TestCase):
    def test_an_unknown_stack_is_refused(self) -> None:
        with self.assertRaisesRegex(CardPipelineError, "unknown STS stack"):
            api.connect("prod")

    def test_the_named_stack_is_checked_before_reading(self) -> None:
        client = types.SimpleNamespace(ApiError=RuntimeError, guard=mock.Mock(), get_all=mock.Mock(return_value=[]))
        with mock.patch.dict(api.os.environ, {}, clear=False):
            get_all = api.connect("live", client)
            self.assertEqual(api.os.environ["STS_API_URL"], api.STACK_URLS["live"])
            self.assertEqual(api.os.environ["STS_EXPECT_STACK"], "live")
        client.guard.assert_called_once()
        self.assertEqual(get_all("/shipments"), [])

    def test_an_unreachable_stack_is_a_named_error(self) -> None:
        client = types.SimpleNamespace(ApiError=RuntimeError, guard=mock.Mock(side_effect=OSError("no route")))
        with mock.patch.dict(api.os.environ, {}, clear=False):
            with self.assertRaisesRegex(CardPipelineError, "cannot reach the live STS"):
                api.connect("live", client)


if __name__ == "__main__":
    unittest.main()
