"""Parked features: Entry/Exit (NX), the stock Dispatcher System and the USS CTC machine.

A parked feature is out of the active tables.xml with all its data kept in the repo, in
jmri/layouts/hart/parked/tables_parked.xml (README.md beside it): a frozen snapshot of the live elements, split once
from the deployed tables.xml at a recorded commit (`freeze`, `python3 -m hartlib.parked freeze --from COMMIT`) and
kept as data; nothing regenerates it. `PARKED` names the parked features; the Layout Editor cut-over build
(build_layout_le.build, run by tools/schematic/build_tables.py) calls `split` on the tables it writes and leaves their elements out.
Unpark a feature by taking it out of `PARKED` and rebuilding: the snapshot is the data that comes back, and Stage 1
or NX Discover then refresh it against the current geometry. The deploy (tools/hosts/sync_hart_package.sh) reads
`PARKED` too, through `shipped_dirs`.

What each feature holds (`FEATURES`):
- nx: <entryexitpairs>, the ISNX sensors (nx_contract.ISNX_SYSTEM), and every panel slot that binds one
  (layoutturnout sensorA..D, an anchor's east- or westboundsensor, a sensor icon).
- dispatcher: <sections>, <transits>, the "Dispatcher System" Layout Editor panel, the section direction sensors
  (IS:IY:AUTO:*), the Dispatcher System's control, MoveTo and move-in-progress sensors (IS:DSCT*, IS:DSMT*,
  IS:DSMP*) with their icons on the main panel, memory IMIS:ISMEM:versionNo, Logix IX:DSLX:1 and its conditional,
  and LogixNG ConditionalNG IQC:AUTO:0003 ("Hide Dispatcher System") with its action.
- uss: <ctcdata>, the "USS CTC" Panel Editor panel, the CTC lever and indication sensors (IS<n>:<role>), IS:DEBUGCTC,
  IS:RELOADCTC, IS:FLEETING and IS:PRECONDITIONING_ENABLED (JMRI's CTC CodeButtonHandler creates and reads it), Logix
  IX:CTC:REVDEF and its conditional, and LogixNG ConditionalNG IQC:AUTO:0002 ("Hide USS CTC") with its action.

`check` holds both files to that: the tables hold no element of a parked feature and no reference to a parked
name, and the parked file holds each parked feature's parts.
"""

from __future__ import annotations

import copy
import hashlib
import re
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from pathlib import Path
from typing import NamedTuple

from . import paths
from .tables import _serialize, remove_child
from .errors import HartlibError

PARKED: frozenset[str] = frozenset({"nx", "dispatcher", "uss"})
FEATURES = {
    "nx": "Entry/Exit (NX)",
    "dispatcher": "Dispatcher System",
    "uss": "USS CTC machine",
}
FOLDER = paths.LAYOUT_DIR / "parked"
PARKED_XML = FOLDER / "tables_parked.xml"

# Files outside tables.xml that stop shipping while a feature is parked (repo paths; the deploy skips them and
# leaves installed copies on the hosts alone).
SHIPPED_DIRS = {
    "dispatcher": ("jmri/layouts/hart/dispatcher",),
    "uss": ("jmri/layouts/hart/ctc",),
}
SHIPPED_JYTHON = {
    "dispatcher": ("repair_dispatcher_traininfo.py",),
}

