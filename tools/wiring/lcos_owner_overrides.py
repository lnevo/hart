"""Owner rulings that leave a turnout of one LCOS head unchecked (LCOS mast sheets ruling 15), and the differences
of a head LCOS lights toward a route JMRI keeps it red for, for tools/wiring/lcos_head_rules.py.

UNCHECKED_BY_RULING names, per head, the turnouts its rules would check that the owner ruled unchecked, with the
ruling as the reason the page shows. Every LCOS outcome and comparison is then computed from the head's settings as
for any head. The table is checked up front: a head that is not a signal head of masts.csv, or a turnout the head
does not check, is an error, never skipped.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from build_lcos_node_pages import APPEARANCE
from lcos_setup import COLOR

# head id ("Mast 2L T") -> {turnout: the ruling, as the unchecked reason}
UNCHECKED_BY_RULING: dict[str, dict[str, str]] = {
    # Ruling 15 (owner, 2026-12-02): Head T shows yellow over red toward Bumper W-2 (Approach), which JMRI shows as
    # Diverging Approach that LCOS cannot give; chosen over adding BS W-2 to Head T's Stop blocks.
    "Mast 2L T": {"Switch 3": "ruling 15"},
}
CONDITION = {"next_clear": "the next signal clear", "next_stop": "the next signal at Stop"}


class OverrideError(ValueError):
    """UNCHECKED_BY_RULING names a head or turnout it cannot apply to."""


def check_heads(heads: Iterable[str], table: Mapping[str, Mapping[str, str]] = UNCHECKED_BY_RULING) -> None:
    """Raise when `table` names a head not in `heads` (every signal head of masts.csv) or has an empty entry."""
    known = set(heads)
    unknown = sorted(set(table) - known)
    if unknown:
        raise OverrideError(f"UNCHECKED_BY_RULING names {', '.join(unknown)}, not a signal head of masts.csv")
    for hid, turnouts in table.items():
        if not turnouts or not all(turnouts.values()):
            raise OverrideError(f"UNCHECKED_BY_RULING: {hid} needs at least one turnout, each with its ruling")


def unchecked(head_id: str, checked: Iterable[str],
              table: Mapping[str, Mapping[str, str]] = UNCHECKED_BY_RULING) -> dict[str, str]:
    """{turnout: ruling} the owner ruled `head_id` leaves unchecked; raise when one is not in `checked`, the turnouts
    the head's rules check, since there is then nothing to uncheck."""
    want = dict(table.get(head_id, {}))
    have = set(checked)
    missing = [t for t in want if t not in have]
    if missing:
        raise OverrideError(f"UNCHECKED_BY_RULING: {head_id} does not check {', '.join(missing)}, so "
                            f"{', '.join(want[t] for t in missing)} has nothing to uncheck")
    return want


def off_route_differences(mtype: str, entries: list[dict[str, Any]]) -> None:
    """Add, to each head of one mast (its lcos_head_rules.head_entry dicts, in head order), the differences of a
    route JMRI keeps it red for where LCOS lights it: what the whole mast then shows against JMRI's aspect
    (proceeds_off_route), and the route's own blocks the head does not watch, which leave it lit toward an
    occupied block where JMRI shows Stop (unwatched_block)."""
    for e in entries:
        watched = {b["sensor"] for b in e["lcos"]["blocks"]}
        for i, row in enumerate(e["routes"]):
            if row["lit"]:
                continue
            lit = [c for c in CONDITION if row["jmri"][c] and row["lcos"][c] not in (None, "Stop")]
            for c in lit:
                colors = tuple(COLOR[h["routes"][i]["lcos"][c]] for h in entries)
                shows = next((a for a, lamps in APPEARANCE[mtype].items() if lamps == colors), "no aspect of its type")
                e["differences"].append({
                    "kind": "proceeds_off_route",
                    "text": f"LCOS: toward {row['dest']}, with {CONDITION[c]}, the mast shows {shows} "
                            f"({' over '.join(colors)}) where JMRI shows {row['jmri'][c]['aspect']}."})
            unseen = [w["sensor"] for w in row["stop_blocks"] if w["sensor"] not in watched]
            if lit and unseen:
                names = ", ".join(unseen)
                e["differences"].append({
                    "kind": "unwatched_block",
                    "text": f"LCOS: this head does not watch {names}, so it shows {COLOR[row['lcos'][lit[0]]]} "
                            f"toward {row['dest']} while {names} is occupied; JMRI shows Stop."})
