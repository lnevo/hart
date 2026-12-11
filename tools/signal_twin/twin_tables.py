#!/usr/bin/env hart-python
"""Write the signal twin's copy of tables.xml: every hardware device renamed to an internal one.

The twin loads the real tables in a JMRI that has no MQTT or other hardware connection. Each sensor, turnout, light
or reporter kept by a hardware manager (MQTT ``M2S``/``M2T``, OpenLCB ``MT`` and any other ``jmri.jmrix`` manager that
is not the internal one) moves into the internal manager of its kind under the name ``I<type>:TWIN:<old name>``, and
every attribute or text that names the old system name as a whole word is rewritten to the new one. User names stay,
so the masts, SML, LogixNG and panels that refer to devices by user name need nothing. The copy is a generated file
for a scratch folder; the tables master is never changed (``archive/history/wiki/projects/future-directions.md``, part B).

``check_twin_tables`` is the safety check the runner calls before JMRI starts: no hardware manager, every system name
internal, and no word left that looks like a hardware system name.

    python3 tools/signal_twin/twin_tables.py --out <scratch>/twin/tables.xml [--tables <tables.xml>]
"""

from __future__ import annotations

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import paths  # noqa: E402
from hartlib.core.errors import HartlibError  # noqa: E402

INTERNAL_MANAGERS = {
    "sensors": ("sensor", "S", "jmri.jmrix.internal.configurexml.InternalSensorManagerXml"),
    "turnouts": ("turnout", "T", "jmri.jmrix.internal.configurexml.InternalTurnoutManagerXml"),
    "lights": ("light", "L", "jmri.jmrix.internal.configurexml.InternalLightManagerXml"),
    "reporters": ("reporter", "R", "jmri.jmrix.internal.configurexml.InternalReporterManagerXml"),
}
TWIN_TAG = "TWIN"
# A word shaped like a system name of the default MQTT or OpenLCB connections (prefix M, maybe a number, a bean type
# letter, an address), as M2S100, MTT100, MH12. Comments are not read: they bind nothing.
HARDWARE_WORD = re.compile(r"(?<![A-Za-z0-9$:])M\d*[STLRHF][A-Z]?\d+(?![A-Za-z0-9])")
PREFIX = re.compile(r"^([A-HJ-Z][A-Z]?\d*?)(?=[STLR][A-Za-z0-9])")
DEFAULT_LOGIC_DELAY_MS = 500  # why: JMRI 5.16 DefaultSignalMastLogicManager.signalLogicDelay when unset


class TwinError(HartlibError, ValueError):
    """The tables cannot be turned into a safe twin copy, or a twin copy is not safe to load."""


class Rename(NamedTuple):
    old: str
    new: str
    kind: str  # the manager tag: sensors, turnouts, lights, reporters
    manager: str  # the hardware manager class it came from


def _is_hardware_manager(element: ET.Element) -> bool:
    cls = element.get("class", "")
    return ".jmrix." in cls and ".jmrix.internal." not in cls


def _system_name(bean: ET.Element) -> str:
    node = bean.find("systemName")
    name = (node.text or "").strip() if node is not None else bean.get("systemName", "").strip()
    if not name:
        raise TwinError(f"a <{bean.tag}> has no system name")
    return name


def _all_system_names(root: ET.Element) -> set[str]:
    return {(n.text or "").strip() for n in root.iter("systemName")} | {
        e.get("systemName", "") for e in root.iter() if e.get("systemName")
    }


def _internal_manager(root: ET.Element, kind: str, beside: ET.Element) -> ET.Element:
    """The internal manager of ``kind``; a new one goes where ``beside`` is, so the load order of kinds stays."""
    _, _, cls = INTERNAL_MANAGERS[kind]
    for element in root.findall(kind):
        if element.get("class") == cls:
            return element
    element = ET.Element(kind, {"class": cls})
    element.extend(c for c in beside if c.tag != INTERNAL_MANAGERS[kind][0])  # its settings, as JMRI stores them
    root.insert(list(root).index(beside), element)
    return element


def move_hardware_beans(root: ET.Element) -> list[Rename]:
    """Move every bean of a hardware manager into the internal manager of its kind; return the renames."""
    taken = _all_system_names(root)
    renames: list[Rename] = []
    for manager in [e for e in root if _is_hardware_manager(e)]:
        if manager.tag not in INTERNAL_MANAGERS:
            raise TwinError(
                f"hardware manager <{manager.tag} class={manager.get('class')!r}> has no internal "
                f"counterpart in the twin; known kinds: {', '.join(INTERNAL_MANAGERS)}"
            )
        bean_tag, letter, _ = INTERNAL_MANAGERS[manager.tag]
        target = _internal_manager(root, manager.tag, manager)
        for child in list(manager):
            if child.tag != bean_tag:
                continue  # manager settings (operations, default speeds): the internal one has its own
            old = _system_name(child)
            new = f"I{letter}:{TWIN_TAG}:{old}"
            if new in taken:
                raise TwinError(f"twin name {new} for {old} is already a system name in the tables")
            taken.add(new)
            renames.append(Rename(old, new, manager.tag, manager.get("class", "")))
            target.append(child)
        root.remove(manager)
    return renames


