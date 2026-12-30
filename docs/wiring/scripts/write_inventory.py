#!/usr/bin/env hart-python
"""Write LCOS_Layout_Inventory_v86.xlsx, the wiring inventory of every level, from the repo's own sources.

    python3 docs/wiring/scripts/write_inventory.py           # write v86
    python3 docs/wiring/scripts/write_inventory.py --check   # exit 1 if v86 differs from what the sources give

Sources: the device master (every level's turnouts, feedback, heads, masts and detectors, ports in their wiring text),
wiring.csv (fascia buttons, relays, calibration relays and the Digicon heads as wired), lcos_nodes.csv (every node),
signal_head_plan.csv (the mast plan) and docs/wiring/README.md (head_plan.py: planned heads not wired yet).
One row per port; main and upper rows are the build_device_map.py rule's draft and are shaded light blue.
build_wiring_json.py and create_wiring_schematic_ppt.py read the same sheets from workbook(), never the file.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import devices, levels, paths, railroad, wiring  # noqa: E402
from hartlib.layout.railroad import FactsError  # noqa: E402

hartlib.root.use("docs/wiring/scripts")
import head_plan  # noqa: E402

ROOT = paths.REPO_ROOT
OUT = ROOT / "docs/wiring/LCOS_Layout_Inventory_v86.xlsx"
SOURCES = railroad.Sources.under()
DEVICE_MAP = devices.MASTER
NODES = SOURCES.lcos_nodes

LEVEL_NAME = {str(n): name for n, name in levels.SHORT_NAMES.items()}
SHADE = PatternFill("solid", fgColor="DDEBF7")
PORT = re.compile(r"(OU|IN): (\d+) Ports: ([\d,]+)$")
GROUPS = re.compile(r"(OU|IN): (\d+) Ports: ([\d,]+)")  # every board's pins of a wiring text (a head may span two)
NODE_K = re.compile(r"^Node: (\d+) (Turnout|Signal|Sensor|Block): (\d+)")
CAL = "Calibration Relay"
CAL_NOTE = "resets the DCC power so the node's block detectors calibrate"
PLANNED = "planned, not connected"

OU_COLUMNS = "Output Port ID|Parent Node ID|Board Location|Output Channel (1-8)|Connected Device|Device Type|"
OU_COLUMNS = (OU_COLUMNS + "Voltage Rail (12V/5V)|Notes").split("|")
IN_COLUMNS = "Input Port ID|Parent Node ID|Board Location|Input Channel (1-8)|Connected Device|"
IN_COLUMNS = (IN_COLUMNS + "Device Type (Sensor/Switch/etc.)|Notes").split("|")
TURNOUT_COLUMNS = ["Turnout", "Parent Node", "Location/Area", "Switch Elements", "Button", "Feedback N", "Feedback R"]
for _role in ("Entry Signal", "Normal Exit", "Reverse Exit"):
    TURNOUT_COLUMNS += [_role.replace(" Exit", " Exit Signal")] + [f"{_role} {c} Port" for c in "RYG"]
TURNOUT_COLUMNS.append("JMRI Turnout")
BLOCK_COLUMNS = "Port ID|Node ID|B Device ID|B Number (1-2)|Block Section Name|Connected Track Segment|"
BLOCK_COLUMNS = (BLOCK_COLUMNS + "Block Location|Power District|Notes").split("|")
DIGICON_COLUMNS = "port_id parent_node_id mqtt_node board_location signal_index packed system_name user_name "
DIGICON_COLUMNS = (DIGICON_COLUMNS + "mast_user_name disc_role head_role lamp_color topic notes").split()


def read_device_rows(path: Path = DEVICE_MAP) -> list[dict]:
    """Every level's rows of the master in the device-map form, values stripped."""
    return [{c: v.strip() for c, v in r.items()} for _line, r in devices.device_map_lines(devices.LEVELS, path)]


def read_node_rows(path: Path = NODES) -> list[dict]:
    return [
        {"level": str(n.level), "area": n.area, "node": str(n.node), "source": n.source}
        for n in railroad.read_lcos_nodes(path)
    ]


