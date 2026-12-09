"""Speed-match distance mode and the pass job: the pure logic (settle time, block readings, the
step end rule), the jobs make_job.py builds and the log tags the runners emit (the contract in
docs/jmri/speedmatching/RUNBOOK.md). The analysis replay: test_speedmatch_distance_analysis.py; the
runners on a virtual clock: test_speedmatch_distance_runs.py. Nothing here touches hardware, MQTT or the network."""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

from test_speedmatch import SM, analyze, lr, make_job, mover
from speedmatch_distance_fixture import LEN1, ORDER1, steady

import hartlib.root

hartlib.root.use("jmri/layouts/hart/scripts")
RUNBOOK = hartlib.root.REPO_ROOT / "docs/jmri/speedmatching/RUNBOOK.md"


class Settle(unittest.TestCase):
    def test_formula(self):
        self.assertAlmostEqual(lr.settle_time(26, 24, 0, 126), 0.896 * 26 + 2)
        self.assertAlmostEqual(lr.settle_time(26, 24, 48, 8), 0.896 * 24 * 40 / 126.0 + 2)
        self.assertAlmostEqual(lr.settle_time(26, 24, 48, 48), 2.0)

    def test_up_uses_cv3_down_uses_cv4(self):
        self.assertGreater(lr.settle_time(40, 10, 10, 50), lr.settle_time(40, 10, 50, 10))

    def test_defaults_are_the_locos_roster_values(self):
        self.assertEqual((lr.DIST_CV3, lr.DIST_CV4), (26, 24))


class Aggregate(unittest.TestCase):
    def test_speed_is_total_distance_over_total_time(self):
        n, mm, s, v, rsd = lr.aggregate([(1000.0, 4.0), (2000.0, 10.0)])
        self.assertEqual((n, mm, s), (2, 3000.0, 14.0))
        self.assertAlmostEqual(v, 3000.0 / 14.0)  # not the mean of 250 and 200
        self.assertGreater(rsd, 0)

    def test_empty_and_single(self):
        self.assertEqual(lr.aggregate([]), (0, 0.0, 0.0, 0.0, 0.0))
        self.assertEqual(lr.aggregate([(100.0, 2.0)])[4], 0.0)


class Blocks(unittest.TestCase):
    """SpanReader in steady mode, one block at a time: what the distance runner reads."""

    def reader(self, lengths=LEN1):
        r = lr.SpanReader(ORDER1, lengths, 0, True)
        r.restart(1)
        return r

    def feed(self, reader, events):
        return [reader.feed(t, s) for t, s in events]

    def test_each_block_is_entry_to_entry_in_travel_order(self):
        got = self.feed(self.reader(), steady(ORDER1, ORDER1[2], 250.0, LEN1, 4))
        self.assertIsNone(got[0])
        self.assertEqual([g[4] for g in got[1:]], ORDER1[2:5])
        for g in got[1:]:
            self.assertAlmostEqual(g[0], 250.0)
            self.assertEqual((g[2], g[3]), (1500.0, 1))

    def test_the_other_way_round_counts_too(self):
        got = self.feed(self.reader(), steady(ORDER1, ORDER1[5], 250.0, LEN1, 3, step=-1))
        self.assertEqual([g[4] for g in got[1:]], [ORDER1[5], ORDER1[4]])

    def test_a_missed_sensor_restarts_the_chain(self):
        ev = steady(ORDER1, ORDER1[0], 250.0, LEN1, 5)
        del ev[2]  # block 2 never lit: the 1 -> 3 gap is not a block
        got = self.feed(self.reader(), ev)
        self.assertEqual([g and g[4] for g in got], [None, ORDER1[0], None, ORDER1[3]])

    def test_a_turn_back_restarts_the_chain(self):
        r = self.reader()
        got = self.feed(r, [(0.0, ORDER1[3]), (6.0, ORDER1[4]), (12.0, ORDER1[3]), (18.0, ORDER1[2])])
        self.assertEqual([g and g[4] for g in got], [None, ORDER1[3], None, ORDER1[3]])

    def test_untrusted_length_and_off_route_events_are_skipped(self):
        lens = dict(LEN1)
        lens[ORDER1[1]] = None
        ev = steady(ORDER1, ORDER1[0], 250.0, LEN1, 4)
        ev.insert(2, (ev[1][0] + 0.5, "BS Somewhere Else"))
        got = self.feed(self.reader(lens), ev)
        self.assertEqual([g[4] for g in got if g], [ORDER1[0], ORDER1[2]])

    def test_a_retrigger_is_ignored(self):
        r = self.reader()
        self.assertIsNone(r.feed(1.0, ORDER1[0]))
        self.assertIsNone(r.feed(1.5, ORDER1[0]))
        self.assertEqual(r.feed(7.0, ORDER1[1])[1], 6.0)

    def test_there_is_one_reader_class(self):
        self.assertFalse(hasattr(lr, "BlockReader"))


