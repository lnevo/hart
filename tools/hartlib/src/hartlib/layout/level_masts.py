"""Every level's signal masts: schematic/masts.csv, one row per mast with its `level` (the level is
a column, never a file per level), written by jmri/build/schematic/build_masts.py from the mast and head rows (every
level's build_device_map.py writes) of
The device master: its reader (read) and the naming rules the file keeps.

Columns (FIELDS):
- level: the mast's level (levels.csv).
- mast, cp, switch, facing, protects, dir, leg: the mast, the control point of its switch (its place id in the file,
  st:barn or cp:107, which read gives as the name: hartlib.layout.places), the switch it stands at (a
  turnout mast; none for an anchor mast, an intermediate or a virtual mast), the block it faces and the block it
  protects (the OS block of its switch unless the row names one), east or west, and the leg (LEGS) that tells apart
  two masts on one facing and protected block pair (none needs one today).
- system_name, head_system_names: its JMRI name and its heads' (system=user pairs, ";" between), and
  device_system_name the device map's system_name: the same on the lower level, the planned physical mast on the others.
- the plan facts (PLAN_FIELDS): where the drawing puts the mast, for the masts the mast rule places from a block layer
  of its own (the lower level today: device_map_as_built_masts.py, read by build_masts.py): toward (the switch its run
  is toward), run (that switch and the far end, ";" between), names (the track names of its plan edge), edge_cm and
  cm_from_toward (the run's length and the mast's distance from its toward end), schematic_edge and
  schematic_toward_node (the plan graph's edge and node).
  A row has all of them or none: main and upper's are empty, since build_signals.py places those masts from the plan
  graph and the device map's tracks. The signal's name, kind (field, planned, virtual) and head count follow from the
  other columns (signal_name, signal_kind, head_count).

Heads: a head's system name comes from its user name and level (head_name: "Head 2L Top" on level 1 is
IH:HART:C1:2L_Top, "Head 108R Top" on level 2 IH:HART:C3:108R_Top, hartlib.layout.level_devices.head_name), so it stays the
same when a draft plant changes; only a wired head (an LCOS head, IH and digits: wiring.csv) has another.
signal_coordinator.py enrols and publishes a head only when its name is IH and digits (_is_lcos_ih_sys), so no
internal head reaches MQTT or the field.

A virtual mast (a hidden VirtualSignalMast, IF$vsm:basic:one-low($<n>)) stands where a visible
mast's route reaches a buffer stop, as the destination of that route; it has no heads. It is named Bumper and the
track it ends (Bumper W-1: bumper_name; user_name and mast_key turn the mast rules' keys into user names and back). Its ordinal is fixed once given
and comes from its level's own thousand: lower $1001 up, main $2001 up and upper $3001 up, so no level's new mast
can take another's number and a main or upper one is known by its name alone (is_level_virtual).
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from . import paths
from . import places
from ..core.errors import HartlibError
from ..core.files import open_text
from .level_devices import HEAD, HEAD_PREFIX
from .level_devices import BUMPER_PREFIX, BUMPER_TRACK, BUMPER_USER
from .levels import ALL_LEVELS, LOWER, MAIN_UPPER

PATH = paths.LAYOUT_DATA / "schematic" / "masts.csv"
# the signal twin's resolved SML pairs between these masts, stored by docs/wiring/scripts/sml_snapshot.py (its one reader
# and writer) for the LCOS mast sheets
SML_SNAPSHOT = PATH.parent / "sml_resolved.json"
LEVELS = ALL_LEVELS  # lower, main, upper
MAST_FIELDS = [
    "mast",
    "cp",
    "switch",
    "facing",
    "protects",
    "dir",
    "leg",
    "system_name",
    "head_system_names",
    "device_system_name",
]
PLAN_FIELDS = ["toward", "run", "names", "edge_cm", "cm_from_toward", "schematic_edge", "schematic_toward_node"]
FIELDS = ["level", *MAST_FIELDS, *PLAN_FIELDS]
LIST = ";"  # between the items of a run, names or head_system_names cell
# `leg` of two masts sharing one facing and protected block pair, by their names' last letter
LEGS = {"A": "normal", "B": "diverging"}
# a level's internal head prefix, data by level: the lower level's C1, main and upper's C3
# (hartlib.layout.level_devices); every level's builder names its heads by head_name
HEAD_PREFIXES = {LOWER: "IH:HART:C1:"} | dict.fromkeys(MAIN_UPPER, HEAD_PREFIX)
# a mast's user name on any level: a home signal's (Mast 2L), a lower level intermediate's by milepost
# (Mast 82), a main or upper one's with its line code (Mast A83), or a hidden bumper mast's by the track it ends
# (Bumper W-1, level_devices.BUMPER_USER); a head's is its mast's key (group 1; a bumper mast has no heads)
MAST_USER = re.compile(r"Mast (\d+[LR]?[A-Z]?|[AB]\d+)|" + BUMPER_PREFIX + BUMPER_TRACK)
HEAD_USER = re.compile(r"Head (\d+[LR]?[A-Z]?|[AB]\d+)(?: (Top|Bottom))?")
WIRED_HEAD = re.compile(r"IH\d+")  # an LCOS head: signal_coordinator.py publishes IH and digits to MQTT
# A masts.csv row may name a wired (LCOS) head only where it is the row's planned physical head at its place (its
# device_system_name's): a head swapped in by its device row, its assignment field (build_masts.file_rows checks the
# row). The lower level's rows are bound to their physical masts (device_system_name the same), and main and upper's
# heads stay internal until such a swap, so nothing else of theirs reaches MQTT: any other wired head stops the
# read.
SHSM = re.compile(r"IF\$shsm:(\w+):([\w-]+)((?:\(IH[^()]+\))+)")  # a SignalHeadSignalMast over its heads

VIRTUAL = re.compile(r"IF\$vsm:basic:one-low\(\$(\d+)\)")
VIRTUAL_BASE = {n: n * 1000 for n in ALL_LEVELS}  # a level's virtual mast ordinals run from base + 1 to base + 999


def virtual_ordinal(system_name: str) -> int | None:
    """The ordinal of a virtual mast's system name, None for any other name."""
    m = VIRTUAL.fullmatch(system_name or "")
    return int(m.group(1)) if m else None