# top-level tables sections that belong to one feature as a whole
WHOLE = {
    "nx": ("entryexitpairs",),
    "dispatcher": ("sections", "transits"),
    "uss": ("ctcdata",),
}
PANELS = {
    "dispatcher": ("LayoutEditor", "Dispatcher System"),
    "uss": ("paneleditor", "USS CTC"),
}
SENSOR_PATTERNS = {
    "nx": re.compile(r"^ISNX:"),
    "dispatcher": re.compile(r"^IS:(IY:AUTO:\d+:(forward|reverse)|DSCT[AB]?:\d+|DSMT:\d+|DSMP:\d+)$"),
    "uss": re.compile(r"^IS(\d+:[A-Z]+|:DEBUGCTC|:RELOADCTC|:FLEETING|:PRECONDITIONING_ENABLED)$"),
}
MEMORIES = {"dispatcher": ("IMIS:ISMEM:versionNo",)}
LOGIX = {"dispatcher": ("IX:DSLX:1",), "uss": ("IX:CTC:REVDEF",)}
CONDITIONAL_NGS = {"dispatcher": ("IQC:AUTO:0003",), "uss": ("IQC:AUTO:0002",)}
# what the parked file must hold for each feature, at least (check)
EXPECTED_SENSORS = {"nx": 23, "dispatcher": 51, "uss": 264}

SLOT_TAGS = ("sensorA", "sensorB", "sensorC", "sensorD")
SLOT_ATTRS = ("eastboundsensor", "westboundsensor")
ORDER = ("nx", "dispatcher", "uss")


class ParkError(HartlibError, ValueError):
    """A tables file or parked file that does not hold to the parking rules."""


def _name(el: ET.Element) -> str:
    return (el.findtext("systemName") or el.get("systemName") or "").strip()


def _user(el: ET.Element) -> str:
    return (el.findtext("userName") or el.get("userName") or "").strip()


def _copy(el: ET.Element) -> ET.Element:
    out = ET.Element(el.tag, el.attrib)
    out.text = el.text
    out.extend(list(el))
    return out


def _container(el: ET.Element) -> ET.Element:
    """An empty copy of a tables section (its tag and attributes), to hold the parked children of it."""
    return ET.Element(el.tag, el.attrib)


def _conditional_of(name: str, logix: str) -> bool:
    """Whether conditional `name` belongs to Logix `logix`: named <logix>C<n> (JMRI) or <logix>:C<n> (the USS CTC
    machine's IX:CTC:REVDEF:C1), so IX:DSLX:10C1 is not IX:DSLX:1's."""
    return re.fullmatch(re.escape(logix) + r":?C\d+", name) is not None


def parked_in(root: ET.Element, parked: Collection[str] | None = None) -> frozenset[str]:
    """The features of `parked` (default PARKED) that these tables leave out: none of the feature's whole sections
    is in them. Tables from before the parking (a tables.xml from git before the release) still hold
    their features and are read as they are; check() holds the checkout's tables to PARKED."""
    parked = PARKED if parked is None else parked
    return frozenset(f for f in parked if not any(root.find(w) is not None for w in WHOLE.get(f, ())))


def feature_sensors(root: ET.Element, feature: str) -> dict[str, str]:
    """{system name: user name} of the sensors of `feature` in `root` (any <sensors> section)."""
    pat = SENSOR_PATTERNS[feature]
    out: dict[str, str] = {}
    for sec in root.findall("sensors"):
        for s in sec.findall("sensor"):
            sn = _name(s)
            if pat.match(sn):
                out[sn] = _user(s)
    return out


def split(root: ET.Element, parked: Collection[str] = PARKED) -> ET.Element:
    """Move every element of the features in `parked` out of the tables `root` (edited in place) and return the
    parked document's root (<hartParked>, one <feature> per parked feature, in ORDER)."""
    unknown = sorted(set(parked) - set(FEATURES))
    if unknown:
        raise ParkError(f"unknown parked features {unknown}; known: {', '.join(ORDER)}")
    doc = ET.Element("hartParked")
    for feature in ORDER:
        if feature in parked:
            doc.append(_split_one(root, feature))
    return doc