class EndRule(unittest.TestCase):
    def run_rule(self, blocks, **kw):
        st = lr.DistanceStep(**kw)
        t = 0.0
        for mm, dt in blocks:
            t += dt
            st.add(mm, dt)
            done, why = st.check(t)
            if done:
                return st, why, t
        return st, "", t

    def test_target_distance_and_min_blocks(self):
        st, why, t = self.run_rule([(1500.0, 6.0)] * 6)
        self.assertEqual((why, len(st.blocks)), ("settled", 4))

    def test_one_long_block_is_not_enough_for_min_blocks(self):
        st, why, _ = self.run_rule([(7000.0, 20.0), (700.0, 2.0)])
        self.assertEqual((why, len(st.blocks)), ("settled", 2))

    def test_time_runs_out(self):
        st = lr.DistanceStep(max_s=60.0)
        st.add(500.0, 20.0)
        self.assertEqual(st.check(59.0), (False, ""))
        self.assertEqual(st.check(60.0), (True, "max"))

    def test_time_limit_with_enough_steady_blocks_is_timed_and_valid(self):
        st = lr.DistanceStep()  # step 8 at 56 mm/s: 2 blocks of 1500 mm in 53.6 s, none more by 60 s
        st.add(1500.0, 26.8)
        st.add(1500.0, 26.8)
        self.assertEqual(st.check(60.0), (True, "timed"))
        self.assertTrue(lr.is_valid_reason("timed"))

    def test_time_limit_with_one_block_or_high_spread_is_max_and_not_valid(self):
        one = lr.DistanceStep()
        one.add(1500.0, 26.8)
        self.assertEqual(one.check(60.0), (True, "max"))
        wide = lr.DistanceStep()
        wide.add(1500.0, 20.0)
        wide.add(1500.0, 30.0)
        self.assertEqual(wide.check(60.0), (True, "max"))
        self.assertFalse(lr.is_valid_reason("max"))
        self.assertFalse(lr.is_valid_reason("stalled"))

    def test_spread_earns_one_more_reading_when_time_allows(self):
        blocks = [(1500.0, 5.0), (1500.0, 7.5), (1500.0, 6.0), (1500.0, 6.0)]
        st, why, t = self.run_rule(blocks + [(1500.0, 6.0)] * 6)
        self.assertTrue(st.extra)
        self.assertEqual(why, "settled")
        self.assertGreaterEqual(sum(b[0] for b in st.blocks), 12000.0)  # twice the target
        self.assertLess(len(st.blocks), 10)

    def test_extra_flag_is_raised_once_for_the_log(self):
        st = lr.DistanceStep()
        for dt in (5.0, 7.5, 6.0, 6.0):
            st.add(1500.0, dt)
        self.assertEqual(st.check(24.5), (False, ""))
        self.assertTrue(st.extra_new)
        st.extra_new = False
        self.assertEqual(st.check(24.6), (False, ""))
        self.assertFalse(st.extra_new)

    def test_no_extra_reading_when_time_does_not_allow(self):
        st = lr.DistanceStep(max_s=40.0)
        for dt in (5.0, 7.5, 6.0, 6.0):
            st.add(1500.0, dt)
        self.assertEqual(st.check(24.5), (True, "settled"))
        self.assertFalse(st.extra)

    def test_steady_speed_takes_no_extra_reading(self):
        st, why, _ = self.run_rule([(1500.0, 6.0)] * 5)
        self.assertEqual((why, st.extra), ("settled", False))

    def test_next_after_goes_the_way_to_the_target(self):
        o = analyze.route_order("loop2")
        self.assertEqual(lr.next_after(o, "BS Switch 5", "BS Switch 15"), "BS S-R")
        self.assertEqual(lr.next_after(o, "BS Switch 15", "BS Switch 5"), "BS Brick-Plane")


