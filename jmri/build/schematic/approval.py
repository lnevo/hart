# why: ci cache-miss test, not for landing
"""Approval fingerprints for the built panels the owner approved (shared by jmri/build/schematic/check_approved.py).

A fingerprint is one line per element: its sha256 (attributes sorted, layout whitespace dropped) and what it is. The
first line is the root's own attributes, the last the whole document's hash.

What is guarded (OUTPUTS): the three-level "HART Railroad" Layout Editor panel in the live tables.xml (staging, main
and upper in one panel) and the two CATS desks. The check reads the built files; it never builds. The Layout Editor
window and view attributes (VIEW_ATTRS: position, window and panel size, zoom, edit-mode switches) are left out of
the hash, since every PanelPro Store rewrites them; everything that draws or joins track is kept. The live panel is
read from this checkout's tables.xml (paths.REPO_TABLES_XML), never from HART_TABLES. le-panel is also checked by
structure (le_structure.py, approved_le_panel.structure): a panel whose fingerprint drifts but whose structure is the
approved one passes, and an agent restamps it (--restamp); a change of structure fails and goes to the owner.
"""

from __future__ import annotations

import copy
import datetime
import hashlib
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")

import le_structure  # noqa: E402
from hartlib.layout import paths  # noqa: E402
from hartlib.core import paths as core_paths  # noqa: E402
from hartlib.layout import tables  # noqa: E402

DATA = paths.LAYOUT_DATA / "schematic"
PANEL_NAME = "HART Railroad"
NAME_ATTRS = (
    "ident",
    "signalmast",
    "text",
    "blockcontents",
    "sensor",
    "turnout",
    "TEMPLATENAME",
    "NAME",
    "USERNAME",
    "FONTKEY",
    "KEY",
    "LABEL",
)
# Written by PanelPro itself on every Store, or when the editor's mode is switched: not the panel's drawing.
VIEW_ATTRS = frozenset(
    {
        "x",
        "y",
        "windowheight",
        "windowwidth",
        "panelheight",
        "panelwidth",
        "xscale",
        "yscale",
        "editable",
        "positionable",
        "controlling",
        "showhelpbar",
        "drawgrid",
        "snaponadd",
        "snaponmove",
        "tooltipsnotedit",
        "tooltipsinedit",
        "sliders",
        "scrollable",
        "gridSize",
        "gridSize2nd",
    }
)
# Elements whose children are fingerprinted one by one (a desk keeps nearly everything in one TRACKPLAN).
EXPAND = frozenset({"TRACKPLAN"})
REAPPROVE = "python3 jmri/build/schematic/check_approved.py --approve"
RESTAMP = "python3 jmri/build/schematic/check_approved.py --restamp"
RESTAMPED = "restamped (moved, structure as the owner approved it)"
STRUCTURE_SHOWN = 40
STRUCTURE_NOTE = (
    '# The structure of the "HART Railroad" Layout Editor panel as the owner approved it (jmri/build/schematic/\n'
    "# le_structure.py; written by check_approved.py --approve le-panel). A panel whose fingerprint drifts but whose\n"
    "# structure is this one passes check_approved.py and is restamped by an agent; any change here is the owner's.\n"
)


class ApprovalError(Exception):
    """A fingerprint cannot be read or written, or an output is not the approved one."""


def elements(el: ET.Element) -> list[ET.Element]:
    """el's children without comments and processing instructions (their tag is a function, not text)."""
    return [c for c in el if isinstance(c.tag, str)]


def canon_sorted(el: ET.Element, drop_attrs: frozenset[str] = frozenset()) -> str:
    """An element as text with each element's attributes in name order, no comments, no whitespace-only text or
    tail; text with content is kept exactly. `drop_attrs` leaves those attributes of `el` itself out."""
    e = copy.deepcopy(el)
    for k in drop_attrs:
        e.attrib.pop(k, None)
    for c in e.iter():
        for child in [x for x in c if not isinstance(x.tag, str)]:
            c.remove(child)
    for c in e.iter():
        c.attrib = dict(sorted(c.attrib.items()))
        c.tail = c.tail if (c.tail or "").strip() else None
        c.text = c.text if (c.text or "").strip() else None
    e.tail = None
    return ET.tostring(e, encoding="unicode")


def _sha(el: ET.Element, drop_attrs: frozenset[str] = frozenset()) -> str:
    return hashlib.sha256(canon_sorted(el, drop_attrs).encode()).hexdigest()


def element_label(el: ET.Element, index: int, prefix: str = "") -> str:
    """What an element is, for a message: its tag and a name-like attribute, else its X,Y place (and its first
    child's name), else its position."""
    name = next((el.get(a) for a in NAME_ATTRS if el.get(a)), None)
    if name is None and el.get("X") is not None and el.get("Y") is not None:
        inner = next((c.get("NAME") for c in elements(el) if c.get("NAME")), None)
        name = f"{el.get('X')},{el.get('Y')}" + (f" {inner}" if inner else "")
    return f"{prefix}{el.tag} {' '.join((name or f'#{index}').split())}"


