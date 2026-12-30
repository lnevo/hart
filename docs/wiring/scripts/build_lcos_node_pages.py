#!/usr/bin/env hart-python
"""Write the LCOS Signal Manager reference: one Markdown page per LCOS node, under docs/wiring/lcos/nodes/.

  python3 docs/wiring/scripts/build_lcos_node_pages.py           write every node's page and the index page
  python3 docs/wiring/scripts/build_lcos_node_pages.py --check   exit 1 when a committed page differs from what it would
                                                                 write, or a page is there that it would not write

One section per signal head of the node, in the order the Signal Manager screens ask: the signal and its ports,
the aligned turnout, the OR aspect, the block checkboxes, then each aspect the head lights (plus Stop) and what drives
it in JMRI. A head sits on the node that drives its lamps: the node wiring.csv wires it to, else the node
docs/wiring/README.md plans its mast on, else the node of its plant's turnout.
Sources, all read only:
  masts.csv (hartlib.layout.level_masts)                      the masts, their heads, plant, facing and protected blocks
  switches.csv (hartlib.layout.railroad_facts)                each plant's closed and thrown legs
  the device master (hartlib.layout.devices)                  names, nodes and the Node: N Block: B of each detector
  jmri/layouts/hart/data/wiring.csv (hartlib.layout.wiring)    the ports, LCOS signal index and UID of a wired head
  docs/wiring/README.md                                the planned ports of a head not wired yet, marked "plan"
  docs/wiring/lcos/lcos_signal_logic.csv, _notes.csv   the owner's logic and watch lists of a wired head, keyed by
                                                       mast ID (build_lcos_signal_manager_plan.load_keyed)
  discovered_sml.xml (hartlib.layout.tables_sml)              JMRI's Signal Mast Logic destinations
Values the data does not hold print as a dash; values the old legend's rule gives are marked "rule". The pages have
no date, so a rerun on the same data writes the same bytes.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import devices, level_masts  # noqa: E402
from hartlib.core import paths  # noqa: E402
from hartlib.layout import railroad_facts  # noqa: E402
from hartlib.layout import tables_sml  # noqa: E402
from hartlib.layout import head_lamps, wiring  # noqa: E402
from hartlib.layout.levels import LOWER, LOWER_TEXT  # noqa: E402
from hartlib.core.errors import FactsError  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
from build_lcos_signal_manager_plan import LOGIC, NOTES, load_keyed, mast_names, port_index  # noqa: E402
from head_plan import WIRING_README, PlanHead, read_plan, read_unplaced  # noqa: E402  (re-exported for the tests)

ROOT = paths.REPO_ROOT
LCOS = ROOT / "docs/wiring/lcos"
OUT = LCOS / "nodes"
BLOCK_RE = re.compile(r"Node: (\d+) Block: (\d+)")
TURNOUT_RE = re.compile(r"Node: (\d+) Turnout: (\d+)")
TYPE_RE = re.compile(r"shsm:basic:([a-z-]+)\(")
ROLE = {"Top": "T", "Bottom": "B"}
# The lamps each head shows per mast aspect (JMRI's appearance files) and the two-head types: hartlib.layout.head_lamps.
APPEARANCE, TWO_HEAD = head_lamps.APPEARANCE, head_lamps.TWO_HEAD
PORT_OF = {"red": "A (Stop)", "yellow": "B (Approach)", "green": "C (Clear)"}


class PageError(ValueError):
    """A mast or head the pages cannot describe; the message names the mast and what is wrong."""


@dataclass
class Head:
    mast: str
    role: str  # T, B or S
    name: str  # Head 6LB
    system_name: str
    lamp: int  # 0 top or single, 1 bottom: its place in the appearance tuple
    wired: dict = field(default_factory=dict)


@dataclass
class Route:
    polarity: str  # Main or Diverged
    exit_block: str  # the block the route leaves the plant into


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_ends(block_id: str) -> set[str]:
    """The end keys of a block's plan runs: a track's ("block:1C-5A#1+1C-5A#2" -> {"1C", "5A"}), each run key being
    track_names.run_of of its two ends, a switch's points end its number then "A"; a crossover half's OS
    ("os:35:A-39A" -> {"A", "39A"}, the half that leads to Switch 39's points). A plain OS ("os:5") has none."""
    if block_id.startswith("block:"):
        return {end for run in block_id[len("block:") :].split("+") for end in run.split("#", 1)[0].split("-")}
    parts = block_id.split(":", 2)
    return set(parts[2].split("-")) if parts[0] == "os" and len(parts) == 3 else set()


def heads_of(mast: dict[str, str]) -> list[Head]:
    out = []
    parts = [p.split("=", 1) for p in mast["head_system_names"].split(";") if "=" in p]
    for i, (system, name) in enumerate(parts):
        role = ROLE.get(name.rsplit(" ", 1)[-1], "S") if len(parts) > 1 else "S"
        out.append(Head(mast["mast"], role, name, system, i))
    return out


def mast_type(mast: dict[str, str]) -> str:
    m = TYPE_RE.search(mast["system_name"])
    return m.group(1) if m else ""


def routes(mast: dict[str, str], legs: tuple[str, str], points: str) -> list[Route]:
    """The routes through the mast's plant: from the points, Main to the closed leg and Diverged to the thrown leg;
    from a leg, the one polarity that joins that leg to the points."""
    closed, thrown = legs
    if mast["facing"] == closed:
        return [Route("Main", points)]
    if mast["facing"] == thrown:
        return [Route("Diverged", points)]
    return [Route("Main", closed), Route("Diverged", thrown)]


def head_routes(head: Head, mtype: str, all_routes: list[Route]) -> list[Route]:
    """The routes a head clears: a two-head mast's top Main and bottom Diverged (the old legend's rule), any other
    head every route of its mast."""
    if mtype in TWO_HEAD and len(all_routes) == 2:
        return [all_routes[head.lamp]]
    return all_routes


def or_aspect(mast: dict[str, str]) -> str:
    """The OR aspect of a head with no logic row: Approach on an intermediate (a mast at no plant, Masts 81 and 82 on
    the K-1/K-2 balloon), Stop on every other head (README.md's Signal Manager table)."""
    return "Approach" if not mast["switch"] else "Stop"


def checkbox(detector_node: int, block: int, node: int) -> str:
    """The Signal Manager checkbox: local B-1 on the head's own node, remote 8 + (B-1) on another (old legend)."""
    return f"Local {block - 1}" if detector_node == node else f"Remote {8 + block - 1} (Node {detector_node})"


class Data:
    def __init__(self) -> None:
        index = devices.load()
        self.by_name = {(r.layer, r.user_name): r for r in index if r.level == LOWER}
        lower = [r for r in index if r.level == LOWER]
        self.detector_of = {r.blocks: r for r in lower if r.layer == "occupancy" and r.blocks}
        self.block_ends = {r.user_name: run_ends(r.id) for r in lower if r.layer == "block" and r.id}
        self.masts = [m for m in read_csv(level_masts.PATH) if m["level"] == LOWER_TEXT]
        self.switch_rows = [
            s
            for s in railroad_facts.read_switch_rows(railroad_facts.Sources.under().switches)
            if s.level == LOWER and s.os_block
        ]
        names = mast_names(index)
        self.logic = load_keyed(LOGIC, names)
        self.notes = load_keyed(NOTES, names)
        readme = WIRING_README.read_text(encoding="utf-8")
        self.plan = read_plan(readme)
        self.unplaced = read_unplaced(readme)
        self.wired: dict[tuple[str, str], dict] = {}
        for row in wiring.digicon_rows():
            entry = self.wired.setdefault((row["mast_user_name"], row["disc_role"]), {**row, "lamps": {}})
            entry["lamps"][row["lamp_color"]] = row["port_id"]
        self.sml: dict[str, list[str]] = {}
        for logic in ET.parse(tables_sml.DISCOVERED).getroot().iter("signalmastlogic"):
            self.sml[logic.get("source", "")] = [
                d.get("destination", "")
                for d in logic.iter("destinationMast")
                if (d.findtext("enabled") or "") == "yes"
            ]

    def turnout_node(self, switch: str) -> tuple[int, int] | None:
        row = self.by_name.get(("turnout", f"Switch {switch}"))
        m = TURNOUT_RE.search(row.wiring if row else "")
        return (int(m.group(1)), int(m.group(2))) if m else None

    def head_node(self, mast: dict[str, str], head: Head) -> int | None:
        """The node that drives the head's lamps: wired, else the node the README plans its mast on (also when the
        README's heads differ from masts.csv's), else the node a README "not placed" row lists it on, else its plant's
        turnout node."""
        key = (mast["mast"], head.role)
        if key in self.wired:
            return int(self.wired[key]["parent_node_id"].lstrip("C"))
        planned = self.planned_heads(mast["mast"])
        if planned:
            return planned[0][1].node
        if key in self.unplaced:
            return self.unplaced[key]
        at = self.turnout_node(mast["switch"]) if mast["switch"] else None
        return at[0] if at else None

    def planned_heads(self, mast: str) -> list[tuple[str, PlanHead]]:
        """[(role, PlanHead)] of the README's rows for the mast, whatever heads masts.csv gives it now."""
        return [(role, p) for (m, role), p in self.plan.items() if m == mast]

    def legs(self, protects: str) -> tuple[str, str] | None:
        for s in self.switch_rows:
            if s.os_block == protects:
                return s.closed_leg, s.thrown_leg
        return None

    def points(self, protects: str, legs: tuple[str, str]) -> str:
        """The block on the points side: the facing block of a mast at the same OS that is neither leg, else the OS
        of the plant whose leg leads into this one (Switch 3's points face OS Switch 1); when neither names it (no
        mast faces Switch 5's points), the track whose plan run ends at the switch's points
        (Track Brick-Plane, run 1C-5A)."""
        found = {m["facing"] for m in self.masts if m["protects"] == protects and m["facing"] not in legs}
        found |= {s.os_block for s in self.switch_rows if protects in (s.closed_leg, s.thrown_leg)}
        if not found:
            row = next((s for s in self.switch_rows if s.os_block == protects), None)
            found = {name for name, ends in self.block_ends.items() if row and f"{row.switch}A" in ends}
            if len(found) > 1:
                raise PageError(
                    f"{protects}: no mast or plant names its points side, and the plan runs at "
                    f"Switch {row.switch if row else '?'}'s points end in {', '.join(sorted(found))}"
                )
        return " / ".join(sorted(found)) or "-"

    def detector_of_name(self, name: str) -> str:
        """The block a detector name (BS Switch 5) watches, so a notes row reads like a derived one."""
        row = self.by_name.get(("occupancy", name))
        return row.blocks if row else name

    def detector(self, block: str, node: int) -> str:
        row = self.detector_of.get(block)
        m = BLOCK_RE.search(row.wiring) if row else None
        if row is None or m is None:
            return f"{block}: no detector"
        at, index = int(m.group(1)), int(m.group(2))
        return f"{row.user_name} (Node: {at} Block: {index}) -> {checkbox(at, index, node)}"

    def heads_by_node(self) -> dict[int | None, list[tuple[dict[str, str], Head]]]:
        """{node: [(mast, head)]} of every head of a level 1 mast, None for a head with no node."""
        out: dict[int | None, list[tuple[dict[str, str], Head]]] = {}
        for m in self.masts:
            for h in heads_of(m):
                out.setdefault(self.head_node(m, h), []).append((m, h))
        return out


def facing_of(data: Data, mast: str) -> str:
    return next((m["facing"] for m in data.masts if m["mast"] == mast), "")


def port_rows(data: Data, key: tuple[str, str], node: int) -> list[str]:
    """Screen 1's rows: the wired signal and ports, else the README's plan marked "plan", else dashes."""
    wired, plan = data.wired.get(key), data.plan.get(key)
    if wired:
        signal = f"{wired['signal_index']} (UID {wired['uid']}, packed IH{wired['packed']})"
        out = [f"| LCOS signal | {signal} | wiring.csv |"]
        for color, port in (("R", "A (Stop)"), ("Y", "B (Approach)"), ("G", "C (Clear)")):
            pid = wired["lamps"][color]
            out.append(f"| Port {port} | {port_index(pid)} ({pid}) | wiring.csv |")
        return out
    if plan:
        uid = plan.signal_index + wiring.LCOS["head"].uid
        out = [f"| LCOS signal | plan: {plan.signal_index} (UID {uid}, packed IH{plan.packed}) | plan: README.md |"]
        for ou, port in zip(plan.ports, ("A (Stop)", "B (Approach)", "C (Clear)")):
            pid = f"C{node}-{ou}"
            out.append(f"| Port {port} | plan: {port_index(pid)} ({pid}) | plan: README.md |")
        # a head has only the pins it lights (docs/wiring/README.md): the lamps it does not have get no pin
        for port in ("A (Stop)", "B (Approach)", "C (Clear)")[len(plan.ports) :]:
            out.append(f"| Port {port} | none | plan: README.md, the head does not light this lamp |")
        return out
    other = data.planned_heads(key[0])
    why = "no row for this head in wiring.csv or README.md"
    if key in data.unplaced:
        why = f"not wired; README.md lists it on C{data.unplaced[key]} as not placed (no free pins yet)"
    if other:
        why += f"; README.md plans {key[0]} on C{other[0][1].node} as " + ", ".join(
            "single head" if r == "S" else f"head {r}" for r, _p in other
        )
    out = [f"| LCOS signal | - | {why} |"]
    return out + [f"| Port {port} | - | as LCOS signal |" for port in ("A (Stop)", "B (Approach)", "C (Clear)")]


def check_head(mast: dict[str, str], head: Head, wired: dict | None) -> None:
    """Stops on a mast type APPEARANCE does not hold, a head past the type's head count, or a wiring.csv head
    without its R, Y and G lamps."""
    mtype = mast_type(mast)
    if mtype not in APPEARANCE:
        shown = repr(mtype) if mtype else "(none)"
        raise PageError(
            f"{mast['mast']}: mast type {shown} in {mast['system_name']!r} is not one of "
            f"{', '.join(sorted(APPEARANCE))}"
        )
    count = len(APPEARANCE[mtype]["Stop"])
    if head.lamp >= count:
        raise PageError(f"{mast['mast']}: {head.name} is head {head.lamp + 1}, and a {mtype} mast has {count}")
    lamps = wired["lamps"] if wired else {}
    missing = [c for c in ("R", "Y", "G") if c not in lamps] if wired else []
    if missing:
        raise PageError(
            f"{mast['mast']}, head {head.role}: wiring.csv has no {', '.join(missing)} lamp "
            f"(it has {', '.join(sorted(lamps)) or 'none'})"
        )


def _aligned_rows(
    mast: dict[str, str], logic: dict[str, str] | None, mine: list[Route], all_routes: list[Route]
) -> list[str]:
    if logic:
        return [
            f"| Aligned | {logic['turnout_polarity']} | lcos_signal_logic.csv |",
            f"| OR aspect | {logic['or_aspect']} | lcos_signal_logic.csv |",
        ]
    pol = " or ".join(r.polarity for r in mine) or "-"
    rule = (
        "two-head top Main, bottom Diverged"
        if len(mine) == 1 and len(all_routes) == 2
        else "the leg the head faces from"
        if len(all_routes) == 1
        else "one head, two routes: owner to pick"
        if all_routes
        else "no plant"
    )
    return [
        f"| Aligned | {pol} | rule: {rule} |",
        f"| OR aspect | {or_aspect(mast)} | rule: Stop except the balloon intermediates |",
    ]


def _stop_block_lines(
    data: Data, mast: dict[str, str], notes: dict[str, str] | None, mine: list[Route], node: int
) -> list[str]:
    out = []
    if notes:
        for group in ("blocks_throat", "blocks_main", "blocks_diverge"):
            names = [n.strip() for n in notes[group].split("|") if n.strip()]
            if names:
                out.append(
                    f"- {group.split('_')[1]} (lcos_signal_plan_notes.csv): "
                    + "; ".join(data.detector(data.detector_of_name(n), node) for n in names)
                )
        return out
    seen: list[str] = []
    for block in [mast["protects"]] + [r.exit_block for r in mine]:
        for b in block.split(" / "):
            if b not in seen and b not in ("-", ""):
                seen.append(b)
    return [f"- {data.detector(b, node)} (rule: the OS and the block the route leaves into)" for b in seen]


def _route_condition(data: Data, mast: dict[str, str], aspect: str, all_routes: list[Route]) -> str:
    dests = data.sml.get(mast["mast"], [])
    diverging = aspect.startswith("Diverging")
    want = (
        [r for r in all_routes if (r.polarity == "Diverged") == diverging]
        if mast_type(mast) in TWO_HEAD
        else all_routes
    )
    parts = []
    for r in want:
        ahead = [d for d in dests if facing_of(data, d) == r.exit_block]
        parts.append(
            f"Switch {mast['switch']} {r.polarity}, into {r.exit_block}" + (f", to {', '.join(ahead)}" if ahead else "")
        )
    nxt = "showing Stop" if aspect.endswith("Approach") else "showing a proceed aspect"
    return "; ".join(parts) + f"; destination {nxt}" if parts else "-"


def _aspect_lines(data: Data, mast: dict[str, str], head: Head, all_routes: list[Route]) -> list[str]:
    out = [
        "",
        "**Aspects this head lights, and Stop**",
        "",
        "| Aspect | This head | Port lit | JMRI: route and destination |",
        "|---|---|---|---|",
    ]
    key = (mast["mast"], head.role)
    dests = data.sml.get(mast["mast"], [])
    aspects = APPEARANCE[mast_type(mast)]  # check_head stopped on any other type
    plan = None if data.wired.get(key) else data.plan.get(key)
    pins = len(plan.ports) if plan else 3  # a planned head has only the pins it lights (README)
    for aspect in [a for a in aspects if a != "Stop"] + ["Stop"]:
        lamp = aspects[aspect][head.lamp]
        if lamp == "red" and aspect != "Stop":
            continue  # the other head shows this aspect; this one stays red
        if pins == 1 and aspect != "Stop":
            continue  # pinned red: no other lamp
        if pins == 2 and lamp == "green":
            lamp = "yellow"  # red and yellow only: Clear on the yellow pin
        if aspect == "Stop":
            cond = "any watched block occupied, the route not set, or no destination clear"
        else:
            cond = _route_condition(data, mast, aspect, all_routes)
        out.append(f"| {aspect} | {lamp} | {PORT_OF[lamp]} | {cond} |")
    unmatched = [d for d in dests if not any(facing_of(data, d) == r.exit_block for r in all_routes)]
    out += ["", f"JMRI destinations (discovered_sml.xml, enabled): {', '.join(dests) or 'none'}."]
    if unmatched:
        out.append(f"Beyond the next plant, route not shown here: {', '.join(unmatched)}.")
    return out


def head_section(data: Data, mast: dict[str, str], head: Head, node: int) -> list[str]:
    check_head(mast, head, data.wired.get((mast["mast"], head.role)))
    mtype = mast_type(mast)
    legs = data.legs(mast["protects"])
    all_routes = routes(mast, legs, data.points(mast["protects"], legs)) if legs else []
    mine = head_routes(head, mtype, all_routes)
    turnout = data.turnout_node(mast["switch"]) if mast["switch"] else None
    key = (mast["mast"], head.role)
    logic, notes = data.logic.get(key), data.notes.get(key)
    label = f"{mast['mast']}, head {head.role}" if head.role != "S" else f"{mast['mast']}, single head"
    out = [
        f"### {label}",
        "",
        f"{head.name} (`{head.system_name}`), {mtype}, faces {mast['facing']} into {mast['protects'] or '-'} "
        f"({mast['dir']}bound).",
        "",
    ]
    out += ["**Screen 1: signal and ports**", "", "| Field | Value | From |", "|---|---|---|"]
    out += port_rows(data, key, node)
    out += ["", "**Screen 2: aligned turnout and OR aspect**", "", "| Field | Value | From |", "|---|---|---|"]
    t_text = f"Switch {mast['switch']} (Node: {turnout[0]} Turnout: {turnout[1]})" if turnout else "-"
    out.append(f"| Turnout | {t_text} | device master |")
    out += _aligned_rows(mast, logic, mine, all_routes)
    out += ["", "**Screen 3: blocks that force Stop**", ""]
    out += _stop_block_lines(data, mast, notes, mine, node)
    out += _aspect_lines(data, mast, head, all_routes)
    return out + [""]


HEADER = """# LCOS Signal Manager, Node C{node}

The Signal Manager settings of the signal heads on Node C{node}, written by `docs/wiring/scripts/build_lcos_node_pages.py`
from the live data; edit the sources, not this page. The list of nodes is in [index.md](index.md).

One section per head on this node, in the order the Signal Manager screens ask for them: signal and ports, aligned
turnout and OR aspect, the blocks that force Stop, then the aspects the head lights. A head is on the node that
drives its lamps: the node `wiring.csv` wires it to, else the node `docs/wiring/README.md` plans its mast on, else its
plant's turnout node. Each value names the file it comes from. A head not wired yet shows its planned ports from
`docs/wiring/README.md`, marked "plan"; values the old Legend's rules give are marked "rule"; values no source holds
print as `-`. Ports are the Signal Manager's numbers ((board - 1) x 8 + pin - 1); block checkboxes are local B-1 on
this node and remote 8 + B-1 on another.
"""


def sort_key(mh: tuple[dict[str, str], Head]) -> tuple:
    mast, head = mh
    return (int(mast["switch"]) if mast["switch"] else 10**6, mast["mast"], head.lamp)


def page(data: Data, node: int, heads: list[tuple[dict[str, str], Head]]) -> str:
    masts = {m["mast"] for m, _h in heads}
    wired = sum(1 for m, h in heads if (m["mast"], h.role) in data.wired)
    planned = sum(1 for m, h in heads if (m["mast"], h.role) not in data.wired and (m["mast"], h.role) in data.plan)
    unplaced = len(heads) - wired - planned
    counts = f"{wired} wired, {planned} planned" + (f", {unplaced} not on a board yet" if unplaced else "")
    lines = [
        HEADER.format(node=node).rstrip("\n"),
        "",
        f"## Node C{node}",
        "",
        f"{len(masts)} masts, {len(heads)} heads: {counts}. Order: by plant (switch), then mast, top head first.",
        "",
    ]
    for mast, head in sorted(heads, key=sort_key):
        lines += head_section(data, mast, head, node)
    return "\n".join(lines).rstrip("\n") + "\n"


def index_page(data: Data, by_node: dict[int | None, list[tuple[dict[str, str], Head]]]) -> str:
    lines = [
        "# LCOS Signal Manager reference",
        "",
        "One page per LCOS node that drives a signal head, each head with its ports, aligned turnout, OR aspect, "
        "block checkboxes and the aspects it lights; written by `docs/wiring/scripts/build_lcos_node_pages.py` from the "
        "live data.",
        "",
        "| Node | Heads | Wired | Masts |",
        "|---|---|---|---|",
    ]
    for node in sorted(n for n in by_node if n is not None):
        heads = sorted(by_node[node], key=sort_key)
        masts = list(dict.fromkeys(m["mast"].removeprefix("Mast ") for m, _h in heads))
        wired = sum(1 for m, h in heads if (m["mast"], h.role) in data.wired)
        lines.append(f"| [C{node}](node_C{node}.md) | {len(heads)} | {wired} | {', '.join(masts)} |")
    loose = sorted(by_node.get(None, []), key=sort_key)
    if loose:
        lines += [
            "",
            "Heads with no node yet (not wired, no row in `docs/wiring/README.md`, no plant turnout): "
            + ", ".join(h.name for _m, h in loose)
            + ".",
        ]
    return "\n".join(lines) + "\n"


def pages(data: Data) -> dict[str, str]:
    """{file name: text} of every page the reference holds."""
    by_node = data.heads_by_node()
    out = {f"node_C{n}.md": page(data, n, heads) for n, heads in by_node.items() if n is not None}
    out["index.md"] = index_page(data, by_node)
    return dict(sorted(out.items()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    try:
        want = pages(Data())
    except (PageError, FactsError) as exc:
        print(f"build_lcos_node_pages.py: {exc}", file=sys.stderr)
        return 1
    have = {p.name for p in OUT.glob("*.md")} if OUT.is_dir() else set()
    if args.check:
        bad = sorted(n for n in want if not (OUT / n).is_file() or (OUT / n).read_text(encoding="utf-8") != want[n])
        extra = sorted(have - set(want))
        for n in bad:
            print(f"{paths.rel(OUT / n)}: differs; run python3 docs/wiring/scripts/build_lcos_node_pages.py")
        for n in extra:
            print(f"{paths.rel(OUT / n)}: not a page the builder writes")
        return 1 if bad or extra else 0
    OUT.mkdir(parents=True, exist_ok=True)
    for n in sorted(have - set(want)):
        (OUT / n).unlink()
        print(f"removed {paths.rel(OUT / n)}")
    for n, text in want.items():
        (OUT / n).write_text(text, encoding="utf-8")
    print(f"wrote {len(want)} pages to {paths.rel(OUT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
