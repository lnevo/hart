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


class OneKind(unittest.TestCase):
    def state(self):
        ref = {"location_ids": {"OLD": 4}, "station_ids": {"Scully": 2}}
        return sts_push.PlanState(ref, {"Scully"})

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
