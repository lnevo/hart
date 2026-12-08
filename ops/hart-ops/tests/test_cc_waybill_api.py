"""card_pipeline/cc_waybill_api.py: the API source, the open waybills and the waybills to print (no python-docx).

The API answers come from tests/fixtures/sts_api_session5.json (cut from R1's snapshot); nothing here calls STS.
"""

import json
import sys
import tempfile
import types
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

HERE = REPO_ROOT / "ops/hart-ops"
use("ops/hart-ops/card_pipeline")

import cc_waybill_api as api  # noqa: E402
from card_errors import CardPipelineError  # noqa: E402

FIXTURE = HERE / "tests" / "fixtures" / "sts_api_session5.json"
# The hand-picked list that made the Session 5 sheet, in its order (two codes twice: two pairs each)
SESSION5_CODES = [
    "STUK-STEEL-IN-METAL-SVC",
    "STUK-STEEL-IN-METAL-SVC",
    "COKE-USS-BULK",
    "ARIS-RESIN-OUT-OI-TOLEDO",
    "KOSM-CEMENT-IN-MEDUSA",
    "KOSM-CEMENT-IN-MEDUSA",
    "ARIS-CHEM-IN-DOW-STY",
    "KOSM-CEMENT-IN-KOSMOS",
    "STUK-COILS-OUT-RYERSON",
]


def fixture_get_all(extra: dict | None = None):
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data.update(extra or {})
    return lambda path: [dict(r) for r in data[path]]


class ApiShipments(unittest.TestCase):
    def test_rows_are_by_code_with_every_field_the_labels_read(self) -> None:
        rows = api.shipments_from_api(fixture_get_all())
        self.assertEqual([r["code"] for r in rows], sorted(set(SESSION5_CODES)))
        self.assertEqual(rows[0]["consignment"], "Process Chemicals")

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


