"""What the JMRI tables file says about itself: the facts behind behind/tables-file.html.

facts() reads tables.xml (as bytes and parsed) into the sections table, the layout blocks and detectors, the
hand-picked examples the page quotes and the LogixNGs. tables_page.py turns them into the page's regions.

A section or panel the page does not describe, or a named example that no longer exists in the file in the form the
prose describes, stops the build with a PageError. Fix the page text or the example name.
"""

from __future__ import annotations

import collections
import html
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import TypedDict, cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import xml.etree.ElementTree as ET  # noqa: E402

from hartlib.layout import level_devices  # noqa: E402
from hartlib.layout import parked, railroad_facts  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402

# Hand-picked examples. Each must still exist in the file in the form the page describes.
EXAMPLE_SENSOR = "BS K-1"
EXAMPLE_BLOCK, EXAMPLE_BLOCK_TURNOUT = "OS Switch 13", "Switch 13"
# The switch facts (ADR-021): the example block's closed and thrown legs, which JMRI's paths follow. The generated
# tables.xml stores no block paths (ADR-029: JMRI works them out from the panel when it loads the file).
SWITCHES = paths.LAYOUT_DATA / "switches.csv"
EXAMPLE_SML = ("Mast 40LA", "Mast 24L")
EXAMPLE_TURNOUT = "Switch 35"
EXAMPLE_DETECTORS: tuple[str, ...] = ()  # none is shared since the yard throats went (2026-11-20)

# Top-level sections in groups. Consecutive sections of one group share a row on the page.
# A section not listed here stops the build: describe it before it reaches the page.
GROUPS = {
    "jmriversion": ("start", "JMRI version", "The version of JMRI that stored the file."),
    "sensors": (
        "objects",
        "Sensors",
        "Inputs: occupancy and switch feedback from the layout, plus internal flags and helpers.",
    ),
    "turnouts": (
        "objects",
        "Turnouts",
        "The switches, their DCC twins, and internal turnouts for the main and upper levels.",
    ),
    "memories": (
        "objects",
        "Memories",
        "Small stored values, such as the fast-clock time and the mimic page's requests.",
    ),
    "signalheads": ("objects", "Signal heads", "Virtual heads that carry each lamp's color."),
    "signalmasts": ("objects", "Signal masts", "The signals, real and virtual, all stock Basic."),
    "blocks": ("objects", "Blocks", "Stretches of track, each with an occupancy sensor and paths to its neighbours."),
    "layoutblocks": ("objects", "Layout blocks", "The Layout Editor's view of each block."),
    "sections": ("objects", "Sections", "Dispatcher track pieces, mostly made from pairs of masts."),
    "transits": ("objects", "Transits", "Whole moves that the Dispatcher builds from sections."),
    "routes": (
        "objects",
        "Routes",
        "Sets of switches thrown together. None since the yard-ladder buttons were retired.",
    ),
    "signalmastlogics": ("objects", "Signal Mast Logic", "The rules that set a mast from the track ahead."),
    "logixs": ("objects", "Logix", None),  # filled with the count
    "conditionals": ("objects", "Conditionals", "The conditions and actions inside those Logix."),
    "timebase": ("objects", "Fast clock", "The settings of JMRI's fast clock."),
    "LogixNGs": (
        "objects",
        "LogixNG",
        'Newer logic that <a href="#logixng">hides windows and clears the main and upper block sensors at startup</a>: the LogixNGs, their ConditionalNGs and their actions.',
    ),
    "LogixNGConditionalNGs": ("objects", "LogixNG", None),
    "LogixNGDigitalActions": ("objects", "LogixNG", None),
    "ctcdata": ("objects", "CTC data", "The USS CTC machine's code buttons and settings."),
    "entryexitpairs": ("objects", "Entry/Exit", "Pairs that line a route from a click on the panel."),
    "paneleditor": ("panels", None, None),
    "LayoutEditor": ("panels", None, None),
    "filehistory": ("end", "File history", "A short record of loads and stores."),
}
# What each panel is. A panel not listed here stops the build.
PANELS = {
    "USS CTC": "The lever machine, a Panel Editor screen.",
    "HART Railroad": "The track diagram, a Layout Editor panel.",
    "Staging Level": "The staging level alone, a copy of the track diagram; hidden when the file loads.",
    "Main Level": "The main level alone, a copy of the track diagram; hidden when the file loads.",
    "Upper Level": "The upper level alone, a copy of the track diagram; hidden when the file loads.",
    "Dispatcher System": "A Layout Editor panel drawn by the Dispatcher System package.",
}


class PageError(Exception):
    """The page and the file disagree in a way only a person can fix. build_tables_browser.page_text gives it as a
    BrowserDataError, which its main and the site build turn into the exit."""


class Row(TypedDict):
    """One row of the sections table: a group of top-level sections, a panel, or a parked section."""

    group: str
    label: str
    note: str | None  # None: the Logix row, whose note is the count
    share: float
    parked: bool


