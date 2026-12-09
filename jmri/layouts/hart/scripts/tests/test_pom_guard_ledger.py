"""pom_guard.py: the ledger of old values, the dry run and the apply (docs/jmri/speedmatching/POM_GUARD.md)."""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from pom_guard_fixture import CLEAR, N2738, FakeProgrammer, GuardCase, cli, g, gc, run_guard


class Ledger(GuardCase):
    def lf(self):
        return os.path.join(self.dir, "ledger", "CSX_2738.json")

    def apply(self, plan, prog, rb, led, lf, **k):
        return g.execute(plan, prog.write, g.Switches(True, True, True), g.RunFiles(rb, led, lf), **k)

    def test_precedence_read_then_ledger_then_roster(self):
        led = g.load_ledger(None, "CSX 2738")
        row = lambda **k: self.plan([(67, 30)], **k)["rows"][0]
        self.assertEqual((row()["old"], row()["old_source"]), (12, g.ROSTER_TAG))
        g.ledger_mark(led, 67, 20, "sent")
        r = row(ledger=led)
        self.assertEqual((r["old"], r["old_source"]), (20, "ledger"))
        r = row(ledger=led, reads={67: 17})
        self.assertEqual((r["old"], r["old_source"]), (17, "read"))

    def test_seq_is_a_monotonic_counter(self):
        led = g.load_ledger(None, "CSX 2738")
        g.ledger_mark(led, 67, 1, "read")
        g.ledger_mark(led, 68, 2, "sent")
        g.ledger_mark(led, 67, 3, "sent")
        self.assertEqual((led["cvs"]["68"]["seq"], led["cvs"]["67"]["seq"], led["next_seq"]), (2, 3, 4))
        g._write_json(self.lf(), led)
        self.assertEqual(g.load_ledger(self.lf(), "CSX 2738")["next_seq"], 4)

    def test_no_skip_unless_read_this_run(self):
        lf = self.lf()
        led = g.load_ledger(lf, "CSX 2738")
        g.ledger_mark(led, 68, 40, "sent")
        g.ledger_mark(led, 69, 50, "read")  # a read from an earlier run
        plan = self.plan([(3, 26), (68, 40), (69, 50)], ledger=led)
        self.assertEqual([r["skip"] for r in plan["rows"]], [False, False, False])
        prog = FakeProgrammer()
        self.apply(plan, prog, os.path.join(self.dir, "rb.json"), led, lf)
        self.assertEqual(prog.calls, [(3, 26), (68, 40), (69, 50)])
        self.assertTrue(self.plan([(3, 26)], reads={3: 26})["rows"][0]["skip"])

    def test_ledger_precedence_across_two_rounds(self):
        lf = self.lf()
        led = g.load_ledger(lf, "CSX 2738")
        prog = FakeProgrammer()
        self.apply(self.plan([(67, 14), (68, 30)], ledger=led), prog, os.path.join(self.dir, "rb1.json"), led, lf)
        led2 = g.load_ledger(lf, "CSX 2738")
        self.assertEqual((led2["cvs"]["67"]["value"], led2["cvs"]["67"]["state"]), (14, "sent"))
        plan2 = self.plan([(67, 16), (68, 30)], ledger=led2)
        self.assertEqual([(r["old"], r["old_source"]) for r in plan2["rows"]], [(14, "ledger"), (30, "ledger")])
        rb2 = os.path.join(self.dir, "rb2.json")
        self.apply(plan2, prog, rb2, led2, lf)
        doc = json.loads(Path(rb2).read_text())
        self.assertEqual(
            [(w["cv"], w["value"], w["old_source"]) for w in doc["writes"]], [(67, 14, "ledger"), (68, 30, "ledger")]
        )
        # round 2 wrote 68 again: the ledger value was not trusted for a skip
        self.assertEqual(prog.calls, [(67, 14), (68, 30), (67, 16), (68, 30)])

    def test_timeout_marks_unknown_and_next_run_refuses(self):
        lf = self.lf()
        led = g.load_ledger(lf, "CSX 2738")
        prog, lines = FakeProgrammer(timeout_cv=68), []
        res = self.apply(
            self.plan([(67, 14), (68, 30), (69, 51)], ledger=led),
            prog,
            os.path.join(self.dir, "rb.json"),
            led,
            lf,
            log=lines.append,
        )
        self.assertTrue(res["timed_out"])
        self.assertEqual(prog.calls, [(67, 14), (68, 30)])
        self.assertTrue(any("may have been written" in line for line in lines))
        self.assertTrue(lines[-1].startswith("STOPPED at CV68 (timeout): it may hold 30 (new) or 27 (old)"))
        self.assertIn('clear-ledger "CSX 2738" CV68 --ledger-dir %s' % os.path.dirname(lf), lines[-1])
        led2 = g.load_ledger(lf, "CSX 2738")
        self.assertEqual(led2["cvs"]["68"]["state"], "unknown")
        self.refused("CV68 is unknown in the ledger", self.plan, [(68, 31)], ledger=led2)
        self.plan([(67, 15)], ledger=led2)  # other CVs still plan
        self.assertEqual(self.plan([(68, 31)], ledger=led2, reads={68: 30})["rows"][0]["old_source"], "read")

    def test_failed_write_also_marks_unknown(self):
        lf = self.lf()
        led = g.load_ledger(lf, "CSX 2738")
        res = self.apply(
            self.plan([(67, 14), (68, 30)]), FakeProgrammer(fail_cv=67), os.path.join(self.dir, "rb.json"), led, lf
        )
        self.assertEqual(res["failed"], 67)
        self.assertEqual(g.load_ledger(lf, "CSX 2738")["cvs"]["67"]["state"], "unknown")

    def test_documented_rollback_after_a_timeout(self):
        """STOPPED -> partial rollback refused while unknown -> clear-ledger -> apply it."""
        lf = self.lf()
        ldir = os.path.dirname(lf)
        rb = os.path.join(self.dir, "rb.json")
        led = g.load_ledger(lf, "CSX 2738")
        lines = []
        res = self.apply(
            self.plan([(67, 14), (68, 30), (69, 51)], ledger=led),
            FakeProgrammer(timeout_cv=68),
            rb,
            led,
            lf,
            log=lines.append,
        )
        partial = rb + ".partial.json"
        self.assertEqual(res["partial"], partial)
        self.assertIn('clear-ledger "CSX 2738" CV68 --ledger-dir %s' % ldir, lines[-1])
        self.assertIn("apply %s as the proposal" % partial, lines[-1])
        full = json.loads(Path(rb).read_text())
        self.assertEqual([w["cv"] for w in full["writes"]], [67, 68, 69])
        rollback = json.loads(Path(partial).read_text())
        self.assertEqual([(w["cv"], w["value"]) for w in rollback["writes"]], [(67, 12), (68, 27)])
        self.refused(
            "CV68 is unknown",
            g.build_plan,
            rollback,
            self.roster(),
            g.parse_consist_log(CLEAR),
            old=g.OldValues(None, g.load_ledger(lf, "CSX 2738")),
        )
        rc, out = cli(["clear-ledger", "CSX 2738", "CV68", "--ledger-dir", ldir])
        self.assertEqual(rc, 0, out)
        self.assertIn("cleared CV 68", out)
        self.assertFalse(os.path.exists(g.lock_path(ldir, "CSX 2738")))
        led = g.load_ledger(lf, "CSX 2738")
        plan = g.build_plan(rollback, self.roster(), g.parse_consist_log(CLEAR), old=g.OldValues(None, led))
        self.assertEqual(
            [(r["cv"], r["old_source"], r["new"]) for r in plan["rows"]], [(67, "ledger", 12), (68, g.ROSTER_TAG, 27)]
        )
        prog = FakeProgrammer()
        self.refused(
            "ROSTER_OLD_OK",
            run_guard,
            plan,
            prog.write,
            apply=True,
            consists_broken=True,
            rollback_path=os.path.join(self.dir, "rb_after.json"),
            ledger=led,
            ledger_file=lf,
        )
        res = self.apply(plan, prog, os.path.join(self.dir, "rb_after2.json"), led, lf)
        self.assertEqual(prog.calls, [(67, 12), (68, 27)])
        self.assertEqual(res["written"], [67, 68])

    def test_exception_during_write_marks_unknown(self):
        lf = self.lf()
        led = g.load_ledger(lf, "CSX 2738")
        lines = []
        prog = FakeProgrammer()
        prog.write = lambda cv, v: ("exception", "boom")
        res = self.apply(self.plan([(67, 14)]), prog, os.path.join(self.dir, "rb.json"), led, lf, log=lines.append)
        self.assertEqual(res["failed"], 67)
        self.assertTrue(lines[-1].startswith("STOPPED at CV67 (exception)"))
        self.assertEqual(g.load_ledger(lf, "CSX 2738")["cvs"]["67"]["state"], "unknown")

    def test_clear_ledger_validates_the_ledger(self):
        lf = self.lf()
        os.makedirs(os.path.dirname(lf))
        Path(lf).write_text(json.dumps({"roster_id": "CSX 2121", "next_seq": 1, "cvs": {}}))
        self.refused("not 'CSX 2738'", gc.clear_ledger, os.path.dirname(lf), "CSX 2738", ["CV67"])
        Path(lf).write_text("{broken")
        rc, out = cli(["clear-ledger", "CSX 2738", "67", "--ledger-dir", os.path.dirname(lf)])
        self.assertEqual(rc, 2)
        self.assertIn("REFUSED ledger", out)

    def test_seed_ledger_from_a_preflight_log(self):
        ldir = os.path.join(self.dir, "ledger")
        pf = os.path.join(self.dir, "preflight.log")
        Path(pf).write_text("preflight CSX 2738\nCV3 = 26\nCV19 = 0\nCV67: 9\n")
        rc, out = cli(["seed-ledger", "CSX 2738", pf, "--ledger-dir", ldir])
        self.assertEqual(rc, 0, out)
        led = g.load_ledger(self.lf(), "CSX 2738")
        self.assertEqual(
            dict((k, (e["value"], e["state"])) for k, e in led["cvs"].items()),
            {"3": (26, "read"), "19": (0, "read"), "67": (9, "read")},
        )
        plan = self.plan([(67, 14), (68, 30)], ledger=led)
        self.assertEqual([r["old_source"] for r in plan["rows"]], ["ledger", g.ROSTER_TAG])
        Path(pf).write_text(json.dumps({"roster_id": "CSX 2121", "cvs": {"67": 1}}))
        rc, out = cli(["seed-ledger", "CSX 2738", pf, "--ledger-dir", ldir])
        self.assertEqual(rc, 2)
        self.assertIn("is for 'CSX 2121'", out)
        Path(pf).write_text(json.dumps({"roster_id": "CSX 2738", "cvs": {"67": 300}}))
        self.assertEqual(cli(["seed-ledger", "CSX 2738", pf, "--ledger-dir", ldir])[0], 2)
        Path(pf).write_text("CV67 = 9\nCV67 = 10\n")
        self.refused("twice", gc.parse_preflight, Path(pf).read_text(), "CSX 2738")

    def test_parse_the_log_preflight_py_writes(self):
        # the exact line shapes of jython/preflight.py
        log = (
            "1794549064.101 PREFLIGHT CSX 2738 cvs=3\n1794549064.102 CVS 3,29,67\n"
            "1794549064.103 PROGRAMMER x\n1794549065.200 CV 3 26\n1794549066.300 CV 29 50\n"
            "1794549067.400 CV 67 FAIL status 4\n1794549067.500 END\n"
        )
        self.assertEqual(gc.parse_preflight(log, "CSX 2738"), {3: 26, 29: 50})
        self.refused("is for", gc.parse_preflight, log, "CSX 2121")
        self.refused("no END", gc.parse_preflight, log.replace("END", ""), "CSX 2738")
        self.refused(
            "did not finish", gc.parse_preflight, log.replace("END", "ABORTED after a read timeout\nEND"), "CSX 2738"
        )

    def test_lock_is_exclusive(self):
        ldir = os.path.join(self.dir, "ledger")
        lock = g.acquire_lock(g.lock_path(ldir, "CSX 2738"), "test")
        self.refused("remove the lock by hand", g.acquire_lock, lock, "second")
        rc, out = cli(["archive-ledger", "CSX 2738", "--ledger-dir", ldir])
        self.assertEqual(rc, 2)
        self.assertIn("exists", out)
        g.release_lock(lock)
        self.assertFalse(os.path.exists(lock))

    def test_corrupt_ledger_is_refused_not_empty(self):
        lf = self.lf()
        os.makedirs(os.path.dirname(lf))
        Path(lf).write_text('{"roster_id": "CSX 2738", "cvs": {"67": ')
        self.refused("cannot be read", g.load_ledger, lf, "CSX 2738")
        Path(lf).write_text(
            json.dumps({"roster_id": "CSX 2738", "next_seq": 2, "cvs": {"67": {"value": 1, "state": "sent", "seq": 5}}})
        )
        self.refused("bad seq", g.load_ledger, lf, "CSX 2738")
        Path(lf).write_text(json.dumps({"roster_id": "CSX 2121", "next_seq": 1, "cvs": {}}))
        self.refused("not 'CSX 2738'", g.load_ledger, lf, "CSX 2738")

    def test_write_json_replaces_without_a_gap(self):
        p = os.path.join(self.dir, "x.json")
        g._write_json(p, {"a": 1})
        with mock.patch.object(g.os, "remove", side_effect=AssertionError("no remove")):
            g._write_json(p, {"a": 2})
        self.assertEqual(json.loads(Path(p).read_text()), {"a": 2})
        self.assertFalse(os.path.exists(p + ".tmp"))

    def test_archive_ledger_starts_the_next_run_from_the_roster(self):
        ldir = os.path.join(self.dir, "ledger")
        led = g.load_ledger(self.lf(), "CSX 2738")
        g.ledger_mark(led, 67, 14, "sent")
        g._write_json(self.lf(), led)
        rc, out = cli(["archive-ledger", "CSX 2738", "--ledger-dir", ldir])
        self.assertEqual(rc, 0, out)
        self.assertFalse(os.path.exists(self.lf()))
        archived = [n for n in os.listdir(ldir) if n.startswith("CSX_2738.") and n != "CSX_2738.json"]
        self.assertEqual(len(archived), 1)
        row = self.plan([(67, 20)], ledger=g.load_ledger(self.lf(), "CSX 2738"))["rows"][0]
        self.assertEqual(row["old_source"], g.ROSTER_TAG)
        rc, out = cli(["archive-ledger", "CSX 2738", "--ledger-dir", ldir])
        self.assertEqual(rc, 2)