def virtual_level(system_name: str) -> int | None:
    """The level whose thousand a virtual mast's ordinal is in (VIRTUAL_BASE), None for another name or an ordinal in
    no level's thousand."""
    n = virtual_ordinal(system_name)
    return next((lv for lv, b in VIRTUAL_BASE.items() if n is not None and b < n < b + 1000), None)


def is_level_virtual(system_name: str) -> bool:
    """A main or upper virtual mast (its ordinal in the main or upper thousand)."""
    return virtual_level(system_name) in MAIN_UPPER


def mast_heads(system_name: str) -> list[str]:
    """The head names in a SignalHeadSignalMast's system name, in order."""
    return re.findall(r"\((IH[^()]+)\)", system_name or "")


def is_level_head(system_name: str) -> bool:
    """A main or upper internal head (IH:HART:C3:...)."""
    return bool(HEAD.fullmatch(system_name or ""))


def is_level_mast(system_name: str) -> bool:
    """A mast whose heads are all main and upper internal heads."""
    heads = mast_heads(system_name)
    return bool(heads) and all(is_level_head(h) for h in heads)


def head_name(user: str, level: int) -> str:
    """The internal system name of a head from its user name and level: "Head 24RA Top" on level 1 ->
    IH:HART:C1:24RA_Top, "Head 108LA" on level 2 -> IH:HART:C3:108LA. ValueError on a user name that is not
    Head <key>[ Top| Bottom] or a level that is not one of LEVELS."""
    m = HEAD_USER.fullmatch(user or "")
    if not m or level not in HEAD_PREFIXES:
        raise ValueError(
            f"head {user!r} on level {level!r} is not named Head <mast key>[ Top| Bottom] on one of "
            f"levels {', '.join(map(str, LEVELS))}"
        )
    return HEAD_PREFIXES[level] + m.group(1) + (f"_{m.group(2)}" if m.group(2) else "")


