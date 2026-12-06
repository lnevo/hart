"""The mast sheets' data from the LCOS standard and remote slots: wiki/projects/lcos-standard-build.md."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from collections.abc import Mapping

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/wiring")
import lcos_head_rules as rules  # noqa: E402
import lcos_remote_slots as slots  # noqa: E402
import lcos_standard as standard  # noqa: E402
from lcos_setup import LCOS_ASPECT, Setup, signal_entry  # noqa: E402

RULE_SOURCE = "the LCOS standard (ruling 15), remote slots by node (ruling 16)"
CONDITIONS = ("next_clear", "next_stop")


@dataclass(frozen=True)
class RouteView:
    next_turnouts: tuple[Any, ...]
    turnouts: tuple[Any, ...]


@dataclass(frozen=True)
class Need:
    name: str
    need: str


def _route(row: Mapping[str, Any]) -> RouteView:
    return RouteView(
        tuple(Need(t["name"], t["need"]) for t in row["next_turnouts"]),
        tuple(Need(t["name"], t["need"]) for t in row["turnouts"]),
    )


def _block_names(doc: Mapping[str, Any]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for h in doc["heads"]:
        for b in h["lcos"]["blocks"]:
            out.setdefault(b["sensor"], b["blocks"])
        for r in h["routes"]:
            for w in r["stop_blocks"] + r["approach_blocks"]:
                out.setdefault(w["sensor"], w["blocks"])
    return out


def _slot_numbers(nodes: Mapping[str, slots.NodeSlots]) -> dict[tuple[str, str, str], int]:
    out: dict[tuple[str, str, str], int] = {}
    for n, ns in nodes.items():
        for kind, fill in (("block", ns.blocks), ("turnout", ns.turnouts)):
            out.update({(n, kind, s.want.name): s.slot for s in fill.slots})
    return out


def _place(
    at: tuple[int, int] | None,
    node: str | None,
    kind: str,
    name: str,
    offset: int,
    numbers: Mapping[tuple[str, str, str], int],
) -> dict[str, Any]:
    if at is None or node is None:
        return {}
    if f"C{at[0]}" == node:
        return {"checkbox": f"Local {at[1] + offset}"}
    slot = numbers.get((node, kind, name))
    return {"checkbox": f"Remote {slot} (Node {at[0]})"} if slot is not None else {"not_entered": True}


def _lamp(setup: Setup, aspect: str | None) -> str | None:
    return LCOS_ASPECT[setup.map.get(aspect, "red")] if aspect else None


def _outcome(row: Mapping[str, Any], occupied: list[str], checks: list[rules.Check], sets: Mapping[str, str]) -> str:
    return rules.lcos_outcome(_route(row), occupied, checks, sets)


def _head(
    entry: dict[str, Any],
    h: standard.HeadStandard,
    inp: rules.Inputs,
    names: Mapping[str, list[str]],
    numbers: Mapping[tuple[str, str, str], int],
    ns: slots.NodeSlots | None,
) -> None:
    caps = [c for c in (ns.caps if ns else []) if c.head == h.id]
    setup = caps[0].setup if caps else rules.setup_of(entry["signal"]["jmri_lamps"])
    if caps:
        entry["signal"] = signal_entry(setup, set(entry["signal"]["jmri_lamps"]), entry["ports"])
    turnouts = [
        {
            "name": c.name,
            "clear": c.clear,
            "otherwise": c.otherwise,
            "motion_only": False,
            "reason": c.reason,
            "status": c.status,
            "rule_source": RULE_SOURCE,
            **_place(inp.turnout_wiring.get(c.name), h.node, "turnout", c.name, 0, numbers),
            **(
                {"wiring": f"Node: {inp.turnout_wiring[c.name][0]} Turnout: {inp.turnout_wiring[c.name][1]}"}
                if c.name in inp.turnout_wiring
                else {}
            ),
        }
        for c in h.checked
    ]
    unchecked = [
        {
            "name": u.name,
            "reason": u.reason,
            "status": u.status,
            **(
                {"wiring": f"Node: {inp.turnout_wiring[u.name][0]} Turnout: {inp.turnout_wiring[u.name][1]}"}
                if u.name in inp.turnout_wiring
                else {}
            ),
        }
        for u in h.unchecked
    ]
    blocks = []
    for b in h.blocks:
        det = inp.detectors.get(b.sensor)
        row = {
            "sensor": b.sensor,
            "set": b.set,
            "optional": b.optional,
            "class": b.cls,
            "blocks": names.get(b.sensor, []),
            "rule_source": RULE_SOURCE,
            **_place(det, h.node, "block", b.sensor, -1, numbers),
        }
        if det:
            row["detector"] = f"Node: {det[0]} Block: {det[1]}"
        else:
            row["not_entered"] = True
        blocks.append(row)
    entered = {b["sensor"]: b["set"] for b in blocks if not b.get("not_entered")}
    checks = [rules.Check(t["name"], t["clear"], t["otherwise"]) for t in turnouts]
    cases = []
    diffs = [d for d in entry["differences"] if d["kind"] == "twin_aspect"]
    for row in entry["routes"]:
        kept = row["dest"] in h.dests
        row["kept"] = kept
        row["dropped"] = row["lit"] and not kept
        jm = {c: (row["jmri"][c] or {}).get("head") for c in CONDITIONS}
        occupied = [w["sensor"] for w in row["approach_blocks"]]
        aspect = {
            "next_clear": _outcome(row, [], checks, entered) if row["jmri"]["next_clear"] else None,
            "next_stop": _outcome(row, occupied, checks, entered) if row["jmri"]["next_stop"] else None,
        }
        lamps = {c: _lamp(setup, a) for c, a in aspect.items()}
        row["lcos_aspect"], row["lcos"] = aspect, lamps
        row["lcos_blocks"] = {
            "stop": [s for s, a in entered.items() if a == "Stop"] if kept else [],
            "approach": [s for s in occupied if entered.get(s) == "Approach"] if kept else [],
        }
        cases += [(jm[c], lamps[c]) for c in CONDITIONS if jm[c] and lamps[c]]
        wrong = [c for c in CONDITIONS if jm[c] and lamps[c] != jm[c]]
        if wrong:
            said = "; ".join(f"with {rules.CONDITION[c]} it shows {lamps[c]}, JMRI {jm[c]}" for c in wrong)
            if row["dropped"]:
                kind = "dropped_route"
            elif row["jmri"]["next_clear"] is None and kept:
                kind = "bumper" if row["dest"].startswith("Bumper") else "dest_no_logic"
            elif not row["lit"]:
                kind = "proceeds_off_route"
            else:
                kind = "aspect"
            diffs.append({"kind": kind, "text": f"LCOS: this head toward {row['dest']}: {said}."})
    for c in caps:
        diffs.append({"kind": "cap", "text": f"LCOS: yellow at most, {c.line}; the head keeps its three pins."})
    entry["differences"] = diffs
    entry["compare"] = rules.compare(cases).json()
    entry["lcos"] = {
        "start": "Clear" if entry["lcos"]["start"] else None,
        "no_route": entry["lcos"]["no_route"],
        "turnouts": turnouts,
        "unchecked": unchecked,
        "blocks": blocks,
    }
    entry["status"] = h.status
    entry["cap"] = (
        {
            "max": "Approach",
            "status": caps[0].status,
            "blocks": [c.block for c in caps],
            "reason": "; ".join(c.line for c in caps),
        }
        if caps
        else None
    )
    entry["moves"] = [m.text for m in (ns.moves if ns else ()) if h.mast in m.masts]
    entry["slot_errors"] = [e for e in (ns.errors if ns else []) if h.id in e]
    entry["notes"] = list(h.notes)


def wont_fit(ns: slots.NodeSlots) -> str | None:
    f = ns.blocks
    if not f.dropped:
        return None
    wants = [s.want.name for s in f.slots] + [w.name for w in f.overflow + f.dropped]
    left = "; ".join(f"{w.name}, the Approach block of {', '.join(w.heads)} (yellow at most)" for w in f.dropped)
    return (
        f"The blocks won't fit: the signals on {ns.node} need {len(wants)} remote blocks ({', '.join(wants)}), "
        f"and a node has {slots.SLOTS} slots. Left out: {left}."
    )


def apply(doc: dict[str, Any], inp: rules.Inputs) -> dict[str, Any]:
    std = standard.build(inp)
    nodes = slots.build(std)
    numbers = _slot_numbers(nodes)
    names = _block_names(doc)
    by_id = {h.id: h for h in std.heads}
    for entry in doc["heads"]:
        h = by_id.get(entry["id"])
        if h is not None:
            _head(entry, h, inp, names, numbers, nodes.get(h.node or ""))
    by_head = {e["id"]: e for e in doc["heads"]}
    for m in doc["masts"]:
        for i, row in enumerate(m["all"]):
            row["lcos"] = {by_head[hid]["role"]: by_head[hid]["routes"][i]["lcos"] for hid in m["heads"]}
        note = wont_fit(nodes[m["node"]]) if m["node"] in nodes else None
        if note:
            m["notes"].append(note)
    for n in doc["nodes"]:
        total = rules.Compare()
        for h in doc["heads"]:
            if h["mast"] in n["masts"]:
                total += rules.Compare(**h["compare"])
        n["compare"] = total.json()
    doc["notes"] = std.notes
    doc["slots"] = {n: {"errors": ns.errors, "moves": [m.text for m in ns.moves]} for n, ns in nodes.items()}
    return doc