def natural(s: str) -> list[int | str]:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", s)]


class Node:
    def __init__(self, r: dict):
        source = r.get("source") or ""
        legacy, ident = re.search(r"\bwas ([CDM]\d+)\b", source), re.match(r"^inventory v86: ([CDM]\d+)\b", source)
        self.num, self.level = int(r["node"]), r["level"]
        self.id = ident.group(1) if ident else f"C{self.num}"
        self.location = f"{r['area']} - {LEVEL_NAME[self.level]}"
        self.type = {"C": "Client", "M": "Main", "D": "DCC"}[self.id[0]]
        self.legacy = legacy.group(1) if legacy else (self.id if self.level == levels.LOWER_TEXT else "")
        self.design = self.level in levels.MAIN_UPPER_TEXTS  # main and upper: the rule's draft, shaded
        self.ou = defaultdict(dict)  # board -> {pin: (device, type, rail, notes)}
        self.inp = defaultdict(dict)  # board -> {pin: (device, type, notes)}
        self.turnouts, self.feedback, self.heads, self.masts, self.blocks, self.buttons = [], [], [], [], [], []

    @property
    def twelve(self) -> set[int]:
        """The OU boards that carry turnouts (12V)."""
        return {int(p.split("-OU")[1].split("-")[0]) for _t, ps, _r in self.turnouts for p in ps}

    def put(self, ports: dict, board: int, pin: int, value: tuple) -> None:
        """A local or planned device on its pin; FactsError when something else has it."""
        if pin in ports[board]:
            raise FactsError(f"{value[0]} is on {self.id} board {board} pin {pin}, which {ports[board][pin][0]} has")
        ports[board][pin] = value


def gather(rows: list[dict], node_rows: list[dict], lamps: dict[str, str]) -> dict[int, Node]:
    """{node number: Node} with every port the master gives."""
    nodes = {int(r["node"]): Node(r) for r in node_rows}
    for r in rows:
        if not r["node"] or r["system_name"].startswith("MTT"):
            continue
        n, m, layer = nodes[int(r["node"])], PORT.search(r["comment"]), r["layer"]
        if layer == "turnout":
            board, pins = int(m.group(2)), [int(p) for p in m.group(3).split(",")]
            for pin, nr in zip(pins, "NR"):
                note = f"{r['system_name']} / DCC{r['dcc']}"
                n.ou[board][pin] = (f"{r['user_name']} {nr}", "Turnout Motor", "12V", note)
            n.turnouts.append((r["user_name"], [f"{n.id}-OU{board}-{p}" for p in pins], r))
        elif layer == "fb":
            board, pin = int(m.group(2)), int(m.group(3))
            n.inp[board][pin] = (r["user_name"].removeprefix("FB ") + " FB", "Turnout Feedback", r["system_name"])
            n.feedback.append((r["user_name"], f"{n.id}-IN{board}-{pin}"))
        elif layer == "head" and m:
            spread = [(int(b), int(p)) for _k, b, ps in GROUPS.findall(r["comment"]) for p in ps.split(",")]
            kind = "Signal LED" if n.design else "Searchlight Signal Head"  # the lower level's are Digicon searchlights
            for (board, pin), lamp in zip(spread, "RYG"):
                name = None if n.design else lamps.get(f"{n.id}-OU{board}-{pin}")
                note = f"{r['system_name']}; STOP/APPROACH/CLEAR; lamp {lamp}"
                n.ou[board][pin] = (name or f"{r['user_name']} {lamp}", kind, "5V", note)
            n.heads.append((r["user_name"], spread))
        elif layer == "mast":
            n.masts.append(r["user_name"].removeprefix("Mast "))
        elif layer == "occupancy":
            n.blocks.append((int(NODE_K.match(r["comment"]).group(3)) - 1, r))  # "Block: 1" is UID 0
    return nodes