def head_problem(system: str, user: str, level: int, wired_ok: bool) -> str | None:
    """What is wrong with a head of a level's mast (`system` its JMRI name, `user` its user name), None when it is its
    internal name, or a wired LCOS head (IH and digits) where `wired_ok` (a field head: a device row's assignment
    field, or in masts.csv the row's planned physical head at its place, row_problems)."""
    try:
        internal = head_name(user, level)
    except ValueError as exc:
        return str(exc)
    if system == internal:
        return None
    if WIRED_HEAD.fullmatch(system or ""):
        return (
            None
            if wired_ok
            else (
                f"head {user} is the wired LCOS head {system!r}, but a level {level} head is "
                f"internal ({internal}) until it is a field head, so nothing reaches MQTT"
            )
        )
    return f"head {user} is {system!r}, neither its internal name {internal} nor a wired IH<digits>"


def with_prefix(key: str, prefix: str) -> str:
    """A mast's user name from its key and a signals file's mast prefix (mast_prefix, "Mast "): `prefix` + key, except
    a bumper mast's key, which is its user name already (Bumper W-1). ValueError on an empty key."""
    if not key:
        raise ValueError("a mast key is empty")
    return key if key.startswith(BUMPER_PREFIX) else prefix + key


def user_name(key: str) -> str:
    """A mast's user name from its key as the mast rules name masts (no "Mast "): "2L" -> Mast 2L, Bumper W-1 stays
    (with_prefix). ValueError on an empty key."""
    return with_prefix(key, "Mast ")


def mast_key(user: str) -> str:
    """A mast's key from its user name, the inverse of user_name: Mast 2L -> 2L, Bumper W-1 -> Bumper W-1."""
    return user.removeprefix("Mast ")


def bumper_name(track: str) -> str:
    """A hidden bumper mast's user name from the track it faces at its buffer stop: Track W-1 -> Bumper W-1 (owner
    ruling 47, 2026-11-29; ADR-024). ValueError on a name that is not Track <name> or a name out of BUMPER_USER."""
    rest = (track or "").removeprefix("Track ")
    name = BUMPER_PREFIX + rest
    if rest == track or not BUMPER_USER.fullmatch(name):
        raise ValueError(f"a bumper mast is named from the track it ends, Track <name>; {track!r} is not one")
    return name


def signal_name(mast: str) -> str:
    """The signal a mast shows on the drawings: its name less "Mast "."""
    return mast.removeprefix("Mast ")


def signal_kind(row: dict) -> str:
    """virtual for a hidden mast, field when a head is wired (an LCOS head), planned otherwise."""
    if row["system_name"].startswith("IF$vsm:"):
        return "virtual"
    return "field" if any(WIRED_HEAD.fullmatch(h) for h in mast_heads(row["system_name"])) else "planned"


def head_count(row: dict) -> int:
    """The heads the drawings show: one for a hidden mast, else its heads."""
    return 1 if row["system_name"].startswith("IF$vsm:") else len(mast_heads(row["system_name"]))


def placed(row: dict) -> bool:
    """A row with plan facts (PLAN_FIELDS): the drawing places it from them."""
    return bool(row["toward"] or row["run"])


