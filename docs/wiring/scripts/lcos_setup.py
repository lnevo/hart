"""A head's LCOS signal type and pin mapping (ruling 12 of archive/history/wiki/projects/lcos-mast-sheets.md), from the lamps JMRI
can show on it, and the sheets' `signal` block; used by lcos_head_rules.py."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal
from collections.abc import Iterable, Mapping

LCOS_ASPECT = {"green": "Clear", "yellow": "Approach", "red": "Stop"}  # a lamp as the LCOS aspect that lights it
Aspect = Literal["Clear", "Approach", "Stop"]
Lamp = Literal["red", "yellow", "green"]
SignalType = Literal["STOP/APPROACH/CLEAR", "STOP/CLEAR"]
COLOR: dict[str, Lamp] = {"Clear": "green", "Approach": "yellow", "Stop": "red"}  # LCOS_ASPECT reversed
PORT_LAMP: dict[str, Lamp] = {"A": "red", "B": "yellow", "C": "green"}  # each port's planned lamp pin (R, Y, G)
LAMP_PORT = {lamp: port for port, lamp in PORT_LAMP.items()}


@dataclass(frozen=True)
class Setup:
    """A head's LCOS signal type and which lamp each of its aspects lights (ruling 12), from the lamps JMRI can show
    on it: all three, STOP/APPROACH/CLEAR on ports A, B, C; red and yellow only, STOP/APPROACH/CLEAR with Clear on the
    yellow pin (port B), so it still takes JMRI's Approach; red only, STOP/CLEAR with Clear on the red pin (port A),
    pinned red."""

    type: SignalType
    map: Mapping[Aspect, Lamp]

    @property
    def wire(self) -> list[Lamp]:
        """The lamps to wire, red, yellow, green order."""
        used = set(self.map.values())
        return [lamp for lamp in PORT_LAMP.values() if lamp in used]

    @property
    def pinned_red(self) -> bool:
        return self.wire == ["red"]

    def shows(self, aspect: Aspect) -> Aspect:
        """The lamp the head lights at LCOS `aspect`, as the LCOS aspect whose own lamp it is."""
        return LCOS_ASPECT[self.map[aspect]]  # type: ignore[return-value]


def setup_of(lamps: Iterable[Lamp]) -> Setup:
    """The head's Setup from the lamps JMRI can show on it (ruling 12)."""
    got = set(lamps) | {"red"}
    if got == {"red"}:
        return Setup("STOP/CLEAR", {"Stop": "red", "Clear": "red"})
    if "green" not in got:
        return Setup("STOP/APPROACH/CLEAR", {"Stop": "red", "Approach": "yellow", "Clear": "yellow"})
    return Setup("STOP/APPROACH/CLEAR", {"Stop": "red", "Approach": "yellow", "Clear": "green"})


def head_setup(lamps: Iterable[Lamp], ports: Mapping[str, Any] | None) -> Setup:
    """The Setup a head is given: one with pins has red, yellow and green wired, so its Clear is green whatever JMRI
    shows on it (owner, 2026-12-30); one with no pins yet goes by JMRI's lamps."""
    return setup_of({*lamps, "green"} if ports else lamps)


def signal_entry(setup: Setup, lamps: set[Lamp], ports: Mapping[str, Any] | None) -> dict[str, Any]:
    """The head's `signal` block: type, the lamps JMRI shows, per aspect its lamp, port and pin, the lamps to wire,
    and the planned pins left free (none when the head has no pins yet)."""

    def pin(port: str) -> str | None:
        return ports[port]["pin"] if ports and port in ports else None

    return {
        "type": setup.type,
        "jmri_lamps": [x for x in PORT_LAMP.values() if x in lamps],
        "map": {a: {"lamp": c, "port": LAMP_PORT[c], "pin": pin(LAMP_PORT[c])} for a, c in setup.map.items()},
        "wire": setup.wire,
        "free_pins": [p for port, c in PORT_LAMP.items() if c not in setup.wire for p in [pin(port)] if p],
        "pinned_red": setup.pinned_red,
    }
