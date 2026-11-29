"""sts_push.py: the diff, the confirmed writes and the after-session review, on a fake stack (no network)."""

import contextlib
import copy
import csv
import io
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sts"))

import sts_push  # noqa: E402
import sts_snapshot  # noqa: E402

LOC_COLS = ["code", "station_name", "track", "spot", "rpt_station", "color", "remarks"]
SHIP_COLS = ["code", "description", "commodity", "car_code", "loading_location", "unloading_location",
             "min_interval", "max_interval", "min_amount", "max_amount", "min_load_time", "max_load_time",
             "min_unload_time", "max_unload_time", "special_instructions", "remarks", "consignment_id"]
STATION_COLS = ["name", "station_nbr", "sort_seq", "color1", "color2", "instructions"]
JOB_COLS = ["name", "description"]


class FakeApiError(RuntimeError):
    pass


class FakeStack:
    """The sts_api module and the sync readers in one: snapshot-shaped rows, and a log of every write."""

    ApiError = FakeApiError

    def __init__(self, stack="sandbox", url="http://localhost:8981/sts/api/v1"):
        self.stack, self.url, self.writes, self.fail_on = stack, url, [], None
        self.stations = [{"id": 1, "name": "South Yard", "station_nbr": 1, "sort_seq": 100, "color1": 0,
                          "color2": 0, "instructions": "Weigh coke."},
                         {"id": 2, "name": "Scully Yard", "station_nbr": 7, "sort_seq": 300, "color1": 0,
                          "color2": 0, "instructions": ""}]
        self.locations = [
            {"id": 1, "code": "SOUTH-YARD", "station": 1, "track": "", "spot": "", "rpt_station": "", "remarks": ""},
            {"id": 2, "code": "SCULLY-YARD", "station": 2, "track": "INBOUND", "spot": "", "rpt_station": "",
             "remarks": "P&LE", "color": "orange"},
        ]
        self.commodities = [{"id": 5, "code": "COKE", "description": "Coke"},
                            {"id": 6, "code": "COAL", "description": "Coal"}]
        self.car_codes = [{"id": 1, "code": "HT"}, {"id": 2, "code": "XM"}]
        self.shipments = [{"id": 10, "code": "COKE-OUT", "description": "Coke to Scully", "commodity": "COKE",
                           "consignment_id": 5, "car_code": "HT", "loading_location": "SOUTH-YARD",
                           "unloading_location": "SCULLY-YARD", "min_interval": 1.0, "max_interval": 2.0,
                           "min_amount": 1, "max_amount": 3, "special_instructions": "", "remarks": "",
                           "min_load_time": 0, "max_load_time": 0, "min_unload_time": 0, "max_unload_time": 0}]
        self.jobs = [{"id": 1, "name": "D749", "description": "Turn to McKeesport.", "steps": []}]

    # sts_api
    def base_url(self):
        return self.url

    def expected_stack(self):
        return os.environ.get("STS_EXPECT_STACK") or "uat"

    def get(self, path):
        if path == "/health":
            return {"stack": self.stack}
        if path == "/settings":
            return []
        raise AssertionError(path)

    def get_all(self, path):
        return copy.deepcopy({"/stations": self.stations, "/commodities": self.commodities,
                              "/car-codes": self.car_codes}[path])

    def post(self, path, body):
        return self.write("POST", path, body)

    def patch(self, path, body):
        return self.write("PATCH", path, body)

    def write(self, method, path, body):
        self.writes.append((method, path, copy.deepcopy(body)))
        if self.fail_on == path:
            raise FakeApiError(f"STS API {method} {path} -> HTTP 422")
        if (method, path) == ("POST", "/locations"):
            station = next(s["id"] for s in self.stations if s["name"] == body["station"])
            row = {k: v for k, v in body.items() if k != "station"}
            self.locations.append({"id": len(self.locations) + 1, "station": station, **row})
        elif (method, path) == ("POST", "/shipments"):
            cid = next(c["id"] for c in self.commodities if c["code"] == body["commodity"])
            self.shipments.append({"id": 100 + len(self.shipments), "consignment_id": cid, **body})
        elif method == "PATCH" and path.startswith("/shipments/"):
            row = next(s for s in self.shipments if s["id"] == int(path.rsplit("/", 1)[1]))
            row.update(body)
            if "commodity" in body:
                row["consignment_id"] = next(c["id"] for c in self.commodities if c["code"] == body["commodity"])
        elif method == "PATCH" and path.startswith("/jobs/"):
            next(j for j in self.jobs if j["name"] == path.rsplit("/", 1)[1]).update(body)
        else:
            raise AssertionError(f"route not on the fake: {method} {path}")
        return {}

    # sync_hart_seed_config readers
    def fetch_job_details(self):
        return copy.deepcopy(self.jobs)

    def fetch_jobs(self, details):
        return details

    def fetch_pickup_criteria(self, details):
        return []

    def fetch_locations(self):
        return copy.deepcopy(self.locations)

    def fetch_lookup_maps(self):
        return {}, {}, {}

    def fetch_shipments(self, *maps):
        return copy.deepcopy(self.shipments)

    def helpers(self):
        return self, self