def read(path: Path = PATH, *, levels: tuple[int, ...] | None = None) -> list[dict[str, Any]]:
    """The rows of `levels` (every level when None), in file order, each with `level` an int, its `line` and `heads`:
    [(system name, user name)] from head_system_names. The whole file is checked whatever `levels` is. Stops with
    railroad.FactsError (a ValueError), naming the file and the line, on a header that is not FIELDS, a short or long
    row, a level not in LEVELS, no mast name or one out of MAST_USER, a mast name a second time (on any level), a dir
    that is not east or west, a leg not in LEGS, a row with some plan facts and not all (or a run that is not two
    ends, or lengths that are not numbers), and on heads that are not system=user pairs of its system name's heads,
    each its level's internal name or a wired LCOS head that is the row's planned physical head at its place (its
    device_system_name's: a field head). A virtual mast (IF$vsm) is in its level's thousand, has no
    heads, the same device_system_name, no switch and no protected block."""
    from . import railroad  # railroad imports this module, so not at the top

    if not isinstance(path, (str, Path)):  # read(levels) by position: say so, never guess
        raise TypeError(f"level_masts.read takes the path, then levels= by keyword, not {path!r}")
    path = Path(path)
    if levels is not None and set(levels) - set(LEVELS):
        raise railroad.FactsError(
            f"{path.name}: levels {sorted(set(levels) - set(LEVELS))} are not {', '.join(map(str, LEVELS))}"
        )
    try:
        with open_text(path) as fh:
            header = fh.readline().rstrip("\r\n").split(",")
    except OSError as exc:
        raise railroad.FactsError(f"{path}: cannot read it ({exc.strerror})") from exc
    if header != FIELDS:
        raise railroad.FactsError(f"{path.name} line 1: columns {','.join(header)}, not {','.join(FIELDS)}")
    rows: list[dict[str, Any]] = []
    first: dict[str, int] = {}  # mast -> its line
    table = places.table(places.lists_beside(path))  # a copy's cp cells by the lists beside it
    for line, r in railroad.read_rows(path, FIELDS):
        where = f"{path.name} line {line}"
        bad = row_problems(r)
        if bad:
            raise railroad.FactsError(f"{where}: mast {r['mast'] or '(none)'}: {bad}")
        if r["mast"] in first:
            raise railroad.FactsError(f"{where}: mast {r['mast']} is on line {first[r['mast']]} already")
        first[r["mast"]] = line
        table.with_names(r, where)  # the cp cell holds place ids (hartlib.layout.places)
        row: dict[str, Any] = {
            **r,
            "level": int(r["level"]),
            "line": line,
            "heads": [tuple(h.split("=", 1)) for h in r["head_system_names"].split(LIST) if h],
        }
        if levels is None or row["level"] in levels:
            rows.append(row)
    return rows


def _plan_facts_problem(r: dict) -> str:
    facts = [r[c] for c in PLAN_FIELDS]
    if any(facts) and not all(facts[:2] + facts[3:]):  # names may be empty (a plan edge with no names)
        return f"plan facts {dict(zip(PLAN_FIELDS, facts))}: a row has all of them (names may be empty) or none"
    if any(facts):
        ends = r["run"].split(LIST)
        try:
            float(r["edge_cm"]), float(r["cm_from_toward"])
        except ValueError:
            return f"edge_cm {r['edge_cm']!r} and cm_from_toward {r['cm_from_toward']!r} are not numbers"
        if len(ends) != 2 or not ends[0]:
            return f"run {r['run']!r} is not <toward>;<far end>"
    return ""


def _virtual_problem(r: dict, level: int, heads: list[tuple[str, ...]]) -> str:
    if (
        virtual_level(r["system_name"]) != level
        or heads
        or r["device_system_name"] != r["system_name"]
        or r["switch"]
        or r["protects"]
    ):
        return (
            f"virtual mast {r['system_name']!r} is a VirtualSignalMast of its level's thousand with no heads, "
            "its device_system_name the same, standing at a buffer stop (no switch, nothing protected)"
        )
    return ""


def _visible_problem(r: dict, level: int, heads: list[tuple[str, ...]]) -> str:
    if not SHSM.fullmatch(r["system_name"]):
        return f"system name {r['system_name']!r} is neither IF$shsm:<aspects>:<type>(<heads>) nor IF$vsm"
    if not r["facing"] or not r["protects"]:
        return "a visible mast faces a block and protects one"
    if not heads or any(len(h) != 2 for h in heads) or [h for h, _u in heads] != mast_heads(r["system_name"]):
        return f"heads {r['head_system_names']!r} are not system=user pairs of its system name's heads"
    planned = mast_heads(r["device_system_name"])  # the planned physical mast's heads, in order
    bad = [
        p
        for p in (head_problem(h, u, level, i < len(planned) and planned[i] == h) for i, (h, u) in enumerate(heads))
        if p
    ]
    return "; ".join(bad)


