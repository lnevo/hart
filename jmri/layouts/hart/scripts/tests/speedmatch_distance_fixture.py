"""The ring and virtual layout the speed-match tests share (docs/jmri/speedmatching/RUNBOOK.md)."""

from __future__ import annotations

import sys

from test_speedmatch import analyze
from lengths_fixture import write_lengths


ORDER1 = analyze.route_order("loop1")
LEN1 = dict.fromkeys(ORDER1, 1500.0)


def steady(order, start, v, lengths, n, t0=100.0, step=1):
    """n ACTIVE events at one speed, entering the sensors of the ring in order from `start`."""
    out, t, i = [], t0, order.index(start)
    for _ in range(n):
        out.append((t, order[i]))
        t += lengths[order[i]] / v
        i = (i + step) % len(order)
    return out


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


def loop_csv(path, loop):
    write_lengths(path, {name: (60, 59.055) for _sensor, name in loop})  # 59.055 in is 1500 mm
