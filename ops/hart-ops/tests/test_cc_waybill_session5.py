"""generate_cc_waybill_labels.py on the API source: the shipment list and --to-print.

The API answers come from tests/fixtures/sts_api_session5.json (cut from R1's snapshot); nothing here calls STS.
test_cc_waybill_api.py tests cc_waybill_api.py without python-docx.
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from typing import cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

HERE = REPO_ROOT / "ops/hart-ops"
use("ops/hart-ops/card_pipeline")

import generate_cc_waybill_labels as gcl  # noqa: E402
from card_errors import CardPipelineError  # noqa: E402

FIXTURE = HERE / "tests" / "fixtures" / "sts_api_session5.json"
# Session 5's shipment codes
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


class ShipmentList(unittest.TestCase):
    def test_an_unknown_code_is_named(self) -> None:
        with self.assertRaisesRegex(CardPipelineError, "NOPE"):
            gcl.select_shipments([cast(gcl.Shipment, {"code": "A"})], ["A", "NOPE"])

    def test_codes_split_on_commas_and_spaces(self) -> None:
        self.assertEqual(gcl.parse_args(["--shipments", "A, B,A"]).shipments, ["A", "B", "A"])


class ToPrint(unittest.TestCase):
    def test_to_print_lists_the_shortfall_from_the_car_orders(self) -> None:
        orders = [{"waybill_number": "005-001", "shipment": "COKE-USS-BULK"}] * 3
        with tempfile.TemporaryDirectory() as tmp:
            inv = Path(tmp) / "inv.csv"
            inv.write_text(
                "shipment_code,on_hand_pairs\n" + "".join(f"{c},1\n" for c in sorted(set(SESSION5_CODES))),
                encoding="utf-8",
            )
            with contextlib.redirect_stdout(io.StringIO()) as out:
                gcl.main(
                    ["--to-print", "--list-only", "--inventory", str(inv)],
                    get_all=fixture_get_all({"/car-orders": orders}),
                )
        self.assertIn("COKE-USS-BULK", out.getvalue())
        self.assertIn("2 pairs for 1 shipments", out.getvalue())

    def run_main(self, args: list[str], orders: list, inventory: str) -> tuple[str, Path, Path]:
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        inv, out_docx = tmp / "inv.csv", tmp / "out.docx"
        inv.write_bytes(inventory.encode())
        # generate() needs the vendor sticker sheet (not in git); the labels it gets are what these tests check
        fake = mock.patch.object(gcl, "generate", side_effect=lambda labels, path: path.write_bytes(b"docx"))
        with fake, contextlib.redirect_stdout(io.StringIO()) as out:
            gcl.main(
                ["--to-print", "--inventory", str(inv), "--output", str(out_docx), *args],
                get_all=fixture_get_all({"/car-orders": orders}),
            )
        return out.getvalue(), inv, out_docx

    def full_inventory(self, pairs: int) -> str:
        return "shipment_code,on_hand_pairs,status\r\n" + "".join(
            f"{c},{pairs},ok\r\n" for c in sorted(set(SESSION5_CODES))
        )

    def test_an_open_order_with_no_sts_shipment_is_named_and_the_rest_print(self) -> None:
        orders = [{"waybill_number": "005-001", "shipment": "GONE"}] + [
            {"waybill_number": "005-002", "shipment": "COKE-USS-BULK"}
        ] * 2
        out, _, docx = self.run_main([], orders, self.full_inventory(1))
        self.assertIn("Not printed: GONE has 1 open car orders but no STS shipment", out)
        self.assertTrue(docx.exists())
        self.assertIn("1 shipments", out)

    def test_record_adds_the_printed_pairs(self) -> None:
        orders = [{"waybill_number": "005-002", "shipment": "COKE-USS-BULK"}] * 3
        out, inv, _ = self.run_main(["--record"], orders, self.full_inventory(1))
        self.assertIn("Recorded 2 pairs", out)
        self.assertIn(b"COKE-USS-BULK,3,ok\r\n", inv.read_bytes())

    def test_record_refuses_before_the_docx_when_the_inventory_lacks_a_code(self) -> None:
        inventory = self.full_inventory(1).replace("COKE-USS-BULK,1,ok\r\n", "")
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (tmp / "inv.csv").write_text(inventory, encoding="utf-8", newline="")
        with (
            contextlib.redirect_stdout(io.StringIO()),
            self.assertRaisesRegex(CardPipelineError, "no row for COKE-USS-BULK"),
        ):
            gcl.main(
                ["--to-print", "--record", "--inventory", str(tmp / "inv.csv"), "--output", str(tmp / "o.docx")],
                get_all=fixture_get_all({"/car-orders": []}),
            )
        self.assertFalse((tmp / "o.docx").exists())
        self.assertEqual((tmp / "inv.csv").read_text(encoding="utf-8", newline=""), inventory)

    def test_record_cannot_go_with_list_only(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            gcl.parse_args(["--to-print", "--list-only", "--record"])


if __name__ == "__main__":
    unittest.main()