def row_problems(r: dict) -> str:
    """What breaks the file's rules in one row (its cells as strings), "" when nothing does (read)."""
    if r["level"] not in {str(lv) for lv in LEVELS}:
        return f"level {r['level']!r} is not one of {', '.join(map(str, LEVELS))}"
    level = int(r["level"])
    if not MAST_USER.fullmatch(r["mast"]):
        return (
            f"the name {r['mast']!r} is not Mast <number>[L|R][letter], Mast <A|B><milepost number> or Bumper <track>"
        )
    if r["dir"] not in ("east", "west"):
        return f"dir {r['dir']!r} is not east or west"
    if r["leg"] not in ("", *LEGS.values()):
        return f"leg {r['leg']!r} is not one of {', '.join(LEGS.values())} or empty"
    plan = _plan_facts_problem(r)
    if plan:
        return plan
    heads = [tuple(h.split("=", 1)) for h in r["head_system_names"].split(LIST) if h]
    if r["system_name"].startswith("IF$vsm:"):
        return _virtual_problem(r, level, heads)
    return _visible_problem(r, level, heads)


def names(path: Path = PATH, *, levels: tuple[int, ...] | None = None) -> set[str]:
    return {r["mast"] for r in read(path, levels=levels)}


def visible_names(path: Path = PATH, *, levels: tuple[int, ...] | None = None) -> set[str]:
    """The masts a panel or desk draws: every row of `levels` but the hidden virtual ones."""
    return {r["mast"] for r in read(path, levels=levels) if not r["system_name"].startswith("IF$vsm:")}


# ---------------------------------------------------------------- mast names and the lever plan
# Mast names against the US&S lever plan (ADR-005, ADR-024; data review ruling 11). Read-only: masts keep their names.
#
# A home mast is `Mast <n><L|R>[A|B|...]`:
# - even: signal levers are even (switches are odd);
# - switch: a mast at Switch s is on lever s + 1 (the switch column, or the leading number of a mast:block: ID);
# - direction: L faces west, R faces east;
# - route letter: a lever that lists one mast has no letter; a lever with two or more letters them A, B, ... in turn.
# An intermediate mast is outside the lever plan and is named by milepost (`Mast 82`, `Mast A83`, ADR-024).
# A hidden mast (a virtual bumper mast) is outside the lever plan and is named Bumper and the track it faces, less
# "Track " (`Bumper W-1`, owner ruling 47, ADR-024).
# A retired mast (retired_virtual_masts.csv) has no direction, switch or lever siblings left, so only the name shape
# and the even number apply to it, and no live mast may use its name.
#
#     python3 -m hartlib.layout.level_masts            # writes docs/jmri/MAST_NAMES.md
#     python3 -m hartlib.layout.level_masts --check    # exit 1 when that report is stale
#
# hartlib.layout.devices check fails on a break (every mast passed when the check came in). It does not read the report, and
# no check runs --check: a stale report is caught only by running --check by hand.

REPORT = paths.REPO_ROOT / "docs" / "jmri" / "MAST_NAMES.md"
LEVER = re.compile(r"Mast (\d+)([LR])([A-Z]?)")
MILEPOST = re.compile(r"Mast [A-Z]?\d+")
BLOCK_SWITCH = re.compile(r"mast:block:(\d+)")
SIDE = {"west": "L", "east": "R"}


class NameBreak(NamedTuple):
    mast: str
    rule: str
    expects: str


def _switch(row: Mapping[str, str]) -> int | None:
    s = (row.get("switch") or "").strip()
    if s.isdigit():
        return int(s)
    m = BLOCK_SWITCH.match(row.get("id") or "")
    return int(m.group(1)) if m else None