def write_csv(path, cols, rows):
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: "" if row.get(c) is None else row.get(c) for c in cols})


class PushCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.fake = FakeStack()
        self.write_masters(self.fake)
        env = unittest.mock.patch.dict(os.environ, {"STS_EXPECT_STACK": "sandbox"})
        env.start()
        self.addCleanup(env.stop)

    def write_masters(self, stack, edit=None):
        """Masters equal to the stack's rows, after edit(locations, shipments, stations, jobs)."""
        names = {s["id"]: s["name"] for s in stack.stations}
        locs = [{**r, "station_name": names[r["station"]]} for r in copy.deepcopy(stack.locations)]
        rows = [locs, copy.deepcopy(stack.shipments), copy.deepcopy(stack.stations), copy.deepcopy(stack.jobs)]
        if edit:
            edit(*rows)
        for name, cols, data in zip(("loc", "ship", "station", "job"), (LOC_COLS, SHIP_COLS, STATION_COLS, JOB_COLS),
                                    rows):
            write_csv(self.dir / f"{name}.csv", cols, data)

    @property
    def masters(self):
        return sts_snapshot.master_kinds(self.dir / "loc.csv", self.dir / "ship.csv", self.dir / "station.csv",
                                         self.dir / "job.csv")

    def plan(self):
        return sts_push.stack_plan(self.masters, self.fake.helpers, lambda: None)

    def apply(self, answers=None, interactive=True, operating=lambda: None):
        out = io.StringIO()
        replies = iter(answers) if answers is not None else None
        code = sts_push.apply(self.masters, self.fake.helpers, operating,
                              confirm=(lambda _p: True) if replies is None else (lambda _p: next(replies)),
                              interactive=interactive, out=out)
        return code, out.getvalue()

    def change(self, plan, kind, key):
        return next(c for c in plan.changes if (c.kind, c.key) == (kind, key))


def edit_everything(locs, ships, stations, jobs):
    locs.append({"code": "SCULLY-1", "station_name": "Scully Yard", "track": "1", "color": "orange"})
    locs[1]["track"] = "OUTBOUND"
    del locs[0]  # SOUTH-YARD only in STS
    ships[0]["max_amount"] = 4
    ships[0]["remarks"] = "weigh"
    ships.append({**ships[0], "code": "COKE-NEW", "unloading_location": "SCULLY-1", "min_load_time": None})
    stations[1]["instructions"] = "Hold for P&LE."
    stations.append({"name": "Nowhere", "station_nbr": 9, "sort_seq": 1, "color1": 0, "color2": 0})
    jobs[0]["description"] = "Turn to McKeesport and back."
    jobs.append({"name": "NEW1", "description": "x"})


