"""lcos_nodes.csv, the LCOS node master: each node's stable id, level, area and radio address."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .errors import FactsError
from .levels import Level, parse_level
from .railroad_facts import _int, _where, read_rows


@dataclass(frozen=True)
class LcosNode:
    """An LCOS node (lcos_nodes.csv, every level): node_id is its stable key (node:west-main-a); node, also .address,
    is its radio address. Staging's rows are as built (inventory v86); main and upper's build_device_map.py hands out."""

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