def add_local(nodes: dict[int, Node]) -> None:
    """wiring.csv's fascia buttons, relays and calibration relays (no JMRI device) on their nodes' boards."""
    for w in wiring.read():
        if w.kind not in wiring.LOCAL:
            continue
        n, board, pin = nodes[w.node], int(w.board[2:]), w.ports[0]
        planned = PLANNED if w.status == "planned" and w.kind != "calibration" else ""
        note = "; ".join(x for x in (planned, w.notes) if x) or None
        if w.kind == "button":
            n.put(n.inp, board, pin, (w.device, "Button", note))
            mark = " (planned)" if planned else ""
            n.buttons.append((w.device + mark, f"{n.id}-IN{board}-{pin}{mark}"))
        elif w.kind == "calibration":
            note = "; ".join(x for x in (CAL_NOTE, w.notes, "reserved" if w.status == "planned" else "") if x)
            n.put(n.ou, board, pin, (w.device, CAL, "5V", note))
        else:
            n.put(n.ou, board, pin, (w.device, "Relay", "5V", note))


def calibration(nodes: dict[int, Node]) -> None:
    """A main or upper node with detectors and no calibration relay gets the rule's: pin 8 of its first 5V board."""
    for n in nodes.values():
        if n.design and n.blocks and not any(v[1] == CAL for b in n.ou.values() for v in b.values()):
            first5 = next(b for b in range(1, 6) if b not in n.twelve)
            note = f"{CAL_NOTE} (the rule: first 5V OU pin 8)"
            n.put(n.ou, first5, 8, (f"{n.id} calibration relay", CAL, "5V", note))


def digicon_row(head: tuple, location, port_id="", packed=None, notes="") -> dict:
    """One DigiconSignals row; head is (mast, role, node, lamp)."""
    mast, role, node, lamp = head
    key = mast.removeprefix("Mast ")
    name = f"Head {key} {role}" if role != "S" else f"Head {key}"
    return dict(
        port_id=port_id,
        parent_node_id=f"C{node}",
        mqtt_node=str(node),
        board_location=location,
        signal_index="",
        packed=str(packed or ""),
        system_name=f"IH{packed}" if packed else "",
        user_name=f"{name} {lamp}",
        mast_user_name=mast,
        disc_role=role,
        head_role=role,
        lamp_color=lamp,
        topic="",
        notes=notes,
    )


def add_planned(nodes: dict[int, Node], wired: list[dict]) -> list[dict]:
    """The README's planned heads that are not wired, on their nodes' DNOU8 pins and marked planned; returns their
    DigiconSignals rows, then a row with no port for each "not placed" head."""
    planned, unplaced = head_plan.read()
    have = {(r["mast_user_name"], r["disc_role"]) for r in wired}
    rows = []
    for (mast, role), ph in sorted(planned.items(), key=lambda kv: (kv[1].node, natural(kv[0][0]), kv[0][1])):
        if (mast, role) in have:
            continue
        n = nodes[ph.node]
        # a head has only the pins it lights: R pinned red, R and Y with Clear on yellow, or RYG
        kind = {1: "STOP/CLEAR, pinned red", 2: "STOP/APPROACH/CLEAR, Clear on yellow"}.get(len(ph.ports))
        for ou, lamp in zip(ph.ports, "RYG"):
            board, pin = (int(x) for x in ou.removeprefix("OU").split("-"))
            notes = f"{PLANNED}; LCOS Signal {ph.signal_index}; {kind or 'STOP/APPROACH/CLEAR'}; lamp {lamp}"
            r = digicon_row((mast, role, ph.node, lamp), n.location, f"{n.id}-{ou}", ph.packed, notes)
            twelve = board in n.twelve  # a lamp on a turnout board takes 12V through a dropping resistor
            note = f"IH{ph.packed}; {notes}" + ("; 12V board: dropping resistor" if twelve else "")
            n.put(n.ou, board, pin, (r["user_name"], "Searchlight Signal Head", "12V" if twelve else "5V", note))
            rows.append(r)
    for (mast, role), node in sorted(unplaced.items(), key=lambda kv: (kv[1], natural(kv[0][0]), kv[0][1])):
        if (mast, role) not in have:
            location = nodes[node].location if node in nodes else ""
            rows.append(
                digicon_row((mast, role, node, "R"), location, notes="not placed: no free pins on its node yet")
            )
    return rows


