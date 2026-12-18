import copy
import csv
import io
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
            {"/stations": self.stations, "/commodities": self.commodities, "/car-codes": self.car_codes}.get(path, [])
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

    def apply(self, answers=None, interactive=True, operating=lambda: None, backup_age=lambda: 1.0):
        out = io.StringIO()
        replies = iter(answers) if answers is not None else None
        code = sts_push.apply(
            self.masters,
            self.fake.helpers,
            operating,
            console=sts_push.Console(
                confirm=(lambda _p: True) if replies is None else (lambda _p: next(replies)),
                interactive=interactive,
                backup_age=backup_age,
                out=out,
            ),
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