def fingerprint(root: ET.Element, kind: str, drop_attrs: frozenset[str] = frozenset()) -> list[tuple[str, str]]:
    """[(sha256, what)]: the root's own attributes (less `drop_attrs`), each child in order (the children of an
    EXPAND element one by one, labelled TAG/CHILD), then the whole root (less `drop_attrs`)."""
    head = ET.Element(root.tag, root.attrib)
    out = [(_sha(head, drop_attrs), f"{kind} {root.get('name') or root.tag}")]
    n = 0
    for el in elements(root):
        if el.tag in EXPAND:
            out.append((_sha(ET.Element(el.tag, el.attrib)), element_label(el, n)))
            out += [(_sha(c), element_label(c, i, f"{el.tag}/")) for i, c in enumerate(elements(el))]
        else:
            out.append((_sha(el), element_label(el, n)))
        n += 1
    out.append((_sha(root, drop_attrs), "panel"))
    return out


def format_fingerprint(fp: list[tuple[str, str]], note: str) -> str:
    return note + "\n".join(f"{h} {what}" for h, what in fp) + "\n"


def parse_fingerprint(text: str, label: str, kind: str) -> list[tuple[str, str]]:
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        m = re.fullmatch(r"([0-9a-f]{64}) (\S.*)", line)
        if not m:
            raise ApprovalError(f"{label} line {n}: not '<sha256> <what>'")
        out.append((m.group(1), m.group(2)))
    if len(out) < 2 or out[-1][1] != "panel":
        raise ApprovalError(f"{label}: no panel hash on its last line")
    if not out[0][1].startswith(f"{kind} "):
        raise ApprovalError(f"{label}: its first line should be the {kind} root's own attributes, not {out[0][1]!r}")
    return out


def compare(want: list[tuple[str, str]], got: list[tuple[str, str]]) -> str | None:
    """None when the two fingerprints agree, else the first difference in words (child 1 is the first child)."""
    if want[-1] == got[-1]:
        return None
    for i, (w, g) in enumerate(zip(want[:-1], got[:-1])):
        if w != g:
            if i == 0:
                return "the root's own attributes changed"
            return f"child {i} is {g[1]}, approved {w[1]}" + (" (changed)" if w[1] == g[1] else "")
    if len(got) != len(want):
        return f"it has {len(got) - 2} children, approved {len(want) - 2}"
    return "the whole-document hash differs"


@dataclass(frozen=True)
class Output:
    key: str
    what: str
    source: Path  # the built file
    approved: Path  # its fingerprint
    kind: str
    panel: str | None = None  # for tables.xml: the Layout Editor panel's name
    drop_attrs: frozenset[str] = frozenset()  # attributes of the root left out of the hash
    structure: Path | None = None  # why: a drift that keeps this approved structure passes (le_structure.py)


OUTPUTS = (
    Output(
        "le-panel",
        'the "HART Railroad" Layout Editor panel (staging, main and upper)',
        paths.REPO_TABLES_XML,
        DATA / "approved_le_panel.sha256",
        "LayoutEditor",
        PANEL_NAME,
        VIEW_ATTRS,
        DATA / "approved_le_panel.structure",
    ),
    Output(
        "cats-ctc",
        "the CATS CTC desk",
        paths.REPO_ROOT / "cats/panels/HART_CTC.xml",
        DATA / "approved_cats_ctc.sha256",
        "DOCUMENT",
    ),
    Output(
        "cats-abs",
        "the CATS ABS desk",
        paths.REPO_ROOT / "cats/panels/HART_ABS.xml",
        DATA / "approved_cats_abs.sha256",
        "DOCUMENT",
    ),
)


def load_root(out: Output) -> ET.Element:
    """The element to fingerprint: the named panel of a tables file, or a desk file's root."""
    try:
        data = out.source.read_bytes()
    except OSError as exc:
        raise ApprovalError(f"cannot read {out.what} ({core_paths.rel(out.source)}): {exc}") from exc
    try:
        if out.panel is None:
            return ET.fromstring(data)
        panel = tables.layout_editor(tables.loads(data).root, out.panel)
    except ET.ParseError as exc:
        raise ApprovalError(f"{core_paths.rel(out.source)} is not valid XML: {exc}") from exc
    if panel is None:
        raise ApprovalError(f"{core_paths.rel(out.source)} has no Layout Editor panel named {out.panel!r}")
    return panel


