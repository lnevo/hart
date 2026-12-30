import gzip
import io
import os
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import use  # noqa: E402

use("ops/hart-ops/sts")

import sts_push  # noqa: E402

from sts_push_fixtures import (  # noqa: E402
    ADMIN_ROUTES,
    ADMIN_TOKEN,
    EDITOR_ROUTES,
    EDITOR_TOKEN,
    FakeApiError,
    FakeStack,
    PushCase,
    edit_everything,
)


class TheApply(PushCase):
    def test_apply_sends_in_order_each_with_its_roles_token_and_reads_back(self):
        self.write_masters(self.fake, edit_everything)
        prompts = []
        out = io.StringIO()
        code = sts_push.apply(
            self.masters,
            self.fake.helpers,
            lambda: None,
            console=sts_push.Console(confirm=lambda p: prompts.append(p) or True, interactive=True, out=out),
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

    def test_a_shipment_minimum_above_its_maximum_stops_the_run_before_any_request(self):
        for name, low, high in (("interval", "3.0", "2.0"), ("amount", "5", "3")):
            self.write_masters(self.fake, lambda l, s, st, j: s[0].update({f"min_{name}": low, f"max_{name}": high}))
            helpers = unittest.mock.Mock()
            with self.assertRaisesRegex(
                sts_push.PushError, f"shipment COKE-OUT: min_{name} {low} is above max_{name} {high}; nothing sent"
            ):
                sts_push.apply(self.masters, helpers, lambda: None)
            helpers.assert_not_called()  # no API client, so no request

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

    def test_live_needs_a_database_dump_newer_than_a_day(self):
        self.fake.stack = "live"
        self.fake.url = "http://RPi-JMRI.local:8980/sts/api/v1"
        self.write_masters(self.fake, lambda l, s, st, j: j[0].update(description="new"))
        with unittest.mock.patch.dict(os.environ, {"STS_EXPECT_STACK": "live"}):
            for age in (None, 30.0):
                code, out = self.apply(answers=[True, True], backup_age=lambda age=age: age)
                self.assertEqual((code, self.fake.writes), (1, []), out)
                self.assertIn("make sts-pull", out)
            code, out = self.apply(answers=[True, True], backup_age=lambda: 2.0)
            self.assertEqual(code, 0, out)

    def test_the_newest_dump_age_is_read_from_the_pi_copy_folder(self):
        with tempfile.TemporaryDirectory() as name:
            dumps = Path(name) / "db"
            dumps.mkdir()
            with unittest.mock.patch.dict(os.environ, {"STS_PI_COPY": name}):
                self.assertIsNone(sts_push.newest_dump_age())
                old, new = dumps / "sts_db3_1.sql.gz", dumps / "sts_db3_2.sql.gz"
                finished = gzip.compress(b"CREATE TABLE t;\n-- Dump completed on 2026-12-16\n")
                old.write_bytes(finished)
                new.write_bytes(finished)
                os.utime(old, (time.time() - 90000, time.time() - 90000))
                self.assertLess(sts_push.newest_dump_age(), 0.1)
                new.unlink()
                self.assertGreater(sts_push.newest_dump_age(), 24)
                for bad in ("sts_db3_3.sql.gz", "sts_db3_4.sql.gz"):
                    (dumps / bad).write_bytes(b"not gzip" if bad.endswith("3.sql.gz") else gzip.compress(b"CREATE;\n"))
                (dumps / "sts_db3_5.sql.gz").mkdir()
                self.assertGreater(sts_push.newest_dump_age(), 24)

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


if __name__ == "__main__":
    unittest.main()
