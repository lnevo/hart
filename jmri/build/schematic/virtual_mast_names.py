"""The system names of HART's virtual masts (the plan's, schematic.mast_plan): each keeps its ordinal, and a dropped
mast's (retired_virtual_masts.csv) is never given again."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

from hartlib.layout import hand_lists, level_masts
from hartlib.layout.railroad import natural
from map_error import MapError

RETIRED = hand_lists.RETIRED_MASTS


def read_retired(path: Path = RETIRED) -> dict[str, str]:
    """{mast: system name} of the virtual masts dropped from any level (retired_virtual_masts.csv), so their ordinals
    stay taken; checked: the columns, one row per mast, each a VirtualSignalMast system name, no ordinal twice
    (hartlib.layout.hand_lists.read_retired_masts, its HandListError a MapError here)."""
    try:
        return hand_lists.read_retired_masts(path)
    except hand_lists.HandListError as exc:
        raise MapError(str(exc)) from exc


def _ordinal(system: str) -> int:
    """The ordinal of a virtual mast's system name; MapError on any other name."""
    k = level_masts.virtual_ordinal(system)
    if k is None:
        raise MapError(f"{system!r} is not a virtual mast system name")
    return k


def virtual_system_names(
    masts: Sequence[str], level: int, old: Mapping[str, str], retired: Mapping[str, str] | None = None
) -> dict[str, str]:
    """{mast: system name} of a level's virtual masts (their keys: Bumper W-1, level_masts.user_name): each keeps the
    name `old` ({user name: system name}, the device master's by mast ID, device_map_level_masts.virtual_memory) gives
    it, and a new one takes the next ordinal in its level's thousand
    (hartlib.layout.level_masts.VIRTUAL_BASE) after every one `old` and `retired` (read_retired) use there, so no system name
    shifts and a dropped mast's ordinal is never given again. A mast being dropped may still be in `old` (the rebuild
    takes it out), with the system name `retired` gives it. MapError on a mast in `old` the rule no longer places
    and `retired` does not list, on a mast placed again that `retired` lists (take
    its row out, and its old ordinal back, to restore it), a dropped mast whose retired name is not its old one, an
    old name outside the level's thousand, a name that is not a virtual mast's, or a thousand used up."""
    retired = read_retired() if retired is None else retired
    users = {m: level_masts.user_name(m) for m in masts}
    back = sorted(u for u in users.values() if u in retired)
    if back:
        raise MapError(
            f"{RETIRED.name} lists {', '.join(back)}, which the rule places again; take the row out "
            "and give the mast its retired ordinal back"
        )
    moved = sorted(m for m in set(old) & set(retired) if old[m] != retired[m])
    if moved:
        raise MapError(f"{RETIRED.name} gives {', '.join(moved)} another system name than the device master")
    gone = sorted((m for m in old if m not in users.values() and m not in retired), key=natural)
    if gone:
        raise MapError(
            f"the rule no longer places {', '.join(gone)}: add each to {RETIRED.name} with its system "
            "name, so its ordinal is never given to another mast"
        )
    low = level_masts.VIRTUAL_BASE[level]
    wrong = sorted(m for m, x in old.items() if level_masts.virtual_level(x) != level)
    if wrong:
        raise MapError(
            f"virtual mast(s) {', '.join(wrong)} of level {level} have ordinals outside {low + 1} to {low + 999}"
        )
    used = [k for x in [*old.values(), *retired.values()] if low < (k := _ordinal(x)) < low + 1000]
    nxt = max(used, default=low) + 1
    out = {}
    for m in masts:
        system = old.get(users[m])
        if system is None:
            if nxt >= low + 1000:
                raise MapError(f"level {level} has no virtual mast ordinal left after {low + 999}")
            system, nxt = f"IF$vsm:basic:one-low(${nxt})", nxt + 1
        out[m] = system
    return out
