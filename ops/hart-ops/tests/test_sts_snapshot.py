"""sts_snapshot.py: the read-only pull and the comparison, on fakes (no network, no sts-helpers)."""

import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
import unittest.mock
import urllib.request
from datetime import datetime, UTC
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/sts")

import sts_snapshot  # noqa: E402


class FakeApiError(RuntimeError):
    pass


class FakeApi:
    ApiError = FakeApiError

    def __init__(self, stack="live", url="http://RPi-JMRI.local:8980/sts/api/v1", station_instructions=True):
        self.stack, self.url, self.calls = stack, url, []
        self.stations = [{"id": 2, "name": "Scully Yard", "owner": "A Person"}, {"id": 1, "name": "Neville"}]
        if station_instructions:
            for s in self.stations:
                s["instructions"] = "text"

    def base_url(self):
        return self.url

    def get(self, path):
        self.calls.append(path)
        if path == "/health":
            return {"stack": self.stack}
        if path == "/settings":
            return [
                {"name": "session_nbr", "description": "Session Number", "value": "5"},
                {"name": "api_token", "description": "x", "value": "abc"},
                {"name": "smtp_password", "description": "x", "value": "abc"},
            ]
        if path.startswith("/stations/"):
            sid = int(path.rsplit("/", 1)[1])
            return {"id": sid, "name": "x", "instructions": f"detail {sid}"}
        raise AssertionError(path)

    def get_all(self, path):
        self.calls.append(path)
        return {
            "/stations": [dict(s) for s in self.stations],
            "/commodities": [{"id": 3, "code": "COKE"}, {"id": 1, "code": "COAL"}],
            "/car-codes": [{"id": 1, "code": "HT"}],
            "/cars": [],
        }[path]


class FakeSync:
    def fetch_job_details(self):
        return [{"id": 1, "name": "D749"}]

    def fetch_jobs(self, details):
        return [{"id": d["id"], "name": d["name"], "steps": []} for d in details]

    def fetch_pickup_criteria(self, details):
        return [{"job": "D749", "step_nbr": 1}]

    def fetch_locations(self):
        return [{"id": 7, "code": "SCULLY-1", "station": 2, "track": "1", "spot": "", "color": "orange"}]

    def fetch_lookup_maps(self):
        return {1: "COAL"}, {1: "HT"}, {7: "SCULLY-1"}

    def fetch_shipments(self, commodities, car_codes, locations):
        return [
            {
                "id": 4,
                "code": "IX-1",
                "commodity": commodities[1],
                "car_code": car_codes[1],
                "loading_location": locations[7],
                "min_interval": 1.0,
                "max_amount": 2,
            }
        ]


