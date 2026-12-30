#!/usr/bin/env hart-python
"""Layout Editor panel structure and its comparison: wiki/pipelines/schematic-panels.md"""

from __future__ import annotations

import argparse
import math
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from hartlib.layout import tables  # noqa: E402

LEGS = "ABCD"
CHAR_WIDTH = 0.6  # why: a label's width per character as a share of its size, to find its centre

Structure = dict[str, list[str]]
Line = tuple[tuple[float, float], tuple[float, float], str]


class StructureError(Exception):
    pass


def sections() -> tuple[str, ...]:
    return ("turnouts", "block graph", "masts", "labels", "block contents", "items", "joins", "end bumpers")


class _Panel:
    def __init__(self, panel: ET.Element, slots: ModuleType) -> None:
        self.el, self.slots = panel, slots
        self.segs = {s.get("ident"): s for s in panel.findall("tracksegment")}
        self.points = {p.get("ident"): p for p in panel.findall("positionablepoint")}

    def block(self, seg_ident: str | None) -> str:
        s = self.segs.get(seg_ident or "")
        return (s.get("blockname") or "-") if s is not None else "-"


def structure(panel: ET.Element, slots: ModuleType) -> Structure:
    p = _Panel(panel, slots)
    out: dict[str, list[str]] = {k: [] for k in sections()}
    _turnouts(p, out)
    _points(p, out)
    out["joins"] = [
        f"{s.get('blockname') or '-'}: {' | '.join(sorted(_beyond(p, s, i) for i in (1, 2)))}"
        for s in p.segs.values()
        if s.get("hidden") == "yes"
    ]
    out["masts"] = _masts(p)
    out["labels"] = _labels(p)
    out["block contents"] = [
        f"{el.get('blockcontents')}{' hidden' if el.get('hidden') == 'yes' else ''}"
        for el in panel.findall("BlockContentsIcon")
    ]
    out["items"] += _items(panel)
    return {k: sorted(v) for k, v in out.items()}


def _turnouts(p: _Panel, out: dict[str, list[str]]) -> None:
    for t in p.el.findall("layoutturnout"):
        name, own = t.get("turnoutname") or "-", t.get("blockname") or "-"
        legs = []
        for leg in LEGS:
            far = t.get(f"connect{leg.lower()}name")
            if not far:
                continue
            mine = (t.get(f"block{leg.lower()}name") if leg != "A" else None) or own
            legs.append(f"{leg} {mine} > {p.block(far)}")
            if mine != p.block(far):
                out["block graph"].append(f"{' | '.join(sorted((mine, p.block(far))))} via {name} {leg}")
        out["turnouts"].append(f"{name} {t.get('type')}: " + "; ".join(legs))


def _points(p: _Panel, out: dict[str, list[str]]) -> None:
    for pt in p.points.values():
        ends = [p.block(pt.get(f"connect{i}name")) for i in (1, 2) if pt.get(f"connect{i}name")]
        kind = pt.get("type")
        if kind == "ANCHOR":
            if len(ends) == 2 and ends[0] != ends[1]:
                out["block graph"].append(f"{' | '.join(sorted(ends))} via anchor")
        elif kind == "END_BUMPER":
            masts = [f"{d} {pt.get(f'{d}boundsignalmast')}" for d in ("east", "west") if pt.get(f"{d}boundsignalmast")]
            out["end bumpers"].append(" ".join([ends[0] if ends else "-", *masts]))
        else:
            out["items"].append(f"point {kind}")


def _beyond(p: _Panel, seg: ET.Element, end: int) -> str:
    name, kind = seg.get(f"connect{end}name") or "", seg.get(f"type{end}") or ""
    if kind != "POS_POINT":
        return f"{kind} {name}"
    pt = p.points.get(name)
    if pt is None:
        return "-"
    other = [pt.get(f"connect{i}name") for i in (1, 2) if pt.get(f"connect{i}name") not in (None, seg.get("ident"))]
    return p.block(other[0]) if other else pt.get("type") or "-"


def _masts(p: _Panel) -> list[str]:
    icons = {el.get("signalmast"): el.get("hidden") == "yes" for el in p.el.findall("signalmasticon")}
    out, placed = [], set()
    for m in p.slots.Index(p.el).masts():
        placed.add(m["mast"])
        where = f"{m['turnout']} {m['slot']}" if m["kind"] == "turnout" else f"{m['kind']} {m['slot']}bound"
        icon = "no icon" if m["mast"] not in icons else "hidden icon" if icons[m["mast"]] else "icon"
        out.append(f"{m['mast']} at {where}: faces {m['facing']}, protects {', '.join(m['protects']) or '-'}; {icon}")
    return out + [f"{name}: icon, in no slot" for name in icons if name not in placed]


