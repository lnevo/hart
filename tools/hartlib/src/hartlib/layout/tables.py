"""Load, look up and save JMRI tables.xml so that an unchanged save is byte-identical.

Format facts this module relies on (checked against the repo file and a raw PanelPro Store):

- JMRI (JDOM) and ElementTree write elements the same way: two-space indent kept as text,
  ``<x />`` for empty elements, double-quoted attributes in stored order, ``&amp;`` /
  ``&lt;`` / ``&gt;`` escapes, UTF-8, LF line ends.
- Except for a few character escapes. JDOM writes CR in text as ``&#xD;`` and CR, LF and
  tab in attributes as ``&#xD;`` / ``&#xA;`` / ``&#x9;``; ElementTree writes a raw CR in
  text and ``&#13;`` / ``&#10;`` / ``&#09;`` in attributes. ``save`` writes JDOM's forms,
  unless the loaded file already used ElementTree's (then it keeps those), so either kind
  of file comes back byte-identical.
- They differ only outside the root element: a PanelPro Store starts with
  ``<?xml version="1.0" encoding="UTF-8"?>`` and an ``<?xml-stylesheet ...?>`` line and
  ends with a newline; the repo file, last written by ElementTree, starts with
  ``<?xml version='1.0' encoding='UTF-8'?>`` and has no final newline. A Store also puts a
  ``<!--Written by JMRI ...-->`` comment inside the root.

So ``load`` keeps the bytes before and after the root element verbatim, parses the root
with comments and processing instructions kept, and ``save`` writes them back. Plain
``ET.parse`` + ``tree.write(..., xml_declaration=True)`` is byte-identical only for a file
ElementTree wrote last; on a fresh Store it drops the stylesheet line and the comment.

Pitfalls for lookups:

- There are several ``<sensors>`` and ``<turnouts>`` sections (one per connection: MQTT,
  internal, LCC). ``root.find("turnouts")`` returns only the first; use ``turnouts(root)``.
- JMRI writes every ``<block>`` twice: a names-only pass, then the full pass with length,
  sensor and paths. ``blocks(root)`` returns the full pass.
- Masts sit under ``<signalmasts>`` as ``<signalmast>`` (head, turnout, DCC ... masts, told
  apart by ``class`` or the system-name prefix) and ``<virtualsignalmast>``.
  ``root.iter("signalmast")`` misses the virtual ones; ``masts(root)`` returns both.
- Because comments are kept, ``for child in el`` and ``el.iter()`` with no tag can yield
  comment nodes whose ``tag`` is a function, not a string. Use ``elements(el)``.
- There are two Layout Editor panels, ``HART Railroad`` and ``Dispatcher System``.
  ``root.find("LayoutEditor")`` happens to return the main one today; use ``layout_editor``.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Callable, Iterable, Iterator
from enum import Enum
from typing import Literal

from . import paths
from ..core import files
from ..core.errors import HartlibError

# Names the main Layout Editor panel has had; the first is the live one.
MAIN_PANEL_NAMES = ("HART Railroad", "HART", "My Layout")
DISPATCHER_PANEL_NAME = "Dispatcher System"
# The hidden reference panels, one per band, by the level of the band (jmri/build/schematic/band_panels.py)
BAND_PANEL_NAMES = {1: "Staging Level", 2: "Main Level", 3: "Upper Level"}

# jmri.Turnout constants, as Layout Editor stores continuingSense in ``continuing``.
UNKNOWN, CLOSED, THROWN = 1, 2, 4

MAST_TAGS = ("signalmast", "virtualsignalmast")

# Same pattern as .claude/hooks/main_guard.py: PanelPro, DecoderPro, DispatcherPro or CATS.
# One line, so factory/audit/tests/test_jmri_process_patterns.py can read it.
_JMRI_PROCESS = r"java .*(cats\.apps\.Crandic|apps\.PanelPro\.PanelPro|apps\.gui3\.dp3\.DecoderPro3|apps\.DecoderPro|apps\.DispatcherPro)"  # noqa: E501

Escapes = Literal["jdom", "elementtree"]  # whose character escapes a file uses: JDOM's (JMRI) or ElementTree's


class JmriState(Enum):
    """What the process check found: a JMRI program runs, none runs, or the check itself could not run."""

    RUNNING = "running"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


class JmriCheckError(HartlibError, RuntimeError):
    """The check for a running PanelPro, DecoderPro, DispatcherPro or CATS could not run (no pgrep, no user id)."""


_PROLOG_SKIP = re.compile(rb"\s+|<\?.*?\?>|<!--.*?-->|<!DOCTYPE[^\[>]*(\[.*?\])?\s*>", re.S)


# ---------------------------------------------------------------- load and save


@dataclass
class Tables:
    """A parsed tables file. ``root`` is an ordinary ElementTree element; edit it in place."""

    root: ET.Element
    path: Path | None = None
    prolog: bytes = b""
    epilog: bytes = b""
    original: bytes = field(default=b"", repr=False)
    escapes: Escapes = "jdom"  # whose character escapes to write

    def tobytes(self) -> bytes:
        """The file as it would be saved now."""
        return self.prolog + _serialize(self.root, self.escapes) + self.epilog

    def changed(self) -> bool:
        return self.tobytes() != self.original

    def save(self, path: Path | str | None = None) -> bool:
        """Write the file when its bytes differ from what is on disk. Returns True if written.

        A running PanelPro or CATS does not stop it: JMRI changes tables.xml only on a
        Store (AGENTS.md). While HART_TABLES is set (checks only, hartlib.layout.paths) it refuses every tables file: the
        checkout's, the override itself and anything in the JMRI profile.
        """
        target = Path(path) if path is not None else self.path
        if target is None:
            raise ValueError("no path to save to")
        if paths.TABLES_OVERRIDDEN and _override_protected(target):
            raise RuntimeError(paths.check_only_message(f"saving {target}"))
        data = self.tobytes()
        try:
            if target.read_bytes() == data:
                return False
        except OSError:
            pass
        _atomic_write(target, data)
        if target == self.path:
            self.original = data
        return True


def loads(data: bytes, path: Path | None = None) -> Tables:
    """Parse tables bytes, keeping everything outside the root element verbatim."""
    if isinstance(data, str):
        raise TypeError("loads takes bytes; read the file with read_bytes()")
    root = _parse(data)
    start = _root_start(data)
    end = _root_end(data, root, start)
    escapes: Escapes = "elementtree" if _ET_ESCAPES.search(data) and not _JDOM_ESCAPES.search(data) else "jdom"
    return Tables(root=root, path=path, prolog=data[:start], epilog=data[end:], original=data, escapes=escapes)


def load(path: Path | str | None = None) -> Tables:
    """Load tables.xml (this checkout's by default) for editing; save with ``.save()``."""
    p = Path(path) if path is not None else paths.TABLES_XML
    return loads(p.read_bytes(), path=p)


def read(path: Path | str | None = None) -> ET.Element:
    """Root element of tables.xml for read-only scripts.

    Parsed the same way as load() (comments and processing instructions kept), but
    without keeping the original bytes or working out the escaping style, which only
    a save needs.
    """
    p = Path(path) if path is not None else paths.TABLES_XML
    return _parse(p.read_bytes())


def _parse(data: bytes) -> ET.Element:
    """The one parse both load() and read() use: encoding check, comments and PIs kept,
    and a plain (un-namespaced) root element."""
    _check_encoding(data)
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True, insert_pis=True))
    parser.feed(data)
    root = parser.close()
    if not isinstance(root.tag, str) or "}" in root.tag:
        raise ValueError("tables root must be a plain element")
    return root


