import io
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/sts")

import sts_push  # noqa: E402
import sts_snapshot  # noqa: E402


class OneKind(unittest.TestCase):
    def state(self):
        ref = {"location_ids": {"OLD": 4}, "station_ids": {"Scully": 2}}
        return sts_push.PlanState(ref, {"Scully"})

    def test_creates_then_updates_then_retires(self):
        report = sts_snapshot.KindReport("locations", Path("m.csv"))
        report.only_master, report.only_sts = ["NEW"], ["OLD"]
        report.diffs = [("MID", "track", "2", "1"), ("MID", "spot", "B", "A")]
        rows = {"NEW": {"station_name": "Scully", "track": "1"}, "MID": {"track": "2", "spot": "B"}}
        state = self.state()
        state.ref["location_ids"]["MID"] = 7
        got = sts_push.kind_changes("locations", report, rows, state)
        self.assertEqual([(c.key, c.action) for c in got], [("NEW", "create"), ("MID", "update"), ("OLD", "retire")])
        self.assertEqual(state.created, {"NEW"})
        self.assertEqual(got[1].body, {"track": "2", "spot": "B"})
        self.assertEqual([d.column for d in got[1].fields], ["track", "spot"])
        self.assertEqual(got[2].path, "/locations/4/retire")

    def test_a_station_or_job_create_is_not_sent(self):
        for kind, why in (("stations", "station create"), ("jobs", "job create; jobs are made in STS")):
            change = sts_push.create_change(kind, "X", {}, self.state())
            self.assertEqual(change.blocked, f"{sts_push.NO_ROUTE} ({why})")

    def test_skip_write_names_what_was_not_created_and_a_no(self):
        change = sts_push.Change("shipments", "S1", "create", needs=[("commodities", "COKE")])
        change.send("POST", "/shipments", "/shipments", {})
        out = io.StringIO()
        self.assertTrue(sts_push.skip_write(change, set(), "uat", lambda _p: True, out))
        self.assertEqual(out.getvalue(), "skipped shipments S1: commodity COKE was not created\n")
        out = io.StringIO()
        self.assertTrue(sts_push.skip_write(change, {("commodities", "COKE")}, "uat", lambda _p: False, out))
        self.assertEqual(out.getvalue(), "skipped shipments S1\n")
        self.assertFalse(sts_push.skip_write(change, {("commodities", "COKE")}, "uat", lambda _p: True, out))


if __name__ == "__main__":
    unittest.main()