class Jobs(unittest.TestCase):
    def build(self, *args):
        d = Path(tempfile.mkdtemp())
        out = d / "job.py"
        make_job.main(list(args) + ["--out", str(out)])
        return out.read_text()

    def setting(self, text, name):
        return re.search(r"^%s = (.*)$" % name, text, re.M).group(1)

    def test_distance_defaults(self):
        t = self.build(
            "steps", "--loco", "CSX 2121", "--direction", "forward", "--mode", "distance", "--guard", "default"
        )
        self.assertEqual(self.setting(t, "STEPS_LIST"), "[8, 16, 24, 32, 48, 64, 96, 126]")
        for k, v in dict(
            WARM_S="60.0",
            WARM_STEP="48",
            TARGET_MM="6000.0",
            MIN_BLOCKS="2",
            MAX_S="60.0",
            REL="0.03",
            CV3="26",
            CV4="24",
        ).items():
            self.assertEqual(self.setting(t, k), v, k)
        self.assertIn("class DistanceStep", t)
        self.assertIn("def settle_time", t)
        self.assertNotIn("WARM_LAPS", t)
        self.assertLess(t.index("P_FWD = True"), t.index("class SL("))

    def test_warm_step_is_checked_only_when_a_warm_up_runs(self):
        base = [
            "steps",
            "--loco",
            "CSX 2121",
            "--direction",
            "forward",
            "--mode",
            "distance",
            "--guard",
            "none",
            "--warm-step",
            "0",
        ]
        self.build(*base, "--warm-s", "0")
        with self.assertRaises(SystemExit):
            self.build(*base, "--warm-s", "30")

    def test_path_between_takes_the_shorter_way(self):
        o = analyze.route_order("loop2")
        self.assertEqual(
            lr.path_between(o, "BS Switch 5", "BS Barn"), ["BS Switch 5", "BS Scale", "BS Switch 7", "BS Barn"]
        )
        self.assertEqual(
            lr.path_between(o, "BS Switch 15", "BS Switch 7"),
            ["BS Switch 15", "BS Switch 13", "BS Barn", "BS Switch 7"],
        )

    def test_distance_overrides_and_validation(self):
        t = self.build(
            "steps",
            "--loco",
            "CSX 2738",
            "--direction",
            "reverse",
            "--mode",
            "distance",
            "--guard",
            "none",
            "--steps",
            "24,48",
            "--warm-s",
            "0",
            "--target-mm",
            "4000",
            "--min-blocks",
            "3",
            "--max-s",
            "30",
            "--rel",
            "0.05",
            "--cv3",
            "10",
            "--cv4",
            "12",
            "--route",
            "loop2",
        )
        self.assertEqual(self.setting(t, "STEPS_LIST"), "[24, 48]")
        self.assertEqual(self.setting(t, "WARM_S"), "0.0")
        self.assertEqual(self.setting(t, "TARGET_MM"), "4000.0")
        self.assertEqual(self.setting(t, "ROUTE"), "'loop2'")
        self.assertEqual((self.setting(t, "CV3"), self.setting(t, "CV4")), ("10", "12"))
        with self.assertRaises(SystemExit):
            self.build(
                "steps",
                "--loco",
                "CSX 2738",
                "--direction",
                "reverse",
                "--mode",
                "distance",
                "--guard",
                "none",
                "--steps",
                "0,8",
            )
        with self.assertRaises(SystemExit):
            self.build(
                "steps",
                "--loco",
                "CSX 2738",
                "--direction",
                "reverse",
                "--mode",
                "distance",
                "--guard",
                "none",
                "--steps",
                "8,127",
            )

    def test_laps_mode_is_still_the_default(self):
        t = self.build("steps", "--loco", "CSX 2121", "--direction", "forward", "--guard", "none")
        self.assertIn("STEPS_LIST = [2, 4, 6, 8, 12, 16, 24, 32, 48, 64, 80, 96, 112, 126, 126]", t)
        self.assertIn("WARM_LAPS = 3", t)
        self.assertIn("WARM_STEP = 64", t)
        self.assertIn("STOP_REL = 0.02", t)
        self.assertNotRegex(t, r"(?m)^TARGET_MM = ")

    def test_pass_job(self):
        t = self.build(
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
            "default",
        )
        self.assertEqual(self.setting(t, "FROM_S"), "'BS Switch 5'")
        self.assertEqual(self.setting(t, "TO_S"), "'BS Switch 15'")
        self.assertEqual(self.setting(t, "AFTER_S"), "'BS S-R'")  # one more block
        self.assertEqual(
            eval(self.setting(t, "PATH")),
            ["BS Switch 5", "BS Scale", "BS Switch 7", "BS Barn", "BS Switch 13", "BS Switch 15"],
        )
        self.assertEqual(self.setting(t, "P_STEP"), "24")
        self.assertNotIn("'BS Switch 5'", self.setting(t, "GUARD"))
        self.assertLess(t.index("P_FWD = True"), t.index("class SL("))

    def test_pass_job_refuses_bad_sensors(self):
        base = ["pass", "--loco", "CSX 2121", "--direction", "forward", "--step", "24", "--route", "loop2"]
        for frm, to, guard in [
            ("BS Switch 5", "BS Nowhere", "none"),
            ("BS Switch 5", "BS Switch 5", "none"),
            ("BS Switch 5", "BS Switch 15", "BS S-R"),
        ]:
            with self.assertRaises(SystemExit, msg=(frm, to)):
                self.build(*base, "--from", frm, "--to", to, "--guard", guard)


