"""mast_nodes.csv, each main and upper mast's LCOS node: wiki/projects/lcos-standard-build.md."""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from . import paths
from .errors import HartlibError
from .railroad_facts import read_rows

PATH = paths.LAYOUT_DATA / "schematic" / "mast_nodes.csv"
COLUMNS = ("level", "id", "node", "supply")
LEVELS = ("2", "3")
TWELVE = "12V"


class MastNodeError(HartlibError, ValueError):
    pass


class MastNode(NamedTuple):
    level: int
    node: int
    twelve: bool


def read(path: Path = PATH) -> dict[str, MastNode]:
    out: dict[str, MastNode] = {}
    for line, r in read_rows(Path(path), COLUMNS, optional=("notes",)):
        where = f"{Path(path).name} line {line}"
        if r["level"] not in LEVELS:
            raise MastNodeError(f"{where}: level {r['level']!r} is not main or upper ({', '.join(LEVELS)})")
        if not r["id"].startswith("mast:") or r["id"] in out:
            raise MastNodeError(f"{where}: {r['id']!r} is no mast ID, or is listed twice")
        if not r["node"].isdigit():
            raise MastNodeError(f"{where}: node {r['node']!r} is not a number")
        if r["supply"] not in ("", TWELVE):
            raise MastNodeError(f"{where}: supply {r['supply']!r} is neither empty nor {TWELVE}")
        out[r["id"]] = MastNode(int(r["level"]), int(r["node"]), r["supply"] == TWELVE)
    return out
