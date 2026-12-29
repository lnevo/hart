"""Tests for the programming-on-the-main guard (speedmatch/pom_guard.py): its Jython writer, pom_write.py.

The refusals: test_pom_guard_refusals.py; the ledger, dry run and apply: test_pom_guard_ledger.py. The fake
roster, consist logs and jmri stand-in: pom_guard_fixture.py. In-process only: no hardware, no MQTT, no network.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from pom_guard_fixture import CLEAR, CONSISTED, GUARD_PATH, N06, N2121, N2738, WRITER_PATH, GuardCase, fake_jmri
from pom_guard_fixture import g, make_roster, proposal, qlog


class PomWriteScript(GuardCase):
    def run_writer(
        self,
        apply,
        consist_log=CLEAR,
        guard_path=None,
        roster_number=2738,
        absent_ok=None,
        mode=None,
        writes=((67, 14), (68, 30)),
        rollback="rollback.json",
        consists_broken=True,
        roster_old_ok=True,
        ledger_dir=None,
        consist_timeout=2.0,
    ):
        roster_dir = make_roster(os.path.join(self.dir, "u"))
        prop = os.path.join(self.dir, "proposal.json")
        Path(prop).write_text(json.dumps(proposal(list(writes))))
        fake_query = os.path.join(self.dir, "fake_consist.py")
        with open(fake_query, "w") as f:
            f.write(
                "import json\nwith open(LOGF + '.nodes', 'w') as q:\n    json.dump(NODES, q)\n"
                "with open(LOGF, 'w') as q:\n    q.write(%r)\nRESULT = 'started'\n" % consist_log
            )
        logf = os.path.join(self.dir, "pom.log")
        rb = os.path.join(self.dir, rollback)
        calls = []
        env = {
            "__name__": "pom_write_test",
            "PROPOSAL": prop,
            "GUARD_PATH": guard_path or str(GUARD_PATH),
            "CONSIST_SCRIPT": fake_query,
            "LOGF": logf,
            "ROLLBACK": rb,
            "APPLY": apply,
            "CONSISTS_BROKEN": consists_broken,
            "ROSTER_OLD_OK": roster_old_ok,
            "LEDGER_DIR": ledger_dir or os.path.join(self.dir, "ledger"),
            "RUN_INLINE": True,
            "OP_TIMEOUT": 0.05,
            "CONSIST_TIMEOUT": consist_timeout,
            "ACTIVE_FILE": os.path.join(self.dir, "speedrun.active"),
            "execfile": lambda path, e: exec(Path(path).read_text(), e),
        }
        if absent_ok is not None:
            env["ABSENT_OK"] = absent_ok
        with mock.patch.dict(sys.modules, {"jmri": fake_jmri(roster_dir, calls, roster_number, mode)}):
            exec(compile(WRITER_PATH.read_text(), str(WRITER_PATH), "exec"), env)
        self.queried = (
            json.loads(Path(logf + ".consist.nodes").read_text()) if os.path.exists(logf + ".consist.nodes") else None
        )
        return Path(logf).read_text().splitlines(), calls, rb

    def ledger(self):
        return g.load_ledger(os.path.join(self.dir, "ledger", "CSX_2738.json"), "CSX 2738")

    def test_dry_run_reads_but_does_not_write(self):
        lines, calls, rb = self.run_writer(apply=False)
        self.assertIn(("programmer", True, 2738), calls)
        self.assertFalse([c for c in calls if c[0] == "write"])
        self.assertIn("PLAN 2738L CV67 old=12 (roster (may be a default)) new=14", lines)
        self.assertTrue(any(line.startswith("DRY RUN") for line in lines))
        self.assertFalse(os.path.exists(rb))
        self.assertTrue(os.path.exists(rb + ".dryrun"))
        self.assertEqual(lines[-1], "END")

    def test_queries_every_roster_node(self):
        self.run_writer(apply=False)
        self.assertEqual(self.queried, [N2738, N2121, N06])

    def test_apply_writes_through_the_addressed_programmer_and_records_the_ledger(self):
        lines, calls, rb = self.run_writer(apply=True)
        self.assertEqual([c for c in calls if c[0] == "write"], [("write", "67", 14), ("write", "68", 30)])
        self.assertTrue(os.path.exists(rb))
        self.assertIn("CONSISTS_BROKEN confirmed by the operator", lines)
        self.assertIn("DONE 2 write(s)", lines)
        led = self.ledger()
        self.assertEqual((led["cvs"]["67"]["value"], led["cvs"]["68"]["value"]), (14, 30))

    def test_apply_without_consists_broken_refuses(self):
        lines, calls, rb = self.run_writer(apply=True, consists_broken=None)
        self.assertFalse([c for c in calls if c[0] == "write"])
        self.assertTrue(any(line.startswith("REFUSED apply needs CONSISTS_BROKEN") for line in lines))
        self.assertFalse(os.path.exists(rb))

    def test_dry_run_read_lands_in_the_ledger_and_is_used_by_the_apply(self):
        lines, _, _ = self.run_writer(apply=False, mode={"read": "ok", "values": {67: 9, 68: 25}})
        self.assertIn("PLAN 2738L CV67 old=9 (read) new=14", lines)
        led = self.ledger()
        self.assertEqual((led["cvs"]["67"]["value"], led["cvs"]["67"]["state"]), (9, "read"))
        lines, calls, rb = self.run_writer(apply=True, rollback="rb2.json")  # reads fail this time
        self.assertIn("PLAN 2738L CV67 old=9 (ledger) new=14", lines)
        self.assertEqual(json.loads(Path(rb).read_text())["writes"][0]["value"], 9)
        self.assertEqual(len([c for c in calls if c[0] == "write"]), 2)  # ledger values never skip

    def test_read_timeout_aborts_before_any_write(self):
        lines, calls, rb = self.run_writer(apply=True, mode={"read": "timeout"})
        self.assertFalse([c for c in calls if c[0] == "write"])
        self.assertTrue(any(line.startswith("ABORTED: read of CV67 timed out") for line in lines))
        self.assertFalse(os.path.exists(rb))

    def test_write_timeout_marks_unknown_and_says_so(self):
        lines, calls, rb = self.run_writer(apply=True, mode={"write_timeout": 67})
        self.assertEqual([c for c in calls if c[0] == "write"], [("write", "67", 14)])
        self.assertTrue(lines[-2].startswith("STOPPED at CV67 (timeout)"))
        self.assertIn("clear-ledger", lines[-2])
        self.assertEqual(self.ledger()["cvs"]["67"]["state"], "unknown")
        lines, calls, _ = self.run_writer(apply=True, rollback="rb2.json")
        self.assertTrue(any("CV67 is unknown in the ledger" in line for line in lines))
        self.assertFalse([c for c in calls if c[0] == "write"])

    def test_cv29_refused_before_anything_is_sent(self):
        lines, calls, _ = self.run_writer(apply=True, writes=((67, 14), (29, 34)))
        self.assertFalse([c for c in calls if c[0] in ("read", "write")])
        self.assertTrue(any("programming track only" in line for line in lines))

    def test_apply_with_roster_old_values_needs_roster_old_ok(self):
        lines, calls, rb = self.run_writer(apply=True, roster_old_ok=False)
        self.assertFalse([c for c in calls if c[0] == "write"])
        self.assertTrue(any(l.startswith("REFUSED old values for CV 67, 68 would come from the roster") for l in lines))

    def test_lock_held_during_run_and_stale_lock_refuses(self):
        ldir = os.path.join(self.dir, "ledger")
        lock = g.lock_path(ldir, "CSX 2738")
        self.run_writer(apply=True)
        self.assertFalse(os.path.exists(lock))
        g.acquire_lock(lock, "a crashed run")
        lines, calls, _ = self.run_writer(apply=True, rollback="rb2.json")
        self.assertFalse([c for c in calls if c[0] in ("read", "write")])
        self.assertTrue(any("remove the lock by hand" in l for l in lines))
        self.assertTrue(os.path.exists(lock))  # never removes a lock it did not take

    def test_exception_during_read_aborts(self):
        lines, calls, rb = self.run_writer(apply=True, mode={"read": "raise"})
        self.assertFalse([c for c in calls if c[0] == "write"])
        self.assertTrue(any(l.startswith("ABORTED: read of CV67 raised an exception") for l in lines))

    def test_exception_during_write_marks_unknown_and_stops(self):
        lines, calls, rb = self.run_writer(apply=True, mode={"write_raise": 67})
        self.assertTrue(lines[-2].startswith("STOPPED at CV67 (exception)"))
        self.assertEqual(self.ledger()["cvs"]["67"]["state"], "unknown")

    def test_consist_query_without_end_refuses(self):
        lines, calls, _ = self.run_writer(apply=True, consist_log=CLEAR.replace("END", "ENDX"), consist_timeout=0.1)
        self.assertEqual(calls, [])
        self.assertTrue(any("consist query did not finish" in l and "thread may still be running" in l for l in lines))

    def test_consist_present_refuses_before_any_programmer(self):
        lines, calls, _ = self.run_writer(apply=True, consist_log=CONSISTED)
        self.assertEqual(calls, [])
        self.assertTrue(any(line.startswith("REFUSED") and "consist" in line for line in lines))

    def test_absent_node_needs_absent_ok(self):
        log = qlog({N2738: [], N2121: [], N06: None})
        lines, calls, _ = self.run_writer(apply=False, consist_log=log)
        self.assertEqual(calls, [])
        self.assertTrue(any("'NWR 06'" in line and line.startswith("REFUSED") for line in lines))
        lines, calls, _ = self.run_writer(apply=False, consist_log=log, absent_ok=["NWR 06"])
        self.assertIn("ABSENT_OK 'NWR 06' train node %s did not answer" % N06, lines)

    def test_missing_guard_refuses(self):
        lines, calls, _ = self.run_writer(apply=True, guard_path=os.path.join(self.dir, "nope.py"))
        self.assertEqual(calls, [])
        self.assertTrue(lines[0].startswith("REFUSED guard module could not be loaded"))

    def test_jmri_roster_disagreeing_with_file_refuses(self):
        lines, calls, _ = self.run_writer(apply=True, roster_number=2739)
        self.assertEqual(calls, [])
        self.assertTrue(any("disagrees with roster file" in line for line in lines))


class Jython27Syntax(unittest.TestCase):
    """The guard and writer run in Jython 2.7: keep Python-3-only syntax out."""

    def test_no_py3_only_syntax(self):
        import re

        for path in (GUARD_PATH, WRITER_PATH):
            src = path.read_text()
            self.assertNotRegex(src, r"(?m)^\s*from __future__ import [^\n]*print_function", path.name)
            self.assertIsNone(re.search(r"""\bf["']""", src), "%s has an f-string" % path.name)
            self.assertIsNone(re.search(r"(?m)^\s*(nonlocal|async |await )", src), path.name)
            self.assertIsNone(re.search(r"(?m)def \w+\([^)]*:\s*\w", src), "%s has type hints" % path.name)
            self.assertIsNone(re.search(r"(?m)^\s*def .*\)\s*->", src), "%s has a return annotation" % path.name)
            self.assertNotIn("print(", src, path.name)


if __name__ == "__main__":
    unittest.main()
