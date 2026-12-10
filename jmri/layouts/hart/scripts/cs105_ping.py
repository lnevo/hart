"""Is the TCS CS-105 on the LCC bus? Runs inside the Pi's JMRI through jmri_cmd_watcher (factory/status/layout.py).

Read-only: one OpenLCB Verify Node ID (global) message, which every node answers with its node ID and which changes
nothing. Nodes that answer within WAIT seconds are checked against JMRI's node store for the CS-105's SNIP model
name, as the roster sync does; a node whose SNIP JMRI has not read yet is asked for it once. Train nodes
(06.01...) are hosted by the CS-105 itself and are left out.

RESULT is "<token> up <node id> <n>", "<token> down <n>" or "<token> no-lcc", n being how many nodes answered (0 with
other LCC boards on the bus means the ping itself did not work). The token (TOKEN, set by the caller) lets the
caller tell this answer from another command's in the shared channel.
"""
import time

import jmri
from org.openlcb import MessageDecoder, NodeID, OlcbInterface, VerifyNodeIDNumberGlobalMessage

TOKEN = "__TOKEN__"
WAIT = 2.0


def _iface():
    for memo in jmri.InstanceManager.getList(jmri.jmrix.can.CanSystemConnectionMemo):
        try:
            iface = memo.get(OlcbInterface)
        except Exception:
            iface = None
        if iface is not None:
            return iface
    return None


def _model(store, node):
    ident = store.getSimpleNodeIdent(NodeID(node))
    return (ident.getModelName() or "") if ident is not None else ""


SEEN = set()


def _ping(iface):
    seen = SEEN

    class Listener(MessageDecoder):
        def handleVerifiedNodeIDNumber(self, msg, sender):
            seen.add(str(msg.getSourceNodeID()))

    listener = Listener()
    iface.registerMessageListener(listener)
    try:
        iface.getOutputConnection().put(VerifyNodeIDNumberGlobalMessage(iface.getNodeId()), None)
        time.sleep(WAIT)
    finally:
        iface.unRegisterMessageListener(listener)
    store = iface.getNodeStore()
    others = [n for n in seen if not n.startswith("06.01")]
    for n in others:
        if "CS-105" in _model(store, n):
            return n
    if others:
        time.sleep(WAIT)  # getSimpleNodeIdent above asked for any SNIP JMRI had not read
        for n in others:
            if "CS-105" in _model(store, n):
                return n
    return None


_IFACE = _iface()
if _IFACE is None:
    RESULT = "%s no-lcc" % TOKEN
else:
    _CS = _ping(_IFACE)
    RESULT = "%s up %s %d" % (TOKEN, _CS, len(SEEN)) if _CS else "%s down %d" % (TOKEN, len(SEEN))
