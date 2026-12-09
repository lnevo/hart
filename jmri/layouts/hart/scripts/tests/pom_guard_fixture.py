"""The roster, consist logs and jmri stand-ins the pom_guard.py tests share (docs/jmri/speedmatching/POM_GUARD.md)."""

from __future__ import annotations

import importlib.util
import io
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEEDMATCH = HERE.parent / "speedmatch"
GUARD_PATH = SPEEDMATCH / "pom_guard.py"
WRITER_PATH = SPEEDMATCH / "pom_write.py"

for _n in ("pom_guard", "pom_guard_cli"):  # in sys.modules, so pom_guard_cli imports this copy of the guard
    spec = importlib.util.spec_from_file_location(_n, SPEEDMATCH / (_n + ".py"))
    spec.loader.exec_module(sys.modules.setdefault(_n, importlib.util.module_from_spec(spec)))
g, gc = sys.modules["pom_guard"], sys.modules["pom_guard_cli"]

N2121 = "06.01.00.00.C8.49"
N2738 = "06.01.00.00.CA.B2"
N06 = "06.01.00.00.C0.06"
N572 = "06.01.00.00.C2.3C"
TABLE_2738 = [12, 27, 50, 73, 94, 115, 135, 146, 155, 165, 174, 179, 184, 190] + [191] * 14


def long_cvs(addr, extra=None):
    cvs = {1: 3, 17: 0xC0 | (addr >> 8), 18: addr & 0xFF, 19: 0, 29: 50, 3: 26, 4: 24, 25: 16, 66: 128, 95: 128}
    for k, v in enumerate(TABLE_2738, start=67):
        cvs[k] = v
    cvs.update(extra or {})
    return cvs


def loco_xml(rid, fname, number, long_flag, cvs, attr_number=None, protocol=None):
    proto = protocol or ("dcc_long" if long_flag == "yes" else "dcc_short")
    vals = "".join('<CVvalue name="%d" value="%d" />' % (k, v) for k, v in sorted(cvs.items()))
    rid_attr = 'id="%s" ' % rid if rid is not None else ""
    return (
        '<locomotive %sfileName="%s" dccAddress="%s">'
        '<locoaddress><dcclocoaddress number="%s" longaddress="%s" />'
        "<number>%s</number><protocol>%s</protocol></locoaddress>"
        "<values><decoderDef>%s</decoderDef></values></locomotive>"
    ) % (rid_attr, fname, attr_number or number, number, long_flag, number, proto, vals)


DEFAULT = [
    ("CSX 2121", "2121.xml", 2121, "yes", long_cvs(2121)),
    ("CSX 2738", "2738.xml", 2738, "yes", long_cvs(2738)),
    ("NWR 06", "060.xml", 6, "yes", long_cvs(6)),
]


def make_roster(root, entries=DEFAULT, file_overrides=None):
    """Write roster.xml and roster/<file> like JMRI does. file_overrides: {fname: xml body}."""
    os.makedirs(os.path.join(root, "roster"), exist_ok=True)
    index = []
    for rid, fname, number, flag, cvs in entries:
        index.append(loco_xml(rid, fname, number, flag, {}))
        fbody = (file_overrides or {}).get(fname) or loco_xml(rid, fname, number, flag, cvs)
        with open(os.path.join(root, "roster", fname), "w") as f:
            f.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<!DOCTYPE locomotive-config SYSTEM "/xml/DTD/locomotive-config.dtd">\n'
                "<locomotive-config>%s</locomotive-config>" % fbody
            )
    with open(os.path.join(root, "roster.xml"), "w") as f:
        f.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE roster-config SYSTEM "/xml/DTD/roster-config.dtd">\n'
            "<roster-config><roster>%s</roster></roster-config>" % "".join(index)
        )
    return root


def qlog(answers, end=True):
    """A cs105_consist query log. answers: {node: None | [listener nodes]}."""
    out = []
    for node, lst in answers.items():
        if lst is None:
            out.append("%s listeners: None" % node)
            continue
        out.append("%s listeners: %d" % (node, len(lst)))
        for i, ln in enumerate(lst):
            out.append("  raw payload: 30 03 %02X %02X 06 .." % (len(lst), i))
            out.append("  [%d] flags 0x06 node %s" % (i, ln))
    if end:
        out.append("END")
    return "\n".join(out) + "\n"


CLEAR = qlog({N2738: [], N2121: [], N06: []})
CONSISTED = qlog({N2738: [], N2121: [N2738], N06: []})


def proposal(writes, rid="CSX 2738"):
    return {"roster_id": rid, "writes": [{"cv": c, "value": v} for c, v in writes]}


