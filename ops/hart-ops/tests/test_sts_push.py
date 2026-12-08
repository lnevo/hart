"""sts_push.py: the diff, the confirmed writes and the after-session review, on a fake stack (no network)."""

import contextlib
import copy
import csv
import io
import json
import os
import re
import sys
import tempfile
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
from sts_push import NO_SUCH_ROUTE  # noqa: E402

LOC_COLS = ["code", "station_name", "track", "spot", "rpt_station", "color", "remarks"]
SHIP_COLS = [
    "code",
    "description",
    "commodity",
    "car_code",
    "loading_location",
    "unloading_location",
    "min_interval",
    "max_interval",
    "min_amount",
    "max_amount",
    "min_load_time",
    "max_load_time",
    "min_unload_time",
    "max_unload_time",
    "special_instructions",
    "remarks",
    "consignment_id",
]
STATION_COLS = ["name", "station_nbr", "sort_seq", "color1", "color2", "instructions"]
JOB_COLS = ["name", "description"]


class FakeApiError(RuntimeError):
    def __init__(self, text, status=422, message=""):
        super().__init__(text)
        self.status, self.message = status, message


# The editor routes and the admin routes of sts-docker #23, as the stack's openapi.json lists them.
EDITOR_ROUTES = {("POST", "/locations"), ("POST", "/shipments"), ("PATCH", "/shipments/{id}"), ("PATCH", "/jobs/{job}")}
ADMIN_ROUTES = {
    ("PATCH", "/locations/{location}"),
    ("POST", "/locations/{location}/retire"),
    ("POST", "/shipments/{id}/retire"),
    ("POST", "/commodities"),
    ("PATCH", "/commodities/{commodity}"),
    ("PATCH", "/stations/{id}"),
}
EDITOR_TOKEN, ADMIN_TOKEN = "editor-secret-1", "admin-secret-2"