class _Parking(NamedTuple):
    feature: str
    sensors: Mapping[str, str]
    actions: Collection[str | None]

    def takes(self, section: str, c: ET.Element) -> bool:
        feature = self.feature
        if section == "sensors":
            return c.tag == "sensor" and _name(c) in self.sensors
        if section == "memories":
            return _name(c) in MEMORIES.get(feature, ())
        if section == "logixs":
            return _name(c) in LOGIX.get(feature, ())
        if section == "conditionals":
            return any(_conditional_of(_name(c), x) for x in LOGIX.get(feature, ()))
        if section == "LogixNGConditionalNGs":
            return _name(c) in CONDITIONAL_NGS.get(feature, ())
        return section == "LogixNGDigitalActions" and _name(c) in self.actions


# The tables sections a feature takes single children of (_Parking.takes); any other is parked whole or left.
_CHILD_SECTIONS = ("sensors", "memories", "logixs", "conditionals", "LogixNGConditionalNGs", "LogixNGDigitalActions")


def _park_children(root: ET.Element, sec: ET.Element, held: ET.Element, parking: _Parking) -> None:
    kids = [c for c in sec if parking.takes(sec.tag, c)]
    if not kids:
        return
    box = _container(sec)
    for c in kids:
        box.append(_copy(c))
        remove_child(sec, c)
    held.append(box)
    if not len(sec):
        remove_child(root, sec)


def _park_sections(root: ET.Element, held: ET.Element, parking: _Parking) -> None:
    feature = parking.feature
    for sec in list(root):
        if sec.tag in WHOLE.get(feature, ()):
            held.append(_copy(sec))
            remove_child(root, sec)
        elif sec.tag in _CHILD_SECTIONS:
            _park_children(root, sec, held, parking)
        elif (sec.tag, sec.get("name")) == PANELS.get(feature):
            held.append(_copy(sec))
            remove_child(root, sec)


def _bind_sml_sections(root: ET.Element, bindings: ET.Element, section_names: Collection[str]) -> None:
    for sml in root.iter("signalmastlogic"):  # a Signal Mast Logic destination's section (Dispatcher sections)
        for dest in sml.findall("destinationMast"):
            for sec in dest.findall("associatedSection"):
                if (sec.text or "").strip() in section_names:
                    ET.SubElement(
                        bindings,
                        "binding",
                        {
                            "element": "signalmastlogic",
                            "ident": sml.get("source", ""),
                            "destination": dest.get("destination", ""),
                            "child": "associatedSection",
                            "value": (sec.text or "").strip(),
                        },
                    )
                    remove_child(dest, sec)


def _bind_conditional_ngs(root: ET.Element, bindings: ET.Element, feature: str) -> None:
    for ng in root.iter("LogixNG"):  # a LogixNG's list of its ConditionalNGs
        lst = ng.find("ConditionalNGs")
        if lst is None:
            continue
        for c in list(lst):
            if c.text and c.text.strip() in CONDITIONAL_NGS.get(feature, ()):
                ET.SubElement(
                    bindings,
                    "binding",
                    {
                        "element": "LogixNG",
                        "ident": _name(ng),
                        "child": "ConditionalNGs/systemName",
                        "value": c.text.strip(),
                    },
                )
                remove_child(lst, c)


def _bind_slots(panel: ET.Element, el: ET.Element, bindings: ET.Element, names: Collection[str]) -> None:
    for tag in SLOT_TAGS:
        for slot in el.findall(tag):
            if (slot.text or "").strip() in names:
                ET.SubElement(bindings, "binding", _where(panel, el, child=tag, value=(slot.text or "").strip()))
                remove_child(el, slot)
    for attr in SLOT_ATTRS:
        if el.get(attr) in names:
            ET.SubElement(bindings, "binding", _where(panel, el, attribute=attr, value=el.get(attr, "")))
            del el.attrib[attr]


def _park_panel_uses(root: ET.Element, held: ET.Element, bindings: ET.Element, names: Collection[str]) -> None:
    for panel in [p for p in root if p.tag in ("LayoutEditor", "paneleditor")]:
        icons = [el for el in panel if el.get("sensor") in names]
        if icons:
            box = ET.Element(panel.tag, {"name": panel.get("name", "")})
            for el in icons:
                box.append(_copy(el))
                remove_child(panel, el)
            held.append(box)
        for el in panel:
            _bind_slots(panel, el, bindings, names)


