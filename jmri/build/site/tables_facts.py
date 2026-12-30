"""The facts about the JMRI tables file that behind/tables-file.html states; www/scripts/tables_page.py writes
them out."""

from __future__ import annotations

import collections
import html
import re
import sys
from pathlib import Path
from typing import TypedDict, cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import xml.etree.ElementTree as ET  # noqa: E402

from hartlib.layout import bands, devices, level_devices, levels, permanent_numbers  # noqa: E402
import tables_data  # noqa: E402
from hartlib.layout import parked, railroad_facts  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402

# Hand-picked examples, by permanent number. Each must still exist in the file in the form the page describes.
EXAMPLE_SENSOR = "N0096"  # the sensor of this block
EXAMPLE_BLOCK = "N0057"  # an OS block
# The switch facts (ADR-021): the example block's closed and thrown legs, which JMRI's paths follow. The generated
# tables.xml stores no block paths (ADR-029: JMRI works them out from the panel when it loads the file).
SWITCHES = paths.LAYOUT_DATA / "switches.csv"
EXAMPLE_SML = ("N0193", "N0181")
EXAMPLE_TURNOUT = "N0049"
EXAMPLE_DETECTORS: tuple[str, ...] = ()  # none is shared since the yard throats went (2026-11-20)


class PageError(Exception):
    pass


class Block(TypedDict):
    name: str
    sensor: str
    turnout: str
    closed: str
    thrown: str


class Clear(TypedDict):
    name: str
    count: int
    turnouts: int
    thrown: list[str]  # switch numbers


class LogixNG(TypedDict):
    name: str
    rows: list[tuple[str, str, str]]  # ConditionalNG, window or script, its title or file


class Parked(TypedDict):
    sections: list[str]
    panel: str | None


class Facts(TypedDict):
    version: str
    bytes: int
    lines: int
    sections: list[tuple[str, int, str]]  # tag, bytes, panel name
    parked: list[str]
    parkedFeatures: dict[str, Parked]
    bandPanels: dict[str, str]
    layoutBlocks: int
    detectors: int
    paths: int
    sharedCount: int
    sharedExamples: list[tuple[str, list[str]]]
    sensor: tuple[str, str, str]  # system name, user name, comment
    block: Block
    sml: dict[str, str]  # src, dst and the destination's flags, by their tables.xml names
    turnout: tuple[str, str, str]  # user name, sensor1, sensor2
    ctcColumns: int
    logix: int
    logixng: LogixNG
    clear: Clear


def _sections(raw: bytes) -> list[tuple[str, int, str]]:
    found = [
        (m.start(), m.group(1).decode(), m.group(2)) for m in re.finditer(rb"\n  <([A-Za-z]+)((?:\s[^>]*)?)/?>", raw)
    ]
    if not found:
        raise PageError("tables.xml: no top-level sections found")
    out = []
    for i, (start, tag, attrs) in enumerate(found):
        end = found[i + 1][0] if i + 1 < len(found) else raw.rindex(b"</layout-config>")
        name = re.search(rb'\sname="([^"]*)"', attrs) if tag in ("paneleditor", "LayoutEditor") else None
        out.append((tag, end - start, html.unescape(name.group(1).decode()) if name else ""))
    return out


def _one(items: list[ET.Element], what: str) -> ET.Element:
    if len(items) != 1:
        raise PageError(f"tables.xml: expected one {what}, found {len(items)}")
    return items[0]


def facts(raw: bytes, root: ET.Element) -> Facts:
    f: dict = {
        "version": _version(root),
        "bytes": len(raw),
        "lines": raw.count(b"\n") + (0 if raw.endswith(b"\n") else 1),
    }
    f.update(_layout(raw, root))
    f.update(_detectors(root))
    f.update(_examples(root))
    ctc = root.find("ctcdata")
    if ctc is None and "uss" in parked.PARKED:  # the CTC data is parked with the USS CTC machine
        ctc = next((t.find("ctcdata") for t in parked.read().iter("tables") if t.find("ctcdata") is not None), None)
    f["ctcColumns"] = len(ctc.findall("ctcCodeButtonData")) if ctc is not None else 0
    f["logix"] = len(tables.section(root, "logixs", "logix"))
    f.update(_logixng(root))
    return cast(Facts, f)


