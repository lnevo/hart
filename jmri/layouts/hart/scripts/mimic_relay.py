# mimic_relay.py - publishes LCOS-style feedback for the JMRI-hosted mimic page.
#
# The page (preference:web/mimic/, served at /web/mimic/) reads layout state through
# the JMRI JSON WebSocket. To fake LCOS feedback it writes one request into memory
# IMHART_MIMIC; this script publishes each line of it, retained, through JMRI's own
# MQTT connection, exactly as the old Mac mimic (tools/mqtt-mimic) did with
# mosquitto_pub -r.
#
# A request is "<sequence>\n<topic> <payload>\n<topic> <payload>...". The sequence
# makes every request a new memory value, so a repeated click still fires. "<sequence>\nping"
# asks whether the relay is listening. Every request is answered by replacing the value
# with "ack <sequence>", so the page knows the relay heard it and a PanelPro Store only
# ever saves that short value.
#
# Only these are ever published:
#   track/sensor/<digits>   ACTIVE | INACTIVE
#   track/turnout/<digits>  CLOSED | THROWN
# Anything else, track/cmd/... included, is dropped. This never moves a motor.
# track/sensor/1567 is dropped too: it is the LCOS link lamp itself, and the check below reads it.
#
# Fake feedback is only for a layout that is off (R74 point 5). A request is published only when
# the LCOS link lamp (sensor M2S1567) reads exactly INACTIVE and track power does not read ON;
# anything else (ACTIVE, UNKNOWN, INCONSISTENT, no sensor, an error) refuses, and the request is
# answered "nak <sequence> <reason>" and publishes nothing. Who may drive the page is checked on
# the Mac (the Yardmaster guard): the Pi cannot read the flag.
# Runs from the Pi Start Up. Python 2 (Jython) and 3 compatible; no print_function.

import re

import jmri
from java.beans import PropertyChangeListener

MEMORY = "IMHART_MIMIC"
MAX_LINES = 500
_LINE = re.compile(r"^track/(sensor|turnout)/([0-9]{1,6}) ([A-Z]+)$")
LINK_SENSOR = "M2S1567"  # the LCOS link lamp: ACTIVE = the layout nodes are up
LINK_TOPIC_ADDR = "1567"  # its topic track/sensor/1567: never published from here
_ALLOWED = {
    "sensor": ("ACTIVE", "INACTIVE"),
    "turnout": ("CLOSED", "THROWN"),
}


def _lines(value):
    if value is None:
        return []
    try:
        text = u"%s" % (value,)
    except Exception:
        return []
    return [l.strip() for l in text.splitlines() if l.strip()]


def is_request(value):
    """A page request: first line a sequence number (acks start with "ack")."""
    lines = _lines(value)
    return bool(lines) and lines[0].isdigit()


def parse_request(value):
    """Return ([(topic, payload)...], rejected_count) for one memory value."""
    lines = _lines(value)
    if not lines:
        return [], 0
    body = [l for l in lines[1:] if l != "ping"]  # first line is the sequence
    good = []
    rejected = 0
    for line in body[:MAX_LINES]:
        m = _LINE.match(line)
        if m is None or m.group(3) not in _ALLOWED[m.group(1)]:
            rejected += 1
            continue
        if m.group(1) == "sensor" and int(m.group(2)) == int(LINK_TOPIC_ADDR):
            rejected += 1
            continue
        good.append(("track/%s/%s" % (m.group(1), m.group(2)), str(m.group(3))))
    rejected += max(0, len(body) - MAX_LINES)
    return good, rejected


def _mqtt_adapter():
    try:
        memo = jmri.InstanceManager.getDefault(jmri.jmrix.mqtt.MqttSystemConnectionMemo)
        if memo is None:
            return None
        return memo.getMqttAdapter()
    except Exception:
        return None


def _publish(adapter, topic, payload):
    # Feedback is retained, as real LCOS feedback is. The three-argument publish needs
    # JMRI 5.9.1 or later (hosts run 5.16); on an older JMRI the call raises and handle()
    # reports it as a failed publish. There is no two-argument fallback.
    adapter.publish(topic, payload, True)


class Refused(Exception):
    """A request the layout state does not allow; the message is the reason."""


def refusal():
    """Why fake feedback must not be published now, or "" when the layout is off."""
    try:
        sensor = sensors.getSensor(LINK_SENSOR)  # noqa: F821 - JMRI Jython global
        if sensor is None:
            return "the LCOS link sensor %s is missing" % LINK_SENSOR
        if sensor.getKnownState() != jmri.Sensor.INACTIVE:
            return "the LCOS link is not down (%s is not INACTIVE): the layout is on or its state is unknown" % LINK_SENSOR
        power = jmri.InstanceManager.getNullableDefault(jmri.PowerManager)
        if power is not None and power.getPower() == jmri.PowerManager.ON:
            return "track power is on"
    except Exception as exc:
        return "the layout state cannot be read (%s)" % (exc,)
    return ""


def handle(value, adapter=None):
    """Publish one request. Returns the number of messages sent."""
    good, rejected = parse_request(value)
    if rejected:
        print("mimic_relay: dropped %d line(s) that are not LCOS feedback" % rejected)
    if not good:
        return 0
    why = refusal()
    if why:
        print("mimic_relay: refused, nothing published: %s" % why)
        raise Refused(why)
    adapter = adapter or _mqtt_adapter()
    if adapter is None:
        print("mimic_relay: no MQTT connection, nothing published")
        return 0
    sent = 0
    for topic, payload in good:
        try:
            _publish(adapter, topic, payload)
            sent += 1
        except Exception as exc:
            print("mimic_relay: publish failed %s %s: %s" % (topic, payload, exc))
    return sent


class _Listener(PropertyChangeListener):
    hart_mimic_relay = True  # marks our listener so a re-run can find and replace it

    def propertyChange(self, event):
        if event.getPropertyName() != "value" or not is_request(event.getNewValue()):
            return
        reply = "ack "
        why = ""
        try:
            handle(event.getNewValue())
        except Refused as exc:
            reply = "nak "
            why = " " + str(exc).replace("\n", " ")
        except Exception as exc:
            print("mimic_relay: request failed: %s" % (exc,))
        try:
            event.getSource().setValue(reply + _lines(event.getNewValue())[0] + (why if reply == "nak " else ""))
        except Exception as exc:
            print("mimic_relay: ack failed: %s" % (exc,))


def install():
    # tables.xml stores the memory, so it is normally already there; create it only if missing.
    memory = memories.getMemory(MEMORY)  # noqa: F821 - JMRI Jython global
    if memory is None:
        memory = memories.newMemory(MEMORY, "Mimic relay")  # noqa: F821
        print("mimic_relay: created %s, missing from the tables file" % MEMORY)
    for old in list(memory.getPropertyChangeListeners()):
        if getattr(old, "hart_mimic_relay", False):
            memory.removePropertyChangeListener(old)
    memory.addPropertyChangeListener(_Listener())
    print("mimic_relay: listening on %s" % MEMORY)
    return memory


install()