def _split_one(root: ET.Element, feature: str) -> ET.Element:
    out = ET.Element("feature", {"name": feature, "title": FEATURES[feature]})
    held = ET.SubElement(out, "tables")
    bindings = ET.SubElement(out, "bindings")
    sensors = feature_sensors(root, feature)
    names = set(sensors) | {u for u in sensors.values() if u}
    actions = {_socket_action(root, c) for c in CONDITIONAL_NGS.get(feature, ())} - {None}
    section_names = {
        n
        for whole in WHOLE.get(feature, ())
        if whole == "sections"
        for sec in root.findall("sections")
        for s in sec
        for n in (_name(s), _user(s))
        if n
    }
    _park_sections(root, held, _Parking(feature, sensors, actions))
    _bind_sml_sections(root, bindings, section_names)
    _bind_conditional_ngs(root, bindings, feature)
    _park_panel_uses(root, held, bindings, names)
    if not len(bindings):
        out.remove(bindings)
    return out


def _socket_action(root: ET.Element, cng: str) -> str | None:
    for sec in root.findall("LogixNGConditionalNGs"):
        for c in sec:
            if _name(c) == cng:
                return (c.findtext("Socket/systemName") or "").strip() or None
    return None


def _where(panel: ET.Element, el: ET.Element, **what: str) -> dict[str, str]:
    return {"panel": panel.get("name", ""), "element": el.tag, "ident": el.get("ident", ""), **what}


NOTE = (
    "A frozen snapshot of the parked features' live elements, split verbatim (hartlib.parked.freeze) from "
    "jmri/layouts/hart/output/tables.xml at commit {source}, the tables deployed before the helix-join release. "
    "Data, not regenerated; not a JMRI file; do not edit by hand. See README.md beside it."
)
SOURCE_PATH = "jmri/layouts/hart/output/tables.xml"


def to_bytes(doc: ET.Element, source: str | None = None) -> bytes:
    """The parked file: `doc` with the commit its elements were split from (`source`, kept as its source attribute)."""
    doc = _copy(doc)
    source = source or doc.get("source") or ""
    if not re.fullmatch(r"[0-9a-f]{7,40}", source):
        raise ParkError(f"the parked file records the commit its elements came from; got {source!r}")
    doc.set("source", source)
    ET.indent(doc, space="  ")
    return (
        b'<?xml version="1.0" encoding="UTF-8"?>\n<!-- '
        + NOTE.format(source=source).encode()
        + b" -->\n"
        + _serialize(doc, "jdom")
        + b"\n"
    )


