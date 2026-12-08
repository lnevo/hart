from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from . import paths
from .errors import FactsError
from .levels import Level, parse_level
from .railroad_facts import _int, _where, read_rows


@dataclass(frozen=True)
class LcosNode:
    line: int
    level: Level
    area: str
    node: int
    source: str = ""
    node_id: str = ""

    @property
    def address(self) -> int:
        return self.node


NODE_ID = re.compile(r"node:[a-z]+-(staging|main|upper)-[a-z]+")
FILE = "lcos_nodes.csv"
PATH = paths.LAYOUT_DATA / "schematic" / FILE


def read_lcos_nodes(path: Path) -> list[LcosNode]:
    out: list[LcosNode] = []
    seen: dict[int, int] = {}  # address -> its line
    ids: dict[str, int] = {}
    for line, r in read_rows(path, ("node_id", "level", "area", "address"), optional=("source",)):
        where = _where(path, line)
        node_id = r["node_id"]
        if not NODE_ID.fullmatch(node_id):
            raise FactsError(f"{where}: node_id {node_id!r} is not node:<area>-<staging|main|upper>-<letter>")
        if node_id in ids:
            raise FactsError(f"{path.name} lines {ids[node_id]} and {line}: both are {node_id}")
        ids[node_id] = line
        node = _int(r["address"], where, "address")
        if node in seen:
            raise FactsError(f"{path.name} lines {seen[node]} and {line}: both list node {node}")
        seen[node] = line
        if not r["area"]:
            raise FactsError(f"{where}: no area")
        level = parse_level(r["level"], where)
        out.append(LcosNode(line, level, r["area"], node, r["source"], node_id))
    return out


def addresses(path: Path | None = None) -> dict[str, int]:
    """{node_id: address} of lcos_nodes.csv (`path`, default the repo's). The hand-kept files name a node by its
    node_id (wiring.csv, mast_nodes.csv, switch_nodes.csv); their readers give the address on from here."""
    return {n.node_id: n.node for n in read_lcos_nodes(path or PATH)}


def addresses_in(folder: Path) -> dict[str, int]:
    """addresses() of the lcos_nodes.csv in `folder` (a test's copy), else of the repo's."""
    beside = Path(folder) / FILE
    return addresses(beside if beside.is_file() else PATH)


def address_of(table: Mapping[str, int], node_id: str, where: str) -> int:
    """The address of `node_id` in `table` (addresses()); FactsError naming `where` (file and line) when the id is no
    node of lcos_nodes.csv."""
    try:
        return table[node_id]
    except KeyError:
        raise FactsError(
            f"{where}: node {node_id!r} is no node_id of {FILE} (node:<area>-<staging|main|upper>-<letter>)"
        ) from None


def slug(node_id: str) -> str:
    """The node_id less its node: prefix (west-main-a): the part an own id of a row on the node carries."""
    return node_id.removeprefix("node:")
