from __future__ import annotations

from collections.abc import Iterable

from .railroad_facts import LcosNode

LCOS_MASTER = 0
LCOS_ROUTE_DIGITS = 4
STAGING = 1


def lcos_parent(node: int) -> int:
    digits = str(node)
    return int(digits[1:]) if len(digits) > 1 else LCOS_MASTER


def lcos_route_problems(nodes: list[LcosNode], name: str = "lcos_nodes.csv") -> list[str]:
    listed = {n.node for n in nodes}
    bad = []
    for n in nodes:
        if n.node == LCOS_MASTER:
            continue
        digits = str(n.node)
        if len(digits) > LCOS_ROUTE_DIGITS or any(d not in "12345" for d in digits):
            bad.append(
                f"{name} line {n.line}: node {n.node} is not an LCOS route: up to {LCOS_ROUTE_DIGITS} digits, "
                "each 1 to 5, below the master 00"
            )
        elif lcos_parent(n.node) not in listed:
            bad.append(
                f"{name} line {n.line}: node {n.node} hangs from node {lcos_parent(n.node):02d}, which is not listed"
            )
    return bad


def lcos_area_warnings(nodes: list[LcosNode], name: str = "lcos_nodes.csv") -> list[str]:
    by_node = {n.node: n for n in nodes}
    out = []
    for n in nodes:
        parent = by_node.get(lcos_parent(n.node))
        if n.node != LCOS_MASTER and parent is not None and parent.node != LCOS_MASTER and parent.area != n.area:
            out.append(
                f"{name} line {n.line}: node {n.node:02d} is in {n.area}, its parent {parent.node:02d} in "
                f"{parent.area}: is the child near its parent?"
            )
    return out


def main_upper_areas(nodes: Iterable[LcosNode]) -> set[str]:
    return {n.area for n in nodes if n.level != STAGING}