def run_guard(plan, write_cv, log=None, **named):
    switches = g.Switches(*(named.pop(name, False) for name in g.Switches._fields))
    files = g.RunFiles(*(named.pop(name, None) for name in g.RunFiles._fields))
    if named:
        raise TypeError("not a switch or a file of the guard: %s" % sorted(named))
    return g.execute(plan, write_cv, switches, files, log)


class GuardCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def roster(self, entries=DEFAULT, file_overrides=None):
        sub = tempfile.mkdtemp(dir=self.dir)
        return g.load_roster(make_roster(sub, entries, file_overrides))

    def plan(self, writes, roster=None, log=CLEAR, rid="CSX 2738", reads=None, absent_ok=(), ledger=None):
        roster = roster if roster is not None else self.roster()
        if log == "auto":
            log = qlog(dict((n, []) for _, n in g.query_nodes(roster, rid)))
        state = g.parse_consist_log(log) if log is not None else None
        return g.build_plan(proposal(writes, rid), roster, state, absent_ok=absent_ok, old=g.OldValues(reads, ledger))

    def refused(self, fragment, fn, *a, **k):
        with self.assertRaises(g.GuardRefusal) as cm:
            fn(*a, **k)
        self.assertIn(fragment, str(cm.exception))


def cli(argv):
    with redirect_stdout(io.StringIO()) as out:
        rc = gc._main(argv)
    return rc, out.getvalue()


class FakeProgrammer:
    def __init__(self, fail_cv=None, timeout_cv=None):
        self.calls = []
        self.fail_cv = fail_cv
        self.timeout_cv = timeout_cv

    def write(self, cv, value):
        self.calls.append((cv, value))
        if cv == self.fail_cv:
            return "failed", "status 32 (No acknowledge)"
        if cv == self.timeout_cv:
            return "timeout", "timeout after 10s"
        return "ok", "status 0 (OK)"


# ---------------------------------------------------------------- pom_write.py with a fake jmri


class _Listener:
    OK, NoAck = 0, 0x20

    def programmingOpReply(self, value, status):  # overridden by the script's subclass
        pass


class _Prog:
    def __init__(self, number, is_long, log, mode):
        self.number, self.is_long, self.log, self.mode = number, is_long, log, mode

    def getAddressNumber(self):
        return self.number

    def getLongAddress(self):
        return self.is_long

    def getAddress(self):
        return "%d%s" % (self.number, "L" if self.is_long else "S")

    def decodeErrorCode(self, s):
        return "OK" if s == 0 else "No acknowledge"

    def readCV(self, cv, listener):
        self.log.append(("read", cv))
        if self.mode.get("read") == "timeout":
            return  # never answers
        if self.mode.get("read") == "raise":
            raise RuntimeError("java side blew up")
        if self.mode.get("read") == "ok":
            listener.programmingOpReply(self.mode["values"][int(cv)], _Listener.OK)
        else:
            listener.programmingOpReply(0, _Listener.NoAck)  # no RailCom: reads fail

    def writeCV(self, cv, value, listener):
        self.log.append(("write", cv, value))
        if self.mode.get("write_timeout") == int(cv):
            return
        if self.mode.get("write_raise") == int(cv):
            raise RuntimeError("java side blew up")
        listener.programmingOpReply(value, _Listener.OK)


def fake_jmri(roster_dir, calls, roster_number=2738, mode=None):
    jmri = types.ModuleType("jmri")
    jmri.ProgListener = _Listener
    mode = mode or {}

    class AddressedProgrammerManager:
        pass

    class OlcbProgrammerManager(AddressedProgrammerManager):
        def getAddressedProgrammer(self, is_long, number):
            calls.append(("programmer", is_long, number))
            return _Prog(number, is_long, calls, mode)

    class Memo:
        def get(self, cls):
            return OlcbProgrammerManager() if cls is AddressedProgrammerManager else None

    class Entry:
        def getDccAddress(self):
            return str(roster_number)

        def isLongAddress(self):
            return True

    class Roster:
        @staticmethod
        def getDefault():
            return Roster()

        def getEntryForId(self, rid):
            return Entry() if rid == "CSX 2738" else None

        def getRosterLocation(self):
            return roster_dir + os.sep

    class InstanceManager:
        @staticmethod
        def getNullableDefault(cls):
            return Memo()

    jmri.AddressedProgrammerManager = AddressedProgrammerManager
    jmri.InstanceManager = InstanceManager
    jmri.jmrix = types.SimpleNamespace(
        can=types.SimpleNamespace(CanSystemConnectionMemo=object),
        openlcb=types.SimpleNamespace(OlcbProgrammerManager=OlcbProgrammerManager),
    )
    jmri.jmrit = types.SimpleNamespace(roster=types.SimpleNamespace(Roster=Roster))
    return jmri
