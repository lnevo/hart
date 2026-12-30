"""The virtual train's routes: the mast chains of routes.csv, each pair's switches and blocks from the Signal Mast Logic
JMRI resolved (hartlib.layout.head_lamps reads the snapshot; tables.xml holds only the pairs)."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/signal_twin")
from hartlib.core.errors import HartlibError  # noqa: E402
from hartlib.layout import devices, head_lamps, permanent_numbers, railroad_facts  # noqa: E402
from hartlib.layout.device_rows import MasterRow  # noqa: E402
from twin_tables import TwinError  # noqa: E402

PATH = Path(__file__).resolve().parent / "routes.csv"
STATES = {"N": "CLOSED", "R": "THROWN"}  # a snapshot turnout's `need`


class Route(NamedTuple):
    key: str
    source: str  # the first mast passed
    dest: str  # the last SML destination; the route ends in its approach block
    turnouts: tuple[tuple[str, str], ...]  # (turnout user name, CLOSED or THROWN)
    blocks: tuple[str, ...]  # running order; blocks[0] is the approach block of the first mast
    masts: tuple[tuple[str, int], ...]  # (mast, index of the block it protects), in running order


def route(chain: list[MasterRow], pairs: Mapping[tuple[str, str], Mapping[str, Any]]) -> Route:
    names = [m.user_name for m in chain]
    if len(names) < 2:
        raise TwinError(f"a route needs two masts, not {', '.join(names) or 'none'}")
    turnouts: list[tuple[str, str]] = []
    blocks = [chain[0].facing]
    masts: list[tuple[str, int]] = []
    for source, dest in zip(names, names[1:]):
        if (source, dest) not in pairs:
            raise TwinError(f"no resolved Signal Mast Logic from {source!r} to {dest!r}")
        pair = pairs[(source, dest)]
        masts.append((source, len(blocks)))
        turnouts += [(t["name"], STATES[t["need"]]) for t in pair["turnouts"]]
        blocks += [b["name"] for b in pair["blocks"]]
    key = "-".join(n.removeprefix("Mast ") for n in names)
    return Route(key, names[0], names[-1], tuple(turnouts), tuple(blocks), tuple(masts))


def protected_block(mast: str) -> str:
    """The first block the device master says ``mast`` (its user or system name) protects."""
    try:
        rows = [r for r in devices.load() if r.layer == "mast" and mast in (r.user_name, r.jmri_name)]
    except HartlibError as exc:
        raise TwinError(f"cannot read the device master: {exc}") from exc
    if not rows:
        raise TwinError(f"{mast!r} is no mast of the device master; give --block")
    if not rows[0].protected:
        raise TwinError(f"the device master gives {mast!r} no protected block; give --block")
    return rows[0].protected[0]


def built_in(path: Path = PATH) -> dict[str, Route]:
    """{key: Route} of the file's rows, in order; TwinError when it, the device master or the snapshot cannot be used."""
    try:
        rows = permanent_numbers.filled_rows(path, railroad_facts.read_rows(path, ("masts",)))
        by_id = {r.id: r for r in devices.load() if r.layer == "mast"}
        pairs = {(p["source"], p["dest"]): p for p in head_lamps.read()["pairs"]}
    except HartlibError as exc:
        raise TwinError(f"cannot read the routes: {exc}") from exc
    out: dict[str, Route] = {}
    for line, row in rows:
        idents = row["masts"].split(";")
        unknown = [i for i in idents if i not in by_id]
        if unknown:
            raise TwinError(f"{path.name} line {line}: {', '.join(unknown)} is no mast of the device master")
        found = route([by_id[i] for i in idents], pairs)
        out[found.key] = found
    if not out:
        raise TwinError(f"{path.name} has no route")
    return out
