"""A device master row's assignment by its JMRI name and its one-sentence description (hartlib.devices holds both)."""

from __future__ import annotations

import re
from collections.abc import Mapping

from . import level_devices, places
from .errors import FactsError

# internal names: a virtual device. level_devices.BLOCK_PREFIX: a main or upper block (hartlib.block_numbering)
SOURCE_PREFIXES = ("IT:HART:", "IS:HART:", "IH:HART:", "IB:HART:", level_devices.BLOCK_PREFIX)
_WIRED_HEAD = re.compile(r"\(IH\d+\)")

_SENTENCES = {
    "fb": "Feedback sensor {user_name}: reports one position of its turnout{on}.",
    "os": "Block {user_name}: the track through the points of its switch.",
    "xover_corner": "Block {user_name}: one corner of a double crossover.",
    "track": "Track block {user_name}.",
    "spur": "Block {user_name}: a spur that ends at a buffer stop.",
    "loop_half": "Block {user_name}: one half of a balloon loop.",
    "helix": "Block {user_name}: a helix track, one block for its whole length.",
    "spare": "Spare detector {user_name}: a field detector with no block assigned.",
    "part": "Piece {user_name} of block {part_of}: a JMRI block of its own on {part_of}'s occupancy sensor.",
}
_MAST_SENTENCES = {
    "home": "Signal mast {user_name} at a switch, facing {facing}.",
    "intermediate": "Intermediate signal mast {user_name} between two blocks, facing {facing}.",
    "hidden": "Hidden routing mast {user_name}, facing {facing}; it shows no signal on the panel.",
}


def assignment_of(jmri_name: str) -> str:
    """How a device-map row is in JMRI: none without a jmri_name, virtual for an internal name (IT/IS/IH/IB:HART:, a
    hidden mast, a mast over internal heads), else field."""
    if not jmri_name:
        return "none"
    if jmri_name.startswith(SOURCE_PREFIXES) or jmri_name.startswith("IF$vsm"):
        return "virtual"
    if jmri_name.startswith("IF$shsm") and not _WIRED_HEAD.search(jmri_name):
        return "virtual"
    return "field"


def _turnout_sentence(r: Mapping[str, str], at: str, wired: str) -> str:
    if level_devices.hand_thrown(r):
        return f"Turnout {r['user_name']}{at}, thrown by hand: a virtual stand-in with no wiring planned."
    return f"Turnout {r['user_name']}{at}, {wired}."


def describe(r: Mapping[str, str]) -> str:
    """One plain sentence for a row from its columns; DevicesError on a role it has no sentence for. Writers call this
    for the rows they write; a hand-kept row's sentence is kept as given."""
    u, role, node = r["user_name"], r["role"], r["node"]
    on = f" on LCOS node {node}" if node else ""
    at = f" at {places.of(r)}" if places.of(r) else ""
    live = "wired in JMRI" if r["assignment"] == "field" else "a virtual stand-in until the plant is wired"
    if role == "turnout":
        return _turnout_sentence(r, at, live + on)
    if role == "lcc_alias":
        return f"LCC alias {u} of the turnout with the same number, DCC address {r['dcc'] or 'not set'}."
    if role in _SENTENCES:
        return _SENTENCES[role].format_map({**r, "on": on})
    if role in _MAST_SENTENCES:
        return _MAST_SENTENCES[role].format(user_name=u, facing=r["facing"] or "its track")
    if role == "head":
        return f"Signal head {u} of {'Mast ' + u.removeprefix('Head ').split(' ')[0]}, {live}."
    raise FactsError(f"no description rule for role {role!r} ({u})")