def jmri_state() -> JmriState:
    """Whether PanelPro, DecoderPro, DispatcherPro or CATS runs for this user: UNKNOWN when pgrep cannot run or
    answers with an error of its own (exit 2 or more).

    ``HART_GUARD_JMRI_RUNNING=0`` or ``=1`` overrides the check, as for the repo hook.
    """
    forced = os.environ.get("HART_GUARD_JMRI_RUNNING")
    if forced in ("0", "1"):
        return JmriState.RUNNING if forced == "1" else JmriState.STOPPED
    try:
        done = subprocess.run(["pgrep", "-u", str(os.getuid()), "-f", _JMRI_PROCESS], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError, AttributeError):  # AttributeError: no os.getuid (Windows)
        return JmriState.UNKNOWN
    return {0: JmriState.RUNNING, 1: JmriState.STOPPED}.get(done.returncode, JmriState.UNKNOWN)


def jmri_running() -> bool:
    """True when PanelPro, DecoderPro, DispatcherPro or CATS runs for this user (jmri_state). JmriCheckError when the
    check cannot say: a caller that refuses to write while JMRI runs must not read that as "not running"."""
    state = jmri_state()
    if state is JmriState.UNKNOWN:
        raise JmriCheckError(
            "cannot tell whether PanelPro, DecoderPro or CATS is running: pgrep did not answer "
            "(set HART_GUARD_JMRI_RUNNING=0 or 1 to give the answer)"
        )
    return state is JmriState.RUNNING


