from __future__ import annotations

from collections.abc import Callable, Mapping

from route_table import Direction, Move

Moves = Callable[[str, Direction], list[Move]]
YARD_COST = 100
WAYS: tuple[Direction, Direction] = ("east", "west")


def cost(move: Move, cp_of: Mapping[str, str]) -> int:
    yard = sum(1 for s in move.switches if s.switch.removeprefix("Switch ") not in cp_of)
    return yard * YARD_COST + len(move.switches)


def reverses(before: Move, after: Move) -> bool:
    return bool(before.switches and after.switches) and before.switches[-1].switch == after.switches[0].switch


def best_path(
    moves: Moves, start: str, directions: list[Direction], goal: str, cp_of: Mapping[str, str], hops: int = 6
) -> list[Move]:
    best: tuple[int, list[Move]] | None = None
    for d in directions:
        frontier: list[tuple[list[Move], int]] = [([m], cost(m, cp_of)) for m in moves(start, d)]
        for _ in range(hops):
            nxt: list[tuple[list[Move], int]] = []
            for path, n in frontier:
                if path[-1].end == goal:
                    best = (n, path) if best is None or n < best[0] else best
                    continue
                been = {start, *(m.end for m in path)}
                for o in (o for e in WAYS for o in moves(path[-1].end, e)):
                    if o.end not in been:
                        nxt.append(([*path, o], n + cost(o, cp_of)))
            frontier = [f for f in nxt if best is None or f[1] < best[0]]
    return best[1] if best else []


def route_words(path: list[Move], short: Callable[[str], str]) -> str:
    groups: list[list[Move]] = [[path[0]]]
    for before, after in zip(path, path[1:]):
        if reverses(before, after):
            groups.append([after])
        else:
            groups[-1].append(after)
    parts = []
    for g in groups:
        via = [short(m.end) for m in g[:-1]]
        parts.append(f"{g[0].direction}bound to {short(g[-1].end)}{' via ' + ' and '.join(via) if via else ''}")
    return ", reverse, ".join(parts)