def note_for(out: Output, date: str) -> str:
    return (
        f"# {out.what[0].upper()}{out.what[1:]} ({core_paths.rel(out.source)}) as approved by the owner on {date}\n"
        "# (recorded by jmri/build/schematic/check_approved.py --approve; checked by ./factory/check.sh and make panels\n"
        "# CHECK=1). One line per element, in order: its sha256 (attributes sorted, layout whitespace dropped, the\n"
        "# editor's window and view attributes left out) and what it is; the first line is the root's own\n"
        "# attributes, the last the whole document's hash.\n"
    )


def approve(out: Output, date: str | None = None, slots: ModuleType | None = None) -> None:
    root = load_root(out)
    if out.structure is not None:
        _write(out.structure, STRUCTURE_NOTE + format_structure(le_structure.structure(root, slots or _slots())))
    _write_fingerprint(out, root, note_for(out, date or datetime.date.today().isoformat()))


def restamp(out: Output, date: str | None = None, slots: ModuleType | None = None) -> None:
    root = load_root(out)
    if out.structure is None:
        raise ApprovalError(f"{out.key} has no approved structure to restamp against: the owner approves it")
    diff = structure_differences(out, root, slots)
    if diff:
        raise ApprovalError(_structure_message(out, diff))
    when = date or datetime.date.today().isoformat()
    _write_fingerprint(out, root, note_for(out, when).replace("as approved by the owner", RESTAMPED))


def _write_fingerprint(out: Output, root: ET.Element, note: str) -> None:
    _write(out.approved, format_fingerprint(fingerprint(root, out.kind, out.drop_attrs), note))


def _write(path: Path, text: str) -> None:
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise ApprovalError(f"cannot write {core_paths.rel(path)}: {exc}") from exc


def check(out: Output, slots: ModuleType | None = None) -> str | None:
    """ApprovalError unless the output is the approved one or, with out.structure, keeps that structure (a note)."""
    try:
        text = out.approved.read_text(encoding="utf-8")
    except OSError as exc:
        raise ApprovalError(
            f"{out.key}: cannot read the approved fingerprint {core_paths.rel(out.approved)}: {exc}; "
            f"after the owner approves {out.what}, run {REAPPROVE} {out.key}"
        ) from exc
    want = parse_fingerprint(text, core_paths.rel(out.approved), out.kind)
    root = load_root(out)
    diff = compare(want, fingerprint(root, out.kind, out.drop_attrs))
    if not diff:
        return None
    if out.structure is None:
        raise ApprovalError(
            f"{out.key}: {out.what} ({core_paths.rel(out.source)}) is not the one the owner approved "
            f"({core_paths.rel(out.approved)}): {diff}. If the owner approved this change, run "
            f"{REAPPROVE} {out.key}; otherwise undo it"
        )
    moved = structure_differences(out, root, slots)
    if moved:
        raise ApprovalError(_structure_message(out, moved))
    return (
        f"{out.key}: moved ({diff}), structure as approved ({core_paths.rel(out.structure)}): no owner approval "
        f"needed once the strict audit, mast, SML and layout-facts checks pass; record it with {RESTAMP} {out.key}"
    )


def structure_differences(out: Output, root: ET.Element, slots: ModuleType | None = None) -> list[str]:
    assert out.structure is not None
    try:
        text = out.structure.read_text(encoding="utf-8")
    except OSError as exc:
        raise ApprovalError(
            f"{out.key}: cannot read the approved structure {core_paths.rel(out.structure)}: {exc}; after the owner "
            f"approves {out.what}, run {REAPPROVE} {out.key}"
        ) from exc
    want = parse_structure(text, core_paths.rel(out.structure))
    return le_structure.differences(want, le_structure.structure(root, slots or _slots()))


def _structure_message(out: Output, diff: list[str]) -> str:
    shown = "\n  ".join(diff[:STRUCTURE_SHOWN])
    more = f"\n  ... and {len(diff) - STRUCTURE_SHOWN} more" if len(diff) > STRUCTURE_SHOWN else ""
    return (
        f"{out.key}: the structure of {out.what} ({core_paths.rel(out.source)}) is not the approved one "
        f"({core_paths.rel(out.structure or out.approved)}); a change of structure goes to the owner. If the owner "
        f"approved it, run {REAPPROVE} {out.key}; otherwise undo it. Differences (- approved, + now):\n  {shown}{more}"
    )


def format_structure(s: dict[str, list[str]]) -> str:
    return "".join(f"{section}: {line}\n" for section in le_structure.sections() for line in s.get(section, []))


def parse_structure(text: str, label: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {k: [] for k in le_structure.sections()}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        section, sep, fact = line.partition(": ")
        if not sep or section not in out:
            raise ApprovalError(
                f"{label} line {n}: not '<section>: <fact>' with a section of {le_structure.sections()}"
            )
        out[section].append(fact)
    return out


def _slots() -> ModuleType:
    import le_common

    try:
        return le_common.slots_module()
    except le_common.BuildError as exc:
        raise ApprovalError(f"the structure check reads masts through the schematic-maps plugin: {exc}") from exc