def rail(n: Node, board: int) -> str:
    """An empty pin's rail: 12V on a turnout board; else 5V on main and upper, on the lower level what the board
    carries."""
    if board in n.twelve:
        return "12V"
    if n.design:
        return "5V"
    used = {v[2] for v in n.ou[board].values()}
    return used.pop() if len(used) == 1 else ""


def block_name(occ: dict) -> str | None:
    """The JMRI block an occupancy row detects: the first of its blocks column; None for a spare input."""
    return None if occ["role"] == "spare" else occ["blocks"].split(devices.LIST)[0].strip()


def sheet(wb: Workbook, title: str, columns: list[str]):
    ws = wb.create_sheet(title)
    ws.append(columns)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    return ws


def append(ws, values: list, shade: bool) -> None:
    ws.append(values)
    if shade:
        for cell in ws[ws.max_row][: len(values)]:
            cell.fill = SHADE


def by_level(nodes: dict[int, Node]) -> list[Node]:
    return sorted(nodes.values(), key=lambda n: (n.level, n.num))


def nodes_sheet(wb: Workbook, nodes: dict[int, Node]) -> None:
    rows = []
    for n in by_level(nodes):
        boards = sorted(n.ou)
        twelve = [b for b in boards if b in n.twelve]
        five = [b for b in boards if b not in twelve]
        used5 = sum(len(n.ou[b]) for b in five)
        used12 = sum(len(n.ou[b]) for b in twelve)  # motors, and any head lamp on a turnout board
        used_in = len(n.feedback) + len(n.buttons)
        blocks = (block_name(r) for _, r in sorted(n.blocks, key=lambda b: b[0]))
        vals = {
            "Node ID": n.id,
            "Legacy Node ID": n.legacy or None,
            "Address": n.num,
            "Location": n.location,
            "Type": n.type,
            "DNOU8": ", ".join(f"OU{b}" for b in boards) or None,
            "DNIN8": ", ".join(f"IN{b}" for b in sorted(n.inp)) or None,
            "12V Boards": len(twelve),
            "5V Boards": len(five),
            "Num 12V": 8 * len(twelve),
            "12V Used": used12,
            "12V Free": 8 * len(twelve) - used12,
            "Num Turnouts": len(n.turnouts),
            "Turnout Output Ports": ", ".join(p for _, ps, _ in n.turnouts for p in ps) or None,
            "Turnout Names": ", ".join(t for t, _, _ in n.turnouts) or None,
            "Num IN": 8 * len(n.inp),
            "Input Used": used_in,
            "Input Free": 8 * len(n.inp) - used_in,
            "Num Buttons": len(n.buttons),
            "Num Sensors": len(n.feedback),
            "Button Devices": ", ".join(b for b, _ in n.buttons) or None,
            "Turnout Feedback Devices": ", ".join(f.removeprefix("FB ") + " FB" for f, _ in n.feedback) or None,
            "Num 5V": 8 * len(five),
            "5V Used": used5,
            "5V Free": 8 * len(five) - used5,
            "Num Signal LEDs": sum(len(p) for _, p in n.heads),
            "Signal LED Devices": len(n.heads),
            "Signal Names": ", ".join(sorted(n.masts, key=natural)) or None,
            "DNCTA": None,
            "BS Devices": ", ".join(sorted({f"{n.id}-B{k // 2 + 1}" for k, _ in n.blocks}, key=natural)) or None,
            "Num Blocks": len(n.blocks),
            "Block Section Names": ", ".join(b for b in blocks if b) or None,
        }
        rows.append((n, vals))
    ws = sheet(wb, "Nodes", list(rows[0][1]))
    for n, vals in rows:
        append(ws, list(vals.values()), n.design)