class DryRunAndApply(GuardCase):
    def ok(self):
        lf = os.path.join(self.dir, "led.json")
        return {
            "ledger": g.load_ledger(lf, "CSX 2738"),
            "ledger_file": lf,
            "consists_broken": True,
            "roster_old_ok": True,
        }

    def test_dry_run_prints_the_plan_and_writes_nothing(self):
        plan = self.plan([(67, 14), (25, 16), (3, 26)])
        lines, prog = [], FakeProgrammer()
        rb = os.path.join(self.dir, "rb.json")
        res = run_guard(plan, prog.write, rollback_path=rb, log=lines.append)
        self.assertFalse(res["applied"])
        self.assertEqual(prog.calls, [])
        self.assertEqual(lines[0], "PLAN CSX 2738 address 2738L (long) train node %s" % N2738)
        self.assertIn("PLAN 2738L CV67 old=12 (roster (may be a default)) new=14", lines)
        self.assertIn("PLAN 2738L CV3 old=26 (roster (may be a default)) new=26", lines)
        self.assertTrue(lines[-1].startswith("DRY RUN"))
        self.assertFalse(os.path.exists(rb))
        self.assertEqual(
            json.loads(Path(rb + ".dryrun").read_text())["writes"][0], {"cv": 67, "value": 12, "old_source": "roster"}
        )

    def test_apply_flag_must_be_exactly_true(self):
        plan = self.plan([(67, 14)])
        prog = FakeProgrammer()
        rb = os.path.join(self.dir, "rb.json")
        for flag in (False, None, "yes", 1, "True"):
            self.assertFalse(run_guard(plan, prog.write, apply=flag, rollback_path=rb, **self.ok())["applied"])
        self.assertEqual(prog.calls, [])
        self.assertFalse(os.path.exists(rb))

    def test_apply_needs_consists_broken(self):
        k = self.ok()
        for flag in (False, None, "yes", 1):
            k["consists_broken"] = flag
            self.refused(
                "CONSISTS_BROKEN",
                run_guard,
                self.plan([(67, 14)]),
                FakeProgrammer().write,
                apply=True,
                rollback_path=os.path.join(self.dir, "rb.json"),
                **k,
            )

    def test_apply_with_roster_old_values_needs_roster_old_ok(self):
        plan = self.plan([(67, 14), (68, 30)], reads={67: 12})
        k = self.ok()
        k["roster_old_ok"] = False
        self.refused(
            "CV 68 would come from the roster",
            run_guard,
            plan,
            FakeProgrammer().write,
            apply=True,
            rollback_path=os.path.join(self.dir, "rb.json"),
            **k,
        )
        lines = []
        run_guard(plan, None, log=lines.append)
        self.assertTrue(any(l.startswith("NOTE old values for CV 68 come from the roster") for l in lines))
        plan = self.plan([(67, 14)], reads={67: 12})
        k["roster_old_ok"] = False
        res = run_guard(plan, FakeProgrammer().write, apply=True, rollback_path=os.path.join(self.dir, "rb2.json"), **k)
        self.assertEqual(res["written"], [67])  # all old values read: no confirmation needed

    def test_apply_needs_a_rollback_path_and_a_ledger(self):
        self.refused(
            "rollback file path", run_guard, self.plan([(67, 14)]), FakeProgrammer().write, apply=True, **self.ok()
        )
        self.refused(
            "ledger",
            run_guard,
            self.plan([(67, 14)]),
            FakeProgrammer().write,
            apply=True,
            consists_broken=True,
            roster_old_ok=True,
            rollback_path=os.path.join(self.dir, "rb.json"),
        )

    def test_apply_writes_in_order_and_saves_rollback_first(self):
        plan = self.plan([(25, 16), (67, 14), (68, 27), (3, 20)], reads={67: 9, 25: 16})
        rb = os.path.join(self.dir, "rb.json")
        seen = []
        prog = FakeProgrammer()

        def write(cv, value):
            seen.append(os.path.exists(rb))
            return prog.write(cv, value)

        res = run_guard(plan, write, apply=True, rollback_path=rb, **self.ok())
        self.assertTrue(all(seen))
        self.assertEqual(prog.calls, [(67, 14), (68, 27), (3, 20)])  # only 25 was read equal
        self.assertEqual(res["written"], [67, 68, 3])
        doc = json.loads(Path(rb).read_text())
        self.assertEqual(doc["roster_id"], "CSX 2738")
        self.assertEqual(doc["old_values_from"], "mixed")
        self.assertEqual(
            [(w["cv"], w["value"], w["old_source"]) for w in doc["writes"]],
            [(25, 16, "read"), (67, 9, "read"), (68, 27, "roster"), (3, 26, "roster")],
        )
        back = g.build_plan(doc, self.roster(), g.parse_consist_log(CLEAR))
        self.assertEqual([r["new"] for r in back["rows"]], [16, 9, 27, 26])

    def test_apply_will_not_overwrite_a_rollback(self):
        rb = os.path.join(self.dir, "rb.json")
        Path(rb).write_text("{}")
        prog = FakeProgrammer()
        self.refused(
            "already exists", run_guard, self.plan([(67, 14)]), prog.write, apply=True, rollback_path=rb, **self.ok()
        )
        self.assertEqual(prog.calls, [])

    def test_tampered_plan_is_caught_before_the_write(self):
        plan = self.plan([(67, 14), (68, 30)])
        plan["rows"][1]["cv"] = 17
        prog = FakeProgrammer()
        self.refused(
            "CV17", run_guard, plan, prog.write, apply=True, rollback_path=os.path.join(self.dir, "r.json"), **self.ok()
        )
        self.assertEqual(prog.calls, [(67, 14)])

    def test_tampered_skip_without_read_is_caught(self):
        plan = self.plan([(67, 12)])
        plan["rows"][0]["skip"] = True
        self.refused(
            "skip without a read",
            run_guard,
            plan,
            FakeProgrammer().write,
            apply=True,
            rollback_path=os.path.join(self.dir, "r.json"),
            **self.ok(),
        )


if __name__ == "__main__":
    unittest.main()