class TheDiff(PushCase):
    def test_masters_equal_to_the_stack_give_no_changes(self):
        out = io.StringIO()
        plan = self.plan()
        sts_push.print_plan(plan, out)
        self.assertEqual(plan.changes, [])
        self.assertIn("no changes", out.getvalue())
        self.assertEqual(self.fake.writes, [])

    def test_each_change_names_its_request_or_why_none_is_sent(self):
        self.write_masters(self.fake, edit_everything)
        plan = self.plan()
        new_loc = self.change(plan, "locations", "SCULLY-1")
        self.assertEqual((new_loc.method, new_loc.path), ("POST", "/locations"))
        self.assertEqual(new_loc.body, {"code": "SCULLY-1", "station": "Scully Yard", "track": "1", "spot": "",
                                        "rpt_station": "", "color": "orange", "remarks": ""})
        self.assertIn("#23 (location PATCH)", self.change(plan, "locations", "SCULLY-YARD").blocked)
        self.assertIn("#23 (location retire)", self.change(plan, "locations", "SOUTH-YARD").blocked)
        patch = self.change(plan, "shipments", "COKE-OUT")
        self.assertEqual((patch.method, patch.path), ("PATCH", "/shipments/10"))
        self.assertEqual(patch.body, {"max_amount": 4, "remarks": "weigh"})
        self.assertEqual(patch.fields, [("max_amount", "3", "4"), ("remarks", "", "weigh")])
        create = self.change(plan, "shipments", "COKE-NEW")
        self.assertEqual(create.needs, ["SCULLY-1"])
        self.assertEqual(create.body["min_interval"], 1)
        self.assertIsNone(create.body["min_load_time"])
        self.assertNotIn("consignment_id", create.body)
        self.assertIn("#23 (station PATCH)", self.change(plan, "stations", "Scully Yard").blocked)
        self.assertIn("no API route (station create)", self.change(plan, "stations", "Nowhere").blocked)
        job = self.change(plan, "jobs", "D749")
        self.assertEqual((job.method, job.path, job.body),
                         ("PATCH", "/jobs/D749", {"description": "Turn to McKeesport and back."}))
        self.assertIn("job create", self.change(plan, "jobs", "NEW1").blocked)
        self.assertEqual([(c.kind, c.action) for c in plan.sendable()],
                         [("locations", "create"), ("shipments", "create"), ("shipments", "update"), ("jobs", "update")])

    def test_a_shipment_naming_codes_sts_lacks_is_not_sent(self):
        def edit(locs, ships, stations, jobs):
            ships.append({**ships[0], "code": "A", "commodity": "PELLETS"})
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
        self.assertIn("#23 (commodity POST)", self.change(plan, "shipments", "A").blocked)
        self.assertIn("car codes have no create route", self.change(plan, "shipments", "B").blocked)
        self.assertIn("'GONE' is not in STS", self.change(plan, "shipments", "C").blocked)
        self.assertIn("whole numbers only; the master has max_interval '2.5'", self.change(plan, "shipments", "D").blocked)
        self.assertIn("min_interval ''", self.change(plan, "shipments", "F").blocked)
        self.assertIn("max_amount 'inf'", self.change(plan, "shipments", "G").blocked)
        self.assertIn("only digits", self.change(plan, "shipments", "77").blocked)
        self.assertIn("only digits", self.change(plan, "locations", "123").blocked)
        self.assertIn("fix the master", self.change(plan, "shipments", "E").blocked)
        self.assertIn("fix the master", self.change(plan, "shipments", "COKE-OUT").blocked)
        self.assertEqual(plan.sendable(), [])

    def test_a_blank_consignment_id_is_refused(self):
        def edit(locs, ships, stations, jobs):
            ships[0]["consignment_id"] = ""
            ships.append({**ships[0], "code": "COKE-NEW"})
        self.write_masters(self.fake, edit)
        plan = self.plan()
        for code in ("COKE-OUT", "COKE-NEW"):
            self.assertIn("consignment_id is blank; STS's id for commodity COKE is 5",
                          self.change(plan, "shipments", code).blocked)
        self.assertEqual(plan.sendable(), [])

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
            code = sts_push.main(["--snapshot", str(snap), "--locations", str(self.dir / "loc.csv"),
                                  "--shipments", str(self.dir / "ship.csv"), "--stations",
                                  str(self.dir / "station.csv"), "--jobs", str(self.dir / "job.csv")])
        self.assertEqual(code, 1)
        self.assertIn("jobs D749: update", out.getvalue())
        self.assertIn("request: PATCH /jobs/D749", out.getvalue())


