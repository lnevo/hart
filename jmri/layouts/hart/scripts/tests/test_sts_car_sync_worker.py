"""sts_car_sync.py's Jython half: the memory listener and the worker thread that JMRI starts.

test_sts_car_sync.py covers the planning logic. This file runs `_start()` against stand-ins for Java and JMRI:
requests are queued, applied on the GUI thread, saved, then answered. No thread runs here. The fake
`java.lang.Thread` only keeps the worker function, and the fake queue raises `Drained` when it is empty, so a test
runs the loop on its own thread until the jobs are used up.

`runOnGUI` is modelled on stock JMRI 5.16 (java/src/jmri/util/ThreadingUtil.java): called off the GUI thread, it
logs whatever the function throws and returns normally. So the worker's `on_gui` catches the failure inside the
function it hands over and raises it again on the worker thread.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import types
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/tests")
import jmri_fake as jf  # noqa: E402
import test_sts_car_sync as base  # noqa: E402  (the railroad fixtures and the loaded script)

sync = base.sync


class Drained(BaseException):
    """The fake queue is empty: where the real worker would block in take()."""


class JavaThrowable(BaseException):
    pass


class JavaException(JavaThrowable):
    """java.lang.Exception: not a Python Exception in Jython."""


class Queue:
    made = []

    def __init__(self):
        self.items = []
        Queue.made.append(self)

    def put(self, item):
        self.items.append(item)

    def take(self):
        if not self.items:
            raise Drained()
        return self.items.pop(0)


class Thread:
    made = []

    def __init__(self, target):
        self.target, self.name, self.daemon, self.starts = target, None, None, 0
        Thread.made.append(self)

    def setName(self, name):
        self.name = name

    def setDaemon(self, value):
        self.daemon = value

    def start(self):
        self.starts += 1


class Jmri:
    """The fake JMRI one test sees: memories, the four Operations managers, the GUI hook, save."""

    def __init__(self):
        self.memories = jf.MemoryManager(jf.FakeMemory)
        self.rr = base.railroad()[0]
        self.events = []  # "gui" and "save", in the order the worker made them
        self.fetches = []  # the manager class names asked of InstanceManager
        self.fetch_error = None  # raised by the Operations manager lookups when set
        self.gui_errors = []  # what runOnGUI logged instead of throwing
        self.replies = []

    def get_default(self, cls):
        name = cls.__name__
        if name == "MemoryManager":
            return self.memories
        self.fetches.append(name)
        if self.fetch_error is not None:
            raise self.fetch_error
        return {
            "CarManager": self.rr.cars,
            "LocationManager": self.rr.locations,
            "CarLoads": self.rr.loads,
            "CarTypes": self.rr.types,
        }[name]

    def run_on_gui(self, function):
        """Stock ThreadingUtil.runOnGUI off the GUI thread: a failure in `function` is logged
        ("Error while on GUI thread"), not thrown to the caller."""
        self.events.append("gui")
        try:
            function()
        except (Exception, JavaThrowable) as exc:
            self.gui_errors.append(exc)

    def save(self):
        self.events.append("save")

    def modules(self):
        def mod(name, **attrs):
            m = types.ModuleType(name)
            m.__dict__.update(attrs)
            return m

        def cls(name):
            return type(name, (object,), {})

        java_error = type("JavaError", (JavaThrowable,), {})
        lang = mod("java.lang", Thread=Thread, Throwable=JavaThrowable, Exception=JavaException, Error=java_error)
        beans = mod("java.beans", PropertyChangeListener=cls("PropertyChangeListener"))
        concurrent = mod("java.util.concurrent", LinkedBlockingQueue=Queue)
        util = mod("java.util", concurrent=concurrent)
        java = mod("java", lang=lang, beans=beans, util=util)
        locations = mod("jmri.jmrit.operations.locations", LocationManager=cls("LocationManager"))
        cars = mod(
            "jmri.jmrit.operations.rollingstock.cars",
            CarLoads=cls("CarLoads"),
            CarManager=cls("CarManager"),
            CarTypes=cls("CarTypes"),
        )
        stock = mod("jmri.jmrit.operations.rollingstock", cars=cars)
        operations = mod(
            "jmri.jmrit.operations",
            OperationsXml=types.SimpleNamespace(save=self.save),
            locations=locations,
            rollingstock=stock,
        )
        jmrit = mod("jmri.jmrit", operations=operations)
        jmri_util = mod("jmri.util", ThreadingUtil=types.SimpleNamespace(runOnGUI=self.run_on_gui))
        jmri = mod(
            "jmri",
            InstanceManager=types.SimpleNamespace(getDefault=self.get_default),
            MemoryManager=cls("MemoryManager"),
            jmrit=jmrit,
            util=jmri_util,
        )
        return {
            "java": java,
            "java.lang": lang,
            "java.beans": beans,
            "java.util": util,
            "java.util.concurrent": concurrent,
            "jmri": jmri,
            "jmri.jmrit": jmrit,
            "jmri.jmrit.operations": operations,
            "jmri.jmrit.operations.locations": locations,
            "jmri.jmrit.operations.rollingstock": stock,
            "jmri.jmrit.operations.rollingstock.cars": cars,
            "jmri.util": jmri_util,
        }


class Recorder:
    """A listener on the reply Memory: every reply the worker set, in order."""

    def __init__(self, into):
        self.into = into

    def propertyChange(self, event):
        self.into.append(json.loads(event.getNewValue()))


def batch(id_, **car):
    return json.dumps({"id": id_, "cars": [dict({"car": "BO8476"}, **car)]})


class Worker(unittest.TestCase):
    def setUp(self):
        Queue.made, Thread.made = [], []
        self.jmri = Jmri()
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(jf.fake_modules(self.jmri.modules()))
        stack.enter_context(jf.no_network())
        self.out = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        sync._start()
        self.request = self.jmri.memories.getMemory(sync.REQUEST)
        self.reply = self.jmri.memories.getMemory(sync.REPLY)
        self.reply.addPropertyChangeListener(Recorder(self.jmri.replies))

    def run_worker(self, thread=None):
        """Run the worker loop until its queue is empty, as the thread would."""
        with self.assertRaises(Drained):
            (thread or Thread.made[-1]).target()

    def car(self, car_id="BO8476"):
        return self.jmri.rr.cars.getById(car_id)

    # --- start-up -------------------------------------------------------------------

    def test_start_makes_the_memories_one_listener_and_one_daemon_thread(self):
        memories = self.jmri.memories
        self.assertEqual(sorted(memories.beans), sorted([sync.REQUEST, sync.REPLY, sync.READY]))
        self.assertEqual(memories.getMemory(sync.READY).getValue(), sync.VERSION)
        self.assertIsNone(self.reply.getValue())
        self.assertEqual(len(self.request.getPropertyChangeListeners()), 1)
        self.assertEqual(len(Thread.made), 1)
        thread = Thread.made[0]
        self.assertEqual((thread.name, thread.daemon, thread.starts), ("STS car sync", True, 1))
        self.assertEqual(self.out.getvalue(), "sts_car_sync listening on %s\n" % sync.REQUEST)

    # --- the listener, on JMRI's thread -----------------------------------------------

    def test_a_request_is_only_queued_on_the_thread_that_set_the_memory(self):
        self.request.setValue(batch("q1", load="Steel"))
        self.assertEqual(Queue.made[0].items, [batch("q1", load="Steel")])
        self.assertIsInstance(Queue.made[0].items[0], str)
        self.assertEqual(self.jmri.fetches, [])  # no Operations lookup,
        self.assertEqual(self.jmri.events, [])  # no GUI call, no save,
        self.assertEqual(self.jmri.replies, [])  # and no reply until the worker runs
        self.assertEqual(self.car().load, "E")

    # --- one pass -------------------------------------------------------------------

    def test_a_pass_applies_on_the_gui_thread_then_saves_then_replies(self):
        self.request.setValue(batch("p1", load="Steel"))
        self.run_worker()
        self.assertEqual(self.car().load, "Steel")
        self.assertEqual(self.jmri.events, ["gui", "save"])  # save runs on the worker, after the GUI call
        self.assertEqual(len(self.jmri.replies), 1)
        out = self.jmri.replies[0]
        self.assertEqual((out["id"], out["ok"], out["saved"], out["summary"]), ("p1", True, True, {"changed": 1}))
        self.assertEqual(self.reply.getValue(), json.dumps(out))

    def test_a_pass_with_nothing_to_change_or_a_dry_run_makes_no_gui_call_and_no_save(self):
        self.request.setValue(batch("n1"))
        self.request.setValue(json.dumps({"id": "n2", "dry_run": True, "cars": [{"car": "BO8476", "load": "Steel"}]}))
        self.run_worker()
        self.assertEqual(self.jmri.events, [])
        self.assertEqual(self.car().load, "E")
        self.assertEqual([(r["id"], r["saved"]) for r in self.jmri.replies], [("n1", False), ("n2", False)])
        self.assertEqual(self.jmri.replies[1]["summary"], {"changed": 1})

    def test_save_false_applies_without_saving(self):
        self.request.setValue(json.dumps({"id": "s1", "save": False, "cars": [{"car": "BO8476", "load": "Steel"}]}))
        self.run_worker()
        self.assertEqual(self.jmri.events, ["gui"])
        self.assertFalse(self.jmri.replies[0]["saved"])

    # --- bad data: answered, and the loop goes on -------------------------------------

    def test_bad_json_is_answered_with_an_error_and_the_next_request_still_runs(self):
        self.request.setValue("{not json")
        self.request.setValue(batch("after", load="Steel"))
        self.run_worker()
        bad, good = self.jmri.replies
        self.assertEqual((bad["id"], bad["ok"]), (None, False))
        self.assertTrue(bad["error"])
        self.assertEqual((good["id"], good["ok"]), ("after", True))
        self.assertEqual(self.car().load, "Steel")

    def test_a_python_error_in_one_car_is_reported_and_the_other_cars_still_change(self):
        def refuse(location, track):
            raise ValueError("bad car record")

        self.car("UTLX1").testLocation = refuse
        self.request.setValue(
            json.dumps(
                {"id": "m1", "cars": [{"car": "UTLX1", "location": "Ferrellgas"}, {"car": "BO8476", "load": "Steel"}]}
            )
        )
        self.run_worker()
        out = self.jmri.replies[0]
        self.assertEqual((out["id"], out["ok"], out["summary"]), ("m1", True, {"error": 1, "changed": 1}))
        self.assertEqual(out["cars"][0]["reason"], "bad car record")
        self.assertEqual(self.car().load, "Steel")
        self.assertEqual(self.jmri.events, ["gui", "save"])

    # --- Java exceptions: answered without the request's id ---------------------------

    # --- a failure while applying, on the GUI thread: caught there, answered here --------

    def test_a_python_error_while_applying_is_answered_as_a_failure_and_not_saved(self):
        def refuse(load):
            raise ValueError("cannot set load")

        self.car().setLoadName = refuse
        self.request.setValue(batch("a1", load="Steel"))
        self.request.setValue(batch("after"))
        self.run_worker()
        first, after = self.jmri.replies
        self.assertEqual((first["id"], first["ok"], first["saved"], first["applied"]), ("a1", False, False, []))
        self.assertEqual(
            first["error"], "applying failed at car BO8476 (cannot set load); nothing was saved. No car was changed."
        )
        self.assertEqual([c["car"] for c in first["cars"]], ["BO8476"])
        self.assertEqual(self.car().load, "E")
        self.assertEqual(self.jmri.events, ["gui"])  # no save
        self.assertEqual(self.jmri.gui_errors, [])  # nothing left for JMRI to log
        self.assertEqual((after["id"], after["ok"]), ("after", True))

    def test_a_java_exception_while_applying_names_the_cars_changed_before_it(self):
        """The cars before the failure change in memory and a later save writes them, so the reply names them.
        Sending the same batch again plans them as unchanged."""

        def refuse(location, track, force):
            raise JavaException("setLocation failed")

        self.car("UTLX1").setLocation = refuse
        cars = [{"car": "BO8476", "load": "Steel"}, {"car": "UTLX1", "location": "Ferrellgas"}]
        self.request.setValue(json.dumps({"id": "j3", "cars": cars}))
        self.request.setValue(json.dumps({"id": "again", "cars": cars[:1]}))
        self.run_worker()
        out, again = self.jmri.replies
        self.assertEqual((out["id"], out["ok"], out["saved"], out["applied"]), ("j3", False, False, ["BO8476"]))
        self.assertEqual(
            out["error"],
            "applying failed at car UTLX1 (setLocation failed); nothing was saved. "
            "Changed in memory, saved by the next batch: BO8476.",
        )
        self.assertEqual(self.car().load, "Steel")  # applied before the failure
        self.assertEqual(self.jmri.events, ["gui"])  # not saved
        self.assertEqual(self.jmri.gui_errors, [])
        self.assertEqual([c["status"] for c in again["cars"]], ["unchanged"])

    # --- the script run a second time (JMRI reloads it) --------------------------------

    def test_a_second_start_swaps_the_listener_and_keeps_other_listeners(self):
        first = self.request.getPropertyChangeListeners()[0]
        other = Recorder([])
        self.request.addPropertyChangeListener(other)
        sync._start()
        listeners = self.request.getPropertyChangeListeners()
        self.assertEqual(len(listeners), 2)
        self.assertIn(other, listeners)
        self.assertNotIn(first, listeners)
        self.request.setValue(batch("r1", load="Steel"))
        self.assertEqual([q.items for q in Queue.made], [[], [batch("r1", load="Steel")]])
        self.run_worker()
        self.assertEqual([r["id"] for r in self.jmri.replies], ["r1"])  # answered once, by the new thread


if __name__ == "__main__":
    unittest.main()