class FakeStack:
    """The sts_api module and the sync readers in one: snapshot-shaped rows, and a log of every write
    with the token sts_api would have sent it with (STS_API_TOKEN at the time of the call)."""

    ApiError = FakeApiError

    def __init__(self, stack="sandbox", url="http://localhost:8981/sts/api/v1"):
        self.stack, self.url, self.writes, self.fail_on = stack, url, [], None
        self.routes = EDITOR_ROUTES | ADMIN_ROUTES  # None: the stack serves no openapi.json
        self.served = None  # the routes the calls answer; None: the same as self.routes
        self.tokens = []
        self.off = {}  # shipment id -> last_ship_date
        self.refuse = {}  # write path -> (status, message, delete the row): STS refuses the write so
        self.read_error = None  # (status, message): GET /locations/{id} fails so
        self.stations = [
            {
                "id": 1,
                "name": "South Yard",
                "station_nbr": 1,
                "sort_seq": 100,
                "color1": 0,
                "color2": 0,
                "instructions": "Weigh coke.",
            },
            {
                "id": 2,
                "name": "Scully Yard",
                "station_nbr": 7,
                "sort_seq": 300,
                "color1": 0,
                "color2": 0,
                "instructions": "",
            },
        ]
        self.locations = [
            {"id": 1, "code": "SOUTH-YARD", "station": 1, "track": "", "spot": "", "rpt_station": "", "remarks": ""},
            {
                "id": 2,
                "code": "SCULLY-YARD",
                "station": 2,
                "track": "INBOUND",
                "spot": "",
                "rpt_station": "",
                "remarks": "P&LE",
                "color": "orange",
            },
        ]
        self.commodities = [
            {"id": 5, "code": "COKE", "description": "Coke"},
            {"id": 6, "code": "COAL", "description": "Coal"},
        ]
        self.car_codes = [{"id": 1, "code": "HT"}, {"id": 2, "code": "XM"}]
        self.shipments = [
            {
                "id": 10,
                "code": "COKE-OUT",
                "description": "Coke to Scully",
                "commodity": "COKE",
                "consignment_id": 5,
                "car_code": "HT",
                "loading_location": "SOUTH-YARD",
                "unloading_location": "SCULLY-YARD",
                "min_interval": 1.0,
                "max_interval": 2.0,
                "min_amount": 1,
                "max_amount": 3,
                "special_instructions": "",
                "remarks": "",
                "min_load_time": 0,
                "max_load_time": 0,
                "min_unload_time": 0,
                "max_unload_time": 0,
            }
        ]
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
        if path.startswith("/shipments/"):
            sid = int(path.rsplit("/", 1)[1])
            return {"id": sid, "last_ship_date": self.off.get(sid, 0)}
        if path.startswith("/locations/"):
            if self.read_error:
                raise FakeApiError(f"STS API GET {path} -> HTTP {self.read_error[0]}", *self.read_error)
            lid = int(path.rsplit("/", 1)[1])
            row = next((r for r in self.locations if r["id"] == lid), None)
            if row is None:
                raise FakeApiError(f"STS API GET {path} -> HTTP 404", 404, "Location not found")
            return copy.deepcopy(row)
        raise AssertionError(path)

    def request_raw(self, method, path):
        assert (method, path) == ("GET", "/openapi.json"), (method, path)
        if self.routes is None:
            raise FakeApiError("STS API GET /openapi.json -> HTTP 404", 404, NO_SUCH_ROUTE)
        paths = {}
        for verb, route in self.routes:
            paths.setdefault(route, {})[verb.lower()] = {"summary": route}
        return {"openapi": "3.1.0", "paths": paths}

    def get_all(self, path):
        return copy.deepcopy(
            {"/stations": self.stations, "/commodities": self.commodities, "/car-codes": self.car_codes, "/cars": []}[
                path
            ]
        )

    def post(self, path, body):
        return self.write("POST", path, body)

    def patch(self, path, body):
        return self.write("PATCH", path, body)

    def write(self, method, path, body):
        self.writes.append((method, path, copy.deepcopy(body)))
        self.tokens.append(os.environ.get("STS_API_TOKEN"))
        if self.fail_on == path:
            raise FakeApiError(f"STS API {method} {path} -> HTTP 422")
        if path in self.refuse:
            status, message, delete = self.refuse[path]
            if delete:  # removed by someone else between the plan and the write
                self.locations = [r for r in self.locations if r["id"] != int(path.split("/")[2])]
            raise FakeApiError(f"STS API {method} {path} -> HTTP {status}", status, message)
        served = self.routes if self.served is None else self.served
        template = re.sub(
            r"^/(locations|shipments|stations|jobs|commodities)/[^/]+",
            lambda m: (
                "/"
                + m.group(1)
                + {"locations": "/{location}", "jobs": "/{job}", "commodities": "/{commodity}"}.get(m.group(1), "/{id}")
            ),
            path,
        )
        if (method, template) not in (served or set()):
            raise FakeApiError(f"STS API {method} {path} -> HTTP 404", 404, NO_SUCH_ROUTE)
        if (method, path) == ("POST", "/commodities"):
            self.commodities.append({"id": max(c["id"] for c in self.commodities) + 1, "description": "", **body})
        elif method == "PATCH" and path.startswith("/locations/"):
            row = next(r for r in self.locations if r["id"] == int(path.rsplit("/", 1)[1]))
            row.update({k: v for k, v in body.items() if k != "station"})
            if "station" in body:
                row["station"] = next(s["id"] for s in self.stations if s["name"] == body["station"])
        elif method == "POST" and path.endswith("/retire") and path.startswith("/locations/"):
            self.locations = [r for r in self.locations if r["id"] != int(path.split("/")[2])]
        elif method == "POST" and path.endswith("/retire"):
            self.off[int(path.split("/")[2])] = 1000001  # STS keeps the row and turns it off
        elif method == "PATCH" and path.startswith("/stations/"):
            next(s for s in self.stations if s["id"] == int(path.rsplit("/", 1)[1])).update(body)
        elif (method, path) == ("POST", "/locations"):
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
        (self.dir / "admin.token").write_text(ADMIN_TOKEN + "\n", encoding="utf-8")
        env = unittest.mock.patch.dict(
            os.environ,
            {
                "STS_EXPECT_STACK": "sandbox",
                "STS_API_TOKEN": EDITOR_TOKEN,
                "STS_ADMIN_TOKEN_FILE": str(self.dir / "admin.token"),
            },
        )
        env.start()
        self.addCleanup(env.stop)

    def write_masters(self, stack, edit=None):
        """Masters equal to the stack's rows, after edit(locations, shipments, stations, jobs)."""
        names = {s["id"]: s["name"] for s in stack.stations}
        locs = [{**r, "station_name": names[r["station"]]} for r in copy.deepcopy(stack.locations)]
        rows = [locs, copy.deepcopy(stack.shipments), copy.deepcopy(stack.stations), copy.deepcopy(stack.jobs)]
        if edit:
            edit(*rows)
        for name, cols, data in zip(
            ("loc", "ship", "station", "job"), (LOC_COLS, SHIP_COLS, STATION_COLS, JOB_COLS), rows
        ):
            write_csv(self.dir / f"{name}.csv", cols, data)

    @property
    def masters(self):
        return sts_snapshot.master_kinds(
            self.dir / "loc.csv", self.dir / "ship.csv", self.dir / "station.csv", self.dir / "job.csv"
        )

    def plan(self):
        return sts_push.stack_plan(self.masters, self.fake.helpers, lambda: None)

    def apply(self, answers=None, interactive=True, operating=lambda: None):
        out = io.StringIO()
        replies = iter(answers) if answers is not None else None
        code = sts_push.apply(
            self.masters,
            self.fake.helpers,
            operating,
            confirm=(lambda _p: True) if replies is None else (lambda _p: next(replies)),
            interactive=interactive,
            out=out,
        )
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