class TheApply(PushCase):
    def test_apply_sends_only_editor_routes_in_order_and_reads_back(self):
        self.write_masters(self.fake, edit_everything)
        code, out = self.apply()
        self.assertEqual([(m, p) for m, p, _ in self.fake.writes],
                         [("POST", "/locations"), ("POST", "/shipments"), ("PATCH", "/shipments/10"),
                          ("PATCH", "/jobs/D749")])
        self.assertEqual(code, 0, out)
        after = self.plan()
        self.assertEqual(after.sendable(), [])
        self.assertTrue(all(c.blocked for c in after.changes))
        self.assertIn("4 write(s) sent, 0 skipped", out)

    def test_each_write_is_asked_for_and_a_no_sends_nothing(self):
        self.write_masters(self.fake, edit_everything)
        code, out = self.apply(answers=[False, True, False])  # location no; the shipment create is not asked; PATCH yes; job no
        self.assertEqual(self.fake.writes[0][:2], ("PATCH", "/shipments/10"))
        self.assertEqual(len(self.fake.writes), 1)
        self.assertIn("skipped shipments COKE-NEW: location SCULLY-1 was not created", out)
        self.assertEqual(code, 1)

    def test_live_needs_the_expect_flag_a_terminal_and_a_backup(self):
        self.fake.stack = "live"
        self.fake.url = "http://RPi-JMRI.local:8980/sts/api/v1"
        self.write_masters(self.fake, lambda l, s, st, j: j[0].update(description="new"))
        with unittest.mock.patch.dict(os.environ, {"STS_EXPECT_STACK": ""}):
            with self.assertRaisesRegex(sts_push.PushError, "STS_EXPECT_STACK=live"):
                self.apply()
        with unittest.mock.patch.dict(os.environ, {"STS_EXPECT_STACK": "live"}):
            with self.assertRaisesRegex(sts_push.PushError, "terminal"):
                self.apply(interactive=False)
            code, out = self.apply(answers=[False])
            self.assertEqual((code, self.fake.writes), (1, []))
            self.assertIn("no Pi backup confirmed", out)
            code, out = self.apply(answers=[True, True])
            self.assertEqual(code, 0, out)
        self.assertEqual(self.fake.writes, [("PATCH", "/jobs/D749", {"description": "new"})])

    def test_a_stack_other_than_the_expected_one_is_refused(self):
        self.fake.stack = "uat"
        with self.assertRaisesRegex(sts_push.PushError, "expects 'sandbox'"):
            self.apply()
        self.assertEqual(self.fake.writes, [])

    def test_the_operating_flag_stops_a_push_to_a_host(self):
        self.fake.url = "http://RPi-JMRI.local:8980/sts/api/v1"
        with self.assertRaisesRegex(sts_push.PushError, "operating flag"):
            self.apply(operating=lambda: "session 6")

    def test_an_unreachable_stack_or_a_bad_expect_value_is_a_push_error(self):
        def down(path):
            raise FakeApiError("STS API GET /health -> HTTP 0 unreachable")
        with unittest.mock.patch.object(self.fake, "get", down):
            with self.assertRaisesRegex(sts_push.PushError, "cannot check the stack.*unreachable"):
                self.apply()
        def bad():
            raise SystemExit("STS_EXPECT_STACK='prod' is not one of live, uat, sandbox.")
        with unittest.mock.patch.object(self.fake, "expected_stack", bad):
            with self.assertRaisesRegex(sts_push.PushError, "not one of"):
                self.apply()
        self.assertEqual(self.fake.writes, [])

    def test_the_clients_per_write_guard_stops_the_run_with_the_count(self):
        self.write_masters(self.fake, edit_everything)
        real = self.fake.write
        def guarded(method, path, body):
            if self.fake.writes:  # the stack changed after the first write
                raise SystemExit("REFUSING: stack 'uat' but this run expects 'sandbox'")
            return real(method, path, body)
        with unittest.mock.patch.object(self.fake, "write", guarded):
            code, out = self.apply()
        self.assertEqual(code, 2)
        self.assertEqual(len(self.fake.writes), 1)
        self.assertIn("stopped: REFUSING", out)
        self.assertIn("1 write(s) sent before it", out)

    def test_a_refused_write_stops_the_run(self):
        self.write_masters(self.fake, edit_everything)
        self.fake.fail_on = "/shipments"
        code, out = self.apply()
        self.assertEqual(code, 2)
        self.assertEqual(len(self.fake.writes), 2)
        self.assertIn("stopped: STS API POST /shipments", out)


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
        # Whether they agree is test_sts_masters.py's check; a difference there is the owner's to decide.
        plan = sts_push.plan_from(sts_snapshot.SNAPSHOT_DIR, sts_snapshot.master_kinds())
        self.assertTrue(all(c.sendable or c.blocked for c in plan.changes))


if __name__ == "__main__":
    unittest.main()