class Block(TypedDict):
    """The example block, its sensor, and the legs its switch leads to."""

    name: str
    sensor: str
    turnout: str
    closed: str
    thrown: str


class Clear(TypedDict):
    """The LogixNG that sets the main and upper block sensors clear."""

    name: str
    count: int
    turnouts: int
    thrown: str


class LogixNG(TypedDict):
    """The Initialization Table's LogixNG: (ConditionalNG, action kind, what it does, script name or "")."""

    name: str
    rows: list[tuple[str, str, str, str]]


class Facts(TypedDict):
    """Everything the page says about the file (facts()); regions() turns it into the page's text."""

    version: str
    bytes: int
    lines: int
    top: int
    rows: list[Row]
    share: dict[str, float]
    parked: list[str]
    panels: int
    largest: tuple[str, float]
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
    """Top-level sections in file order: (tag, bytes, panel name or "")."""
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
    """Everything the page says about the file, worked out from it."""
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
    missing = sorted(set(Facts.__annotations__) - set(f))
    if missing:
        raise PageError(f"{Path(__file__).name}: facts() did not work out {', '.join(missing)}")
    return cast(Facts, f)  # the parts fill it key by key; every key is checked just above


def _version(root: ET.Element) -> str:
    """The JMRI version the file was stored by, such as 5.13.1."""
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
    """The table of the file's top-level sections by group, with their shares of the file and the parked rows."""
    f: dict = {}
    secs = _sections(raw)
    if len(secs) != len(list(root)):
        raise PageError(f"tables.xml: found {len(secs)} sections by text but {len(list(root))} by XML")
    f["top"] = len(secs)
    total = sum(n for _, n, _ in secs)
    share: dict[str, float] = {}
    rows: list[Row] = []
    for tag, n, name in secs:
        if tag not in GROUPS:
            raise PageError(
                f"tables.xml has a top-level <{tag}> the page does not describe; add it to GROUPS in {Path(__file__).name}"
            )
        group, label, note = GROUPS[tag]
        share[group] = share.get(group, 0.0) + n / total
        if group == "panels":
            if name not in PANELS:
                raise PageError(
                    f"tables.xml has a panel {name!r} the page does not describe; add it to PANELS in {Path(__file__).name}"
                )
            label, note = name, PANELS[name]
        if label is None:
            raise PageError(f"GROUPS[{tag!r}] has no label and is not a panel")
        if rows and rows[-1]["group"] == group and rows[-1]["label"] == label:
            rows[-1]["share"] += n / total
            continue
        rows.append({"group": group, "label": label, "note": note, "share": n / total, "parked": False})
    _add_parked_rows(rows, parked.PARKED, {tag for tag, _n, _name in secs}, {name for _t, _n, name in secs if name})
    f["rows"], f["share"] = rows, dict(share)
    f["parked"] = sorted(parked.PARKED)
    f["panels"] = sum(1 for r in rows if r["group"] == "panels" and not r["parked"])
    biggest = max(rows, key=lambda r: r["share"])
    f["largest"] = (biggest["label"], biggest["share"])
    return f


def _detectors(root: ET.Element) -> dict:
    """Layout blocks and the detectors they share; the file stores no block paths."""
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


def _example_sensor(root: ET.Element) -> tuple[str | None, str, str]:
    s = _one(
        [e for e in tables.sensors(root) if e.findtext("userName") == EXAMPLE_SENSOR],
        f"sensor named {EXAMPLE_SENSOR!r}",
    )
    sensor = (s.findtext("systemName"), EXAMPLE_SENSOR, (s.findtext("comment") or "").strip())
    if not sensor[2]:
        raise PageError(f"tables.xml: sensor {EXAMPLE_SENSOR!r} has no comment, and the page quotes it")
    return sensor


def _example_block(root: ET.Element) -> dict:
    b = _one(
        [e for e in tables.blocks(root) if e.findtext("userName") == EXAMPLE_BLOCK], f"block named {EXAMPLE_BLOCK!r}"
    )
    try:
        legs = [
            r
            for r in railroad_facts.read_switch_rows(SWITCHES)
            if r.os_block == EXAMPLE_BLOCK and f"Switch {r.switch}" == EXAMPLE_BLOCK_TURNOUT
        ]
    except railroad_facts.FactsError as exc:
        raise PageError(str(exc)) from exc
    if len(legs) != 1:
        raise PageError(
            f"{SWITCHES.name}: block {EXAMPLE_BLOCK!r} no longer has one row with a closed and a thrown "
            f"leg for {EXAMPLE_BLOCK_TURNOUT!r}: {legs}"
        )
    block = {
        "name": EXAMPLE_BLOCK,
        "sensor": b.findtext("occupancysensor") or "",
        "turnout": EXAMPLE_BLOCK_TURNOUT,
        "closed": legs[0].closed_leg,
        "thrown": legs[0].thrown_leg,
    }
    if not block["sensor"]:
        raise PageError(f"tables.xml: block {EXAMPLE_BLOCK!r} has no occupancy sensor")
    return block


