"""cs105_status.py sends only a status read to the CS-105 (R74, wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import re
import tempfile
import types
import unittest
from pathlib import Path

from jmri_fake import fake_modules, no_network

import sys

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

REPO = hartlib.root.REPO_ROOT
SCRIPT = REPO / "jmri/layouts/hart/scripts/cs105_status.py"
CS = "02.01.57.00.00.01"
OTHER = "05.01.01.01.22.00"
TRAIN = "06.01.00.00.00.03"


class Throwable(BaseException):
    pass


class MessageDecoder:
    pass


class OlcbInterface:
    pass


class VerifyNodeIDNumberAddressedMessage:
    def __init__(self, source, dest):
        self.source, self.dest = source, dest


class Ident:
    def __init__(self, model):
        self.model = model

    def getModelName(self):
        return self.model


class Memo:
    def __init__(self, node, model):
        self.node, self.model = node, model

    def getNodeID(self):
        return self.node

    def getSimpleNodeIdent(self):
        return Ident(self.model)


class Store:
    def __init__(self, memos):
        self.memos = memos

    def getNodeMemos(self):
        return list(self.memos)


class Iface:
    # why: records every message put on the bus; nodes in `answering` reply to a Verify Node ID addressed to them

    def __init__(self, memos, answering):
        self.sent, self.listeners, self.answering = [], [], set(answering)
        self.store = Store(memos)

    def getNodeId(self):
        return "02.01.12.FE.00.01"

    def getNodeStore(self):
        return self.store

    def registerMessageListener(self, listener):
        self.listeners.append(listener)

    def unRegisterMessageListener(self, listener):
        self.listeners.remove(listener)

    def getOutputConnection(self):
        return self

    def put(self, msg, sender):
        self.sent.append(msg)
        if isinstance(msg, VerifyNodeIDNumberAddressedMessage) and msg.dest in self.answering:
            reply = types.SimpleNamespace(getSourceNodeID=lambda: msg.dest)
            for listener in list(self.listeners):
                listener.handleVerifiedNodeIDNumber(reply, None)


class ConnMemo:
    def __init__(self, iface):
        self.iface = iface

    def get(self, cls):
        return self.iface if cls is OlcbInterface else None


class FakeThread:
    started: list[FakeThread] = []
    names: list[str] = []

    def __init__(self, target=None, name=None):
        self.target, self.name = target, name

    def setDaemon(self, flag):
        self.daemon = flag

    def getName(self):
        return self.name

    def start(self):
        FakeThread.started.append(self)


def modules(memos):
    can = types.SimpleNamespace(CanSystemConnectionMemo=object)
    jmri = types.ModuleType("jmri")
    jmri.jmrix = types.SimpleNamespace(can=can)
    jmri.InstanceManager = types.SimpleNamespace(getList=lambda cls: memos)
    java = types.ModuleType("java")
    java.lang = types.SimpleNamespace(Throwable=Throwable)
    org = types.ModuleType("org")
    olcb = types.ModuleType("org.openlcb")
    olcb.MessageDecoder = MessageDecoder
    olcb.OlcbInterface = OlcbInterface
    olcb.VerifyNodeIDNumberAddressedMessage = VerifyNodeIDNumberAddressedMessage
    org.openlcb = olcb
    clock = types.ModuleType("time")
    clock.slept = []
    clock.sleep = clock.slept.append
    clock.time = lambda: 1700000000.4
    threading = types.ModuleType("threading")
    threading.Thread = FakeThread
    threading.enumerate = lambda: [types.SimpleNamespace(getName=lambda n=n: n) for n in FakeThread.names]
    return {"jmri": jmri, "java": java, "org": org, "org.openlcb": olcb, "time": clock, "threading": threading}


def load(iface, folder):
    FakeThread.started = []
    conns = [ConnMemo(iface)] if iface is not None else []
    spec = importlib.util.spec_from_file_location("cs105_status_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    with fake_modules(modules(conns)), no_network(), contextlib.redirect_stdout(io.StringIO()):
        spec.loader.exec_module(module)
    env = vars(module)
    env["print"] = lambda *args: None
    env["CACHE"] = str(Path(folder) / "hart_cs_status")
    return env


def cached(env):
    path = Path(env["CACHE"])
    return path.read_text(encoding="utf-8") if path.exists() else None


BUS = [Memo(TRAIN, ""), Memo(OTHER, "Tower LCC"), Memo(CS, "CS-105 Command Station")]


class Cs105Status(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name

    def load(self, iface):
        return load(iface, self.folder)

    def test_a_pass_sends_one_verify_node_id_addressed_to_the_cs105_only(self):
        iface = Iface(BUS, answering={CS, OTHER, TRAIN})
        env = self.load(iface)
        env["one_pass"]()
        self.assertEqual([(type(m), m.dest) for m in iface.sent], [(VerifyNodeIDNumberAddressedMessage, CS)])
        self.assertEqual(cached(env), "up 1700000000\n")
        self.assertEqual(iface.listeners, [])

    def test_the_found_node_is_kept_and_each_later_pass_sends_the_same_one_message(self):
        iface = Iface(BUS, answering={CS})
        env = self.load(iface)
        env["one_pass"]()
        iface.store.memos = []  # why: a second pass must not need the store again
        env["one_pass"]()
        self.assertEqual([m.dest for m in iface.sent], [CS, CS])

    def test_no_answer_is_down_and_the_node_is_looked_up_again(self):
        iface = Iface(BUS, answering=set())
        env = self.load(iface)
        env["one_pass"]()
        self.assertEqual(cached(env), "down 1700000000\n")
        self.assertEqual(env["FOUND"], [])

    def test_no_cs105_in_the_store_is_down_and_sends_nothing(self):
        iface = Iface([Memo(OTHER, "Tower LCC"), Memo("06.01.00.00.00.09", "CS-105 train")], answering={OTHER})
        env = self.load(iface)
        env["one_pass"]()
        self.assertEqual(iface.sent, [])
        self.assertEqual(cached(env), "down 1700000000\n")

    def test_no_lcc_connection_writes_no_lcc(self):
        env = self.load(None)
        env["one_pass"]()
        self.assertEqual(cached(env), "no-lcc 1700000000\n")

    def test_a_failed_pass_writes_nothing(self):
        iface = Iface(BUS, answering={CS})

        def broken(msg, sender):
            raise Throwable("bus gone")

        iface.put = broken
        env = self.load(iface)
        env["one_pass"]()
        self.assertIsNone(cached(env))
        self.assertFalse(Path(env["CACHE"] + ".tmp").exists())

    def test_loading_starts_one_daemon_thread_and_a_second_load_starts_none(self):
        self.load(Iface(BUS, answering={CS}))
        self.assertEqual([(t.name, t.daemon) for t in FakeThread.started], [("cs105_status", True)])
        FakeThread.names = ["cs105_status"]
        try:
            self.load(Iface(BUS, answering={CS}))
            self.assertEqual(FakeThread.started, [])
        finally:
            FakeThread.names = []


class OnlyAStatusRead(unittest.TestCase):
    # why: the source itself: the one OpenLCB message class it can build, one put, and no command channel

    source = SCRIPT.read_text(encoding="utf-8")

    def test_it_imports_only_the_verify_message_from_openlcb(self):
        tree = ast.parse(self.source)
        names = {
            a.name
            for n in ast.walk(tree)
            if isinstance(n, ast.ImportFrom) and n.module == "org.openlcb"
            for a in n.names
        }
        self.assertEqual(names, {"MessageDecoder", "OlcbInterface", "VerifyNodeIDNumberAddressedMessage"})
        messages = set(re.findall(r"\b(\w+Message)\b", self.source))
        self.assertEqual(messages, {"VerifyNodeIDNumberAddressedMessage"})
        self.assertEqual(self.source.count(".put("), 1)

    def test_no_mqtt_command_topic_consist_reboot_or_datagram(self):
        low = self.source.lower()
        for word in ("mqtt", "track/", "/cmd", "consist", "reboot", "datagram", "jmri_cmd", "turnout", "throttle"):
            self.assertNotIn(word, low, word)

    def test_it_writes_the_file_the_status_build_reads(self):
        hartlib.root.use("factory/status")
        import layout

        self.assertIn('CACHE = "%s"' % layout.CACHE, self.source)
        self.assertLess(300.0 * 2, layout.MAX_AGE)  # why: one missed pass still leaves the light fresh


if __name__ == "__main__":
    unittest.main()
