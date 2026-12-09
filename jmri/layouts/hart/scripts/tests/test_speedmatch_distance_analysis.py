"""Speed-match distance: the analysis replay and switch placement (docs/jmri/speedmatching/RUNBOOK.md)."""

from __future__ import annotations

import csv
import io
import sys
import tempfile
import unittest
from unittest import mock
from contextlib import redirect_stdout
from pathlib import Path

from test_speedmatch import analyze, lr
from lengths_fixture import LOOP2
from speedmatch_distance_fixture import LEN1, ORDER1, steady

import hartlib.root

hartlib.root.use("jmri/layouts/hart/scripts")
import infer_block_lengths as ibl  # noqa: E402
import lengths_fixture  # noqa: E402


def read_rows(path, **kw):
    """The CSV's rows, with the file closed after reading."""
    with open(path, **kw) as f:
        return list(csv.DictReader(f))


def distance_log(step_events, loco="CSX 2121", direction="forward", extra_cfg=""):
    """A distance-mode runner log: step_events is [(step, [(t, sensor)])]."""
    lines = [
        "1.000 RUN loco=%s direction=%s" % (loco, direction),
        "1.001 CFG route=loop1 mode=distance steps=%s target_mm=6000 min_blocks=2 max_s=60 rel=0.03 "
        "warm_s=60 warm_step=48 cv3=26 cv4=24 mid=BS_Switch_23a%s"
        % (",".join(str(s) for s, _ in step_events), extra_cfg),
    ]
    import json

    lines.append("1.002 LENGTHS " + json.dumps(LEN1))
    lines += ["2.000 WARMUP 48 secs=60", "62.000 WARMUP_DONE"]
    for st, ev in step_events:
        t_first = ev[0][0]
        lines.append("%.3f STEP %d" % (t_first - 9, st))
        lines.append("%.3f SETTLE %d secs=5.0" % (t_first - 9, st))
        lines.append("%.3f SENS %s ACTIVE" % (t_first - 4, ORDER1[3]))  # in the settle: ignored
        lines.append("%.3f SENS %s INACTIVE" % (t_first - 3.5, ORDER1[3]))
        for k, (t, s) in enumerate(ev):
            lines.append("%.3f SENS %s ACTIVE" % (t, s))
            if k == 0:
                lines.append("%.3f MEASURE %d from=%s" % (t + 0.001, st, s))
            lines.append("%.3f SENS %s INACTIVE" % (t + 0.3, s))
        lines.append("%.3f STEPDONE %d reason=settled n=1 mm=1 s=1 mm_s=1 relsd=0" % (ev[-1][0] + 0.01, st))
    lines += ["999.0 STOP all steps complete", "999.1 END"]
    return lines