class Shortfall(unittest.TestCase):
    ORDERS = [
        {"waybill_number": "004-002", "shipment": "A"},
        {"waybill_number": "005-001", "shipment": "A"},
        {"waybill_number": "005-003", "shipment": "A"},
        {"waybill_number": "005-004", "shipment": "B"},
    ]

    def test_open_waybills_per_shipment_and_per_session(self) -> None:
        self.assertEqual(api.open_waybills(self.ORDERS), Counter(A=3, B=1))
        self.assertEqual(api.open_waybills(self.ORDERS, 5), Counter(A=2, B=1))

    def test_empty_car_orders_are_left_out(self) -> None:
        empty = {"waybill_number": "005-E01", "is_empty_move": True}
        self.assertEqual(api.open_waybills([*self.ORDERS, empty], 5), Counter(A=2, B=1))

    def test_shortfall_and_never_printed(self) -> None:
        rows = api.to_print(Counter(A=3, B=1), {"A": 1, "B": 2, "C": 0}, ["A", "B", "C", "D"])
        self.assertEqual(rows, [api.ToPrint("A", 3, 1, 2), api.ToPrint("C", 0, 0, 1), api.ToPrint("D", 0, 0, 1)])
        self.assertEqual(api.print_list(rows), ["A", "A", "C", "D"])

    def test_record_adds_the_pairs_and_keeps_the_line_ends(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inv = Path(tmp) / "inv.csv"
            inv.write_bytes(b'shipment_code,on_hand_pairs,status,description\r\nA,1,ok,"x, y"\r\nC,0,not_printed,z\r\n')
            api.record_printed(["A", "C", "C"], inv)
            self.assertEqual(
                inv.read_bytes(),
                b'shipment_code,on_hand_pairs,status,description\r\nA,2,ok,"x, y"\r\nC,2,printed,z\r\n',
            )
            with self.assertRaisesRegex(CardPipelineError, "no row for Q"):
                api.record_printed(["Q"], inv)

    RULED = (
        b"shipment_code,on_hand_pairs,need_through_s5,need_peak_s1_s20,short_through_s5,short_peak_s20,status\r\n"
        b"A,0,2,3,2,3,not_printed\r\nB,1,2,3,1,2,short_s5\r\nC,0,0,0,0,0,not_printed\r\n"
        b"D,1,2,3,1,2,short_s5\r\n"
    )

    def test_record_recomputes_short_and_status_by_the_rule(self) -> None:
        """A print recomputes short_* and status; a row not printed is left as it is."""
        with tempfile.TemporaryDirectory() as tmp:
            inv = Path(tmp) / "inv.csv"
            inv.write_bytes(self.RULED)
            api.record_printed(["A", "B", "B", "C"], inv)
            self.assertEqual(
                inv.read_bytes().split(b"\r\n")[1:],
                [
                    b"A,1,2,3,1,2,short_s5",
                    b"B,3,2,3,0,0,fully_covered_s20",
                    b"C,1,0,0,0,0,fully_covered_s20",
                    b"D,1,2,3,1,2,short_s5",
                    b"",
                ],
            )
            with self.assertRaisesRegex(CardPipelineError, "A has need_through_s5 'x'"):
                inv.write_bytes(self.RULED.replace(b"A,0,2,", b"A,0,x,"))
                api.record_printed(["A"], inv)

    def test_the_rule_at_each_status(self) -> None:
        self.assertEqual(api.inventory_rule(0, 2, 3), (2, 3, "not_printed"))
        self.assertEqual(api.inventory_rule(1, 2, 3), (1, 2, "short_s5"))
        self.assertEqual(api.inventory_rule(2, 2, 3), (0, 1, "ok_s5_short_later"))
        self.assertEqual(api.inventory_rule(3, 2, 3), (0, 0, "fully_covered_s20"))

    def test_the_real_inventory_follows_the_rule(self) -> None:
        import csv

        with api.INVENTORY.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                want = api.inventory_rule(
                    int(row["on_hand_pairs"]), int(row["need_through_s5"]), int(row["need_peak_s1_s20"])
                )
                got = (int(row["short_through_s5"]), int(row["short_peak_s20"]), row["status"])
                self.assertEqual(got, want, row["shipment_code"])

    INV = b"shipment_code,on_hand_pairs,status\r\nA,1,ok\r\nC,0,not_printed\r\n"

    def test_a_failed_write_leaves_the_inventory_whole(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inv = Path(tmp) / "inv.csv"
            inv.write_bytes(self.INV)
            with mock.patch.object(api.os, "replace", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(CardPipelineError, "cannot write the waybill inventory"):
                    api.record_printed(["A"], inv)
            self.assertEqual(inv.read_bytes(), self.INV)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ["inv.csv"])

    def test_bad_rows_are_named_errors_and_change_nothing(self) -> None:
        for body, message in (
            (b"shipment_code,on_hand_pairs\r\nA,two\r\n", "A has on_hand_pairs 'two'"),
            (b"shipment_code,on_hand_pairs\r\nA,1,extra\r\n", "more cells than the header"),
            (b"code,pairs\r\nA,1\r\n", "no shipment_code or on_hand_pairs"),
        ):
            with self.subTest(message=message), tempfile.TemporaryDirectory() as tmp:
                inv = Path(tmp) / "inv.csv"
                inv.write_bytes(body)
                with self.assertRaisesRegex(CardPipelineError, message):
                    api.record_printed(["A"], inv)
                self.assertEqual(inv.read_bytes(), body)

    def test_a_missing_inventory_is_a_named_error(self) -> None:
        with self.assertRaisesRegex(CardPipelineError, "cannot read the waybill inventory"):
            api.record_printed(["A"], Path("/nonexistent/inv.csv"))

    def test_read_inventory_says_cannot_read_once(self) -> None:
        with self.assertRaises(CardPipelineError) as cm:
            api.read_inventory(Path("/nonexistent/inv.csv"))
        self.assertEqual(str(cm.exception).count("cannot read the waybill inventory"), 1)

    def test_a_padded_code_stops_read_and_record_alike(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inv = Path(tmp) / "inv.csv"
            inv.write_bytes(b"shipment_code,on_hand_pairs\r\nA ,1\r\n")
            for call in (lambda: api.read_inventory(inv), lambda: api.record_printed(["A"], inv)):
                with self.assertRaisesRegex(CardPipelineError, "has spaces around it"):
                    call()
            self.assertEqual(inv.read_bytes(), b"shipment_code,on_hand_pairs\r\nA ,1\r\n")

    def test_the_real_inventory_reads(self) -> None:
        on_hand = api.read_inventory()
        self.assertIn("COAL-SHEN-BAILEY", on_hand)
        self.assertIn("COAL-SHEN-CONSOL", on_hand)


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

    def test_another_stack_is_refused_before_any_read(self) -> None:
        client = types.SimpleNamespace(
            ApiError=RuntimeError, guard=mock.Mock(side_effect=SystemExit("REFUSING: uat")), get_all=mock.Mock()
        )
        with mock.patch.dict(api.os.environ, {}, clear=False), self.assertRaisesRegex(SystemExit, "REFUSING"):
            api.connect("live", client)
        client.get_all.assert_not_called()

    def test_a_health_answer_that_is_not_json_is_a_named_error(self) -> None:
        client = types.SimpleNamespace(
            ApiError=RuntimeError, guard=mock.Mock(side_effect=ValueError("Expecting value"))
        )
        with mock.patch.dict(api.os.environ, {}, clear=False):
            with self.assertRaisesRegex(CardPipelineError, "cannot reach the live STS"):
                api.connect("live", client)

    def test_an_unreachable_stack_is_a_named_error(self) -> None:
        client = types.SimpleNamespace(ApiError=RuntimeError, guard=mock.Mock(side_effect=OSError("no route")))
        with mock.patch.dict(api.os.environ, {}, clear=False):
            with self.assertRaisesRegex(CardPipelineError, "cannot reach the live STS"):
                api.connect("live", client)


if __name__ == "__main__":
    unittest.main()
