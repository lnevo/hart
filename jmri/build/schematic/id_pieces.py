"""How many pieces a run's block ID names, from id_pieces in plan_overrides.json: wiki/pipelines/schematic-panels.md."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from pathlib import Path

from map_error import MapError
from hartlib.layout import layer_files

KEY = "id_pieces"
_PART = re.compile(r"(?P<run>[^#:+]+)(?:#(?P<piece>\d+))?(?::(?P<k>\d+)/(?P<n>\d+))?")


def read(sheet: str, data: Path = layer_files.SCHEMATIC) -> dict[str, int]:
    got = layer_files.read("plan_overrides", sheet, data).get(KEY, {})
    if not isinstance(got, dict) or not all(
        isinstance(r, str) and "-" in r and type(n) is int and n >= 2 for r, n in got.items()
    ):
        raise MapError(
            f'plan_overrides.json[{sheet}] {KEY} must map runs to piece counts of 2 or more ({{"1C-5A": 2}}), '
            f"not {got!r}"
        )
    return got


def run_of(part: str) -> str:
    m = _PART.fullmatch(part)
    if m is None:
        raise MapError(f"{part!r} is no strand key (<run>[#i][:k/n])")
    return m.group("run")


def drawn(pieces: Iterable[str]) -> dict[str, int]:
    # why: a run cut by a connector has its piece key on both bands, so each key counts once
    out: dict[str, set[str]] = {}
    for piece in pieces:
        out.setdefault(piece.partition(" #")[0], set()).add(piece)
    return {run: len(got) for run, got in out.items()}


def pinned(parts: list[str], counts: Mapping[str, int], pins: Mapping[str, int], where: str) -> list[str]:
    out: list[str] = []
    done: set[str] = set()
    for part in parts:
        run = run_of(part)
        want = pins.get(run, 1)
        if counts.get(run, 1) == want:
            out.append(part)
            continue
        if run in done:
            continue
        mine = [p for p in parts if run_of(p) == run]
        have = counts.get(run, 1)
        if min(have, want) > 1 or len(mine) != have or any(":" in p for p in mine):
            raise MapError(
                f"{where}: run {run} is drawn in {have} piece(s) and plan_overrides.json {KEY} gives its ID "
                f"{want}, but its pieces are not one whole block of 1 or {want} ({', '.join(mine)}); fold it where "
                f"its blocks part, or give {KEY} its count"
            )
        out += [run] if want == 1 else [f"{run}#{i}" for i in range(1, want + 1)]
        done.add(run)
    return out
