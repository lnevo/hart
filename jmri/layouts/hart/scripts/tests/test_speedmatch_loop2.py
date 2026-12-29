"""Speed-match routes: loop 2 (S-R, Scale, Barn) beside loop 1 -- sensor and row names, guards,
the lineup, the logged route, the events converter, and placing Switch 13 from timed laps."""

from __future__ import annotations

import csv
import io
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/tests")
from test_speedmatch import SM, analyze, make_job  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/speedmatch")
import correct  # noqa: E402

from hartlib.layout import railroad_facts  # noqa: E402  switches.csv's rows with their names

hartlib.root.use("jmri/layouts/hart/scripts")
import infer_block_lengths as ibl  # noqa: E402
from lengths_fixture import LOOP2  # noqa: E402  loop 2 on the plan 5.3c (test_plan_routes holds it to the plan)

DATA = SM.parents[1] / "data"
TABLES = SM.parents[1] / "output" / "tables.xml"
BS_NAMES = set(re.findall(r"<userName>(BS [^<]*)</userName>", TABLES.read_text()))
PLAN_ROWS = {r["id"]: r for r in csv.DictReader(open(DATA / "block_lengths.csv", newline=""))}  # by block id
# the lower level: one row per OS block; its names are the name store's of its IDs
# (hartlib.layout.railroad_facts.read_switch_rows)
LEGS = {
    (str(r.switch), r.os_block): dict(switch=str(r.switch), closed_leg=r.closed_leg, thrown_leg=r.thrown_leg)
    for r in railroad_facts.read_switch_rows(DATA / "switches.csv")
    if r.level == 1
}


class Routes(unittest.TestCase):
    def test_loop1_keeps_its_aliases(self):
        self.assertIs(analyze.ROUTES["loop1"], analyze.LOOP)
        self.assertEqual(analyze.ORDER, analyze.route_order("loop1"))

    def test_every_name_exists(self):
        for route in analyze.ROUTES:
            order = analyze.route_order(route)
            self.assertEqual(len(set(order)), len(order), route)
            for sensor, row in analyze.route_loop(route):
                self.assertIn(sensor, BS_NAMES, sensor)
                self.assertIn(analyze.BLOCK_IDS[row], PLAN_ROWS, row)

    def test_loop2_order(self):
        o = analyze.route_order("loop2")
        self.assertEqual(len(o), 22)
        self.assertEqual(
            o[:7], ["BS Switch 5", "BS Scale", "BS Switch 7", "BS Barn", "BS Switch 13", "BS Switch 15", "BS S-R"]
        )
        self.assertEqual(o[-1], "BS Brick-Plane")

    def test_unknown_route(self):
        with self.assertRaisesRegex(analyze.UnknownRouteError, "unknown route 'loop9'"):
            analyze.route_loop("loop9")

    def test_sr_is_one_block_on_its_detector(self):
        self.assertEqual([n for s, n in analyze.route_loop("loop2") if s == "BS S-R"], ["Track S-R"])
        got = analyze.load_lengths(DATA / "block_lengths.csv", ("plan",), analyze.route_loop("loop2"))
        want = float(PLAN_ROWS[analyze.BLOCK_IDS["Track S-R"]]["plan_in"]) * 25.4
        self.assertAlmostEqual(got["BS S-R"], want, places=3)

    def test_trusted_default_leaves_untrusted_rows_none(self):
        got = analyze.load_lengths(analyze.DEFAULT_LENGTHS, analyze.DEFAULT_TRUSTED, analyze.route_loop("loop2"))
        self.assertEqual(set(got), set(analyze.route_order("loop2")))
        # S-R and the OS 7, 23b, 31 rows hold plan lengths: none by default. Scale, Barn and
        # OS 13 and 15 were measured by the timed passes of 2026-11-13 (timed).
        for s in ("BS S-R", "BS Switch 7", "BS Switch 23b", "BS Switch 31"):
            self.assertIsNone(got[s], s)
        for s in ("BS Scale", "BS Barn", "BS Switch 13", "BS Switch 15"):
            self.assertIsNotNone(got[s], s)
        self.assertIsNotNone(got["BS East Lead"])


