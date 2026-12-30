"""sts_push.py: the diff, the confirmed writes and the after-session review, on a fake stack (no network)."""

import contextlib
import csv
import io
import json
import os
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/sts")

import sts_push  # noqa: E402
import sts_snapshot  # noqa: E402

from sts_push_fixtures import (  # noqa: E402
    EDITOR_ROUTES,
    PushCase,
    edit_everything,
)


class TheDiff(PushCase):
    def test_masters_equal_to_the_stack_give_no_changes(self):
        out = io.StringIO()
        plan = self.plan()
        sts_push.print_plan(plan, out)
        self.assertEqual(plan.changes, [])
        self.assertIn("no changes", out.getvalue())
        self.assertEqual(self.fake.writes, [])

    def test_diff_lists_what_apply_would_not_send(self):
        self.write_masters(self.fake, edit_everything)
        self.fake.routes = EDITOR_ROUTES | {("PATCH", "/stations/{id}")}
        plan = sts_push.diff_plan(self.masters, None, self.fake.helpers, lambda: None)
        self.assertIn(
            "the stack has no route PATCH /locations/{location}", self.change(plan, "locations", "SCULLY-YARD").blocked
        )
        self.assertTrue(self.change(plan, "stations", "Scully Yard").sendable)
        with unittest.mock.patch.dict(os.environ, {"STS_ADMIN_TOKEN_FILE": ""}):
            plan = sts_push.diff_plan(self.masters, None, self.fake.helpers, lambda: None)
        self.assertIn("no admin token", self.change(plan, "stations", "Scully Yard").blocked)
        self.assertEqual(self.fake.writes, [])

    def test_an_openapi_that_is_not_json_stops_the_run(self):
        def not_json(method, path):
            raise json.JSONDecodeError("Expecting value", "<html>", 0)

        self.fake.request_raw = not_json
        with self.assertRaisesRegex(sts_push.PushError, "not JSON"):
            sts_push.stack_routes(self.fake)

    def test_each_change_names_its_request_or_why_none_is_sent(self):
        self.write_masters(self.fake, edit_everything)
        plan = self.plan()
        new_loc = self.change(plan, "locations", "SCULLY-1")
        self.assertEqual((new_loc.method, new_loc.path), ("POST", "/locations"))
        self.assertEqual(
            new_loc.body,
            {
                "code": "SCULLY-1",
                "station": "Scully Yard",
                "track": "1",
                "spot": "",
                "rpt_station": "",
                "color": "orange",
                "remarks": "",
            },
        )
        loc_patch = self.change(plan, "locations", "SCULLY-YARD")
        self.assertEqual(
            (loc_patch.method, loc_patch.path, loc_patch.body, loc_patch.role),
            ("PATCH", "/locations/2", {"track": "OUTBOUND"}, "admin"),
        )
        loc_retire = self.change(plan, "locations", "SOUTH-YARD")
        self.assertEqual(
            (loc_retire.method, loc_retire.path, loc_retire.body, loc_retire.role),
            ("POST", "/locations/1/retire", {}, "admin"),
        )
        self.assertEqual(new_loc.role, "editor")
        patch = self.change(plan, "shipments", "COKE-OUT")
        self.assertEqual((patch.method, patch.path), ("PATCH", "/shipments/10"))
        self.assertEqual(patch.body, {"max_amount": 4, "remarks": "weigh"})
        self.assertEqual(patch.fields, [("max_amount", "3", "4"), ("remarks", "", "weigh")])
        create = self.change(plan, "shipments", "COKE-NEW")
        self.assertEqual(create.needs, [("locations", "SCULLY-1")])
        self.assertEqual(create.body["min_interval"], 1)
        self.assertIsNone(create.body["min_load_time"])
        self.assertNotIn("consignment_id", create.body)
        station = self.change(plan, "stations", "Scully Yard")
        self.assertEqual(
            (station.method, station.path, station.body, station.role),
            ("PATCH", "/stations/2", {"instructions": "Hold for P&LE."}, "admin"),
        )
        self.assertIn("no API route (station create)", self.change(plan, "stations", "Nowhere").blocked)
        job = self.change(plan, "jobs", "D749")
        self.assertEqual(
            (job.method, job.path, job.body), ("PATCH", "/jobs/D749", {"description": "Turn to McKeesport and back."})
        )
        self.assertIn("job create", self.change(plan, "jobs", "NEW1").blocked)
        self.assertEqual(
            [(c.kind, c.action) for c in plan.sendable()],
            [
                ("locations", "create"),
                ("locations", "update"),
                ("shipments", "create"),
                ("shipments", "update"),
                ("jobs", "update"),
                ("stations", "update"),
                ("locations", "retire"),
            ],
        )

    def test_a_shipment_naming_codes_sts_lacks_is_not_sent(self):
        def edit(locs, ships, stations, jobs):
            ships.append({**ships[0], "code": "A", "commodity": "PELLETS", "consignment_id": ""})
            ships.append({**ships[0], "code": "A2", "commodity": "PELLETS"})  # consignment_id 5, COKE's
            ships.append({**ships[0], "code": "A3", "commodity": "", "consignment_id": ""})
            ships.append({**ships[0], "code": "B", "car_code": "LO"})
            ships.append({**ships[0], "code": "C", "loading_location": "GONE"})
            ships.append({**ships[0], "code": "D", "max_interval": "2.5"})
            ships.append({**ships[0], "code": "E", "consignment_id": 6})
            ships.append({**ships[0], "code": "F", "min_interval": ""})
            ships.append({**ships[0], "code": "G", "max_amount": "inf"})
            ships.append({**ships[0], "code": "77"})
            locs.append({**locs[0], "code": "123"})
            ships[0]["commodity"] = "COAL"  # with consignment_id 5, COKE's id: the master disagrees with itself

        self.write_masters(self.fake, edit)
        plan = self.plan()
        made = self.change(plan, "commodities", "PELLETS")
        self.assertEqual(
            (made.method, made.path, made.body, made.role), ("POST", "/commodities", {"code": "PELLETS"}, "admin")
        )
        self.assertEqual(self.change(plan, "shipments", "A").needs, [("commodities", "PELLETS")])
        self.assertIn("cannot be its id: blank it", self.change(plan, "shipments", "A2").blocked)
        self.assertIn("commodity is blank", self.change(plan, "shipments", "A3").blocked)
        self.assertIn("car codes have no create route", self.change(plan, "shipments", "B").blocked)
        self.assertIn("'GONE' is not in STS", self.change(plan, "shipments", "C").blocked)
        self.assertIn(
            "whole numbers only; the master has max_interval '2.5'", self.change(plan, "shipments", "D").blocked
        )
        self.assertIn("min_interval ''", self.change(plan, "shipments", "F").blocked)
        self.assertIn("max_amount 'inf'", self.change(plan, "shipments", "G").blocked)
        self.assertIn("only digits", self.change(plan, "shipments", "77").blocked)
        self.assertIn("only digits", self.change(plan, "locations", "123").blocked)
        self.assertIn("fix the master", self.change(plan, "shipments", "E").blocked)
        self.assertIn("fix the master", self.change(plan, "shipments", "COKE-OUT").blocked)
        self.assertEqual([(c.kind, c.key) for c in plan.sendable()], [("commodities", "PELLETS"), ("shipments", "A")])

    def test_a_blank_consignment_id_is_refused(self):
        def edit(locs, ships, stations, jobs):
            ships[0]["consignment_id"] = ""
            ships.append({**ships[0], "code": "COKE-NEW"})

        self.write_masters(self.fake, edit)
        plan = self.plan()
        self.assertIn(
            "consignment_id is blank: fill in STS's id 5 for commodity COKE",
            self.change(plan, "shipments", "COKE-OUT").blocked,
        )

    def test_a_create_or_a_patch_with_a_blank_consignment_id_is_refused(self):
        def edit(locs, ships, stations, jobs):
            ships[0].update(consignment_id="", max_amount=4)  # a PATCH with more than the blank id
            ships.append({**ships[0], "code": "COKE-NEW", "max_amount": 3})

        self.write_masters(self.fake, edit)
        plan = self.plan()
        for key in ("COKE-OUT", "COKE-NEW"):
            change = self.change(plan, "shipments", key)
            self.assertFalse(change.sendable, key)
            self.assertEqual(
                change.blocked, "the master's consignment_id is blank: fill in STS's id 5 for commodity COKE"
            )
            self.assertEqual((change.method, change.body), ("", {}))
        code, out = self.apply()
        self.assertEqual((code, self.fake.writes), (1, []))  # changes listed, none the API can make: no write
        self.assertIn("2 change(s): 0 the API can make, 2 not sent", out)

    def test_a_commodity_change_sends_the_code_not_the_id(self):
        self.write_masters(self.fake, lambda l, s, st, j: s[0].update(commodity="COAL", consignment_id=6))
        change = self.change(self.plan(), "shipments", "COKE-OUT")
        self.assertEqual(change.body, {"commodity": "COAL"})

    def test_diff_reads_a_snapshot_folder_without_a_stack(self):
        snap = self.dir / "snap"
        sts_snapshot.pull(snap, helpers=self.fake.helpers, operating=lambda: None)
        self.write_masters(self.fake, lambda l, s, st, j: j[0].update(description="new"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sts_push.main(
                [
                    "--snapshot",
                    str(snap),
                    "--locations",
                    str(self.dir / "loc.csv"),
                    "--shipments",
                    str(self.dir / "ship.csv"),
                    "--stations",
                    str(self.dir / "station.csv"),
                    "--jobs",
                    str(self.dir / "job.csv"),
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("jobs D749: update", out.getvalue())
        self.assertIn("request: PATCH /jobs/D749", out.getvalue())


class TheLocationRetireConflict(PushCase):
    IN_USE = "Location SCULLY-YARD is still referenced (1 shipments unloading at it); move or retire those first"

    def setUp(self):
        super().setUp()

        def edit(locs, ships, stations, jobs):
            ships[0]["max_amount"] = 4
            del locs[:]  # both locations only in STS: two retires, SCULLY-YARD (id 2) first

        self.write_masters(self.fake, edit)

    def conflict(self):
        with self.assertRaises(sts_push.RetireConflict) as caught:
            self.apply()
        self.assertIsInstance(caught.exception, sts_push.PushError)  # main prints it and exits 2
        return str(caught.exception)

    def test_a_location_still_in_use_stops_the_run_and_says_what_was_applied(self):
        self.fake.refuse["/locations/2/retire"] = (409, self.IN_USE, False)
        message = self.conflict()
        self.assertEqual(
            message,
            f"location SCULLY-YARD retire refused with 409 ({self.IN_USE}); still in use: "
            "GET /locations/2 still has location SCULLY-YARD. Applied (1): shipments "
            "COKE-OUT update. Not applied (2): locations SCULLY-YARD retire; locations "
            "SOUTH-YARD retire",
        )
        self.assertEqual(
            [w[:2] for w in self.fake.writes], [("PATCH", "/shipments/10"), ("POST", "/locations/2/retire")]
        )

    def test_a_location_gone_since_the_plan_reads_back_as_already_retired(self):
        self.fake.refuse["/locations/1/retire"] = (409, "in use", True)
        self.assertIn(
            "already retired: GET /locations/1 finds no location. Applied (2): shipments COKE-OUT "
            "update; locations SCULLY-YARD retire. Not applied (1): locations SOUTH-YARD retire",
            self.conflict(),
        )

    def test_a_failed_read_back_is_other(self):
        self.fake.refuse["/locations/2/retire"] = (409, self.IN_USE, False)
        self.fake.read_error = (500, "boom")
        self.assertIn(
            "other: GET /locations/2 failed: STS API GET /locations/2 -> HTTP 500. Applied (1)", self.conflict()
        )

    def test_a_change_declined_before_the_409_is_listed_as_not_applied(self):
        def edit(locs, ships, stations, jobs):
            ships[0]["max_amount"] = 4
            jobs[0]["description"] = "new"
            del locs[1:]  # one retire: SCULLY-YARD

        self.write_masters(self.fake, edit)
        self.fake.refuse["/locations/2/retire"] = (409, self.IN_USE, False)
        replies = iter([False, True, True])  # no to the shipment PATCH, yes to the job PATCH and the retire
        with self.assertRaises(sts_push.RetireConflict) as caught:
            sts_push.apply(
                self.masters,
                self.fake.helpers,
                lambda: None,
                console=sts_push.Console(confirm=lambda _p: next(replies), interactive=True, out=io.StringIO()),
            )
        self.assertIn(
            "Applied (1): jobs D749 update. Not applied (2): locations SCULLY-YARD retire; shipments COKE-OUT update",
            str(caught.exception),
        )
        self.assertEqual([w[:2] for w in self.fake.writes], [("PATCH", "/jobs/D749"), ("POST", "/locations/2/retire")])

    def test_a_read_back_with_another_code_is_other(self):
        change = sts_push.Change("locations", "SOUTH-YARD", "retire", path="/locations/2/retire")
        self.assertEqual(
            sts_push.location_state(self.fake, change),
            "other: GET /locations/2 answers code 'SCULLY-YARD', not SOUTH-YARD",
        )

    def test_a_409_on_another_write_stops_as_before(self):
        self.fake.refuse["/shipments/10"] = (409, "conflict", False)
        code, out = self.apply()
        self.assertEqual(code, 2)
        self.assertIn("stopped: STS API PATCH /shipments/10 -> HTTP 409; 0 write(s) sent before it", out)


class TheReview(PushCase):
    def test_review_writes_the_snapshot_and_prints_the_diff(self):
        self.write_masters(self.fake, lambda l, s, st, j: s[0].update(max_amount=9))
        out = io.StringIO()
        code = sts_push.review(self.masters, self.dir / "snap", self.fake.helpers, lambda: None, out=out)
        self.assertEqual(code, 0)  # a review with differences is still a review done
        self.assertTrue((self.dir / "snap/meta.json").is_file())
        self.assertIn("max_amount: STS '3', master '9'", out.getvalue())
        self.assertEqual(self.fake.writes, [])


class TheCommittedMasters(unittest.TestCase):
    def test_the_committed_masters_and_snapshot_make_a_plan(self):
        # make sts-review lists where they differ; a difference there is the owner's to decide.
        plan = sts_push.plan_from(sts_snapshot.SNAPSHOT_DIR, sts_snapshot.master_kinds())
        self.assertTrue(all(c.sendable or c.blocked for c in plan.changes))

    def test_amounts_and_intervals_are_in_order(self):
        with sts_snapshot.SHIPMENTS_MASTER.open(encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
        for row in rows:
            self.assertLessEqual(float(row["min_interval"]), float(row["max_interval"]), row["code"])
            self.assertLessEqual(int(row["min_amount"]), int(row["max_amount"]), row["code"])


if __name__ == "__main__":
    unittest.main()