class TheApply(PushCase):
    def test_apply_sends_in_order_each_with_its_roles_token_and_reads_back(self):
        self.write_masters(self.fake, edit_everything)
        prompts = []
        out = io.StringIO()
        code = sts_push.apply(
            self.masters,
            self.fake.helpers,
            lambda: None,
            confirm=lambda p: prompts.append(p) or True,
            interactive=True,
            out=out,
        )
        out = out.getvalue()
        self.assertEqual(
            [(m, p) for m, p, _ in self.fake.writes],
            [
                ("POST", "/locations"),
                ("PATCH", "/locations/2"),
                ("POST", "/shipments"),
                ("PATCH", "/shipments/10"),
                ("PATCH", "/jobs/D749"),
                ("PATCH", "/stations/2"),
                ("POST", "/locations/1/retire"),
            ],
        )
        self.assertEqual(
            self.fake.tokens,
            [EDITOR_TOKEN, ADMIN_TOKEN, EDITOR_TOKEN, EDITOR_TOKEN, EDITOR_TOKEN, ADMIN_TOKEN, ADMIN_TOKEN],
        )
        self.assertEqual(
            [p.split(":", 1)[0] for p in prompts],
            [
                "[sandbox] send with the editor token",
                "[sandbox] send with the admin token",
                "[sandbox] send with the editor token",
                "[sandbox] send with the editor token",
                "[sandbox] send with the editor token",
                "[sandbox] send with the admin token",
                "[sandbox] send with the admin token",
            ],
        )
        self.assertEqual(os.environ["STS_API_TOKEN"], EDITOR_TOKEN)  # put back after each admin write
        for text in [out, *prompts]:
            self.assertNotIn(ADMIN_TOKEN, text)
            self.assertNotIn(EDITOR_TOKEN, text)
        self.assertIn('request: PATCH /locations/2 {"track": "OUTBOUND"} (admin token)', out)
        self.assertEqual(code, 0, out)
        after = self.plan()
        self.assertEqual(after.sendable(), [])
        self.assertTrue(all(c.blocked for c in after.changes))
        self.assertIn("7 write(s) sent, 0 skipped", out)

    def test_with_no_admin_token_the_admin_writes_are_listed_as_not_sent(self):
        def edit(locs, ships, stations, jobs):
            edit_everything(locs, ships, stations, jobs)
            ships.append({**ships[1], "code": "PELLET-IN", "commodity": "PELLETS", "consignment_id": ""})

        for env in ({"STS_ADMIN_TOKEN_FILE": ""}, {"STS_ADMIN_TOKEN_FILE": str(self.dir / "none.token")}):
            self.fake = FakeStack()
            self.write_masters(self.fake, edit)
            with unittest.mock.patch.dict(os.environ, env):
                code, out = self.apply()
            self.assertEqual(
                [(m, p) for m, p, _ in self.fake.writes],
                [("POST", "/locations"), ("POST", "/shipments"), ("PATCH", "/shipments/10"), ("PATCH", "/jobs/D749")],
            )
            self.assertEqual(code, 0, out)  # every write it could send was sent; the rest are listed
            self.assertEqual(self.fake.tokens, [EDITOR_TOKEN] * 4)
        self.assertIn("not sent: no admin token: cannot read STS_ADMIN_TOKEN_FILE", out)
        self.assertIn("locations SCULLY-YARD: update", out)
        self.assertIn("not sent: commodity PELLETS is not in STS and its create is not sent", out)
        (self.dir / "empty.token").write_text("\n", encoding="utf-8")
        with unittest.mock.patch.dict(os.environ, {"STS_ADMIN_TOKEN_FILE": str(self.dir / "empty.token")}):
            self.assertIn("is empty", sts_push.admin_token()[1])
        with unittest.mock.patch.dict(os.environ, {"STS_ADMIN_TOKEN_FILE": ""}):
            self.assertEqual(sts_push.admin_token(), ("", "STS_ADMIN_TOKEN_FILE is not set"))

    def test_a_new_commodity_is_made_before_the_shipment_that_names_it(self):
        self.write_masters(
            self.fake,
            lambda l, s, st, j: s.append({**s[0], "code": "PELLET-IN", "commodity": "PELLETS", "consignment_id": ""}),
        )
        code, out = self.apply()
        self.assertEqual(
            [(m, p, t) for (m, p, _), t in zip(self.fake.writes, self.fake.tokens)],
            [("POST", "/commodities", ADMIN_TOKEN), ("POST", "/shipments", EDITOR_TOKEN)],
        )
        self.assertEqual(code, 0, out)  # the blank consignment_id left is a fill-in, not a write
        self.assertIn("consignment_id: STS '7', master ''", out)
        self.assertIn("not sent: the master's consignment_id is blank: fill in STS's id 7 for commodity PELLETS", out)
        self.fake.writes.clear()
        self.write_masters(
            self.fake,
            lambda l, s, st, j: s.append({**s[0], "code": "SAND-IN", "commodity": "SAND", "consignment_id": ""}),
        )
        code, out = self.apply(answers=[False])  # no to the commodity: the shipment is not asked
        self.assertEqual((code, self.fake.writes), (1, []))
        self.assertIn("skipped shipments SAND-IN: commodity SAND was not created", out)

    def test_a_blocked_shipment_makes_no_commodity(self):
        def edit(locs, ships, stations, jobs):
            ships.append(
                {
                    **ships[0],
                    "code": "PELLET-IN",
                    "commodity": "PELLETS",
                    "consignment_id": "",
                    "unloading_location": "NOWHERE",
                }
            )
            ships.append({**ships[0], "code": "SAND-IN", "commodity": "SAND", "consignment_id": "", "max_amount": "x"})

        self.write_masters(self.fake, edit)
        plan = self.plan()
        for code in ("PELLETS", "SAND"):
            self.assertEqual(self.change(plan, "commodities", code).blocked, "no shipment this push sends names it")
        self.fake.routes = (EDITOR_ROUTES | ADMIN_ROUTES) - {("POST", "/shipments")}  # a route the stack lacks
        self.write_masters(
            self.fake,
            lambda l, s, st, j: s.append({**s[0], "code": "PELLET-IN", "commodity": "PELLETS", "consignment_id": ""}),
        )
        code, out = self.apply()
        self.assertEqual(self.fake.writes, [])
        self.assertIn("not sent: no shipment this push sends names it", out)

    def test_a_route_the_stack_lacks_is_listed_as_not_sent(self):
        self.write_masters(self.fake, edit_everything)
        self.fake.routes = EDITOR_ROUTES | {("PATCH", "/stations/{id}")}
        code, out = self.apply()
        self.assertEqual(code, 0, out)
        self.assertNotIn(("PATCH", "/locations/2"), [(m, p) for m, p, _ in self.fake.writes])
        self.assertIn(("PATCH", "/stations/2"), [(m, p) for m, p, _ in self.fake.writes])
        self.assertIn("not sent: the stack has no route PATCH /locations/{location}", out)
        self.assertIn("not sent: the stack has no route POST /locations/{location}/retire", out)

    def test_a_stack_with_no_openapi_sends_editor_writes_only(self):
        self.write_masters(self.fake, edit_everything)
        self.fake.routes, self.fake.served = None, EDITOR_ROUTES
        code, out = self.apply()
        self.assertEqual(len(self.fake.writes), 4)
        self.assertTrue(all(t == EDITOR_TOKEN for t in self.fake.tokens))
        self.assertIn("serves no openapi.json", out)
        self.assertEqual(code, 0, out)

    def test_a_404_route_on_the_call_is_not_sent_and_the_run_goes_on(self):
        self.write_masters(self.fake, edit_everything)
        self.fake.served = EDITOR_ROUTES | {("POST", "/locations/{location}/retire")}  # openapi lists more
        code, out = self.apply()
        self.assertEqual(code, 1, out)
        self.assertIn("not sent locations SCULLY-YARD: the stack has no route PATCH /locations/{location}", out)
        self.assertIn("not sent stations Scully Yard: the stack has no route PATCH /stations/{id}", out)
        self.assertEqual(self.fake.writes[-1][:2], ("POST", "/locations/1/retire"))
        self.assertIn("5 write(s) sent, 2 skipped", out)
        self.assertEqual(os.environ["STS_API_TOKEN"], EDITOR_TOKEN)

    def test_a_shipment_retire_is_sent_once(self):
        self.write_masters(self.fake, lambda l, s, st, j: s.clear())
        change = self.change(self.plan(), "shipments", "COKE-OUT")
        self.assertEqual((change.method, change.path, change.role), ("POST", "/shipments/10/retire", "admin"))
        code, out = self.apply()
        self.assertEqual(
            (code, self.fake.writes, self.fake.tokens), (0, [("POST", "/shipments/10/retire", {})], [ADMIN_TOKEN])
        )
        self.assertEqual(self.plan().changes, [])  # STS has it off now; the snapshot row stays

    def test_a_location_station_move_and_a_station_field_with_no_route(self):
        def edit(locs, ships, stations, jobs):
            locs[0]["station_name"] = "Scully Yard"
            locs[1]["station_name"] = "Nowhere"
            stations[0]["sort_seq"] = 5

        self.fake.locations[0]["station_name"] = "South Yard"  # the real readers add it; compared then
        self.fake.locations[1]["station_name"] = "Scully Yard"
        self.write_masters(self.fake, edit)
        plan = self.plan()
        self.assertEqual(self.change(plan, "locations", "SOUTH-YARD").body, {"station": "Scully Yard"})
        self.assertIn("'Nowhere' is not in STS", self.change(plan, "locations", "SCULLY-YARD").blocked)
        self.assertIn(
            "station sort_seq; the station PATCH takes instructions only",
            self.change(plan, "stations", "South Yard").blocked,
        )

    def test_each_write_is_asked_for_and_a_no_sends_nothing(self):
        self.write_masters(self.fake, edit_everything)
        # location create no, location PATCH no; the shipment create is not asked; shipment PATCH yes; the rest no
        code, out = self.apply(answers=[False, False, True, False, False, False])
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
        self.assertEqual(len(self.fake.writes), 3)
        self.assertIn("stopped: STS API POST /shipments", out)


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
                confirm=lambda _p: next(replies),
                interactive=True,
                out=io.StringIO(),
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
        # Whether they agree is test_sts_masters.py's check; a difference there is the owner's to decide.
        plan = sts_push.plan_from(sts_snapshot.SNAPSHOT_DIR, sts_snapshot.master_kinds())
        self.assertTrue(all(c.sendable or c.blocked for c in plan.changes))


if __name__ == "__main__":
    unittest.main()
