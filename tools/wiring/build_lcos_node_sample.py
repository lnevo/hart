#!/usr/bin/env python3
"""Write one LCOS node's Signal Manager page in the proposed new format (data review R11, the sample).

  python3 tools/wiring/build_lcos_node_sample.py            node 4, to docs/wiring/lcos/sample/node_C4.md
  python3 tools/wiring/build_lcos_node_sample.py --node 12  another node, to its own page
  python3 tools/wiring/build_lcos_node_sample.py --check    exit 1 when the page differs from what it would write

One section per signal head of the node, in the order the Signal Manager screens ask: the signal and its ports,
the aligned turnout, the OR aspect, the block checkboxes, then each aspect and what drives it in JMRI.
Sources, all read only:
  jmri/layouts/hart/data/schematic/masts.csv           the masts, their heads, plant, facing and protected blocks
  jmri/layouts/hart/data/switches.csv                  each plant's closed and thrown legs
  the device master (hartlib.devices)                  names, nodes and the Node: N Block: B of each detector
  jmri/layouts/hart/data/wiring.csv (hartlib.wiring)    the ports, LCOS signal index and UID of a wired head
  docs/wiring/lcos/lcos_signal_logic.csv, _notes.csv   the owner's logic and watch lists of a wired head
  jmri/layouts/hart/data/schematic/discovered_sml.xml  JMRI's Signal Mast Logic destinations
  jmri/layouts/hart/data/mast_cells.csv                the packed head the CTC board plans for a mast
Values the data does not hold for an unwired head print as a dash; values the old legend's rule gives are marked
"rule". The page has no date, so a rerun on the same data writes the same bytes.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import devices, paths, wiring  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_lcos_signal_manager_plan import port_index  # noqa: E402  C4-OU2-1 -> 8, the Signal Manager's port

ROOT = paths.REPO_ROOT
DATA = paths.LAYOUT_DATA
LCOS = ROOT / "docs/wiring/lcos"
SAMPLE = LCOS / "sample"
MASTS = DATA / "schematic/masts.csv"
SWITCHES = DATA / "switches.csv"
SML = DATA / "schematic/discovered_sml.xml"
CELLS = DATA / "mast_cells.csv"
BLOCK_RE = re.compile(r"Node: (\d+) Block: (\d+)")
TURNOUT_RE = re.compile(r"Node: (\d+) Turnout: (\d+)")
TYPE_RE = re.compile(r"shsm:basic:([a-z-]+)\(")
ROLE = {"Top": "T", "Bottom": "B"}
# The lamps each head shows per mast aspect: JMRI's xml/signals/basic/appearance-<type>.xml, top head first.
APPEARANCE: dict[str, dict[str, tuple[str, ...]]] = {
    "one-searchlight": {"Clear": ("green",), "Approach": ("yellow",), "Stop": ("red",)},
    "one-low": {"Clear": ("green",), "Approach": ("yellow",), "Stop": ("red",)},
    "two-searchlight": {"Clear": ("green", "red"), "Approach": ("yellow", "red"), "Stop": ("red", "red"),
                        "Diverging Clear": ("red", "green"), "Diverging Approach": ("red", "yellow")},
}
PORT_OF = {"red": "A (Stop)", "yellow": "B (Approach)", "green": "C (Clear)"}


@dataclass
class Head:
    mast: str
    role: str                 # T, B or S
    name: str                 # Head 6LB
    system_name: str
    lamp: int                 # 0 top or single, 1 bottom: its place in the appearance tuple
    wired: dict = field(default_factory=dict)


@dataclass
class Route:
    polarity: str             # Main or Diverged
    exit_block: str           # the block the route leaves the plant into


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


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
    if mtype == "two-searchlight" and len(all_routes) == 2:
        return [all_routes[head.lamp]]
    return all_routes


def checkbox(detector_node: int, block: int, node: int) -> str:
    """The Signal Manager checkbox: local B-1 on the head's own node, remote 8 + (B-1) on another (old legend)."""
    return f"Local {block - 1}" if detector_node == node else f"Remote {8 + block - 1} (Node {detector_node})"


