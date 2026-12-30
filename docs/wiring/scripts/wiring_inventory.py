"""The wiring viewer's data read from the LCOS inventory sheets (build_wiring_json.py writes it): nodes with their
boards and detectors, signal heads, masts, turnouts and block sensors."""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from wiring_sheet import HEAD_RE, NOT_WIRED, board_sort, in_kind, node_sort, out_kind, pick_location, split_list
from wiring_sheet import strip_history, table


def pin_record(r: dict, port_col: str, output: bool, b: dict) -> dict:
    """One pin of a board sheet as a record; its rail and location counts go onto the board b."""
    pid, device, place, notes = r[port_col], r["Connected Device"], r["Board Location"], r["Notes"]
    pin = pid.split("-")[2]
    if output:
        kind, color, head = out_kind(device, r["Device Type"])
        rec = {"pin": int(pin), "port": pid, "device": device, "kind": kind}
        if color:
            rec.update(color=color, head=head)
        if r["Voltage Rail (12V/5V)"]:
            b["rail"][r["Voltage Rail (12V/5V)"]] += 1
        if place and kind not in NOT_WIRED:
            b["locs"].append(place)
    else:
        kind = in_kind(device, r["Device Type (Sensor/Switch/etc.)"])
        rec = {"pin": int(pin), "port": pid, "device": device, "kind": kind}
        if device:
            b["locs"].append(place)
    if place:
        rec["place"] = place
    if kind == "lamp" and notes:
        rec["_note"] = notes  # route info is lifted onto the head; not published per pin
    elif strip_history(notes):
        rec["note"] = strip_history(notes)
    return rec


def read_boards(nodes: dict, rows: list[dict], port_col: str, output: bool) -> dict[str, dict]:
    """Each node's boards of one board sheet, onto its node; returns {port id: pin record}."""
    boards: dict[tuple[str, str], dict] = {}
    pins: dict[str, dict] = {}
    for r in rows:
        pid = r[port_col]
        nid, board, _ = pid.split("-")
        b = boards.setdefault((nid, board), {"board": board, "rail": Counter(), "pins": [], "locs": []})
        rec = pin_record(r, port_col, output, b)
        b["pins"].append(rec)
        pins[pid] = rec
    for (nid, board), b in sorted(boards.items(), key=lambda kv: (node_sort(kv[0][0]), board_sort(kv[0][1]))):
        rec = {"board": board, "rail": b["rail"].most_common(1)[0][0] if b["rail"] else "", "place": "", "pins": []}
        rec.update(place=pick_location(b["locs"]), pins=sorted(b["pins"], key=lambda x: x["pin"]))
        if not output:
            del rec["rail"]
        nodes[nid]["outputs" if output else "inputs"].append(rec)
    return pins


def node_records(sheets: dict) -> dict[str, dict]:
    """The nodes of the Nodes sheet, with empty boards and detectors."""
    nodes = {}
    for r in table(sheets["Nodes"]):
        nodes[r["Node ID"]] = {
            "id": r["Node ID"],
            "address": r["Address"],
            "location": r["Location"],
            "type": r["Type"],
            "turnouts": split_list(r["Turnout Names"]),
            "signals": split_list(r["Signal Names"]),
            "blockNames": split_list(r["Block Section Names"]),
            "summary": {
                "outputs12v": {"used": r["12V Used"], "free": r["12V Free"]},
                "outputs5v": {"used": r["5V Used"], "free": r["5V Free"]},
                "inputs": {"used": r["Input Used"], "free": r["Input Free"]},
            },
            "outputs": [],
            "inputs": [],
            "detectors": [],
        }
    return nodes


def block_records(sheets: dict, nodes: dict) -> list[dict]:
    """The BlockSensors rows; each detector's channels go onto its node."""
    blocks, det = [], defaultdict(list)
    for r in table(sheets["BlockSensors"]):
        rec = {"port": r["Port ID"], "node": r["Node ID"], "detector": r["B Device ID"], "channel": r["B Number (1-2)"]}
        rec.update(block=r["Block Section Name"], track=r["Connected Track Segment"], area=r["Block Location"])
        rec.update(district=r["Power District"], note=strip_history(r["Notes"]))
        blocks.append(rec)
        det[(rec["node"], rec["detector"])].append(rec)
    for (nid, d), chans in sorted(det.items(), key=lambda kv: (node_sort(kv[0][0]), kv[0][1])):
        channels = [{"channel": c["channel"], "port": c["port"], "block": c["block"]} for c in chans]
        nodes[nid]["detectors"].append({"detector": d, "channels": sorted(channels, key=lambda c: c["channel"])})
    return blocks


