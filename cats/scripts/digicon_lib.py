#!/usr/bin/env hart-python
"""Desk helpers shared by build_cats_panel.py, cats_turnout_io.py and digicon_trace.py."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import occupancy_bindings  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402

ROOT = paths.REPO_ROOT
HART = paths.TABLES_XML

TRACK_ENDS = {
    "HORIZONTAL": frozenset({"LEFT", "RIGHT"}),
    "VERTICAL": frozenset({"TOP", "BOTTOM"}),
    "UPPERSLASH": frozenset({"LEFT", "TOP"}),
    "LOWERSLASH": frozenset({"RIGHT", "BOTTOM"}),
    "UPPERBACKSLASH": frozenset({"RIGHT", "TOP"}),
    "LOWERBACKSLASH": frozenset({"LEFT", "BOTTOM"}),
}


def points_edge(tracks: list[str]) -> str | None:
    if len(tracks) != 2:
        return None
    shared = TRACK_ENDS[tracks[0]] & TRACK_ENDS[tracks[1]]
    return next(iter(shared)) if len(shared) == 1 else None


def cell_edges(tracks: list[str]) -> list[str]:
    used: set[str] = set()
    for t in tracks:
        used |= TRACK_ENDS[t]
    return [e for e in ("LEFT", "RIGHT", "TOP", "BOTTOM") if e in used]


def load_disciplines(devices_path: Path | None = None) -> dict[str, str]:
    """{block name: CATS discipline} of the block rows of the device master (`devices_path`, its generated file;
    default the repo's) with a cats_discipline (hartlib.layout.occupancy_bindings). YARD, which CATS does not know, is
    written as CTC."""
    out: dict[str, str] = {}
    for row in occupancy_bindings.rows(devices_path):
        disc = (row["cats_discipline"] or "CTC").upper()
        if disc not in {"UNDEFINED", "ABS", "APB", "CTC", "DTC"}:
            disc = "CTC"
        out[row["block_user_name"]] = disc
    return out


def load_occupancy(root: ET.Element | None = None, devices_path: Path | None = None) -> dict[str, tuple[str, str]]:
    root = root if root is not None else tables.read(HART)
    sensor_addr: dict[str, str] = {}
    for s in tables.sensors(root):
        sn = s.get("systemName") or s.findtext("systemName") or ""
        un = (s.findtext("userName") or "").strip()
        if sn.startswith("M2S") and un:
            sensor_addr[un] = sn[3:]
    out: dict[str, tuple[str, str]] = {}
    for lb in tables.layout_blocks(root):
        un = (lb.findtext("userName") or "").strip()
        occ = (lb.get("occupancysensor") or "").strip()
        if un and occ and occ in sensor_addr:
            out[un] = (sensor_addr[occ], occ)
    for row in occupancy_bindings.rows(devices_path):  # the same master load_disciplines reads
        name, sens = row["block_user_name"], row["occupancy_sensor_user_name"]
        if name not in out and sens in sensor_addr:
            out[name] = (sensor_addr[sens], sens)
    return out


def ensure_mqtt(root: ET.Element) -> None:
    last = list(root.findall("JMRINAME"))[-1]
    idx = list(root).index(last)
    for prefix, xtype, cls in (
        ("M2S", "Sensor", "jmri.jmrix.mqtt.MqttSensorManager"),
        ("M2T", "Turnout", "jmri.jmrix.mqtt.MqttTurnoutManager"),
        # M2R omitted — see wire_occupancy TRAINREPORTER note
    ):
        if any(j.get("JMRIPREFIX") == prefix for j in root.findall("JMRINAME")):
            continue
        el = ET.Element("JMRINAME", {"JMRIPREFIX": prefix, "XMLTYPE": xtype})
        el.text = cls
        idx += 1
        root.insert(idx, el)


def wire_occupancy(root: ET.Element, occ: dict[str, tuple[str, str]]) -> None:
    for b in root.iter("BLOCK"):
        name = b.get("NAME")
        if not name or name not in occ:
            continue
        for child in list(b):
            if child.tag in ("OCCUPIEDSPEC", "UNOCCUPIEDSPEC", "TRAINREPORTER"):
                b.remove(child)
        addr, uname = occ[name]
        # CATS SensorAdapter polarity is inverted vs JMRI names:
        #   IOSPEC "close" → trigger KnownState ACTIVE (2)
        #   IOSPEC "throw" → trigger KnownState INACTIVE (4)
        # MQTT occupancy ACTIVE must therefore use "close" for OCCUPIEDSPEC.
        oc = ET.SubElement(b, "OCCUPIEDSPEC")
        ios = ET.SubElement(oc, "IOSPEC", {"DECADDR": addr, "JMRIPREFIX": "M2S", "USER_NAME": uname})
        ios.text = "close"
        uoc = ET.SubElement(b, "UNOCCUPIEDSPEC")
        ios2 = ET.SubElement(uoc, "IOSPEC", {"DECADDR": addr, "JMRIPREFIX": "M2S"})
        ios2.text = "throw"