def _override_protected(target: Path) -> bool:
    """While HART_TABLES is set: the checkout's tables.xml, the override file, or anything in the JMRI profile."""
    real = Path(os.path.realpath(target))
    profile = Path(os.path.realpath(paths.JMRI_USER_FILES))
    return (
        real in (Path(os.path.realpath(paths.REPO_TABLES_XML)), Path(os.path.realpath(paths.TABLES_XML)))
        or real == profile
        or profile in real.parents
    )


_atomic_write = files.write_atomic  # the one atomic writer (hartlib.core.files)


# Character escapes, as JDOM (JMRI) and ElementTree write them.
_ET_ESCAPES = re.compile(rb"&#(?:13|10|09);")
_JDOM_ESCAPES = re.compile(rb"&#x[DA9];")
_SERIALIZE_LOCK = threading.Lock()


def _jdom_cdata(text: str) -> str:
    """JDOM2 Format.escapeText: & < > and CR (LF stays the line separator)."""
    try:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\r", "&#xD;")
    except (TypeError, AttributeError) as exc:
        raise TypeError(f"cannot serialize {text!r} (type {type(text).__name__})") from exc


def _jdom_attrib(text: str) -> str:
    """JDOM2 Format.escapeAttribute: & < > " and CR, tab, LF."""
    try:
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
            .replace("\r", "&#xD;")
            .replace("\t", "&#x9;")
            .replace("\n", "&#xA;")
        )
    except (TypeError, AttributeError) as exc:
        raise TypeError(f"cannot serialize {text!r} (type {type(text).__name__})") from exc


def _serialize(root: ET.Element, escapes: str) -> bytes:
    """``root`` without its tail, with JDOM's or ElementTree's character escapes.

    ElementTree's serializer looks its escape helpers up as module globals, so JDOM's are
    swapped in for the call (under a lock). tests/test_tables.py fails if that stops working.
    """
    tail, root.tail = root.tail, None
    try:
        if escapes == "elementtree":
            return ET.tostring(root, encoding="unicode").encode("utf-8")
        with _SERIALIZE_LOCK:
            # ElementTree's private escapers are the one hook for JDOM's escapes; typeshed does not list them
            saved = ET._escape_cdata, ET._escape_attrib  # type: ignore[attr-defined]
            ET._escape_cdata, ET._escape_attrib = _jdom_cdata, _jdom_attrib  # type: ignore[attr-defined]
            try:
                return ET.tostring(root, encoding="unicode").encode("utf-8")
            finally:
                ET._escape_cdata, ET._escape_attrib = saved  # type: ignore[attr-defined]
    finally:
        root.tail = tail


def _check_encoding(data: bytes) -> None:
    m = re.match(rb"<\?xml[^>]*encoding=['\"]([^'\"]+)['\"]", data)
    if m and m.group(1).decode("ascii", "replace").lower().replace("_", "-") not in ("utf-8", "utf8"):
        raise ValueError(f"tables files are UTF-8; this one declares {m.group(1)!r}")