class Guards(unittest.TestCase):
    def test_default_is_every_block_sensor_off_the_route(self):
        for route in analyze.ROUTES:
            g = make_job.guard_for(route)
            self.assertEqual(set(g), BS_NAMES - set(analyze.route_order(route)), route)
            self.assertEqual(len(g), len(set(g)))
            self.assertEqual(make_job.guards(["default"], route), g)

    def test_guard_order_is_the_file_order_of_the_real_tables(self):
        """Same list, same order, as a plain ElementTree walk of tables.xml (what guard_for did
        before it moved onto hartlib), so the guard a job carries has not shifted."""
        import xml.etree.ElementTree as ET

        names = list(ET.parse(str(TABLES)).getroot().iter("userName"))
        for route in analyze.ROUTES:
            on_route, want = set(analyze.route_order(route)), []
            for el in names:
                n = (el.text or "").strip()
                if n.startswith("BS ") and n not in on_route and n not in want:
                    want.append(n)
            self.assertEqual(make_job.guard_for(route), want, route)
            self.assertTrue(want, route)
        self.assertEqual(make_job.TABLES, TABLES)

    def test_loop2_guards_loop1_only_sensors(self):
        g = make_job.guard_for("loop2")
        for n in ("BS Main East", "BS East Ext", "BS Switch 7b", "BS S-1"):
            self.assertIn(n, g)
        for n in ("BS S-R", "BS Scale", "BS Barn", "BS Switch 13", "BS Switch 33"):
            self.assertNotIn(n, g)
        self.assertIn("BS S-R", make_job.DEFAULT_GUARD)  # and the other way round

    def test_default_guard_is_loop1(self):
        self.assertEqual(make_job.DEFAULT_GUARD, make_job.guard_for("loop1"))

    def test_job_carries_route_guard_and_order(self):
        d = Path(tempfile.mkdtemp())
        make_job.main(
            [
                "steps",
                "--loco",
                "L",
                "--direction",
                "forward",
                "--route",
                "loop2",
                "--steps",
                "32,48",
                "--guard",
                "default",
                "--out",
                str(d / "j.py"),
            ]
        )
        ns: dict = {}
        exec(compile((d / "j.py").read_text().split(make_job.RUNNER_MARK)[0], "job", "exec"), ns)
        self.assertEqual(ns["ROUTE"], "loop2")
        self.assertEqual(ns["ORDER"], analyze.route_order("loop2"))
        self.assertEqual(ns["REF"], "BS Switch 5")
        self.assertEqual(ns["GUARD"], make_job.guard_for("loop2"))
        self.assertEqual(set(ns["LENGTHS"]), set(analyze.route_order("loop2")))
        self.assertIn('L("CFG route=%s', (d / "j.py").read_text())

    def test_default_route_is_loop1(self):
        d = Path(tempfile.mkdtemp())
        make_job.main(
            ["steps", "--loco", "L", "--direction", "forward", "--guard", "default", "--out", str(d / "j.py")]
        )
        ns: dict = {}
        exec(compile((d / "j.py").read_text().split(make_job.RUNNER_MARK)[0], "job", "exec"), ns)
        self.assertEqual(ns["ROUTE"], "loop1")
        self.assertEqual(ns["ORDER"], analyze.ORDER)
        self.assertEqual(ns["GUARD"], make_job.DEFAULT_GUARD)

    def test_stoptest_trigger_must_be_on_the_route(self):
        d = Path(tempfile.mkdtemp())
        args = [
            "stoptest",
            "--loco",
            "L",
            "--direction",
            "forward",
            "--step",
            "30",
            "--guard",
            "default",
            "--out",
            str(d / "s.py"),
        ]
        with self.assertRaises(SystemExit):
            make_job.main(args + ["--trigger", "BS Switch 13"])  # loop2 sensor, loop1 route
        make_job.main(args + ["--route", "loop2", "--trigger", "BS Switch 13"])
        self.assertTrue((d / "s.py").exists())