def write_csv(path, header, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        w = csv.writer(handle)
        w.writerow(header)
        w.writerows(rows)


class PullTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.out = self.tmp / "snap"
        self.api = FakeApi()
        self.now = lambda: datetime(2026, 11, 29, 3, 0, tzinfo=UTC)

    def pull(self, operating=lambda: None, out=None):
        return sts_snapshot.pull(
            out or self.out, helpers=lambda: (self.api, FakeSync()), operating=operating, now=self.now
        )

    def load(self, name):
        return json.loads((self.out / f"{name}.json").read_text(encoding="utf-8"))

    def test_writes_every_kind_and_meta(self):
        counts = self.pull()
        for kind in sts_snapshot.KINDS:
            self.assertTrue((self.out / f"{kind}.json").is_file(), kind)
        self.assertEqual(counts["locations"], 1)
        self.assertEqual(counts["stations"], 2)
        meta = self.load("meta")
        self.assertEqual(meta["stack"], "live")
        self.assertEqual(meta["taken_at"], "2026-11-29T03:00:00Z")
        self.assertEqual(meta["counts"], counts)
        self.assertEqual(self.load("shipments")[0]["loading_location"], "SCULLY-1")
        self.assertEqual(self.load("locations")[0]["station_name"], "Scully Yard")
        self.assertEqual([c["id"] for c in self.load("commodities")], [1, 3])
        self.assertEqual(self.load("jobs")[0]["name"], "D749")
        self.assertFalse(list(self.out.glob(".*.tmp")))

    def test_leaves_out_owners_and_tokens(self):
        self.pull()
        self.assertNotIn("owner", json.dumps(self.load("stations")))
        self.assertEqual([s["name"] for s in self.load("settings")], ["session_nbr"])
        self.assertEqual(self.load("meta")["counts"]["settings"], 1)

    def test_a_write_that_stops_leaves_no_meta(self):
        self.pull()
        with unittest.mock.patch.object(sts_snapshot, "dump", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                sts_snapshot.write_snapshot(self.out, {k: [] for k in sts_snapshot.KINDS}, {})
        self.assertFalse((self.out / "meta.json").exists())

    def test_reads_station_detail_when_the_list_has_no_instructions(self):
        self.api = FakeApi(station_instructions=False)
        self.pull()
        self.assertIn("/stations/1", self.api.calls)
        self.assertEqual(self.load("stations")[0]["instructions"], "detail 1")

    def test_operating_flag_stops_a_remote_read_before_any_request(self):
        with self.assertRaisesRegex(sts_snapshot.SnapshotError, "operating flag is set"):
            self.pull(operating=lambda: "session 6")
        self.assertEqual(self.api.calls, [])

    def test_local_target_skips_the_operating_check(self):
        self.api = FakeApi(url="http://localhost:8980/sts/api/v1")
        self.pull(operating=lambda: self.fail("operating flag read for a local STS"))

    def test_snapshot_folder_takes_only_the_live_stack(self):
        self.api = FakeApi(stack="uat")
        with unittest.mock.patch.object(sts_snapshot, "SNAPSHOT_DIR", self.out):
            with self.assertRaisesRegex(sts_snapshot.SnapshotError, "not live"):
                self.pull()
        self.assertFalse(self.out.exists())
        self.pull(out=self.tmp / "uat")  # another folder takes any stack
        self.assertEqual(json.loads((self.tmp / "uat/meta.json").read_text())["stack"], "uat")

    def test_row_without_an_id_stops_the_pull(self):
        self.api.stations.append({"name": "no id"})
        with self.assertRaisesRegex(sts_snapshot.SnapshotError, "without a whole-number id"):
            self.pull()
        self.assertFalse(self.out.exists())

    def test_api_error_becomes_snapshot_error(self):
        def boom(path):
            raise FakeApiError("HTTP 401")

        self.api.get_all = boom
        with self.assertRaisesRegex(sts_snapshot.SnapshotError, "refused the read"):
            self.pull()
        self.assertFalse(self.out.exists())


class ReadOnlyTests(unittest.TestCase):
    def test_refuses_any_method_but_get(self):
        real = unittest.mock.Mock(return_value="ok")
        with unittest.mock.patch.object(urllib.request, "urlopen", real):
            with sts_snapshot.read_only_requests(seconds=5):
                for method in ("POST", "PATCH", "PUT", "DELETE"):
                    req = urllib.request.Request("http://x/sts/api/v1/shipments", data=b"{}", method=method)
                    with self.assertRaisesRegex(sts_snapshot.SnapshotError, "only reads"):
                        urllib.request.urlopen(req, timeout=3600)
                get = urllib.request.Request("http://x/sts/api/v1/shipments", method="GET")
                self.assertEqual(urllib.request.urlopen(get, timeout=3600), "ok")
            self.assertIs(urllib.request.urlopen, real)
        real.assert_called_once_with(get, None, 5)

    def test_missing_helpers_named(self):
        with self.assertRaisesRegex(sts_snapshot.SnapshotError, "HART_STS_HELPERS"):
            sts_snapshot.load_helpers(Path(tempfile.mkdtemp()))


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.snap = self.tmp / "snap"
        self.snap.mkdir()
        (self.snap / "meta.json").write_text(json.dumps({"source": "pi", "stack": "live", "taken_at": "t"}))
        (self.snap / "locations.json").write_text(
            json.dumps(
                [
                    {"code": "A", "track": "1", "color": "orange", "station_name": "Scully Yard"},
                    {"code": "B", "track": "2", "color": None},
                ]
            )
        )
        (self.snap / "shipments.json").write_text(
            json.dumps(
                [
                    {"code": "S1", "min_interval": 1.0, "max_amount": 2, "commodity": "COAL"},
                ]
            )
        )
        self.loc = self.tmp / "sts_locations.csv"
        self.ship = self.tmp / "sts_shipments.csv"

    def run_compare(self):
        out = io.StringIO()
        code = sts_snapshot.compare(self.snap, sts_snapshot.master_kinds(self.loc, self.ship, None, None), out=out)
        return code, out.getvalue()

    def test_no_masters_yet_is_said_not_skipped(self):
        code, text = self.run_compare()
        self.assertEqual(code, 0)
        self.assertIn("locations: no master yet", text)
        self.assertIn("shipments: no master yet", text)
        self.assertIn(str(self.loc), text)

    def test_masters_that_agree(self):
        write_csv(self.loc, ["code", "track", "color"], [["A", "1", "orange"], ["B", "2", ""]])
        write_csv(self.ship, ["code", "min_interval", "max_amount", "commodity"], [["S1", "1", "2.0", "COAL"]])
        code, text = self.run_compare()
        self.assertEqual(code, 0, text)
        self.assertIn("locations: ", text)
        self.assertIn("agrees with the snapshot", text)

    def test_differences_listed(self):
        write_csv(
            self.loc, ["code", "track", "color", "printed_name"], [["A", "1", "blue", "Scully"], ["C", "3", "", ""]]
        )
        code, text = self.run_compare()
        self.assertEqual(code, 1)
        self.assertIn("only in the master: C", text)
        self.assertIn("only in STS: B", text)
        self.assertIn("A color: master 'blue', STS 'orange'", text)
        self.assertIn("not compared (no such field in the snapshot): printed_name", text)
        self.assertIn("shipments: no master yet", text)

    def test_master_without_code_column(self):
        write_csv(self.loc, ["id", "track"], [["1", "1"]])
        with self.assertRaisesRegex(sts_snapshot.SnapshotError, "no 'code' column"):
            self.run_compare()

    def test_repeated_or_blank_master_code_stops(self):
        for rows, word in (([["A", "1"], ["A", "2"]], "repeated"), ([["", "1"]], "blank")):
            write_csv(self.loc, ["code", "track"], rows)
            with self.assertRaisesRegex(sts_snapshot.SnapshotError, f"{word} code"):
                self.run_compare()

    def test_missing_snapshot_exits_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = sts_snapshot.main(
                [
                    "compare",
                    "--snapshot",
                    str(self.tmp / "none"),
                    "--locations",
                    str(self.loc),
                    "--shipments",
                    str(self.ship),
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("make sts-snapshot", err.getvalue())

    def test_out_is_keyword_only(self):
        """A stream passed third would be taken for the output; compare refuses it instead."""
        with self.assertRaises(TypeError):
            sts_snapshot.compare(self.snap, sts_snapshot.master_kinds(self.loc, self.ship, None, None), io.StringIO())

    def test_stations_and_jobs_by_name(self):
        (self.snap / "stations.json").write_text(json.dumps([{"name": "South Yard", "instructions": "Hub"}]))
        (self.snap / "jobs.json").write_text(json.dumps([{"name": "D749", "description": "Turn"}]))
        stations, jobs = self.tmp / "sts_stations.csv", self.tmp / "sts_jobs.csv"
        write_csv(stations, ["name", "instructions"], [["South Yard", "Hub, changed"]])
        write_csv(jobs, ["name", "description"], [["D749", "Turn"]])
        out = io.StringIO()
        code = sts_snapshot.compare(self.snap, sts_snapshot.master_kinds(self.loc, self.ship, stations, jobs), out=out)
        self.assertEqual(code, 1)
        self.assertIn("South Yard instructions: master 'Hub, changed', STS 'Hub'", out.getvalue())
        self.assertIn("jobs: ", out.getvalue())
        self.assertIn("agrees with the snapshot", out.getvalue())


if __name__ == "__main__":
    unittest.main()
