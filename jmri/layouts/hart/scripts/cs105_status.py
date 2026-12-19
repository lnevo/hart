"""Pi Start Up timer: a Verify Node ID to the CS-105 every 5 min, answer in /tmp/hart_cs_status (wiki/AGENTS_GIT.md)."""
import os
import threading
import time

import java
import jmri
from org.openlcb import MessageDecoder, OlcbInterface, VerifyNodeIDNumberAddressedMessage

CACHE = "/tmp/hart_cs_status"
INTERVAL = 300.0  # why: the build calls a cached answer older than 20 minutes unknown; 5 minutes keeps it fresh
FIRST = 60.0  # why: JMRI reads the bus's nodes and their SNIP at start; the first pass waits for that
WAIT = 2.0
MODEL = "CS-105"
TRAINS = "06.01"
THREAD = "cs105_status"

FOUND = []  # why: the CS-105's NodeID, kept between passes; cleared when it does not answer, so a replaced unit is found again


def _iface():
    for memo in jmri.InstanceManager.getList(jmri.jmrix.can.CanSystemConnectionMemo):
        try:
            iface = memo.get(OlcbInterface)
        except (Exception, java.lang.Throwable):
            iface = None
        if iface is not None:
            return iface
    return None


def _find(store):
    for memo in store.getNodeMemos():
        node = memo.getNodeID()
        if str(node).startswith(TRAINS):
            continue
        ident = memo.getSimpleNodeIdent()
        if ident is not None and MODEL in (ident.getModelName() or ""):
            return node
    return None


def _cs105(store):
    if FOUND:
        return FOUND[0]
    node = _find(store)
    if node is None:
        time.sleep(WAIT)  # why: getSimpleNodeIdent above asked for any SNIP the store had not read
        node = _find(store)
    if node is not None:
        FOUND.append(node)
    return node


def _answers(iface, node):
    heard = []
    want = str(node)

    class Listener(MessageDecoder):
        def handleVerifiedNodeIDNumber(self, msg, sender):
            if str(msg.getSourceNodeID()) == want:
                heard.append(want)

    listener = Listener()
    iface.registerMessageListener(listener)
    try:
        iface.getOutputConnection().put(VerifyNodeIDNumberAddressedMessage(iface.getNodeId(), node), None)
        time.sleep(WAIT)
    finally:
        iface.unRegisterMessageListener(listener)
    return bool(heard)


def status():
    iface = _iface()
    if iface is None:
        return "no-lcc"
    node = _cs105(iface.getNodeStore())
    if node is None:
        return "down"
    if _answers(iface, node):
        return "up"
    del FOUND[:]
    return "down"


def write(word, now):
    # why: temp name, then rename, so the build's reader never sees a half-written answer
    tmp = CACHE + ".tmp"
    out = open(tmp, "w")
    try:
        out.write("%s %d\n" % (word, int(now)))
    finally:
        out.close()
    os.rename(tmp, CACHE)


def one_pass():
    try:
        write(status(), time.time())
    except (Exception, java.lang.Throwable) as e:
        print("cs105_status: no answer written this pass: %s" % (e,))


def _loop():
    time.sleep(FIRST)
    while True:
        one_pass()
        time.sleep(INTERVAL)


if THREAD in [t.getName() for t in threading.enumerate()]:
    print("cs105_status already running")
else:
    _t = threading.Thread(target=_loop, name=THREAD)
    _t.setDaemon(True)
    _t.start()
    print("cs105_status started: CS-105 status read every %d s into %s" % (INTERVAL, CACHE))
