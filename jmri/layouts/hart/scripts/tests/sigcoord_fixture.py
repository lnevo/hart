"""Fakes and set-ups the signal_coordinator.py tests share (docs/ctc/HART_DIGICON_SYSTEM.md)."""

from __future__ import annotations

import contextlib
import io
import sys
import types
import unittest

import jmri_fake as jf

SCRIPT = jf.REPO / "jmri/scripts/signal_coordinator.py"
H = jf.SignalHead
SML = "track/bridge/sml_mode"
CLAIM = "track/bridge/sml_claim"
T0 = 1_763_590_000_000  # epoch ms; the hosts compare stamps only with each other


class _Dest:
    def __init__(self, name):
        self.name = name

    def getSystemName(self):
        return self.name


class _List:
    def __init__(self, items):
        self.items = items

    def isEmpty(self):
        return not self.items

    def iterator(self):
        it = iter(self.items)

        class _It:
            def __init__(self):
                self._next = next(it, None)

            def hasNext(self):
                return self._next is not None

            def next(self):
                value, self._next = self._next, next(it, None)
                return value

        return _It()


class FakeLogic:
    """One source mast's Signal Mast Logic with Enabled checkboxes per destination."""

    def __init__(self, mast, *dests):
        self.mast = mast
        self.dests = [_Dest(d) for d in dests]
        self.enabled = dict.fromkeys(dests, True)

    def getSourceMast(self):
        return self.mast

    def getDestinationList(self):
        return _List(self.dests)

    def isEnabled(self, dest):
        return self.enabled[dest.getSystemName()]

    def setEnabled(self, dest):
        self.enabled[dest.getSystemName()] = True

    def setDisabled(self, dest):
        self.enabled[dest.getSystemName()] = False

    def addPropertyChangeListener(self, listener):
        pass

    def removePropertyChangeListener(self, listener):
        pass


class _Space:
    """Apps.buttonSpace(): the main-window button strip, inside a frame."""

    def __init__(self):
        self.components = []
        self.frame = _Frame()

    def getComponentCount(self):
        return len(self.components)

    def getComponent(self, i):
        return self.components[i]

    def add(self, c):
        self.components.append(c)
        c.parent = self

    def remove(self, c):
        self.components = [x for x in self.components if x is not c]

    def revalidate(self):
        pass

    def repaint(self):
        pass

    def getTopLevelAncestor(self):
        return self.frame


class _Frame:
    def __init__(self):
        self.listeners = []

    def getTitle(self):
        return "PanelPro"

    def addWindowListener(self, listener):
        self.listeners.append(listener)

    def removeWindowListener(self, listener):
        self.listeners = [l for l in self.listeners if l is not listener]


class _QueuedSwing:
    """SwingUtilities whose invokeLater queues: shows what a worker thread does off the EDT."""

    queue = []

    @staticmethod
    def isEventDispatchThread():
        return False

    @staticmethod
    def invokeLater(runnable):
        _QueuedSwing.queue.append(runnable)

    @staticmethod
    def drain():
        while _QueuedSwing.queue:
            _QueuedSwing.queue.pop(0).run()


class CoordinatorBase(unittest.TestCase):
    def setUp(self) -> None:
        # The script keeps its controller on __main__ so a re-run can find it; keep tests apart.
        import __main__

        saved = getattr(__main__, "digicon_sml_controller", None)
        if saved is not None:
            del __main__.digicon_sml_controller

        def restore():
            if saved is not None:
                __main__.digicon_sml_controller = saved
            elif hasattr(__main__, "digicon_sml_controller"):
                del __main__.digicon_sml_controller

        self.addCleanup(restore)
        # Loaded with no MQTT connection, so the module-level start() stops early;
        # each test builds its own controller wired to the recorder.
        self.layout = jf.Layout(mqtt=False)
        self.sc = jf.load_script(SCRIPT, self.layout)
        stack = contextlib.ExitStack()
        stack.enter_context(jf.running(self.layout))
        self.addCleanup(stack.close)
        self.adapter = jf.RecordingAdapter()
        self.head = self.layout.heads.add(jf.FakeHead("IH432", H.GREEN))
        self.mast = self.layout.masts.add(jf.FakeMast("IF$shsm:basic:one-searchlight(IH432)", "Mast 6LB"))
        self.logic = FakeLogic(self.mast, "Mast 8RA")
        c = self.sc["DigiconMqttSml"]()
        c.mqtt = self.adapter
        c._masts = [self.mast]
        c._head_to_mast = {"IH432": self.mast}
        c._sml_by_mast = {self.mast: self.logic}
        c._smls = [self.logic]
        c._set_button_label = lambda: None
        self.bulk = []
        # The bulk set returns True when every pair reached the state asked for.
        c._set_all_digicon_sml_destinations = lambda on: self.bulk.append(on) or True
        self.c = c

    def enroll(self):
        """Field reports the head (that report also paints it Red), then JMRI shows Green."""
        self.c.notifyMqttMessage("track/signalmast/432", "Stop")
        self.head.appearance = H.GREEN
        self.adapter.published.clear()

    def own_by_sml(self):
        """Global SML Enabled and this source's destination checked: Digicon owns the heads."""
        self.c._global_enabled = True
        self.c._snapshot_mast_sml_state()

    def sent(self):
        return list(self.adapter.published)