def port_sheets(wb: Workbook, nodes: dict[int, Node]) -> None:
    ou, inp = sheet(wb, "DNOU8", OU_COLUMNS), sheet(wb, "DNIN8", IN_COLUMNS)
    for n in by_level(nodes):
        for board in sorted(n.ou):
            for pin in range(1, 9):
                dev, kind, volts, notes = n.ou[board].get(pin, (None, None, rail(n, board) or None, None))
                append(ou, [f"{n.id}-OU{board}-{pin}", n.id, n.location, pin, dev, kind, volts, notes], n.design)
        for board in sorted(n.inp):
            for pin in range(1, 9):
                dev, kind, notes = n.inp[board].get(pin, (None, None, None))
                append(inp, [f"{n.id}-IN{board}-{pin}", n.id, n.location, pin, dev, kind, notes], n.design)


def turnout_sheet(wb: Workbook, nodes: dict[int, Node], by_name: dict) -> None:
    """One row per turnout, but a lower level crossover (one turnout, two OS blocks) has one row per half, each with
    its own entry and exit slots; the turnout, DCC and button facts repeat."""
    ws = sheet(wb, "TurnoutSummary", TURNOUT_COLUMNS)
    fb = {name: port for n in nodes.values() for name, port in n.feedback}
    button = {name.removesuffix(" (planned)").removesuffix(" BTN"): p for n in nodes.values() for name, p in n.buttons}
    legs: dict[str, list] = {}  # the lower level's switches.csv rows by switch: a crossover has one per OS block
    for r in railroad.read_switch_rows(SOURCES.switches):
        if r.level == levels.LOWER:
            legs.setdefault(str(r.switch), []).append(r)
    place = mast_places(nodes, by_name, legs)
    for n in by_level(nodes):
        for name, _, r in n.turnouts:
            sw = name.removeprefix("Switch ")
            halves = [x.os_block for x in legs[sw]] if not n.design and len(legs.get(sw, ())) > 1 else [None]
            for half in halves:
                vals = {
                    "Turnout": f"{name} ({half})" if half else name,
                    "Parent Node": n.id,
                    "Location/Area": f"{r['cp']} ({n.location})" if r["cp"] else n.location,
                    "JMRI Turnout": name,
                    "Switch Elements": r["trial_name"] or name,
                    "Button": button.get(name),
                    "Feedback N": fb.get(f"FB {name} N"),
                    "Feedback R": fb.get(f"FB {name} R"),
                }
                for role, (mast, pins) in place.get((n.design, sw, half), {}).items():
                    cols = "Entry Signal" if role == "Entry" else role
                    lit = dict(zip("RYG", pins))  # a head has only the pins it lights: R, then Y, then G
                    vals.update({f"{role} Signal": mast, **{f"{cols} {c} Port": lit.get(c) for c in "RYG"}})
                append(ws, [vals.get(c) for c in TURNOUT_COLUMNS], n.design)


def mast_places(nodes: dict[int, Node], by_name: dict, legs: dict[str, list]) -> dict[tuple, dict]:
    """(design, switch, crossover half) -> {role: (mast, ports)} for every wired head."""
    place: dict[tuple, dict] = {}
    for n in nodes.values():
        for head, spread in n.heads:
            ports = [f"{n.id}-OU{board}-{p}" for board, p in spread]
            key = re.sub(r" (Top|Bottom)$", "", head.removeprefix("Head "))
            mast = by_name.get(f"Mast {key}", {})
            sw = mast.get("switch", "")
            if not n.design and sw in legs:  # the lower level: the leg it stands on (switches.csv)
                half = mast["protects"] if len(legs[sw]) > 1 else None  # a crossover mast's half: the one it faces
                mine = [r for r in legs[sw] if half in (None, r.os_block)]
                role = "Normal Exit" if any(mast["facing"] == r.closed_leg for r in mine) else "Entry"
                if role == "Entry" and any(mast["facing"] == r.thrown_leg for r in mine):
                    role = "Reverse Exit"
                if not head.endswith(" Bottom"):
                    place.setdefault((False, sw, half), {})[role] = (key, ports)
            elif head.endswith(" Top"):  # main and upper: a two-head mast's top head is the entry
                place.setdefault((n.design, sw, None), {}).setdefault("Entry", (key, ports))
    return place