class AnalyzeDistance(unittest.TestCase):
    def profile(self, step_events, **kw):
        runs = analyze.parse_log(distance_log(step_events, **kw), source="d.log")
        return analyze.summarize_runs(runs, LEN1)

    def test_a_distance_log_becomes_profile_rows(self):
        sm = self.profile(
            [
                (8, steady(ORDER1, ORDER1[0], 250.0, LEN1, 12, t0=100.0)),
                (16, steady(ORDER1, ORDER1[4], 500.0, LEN1, 12, t0=500.0)),
            ]
        )
        self.assertEqual(len(sm), 1)
        r8, r16 = sm[0]["rows"]
        self.assertEqual((r8["step"], r8["reason"], r8["settled"], r8["n"]), (8, "settled", True, 4))
        self.assertAlmostEqual(r8["median"], 250.0)
        self.assertAlmostEqual(r16["median"], 500.0)
        self.assertEqual(r8["travel"], "east")
        self.assertTrue(sm[0]["complete"])

    def test_a_sensor_between_step_and_settle_is_not_measured(self):
        lines = distance_log([(8, steady(ORDER1, ORDER1[0], 250.0, LEN1, 6, t0=100.0))])
        i = next(k for k, ln in enumerate(lines) if " STEP 8" in ln)
        lines.insert(i + 1, "%.3f SENS %s ACTIVE" % (91.0, ORDER1[9]))  # after STEP, before SETTLE
        run = analyze.parse_log(lines)[0]
        self.assertNotIn(ORDER1[9], [n for _, n in run["steps"][0]["events"]])
        self.assertEqual(run["steps"][0]["events"][0][1], ORDER1[0])

    def test_a_sensor_between_freeze_and_stepdone_is_not_counted(self):
        ev = steady(ORDER1, ORDER1[0], 250.0, LEN1, 6, t0=100.0)
        lines = distance_log([(8, ev)])
        lines = [
            ln.replace(
                "STEPDONE 8",
                "FREEZE 8\n%.3f SENS %s ACTIVE\n%.3f STEPDONE 8" % (ev[-1][0] + 0.005, ORDER1[8], ev[-1][0] + 0.01),
            )
            if "STEPDONE 8" in ln
            else ln
            for ln in lines
        ]
        lines = [x for ln in lines for x in ln.split("\n")]
        # the line before STEPDONE carries the FREEZE time stamp of the STEPDONE line it replaced
        run = analyze.parse_log(lines)[0]
        self.assertNotIn(ORDER1[8], [n for _, n in run["steps"][0]["events"]])
        self.assertEqual(len(run["steps"][0]["events"]), 6)

    def test_pass_logs_are_not_runs(self):
        lines = [
            "1.000 RUN loco=CSX 2121 direction=forward",
            "1.001 CFG route=loop2 mode=pass step=24 max_s=240",
            "2.000 PATH BS Switch 5,BS Scale",
            "2.001 PASS step=24 from=BS Switch 5 to=BS Scale",
            "3.000 SENS BS Switch 5 ACTIVE",
            "9.0 PASSDONE reason=passed",
            "9.1 STOP passed",
            "9.2 END",
        ]
        self.assertEqual(analyze.parse_log(lines, source="p.log"), [])

    def test_distance_mode_comes_from_the_log_even_without_its_settings(self):
        runs = analyze.parse_log(distance_log([(8, steady(ORDER1, ORDER1[0], 250.0, LEN1, 12))]))
        sm = analyze.summarize_runs(runs, LEN1, analyze.ReplaySettings(use_logged=False))
        self.assertAlmostEqual(sm[0]["rows"][0]["median"], 250.0, delta=0.1)
        self.assertEqual(sm[0]["rows"][0]["reason"], "settled")

    def test_correct_reads_the_settled_column_and_old_files_by_reason(self):
        import correct as corr

        d = Path(tempfile.mkdtemp())
        head = "loco,direction,step,median_mm_s,reason,run,run_complete,route"
        (d / "a.csv").write_text(
            head + ",settled\nL,forward,8,50,timed,1,True,loop1,True\n"
            "L,forward,16,90,settled,1,True,loop1,False\n"
            "L,forward,24,120,max,1,True,loop1,False\n"
        )
        got, skipped = corr.read_profile(d / "a.csv", "L", "forward")
        self.assertEqual(got, {8: 50.0})
        self.assertEqual(sorted(s[0] for s in skipped), [16, 24])
        (d / "b.csv").write_text(head + "\nL,forward,8,50,timed,1,True,loop1\nL,forward,16,90,max,1,True,loop1\n")
        got, _ = corr.read_profile(d / "b.csv", "L", "forward")
        self.assertEqual(got, {8: 50.0})

    def test_settle_events_are_not_measured(self):
        sm = self.profile([(8, steady(ORDER1, ORDER1[0], 250.0, LEN1, 12))])
        self.assertAlmostEqual(sm[0]["rows"][0]["median"], 250.0)  # the SENS in SETTLE was a different block

    def test_profile_csv_carries_distance_rows(self):
        sm = self.profile(
            [
                (8, steady(ORDER1, ORDER1[0], 250.0, LEN1, 12)),
                (16, steady(ORDER1, ORDER1[0], 500.0, LEN1, 12, t0=500.0)),
            ]
        )
        d = Path(tempfile.mkdtemp())
        analyze.write_outputs(analyze.latest_runs(sm), None, d, sm)
        rows = read_rows(d / "profile.csv")
        self.assertEqual(
            [(r["step"], r["median_mm_s"], r["settled"]) for r in rows],
            [("8", "250.0", "True"), ("16", "500.0", "True")],
        )

    def test_timed_step_is_used_and_max_step_is_not(self):
        ev = steady(ORDER1, ORDER1[0], 56.0, LEN1, 5)  # 26.8 s a block: 2 blocks fit in 60 s
        lines = distance_log([(8, ev)])
        sm = analyze.summarize_runs(
            analyze.parse_log([x.replace("reason=settled", "reason=timed") for x in lines]), LEN1
        )
        row = sm[0]["rows"][0]
        self.assertEqual((row["reason"], row["settled"], row["n"]), ("timed", True, 2))
        self.assertAlmostEqual(row["median"], 56.0, delta=0.01)
        d = Path(tempfile.mkdtemp())
        analyze.write_outputs(analyze.latest_runs(sm), None, d, sm)
        self.assertEqual(read_rows(d / "profile.csv")[0]["settled"], "True")
        import correct as corr

        got, skipped = corr.read_profile(d / "profile.csv", "CSX 2121", "forward")
        self.assertIn(8, got)

    def test_max_time_step_is_not_settled(self):
        ev = steady(ORDER1, ORDER1[0], 15.0, LEN1, 5)  # 100 s a block: the 60 s run out first
        lines = distance_log([(8, ev)])
        lines = [x.replace("reason=settled", "reason=max") for x in lines]
        sm = analyze.summarize_runs(analyze.parse_log(lines), LEN1)
        row = sm[0]["rows"][0]
        self.assertEqual((row["reason"], row["settled"], row["n"]), ("max", False, 0))

    def test_replay_matches_the_runner_rule_for_a_spread_step(self):
        ev = steady(ORDER1, ORDER1[0], 250.0, LEN1, 3)
        t = ev[-1][0]
        for k, dt in enumerate((7.5, 6.0, 6.0, 6.0, 6.0, 6.0)):  # one slow block, then steady
            t += dt
            ev.append((t, ORDER1[(3 + k) % len(ORDER1)]))
        blocks, why, rsd, extra = analyze.replay_distance(ev, ORDER1, LEN1, analyze.DistanceRule(6000.0, 2, 60.0, 0.03))
        self.assertTrue(extra)
        self.assertEqual(why, "settled")
        self.assertGreaterEqual(sum(b[1] for b in blocks), 12000.0)

    def test_block_events_do_not_drop_distance_events(self):
        runs = analyze.parse_log(distance_log([(8, steady(ORDER1, ORDER1[0], 250.0, LEN1, 20))]))
        self.assertEqual(runs[0]["cfg"]["mode"], "distance")
        self.assertEqual(runs[0]["cfg"]["target_mm"], 6000.0)
        self.assertEqual(runs[0]["cfg"]["max_s"], 60.0)