def _hidden_break(r: Mapping[str, str]) -> NameBreak | None:
    name = r["user_name"]
    if not BUMPER_USER.fullmatch(name):
        return NameBreak(name, "name", "a hidden bumper mast is named Bumper <the track it ends>")
    try:
        bumper = bumper_name(r.get("facing", ""))
    except ValueError:
        return NameBreak(name, "track", "a facing of Track <name>, the track it ends")
    if name != bumper:
        return NameBreak(name, "track", f"{bumper}, from the track it faces")
    return None


def _lever_breaks(r: Mapping[str, str], n: int, side: str) -> list[NameBreak]:
    name = r["user_name"]
    out = []
    if n % 2:
        out.append(NameBreak(name, "even", "an even signal lever number"))
    s = _switch(r)
    if s is None:
        out.append(NameBreak(name, "switch", "a switch column or a mast:block:<switch> ID to hold the lever to"))
    elif n != s + 1:
        out.append(NameBreak(name, "switch", f"lever {s + 1} (Switch {s} + 1)"))
    want = SIDE.get(r.get("dir", ""))
    if want is None:
        out.append(NameBreak(name, "direction", "a dir of east or west"))
    elif side != want:
        out.append(NameBreak(name, "direction", f"{want} for a mast facing {r['dir']}"))
    return out


def _letter_breaks(levers: Mapping[tuple[str, str], list[tuple[str, str]]]) -> list[NameBreak]:
    out = []
    for (lever, side), group in levers.items():
        letters = sorted(x for x, _ in group)
        expect = [""] if len(group) == 1 else [chr(ord("A") + i) for i in range(len(group))]
        if letters != expect:
            want = "no route letter" if len(group) == 1 else "letters " + ", ".join(expect)
            for _, name in sorted(group, key=lambda g: g[1]):
                out.append(NameBreak(name, "route letter", f"lever {lever}{side} lists {len(group)} masts: {want}"))
    return out


def _retired_breaks(retired: Iterable[str], live: Collection[str]) -> list[NameBreak]:
    out = []
    for name in retired:
        m = LEVER.fullmatch(name)
        if not m:
            out.append(NameBreak(name, "name", "Mast <even n><L|R>[A|B] (retired)"))
        elif int(m.group(1)) % 2:
            out.append(NameBreak(name, "even", "an even signal lever number (retired)"))
        if name in live:
            out.append(NameBreak(name, "retired", "a retired name that no live mast still uses"))
    return out


def name_breaks(masts: Iterable[Mapping[str, str]], retired: Iterable[str] = ()) -> list[NameBreak]:
    """Every rule each mast row (user_name, role, id, switch, dir, facing) and each retired mast name breaks, in order.
    A hidden mast (a bumper mast) is held to its track, outside the lever plan; a retired name keeps the lever form."""
    out: list[NameBreak] = []
    levers: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    live: set[str] = set()
    for r in masts:
        name, role = r["user_name"], r.get("role", "")
        live.add(name)
        if role == "hidden":
            hidden = _hidden_break(r)
            out += [hidden] if hidden else []
            continue
        if role == "intermediate":
            if not MILEPOST.fullmatch(name):
                out.append(NameBreak(name, "name", "an intermediate is named by milepost: Mast <letter><digits>"))
            continue
        m = LEVER.fullmatch(name)
        if not m:
            out.append(NameBreak(name, "name", "Mast <even n><L|R>[A|B]"))
            continue
        out += _lever_breaks(r, int(m.group(1)), m.group(2))
        levers[(m.group(1), m.group(2))].append((m.group(3), name))
    return out + _letter_breaks(levers) + _retired_breaks(retired, live)