class RunnerSource(unittest.TestCase):
    """The log contract: every tag in RUNBOOK.md ("Log lines") is emitted by a runner."""

    def tags(self, src):
        return set(re.findall(r'L\("([A-Z_]+)', src))

    def test_distance_runner_emits_every_tag(self):
        src = mover("distance_runner.py")
        want = {
            "RUN",
            "CFG",
            "LENGTHS",
            "WARMUP",
            "WARMUP_DONE",
            "STEP",
            "SETTLE",
            "MEASURE",
            "SENS",
            "BLOCK",
            "FREEZE",
            "STEPDONE",
            "EXTRA",
            "STOP",
            "END",
        }
        self.assertEqual(want - self.tags(src), set())

    def test_pass_runner_emits_every_tag(self):
        src = mover("pass_runner.py")
        want = {"RUN", "CFG", "PATH", "PASS", "SENS", "PASSDONE", "STOP", "END"}
        self.assertEqual(want - self.tags(src), set())

    def test_the_runbook_states_the_contract(self):
        text = RUNBOOK.read_text()
        self.assertIn("## Log lines", text)
        for tag in (
            "RUN loco=",
            "CFG route=",
            "mode=distance",
            "LENGTHS ",
            "WARMUP ",
            "WARMUP_DONE",
            "STEP ",
            "SETTLE ",
            "MEASURE ",
            "SENS ",
            "BLOCK ",
            "FREEZE ",
            "STEPDONE ",
            "PATH ",
            "PASS step=",
            "PASSDONE reason=",
            "STOP ",
            "END",
        ):
            self.assertIn(tag, text, tag)

    def test_cfg_line_has_the_contract_keys_in_order(self):
        src = (SM / "jython" / "distance_runner.py").read_text()
        cfg = re.search(r'L\("(CFG route=.*?)" %', src, re.S).group(1)
        keys = re.findall(r"(\w+)=", cfg)
        self.assertEqual(
            keys,
            [
                "route",
                "mode",
                "steps",
                "target_mm",
                "min_blocks",
                "max_s",
                "rel",
                "warm_s",
                "warm_step",
                "cv3",
                "cv4",
                "mid",
            ],
        )

    def test_no_runner_keeps_its_own_listener_or_waits(self):
        kit = (SM / "jython" / "jobkit.py").read_text()
        for name in ("class SL(", "def wait(", "def pause("):
            self.assertEqual(kit.count(name), 1, name)
            for runner in ("step_runner.py", "distance_runner.py", "pass_runner.py"):
                self.assertNotIn(name, (SM / "jython" / runner).read_text(), (runner, name))

    def test_both_stop_with_their_own_throttle_only(self):
        for name in ("distance_runner.py", "pass_runner.py"):
            src = mover(name)
            for bad in [
                "emergencyStop",
                "setPower",
                "PowerManager",
                "setCommandedState",
                "THROWN",
                "TurnoutManager",
                "sendMessage",
                "publish",
                "readCV",
                "writeCV",
                "Programmer",
            ]:
                self.assertNotIn(bad, src, (name, bad))
            self.assertIn("setSpeedSetting(0.0)", src)
            self.assertIn("/tmp/speedrun.kill", src)
            self.assertIn("claim()", src)
            self.assertIn("check_guards(", src)
            self.assertIn("end_job(", src)
            self.assertNotRegex(src, r"\bf[\"']")
            self.assertIn("except Exception as e", src)