def _root_start(data: bytes) -> int:
    pos = 0
    if data.startswith(b"\xef\xbb\xbf"):
        pos = 3
    while True:
        m = _PROLOG_SKIP.match(data, pos)
        if not m or m.end() == pos:
            return pos
        pos = m.end()


def _root_end(data: bytes, root: ET.Element, start: int) -> int:
    if not isinstance(root.tag, str) or "}" in root.tag:
        raise ValueError("tables root must be a plain element")
    close = b"</" + root.tag.encode("utf-8")
    idx = data.rfind(close)
    if idx >= start:
        gt = data.index(b">", idx)
        return gt + 1
    # Self-closing root: the start tag is the whole element.
    return data.index(b">", start) + 1


# ---------------------------------------------------------------- generic helpers


def elements(el: ET.Element) -> Iterator[ET.Element]:
    """Child elements of ``el``, skipping comments and processing instructions."""
    return (child for child in el if isinstance(child.tag, str))


def remove_child(parent: ET.Element, child: ET.Element) -> None:
    """Remove ``child`` from ``parent``, keeping the indentation of what follows (the last child's tail closes the
    parent, so it goes to the child before it); an emptied parent loses its layout text."""
    kids = list(parent)
    i = kids.index(child)
    if i == len(kids) - 1 and i > 0:
        kids[i - 1].tail = child.tail
    parent.remove(child)
    if not len(parent):
        parent.text = None


# Where JMRI 5.16 stores a reference to another bean, by its name: Signal Mast Logic (DefaultSignalMastLogicManagerXml:
# the source and destination masts, and the blocks, turnouts, sensors, masts and section a destination lists) and a
# block's paths (BlockManagerXml: the next block, and each turnout setting).
REFERENCE_TEXTS = frozenset(
    {
        "sourceSignalMast",
        "destinationSignalMast",
        "blockName",
        "turnoutName",
        "sensorName",
        "mastName",
        "associatedSection",
    }
)
REFERENCE_ATTRS = frozenset({"source", "destination", "block", "systemName"})


def names_any(
    el: ET.Element,
    names: Iterable[str] = (),
    match: Callable[[str], object] | None = None,
    *,
    references_only: bool = True,
    deep: bool = True,
) -> bool:
    """Whether ``el`` (and, with ``deep``, anything in it) names one of ``names`` or a value ``match`` accepts.
    ``references_only``: only where JMRI stores a bean reference (REFERENCE_TEXTS, REFERENCE_ATTRS), so a comment or
    a setting that happens to read like a name is not one; off, every text and attribute value counts."""
    names = frozenset(names)
    for x in el.iter() if deep else (el,):
        if not isinstance(x.tag, str):
            continue
        values = [x.text] if not references_only or x.tag in REFERENCE_TEXTS else []
        values += [v for k, v in x.attrib.items() if not references_only or k in REFERENCE_ATTRS]
        for v in values:
            v = (v or "").strip()
            if v and (v in names or (match is not None and match(v))):
                return True
    return False


def text(el: ET.Element | None, child: str) -> str:
    """Stripped text of ``el``'s ``child``; "" when either is missing."""
    if el is None:
        return ""
    return (el.findtext(child) or "").strip()


def system_name(el: ET.Element) -> str:
    """A bean's system name: the ``<systemName>`` child, else the ``systemName`` attribute."""
    return text(el, "systemName") or (el.get("systemName") or "").strip()


def user_name(el: ET.Element) -> str:
    return text(el, "userName")


def by_system_name(beans: Iterable[ET.Element]) -> dict[str, ET.Element]:
    """Map system name -> bean. Later duplicates win, as JMRI's managers do on load."""
    return {sn: el for el in beans if (sn := system_name(el))}


def by_user_name(beans: Iterable[ET.Element]) -> dict[str, ET.Element]:
    """Map user name -> bean, for beans that have one."""
    return {un: el for el in beans if (un := user_name(el))}


def by_any_name(beans: Iterable[ET.Element]) -> dict[str, ET.Element]:
    """Map both system and user names -> bean, as JMRI resolves a name typed in a table."""
    out: dict[str, ET.Element] = {}
    for el in beans:
        for name in (system_name(el), user_name(el)):
            if name:
                out.setdefault(name, el)
    return out


