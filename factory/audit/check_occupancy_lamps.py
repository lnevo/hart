#!/usr/bin/env hart-python
"""R48's check (occupancy lamps on every panel are display only): wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import hand_lists  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# why: the tracked files outside parked/ that hold the panel icons the generators write (jmri/AGENTS.md leaves parked/ alone)
PANEL_XML = ("jmri/layouts/hart/output/tables.xml", "jmri/layouts/hart/parked/ctc/GUIObjects.xml")
PANEL_JSON = (hand_lists.PANEL_ITEMS.relative_to(ROOT).as_posix(),)
TABLES = ("jmri/layouts/hart/output/tables.xml",)


def occupancy_sensors(tables: list[ET.Element]) -> set[str]:
    names = {(b.findtext("occupancysensor") or "").strip() for t in tables for b in t.iter("block")}
    for t in tables:
        for s in t.iter("sensor"):
            sys_name, user = (s.findtext("systemName") or "").strip(), (s.findtext("userName") or "").strip()
            if sys_name in names or user in names:
                names |= {sys_name, user}
    return names - {""}


# why: a block's occupancy sensor, a block sensor by name ("BS ...") or a lamp drawn with the circuit-* images
def is_lamp(icon: ET.Element, occupancy: set[str]) -> bool:
    sensor = icon.get("sensor") or ""
    images = " ".join(e.get("url") or "" for e in icon.iter())
    return sensor in occupancy or sensor.startswith("BS ") or "circuit-" in images


def json_icons(data: object) -> list[str]:
    if isinstance(data, dict):
        own = [data["xml"]] if isinstance(data.get("xml"), str) else []
        return own + [x for k, v in data.items() if k != "xml" for x in json_icons(v)]
    if isinstance(data, list):
        return [x for v in data for x in json_icons(v)]
    return []


def lamp_problems(where: str, icons: list[ET.Element], occupancy: set[str]) -> tuple[int, list[str]]:
    lamps = [i for i in icons if is_lamp(i, occupancy)]
    return len(lamps), [
        f"{where}: occupancy lamp {i.get('sensor')!r} has forcecontroloff={i.get('forcecontroloff')!r}; R48 needs "
        '"true" so a click never sets the block occupied (fix the generator that wrote it)'
        for i in lamps
        if i.get("forcecontroloff") != "true"
    ]


def problems(root: Path) -> tuple[int, list[str]]:
    trees, bad = {}, []
    for rel in dict.fromkeys(PANEL_XML + TABLES):
        try:
            trees[rel] = ET.parse(root / rel).getroot()
        except (OSError, ET.ParseError) as e:
            bad.append(f"{rel}: cannot read it ({e})")
    occupancy = occupancy_sensors([trees[t] for t in TABLES if t in trees])
    if not occupancy:
        bad.append(f"{', '.join(TABLES)}: no block names an occupancy sensor, so the check cannot tell a lamp")
    total = 0
    for rel in PANEL_XML:
        if rel in trees:
            n, found = lamp_problems(rel, list(trees[rel].iter("sensoricon")), occupancy)
            total, bad = total + n, bad + found
    for rel in PANEL_JSON:
        try:
            icons = [ET.fromstring(x) for x in json_icons(hand_lists.read_panel_items(root / rel))]
        except (hand_lists.HandListError, ET.ParseError) as e:
            bad.append(f"{rel}: cannot read it ({e})")
            continue
        n, found = lamp_problems(rel, [e for i in icons for e in i.iter("sensoricon")], occupancy)
        total, bad = total + n, bad + found
    if total == 0:
        bad.append(
            f"is_lamp matched no icon in {', '.join(PANEL_XML + PANEL_JSON)}: a rename may have hidden the lamps"
        )
    return total, bad


def main(argv: list[str] | None = None) -> int:
    total, bad = problems(Path(argv[0]) if argv else ROOT)
    for line in bad:
        print(line, file=sys.stderr)
    if not bad:
        print(f"occupancy-lamps: all {total} occupancy lamps are display only")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
