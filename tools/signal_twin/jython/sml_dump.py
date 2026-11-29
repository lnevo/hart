# JMRI Jython, run by the signal twin's profile only: dump every Signal Mast Logic pair as JMRI resolved it.
#
# The twin's SML pairs use the Layout Editor (useLayoutEditor), so their protected blocks and turnouts exist only
# inside JMRI once layout-block routing has settled. This script waits for that, then writes each pair's blocks,
# turnouts, sensors and masts with the states the logic requires to sml_dump.json in the profile folder. It reads
# only: it sets no bean, starts no connection and stores nothing. A failure writes sml_dump.error instead.

import json
import os
import time
import traceback

import jmri
from java.lang import Thread

WAIT_S = 240
STABLE_S = 4
OUT = os.path.join(jmri.util.FileUtil.getProfilePath(), "sml_dump.json")


def _log(msg):
    print("sml_dump: %s" % (msg,))


def _write(path, text):
    tmp = path + ".tmp"
    f = open(tmp, "w")
    f.write(text)
    f.close()
    os.rename(tmp, path)


def _items(sml, dest, getter, state_getter, auto):
    out = []
    try:
        beans = getattr(sml, getter)(dest)
    except Exception as e:
        return [{"error": "%s: %s" % (getter, e)}]
    for bean in beans:
        item = {"name": bean.getDisplayName(), "system": bean.getSystemName(), "auto": auto}
        try:
            item["state"] = getattr(sml, state_getter)(bean, dest)
        except Exception as e:
            item["error"] = "%s: %s" % (state_getter, e)
        if hasattr(bean, "getSensor"):
            sensor = bean.getSensor()
            item["sensor"] = sensor.getSystemName() if sensor is not None else None
        out.append(item)
    return out


def _snapshot(smlm):
    pairs = []
    for sml in smlm.getSignalMastLogicList():
        for dest in sml.getDestinationList():
            pairs.append({
                "source": sml.getSourceMast().getDisplayName(),
                "source_system": sml.getSourceMast().getSystemName(),
                "dest": dest.getDisplayName(),
                "enabled": bool(sml.isEnabled(dest)),
                "use_layout_editor": bool(sml.useLayoutEditor(dest)),
                "blocks": _items(sml, dest, "getAutoBlocks", "getAutoBlockState", True)
                + _items(sml, dest, "getBlocks", "getBlockState", False),
                "turnouts": _items(sml, dest, "getAutoTurnouts", "getAutoTurnoutState", True)
                + _items(sml, dest, "getTurnouts", "getTurnoutState", False),
                "sensors": _items(sml, dest, "getSensors", "getSensorState", False),
                "masts": _items(sml, dest, "getAutoMasts", "getAutoSignalMastState", True)
                + _items(sml, dest, "getSignalMasts", "getSignalMastState", False),
            })
    return pairs


def _worker():
    lbm = jmri.InstanceManager.getDefault(jmri.jmrit.display.layoutEditor.LayoutBlockManager)
    smlm = jmri.InstanceManager.getDefault(jmri.SignalMastLogicManager)
    deadline = time.time() + WAIT_S
    while not lbm.routingStablised():
        if time.time() > deadline:
            _write(OUT[:-len(".json")] + ".partial.json", json.dumps(_snapshot(smlm), sort_keys=True))
            editors = jmri.InstanceManager.getDefault(jmri.jmrit.display.EditorManager)
            panels = editors.getAll(jmri.jmrit.display.layoutEditor.LayoutEditor)
            raise RuntimeError("layout block routing did not settle in %s s (advanced routing %s, %s Layout Editor "
                               "panels, %s layout blocks)" % (WAIT_S, lbm.isAdvancedRoutingEnabled(), panels.size(),
                                                              lbm.getNamedBeanSet().size()))
        Thread.sleep(500)
    deadline = max(deadline, time.time() + 30)  # the stability wait gets its own time when routing settles late
    last, since = None, time.time()
    while True:
        text = json.dumps(_snapshot(smlm), sort_keys=True)
        if text != last:
            last, since = text, time.time()
        elif time.time() - since >= STABLE_S:
            break
        if time.time() > deadline:
            raise RuntimeError("the Signal Mast Logic did not settle in %s s" % WAIT_S)
        Thread.sleep(1000)
    _write(OUT, last)
    _log("wrote %s" % OUT)


def _run():
    try:
        _worker()
    except Exception as e:
        traceback.print_exc()
        _write(OUT[:-len(".json")] + ".error", "%s\n" % e)


worker = Thread(_run)
worker.setName("signal-twin-sml-dump")
worker.setDaemon(True)
worker.start()
