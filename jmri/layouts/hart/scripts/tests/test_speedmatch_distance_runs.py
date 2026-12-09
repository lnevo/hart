"""Speed-match runners as Python 3 on a virtual clock (docs/jmri/speedmatching/RUNBOOK.md)."""

from __future__ import annotations

import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from test_speedmatch import analyze, lr, make_job
from lengths_fixture import LOOP2
from speedmatch_distance_fixture import ORDER1, loop_csv
from test_speedmatch_distance import FakeLayout

import hartlib.root

hartlib.root.use("jmri/layouts/hart/scripts")
import infer_block_lengths as ibl  # noqa: E402


class SimulatedRuns(unittest.TestCase):
    """The runners as Python 3 on a virtual clock: log order, tags, the stop, the guard."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.csv = self.tmp / "bl.csv"
        loop_csv(self.csv, analyze.LOOP)
        self.len = dict.fromkeys(ORDER1, 1500.0)

    def job(self, *args):
        out = self.tmp / "job.py"
        log = self.tmp / "run.log"
        with redirect_stdout(io.StringIO()):
            extra = ["--lengths", str(self.csv)] if args[0] == "steps" else []
            make_job.main(list(args) + ["--out", str(out), "--log", str(log)] + extra)
        return out.read_text(), log

    def lines(self, log):
        return [ln.split(" ", 1) for ln in log.read_text().splitlines()]

    def msgs(self, log):
        return [m for _, m in self.lines(log)]

    def dist(self, *extra):
        return self.job("steps", "--loco", "CSX 2121", "--direction", "forward", "--mode", "distance", *extra)

    def test_distance_pass_end_to_end(self):
        text, log = self.dist("--guard", "none", "--steps", "8,24,48", "--warm-s", "5", "--warm-step", "24")
        sim = FakeLayout(ORDER1, self.len, 2)
        sim.run(text, self.tmp)
        msgs = self.msgs(log)
        for ln in self.lines(log):
            self.assertRegex(ln[0], r"^\d+\.\d{3}$")
        self.assertIn("RUN loco=CSX 2121 direction=forward", msgs)
        cfg = [m for m in msgs if m.startswith("CFG ")][0]
        self.assertIn(
            "mode=distance steps=8,24,48 target_mm=6000 min_blocks=2 max_s=60 rel=0.03 warm_s=5 "
            "warm_step=24 cv3=26 cv4=24 mid=BS_Switch_23a",
            cfg,
        )
        self.assertTrue(any(m.startswith("LENGTHS ") for m in msgs))
        self.assertIn("WARMUP 24 secs=5", msgs)
        self.assertIn("WARMUP_DONE", msgs)
        for st in (8, 24, 48):
            i = msgs.index("STEP %d" % st)
            self.assertTrue(msgs[i + 1].startswith("SETTLE %d secs=" % st), msgs[i + 1])
            order = [m.split(" ", 1)[0] for m in msgs[i + 2 :] if not m.startswith("SENS")]
            self.assertEqual(order[0], "MEASURE")
            self.assertIn("BLOCK", order)
            self.assertIn("STEPDONE", order)
        done = {int(m.split()[1]): m for m in msgs if m.startswith("STEPDONE ")}
        self.assertIn("reason=settled", done[48])  # 10 mm/s per step: 480 mm/s
        self.assertAlmostEqual(float(re.search(r"mm_s=([\d.]+)", done[48]).group(1)), 480.0, places=0)
        self.assertIn("reason=settled", done[24])
        self.assertIn("reason=timed", done[8])  # 80 mm/s: 6000 mm would take 75 s, but 3 steady blocks fit in 60 s
        blocks = [m for m in msgs if m.startswith("BLOCK 48 ")]
        self.assertGreaterEqual(len(blocks), 2)
        self.assertRegex(blocks[0], r"^BLOCK 48 block=BS_[A-Za-z0-9_-]+ mm=1500\.0 dt=\d+\.\d\d mm_s=\d+\.\d$")
        self.assertEqual(sim.speeds[-1], 0.0)  # stopped with its own throttle
        self.assertIn("STOP all steps complete", msgs)
        self.assertEqual(msgs[-1], "END")
        self.assertFalse((self.tmp / "speedrun.active").exists())

    def test_measuring_starts_at_the_first_sensor_after_the_settle_time(self):
        text, log = self.dist("--guard", "none", "--steps", "48", "--warm-s", "0")
        FakeLayout(ORDER1, self.len, 2).run(text, self.tmp)
        lines = self.lines(log)
        t = {m.split(" ")[0]: float(ts) for ts, m in lines if m.split(" ")[0] in ("STEP", "SETTLE", "MEASURE")}
        settle = float(re.search(r"secs=([\d.]+)", [m for _, m in lines if m.startswith("SETTLE")][0]).group(1))
        self.assertAlmostEqual(settle, lr.settle_time(26, 24, 0, 48), places=1)
        self.assertGreaterEqual(t["MEASURE"] - t["STEP"], settle - 0.01)
        during = [m for ts, m in lines if m.startswith("SENS") and t["STEP"] < float(ts) < t["MEASURE"]]
        self.assertTrue(during)  # lit during the settle: logged, not measured

    def test_a_guard_sensor_ends_the_run_with_speed_zero(self):
        text, log = self.dist("--guard", "BS Guard", "--steps", "8", "--warm-s", "0")
        sim = FakeLayout(ORDER1, self.len, 2, extra_sensors=["BS Guard"])
        sim.after.append((sim.now + 40.0, lambda: sim.set_state("BS Guard", 2)))
        sim.run(text, self.tmp)
        msgs = self.msgs(log)
        self.assertIn("STOP guard BS Guard", msgs)
        self.assertEqual(sim.speeds[-1], 0.0)
        self.assertEqual(msgs[-1], "END")
        self.assertNotIn("STOP all steps complete", msgs)

    def test_a_guard_already_lit_stops_before_the_loco_moves(self):
        text, log = self.dist("--guard", "BS Guard", "--steps", "48", "--warm-s", "0")
        sim = FakeLayout(ORDER1, self.len, 2, extra_sensors=["BS Guard"])
        sim.sensors["BS Guard"].state = 2
        sim.run(text, self.tmp)
        self.assertEqual(sim.speeds, [])
        self.assertIn("STOP guard already ACTIVE: BS Guard", self.msgs(log))

    def test_the_kill_flag_ends_the_run(self):
        text, log = self.job(
            "steps",
            "--loco",
            "CSX 2121",
            "--direction",
            "reverse",
            "--mode",
            "distance",
            "--guard",
            "none",
            "--steps",
            "8",
            "--warm-s",
            "0",
        )
        sim = FakeLayout(ORDER1, self.len, 6)
        sim.after.append((sim.now + 30.0, lambda: (self.tmp / "speedrun.kill").write_text("")))
        sim.run(text, self.tmp)
        msgs = self.msgs(log)
        self.assertIn("STOP killed", msgs)
        self.assertEqual(sim.speeds[-1], 0.0)
        self.assertIn("RUN loco=CSX 2121 direction=reverse", msgs)

    def test_direction_is_set_again_when_the_train_node_overwrites_it(self):
        text, log = self.job(
            "steps",
            "--loco",
            "CSX 2121",
            "--direction",
            "reverse",
            "--mode",
            "distance",
            "--guard",
            "none",
            "--steps",
            "8",
            "--warm-s",
            "0",
        )
        sim = FakeLayout(ORDER1, self.len, 6)
        sim.ignore_dir = 1
        sim.after.append((sim.now + 40.0, lambda: (self.tmp / "speedrun.kill").write_text("")))
        sim.run(text, self.tmp)
        msgs = self.msgs(log)
        self.assertIn("DIR reverse lost, try 1", msgs)
        self.assertIn("DIR reverse held", msgs)
        self.assertFalse(sim.forward)
        # no speed is sent before the direction holds
        self.assertLess(msgs.index("DIR reverse held"), msgs.index("STEP 8"))

    def test_a_direction_that_never_holds_ends_the_run_before_any_speed(self):
        text, log = self.job(
            "steps",
            "--loco",
            "CSX 2121",
            "--direction",
            "reverse",
            "--mode",
            "distance",
            "--guard",
            "none",
            "--steps",
            "8",
            "--warm-s",
            "0",
        )
        sim = FakeLayout(ORDER1, self.len, 6)
        sim.ignore_dir = 99
        sim.run(text, self.tmp)
        msgs = self.msgs(log)
        self.assertIn("STOP direction reverse did not hold", msgs)
        self.assertEqual([x for x in sim.speeds if x > 0], [])
        self.assertIn("F0 not switched off", msgs)

    def test_a_stalled_loco_ends_the_run(self):
        text, log = self.dist("--guard", "none", "--steps", "48", "--warm-s", "0", "--stall", "20")
        sim = FakeLayout(ORDER1, self.len, 2)
        sim.SPEED_PER_STEP = 0.0
        sim.run(text, self.tmp)
        msgs = self.msgs(log)
        self.assertTrue(any(m.startswith("STEPDONE 48 reason=stalled n=0") for m in msgs), msgs[-8:])
        self.assertTrue(any(m.startswith("STOP stall") for m in msgs))
        self.assertEqual(sim.speeds[-1], 0.0)

    def test_a_distance_log_replays_into_the_same_speed(self):
        text, log = self.dist("--guard", "none", "--steps", "24,48", "--warm-s", "0")
        FakeLayout(ORDER1, self.len, 2).run(text, self.tmp)
        runs = analyze.parse_log(log.read_text().splitlines(), source="run.log")
        sm = analyze.summarize_runs(runs, self.len)
        rows = {r["step"]: r for r in sm[0]["rows"]}
        self.assertAlmostEqual(rows[24]["median"], 240.0, delta=1.0)
        self.assertAlmostEqual(rows[48]["median"], 480.0, delta=2.0)
        self.assertTrue(rows[48]["settled"])
        self.assertTrue(sm[0]["complete"])

    def pass_job(self, *extra):
        loop_csv(self.csv, analyze.LOOP2)
        return self.job(
            "pass",
            "--loco",
            "CSX 2121",
            "--direction",
            "forward",
            "--step",
            "24",
            "--from",
            "BS Switch 5",
            "--to",
            "BS Switch 15",
            "--route",
            "loop2",
            "--guard",
            "none",
            *extra,
        )

    def test_pass_job_stops_one_block_after_the_target(self):
        order = analyze.route_order("loop2")
        text, log = self.pass_job()
        sim = FakeLayout(order, dict.fromkeys(order, 1500.0), order.index("BS Switch 5") - 1)
        sim.run(text, self.tmp)
        msgs = self.msgs(log)
        self.assertIn("PASS step=24 from=BS Switch 5 to=BS Switch 15", msgs)
        self.assertIn("PASSDONE reason=passed", msgs)
        lit = [m for m in msgs if m.startswith("SENS") and m.endswith(" ACTIVE")]
        self.assertEqual(lit[-1], "SENS BS S-R ACTIVE")
        self.assertIn("SENS BS Switch 15 ACTIVE", lit)
        self.assertEqual(sim.speeds[-1], 0.0)
        self.assertEqual(msgs[-1], "END")
        self.assertLess(msgs.index("PASSDONE reason=passed"), msgs.index("STOP passed"))
        got = analyze.parse_pass_log(log.read_text().splitlines(), "p.log")
        self.assertEqual(got[0]["reason"], "passed")
        res = ibl.pass_centres(got[0]["events"], "loop2", LOOP2.turnouts)
        self.assertGreater(res["speed"], 0)

    def test_pass_job_stops_at_once_when_the_loco_goes_the_wrong_way(self):
        order = analyze.route_order("loop2")
        text, log = self.pass_job()
        text = text.replace("P_FWD = True", "P_FWD = False")  # runs against the route order
        i = order.index("BS Switch 5")
        sim = FakeLayout(order, dict.fromkeys(order, 1500.0), i)
        sim.sensors["BS Switch 5"].state = 2  # starts inside FROM
        sim.run(text, self.tmp)
        msgs = self.msgs(log)
        self.assertTrue(any(m.startswith("PATH BS Switch 5,BS Scale,") for m in msgs))
        self.assertIn("PASSDONE reason=wrong_way", msgs)
        self.assertIn("STOP wrong way", msgs)
        lit = [m for m in msgs if m.startswith("SENS") and m.endswith(" ACTIVE")]
        self.assertEqual(lit, ["SENS BS Brick-Plane ACTIVE"])  # stopped at the first wrong sensor
        self.assertEqual(sim.speeds[-1], 0.0)

    def test_pass_job_is_cut_off_by_the_time_limit(self):
        order = analyze.route_order("loop2")
        text, log = self.pass_job("--max-s", "10")
        sim = FakeLayout(order, dict.fromkeys(order, 1500.0), 0)
        sim.run(text, self.tmp)
        self.assertIn("PASSDONE reason=max", self.msgs(log))
        self.assertEqual(sim.speeds[-1], 0.0)


if __name__ == "__main__":
    unittest.main()
