import io
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/sts")

import sts_plan  # noqa: E402


class Values(unittest.TestCase):
    def test_whole_takes_a_whole_number_in_any_spelling(self):
        self.assertEqual(sts_plan.whole("max_amount", "3"), 3)
        self.assertEqual(sts_plan.whole("max_amount", "3.0"), 3)

    def test_whole_names_the_column_it_refuses(self):
        for text in ("3.5", "x", ""):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "max_amount"):
                sts_plan.whole("max_amount", text)

    def test_a_code_of_digits_is_refused(self):
        self.assertIn("only digits", sts_plan.digits_only("123"))
        self.assertEqual(sts_plan.digits_only("A123"), "")

    def test_shipment_body_types_each_column(self):
        row = {"description": "d", "max_amount": "4", "max_load_time": "", "min_load_time": "2", "other": "x"}
        got = sts_plan.shipment_body(row, ["description", "max_amount", "max_load_time", "min_load_time", "other"])
        self.assertEqual(got, {"description": "d", "max_amount": 4, "max_load_time": None, "min_load_time": 2})


class Retires(unittest.TestCase):
    REF = {"location_ids": {"L": 4}, "shipment_ids": {"S": 9}}

    def test_a_location_and_a_shipment_have_a_retire_route(self):
        loc = sts_plan.retire("locations", "L", self.REF)
        self.assertEqual((loc.method, loc.path, loc.role), ("POST", "/locations/4/retire", sts_plan.ADMIN))
        ship = sts_plan.retire("shipments", "S", self.REF)
        self.assertEqual(ship.path, "/shipments/9/retire")

    def test_a_station_or_job_has_none(self):
        for kind, word in (("stations", "station"), ("jobs", "job")):
            change = sts_plan.retire(kind, "X", self.REF)
            self.assertFalse(change.sendable)
            self.assertIn(f"{word} removal", change.blocked)


class Commodities(unittest.TestCase):
    def test_a_commodity_no_sendable_change_names_is_not_sent(self):
        wanted = sts_plan.Change("shipments", "S", "create", method="POST", needs=[("commodities", "COAL")])
        coal = sts_plan.Change("commodities", "COAL", "create", method="POST")
        spare = sts_plan.Change("commodities", "SAND", "create", method="POST")
        sts_plan.drop_unneeded_commodities([wanted, coal, spare])
        self.assertEqual((coal.blocked, bool(spare.blocked)), ("", True))


class Printing(unittest.TestCase):
    def test_an_empty_plan_says_the_stack_agrees(self):
        out = io.StringIO()
        sts_plan.print_plan(sts_plan.Plan("head", [], []), out)
        self.assertEqual(
            out.getvalue().splitlines(),
            [
                "STS head",
                "no changes: the stack agrees with the masters",
                "0 change(s): 0 the API can make, 0 not sent",
            ],
        )

    def test_a_sent_and_a_blocked_change_print_their_request_and_reason(self):
        sent = sts_plan.Change("jobs", "D749", "update").send(
            "PATCH", "/jobs/{job}", "/jobs/D749", {"description": "t"}
        )
        held = sts_plan.Change("jobs", "NEW", "create", blocked="no API route")
        out = io.StringIO()
        sts_plan.print_plan(sts_plan.Plan("head", [sent, held], []), out)
        text = out.getvalue()
        self.assertIn('  request: PATCH /jobs/D749 {"description": "t"} (editor token)', text)
        self.assertIn("  not sent: no API route", text)
        self.assertIn("2 change(s): 1 the API can make, 1 not sent", text)


if __name__ == "__main__":
    unittest.main()