def digicon_heads(rows: list, mast_hdr: int, out_pins: dict) -> dict[str, dict]:
    """The Digicon searchlight heads of DigiconSignals' port rows; a planned head's pins are marked planned."""
    hdr = next(i for i, r in enumerate(rows) if r[0] == "port_id")
    mast_hdr = next(i for i, r in enumerate(rows) if r[0] == "mast_user_name")
    heads: dict[str, dict] = {}
    for r in table(rows[: mast_hdr - 1], hdr):
        m = HEAD_RE.match(r["user_name"])
        if not m:
            continue
        notes = r["notes"]
        status = (
            "not placed" if notes.startswith("not placed") else "planned" if notes.startswith("planned") else "wired"
        )
        head = m.group("head")
        if head not in heads:  # the head's first row gives its facts
            mast = r["mast_user_name"].replace("Mast ", "")
            heads[head] = dict(
                head=head,
                mast=mast,
                disc=r["disc_role"],
                node=r["parent_node_id"],
                place=r["board_location"],
                packed=r["system_name"],
                type="Digicon searchlight",
                lamps={},
                status=status,
            )
        h = heads[head]
        if status != "not placed":  # a not placed head has no pins yet
            h["lamps"][r["lamp_color"] or m.group("color")] = r["port_id"]
            if status == "planned":
                out_pins[r["port_id"]]["planned"] = True
    return heads


def rgb_heads(out_pins: dict, heads: dict) -> None:
    """Add the RGB LED heads of the DNOU8 lamps that no Digicon head covers."""
    for pid, rec in sorted(out_pins.items(), key=lambda kv: (node_sort(kv[0].split("-")[0]), kv[0])):
        if rec["kind"] != "lamp" or heads.get(rec["head"], {}).get("type") == "Digicon searchlight":
            continue
        note = rec.get("_note", "")
        parts = [p.strip() for p in note.split("|")]
        mm = re.search(r"mast (Switch \d+[^|]*)", note)
        if rec["head"] not in heads:  # the head's first pin gives its facts
            cp = parts[0] if re.match(r"CP\d", parts[0]) else ""
            route = parts[1] if len(parts) > 1 and "→" in parts[1] else ""
            heads[rec["head"]] = dict(
                head=rec["head"],
                mast=mm.group(1).strip() if mm else "",
                disc="",
                node=pid.split("-")[0],
                place=rec.get("place", ""),
                packed="",
                type="RGB LED",
                lamps={},
                cp=cp,
                route=route,
            )
        h = heads[rec["head"]]
        h["lamps"][rec["color"]] = pid


def mast_records(rows: list, mast_hdr: int, heads: dict) -> list[dict]:
    """The mast plan rows; each head takes its mast's appearance."""
    masts = [
        {
            "mast": r["mast_user_name"].replace("Mast ", ""),
            "node": r["parent_node_id"],
            "heads": r["heads"],
            "appearance": r["appearance"],
            "ports": r["port_ids"].split(),
        }
        for r in table(rows, mast_hdr)
    ]
    mast_by = {m["mast"]: m for m in masts}
    for h in heads.values():
        if h["mast"] in mast_by:
            h["appearance"] = mast_by[h["mast"]]["appearance"]
    return masts


def turnout_records(sheets: dict, device_ports: dict) -> list[dict]:
    """The TurnoutSummary rows with their motor ports and signals."""
    turnouts = []
    for r in table(sheets["TurnoutSummary"]):
        name, jmri = r["Turnout"], r["JMRI Turnout"]
        motor = {pos: ", ".join(device_ports.get(f"{jmri} {pos}", [])) for pos in "NR"}
        signals = {
            k: r[c]
            for k, c in (
                ("entry", "Entry Signal"),
                ("normal", "Normal Exit Signal"),
                ("reverse", "Reverse Exit Signal"),
            )
            if r[c]
        }
        turnouts.append(
            {
                "turnout": name,
                "name": jmri,
                "half": "" if name == jmri else name[len(jmri) + 2 : -1],
                "node": r["Parent Node"],
                "area": r["Location/Area"],
                "elements": r["Switch Elements"],
                "motorN": motor["N"],
                "motorR": motor["R"],
                "button": r["Button"],
                "fbN": r["Feedback N"],
                "fbR": r["Feedback R"],
                "signals": signals,
            }
        )
    return turnouts


def build_inventory(sheets: dict[str, list[list[str]]], source: str) -> dict:
    """The viewer's data from the cleaned inventory sheets."""
    nodes = node_records(sheets)
    out_pins = read_boards(nodes, table(sheets["DNOU8"]), "Output Port ID", True)
    read_boards(nodes, table(sheets["DNIN8"]), "Input Port ID", False)
    device_ports = defaultdict(list)  # DNOU8 device -> its port ids
    for pid, rec in out_pins.items():
        if rec["device"] and rec["kind"] not in NOT_WIRED:
            device_ports[rec["device"]].append(pid)
    blocks = block_records(sheets, nodes)
    # signal heads: the Digicon searchlights of DigiconSignals' port rows, then the RGB LED heads of the DNOU8 lamps
    rows = sheets["DigiconSignals"]
    mast_hdr = next(i for i, r in enumerate(rows) if r[0] == "mast_user_name")
    heads = digicon_heads(rows, mast_hdr, out_pins)
    rgb_heads(out_pins, heads)
    masts = mast_records(rows, mast_hdr, heads)
    turnouts = turnout_records(sheets, device_ports)
    for rec in out_pins.values():
        rec.pop("_note", None)
    return {
        # a label: the workbook these sheets are saved as, which this build never reads
        "source": {"file": source, "version": re.search(r"_(v\d+)", source).group(1)},
        "nodes": sorted(nodes.values(), key=lambda n: node_sort(n["id"])),
        "signals": sorted(heads.values(), key=lambda h: (node_sort(h["node"]), h["head"])),
        "masts": masts,
        "turnouts": turnouts,
        "blocks": blocks,
    }