def freeze(commit: str, out: Path = PARKED_XML) -> ET.Element:
    """Split the parked features once from tables.xml as committed at `commit` (the live tables) into `out`."""
    import subprocess

    sha = subprocess.run(
        ["git", "-C", str(paths.REPO_ROOT), "rev-parse", "--short=8", f"{commit}^{{commit}}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    data = subprocess.run(
        ["git", "-C", str(paths.REPO_ROOT), "show", f"{sha}:{SOURCE_PATH}"], capture_output=True, check=True
    ).stdout
    doc = split(ET.fromstring(data), PARKED)
    out.write_bytes(to_bytes(doc, sha))
    return read(out)


def read(path: Path = PARKED_XML) -> ET.Element:
    """The parked file's root, parsed once per process and file content (keyed by the bytes' hash, so a rewrite
    within one timestamp tick is read again): several checks read it. Each call gets its own copy, so a caller that
    changes it changes nothing another caller sees."""
    data = Path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest not in _PARSED:
        if len(_PARSED) >= 4:  # a few versions at most: tests write many
            _PARSED.pop(next(iter(_PARSED)))
        _PARSED[digest] = ET.fromstring(data)
    return copy.deepcopy(_PARSED[digest])


_PARSED: dict[str, ET.Element] = {}  # read(): sha256 of the file -> its parsed root


def restore(root: ET.Element, doc: ET.Element, features: Collection[str] | None = None) -> ET.Element:
    """A copy of the tables `root` with the parked `features` (default: every one `doc` holds) put back: their
    sections and panels appended, their beans and panel items appended to the section or panel they came from, and
    their bindings set again. For the checks that keep a parked feature's data consistent with the active tables
    (the USS CTC levers and switches, the Dispatcher stations): an unparked view, never a file to load."""
    out = ET.fromstring(ET.tostring(root))
    for f in doc.findall("feature"):
        if features is not None and f.get("name", "") not in features:
            continue
        tables_el = f.find("tables")
        for box in tables_el if tables_el is not None else ():
            panel = box.tag in ("LayoutEditor", "paneleditor")
            if (panel and box.get("class")) or box.tag in sum(WHOLE.values(), ()):
                out.append(copy.deepcopy(box))
                continue
            home = next(
                (
                    s
                    for s in out
                    if s.tag == box.tag
                    and (s.get("name") == box.get("name") if panel else s.get("class") == box.get("class"))
                ),
                None,
            )
            if home is None:
                home = ET.SubElement(out, box.tag, dict(box.attrib))
            home.extend(copy.deepcopy(list(box)))
        for b in f.iter("binding"):
            _rebind(out, b)
    ET.indent(out, space="  ")  # JMRI's two-space layout, so text readers see the stored form
    return out


def _rebind_logixng(root: ET.Element, b: ET.Element) -> None:
    for ng in root.iter("LogixNG"):
        lst = ng.find("ConditionalNGs")
        if _name(ng) == b.get("ident") and lst is not None:
            ET.SubElement(lst, "systemName").text = b.get("value") or ""


def _rebind_sml(root: ET.Element, b: ET.Element) -> None:
    for sml in root.iter("signalmastlogic"):
        if sml.get("source") == b.get("ident"):
            for dest in sml.findall("destinationMast"):
                if dest.get("destination") == b.get("destination"):
                    ET.SubElement(dest, b.get("child") or "").text = b.get("value") or ""


def _rebind_panel(root: ET.Element, b: ET.Element) -> None:
    value, attr = b.get("value") or "", b.get("attribute")
    for panel in root:
        if panel.get("name") != b.get("panel"):
            continue
        for el in panel.findall(b.get("element") or ""):
            if el.get("ident") == b.get("ident"):
                if attr:
                    el.set(attr, value)
                else:
                    ET.SubElement(el, b.get("child") or "").text = value


def _rebind(root: ET.Element, b: ET.Element) -> None:
    if b.get("element") == "LogixNG":
        _rebind_logixng(root, b)
    elif b.get("element") == "signalmastlogic":
        _rebind_sml(root, b)
    else:
        _rebind_panel(root, b)


def _unparked_wanted(features: Iterable[str], root: ET.Element) -> list[str]:
    """The `features` that are parked and that the tables `root` leave out. A tables file that still holds a
    feature (one from before the parking, read from history) is read as it is."""
    return [f for f in features if f in PARKED and not any(root.find(w) is not None for w in WHOLE.get(f, ()))]


def with_parked(
    features: Iterable[str],
    tables_path: Path | None = None,
    parked_path: Path = PARKED_XML,
    root: ET.Element | None = None,
) -> ET.Element:
    """The tables (this checkout's by default, or `root` when the caller has parsed them already) as a root
    element, with `features` put back where they are parked (restore, a copy); the tables unchanged (the same
    root) when none of them is."""
    from . import tables

    if root is None:
        root = tables.read(tables_path or paths.TABLES_XML)
    wanted = _unparked_wanted(features, root)
    if not wanted:
        return root
    return restore(root, read(parked_path), wanted)


def with_parked_file(features: Iterable[str], tables_path: Path | None = None) -> Path:
    """with_parked as a file, for readers that take a path or read the text: a temporary copy (removed when the
    process ends) while one of `features` is parked, else the tables file itself."""
    import atexit
    import shutil
    import tempfile
    from . import tables

    path = Path(tables_path or paths.TABLES_XML)
    root = tables.read(path)
    if not _unparked_wanted(features, root):
        return path
    folder = Path(tempfile.mkdtemp(prefix="hart-unparked-"))
    atexit.register(shutil.rmtree, folder, True)
    out = folder / "tables.xml"
    out.write_bytes(tables.Tables(root=with_parked(features, path, root=root)).tobytes())
    return out


def counts(doc: ET.Element) -> dict[str, Counter[str]]:
    """{feature: Counter of what it parks} for the README and the report."""
    out: dict[str, Counter[str]] = {}
    for f in doc.findall("feature"):
        c: Counter[str] = Counter()
        held = f.find("tables")
        for box in held if held is not None else ():
            if box.tag in ("LayoutEditor", "paneleditor") and box.get("class"):
                c[f"{box.tag} panel {box.get('name')!r}"] += 1
            elif box.tag in ("LayoutEditor", "paneleditor"):
                for el in box:
                    c[f"{el.tag} on {box.get('name')!r}"] += 1
            elif box.tag in ("sections", "transits", "ctcdata"):
                c[box.tag] += len(box)
            elif box.tag == "entryexitpairs":
                c["entryexit pairs"] += sum(1 for _ in box.iter("destination"))
            else:
                for el in box:
                    c[el.tag] += 1
        for b in f.iter("binding"):
            c[f"binding {b.get('child') or b.get('attribute')}"] += 1
        out[f.get("name") or ""] = c
    return out


def names_in(doc: ET.Element) -> set[str]:
    """Every bean name (system and user) the parked file defines, and its panel names."""
    out = set()
    for f in doc.findall("feature"):
        tables_el = f.find("tables")
        if tables_el is None:
            continue
        for box in tables_el:
            if box.tag in (
                "sensors",
                "memories",
                "logixs",
                "conditionals",
                "LogixNGConditionalNGs",
                "LogixNGDigitalActions",
                "sections",
                "transits",
            ):
                for el in box:
                    out |= {n for n in (_name(el), _user(el)) if n}
    return out


def _still_in_tables(tables_root: ET.Element, parked: Collection[str]) -> list[str]:
    bad = []
    probe = ET.fromstring(ET.tostring(tables_root))
    left = split(probe, parked)
    for f in left.findall("feature"):
        tables_el = f.find("tables")
        n = (len(tables_el) if tables_el is not None else 0) + len(list(f.iter("binding")))
        if n:
            what = [e.tag for e in (tables_el if tables_el is not None else [])] + [
                b.get("value") for b in f.iter("binding")
            ]
            bad.append(f"tables.xml still holds parked {f.get('name')} elements: {what[:8]}")
    return bad


def _refs_to_parked(tables_root: ET.Element, doc: ET.Element) -> list[str]:
    own = {n for el in tables_root.iter() for n in (el.findtext("systemName"), el.findtext("userName")) if n}
    gone = names_in(doc) - {n.strip() for n in own}
    refs: Counter[str] = Counter()
    for el in tables_root.iter():
        for v in list(el.attrib.values()) + [(el.text or "").strip()]:
            if v in gone:
                refs[v] += 1
    return [f"tables.xml refers to {len(refs)} parked names: {sorted(refs)[:8]}"] if refs else []


def _missing_parts(f: ET.Element) -> list[str]:
    bad = []
    name = f.get("name") or ""
    tables_el = f.find("tables")
    tags = [b.tag for b in tables_el] if tables_el is not None else []
    for whole in WHOLE.get(name, ()):
        if whole not in tags:
            bad.append(f"the parked file's {name} has no <{whole}>")
    if name in PANELS:
        tag, title = PANELS[name]
        if tables_el is None or not any(b.tag == tag and b.get("name") == title and b.get("class") for b in tables_el):
            bad.append(f"the parked file's {name} has no {tag} panel {title!r}")
    parked_sensors = feature_sensors(tables_el, name) if tables_el is not None else {}
    if len(parked_sensors) < EXPECTED_SENSORS[name]:
        bad.append(
            f"the parked file's {name} holds {len(parked_sensors)} sensors, expected at least {EXPECTED_SENSORS[name]}"
        )
    return bad


def check(tables_root: ET.Element, doc: ET.Element, parked: Collection[str] = PARKED) -> list[str]:
    """Problems with a tables file and its parked file under `parked` (none: both hold to the rules)."""
    bad = []
    if not re.fullmatch(r"[0-9a-f]{7,40}", doc.get("source") or ""):
        bad.append("the parked file does not record the commit its elements were split from (source)")
    have = {f.get("name") or "" for f in doc.findall("feature")}
    if have != set(parked):
        bad.append(f"the parked file holds features {sorted(have)}, PARKED is {sorted(parked)}")
    # the tables hold nothing a split would still move
    bad += _still_in_tables(tables_root, parked)
    # no reference in the tables to a name the parked file defines
    # (a name the tables still define for a bean of their own is not a parked name: Dispatcher sections over one
    # block take the block's user name)
    bad += _refs_to_parked(tables_root, doc)
    # the parked file holds each feature's parts
    for f in doc.findall("feature"):
        bad += _missing_parts(f)
    return bad


def shipped_dirs(parked: Collection[str] = PARKED) -> list[str]:
    """Repo folders the deploy leaves out while their feature is parked."""
    return [d for f in ORDER if f in parked for d in SHIPPED_DIRS.get(f, ())]


def shipped_jython(parked: Collection[str] = PARKED) -> list[str]:
    """Jython scripts the deploy leaves out while their feature is parked."""
    return [j for f in ORDER if f in parked for j in SHIPPED_JYTHON.get(f, ())]


def main(argv: list[str] | None = None) -> int:
    """python3 -m hartlib.parked [features|dirs|jython|check|freeze --from COMMIT]: the parked features, the folders
    and jython the deploy skips (one per line), the check of tables.xml against the parked file, or (once, when a
    feature is parked) the snapshot of its live elements from tables.xml at COMMIT."""
    import argparse

    ap = argparse.ArgumentParser(description=main.__doc__)
    ap.add_argument("what", choices=("features", "dirs", "jython", "check", "freeze"))
    ap.add_argument("--from", dest="commit", help="freeze: the commit whose tables.xml holds the live elements")
    args = ap.parse_args(argv)
    if args.what == "freeze":
        if not args.commit:
            ap.error("freeze needs --from COMMIT")
        paths.exit_if_overridden("hartlib.parked freeze")
        doc = freeze(args.commit)
        print(
            f"wrote {paths.rel(PARKED_XML)} from {SOURCE_PATH} at {doc.get('source')}: "
            + "; ".join(f"{f}: " + ", ".join(f"{v} {k}" for k, v in sorted(c.items())) for f, c in counts(doc).items())
        )
    elif args.what == "features":
        print("\n".join(f for f in ORDER if f in PARKED))
    elif args.what == "dirs":
        print("\n".join(shipped_dirs()))
    elif args.what == "jython":
        print("\n".join(shipped_jython()))
    else:
        from . import tables

        if not PARKED:
            print("ok: nothing parked")
            return 0
        doc = read()
        bad = check(tables.read(paths.TABLES_XML), doc)
        for b in bad:
            print(f"FAIL: {b}")
        if bad:
            return 1
        c = counts(doc)
        print(
            "ok: tables.xml holds no parked element or name; parked: "
            + "; ".join(f"{f} ({sum(v.values())} items)" for f, v in c.items())
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