def rewrite_references(root: ET.Element, renames: list[Rename]) -> Counter[str]:
    """Rewrite every whole-word use of an old system name in attributes and text; return the count per old name."""
    if not renames:
        return Counter()
    mapping = {r.old: r.new for r in renames}
    pattern = re.compile(
        r"(?<![A-Za-z0-9$])("
        + "|".join(re.escape(o) for o in sorted(mapping, key=len, reverse=True))
        + r")(?![A-Za-z0-9])"
    )
    hits: Counter[str] = Counter()

    def sub(value: str) -> str:
        def one(m: re.Match[str]) -> str:
            hits[m.group(1)] += 1
            return mapping[m.group(1)]

        return pattern.sub(one, value)

    for element in root.iter():
        for key, value in element.attrib.items():
            element.set(key, sub(value))
        if element.text:
            element.text = sub(element.text)
        if element.tail:
            element.tail = sub(element.tail)
    return hits


def connection_prefixes(renames: list[Rename]) -> set[str]:
    """The hardware connection prefixes the renamed devices had (M2 for M2S100, M for MTT100)."""
    found = {r.old: PREFIX.match(r.old) for r in renames}
    unknown = sorted(old for old, m in found.items() if m is None)
    if unknown:
        raise TwinError(f"cannot read the connection prefix of {', '.join(unknown[:5])}")
    return {m.group(1) for m in found.values() if m is not None}


def hardware_problems(root: ET.Element, prefixes: frozenset[str] = frozenset()) -> list[str]:
    """What makes a tables tree unsafe for the twin: hardware managers, non-internal system names, and words shaped
    like a hardware system name (the default M prefixes, plus ``prefixes`` found in the source) outside comments."""
    problems = [f"hardware manager <{e.tag} class={e.get('class')}>" for e in root if _is_hardware_manager(e)]
    problems += [f"system name {n!r} is not internal" for n in sorted(_all_system_names(root)) if not n.startswith("I")]
    patterns = [HARDWARE_WORD] + [
        re.compile(r"(?<![A-Za-z0-9$:])" + re.escape(p) + r"[STLR][A-Za-z0-9]*\d(?![A-Za-z0-9])")
        for p in sorted(prefixes)
    ]
    words: set[str] = set()
    for element in root.iter():
        values = list(element.attrib.values()) + ([] if element.tag == "comment" else [element.text or ""])
        for value in values:
            for pattern in patterns:
                words.update(pattern.findall(value))
    problems += [f"hardware-shaped name {w!r} is still named" for w in sorted(words)]
    return problems


def check_twin_tables(path: Path) -> None:
    """Raise TwinError unless the tables file at ``path`` is safe to load with internal connections only."""
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        raise TwinError(f"cannot read twin tables {path}: {exc}") from exc
    problems = hardware_problems(root)
    if problems:
        shown = "\n  ".join(problems[:20])
        raise TwinError(f"{path} is not safe for the twin ({len(problems)} problems):\n  {shown}")


def logic_delay(root: ET.Element) -> int:
    text = (root.findtext("signalmastlogics/logicDelay") or "").strip()
    if not text:
        return DEFAULT_LOGIC_DELAY_MS
    try:
        delay = int(text)
    except ValueError:
        raise TwinError(f"the tables' logicDelay {text!r} is not a whole number of milliseconds") from None
    if delay < 0:
        raise TwinError(f"the tables' logicDelay {delay} is negative")
    return delay


def set_logic_delay(root: ET.Element, delay_ms: int) -> None:
    if delay_ms < 0:
        raise TwinError(f"logic delay {delay_ms} ms is negative")
    logics = root.find("signalmastlogics")
    if logics is None:
        return
    node = logics.find("logicDelay")
    if node is None:
        node = ET.Element("logicDelay")
        logics.insert(0, node)
    node.text = str(delay_ms)


def build_twin(source: Path, out: Path, logic_delay_ms: int | None = None) -> list[Rename]:
    """Write the twin copy of ``source`` to ``out`` (SML delay ``logic_delay_ms``), check it, return the renames."""
    if source.resolve() == out.resolve():
        raise TwinError(f"the twin copy must not overwrite its source {source}")
    try:
        tree = ET.parse(source)
    except (OSError, ET.ParseError) as exc:
        raise TwinError(f"cannot read tables {source}: {exc}") from exc
    root = tree.getroot()
    if logic_delay_ms is not None:
        set_logic_delay(root, logic_delay_ms)
    renames = move_hardware_beans(root)
    rewrite_references(root, renames)
    problems = hardware_problems(root, frozenset(connection_prefixes(renames)))
    if problems:
        raise TwinError(f"twin of {source} still names hardware: " + "; ".join(problems[:10]))
    out.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out, encoding="UTF-8", xml_declaration=True)
    check_twin_tables(out)
    return renames


def summary(renames: list[Rename]) -> str:
    by_kind = Counter((r.manager.rsplit(".", 1)[-1], r.kind) for r in renames)
    parts = [f"{n} {kind} from {cls}" for (cls, kind), n in sorted(by_kind.items())]
    return f"renamed {len(renames)} hardware devices to internal: " + ", ".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--tables", type=Path, default=paths.TABLES_XML, help="source tables file (default: the master)"
    )
    parser.add_argument("--out", type=Path, required=True, help="where to write the twin copy (a scratch folder)")
    args = parser.parse_args(argv)
    try:
        renames = build_twin(args.tables, args.out)
    except TwinError as exc:
        print(f"twin_tables: {exc}", file=sys.stderr)
        return 1
    print(summary(renames))
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