def crowded_levers(masts: Iterable[Mapping[str, str]]) -> list[str]:
    """Each lever that lists three or more masts, from the rows: `<lever> (<mast>, <mast>, ...)`. Intermediates
    and hidden bumper masts (named `Bumper <track>`, ruling 47) stand outside the lever plan."""
    levers: dict[tuple[int, str], list[str]] = defaultdict(list)
    for r in masts:
        m = LEVER.fullmatch(r["user_name"]) if r.get("role", "") not in ("intermediate", "hidden") else None
        if m:
            levers[(int(m.group(1)), m.group(2))].append(r["user_name"])
    return [f"{n}{side} ({', '.join(sorted(group))})" for (n, side), group in sorted(levers.items()) if len(group) >= 3]


def report_text(live: int, retired: int, found: list[NameBreak], crowded: Sequence[str] = ()) -> str:
    crowd = (
        ("Levers that list three or more masts: " + "; ".join(crowded) + ".")
        if crowded
        else "No lever lists more than two masts."
    )
    head = (
        "# Mast names and the lever plan\n\n"
        "Every signal mast name held to the US&S lever plan: even levers, the switch number plus one, L west and "
        "R east, route letters A, B, ... only when a lever lists two or more masts. Intermediates are named by "
        "milepost and stand outside the lever plan. A hidden mast is a virtual bumper mast at a buffer stop, "
        "with no real signal or lever, named Bumper and the track it ends (Bumper W-1), outside the lever plan "
        "(owner ruling 47, 2026-11-29; ADR-024). A retired "
        "mast has no direction, switch or lever left, so only its name shape and even number are checked, and that "
        "no live mast uses its name.\n\n"
        f"{crowd}\n\n"
        "Written by `python3 -m hartlib.layout.level_masts` from the device master and `retired_virtual_masts.csv`; "
        "`python3 -m hartlib.layout.devices check` fails on a break. The rules are in `hartlib/layout/level_masts.py` "
        "(ADR-005, ADR-024). Masts keep their names: a rename is the owner's call.\n\n"
    )
    if not found:
        return head + (
            f"No mast breaks a rule: {live} masts and {retired} retired masts checked. "
            "`python3 -m hartlib.layout.devices check` fails on a break, so this holds while that check passes.\n"
        )
    counts: dict[str, int] = defaultdict(int)
    for b in found:
        counts[b.rule] += 1
    summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
    lines = [
        f"{live} masts and {retired} retired masts checked: {len(found)} breaks ({summary}).",
        "",
        "| Mast | Rule broken | The rule expects |",
        "|---|---|---|",
    ]
    lines += [f"| {b.mast} | {b.rule} | {b.expects} |" for b in found]
    return head + "\n".join(lines) + "\n"


def name_report() -> tuple[str, list[NameBreak], tuple[int, int]]:
    """The report as the data stands, its breaks, and how many masts and retired masts it checked."""
    from . import devices  # devices and hand_lists both import this module
    from . import hand_lists

    masts = [r for r in devices.load() if r.layer == "mast"]
    rows = [
        {"user_name": r.user_name, "role": r.role, "id": r.id, "switch": r.switch, "dir": r.dir, "facing": r.facing}
        for r in masts
    ]
    retired = sorted(hand_lists.read_retired_masts())
    found = name_breaks(rows, retired)
    return report_text(len(rows), len(retired), found, crowded_levers(rows)), found, (len(rows), len(retired))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m hartlib.layout.level_masts", description="Writes or checks docs/jmri/MAST_NAMES.md"
    )
    ap.add_argument("--check", action="store_true", help="exit 1 when the report is stale")
    args = ap.parse_args(argv)
    try:
        text, found, _ = name_report()
    except HartlibError as exc:
        print(f"level_masts: {exc}", file=sys.stderr)
        return 2
    old = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
    if args.check:
        if old != text:
            print(
                f"{REPORT.relative_to(paths.REPO_ROOT)} is stale: run python3 -m hartlib.layout.level_masts",
                file=sys.stderr,
            )
            return 1
        print(f"mast names: {len(found)} breaks; report current")
        return 0
    if old != text:
        REPORT.write_text(text, encoding="utf-8")
    print(f"wrote {REPORT.relative_to(paths.REPO_ROOT)}: {len(found)} breaks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