class Data:
    def __init__(self) -> None:
        index = devices.load()
        self.by_name = {(r.layer, r.user_name): r for r in index if r.level == 1}
        self.by_id = {(r.layer, r.id): r for r in index if r.level == 1}
        self.detector_of = {r.blocks: r for r in index if r.level == 1 and r.layer == "occupancy" and r.blocks}
        self.masts = [m for m in read_csv(MASTS) if m["level"] == "1"]
        self.switch_rows = [s for s in read_csv(SWITCHES) if s["level"] == "1"]
        self.cells = {c["mast"]: c["uss_head"] for c in read_csv(CELLS)}
        self.logic = {(r["mast"], r["head"]): r for r in read_csv(LCOS / "lcos_signal_logic.csv")}
        self.notes = {(r["mast"], r["head"]): r for r in read_csv(LCOS / "lcos_signal_plan_notes.csv")}
        self.wired: dict[tuple[str, str], dict] = {}
        for row in wiring.digicon_rows():
            entry = self.wired.setdefault((row["mast_user_name"], row["disc_role"]), {**row, "lamps": {}})
            entry["lamps"][row["lamp_color"]] = row["port_id"]
        self.sml: dict[str, list[str]] = {}
        for logic in ET.parse(SML).getroot().iter("signalmastlogic"):
            self.sml[logic.get("source", "")] = [d.get("destination", "") for d in logic.iter("destinationMast")
                                                 if (d.findtext("enabled") or "") == "yes"]

    def block_name(self, ident: str) -> str:
        row = self.by_id.get(("block", ident))
        return row.user_name if row else ident

    def turnout_node(self, switch: str) -> tuple[int, int] | None:
        row = self.by_name.get(("turnout", f"Switch {switch}"))
        m = TURNOUT_RE.search(row.wiring if row else "")
        return (int(m.group(1)), int(m.group(2))) if m else None

    def legs(self, protects: str) -> tuple[str, str] | None:
        for s in self.switch_rows:
            if s["os_id"] and self.block_name(s["os_id"]) == protects:
                return self.block_name(s["closed_id"]), self.block_name(s["thrown_id"])
        return None

    def points(self, protects: str, legs: tuple[str, str]) -> str:
        """The block on the points side: the facing block of a mast at the same OS that is neither leg, else the OS
        of the plant whose leg leads into this one (Switch 3's points face OS Switch 1)."""
        found = {m["facing"] for m in self.masts if m["protects"] == protects and m["facing"] not in legs}
        found |= {self.block_name(s["os_id"]) for s in self.switch_rows if s["os_id"]
                  and protects in (self.block_name(s["closed_id"]), self.block_name(s["thrown_id"]))}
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
        return f"{row.user_name} (Node: {m.group(1)} Block: {m.group(2)}) -> {checkbox(int(m.group(1)), int(m.group(2)), node)}"

    def node_masts(self, node: int) -> list[dict[str, str]]:
        out = []
        for m in self.masts:
            at = self.turnout_node(m["switch"]) if m["switch"] else None
            if at and at[0] == node and m["head_system_names"]:
                out.append(m)
        return out


def facing_of(data: Data, mast: str) -> str:
    return next((m["facing"] for m in data.masts if m["mast"] == mast), "")