def section(root: ET.Element, container: str, tag: str) -> list[ET.Element]:
    """Every ``<tag>`` directly under every top-level ``<container>`` (all connections)."""
    return [el for box in root.findall(container) for el in box.findall(tag)]


# ---------------------------------------------------------------- beans


def turnouts(root: ET.Element) -> list[ET.Element]:
    """Every table turnout, across the MQTT, internal and LCC managers."""
    return section(root, "turnouts", "turnout")


def sensors(root: ET.Element) -> list[ET.Element]:
    """Every table sensor, across the MQTT and internal managers."""
    return section(root, "sensors", "sensor")


def signal_heads(root: ET.Element) -> list[ET.Element]:
    return section(root, "signalheads", "signalhead")


def masts(root: ET.Element, tags: Iterable[str] = MAST_TAGS) -> list[ET.Element]:
    """Signal masts in file order, ``<signalmast>`` and ``<virtualsignalmast>`` by default."""
    want = tuple(tags)
    return [el for box in root.findall("signalmasts") for el in elements(box) if el.tag in want]


# Upright size in pixels of a mast icon in Layout Editor: JMRI's AAR-1946 aspect images for the appearance types
# HART uses (one-low: SL-1-low, a dwarf; two-searchlight: SL-2-high-abs, a high mast).
MAST_ICON_DWARF = (12, 17)
MAST_ICON_HIGH = (12, 40)


def mast_appearance(system_name: str) -> str:
    """The appearance type of a mast system name: "one-low" from ``IF$shsm:basic:one-low(IH143)`` (or
    ``IF$vsm:basic:one-low($1001)``); "" when the name has no ``prefix:system:appearance`` form."""
    parts = (system_name or "").split(":")
    if len(parts) < 3:
        return ""
    return parts[2].split("(", 1)[0].strip().lower()


def mast_icon_size(system_name: str) -> tuple[tuple[int, int], bool]:
    """(upright icon size, known) for a mast system name: a low (dwarf) appearance is 12 x 17, a high or
    searchlight one 12 x 40. Any other appearance gets the high size and known False, so the caller can say so."""
    look = mast_appearance(system_name)
    if look.endswith("-low") or "dwarf" in look:
        return MAST_ICON_DWARF, True
    if look.endswith("-high") or "searchlight" in look or "-high-" in look:
        return MAST_ICON_HIGH, True
    return MAST_ICON_HIGH, False


def mast_system_names(root: ET.Element) -> dict[str, str]:
    """{user name and system name: system name} for every signal mast, so a slot or icon naming either finds it."""
    out = {}
    for m in masts(root):
        sysname = system_name(m)
        if sysname:
            out[sysname] = sysname
            if user_name(m):
                out[user_name(m)] = sysname
    return out


def blocks(root: ET.Element, *, full: bool = True) -> list[ET.Element]:
    """``<block>`` beans. ``full=True``: the full pass (one per block, with length, sensor
    and paths); ``full=False``: the names-only first pass JMRI writes before it."""
    out = []
    for el in section(root, "blocks", "block"):
        names_only = {child.tag for child in elements(el)} <= {"systemName", "userName"}
        if names_only != full:
            out.append(el)
    return out


def layout_blocks(root: ET.Element) -> list[ET.Element]:
    return section(root, "layoutblocks", "layoutblock")


# ---------------------------------------------------------------- Layout Editor


def layout_editors(root: ET.Element) -> list[ET.Element]:
    return root.findall("LayoutEditor")


def layout_editor(root: ET.Element, name: str | Iterable[str] | None = None) -> ET.Element | None:
    """The Layout Editor panel named ``name`` (default: the main panel, ``MAIN_PANEL_NAMES``)."""
    names = MAIN_PANEL_NAMES if name is None else ((name,) if isinstance(name, str) else tuple(name))
    for panel in layout_editors(root):
        if (panel.get("name") or "").strip() in names:
            return panel
    return None