def _example_sml(root: ET.Element) -> dict[str, str]:
    src, dst = EXAMPLE_SML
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
    t = _one(
        [e for e in tables.turnouts(root) if e.findtext("userName") == EXAMPLE_TURNOUT],
        f"turnout named {EXAMPLE_TURNOUT!r}",
    )
    if t.get("feedback") != "TWOSENSOR" or not (t.get("sensor1") and t.get("sensor2")):
        raise PageError(
            f"tables.xml: turnout {EXAMPLE_TURNOUT!r} no longer reports through two sensors, as the page says"
        )
    return (EXAMPLE_TURNOUT, t.get("sensor1"), t.get("sensor2"))


def _examples(root: ET.Element) -> dict:
    """The example sensor, block, Signal Mast Logic and turnout the page quotes."""
    return {
        "sensor": _example_sensor(root),
        "block": _example_block(root),
        "sml": _example_sml(root),
        "turnout": _example_turnout(root),
    }


def _clear_logixng(root: ET.Element, ngs: list[ET.Element], ng: ET.Element, cng: dict) -> dict:
    """The LogixNG that sets the main and upper virtual block sensors clear, checked to still do so."""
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
        "thrown": ("Switches " + ", ".join(thrown[:-1]) + " and " + thrown[-1])
        if len(thrown) > 1
        else (f"Switch {thrown[0]}" if thrown else "none"),
    }


def _action_row(c: ET.Element, sysname: str, a: ET.Element | None) -> tuple[str, str, str, str]:
    """(ConditionalNG, action kind, what it does, script name or "") for ConditionalNG c and its connected action a."""
    if a is None:
        raise PageError(f"tables.xml: ConditionalNG {sysname} has no connected action; the page lists one")
    if a.tag == "DisplayActionWindowManagement" and a.findtext("hideOrShow/enum") == "Hide":
        what = ("Window Management", f"hides the {a.findtext('jmriJFrameTitle')} window", "")
    elif a.tag == "ActionScript" and a.findtext("operationType") == "RunScript":
        what = ("Run Script", "runs ", (a.findtext("script") or "").rsplit("/", 1)[-1])
    else:
        raise PageError(f"tables.xml: ConditionalNG {sysname} has a {a.tag} action the page does not describe")
    return (c.findtext("userName") or sysname, *what)


def _init_logixng(ng: ET.Element, cng: dict, acts: dict) -> dict:
    """The Initialization Table's LogixNG with a row for each of its ConditionalNGs and their single action."""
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
    if sum(1 for r in rows if r[3]) != 2:
        raise PageError(f"tables.xml: the page says two ConditionalNGs run a script; {sum(1 for r in rows if r[3])} do")
    return {"name": ng.findtext("userName") or ng_sys, "rows": rows}


def _logixng(root: ET.Element) -> dict:
    """Two LogixNGs: the one in the Initialization Table, its ConditionalNGs and their single actions; and the one
    that sets the main and upper virtual block sensors clear (hartlib.layout.startup_logixng.start_logixng)."""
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


def _add_parked_rows(rows: list[Row], features: Iterable[str], tags: set[str], panel_names: set[str]) -> None:
    """Put a row for each parked section and panel the file no longer holds in its place among `rows` (GROUPS and
    PANELS order), marked Parked, with no share of the file."""
    order = list(GROUPS)
    panel_order = list(PANELS)

    def key(r: Row) -> tuple[int, int]:
        if r["group"] == "panels":
            return order.index("paneleditor"), panel_order.index(r["label"]) if r["label"] in panel_order else 99
        tag = next((t for t, g in GROUPS.items() if g[1] == r["label"] and g[0] == r["group"]), None)
        return (order.index(tag) if tag else 99), 0

    added: set[str] = set()
    for feature in sorted(features):
        # its whole sections, and the Logix sections it empties (both Logix are parked)
        whole = parked.WHOLE.get(feature, ()) + (("logixs", "conditionals") if feature in parked.LOGIX else ())
        new = [
            (t, GROUPS[t] if GROUPS[t][2] else (*GROUPS[t][:2], "Older-style logic items."))
            for t in whole
            if t not in tags and t in GROUPS and t not in added
        ]
        added.update(t for t, _g in new)
        if feature in parked.PANELS and parked.PANELS[feature][1] not in panel_names:
            title = parked.PANELS[feature][1]
            new.append((title, ("panels", title, PANELS.get(title, ""))))
        for tag, (group, label, note) in new:
            if label is None:
                raise PageError(f"GROUPS[{tag!r}] has no label for its parked row")
            row: Row = {"group": group, "label": label, "note": f"{note} Parked.", "share": 0.0, "parked": True}
            k = key(row)
            at = next((i for i, r in enumerate(rows) if key(r) > k), len(rows))
            rows.insert(at, row)


def _parked_section(src: str, dst: str) -> str:
    """The section the parked file names for the Signal Mast Logic pair src -> dst."""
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