def _drawn_lines(p: _Panel) -> list[Line]:
    ix = p.slots.Index(p.el)
    lines = [
        (ix.coords(s.get("connect1name"), s.get("type1")), ix.coords(s.get("connect2name"), s.get("type2")),
         s.get("blockname") or "-")
        for s in p.segs.values()
        if s.get("hidden") != "yes"
    ]  # fmt: skip
    for t in p.el.findall("layoutturnout"):
        centre = (float(t.get("xcen") or 0), float(t.get("ycen") or 0))
        for leg in LEGS:
            if t.get(f"connect{leg.lower()}name"):
                own = (t.get(f"block{leg.lower()}name") if leg != "A" else None) or t.get("blockname") or "-"
                lines.append((centre, ix.leg_coords(t, leg), own))
    return lines


def _labels(p: _Panel) -> list[str]:
    lines = _drawn_lines(p)
    return [
        f"{' '.join(el.get('text', '').split())!r}{' hidden' if el.get('hidden') == 'yes' else ''} "
        f"by {nearest_block(el, lines)}"
        for el in p.el.findall("positionablelabel")
        if el.get("text") is not None
    ]


def nearest_block(label: ET.Element, lines: Sequence[Line]) -> str:
    size = float(label.get("size") or 12)
    x = float(label.get("x") or 0) + CHAR_WIDTH * size * len(label.get("text") or "") / 2
    y = float(label.get("y") or 0) + size / 2
    best = min(lines, key=lambda ln: (_distance((x, y), ln[0], ln[1]), ln[2]), default=None)
    return best[2] if best else "-"


def _distance(pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    k = 0.0 if n == 0 else max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / n))
    return math.hypot(pt[0] - a[0] - k * dx, pt[1] - a[1] - k * dy)


def _items(panel: ET.Element) -> list[str]:
    return (
        [f"sensor icon {el.get('sensor')}" for el in panel.findall("sensoricon")]
        + [f"head icon {el.get('signalhead')}" for el in panel.findall("signalheadicon")]
        + [
            f"picture {icon.get('url')}"
            for el in panel.findall("positionablelabel")
            if el.get("text") is None
            for icon in el.findall("icon")
        ]
        + [
            f"shape {el.get('type')} level {el.get('level')}, {len(el.findall('points/point'))} points"
            for el in panel.findall("layoutShape")
        ]
    )


def differences(old: Mapping[str, list[str]], new: Mapping[str, list[str]]) -> list[str]:
    out = []
    for section in sections():
        was, now = Counter(old.get(section, [])), Counter(new.get(section, []))
        out += [f"{section}: - {line}" for line in sorted((was - now).elements())]
        out += [f"{section}: + {line}" for line in sorted((now - was).elements())]
    return out


def read_panel(path: Path, name: str = tables.MAIN_PANEL_NAME) -> ET.Element:
    try:
        root = tables.loads(path.read_bytes()).root
    except (OSError, ET.ParseError) as exc:
        raise StructureError(f"{path}: {exc}") from exc
    panel = tables.layout_editor(root, name)
    if panel is None:
        raise StructureError(f"{path} has no Layout Editor panel named {name!r}")
    return panel


def counts(s: Mapping[str, list[str]]) -> str:
    return ", ".join(f"{len(v)} {k}" for k, v in s.items())


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="compare the structure of a Layout Editor panel in two tables files")
    ap.add_argument("old", type=Path, help="a tables file")
    ap.add_argument("new", type=Path, help="a tables file")
    main_name = tables.MAIN_PANEL_NAME
    ap.add_argument("--panel", default=main_name, help=f"the Layout Editor panel to compare (default {main_name!r})")
    args = ap.parse_args(argv)
    import le_common

    try:
        slots = le_common.slots_module()
        old, new = (structure(read_panel(path, args.panel), slots) for path in (args.old, args.new))
    except (StructureError, le_common.BuildError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    diff = differences(old, new)
    if not diff:
        print(f"same structure: {counts(new)}")
        return 0
    print(f"structure differs ({len(diff)} line(s)):")
    for line in diff:
        print(f"  {line}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