# The generated Layout Editor panel (build_layout_le.build, written by jmri/build/schematic/build_tables.py) carries this hidden text label.
# The build starts only from tables that hold it (it replaces that panel), and the
# Stage 1 repairs (parked/polish_hart_layout_editor.py, reconcile_dispatcher_stations.py) run only on a panel that holds it.
# A label is used because a PanelPro Store keeps it (and a panel rename), where it drops XML comments and unknown
# attributes.
GENERATED_PANEL_MARKER = "Generated by jmri/build/schematic/build_layout_le.py: positions belong to the build"


def generated_marker_label() -> ET.Element:
    """The hidden text label that marks a generated Layout Editor panel (level 0, top-left corner)."""
    label = ET.Element("positionablelabel")
    for attr, value in (
        ("x", "2"),
        ("y", "2"),
        ("level", "0"),
        ("forcecontroloff", "false"),
        ("hidden", "yes"),
        ("positionable", "false"),
        ("showtooltip", "false"),
        ("editable", "false"),
        ("text", GENERATED_PANEL_MARKER),
        ("size", "9"),
        ("style", "0"),
        ("red", "128"),
        ("green", "128"),
        ("blue", "128"),
        ("hasBackground", "no"),
        ("justification", "left"),
        ("class", "jmri.jmrit.display.configurexml.PositionableLabelXml"),
    ):
        label.set(attr, value)
    return label


def generated_panel(panel: ET.Element | None) -> bool:
    """True when ``panel`` is a generated Layout Editor panel: it holds exactly one marker label.

    Two markers stop with a ValueError naming the panel, so a doubled build never passes unseen."""
    if panel is None:
        return False
    found = [lab for lab in panel.findall("positionablelabel") if lab.get("text") == GENERATED_PANEL_MARKER]
    if len(found) > 1:
        raise ValueError(
            f"Layout Editor panel {panel.get('name')!r} has {len(found)} generated-panel markers, expected one"
        )
    return bool(found)


def without_track_word(text: str) -> str:
    """What a generated panel's station button shows for `text`: no leading "Track " ("EH-1" fits
    the loco marker). Read by reconcile_dispatcher_stations.station_display."""
    return text.removeprefix("Track ")


def require_generated(panel: ET.Element | None, what: str) -> ET.Element:
    """``panel`` when it is a generated Layout Editor panel (generated_panel); else ValueError naming ``what`` (the
    file or option it came from): no panel, a panel that is not generated, or a doubled marker."""
    if panel is None:
        raise ValueError(f"{what}: no main Layout Editor panel ({', '.join(MAIN_PANEL_NAMES)})")
    try:
        generated = generated_panel(panel)
    except ValueError as exc:
        raise ValueError(f"{what}: {exc}") from exc
    if not generated:
        raise ValueError(
            f"{what}: the {panel.get('name')!r} panel is not a generated one "
            "(jmri/build/schematic/build_tables.py writes it)"
        )
    return panel


def require_generated_panel(root: ET.Element, what: str) -> ET.Element:
    """The main Layout Editor panel of the tables ``root`` (layout_editor), which must be a generated one
    (require_generated: ValueError naming ``what`` otherwise). The scripts that edit the panel in place run only on
    the generated panel."""
    return require_generated(layout_editor(root), what)


# Block contents labels (BlockContentsIcon): Layout Editor draws tracks at level 3, labels at 4 sit on top, and level 0
# is behind the panel background, so a label there never shows (a Dispatcher System Stage 1 Store writes them there).
BCI_LEVEL = "4"
BCI_COLOR = ("0", "0", "0")
BCI_DROP_FONT_ATTRS = ("fontFamily", "fontname")
# The font the schematic-maps plugin names on a generated panel's block contents icons (and JMRI's default), so its
# label layer's sizes are the ones JMRI draws: kept there, any other font dropped.
GENERATED_BCI_FONT = "Dialog"


def same_number(stored: str | None, wanted: int) -> bool:
    """True when the attribute value ``stored`` is the number ``wanted`` (JMRI stores "1639.0" for 1639)."""
    try:
        return float(stored or "") == float(wanted)
    except ValueError:
        return False


