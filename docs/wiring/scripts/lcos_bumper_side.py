"""Route order and the bumper-side switches of a split LCOS head (LCOS mast sheets ruling 14), for
docs/wiring/scripts/lcos_head_rules.py.

On the clear side of a split, a kept route to a bumper (where JMRI holds the next signal at Stop) shows Approach in
JMRI, while a kept route to a mast on the same side shows Clear. leaves() finds, for each such bumper route, the first
switch where it leaves every clear-side route to a mast, in the order the route passes the switches' OS blocks; the
head checks that switch, clear toward the masts and Approach toward the bumper.
"""

from __future__ import annotations

import re
from typing import Literal, NamedTuple, Protocol
from collections.abc import Sequence


class _Turnout(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def need(self) -> Literal["N", "R"]: ...


class _Watch(Protocol):
    @property
    def blocks(self) -> tuple[str, ...]: ...


class _Route(Protocol):
    """What leaves() reads of lcos_head_rules.Route."""

    @property
    def dest(self) -> str: ...
    @property
    def dest_stop(self) -> bool: ...
    @property
    def turnouts(self) -> Sequence[_Turnout]: ...
    @property
    def stop(self) -> Sequence[_Watch]: ...


class BumperSideError(ValueError):
    """Bumper routes of one head leave the masts' routes at one switch on both of its sides."""


class Leave(NamedTuple):
    """A switch where clear-side bumper routes leave every clear-side route to a mast: its position toward the masts
    (`clear`) and the bumpers' destinations, in route order."""

    switch: str
    clear: Literal["N", "R"]
    bumpers: tuple[str, ...]


def os_at(r: _Route, name: str) -> int:
    """Where `name`'s OS block (OS Switch N, or N with a letter) comes on route `r`'s Stop watches; -1 when it has none."""
    os_re = re.compile(rf"^OS {re.escape(name)}[a-z]?$")
    return next((i for i, w in enumerate(r.stop) if any(os_re.match(b) for b in w.blocks)), -1)


def in_path_order(r: _Route) -> list[_Turnout]:
    """Route `r`'s turnouts in the order it passes their OS blocks; one with no OS block on it last."""
    return sorted(r.turnouts, key=lambda t: (os_at(r, t.name) < 0, os_at(r, t.name)))


def _need(r: _Route, name: str) -> str | None:
    return next((t.need for t in r.turnouts if t.name == name), None)


def leaves(kept: Sequence[_Route], switch: str, clear: Literal["N", "R"]) -> list[Leave]:
    """The switches the head checks under ruling 14, for the kept routes on the `clear` side of the split `switch`.
    Walking each clear-side bumper route in path order, a mast route stays followed while it needs each switch the
    same way (or does not name it); the first switch every followed mast route that names it needs the other way is
    where the bumper route leaves them. Empty when no mast route is on the clear side; a bumper route that never leaves
    them adds nothing (the sheet lists it as a bumper difference)."""
    if clear not in ("N", "R"):
        raise BumperSideError(f"split {switch}: clear side {clear!r} is not N or R")
    side = [r for r in kept if _need(r, switch) == clear]
    masts = [r for r in side if not r.dest_stop]
    found: dict[str, Leave] = {}
    for b in (r for r in side if r.dest_stop and masts):
        follow = list(masts)
        for t in in_path_order(b):
            named = [m for m in follow if _need(m, t.name) is not None]
            if named and all(_need(m, t.name) != t.need for m in named):
                toward: Literal["N", "R"] = "R" if t.need == "N" else "N"
                got = found.get(t.name)
                if got and got.clear != toward:
                    raise BumperSideError(
                        f"split {switch}: bumper routes leave the mast routes at {t.name} on both "
                        f"sides ({', '.join(got.bumpers)} and {b.dest})"
                    )
                found[t.name] = Leave(t.name, toward, (got.bumpers if got else ()) + (b.dest,))
                break
            follow = [m for m in follow if _need(m, t.name) in (None, t.need)]
    return list(found.values())