class _Latch:
    """CountDownLatch: await_ answers as the test set it (True once counted down)."""

    times_out = False
    raise_on = None  # an await of this many units raises (interrupted)
    made = []

    def __init__(self, n):
        self.n = n
        self.waited = None
        _Latch.made.append(self)

    def countDown(self):
        self.n -= 1

    def await_(self, amount, unit):
        if amount == _Latch.raise_on:
            raise RuntimeError("interrupted")
        self.waited = (amount, unit)
        return self.n <= 0 and not _Latch.times_out


class _Sleeps(jf.Thread):
    """Thread whose sleep() records what the layout looks like at that moment."""

    log = []
    probe = staticmethod(lambda: None)

    @staticmethod
    def sleep(ms):
        _Sleeps.log.append((ms, _Sleeps.probe()))


class SequencesBase(unittest.TestCase):
    enroll = CoordinatorBase.enroll
    sent = CoordinatorBase.sent

    def setUp(self) -> None:
        CoordinatorBase.setUp(self)
        c = self.c
        del c._set_all_digicon_sml_destinations  # the real bulk set, not the recorder
        self.real_bulk = c._set_all_digicon_sml_destinations
        self.bulk = []

        def bulk(on):
            self.bulk.append((on, self.mast.held))
            self.logic.enabled["Mast 8RA"] = on
            return True

        c._set_all_digicon_sml_destinations = bulk
        _Sleeps.log = []
        _Sleeps.probe = staticmethod(lambda: (self.mast.held, list(self.sent()), list(self.bulk)))
        _Latch.made = []
        _Latch.times_out = False
        _Latch.raise_on = None
        self.sc["Thread"] = _Sleeps
        self.out = io.StringIO()
        stack = contextlib.ExitStack()
        stack.enter_context(contextlib.redirect_stdout(self.out))
        self.addCleanup(stack.close)

    def own(self):
        self.enroll()
        self.c._global_enabled = True
        self.c._snapshot_mast_sml_state()
        self.logic.enabled["Mast 8RA"] = True

    def hold_probe(self, fn):
        _Sleeps.probe = staticmethod(fn)

    def run_disable(self, release):
        self.c._enter_disabled(release=release)
        self.assertTrue(self.c._busy)  # the worker is queued, not run
        jf.run_threads()

    def run_enable(self):
        self.enroll()
        self.c._enter_enabled(force=True, from_boot=True)
        jf.run_threads()

    def fake_layout_thread(self, on_layout, times_out=False, run_on_layout=None):
        """jmri.util.ThreadingUtil and java.util.concurrent as the script imports them."""
        ran = []

        class ThreadAction:
            pass

        def default_run(action):
            ran.append(1)
            action.run()

        _Latch.times_out = times_out
        concurrent = types.ModuleType("java.util.concurrent")
        concurrent.CountDownLatch = _Latch
        concurrent.TimeUnit = types.SimpleNamespace(SECONDS="s")
        util = types.ModuleType("java.util")
        util.concurrent = concurrent
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(jf.fake_modules({"java.util": util, "java.util.concurrent": concurrent}))
        jutil = sys.modules["jmri.util"]
        saved = jutil.ThreadingUtil
        jutil.ThreadingUtil = types.SimpleNamespace(
            ThreadAction=ThreadAction,
            isLayoutThread=lambda: on_layout,
            runOnLayout=run_on_layout or default_run,
        )
        self.addCleanup(setattr, jutil, "ThreadingUtil", saved)
        return ran

    def two_dests(self):
        logic = FakeLogic(self.mast, "Mast 8RA", "Mast 9RA")
        logic.enabled["Mast 9RA"] = False
        self.c._smls = [logic]
        return logic

    def fail_bulk(self, *failing):
        """Bulk set that leaves the pairs as they were and returns False for `failing`."""
        c = self.c
        ok_bulk = c._set_all_digicon_sml_destinations

        def bulk(on):
            if on in failing:
                self.bulk.append((on, self.mast.held))
                return False
            return ok_bulk(on)

        c._set_all_digicon_sml_destinations = bulk

    def partial_bulk(self):
        """Pairs end up off whatever is asked, and the set reports a failure."""

        def bulk(on):
            self.bulk.append((on, self.mast.held))
            self.logic.enabled["Mast 8RA"] = False
            return False

        self.c._set_all_digicon_sml_destinations = bulk