def _block_contents_wrong(icon: ET.Element, spot: tuple[int, int] | None) -> list[tuple[str, dict[str, str | None]]]:
    name = icon.get("blockcontents") or "?"
    wrong: list[tuple[str, dict[str, str | None]]] = []
    if icon.get("level") != BCI_LEVEL:
        wrong.append(
            (f"BlockContentsIcon {name!r} level={icon.get('level')!r}, expected {BCI_LEVEL}", {"level": BCI_LEVEL})
        )
    for attr, value in zip(("red", "green", "blue"), BCI_COLOR, strict=True):
        if icon.get(attr) != value:
            wrong.append((f"BlockContentsIcon {name!r} {attr}={icon.get(attr)!r}, expected {value!r}", {attr: value}))
    for attr in BCI_DROP_FONT_ATTRS:
        if attr in icon.attrib and icon.get(attr) != GENERATED_BCI_FONT:
            wrong.append((f"BlockContentsIcon {name!r} still has {attr}", {attr: None}))
    if spot is not None:
        x, y = spot
        if not (same_number(icon.get("x"), x) and same_number(icon.get("y"), y)):
            wrong.append(
                (
                    f"BlockContentsIcon {name!r} at ({icon.get('x')}, {icon.get('y')}), expected ({x}, {y})",
                    {"x": str(x), "y": str(y)},
                )
            )
    return wrong


def ensure_block_contents_visible(
    le: ET.Element, *, check: bool, spots: dict[str, tuple[int, int]] | None = None
) -> tuple[int, list[str]]:
    """(changes, errors): every block contents label of panel ``le`` on the label layer (BCI_LEVEL) with black text
    in the plugin's font (GENERATED_BCI_FONT) or JMRI's default; ``spots`` pins those blocks' labels to their (x, y).
    ``check`` reports what it would change and changes nothing."""
    changes = 0
    errors: list[str] = []
    spots = spots or {}
    for icon in le.findall("BlockContentsIcon"):
        for said, attrs in _block_contents_wrong(icon, spots.get(icon.get("blockcontents") or "?")):
            if check:
                errors.append(said)
                continue
            for attr, value in attrs.items():
                if value is None:
                    del icon.attrib[attr]
                else:
                    icon.set(attr, value)
            changes += 1
    return changes, errors


def layout_turnouts(panel: ET.Element) -> list[ET.Element]:
    """``<layoutturnout>`` elements (turnouts and crossovers) on one panel."""
    return panel.findall("layoutturnout")


def continuing_sense(layout_turnout: ET.Element) -> int:
    """CLOSED (2), THROWN (4) or UNKNOWN (1): which table state is the straight-through leg.

    Missing means CLOSED, JMRI's default. UNKNOWN draws both legs and ignores the turnout.
    """
    raw = (layout_turnout.get("continuing") or "").strip()
    try:
        return int(raw) if raw else CLOSED
    except ValueError:
        return UNKNOWN


# ---------------------------------------------------------------- signal mast logic


def mast_logics(root: ET.Element) -> list[ET.Element]:
    """``<signalmastlogic>`` elements, one per source mast."""
    return section(root, "signalmastlogics", "signalmastlogic")


def mast_logic_sources(root: ET.Element) -> dict[str, ET.Element]:
    """Source mast name -> its ``<signalmastlogic>``."""
    return {
        src: logic
        for logic in mast_logics(root)
        if (src := text(logic, "sourceSignalMast") or (logic.get("source") or "").strip())
    }


def mast_logic_pairs(root: ET.Element) -> list[tuple[str, str, ET.Element]]:
    """(source mast, destination mast, ``<destinationMast>``) for every SML pair, in file order."""
    out = []
    for logic in mast_logics(root):
        src = text(logic, "sourceSignalMast") or (logic.get("source") or "").strip()
        for dest in logic.findall("destinationMast"):
            dst = text(dest, "destinationSignalMast") or (dest.get("destination") or "").strip()
            out.append((src, dst, dest))
    return out