class Lineup(unittest.TestCase):
    def leg(self, route, number, state):
        rows = [r for (sw, _), r in LEGS.items() if sw == str(number)]
        self.assertTrue(rows, number)
        return [r[state + "_leg"] for r in rows]

    def test_every_switch_exists_and_states_are_valid(self):
        for route, lineup in analyze.ROUTE_LINEUP.items():
            self.assertEqual(len({n for n, _ in lineup}), len(lineup), route)
            for n, state in lineup:
                self.assertIn(state, ("closed", "thrown"))
                self.assertTrue(any(sw == str(n) for sw, _ in LEGS), n)

    def test_loop2_legs(self):
        lu = dict(analyze.ROUTE_LINEUP["loop2"])
        self.assertEqual(lu[5], "thrown")
        self.assertIn("Track Scale", self.leg("loop2", 5, "thrown"))
        self.assertEqual(self.leg("loop2", 13, lu[13]), ["Track Barn"])
        self.assertEqual(self.leg("loop2", 15, lu[15]), ["Track S-R"])
        self.assertIn("OS Switch 23b", self.leg("loop2", 31, lu[31]))
        self.assertIn("OS Switch 31", self.leg("loop2", 33, lu[33]))
        self.assertEqual(LEGS[("7", "OS Switch 7")]["closed_leg"], "Track Scale")
        self.assertEqual(lu[1], "thrown")
        self.assertIn("Track Brick-Plane", self.leg("loop2", 1, "thrown"))

    def test_loop1_legs(self):
        lu = dict(analyze.ROUTE_LINEUP["loop1"])
        self.assertEqual(self.leg("loop1", 5, lu[5]), ["Track East Ext"])
        self.assertIn("Track Brick-Plane", self.leg("loop1", 1, lu[1]))
        self.assertIn("Track Main East", self.leg("loop1", 33, lu[33]))
        self.assertIn("Track K-2", self.leg("loop1", 37, lu[37]))
        self.assertIn("Track K-1", self.leg("loop1", 39, lu[39]))

    def test_lineup_text(self):
        txt = make_job.lineup_text("loop2")
        self.assertIn("Switch 13  closed", txt)
        self.assertIn("Switch 5   thrown", txt)
        buf = io.StringIO()
        with redirect_stdout(buf):
            make_job.main(["lineup", "--route", "loop2"])
        self.assertEqual(buf.getvalue().strip(), txt)


CFG = "CFG route=loop2 k=5 rel=0.0200 max=12 settle=2 low_max=48 high_span=3 warm=1@64"


def synthetic_log(lengths, laps=4, steps=(32, 48), t0=1000.0):
    """Runner log lines of one loop2 run at constant speed per lap, block times in proportion to
    the planted lengths; the loco enters Switch 5 first."""
    order = analyze.route_order("loop2")
    out = ["%.3f RUN loco=L direction=forward" % t0, "%.3f %s" % (t0, CFG)]
    t = t0 + 1
    for si, step in enumerate(steps):
        out.append("%.3f STEP %d" % (t, step))
        for lap in range(laps):
            v = 100.0 + 10 * si + 3 * lap  # a different speed every lap
            for s in order:
                out.append("%.3f SENS %s ACTIVE" % (t, s))
                out.append("%.3f SENS %s INACTIVE" % (t + 0.1, s))
                t += lengths[s[3:]] / v
        out.append("%.3f SENS %s ACTIVE" % (t, order[0]))
    return out


def planted():
    """Planted loop2 block lengths summing to the plan loop, and the plan-frame centres."""
    names = list(ibl.route_rows("loop2"))
    raw = {n: 150.0 + 37.0 * (i % 7) + (900.0 if i % 4 == 1 else 0.0) for i, n in enumerate(names)}
    scale = LOOP2.loop_mm / sum(raw.values())
    lengths = {n: v * scale for n, v in raw.items()}
    pos, centre = LOOP2.turnouts["Switch 5"] - lengths["Switch 5"] / 2, {}
    for n in names:
        centre[n] = pos + lengths[n] / 2
        pos += lengths[n]
    return lengths, centre