def _version(root: ET.Element) -> str:
    jv = root.find("jmriversion")
    if jv is None:
        raise PageError("tables.xml: no <jmriversion>")
    ver = f"{jv.findtext('major')}.{jv.findtext('minor')}"
    if (jv.findtext("test") or "0") != "0":
        ver += f".{jv.findtext('test')}"
    modifier = (jv.findtext("modifier") or "").strip()
    if modifier:
        ver += modifier
    return ver


def _layout(raw: bytes, root: ET.Element) -> dict:
    secs = _sections(raw)
    if len(secs) != len(list(root)):
        raise PageError(f"tables.xml: found {len(secs)} sections by text but {len(list(root))} by XML")
    features = {
        f: {
            # its whole sections, and the Logix sections it empties (both Logix are parked)
            "sections": list(parked.WHOLE.get(f, ()) + (("logixs", "conditionals") if f in parked.LOGIX else ())),
            "panel": parked.PANELS[f][1] if f in parked.PANELS else None,
        }
        for f in sorted(parked.PARKED)
    }
    return {
        "sections": secs,
        "parked": sorted(parked.PARKED),
        "parkedFeatures": features,
        "bandPanels": bands.panel_titles(),
    }


def _detectors(root: ET.Element) -> dict:
    f: dict = {}
    blocks = tables.blocks(root)
    lbs = tables.layout_blocks(root)
    # A layout block may name its sensor by system or user name; count each sensor once.
    sensor_user = {
        e.findtext("systemName"): e.findtext("userName") or e.findtext("systemName") for e in tables.sensors(root)
    }
    users = collections.defaultdict(list)
    for lb in lbs:
        occ = lb.get("occupancysensor") or ""
        users[sensor_user.get(occ, occ)].append(lb.findtext("userName") or lb.findtext("systemName"))
    users.pop("", None)
    f["layoutBlocks"], f["detectors"] = len(lbs), len(users)
    f["paths"] = sum(len(b.findall("path")) for b in blocks)
    if f["paths"]:
        raise PageError(
            f"tables.xml stores {f['paths']} block paths; the generated file stores none (ADR-029), and "
            "the page says so"
        )
    shared = {d: u for d, u in users.items() if len(u) > 1}
    f["sharedCount"] = len(shared)
    f["sharedExamples"] = []
    for d in EXAMPLE_DETECTORS:
        if d not in shared:
            raise PageError(
                f"tables.xml: detector {d!r} is no longer shared by several layout blocks; pick another in EXAMPLE_DETECTORS"
            )
        f["sharedExamples"].append((d, shared[d]))
    return f


def _name(number: str, layer: str = "") -> str:
    """The user name now of the lower level device of a permanent number; of a block's sensor with layer occupancy."""
    where = "tables_facts.py's example"
    try:
        ident = permanent_numbers.id_now({"number": number}, permanent_numbers.read(), layer, "", where)
        return devices.name_of(devices.user_names(), levels.LOWER_TEXT, ident, where)
    except railroad_facts.FactsError as exc:
        raise PageError(str(exc)) from exc


def _example_sensor(root: ET.Element) -> tuple[str | None, str, str]:
    name = _name(EXAMPLE_SENSOR, "occupancy")
    s = _one([e for e in tables.sensors(root) if e.findtext("userName") == name], f"sensor named {name!r}")
    sensor = (s.findtext("systemName"), name, (s.findtext("comment") or "").strip())
    if not sensor[2]:
        raise PageError(f"tables.xml: sensor {name!r} has no comment, and the page quotes it")
    return sensor


