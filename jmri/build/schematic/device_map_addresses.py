"""The DCC address of every main and upper switch, from the addresses the device master has."""

from __future__ import annotations

import sys
from collections.abc import Iterable, Mapping
from itertools import count
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from hartlib.layout import devices, level_devices, railroad  # noqa: E402
from map_error import MapError  # noqa: E402


def addresses(rows: Iterable[Mapping[str, str]]) -> dict[str, int]:
    """{switch: its address} of the turnout rows `rows` that give one: the switch's own row's, else its LCC alias's.
    A row with no level (a Store's device) goes by its user name. MapError on an address that is not a number."""
    own: dict[str, int] = {}
    alias: dict[str, int] = {}
    for r in rows:
        if r["layer"] != "turnout" or not r["dcc"]:
            continue
        if not r["dcc"].isdecimal():
            raise MapError(f"{r['user_name'] or r['id']}: DCC address {r['dcc']!r} is not a number")
        kind, _, switch = r["id"].partition(":")
        (alias if kind == "dcc" else own)[switch or r["user_name"]] = int(r["dcc"])
    return alias | own


def recorded(files: devices.Files) -> dict[str, int]:
    """The addresses the owner's file gives, on every level. MapError when two switches have one address."""
    out = addresses(devices.field_rows(files))
    at: dict[int, list[str]] = {}
    for switch, address in out.items():
        at.setdefault(address, []).append(switch)
    twice = [
        f"DCC address {a} is recorded for {' and '.join(sorted(s, key=railroad.natural))}"
        for a, s in sorted(at.items())
        if len(s) > 1
    ]
    if twice:
        raise MapError(f"{devices.FIELD_FILE}: {'; '.join(twice)}; a switch has an address of its own")
    return out


def held(files: devices.Files) -> dict[str, int]:
    """The addresses the last build gave the main and upper switches."""
    return addresses(devices.allocated_names(level_devices.LEVELS, "turnout", files=files).values())


def assign(switches: Iterable[str], on_record: Mapping[str, int], last: Mapping[str, int]) -> dict[str, int]:
    """{switch: address} of `switches`: its recorded one (`on_record`: every level's), else the one it had (`last`)
    unless that is recorded for another, else the next free one from the lowest on record up."""
    switches = sorted(switches, key=railroad.natural)
    out = {s: on_record[s] for s in switches if s in on_record}
    taken = set(on_record.values())
    for s in switches:
        if s not in out and s in last and last[s] not in taken:
            out[s] = last[s]
            taken.add(last[s])
    new = [s for s in switches if s not in out]
    if new and not taken:
        raise MapError(f"{devices.FIELD_FILE} records no DCC address, so switch {new[0]} has none to follow")
    free = (a for a in count(min(taken, default=0)) if a not in taken)
    return out | dict(zip(new, free))


def switch_addresses(switches: Iterable[str], files: devices.Files) -> dict[str, int]:
    return assign(switches, recorded(files), held(files))