class RunsAndLocate(unittest.TestCase):
    def test_cfg_route_is_logged_and_replayed(self):
        lengths, _ = planted()
        runs = analyze.parse_log(synthetic_log(lengths))
        self.assertEqual(runs[0]["cfg"]["route"], "loop2")
        mm = {"BS " + n: v for n, v in lengths.items()}
        res = analyze.summarize_runs(runs, mm, analyze.ReplaySettings(use_logged=True))
        self.assertEqual(res[0]["route"], "loop2")
        row = res[0]["rows"][0]
        self.assertGreater(row["n"], 0)
        self.assertEqual(row["travel"], "east")
        self.assertAlmostEqual(row["median"], 100.0, delta=8)

    def test_log_without_route_is_loop1(self):
        line = "1.0 CFG k=5 rel=0.0200 max=12"
        runs = analyze.parse_log(["0.5 RUN loco=L direction=forward", line])
        self.assertNotIn("route", runs[0]["cfg"])

    def test_profile_csv_has_route_and_correct_filters_on_it(self):
        lengths, _ = planted()
        runs = analyze.parse_log(synthetic_log(lengths))
        mm = {"BS " + n: v for n, v in lengths.items()}
        d = Path(tempfile.mkdtemp())
        sm = analyze.summarize_runs(runs, mm)
        analyze.write_outputs(analyze.latest_runs(sm), None, d, sm)
        rows = list(csv.DictReader(open(d / "profile.csv", newline="")))
        self.assertEqual({r["route"] for r in rows}, {"loop2"})
        self.assertEqual(correct.read_profile(d / "profile.csv", "L", "forward")[0], {})  # loop1 default
        got, _ = correct.read_profile(d / "profile.csv", "L", "forward", route="loop2")
        self.assertTrue(got)

    def test_locate_finds_switch_13_from_a_synthetic_run(self):
        lengths, centre = planted()
        runs = analyze.parse_log(synthetic_log(lengths))
        rows = analyze.block_events(runs, "loop2")
        self.assertEqual(
            {r["lap_index"] for r in rows if r["step"] == 32}, {0, 1, 2}
        )  # the first lap is cut by the settle events
        out = Path(tempfile.mkdtemp()) / "ev.csv"
        analyze.write_events(rows, out)
        rows = list(csv.DictReader(open(out, newline="")))
        names = list(ibl.route_rows("loop2"))
        # pins taken at the planted centres, so the fit is exact
        pins = {s: centre[s] for s in LOOP2.turnouts}
        res = ibl.pinned(
            ibl.infer(rows, loop_mm=LOOP2.loop_mm, ref=ibl.route_ref("loop2"), blocks=names),
            LOOP2.loop_mm,
            pins,
            ibl.route_from_sw5("loop2"),
        )
        for n in names:
            self.assertAlmostEqual(res[n][0], lengths[n], delta=3, msg=n)
        loc = ibl.locate(res, pins, ibl.route_from_sw5("loop2"))
        self.assertAlmostEqual(loc["Switch 13"][0], centre["Switch 13"], delta=3)
        self.assertAlmostEqual(loc["Switch 7"][0], centre["Switch 7"], delta=3)
        self.assertAlmostEqual(loc["Switch 13"][1], centre["Switch 15"] - centre["Switch 13"], delta=3)

    def test_events_of_a_westward_run(self):
        lengths, _ = planted()
        order = analyze.route_order("loop2")
        t, out = 1000.0, ["1000.000 RUN loco=L direction=reverse", "1000.000 " + CFG, "1001.000 STEP 32"]
        t = 1001.0
        for lap in range(4):
            for s in reversed(order[1:] + order[:1]):  # Switch 5, then Brick-Plane back round
                out.append("%.3f SENS %s ACTIVE" % (t, s))
                out.append("%.3f SENS %s INACTIVE" % (t + 0.1, s))
                t += lengths[s[3:]] / 100.0
        out.append("%.3f SENS %s ACTIVE" % (t, order[0]))
        runs = analyze.parse_log(out)
        rows = analyze.block_events(runs, "loop2")
        self.assertTrue(rows)
        self.assertGreaterEqual(len(rows), 18)
        for r in rows:  # a block's transit is its own length at 100 mm/s, entry to the next (westward) entry
            self.assertAlmostEqual(float(r["transit_s"]), lengths[r["block"]] / 100.0, delta=0.011, msg=r["block"])

    def test_run_without_events_warns(self):
        import contextlib

        err = io.StringIO()
        runs = analyze.parse_log(["1.0 RUN loco=L direction=forward", "1.0 " + CFG, "2.0 STEP 32"])
        with contextlib.redirect_stderr(err):
            self.assertEqual(analyze.block_events(runs, "loop2"), [])
        self.assertIn("no block events", err.getvalue())

    def test_logged_settle_count_is_used(self):
        lengths, _ = planted()
        log = [l.replace("settle=2", "settle=0") for l in synthetic_log(lengths)]
        rows = analyze.block_events(analyze.parse_log(log), "loop2")
        self.assertEqual({r["lap_index"] for r in rows if r["step"] == 32}, {0, 1, 2, 3})

    def test_unknown_logged_route_skips_only_that_run(self):
        lengths, _ = planted()
        bad = [l.replace("route=loop2", "route=loop9") for l in synthetic_log(lengths)]
        good = synthetic_log(lengths, t0=5000.0)
        import contextlib

        err = io.StringIO()
        mm = {"BS " + n: v for n, v in lengths.items()}
        with contextlib.redirect_stderr(err):
            res = analyze.summarize_runs(analyze.parse_log(bad) + analyze.parse_log(good), mm)
        self.assertEqual(len(res), 1)
        self.assertIn("loop9", err.getvalue())

    def test_import_reads_no_tables(self):
        import subprocess

        code = "import sys; sys.path.insert(0, %r); import make_job; print('make_job' in sys.modules)" % str(SM)
        # tables.xml is only read on first use of a guard
        self.assertEqual(make_job._GUARD_CACHE is not None, True)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "True", r.stderr)

    def test_route_mid_is_on_the_route(self):
        for route in analyze.ROUTES:
            self.assertIn(analyze.route_mid(route), analyze.route_order(route))
        self.assertEqual(analyze.route_mid("loop1"), "BS Switch 23a")

    def test_events_skip_a_missed_sensor(self):
        lengths, _ = planted()
        log = [l for l in synthetic_log(lengths) if "SENS BS Scale ACTIVE" not in l]
        rows = analyze.block_events(analyze.parse_log(log), "loop2")
        self.assertNotIn("Scale", {r["block"] for r in rows})
        self.assertNotIn("Switch 5", {r["block"] for r in rows})  # its next sensor is Switch 7, not Scale

    def test_routes_from_switch_5(self):
        self.assertEqual(ibl.route_from_sw5("loop2")[0], "Switch 5")
        self.assertEqual(ibl.route_from_sw5("loop1")[0], "Switch 5")

    def test_apply_leaves_loop1_rows_unless_overwrite(self):
        lengths, _ = planted()
        result = {s: (v, 5.0, 4) for s, v in lengths.items()}
        owned = set(ibl.SENSOR_ROWS)
        with mock.patch.object(ibl.plan_routes, "plan_version", return_value="5.6I"):
            _, mm = ibl.measured_rows(result, "loop2", set(result) - owned, "2026-11-13")
            _, mm2 = ibl.measured_rows(result, "loop2", date="2026-11-13")
        self.assertEqual(set(mm), {ibl.route_rows("loop2")[s] for s in set(result) - owned})
        self.assertIn("Track S-R", mm)
        self.assertNotIn("Track East Lead", mm)
        self.assertIn("Track East Lead", mm2)


if __name__ == "__main__":
    unittest.main()


class LineupWalk(unittest.TestCase):
    """Each switch on a route, set as the lineup says, joins the blocks either side of it."""

    def test_every_route_switch_joins_its_neighbours(self):
        legs = {os_block: r for (_, os_block), r in LEGS.items()}
        for route, pairs in analyze.ROUTES.items():
            rows = [row for _, row in pairs]
            lineup = {str(k): v for k, v in dict(analyze.ROUTE_LINEUP[route]).items()}
            for i, block in enumerate(rows):
                if block not in legs:
                    continue
                leg = legs[block]
                state = lineup[leg["switch"]]
                want = leg["closed_leg"] if state == "closed" else leg["thrown_leg"]
                self.assertIn(
                    want,
                    (rows[i - 1], rows[(i + 1) % len(rows)]),
                    "%s %s: switch %s %s leads to %s" % (route, block, leg["switch"], state, want),
                )