def _example_block(root: ET.Element) -> dict:
    name = _name(EXAMPLE_BLOCK)
    b = _one([e for e in tables.blocks(root) if e.findtext("userName") == name], f"block named {name!r}")
    try:
        legs = [r for r in railroad_facts.read_switch_rows(SWITCHES) if r.os_block == name]
    except railroad_facts.FactsError as exc:
        raise PageError(str(exc)) from exc
    if len(legs) != 1:
        raise PageError(f"{SWITCHES.name}: block {name!r} no longer has one row with a closed and a thrown leg: {legs}")
    block = {
        "name": name,
        "sensor": b.findtext("occupancysensor") or "",
        "turnout": f"Switch {legs[0].switch}",
        "closed": legs[0].closed_leg,
        "thrown": legs[0].thrown_leg,
    }
    if not block["sensor"]:
        raise PageError(f"tables.xml: block {name!r} has no occupancy sensor")
    return block


def _example_sml(root: ET.Element) -> dict[str, str]:
    src, dst = map(_name, EXAMPLE_SML)
    sml = _one(
        [
            e
            for e in tables.section(root, "signalmastlogics", "signalmastlogic")
            if e.findtext("sourceSignalMast") == src
        ],
        f"Signal Mast Logic from {src!r}",
    )
    d = _one(
        [x for x in sml.findall("destinationMast") if x.findtext("destinationSignalMast") == dst],
        f"Signal Mast Logic destination {src!r} to {dst!r}",
    )
    keys = ("enabled", "useLayoutEditor", "useLayoutEditorTurnouts", "useLayoutEditorBlocks", "associatedSection")
    got = {"src": src, "dst": dst, **{k: (d.findtext(k) or "").strip() for k in keys}}
    section_names: set[str | None] | None = {
        n
        for e in tables.section(root, "sections", "section")
        for n in (e.findtext("systemName"), e.findtext("userName"))
    }
    if not got["associatedSection"] and "dispatcher" in parked.PARKED:
        # the Dispatcher's sections are parked (hartlib.layout.parked): the pair's section is named in the parked file
        got["associatedSection"], section_names = _parked_section(src, dst), None
    if section_names is not None and got["associatedSection"] not in section_names:
        raise PageError(f"tables.xml: section {got['associatedSection']!r} named by {src} to {dst} does not exist")
    return got


def _example_turnout(root: ET.Element) -> tuple[str, str | None, str | None]:
    name = _name(EXAMPLE_TURNOUT)
    t = _one([e for e in tables.turnouts(root) if e.findtext("userName") == name], f"turnout named {name!r}")
    if t.get("feedback") != "TWOSENSOR" or not (t.get("sensor1") and t.get("sensor2")):
        raise PageError(f"tables.xml: turnout {name!r} no longer reports through two sensors, as the page says")
    return (name, t.get("sensor1"), t.get("sensor2"))


def _examples(root: ET.Element) -> dict:
    return {
        "sensor": _example_sensor(root),
        "block": _example_block(root),
        "sml": _example_sml(root),
        "turnout": _example_turnout(root),
    }