class FakeLayout:
    """A virtual clock and a loco on a ring of sensors, standing in for JMRI so the Jython runners
    can be run for real as Python 3 (they are written so both parse them). The loco runs at
    SPEED_PER_STEP mm/s per throttle step; nothing leaves the process."""

    SPEED_PER_STEP = 10.0

    class Sensor:
        def __init__(self, name):
            self.name = name
            self.state = 4
            self.ls = []

        def getUserName(self):
            return self.name

        def getSystemName(self):
            return "IS" + self.name.replace(" ", "")

        def addPropertyChangeListener(self, listener):
            self.ls.append(listener)

        def removePropertyChangeListener(self, listener):
            self.ls.remove(listener)

        def getKnownState(self):
            return self.state

    def __init__(self, order, lengths, start_index, extra_sensors=()):
        import types

        self.now = 1000.0
        self.order = order
        self.lengths = lengths
        self.idx = start_index  # the sensor the loco is in
        self.into = 0.0  # mm into that block
        self.speed = 0.0
        self.forward = True
        self.after = []  # (time, fn)
        self.speeds = []  # throttle settings, in order
        self.sensors = {n: self.Sensor(n) for n in list(order) + list(extra_sensors)}
        outer = self

        self.ignore_dir = 0  # direction sets the "train node" overwrites (the 2026-11-13 race)

        class Throttle:
            def setIsForward(t, f):
                if outer.ignore_dir > 0:
                    outer.ignore_dir -= 1
                    return
                outer.forward = f

            def getIsForward(t):
                return outer.forward

            def setSpeedSetting(t, x):
                outer.speeds.append(x)
                outer.speed = x * 126 * outer.SPEED_PER_STEP

            def release(t, tl):
                pass

            def __getattr__(t, name):
                if name.startswith("setF"):
                    return lambda on: None
                raise AttributeError(name)

        class Roster:
            @staticmethod
            def getDefault():
                class R:
                    def getEntryForId(r, rid):
                        return rid

                return R()

        class SensorMgr:
            def getNamedBeanSet(m):
                return list(outer.sensors.values())

        class ThrottleMgr:
            def requestThrottle(m, entry, tl, steal):
                tl.notifyThrottleFound(Throttle())

        class IM:
            sensorManagerInstance = staticmethod(lambda: SensorMgr())
            throttleManagerInstance = staticmethod(lambda: ThrottleMgr())

        class Throwable(Exception):
            pass

        self.java = types.ModuleType("java")
        self.java.lang = types.SimpleNamespace(Throwable=Throwable)
        self.java.beans = types.SimpleNamespace(PropertyChangeListener=object)
        self.jmri = types.ModuleType("jmri")
        self.jmri.ThrottleListener = object
        self.jmri.InstanceManager = IM
        self.jmri.jmrit = types.SimpleNamespace(roster=types.SimpleNamespace(Roster=Roster))

    def set_state(self, name, st):
        sn = self.sensors[name]
        sn.state = st
        ev = type("E", (), {"getPropertyName": lambda e: "KnownState", "getNewValue": lambda e: st})()
        for listener in list(sn.ls):
            listener.propertyChange(ev)

    def sleep(self, secs):
        end = self.now + secs
        while self.now < end - 1e-9:
            dt = min(0.01, end - self.now)
            self.now += dt
            self.move(dt)
            for item in [a for a in self.after if a[0] <= self.now]:
                self.after.remove(item)
                item[1]()

    def move(self, dt):
        d = self.speed * dt
        step = 1 if self.forward else -1
        while d > 0:
            room = self.lengths[self.order[self.idx]] - self.into
            if d < room:
                self.into += d
                return
            d -= room
            old = self.order[self.idx]
            self.idx = (self.idx + step) % len(self.order)
            self.into = 0.0
            self.set_state(old, 4)
            self.set_state(self.order[self.idx], 2)

    def run(self, job_text, tmp):
        """Run a job as Python 3 on the virtual clock."""
        import threading
        import time as _time

        src = job_text.replace("/tmp/speedrun", str(tmp / "speedrun"))
        saved = (_time.time, _time.sleep, threading.Thread, {k: sys.modules.get(k) for k in ("java", "jmri")})
        clock = self

        class Thread:
            def __init__(t, target):
                t.target = target

            def setDaemon(t, f):
                pass

            def start(t):
                t.target()

        _time.time, _time.sleep, threading.Thread = (lambda: clock.now), self.sleep, Thread
        sys.modules["java"], sys.modules["jmri"] = self.java, self.jmri
        try:
            exec(compile(src, "job.py", "exec"), {"__name__": "job"})
        finally:
            _time.time, _time.sleep, threading.Thread = saved[:3]
            for k, v in saved[3].items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v


if __name__ == "__main__":
    unittest.main()
