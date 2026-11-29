# JMRI Jython, run by the signal twin's profile only when scenarios.py has --probe: report one Signal Mast Logic
# pair's own state on request.
#
# The JSON server reports a mast's aspect but nothing of its Signal Mast Logic, so this script answers requests the
# scenarios write as files. It watches probe/ in the profile folder; for each request-<n>.json ({"source", "dest"},
# mast user or system names) it writes reply-<n>.json with: the destination's enabled, active and valid flags, the
# source's active destination and every destination's flags, the maximum speed of the path, both masts' aspect, held
# and lit, the facing and protecting layout blocks with their sensors and the other layout blocks on the same sensor,
# and each block, turnout, sensor and mast the pair requires with the state it requires and the state it has. It
# reads only, through stock getters: it sets no bean, starts no connection and stores nothing. A request that fails
# gets {"error": ...} in its reply; a failure of the loop itself writes probe/serve.error and ends it.

import json
import os
import traceback

import jmri
from java.lang import Thread

POLL_MS = 200
FOLDER = os.path.join(jmri.util.FileUtil.getProfilePath(), "probe")
ERROR = "serve.error"      # written when the request loop itself fails; probe.py reads it


def _write(path, text):
    tmp = path + ".tmp"
    f = open(tmp, "w")
    f.write(text)
    f.close()
    os.rename(tmp, path)


def _safe(fn, *args):
    try:
        value = fn(*args)
    except Exception as e:
        return {"error": "%s" % (e,)}
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return "%s" % (value,)


def _name(bean):
    return bean.getDisplayName() if bean is not None else None


def _sensor_users(lbm):
    users = {}
    for lb in lbm.getNamedBeanSet():
        sensor = lb.getOccupancySensorName()
        if sensor:
            users.setdefault(sensor, []).append(lb.getDisplayName())
    return users


def _layout_block(sml, getter, users, *args):
    try:
        lb = getattr(sml, getter)(*args)
    except Exception as e:
        return {"error": "%s: %s" % (getter, e)}
    if lb is None:
        return None
    out = {"name": lb.getDisplayName(), "occupancy": _safe(lb.getOccupancy)}
    sensor = lb.getOccupancySensor()
    if sensor is not None:
        out["sensor"] = sensor.getSystemName()
        out["sensor_state"] = sensor.getKnownState()
        shared = set()
        for key in (sensor.getSystemName(), sensor.getUserName()):
            shared.update(users.get(key, []))
        shared.discard(lb.getDisplayName())
        if shared:
            out["sensor_shared_with"] = sorted(shared)
    block = lb.getBlock()
    if block is not None:
        out["block_state"] = block.getState()
    return out


def _mast(mast):
    return {"name": mast.getDisplayName(), "aspect": mast.getAspect(), "held": bool(mast.getHeld()),
            "lit": bool(mast.getLit())}


def _checks(sml, dest, kind, getter, want_getter, have, auto):
    out = []
    try:
        beans = getattr(sml, getter)(dest)
    except Exception as e:
        return [{"kind": kind, "error": "%s: %s" % (getter, e)}]
    for bean in beans:
        item = {"kind": kind, "name": bean.getDisplayName(), "auto": auto}
        try:
            item["want"] = getattr(sml, want_getter)(bean, dest)
            item["have"] = have(bean)
            if kind == "block" and bean.getSensor() is not None:
                item["sensor"] = bean.getSensor().getSystemName()
        except Exception as e:
            item["error"] = "%s" % (e,)
        out.append(item)
    return out


def _probe(request):
    smm = jmri.InstanceManager.getDefault(jmri.SignalMastManager)
    smlm = jmri.InstanceManager.getDefault(jmri.SignalMastLogicManager)
    lbm = jmri.InstanceManager.getDefault(jmri.jmrit.display.layoutEditor.LayoutBlockManager)
    source, dest = smm.getSignalMast(request["source"]), smm.getSignalMast(request["dest"])
    if source is None or dest is None:
        return {"error": "no signal mast named %s" % (request["source"] if source is None else request["dest"])}
    sml = smlm.getSignalMastLogic(source)
    if sml is None:
        return {"error": "no Signal Mast Logic from %s" % source.getDisplayName()}
    users = _sensor_users(lbm)
    active = sml.getActiveDestination()
    return {
        "source": _mast(source), "dest": _mast(dest),
        "enabled": _safe(sml.isEnabled, dest), "active": _safe(sml.isActive, dest),
        "valid": _safe(sml.isDestinationValid, dest),
        "active_destination": _name(active),
        "destinations": [{"name": d.getDisplayName(), "enabled": _safe(sml.isEnabled, d),
                          "active": _safe(sml.isActive, d)} for d in sml.getDestinationList()],
        "max_speed": _safe(sml.getMaximumSpeed, dest),
        "facing_block": _layout_block(sml, "getFacingBlock", users),
        "protecting_block": _layout_block(sml, "getProtectingBlock", users, dest),
        "checks": _checks(sml, dest, "block", "getAutoBlocks", "getAutoBlockState", lambda b: b.getState(), True)
        + _checks(sml, dest, "block", "getBlocks", "getBlockState", lambda b: b.getState(), False)
        + _checks(sml, dest, "turnout", "getAutoTurnouts", "getAutoTurnoutState", lambda t: t.getKnownState(), True)
        + _checks(sml, dest, "turnout", "getTurnouts", "getTurnoutState", lambda t: t.getKnownState(), False)
        + _checks(sml, dest, "sensor", "getSensors", "getSensorState", lambda s: s.getKnownState(), False)
        + _checks(sml, dest, "mast", "getAutoMasts", "getAutoSignalMastState", lambda m: m.getAspect(), True)
        + _checks(sml, dest, "mast", "getSignalMasts", "getSignalMastState", lambda m: m.getAspect(), False),
    }


def _serve():
    if not os.path.isdir(FOLDER):
        os.makedirs(FOLDER)
    try:
        _loop()
    except Exception as e:
        traceback.print_exc()
        _write(os.path.join(FOLDER, ERROR), "%s\n" % (e,))


def _loop():
    while True:
        for name in sorted(os.listdir(FOLDER)):
            if not (name.startswith("request-") and name.endswith(".json")):
                continue
            reply = os.path.join(FOLDER, "reply-" + name[len("request-"):])
            if os.path.exists(reply):
                continue
            try:
                f = open(os.path.join(FOLDER, name))
                request = json.loads(f.read())
                f.close()
                out = _probe(request)
            except Exception as e:
                traceback.print_exc()
                out = {"error": "%s" % (e,)}
            _write(reply, json.dumps(out, sort_keys=True))
        Thread.sleep(POLL_MS)


worker = Thread(_serve)
worker.setName("signal-twin-sml-probe")
worker.setDaemon(True)
worker.start()