def _clear_logixng(root: ET.Element, ngs: list[ET.Element], ng: ET.Element, cng: dict) -> dict:
    clear = _one([n for n in ngs if n is not ng], "LogixNG besides the Initialization Table's")
    cs = [cng.get(x.text) for x in clear.findall("ConditionalNGs/systemName")]
    try:
        sensors = level_devices.clear_sensors(root)
    except ValueError as exc:
        raise PageError(f"tables.xml: {exc}") from exc
    if (
        clear.findtext("systemName") != level_devices.CLEAR_LOGIXNG
        or len(cs) != 1
        or cs[0] is None
        or cs[0].findtext("Socket/systemName") != level_devices.CLEAR_MANY
        or not sensors
        or not all(level_devices.is_block_sensor(x) for x in sensors)
    ):
        raise PageError(
            f"tables.xml: LogixNG {clear.findtext('systemName')} no longer sets the main and upper "
            "block sensors clear, as the page says"
        )
    try:
        states = level_devices.turnout_states(root)
    except ValueError as exc:
        raise PageError(f"tables.xml: {exc}") from exc
    thrown = sorted(
        (t.removeprefix(level_devices.TURNOUT_PREFIX) for t, st in states.items() if st == "Thrown"),
        key=lambda n: (len(n), n),
    )
    return {
        "name": clear.findtext("userName") or clear.findtext("systemName"),
        "count": len(sensors),
        "turnouts": len(states),
        "thrown": thrown,
    }


def _action_row(c: ET.Element, sysname: str, a: ET.Element | None) -> tuple[str, str, str]:
    if a is None:
        raise PageError(f"tables.xml: ConditionalNG {sysname} has no connected action; the page lists one")
    if a.tag == "DisplayActionWindowManagement" and a.findtext("hideOrShow/enum") == "Hide":
        what = ("window", f"{a.findtext('jmriJFrameTitle')}")
    elif a.tag == "ActionScript" and a.findtext("operationType") == "RunScript":
        what = ("script", (a.findtext("script") or "").rsplit("/", 1)[-1])
    else:
        raise PageError(f"tables.xml: ConditionalNG {sysname} has a {a.tag} action the page does not describe")
    return (c.findtext("userName") or sysname, *what)


def _init_logixng(ng: ET.Element, cng: dict, acts: dict) -> dict:
    ng_sys = ng.findtext("systemName")
    rows = []
    listed = ng.find("ConditionalNGs")
    for sysname in [x.text for x in listed.findall("systemName")] if listed is not None else []:
        c = cng.get(sysname)
        if c is None:
            raise PageError(f"tables.xml: LogixNG {ng_sys} lists ConditionalNG {sysname}, which does not exist")
        socks = c.findall("Socket")
        if len(socks) != 1:
            raise PageError(f"tables.xml: ConditionalNG {sysname} has {len(socks)} actions; the page says one each")
        rows.append(_action_row(c, str(sysname), acts.get(socks[0].findtext("systemName") or "")))
    scripts = sum(1 for r in rows if r[1] == "script" and r[2])
    if scripts != 2:
        raise PageError(f"tables.xml: the page says two ConditionalNGs run a script; {scripts} do")
    return {"name": ng.findtext("userName") or ng_sys, "rows": rows}


def _logixng(root: ET.Element) -> dict:
    init = [
        x.text
        for m in root.findall("LogixNGs")
        for it in m.findall("InitializationTable")
        for x in it.findall("LogixNG")
    ]
    ngs = tables.section(root, "LogixNGs", "LogixNG")
    ng = _one([n for n in ngs if n.findtext("systemName") in init], "LogixNG in the Initialization Table")
    cng = {c.findtext("systemName"): c for c in tables.section(root, "LogixNGConditionalNGs", "ConditionalNG")}
    acts = {a.findtext("systemName"): a for m in root.findall("LogixNGDigitalActions") for a in m}
    clear = _clear_logixng(root, ngs, ng, cng)
    return {"clear": clear, "logixng": _init_logixng(ng, cng, acts)}


def _parked_section(src: str, dst: str) -> str:
    for b in parked.read().iter("binding"):
        if (b.get("element"), b.get("ident"), b.get("destination"), b.get("child")) == (
            "signalmastlogic",
            src,
            dst,
            "associatedSection",
        ):
            return b.get("value") or ""
    raise PageError(
        f"the parked file names no section for the Signal Mast Logic {src} to {dst}; pick another EXAMPLE_SML"
    )


def gather(src: Path = tables_data.SRC) -> Facts:
    return facts(*tables_data.load(src))
