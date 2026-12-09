"""Tests for the programming-on-the-main guard (speedmatch/pom_guard.py): its address, consist and CV refusals.

The ledger, dry run and apply: test_pom_guard_ledger.py; the Jython writer: test_pom_guard_writer.py. The fake
roster, consist logs and jmri stand-in: pom_guard_fixture.py. In-process only: no hardware, no MQTT, no network.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from pom_guard_fixture import CLEAR, CONSISTED, DEFAULT, N06, N572, N2121, N2738, GuardCase, cli, g, long_cvs
from pom_guard_fixture import loco_xml, make_roster, proposal, qlog


class AddressRefusals(GuardCase):
    def test_address_zero(self):
        self.refused("broadcast", g.check_address, 0, False)
        self.refused("broadcast", g.check_address, 0, True)
        r = self.roster(DEFAULT + [("ZERO", "0.xml", 0, "no", {})])
        self.refused("broadcast", self.plan, [(67, 1)], roster=r, rid="ZERO")

    def test_short_out_of_range(self):
        self.refused("outside 1-127", g.check_address, 128, False)
        r = self.roster(DEFAULT + [("BIG", "b.xml", 200, "no", {})])
        self.refused("short address 200", self.plan, [(67, 1)], roster=r, rid="BIG")

    def test_long_out_of_range(self):
        self.refused("outside 1-10239", g.check_address, 10240, True)
        g.check_address(10239, True)
        g.check_address(127, False)

    def test_flag_mismatch_between_index_and_file(self):
        bad = loco_xml("CSX 2738", "2738.xml", 2738, "no", long_cvs(2738))
        self.refused("roster.xml says 2738L", self.roster, file_overrides={"2738.xml": bad})

    def test_flag_mismatch_with_protocol(self):
        bad = loco_xml("CSX 2738", "2738.xml", 2738, "yes", long_cvs(2738), protocol="dcc_short")
        self.refused("protocol dcc_short", self.roster, file_overrides={"2738.xml": bad})

    def test_flag_mismatch_with_cv29(self):
        r = self.roster(DEFAULT[:1] + [("CSX 2738", "2738.xml", 2738, "yes", long_cvs(2738, {29: 18}))])
        self.refused("says short address", self.plan, [(67, 1)], roster=r)

    def test_cv17_cv18_must_encode_the_address(self):
        r = self.roster(DEFAULT[:1] + [("CSX 2738", "2738.xml", 2738, "yes", long_cvs(2738, {18: 1}))])
        self.refused("do not encode long address 2738", self.plan, [(67, 1)], roster=r)

    def test_shared_address(self):
        r = self.roster(DEFAULT + [("COPY 2738", "c.xml", 2738, "yes", long_cvs(2738))])
        self.refused("shares address 2738", self.plan, [(67, 1)], roster=r)

    def test_shared_number_across_flags_is_refused(self):
        r = self.roster(DEFAULT + [("SHORT 6", "s6.xml", 6, "no", {1: 6, 29: 2})])
        self.refused("shares address 6", self.plan, [(67, 1)], roster=r, rid="NWR 06")

    def test_unknown_roster_id(self):
        self.refused("not in the roster", self.plan, [(67, 1)], rid="CSX 9999")

    def test_roster_entry_without_id(self):
        self.refused("locomotive with no id", self.roster, DEFAULT + [(None, "x.xml", 99, "yes", {})])

    def test_roster_only_cv19_is_a_warning(self):
        r = self.roster(DEFAULT[:1] + [("CSX 2738", "2738.xml", 2738, "yes", long_cvs(2738, {19: 20}))] + DEFAULT[2:])
        plan = self.plan([(67, 1)], roster=r)
        self.assertTrue(any(n.startswith("WARNING 'CSX 2738': roster CV19 = 20") for n in plan["notes"]))

    def test_cv19_from_ledger_or_read_is_refused(self):
        led = g.load_ledger(None, "CSX 2738")
        g.ledger_mark(led, 19, 20, "read")
        self.refused("CV19 = 20 (ledger)", self.plan, [(67, 1)], ledger=led)
        self.refused("CV19 = 20 (read)", self.plan, [(67, 1)], reads={19: 20})
        led = g.load_ledger(None, "CSX 2738")
        g.ledger_mark(led, 19, 0, "read")
        self.plan([(67, 1)], ledger=led)

    def test_bo3545_shape_does_not_block_short_127(self):
        # BO 3545 and BO 6944 record CV19 = 127 in the roster (likely a definition default)
        r = self.roster(
            DEFAULT
            + [
                ("BO 3545", "35450.xml", 3545, "yes", long_cvs(3545, {19: 127})),
                ("S127", "s127.xml", 127, "no", {1: 127, 29: 2, 67: 5}),
            ]
        )
        plan = self.plan([(67, 1)], roster=r, rid="S127", log="auto")
        self.assertIn("WARNING short address 127 is the roster CV19 of 'BO 3545' (may be a default)", plan["notes"])
        plan = self.plan([(67, 1)], roster=r, rid="BO 3545", log="auto")
        self.assertTrue(any("roster CV19 = 127" in n for n in plan["notes"]))

    def test_train_node_matches_cs105(self):
        self.assertEqual(g.train_node(2121, True), N2121)
        self.assertEqual(g.train_node(2738, True), N2738)
        self.assertEqual(g.train_node(572, True), N572)
        self.assertEqual(g.train_node(20, False), "06.01.00.00.00.14")


class ConsistRefusals(GuardCase):
    def test_query_nodes_is_every_roster_entry_target_first(self):
        nodes = g.query_nodes(self.roster(), "CSX 2738")
        self.assertEqual(nodes, [("CSX 2738", N2738), ("CSX 2121", N2121), ("NWR 06", N06)])

    def test_consist_active(self):
        self.refused("is a listener of", self.plan, [(67, 1)], log=CONSISTED)

    def test_target_with_listeners(self):
        self.refused("has listener(s)", self.plan, [(67, 1)], rid="CSX 2121", log=CONSISTED)

    def test_follower_of_a_lead_nobody_named_is_caught(self):
        r = self.roster(DEFAULT + [("BO 572", "5720.xml", 572, "yes", long_cvs(572))])
        log = qlog({N2738: [], N2121: [], N06: [], N572: [N2738]})
        self.refused("listener of train node %s" % N572, self.plan, [(67, 1)], roster=r, log=log)

    def test_other_consists_do_not_block(self):
        r = self.roster(DEFAULT + [("BO 572", "5720.xml", 572, "yes", long_cvs(572))])
        log = qlog({N2738: [], N2121: [N06], N06: [], N572: []})
        self.assertEqual(len(self.plan([(67, 1)], roster=r, log=log)["rows"]), 1)

    def test_every_roster_node_must_be_queried(self):
        self.refused("did not cover 'NWR 06'", self.plan, [(67, 1)], log=qlog({N2738: [], N2121: []}))

    def test_query_missing(self):
        self.refused("no consist query result", self.plan, [(67, 1)], log=None)

    def test_query_failed(self):
        self.refused("consist query failed", self.plan, [(67, 1)], log="ERROR no memo\nEND\n")

    def test_query_incomplete(self):
        self.refused("incomplete", self.plan, [(67, 1)], log=qlog({N2738: [], N2121: [], N06: []}, end=False))

    def test_decode_error(self):
        self.refused(
            "consist query failed", self.plan, [(67, 1)], log=CLEAR.replace("END", "  [0] decode error boom\nEND")
        )

    def test_absent_node_refused(self):
        log = qlog({N2738: [], N2121: [], N06: None})
        self.refused("'NWR 06' (train node %s) did not answer" % N06, self.plan, [(67, 1)], log=log)

    def test_absent_ok_allows_and_logs(self):
        log = qlog({N2738: [], N2121: [], N06: None})
        plan = self.plan([(67, 1)], log=log, absent_ok=["NWR 06"])
        self.assertEqual(plan["notes"], ["ABSENT_OK 'NWR 06' train node %s did not answer" % N06])
        self.assertIn(plan["notes"][0], g.plan_lines(plan))

    def test_target_must_answer_even_if_absent_ok(self):
        log = qlog({N2738: None, N2121: [], N06: []})
        self.refused("did not answer", self.plan, [(67, 1)], log=log)
        self.refused("cannot be in ABSENT_OK", self.plan, [(67, 1)], log=log, absent_ok=["CSX 2738"])

    def test_listener_indices_must_be_exactly_0_to_count(self):
        dup = CLEAR.replace(
            "%s listeners: 0" % N2121,
            "%s listeners: 2\n  [0] flags 0x06 node %s\n  [0] flags 0x06 node %s" % (N2121, N06, N06),
        )
        self.refused("listed indices [0, 0]", self.plan, [(67, 1)], log=dup)
        gap = CLEAR.replace(
            "%s listeners: 0" % N2121,
            "%s listeners: 2\n  [0] flags 0x06 node %s\n  [2] flags 0x06 node %s" % (N2121, N06, N06),
        )
        self.refused("listed indices [0, 2]", self.plan, [(67, 1)], log=gap)
        ok = CLEAR.replace(
            "%s listeners: 0" % N2121,
            "%s listeners: 2\n  [1] flags 0x06 node %s\n  [0] flags 0x06 node %s" % (N2121, N06, "06.01.00.00.C0.07"),
        )
        self.plan([(67, 1)], log=ok)

    def test_end_must_be_a_line_of_its_own(self):
        self.refused("incomplete", self.plan, [(67, 1)], log=CLEAR.replace("END", "ENDING"))
        self.refused("incomplete", self.plan, [(67, 1)], log=CLEAR.replace("END", "  [0] x END"))

    def test_listener_count_mismatch_is_unknown(self):
        log = CLEAR.replace("%s listeners: 0" % N2121, "%s listeners: 1" % N2121)
        self.refused("state unknown", self.plan, [(67, 1)], log=log)


class CvRefusals(GuardCase):
    def test_named_cvs(self):
        for cv, word in (
            (1, "short address"),
            (17, "long address"),
            (18, "long address"),
            (19, "consist"),
            (8, "reset"),
            (29, "programming track only"),
        ):
            self.refused(word, self.plan, [(cv, 3)])

    def test_cv29_is_never_written_on_the_main(self):
        for v in (50, 34, 16):
            self.refused("CV29 is set on the programming track only", self.plan, [(29, v)])
        self.assertNotIn(29, g.ALLOWED_CVS)

    def test_cv_not_in_list(self):
        for cv in (2, 5, 6, 7, 30, 96, 0, 1024):
            self.refused("not in the allowed list", self.plan, [(cv, 3)])

    def test_every_allowed_cv_passes(self):
        writes = [(cv, 10) for cv in sorted(g.ALLOWED_CVS)]
        self.assertEqual(sorted(g.ALLOWED_CVS), [3, 4, 25, 66] + list(range(67, 95)) + [95])
        self.assertEqual(len(self.plan(writes)["rows"]), 33)

    def test_value_out_of_range(self):
        for v in (256, -1, "12", True, 12.0, None):
            self.refused("not an integer 0-255", self.plan, [(67, v)])

    def test_duplicate_cv(self):
        self.refused("twice", self.plan, [(67, 1), (67, 2)])

    def test_unknown_key_in_write(self):
        p = {"roster_id": "CSX 2738", "writes": [{"cv": 67, "value": 1, "vale": 2}]}
        self.refused("unknown keys", g.validate_proposal, p)

    def test_extra_top_level_keys_are_ignored(self):
        p = proposal([(67, 1)])
        p.update({"round": 2, "source": "propose_table", "anchors": [1, 2]})
        self.assertEqual(g.validate_proposal(p), ("CSX 2738", [(67, 1)]))

    def test_empty_writes(self):
        self.refused("no writes", g.validate_proposal, {"roster_id": "CSX 2738", "writes": []})

    def test_no_old_value_no_write(self):
        cvs = long_cvs(2738)
        del cvs[94]
        r = self.roster(DEFAULT[:1] + [("CSX 2738", "2738.xml", 2738, "yes", cvs)] + DEFAULT[2:])
        self.refused("no rollback possible", self.plan, [(94, 1)], roster=r)

    def test_bad_reads_values(self):
        for bad in ({67: 256}, {67: -1}, {67: "12"}, {67: True}, {67: 1.5}, {"x": 1}, {True: 1}, [1]):
            self.refused("", g.validate_reads, bad)
        self.assertEqual(g.validate_reads({"67": 12, 68: 0, "CV69": 3}), {67: 12, 68: 0, 69: 3})
        self.refused("not an integer 0-255", self.plan, [(67, 1)], reads={67: 300})

    def test_cli_refuses_bad_inputs_without_a_traceback(self):
        d = make_roster(os.path.join(self.dir, "u"))
        prop, cl = os.path.join(self.dir, "p.json"), os.path.join(self.dir, "c.log")
        Path(cl).write_text(CLEAR)
        Path(prop).write_text("[1, 2]")
        rc, out = cli([prop, "--roster-dir", d, "--consist-log", cl, "--ledger-dir", self.dir])
        self.assertEqual((rc, out.startswith("REFUSED proposal")), (2, True), out)
        Path(prop).write_text(json.dumps(proposal([(67, 14)])))
        rc, out = cli(
            [prop, "--roster-dir", d, "--consist-log", os.path.join(self.dir, "nope.log"), "--ledger-dir", self.dir]
        )
        self.assertEqual((rc, out.startswith("REFUSED consist log")), (2, True), out)

    def test_cli_warns_when_no_ledger_and_defaults_to_the_pi_dir(self):
        self.assertEqual(g.DEFAULT_LEDGER_DIR, os.path.expanduser("~/speedmatch/ledger"))
        d = make_roster(os.path.join(self.dir, "u"))
        prop, cl = os.path.join(self.dir, "p.json"), os.path.join(self.dir, "c.log")
        Path(cl).write_text(CLEAR)
        Path(prop).write_text(json.dumps(proposal([(67, 14)])))
        ldir = os.path.join(self.dir, "ledger")
        rc, out = cli([prop, "--roster-dir", d, "--consist-log", cl, "--ledger-dir", ldir])
        self.assertEqual(rc, 0)
        self.assertTrue(out.startswith("WARNING no ledger at %s" % os.path.join(ldir, "CSX_2738.json")))
        led = g.load_ledger(None, "CSX 2738")
        g.ledger_mark(led, 67, 20, "sent")
        g._write_json(os.path.join(ldir, "CSX_2738.json"), led)
        rc, out = cli([prop, "--roster-dir", d, "--consist-log", cl, "--ledger-dir", ldir])
        self.assertNotIn("WARNING", out)
        self.assertIn("CV67 old=20 (ledger)", out)

    def test_cli_bad_reads_file_is_a_refusal_not_a_traceback(self):
        d = make_roster(os.path.join(self.dir, "u"))
        prop, rd, cl = (os.path.join(self.dir, n) for n in ("p.json", "r.json", "c.log"))
        Path(prop).write_text(json.dumps(proposal([(67, 14)])))
        Path(rd).write_text(json.dumps({"67": 999}))
        Path(cl).write_text(CLEAR)
        rc, out = cli([prop, "--roster-dir", d, "--consist-log", cl, "--reads", rd, "--ledger-dir", self.dir])
        self.assertEqual(rc, 2)
        self.assertIn("REFUSED reads CV67 value 999", out)
        Path(rd).write_text("{not json")
        rc, out = cli([prop, "--roster-dir", d, "--consist-log", cl, "--reads", rd, "--ledger-dir", self.dir])
        self.assertEqual(rc, 2)
        self.assertIn("REFUSED reads", out)
        Path(rd).write_text(json.dumps({"67": 12}))
        rc, out = cli([prop, "--roster-dir", d, "--consist-log", cl, "--reads", rd, "--ledger-dir", self.dir])
        self.assertEqual(rc, 0)
        self.assertIn("PLAN 2738L CV67 old=12 (read) new=14", out)


if __name__ == "__main__":
    unittest.main()