def block_sheet(wb: Workbook, nodes: dict[int, Node], by_name: dict) -> None:
    ws = sheet(wb, "BlockSensors", BLOCK_COLUMNS)
    for n in by_level(nodes):
        for k, r in sorted(n.blocks, key=lambda b: b[0]):
            dev, blk = f"{n.id}-B{k // 2 + 1}", block_name(r)
            track = (by_name[blk]["trial_name"] or None) if blk else None
            note = f"Block {n.num}-{k + 1} / {r['system_name']}"
            append(
                ws,
                [f"{dev}-{k % 2 + 1}", n.id, dev, k % 2 + 1, blk or "Unused", track, n.location, None, note],
                n.design,
            )


def digicon_sheet(wb: Workbook, wired: list[dict], heads: list[dict]) -> None:
    """The Digicon heads (wired, then planned and not placed), then the mast plan; first in the workbook."""
    ws = wb.create_sheet("DigiconSignals", 0)
    ws["A1"] = "HART Digicon searchlight heads (from jmri/layouts/hart/data/wiring.csv)"
    ws["A1"].font = Font(bold=True, size=14)
    ws.merge_cells("A1:L1")
    start = 3 + len(wired) + 2
    ws.cell(start, 1, "Masts (jmri/layouts/hart/output/signal_head_plan.csv)").font = Font(bold=True, size=12)
    for top, columns, rows in ((2, DIGICON_COLUMNS, wired), (start + 1, list(heads[0]) if heads else [], heads)):
        for i, h in enumerate(columns, start=1):
            ws.cell(top, i, h).font = Font(bold=True)
        for r_i, row in enumerate(rows, start=top + 1):
            for c_i, key in enumerate(columns, start=1):
                ws.cell(r_i, c_i, row.get(key))
    for col in range(1, 13):
        ws.column_dimensions[get_column_letter(col)].width = 22


def workbook() -> Workbook:
    """The inventory workbook in memory; v86 is this saved."""
    rows = read_device_rows()
    by_name = {r["user_name"]: r for r in rows}
    wired = wiring.digicon_rows()
    spares = [  # the lower level's spare detector inputs: a sensor in JMRI but no block, so not in the device-map form
        dict(
            layer="occupancy",
            role="spare",
            user_name=f"unused {w.input}",
            node=str(w.node),
            system_name=w.address,
            comment=w.wiring_text,
        )
        for w in wiring.read()
        if w.kind == "detector" and w.level == levels.LOWER and not w.device
    ]
    lamps = {r["port_id"]: r["user_name"] for r in wired if r.get("port_id") and r.get("user_name")}
    nodes = gather(rows + spares, read_node_rows(), lamps)
    add_local(nodes)
    calibration(nodes)
    wired = wired + add_planned(nodes, wired)
    wb = Workbook()
    wb.remove(wb.active)
    nodes_sheet(wb, nodes)
    port_sheets(wb, nodes)
    turnout_sheet(wb, nodes, by_name)
    block_sheet(wb, nodes, by_name)
    with paths.SIGNAL_HEAD_PLAN.open(newline="", encoding="utf-8") as fh:
        digicon_sheet(wb, wired, list(csv.DictReader(fh)))
    return wb


def values(path: Path) -> dict:
    """Every cell's value and fill, per sheet: the shading is part of what --check compares."""
    wb = load_workbook(path, data_only=True)
    return {
        ws.title: [
            [(c.value, (c.fill.fill_type, c.fill.fgColor.rgb) if c.fill.fill_type else None) for c in row]
            for row in ws.iter_rows()
        ]
        for ws in wb.worksheets
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 if v86 differs from what the sources give")
    args = ap.parse_args(argv)
    try:
        if not args.check:
            workbook().save(OUT)
            print(f"wrote {OUT.relative_to(ROOT)}")
            return 0
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / OUT.name
            workbook().save(fresh)
            same = OUT.exists() and values(OUT) == values(fresh)
    except FactsError as exc:
        print(f"{Path(__file__).name}: {exc}", file=sys.stderr)
        return 2
    print(f"{OUT.name} is current" if same else f"{OUT.name} is stale: run {Path(__file__).name}")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