def pass_log(
    step, v, order, start_t=1000.0, direction="forward", reverse=False, frm="BS Switch 5", to="BS Switch 15", lens=None
):
    """A pass log with constant speed v over the route: sensor entry times from true lengths."""
    lens = lens or dict.fromkeys(order, 1000.0)
    seq = order if not reverse else list(reversed(order))
    i0 = seq.index(frm) - 1 if not reverse else seq.index(frm) - 1
    lines = [
        "%.3f RUN loco=CSX 2121 direction=%s" % (start_t - 5, direction),
        "%.3f PASS step=%d from=%s to=%s" % (start_t - 1, step, frm, to),
    ]
    t = start_t
    i = i0
    while True:
        i = (i + 1) % len(seq)
        s = seq[i]
        lines.append("%.3f SENS %s ACTIVE" % (t, s))
        lines.append("%.3f SENS %s INACTIVE" % (t + 2, s))
        t += lens[s] / v
        if s == lr.next_after(order, frm, to) and not reverse:
            break
        if reverse and s == seq[(seq.index(to) + 1) % len(seq)]:
            break
    lines.append("%.3f PASSDONE reason=passed" % t)
    return lines


class Locate(unittest.TestCase):
    ORDER2 = analyze.route_order("loop2")
    PINS = LOOP2.turnouts

    def lens(self, sw7=900.0, sw13=700.0):
        """True section lengths: Switch 5 and 15 are 600 mm sections centred on their pins; Scale and
        Barn make up the rest of the stretch. Sections are laid end to end from Switch 5's entry."""
        return {
            "BS Switch 5": 600.0,
            "BS Scale": 1500.0,
            "BS Switch 7": sw7,
            "BS Barn": 1000.0,
            "BS Switch 13": sw13,
            "BS Switch 15": 600.0,
            "BS S-R": 2000.0,
        }

    def events(self, v, lens):
        order = self.ORDER2
        pos = {}
        t = 0.0
        for s in order[:7]:
            pos[s] = t
            t += lens[s] / v
        return [(1000.0 + pos[s], s) for s in order[:7]]

    def test_centres_land_where_they_physically_are(self):
        lens = self.lens()
        # pin the geometry: centre of Switch 5 at 140, so entry at 140 - 300 and Switch 15's centre at its pin
        # gives a speed; make the lengths agree so the true answer is known
        edge = {}
        x = self.PINS["Switch 5"] - 300.0
        for s in self.ORDER2[:7]:
            edge[s] = x
            x += lens[s]
        pin15 = edge["BS Switch 15"] + 300.0
        pins = dict(self.PINS, **{"Switch 15": pin15})
        ev = self.events(120.0, lens)
        got = ibl.pass_centres(ev, "loop2", pins)
        self.assertAlmostEqual(got["speed"], 120.0, places=3)
        for t, s in (("Switch 7", "BS Switch 7"), ("Switch 13", "BS Switch 13")):
            self.assertAlmostEqual(got[t][0], edge[s] + lens[s] / 2, places=2)
            self.assertAlmostEqual(got[t][1], pin15 - (edge[s] + lens[s] / 2), places=2)

    def test_speed_cancels_out(self):
        lens = self.lens()
        a = ibl.pass_centres(self.events(60.0, lens), "loop2", self.PINS)
        b = ibl.pass_centres(self.events(240.0, lens), "loop2", self.PINS)
        for t in ("Switch 7", "Switch 13"):
            self.assertAlmostEqual(a[t][0], b[t][0], places=3)

    def test_the_other_direction_of_travel_works(self):
        lens = self.lens()
        order = self.ORDER2[:7]
        v = 100.0
        t, ev = 1000.0, []
        for s in list(reversed(order)) + ["BS Brick-Plane"]:  # S-R first, Switch 5 last, then the block behind it
            ev.append((t, s))
            t += lens.get(s, 1000.0) / v
        path = lr.path_between(self.ORDER2, "BS Switch 15", "BS Switch 5")
        got = ibl.pass_centres(ev, "loop2", self.PINS, frm="BS Switch 15", to="BS Switch 5", path=path)
        self.assertGreater(got["speed"], 0)
        self.assertTrue(0 < got["Switch 13"][0] < self.PINS["Switch 15"])
        fwd = ibl.pass_centres(self.events(100.0, lens), "loop2", self.PINS)
        self.assertGreater(fwd["Switch 13"][0], fwd["Switch 7"][0])

    def test_pass_that_does_not_follow_its_logged_path_is_refused(self):
        ev = self.events(100.0, self.lens())
        path = lr.path_between(self.ORDER2, "BS Switch 5", "BS Switch 15")
        swapped = [ev[0], ev[2], ev[1]] + ev[3:]  # Switch 7 lit before Scale
        swapped = [(ev[k][0], s) for k, (_, s) in enumerate(swapped)]
        with self.assertRaisesRegex(ValueError, "logged PATH"):
            ibl.pass_centres(swapped, "loop2", self.PINS, path=path)
        ibl.pass_centres(ev, "loop2", self.PINS, path=path)  # the real order is fine

    def test_pins_must_be_pins_of_the_route(self):
        with self.assertRaisesRegex(ValueError, "pins are"):
            ibl.pass_centres(self.events(100.0, self.lens()), "loop2", self.PINS, frm="BS Scale", to="BS Switch 15")

    def test_pass_that_misses_a_pin_is_refused(self):
        ev = [(1.0, "BS Scale"), (2.0, "BS Switch 7")]
        with self.assertRaises(ValueError):
            ibl.pass_centres(ev, "loop2", self.PINS)

    def test_two_logs_report_both_passes_and_their_difference(self):
        d = Path(tempfile.mkdtemp())
        lens = self.lens()
        lens2 = self.lens(sw7=950.0)
        for name, ls, v in (("a.log", lens, 80.0), ("b.log", lens2, 160.0)):
            ev = self.events(v, ls)
            lines = ["1.0 RUN loco=CSX 2121 direction=forward", "2.0 PASS step=24 from=BS Switch 5 to=BS Switch 15"]
            lines += ["%.3f SENS %s ACTIVE" % (t, s) for t, s in ev]
            lines.append("%.3f PASSDONE reason=passed" % (ev[-1][0] + 1))
            (d / name).write_text("\n".join(lines) + "\n")
        out = io.StringIO()
        argv = [
            "infer_block_lengths.py",
            "--route",
            "loop2",
            "--locate",
            "--pass-log",
            str(d / "a.log"),
            str(d / "b.log"),
        ]
        with (
            redirect_stdout(out),
            mock.patch.object(sys, "argv", argv),
            mock.patch.object(ibl.plan_routes, "plan_routes", return_value=lengths_fixture.PLAN_ROUTES),
        ):
            ibl.main()  # the fixture's 5.3c values: CI has no plan file
        text = out.getvalue()
        self.assertIn("pass 1:", text)
        self.assertIn("pass 2:", text)
        self.assertIn("OS Switch 7 centre", text)
        self.assertIn("OS Switch 13 centre", text)
        self.assertRegex(text, r"locate: OS Switch 13 centre \d+ mm from Switch 5's points, -?\d+ mm before")
        self.assertIn("passes differ by", text)

    def test_parse_pass_log(self):
        lines = pass_log(24, 100.0, self.ORDER2)
        got = analyze.parse_pass_log(lines, "p.log")
        self.assertEqual(len(got), 1)
        p = got[0]
        self.assertEqual(
            (p["loco"], p["direction"], p["step"], p["frm"], p["to"], p["reason"]),
            ("CSX 2121", "forward", 24, "BS Switch 5", "BS Switch 15", "passed"),
        )
        self.assertEqual([n for _, n in p["events"]][0], "BS Switch 5")
        self.assertEqual(p["events"][-1][1], "BS S-R")


if __name__ == "__main__":
    unittest.main()