def head_section(data: Data, mast: dict[str, str], head: Head, node: int) -> list[str]:
    mtype = mast_type(mast)
    legs = data.legs(mast["protects"])
    all_routes = routes(mast, legs, data.points(mast["protects"], legs)) if legs else []
    mine = head_routes(head, mtype, all_routes)
    turnout = data.turnout_node(mast["switch"])
    key = (mast["mast"], head.role)
    wired = data.wired.get(key)
    logic, notes = data.logic.get(key), data.notes.get(key)
    label = f"{mast['mast']}, head {head.role}" if head.role != "S" else f"{mast['mast']}, single head"
    out = [f"### {label}", "",
           f"{head.name} (`{head.system_name}`), {mtype}, faces {mast['facing']} into {mast['protects']} "
           f"({mast['dir']}bound).", ""]
    out += ["**Screen 1: signal and ports**", "", "| Field | Value | From |", "|---|---|---|"]
    if wired:
        out.append(f"| LCOS signal | {wired['signal_index']} (UID {wired['uid']}, packed IH{wired['packed']}) | wiring.csv |")
        for color, port in (("R", "A (Stop)"), ("Y", "B (Approach)"), ("G", "C (Clear)")):
            pid = wired["lamps"][color]
            out.append(f"| Port {port} | {port_index(pid)} ({pid}) | wiring.csv |")
    else:
        planned = data.cells.get(mast["mast"], "")
        out.append(f"| LCOS signal | - (not wired; CTC board plans {planned or 'no packed head'}) | mast_cells.csv |")
        for port in ("A (Stop)", "B (Approach)", "C (Clear)"):
            out.append(f"| Port {port} | - | no head row in wiring.csv |")
    out += ["", "**Screen 2: aligned turnout and OR aspect**", "", "| Field | Value | From |", "|---|---|---|"]
    t_text = f"Switch {mast['switch']} (Node: {turnout[0]} Turnout: {turnout[1]})" if turnout else "-"
    out.append(f"| Turnout | {t_text} | device master |")
    if logic:
        out.append(f"| Aligned | {logic['turnout_polarity']} | lcos_signal_logic.csv |")
        out.append(f"| OR aspect | {logic['or_aspect']} | lcos_signal_logic.csv |")
    else:
        pol = " or ".join(r.polarity for r in mine) or "-"
        out.append(f"| Aligned | {pol} | rule: {'two-head top Main, bottom Diverged' if len(mine) == 1 and len(all_routes) == 2 else 'the leg the head faces from' if len(all_routes) == 1 else 'one head, two routes: owner to pick'} |")
        out.append("| OR aspect | Stop | rule: Stop except the balloon intermediates |")
    out += ["", "**Screen 3: blocks that force Stop**", ""]
    if notes:
        for group in ("blocks_throat", "blocks_main", "blocks_diverge"):
            names = [n.strip() for n in notes[group].split("|") if n.strip()]
            if names:
                out.append(f"- {group.split('_')[1]} (lcos_signal_plan_notes.csv): " + "; ".join(
                    data.detector(data.detector_of_name(n), node) for n in names))
    else:
        seen: list[str] = []
        for block in [mast["protects"]] + [r.exit_block for r in mine]:
            for b in block.split(" / "):
                if b not in seen and b != "-":
                    seen.append(b)
        out += [f"- {data.detector(b, node)} (rule: the OS and the block the route leaves into)" for b in seen]
    out += ["", "**Aspects and what drives them**", "",
            "| Aspect | This head | Port lit | JMRI: route and destination |", "|---|---|---|---|"]
    dests = data.sml.get(mast["mast"], [])
    aspects: dict[str, tuple[str, ...]] = APPEARANCE.get(mtype, {})
    for aspect in [a for a in aspects if a != "Stop"] + ["Stop"]:
        lamp = aspects[aspect][head.lamp]
        if lamp == "red" and aspect != "Stop":
            continue          # the other head shows this aspect; this one stays red
        if aspect == "Stop":
            cond = "any watched block occupied, the route not set, or no destination clear"
        else:
            diverging = aspect.startswith("Diverging")
            want = [r for r in all_routes if (r.polarity == "Diverged") == diverging] if mtype == "two-searchlight" else all_routes
            parts = []
            for r in want:
                ahead = [d for d in dests if facing_of(data, d) == r.exit_block]
                parts.append(f"Switch {mast['switch']} {r.polarity}, into {r.exit_block}"
                             + (f", to {', '.join(ahead)}" if ahead else ""))
            nxt = "showing Stop" if aspect.endswith("Approach") else "showing a proceed aspect"
            cond = "; ".join(parts) + f"; destination {nxt}" if parts else "-"
        out.append(f"| {aspect} | {lamp} | {PORT_OF[lamp]} | {cond} |")
    unmatched = [d for d in dests if not any(facing_of(data, d) == r.exit_block for r in all_routes)]
    out += ["", f"JMRI destinations (discovered_sml.xml, enabled): {', '.join(dests) or 'none'}."]
    if unmatched:
        out.append(f"Beyond the next plant, route not shown here: {', '.join(unmatched)}.")
    return out + [""]


HEADER = """# LCOS Signal Manager, Node C{node}: sample of the proposed format

Sample for the owner (data review R11, ruling 13), written by `tools/wiring/build_lcos_node_sample.py` from the
live data. It is a proposal; the reference in `docs/wiring/lcos/` is unchanged.

What changes against the current reference (`lcos_signal_manager_config_plan.xlsx`, one 23-column row per head on
the By Signal sheet, the rules on the Legend sheet, block and turnout numbers on two index sheets):

- One page per node, one section per head, so the page can sit beside the node while the screens are set.
- Fields in the order the Signal Manager asks for them (signal and ports, aligned turnout and OR aspect, blocks),
  each with the file it comes from, so a value can be checked at its source.
- Port numbers, Node:id and the checkbox number (local B-1, remote 8+B-1) are worked out on the page, not left to
  the Legend's formulas.
- Each aspect is listed with the lamp, the port it lights and the JMRI route and destination that give it, so the
  LCOS sentence and the JMRI logic can be compared aspect by aspect.
- Every head of the node is listed, wired or not; the xlsx lists only the heads `wiring.csv` has wired. Values the
  data does not hold yet print as `-`; values from the Legend's rules are marked "rule".

"""


def page(data: Data, node: int) -> str:
    masts = data.node_masts(node)
    lines = [HEADER.format(node=node).rstrip("\n"), "", f"## Node C{node}", ""]
    heads = [(m, h) for m in masts for h in heads_of(m)]
    lines.append(f"{len(masts)} masts, {len(heads)} heads, "
                 f"{sum(1 for m, h in heads if (m['mast'], h.role) in data.wired)} wired. Order: by plant (switch), "
                 "then mast, top head first.")
    lines.append("")
    for mast, head in sorted(heads, key=lambda mh: (int(mh[0]["switch"]), mh[0]["mast"], mh[1].lamp)):
        lines += head_section(data, mast, head, node)
    return "\n".join(lines).rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--node", type=int, default=4)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    text = page(Data(), args.node)
    out = SAMPLE / f"node_C{args.node}.md"
    if args.check:
        same = out.is_file() and out.read_text(encoding="utf-8") == text
        print(f"{paths.rel(out)}: {'up to date' if same else 'differs'}")
        return 0 if same else 1
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"wrote {paths.rel(out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
