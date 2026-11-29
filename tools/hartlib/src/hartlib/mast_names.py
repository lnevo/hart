"""Mast names against the US&S lever plan (ADR-005, ADR-024; data review ruling 11). Read-only: masts keep their names.

A home or hidden mast is `Mast <n><L|R>[A|B|...]`:
- even: signal levers are even (switches are odd);
- switch: a mast at Switch s is on lever s + 1 (a hidden mast's switch is the leading number of its facing block's
  ID, mast:block:9B-end:west is at Switch 9);
- direction: L faces west, R faces east;
- route letter: a lever that lists one mast has no letter; a lever with two or more letters them A, B, ... in turn.
An intermediate mast is outside the lever plan and is named by milepost (`Mast 67`, `Mast A83`, ADR-024).
A retired mast (retired_virtual_masts.csv) has no direction, switch or lever siblings left, so only the name shape
and the even number apply to it.

    python3 -m hartlib.mast_names            # writes docs/jmri/MAST_NAMES.md
    python3 -m hartlib.mast_names --check    # exit 1 when that report is stale

hartlib.devices check fails on a break (every mast passed when the check came in) and warns on a stale report.
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import NamedTuple

from . import paths
from .errors import HartlibError

REPORT = paths.REPO_ROOT / "docs" / "jmri" / "MAST_NAMES.md"
LEVER = re.compile(r"Mast (\d+)([LR])([A-Z]?)")
MILEPOST = re.compile(r"Mast [A-Z]?\d+")
BLOCK_SWITCH = re.compile(r"mast:block:(\d+)")
SIDE = {"west": "L", "east": "R"}


class Break(NamedTuple):
    mast: str
    rule: str
    expects: str


def _switch(row: Mapping[str, str]) -> int | None:
    s = (row.get("switch") or "").strip()
    if s.isdigit():
        return int(s)
    m = BLOCK_SWITCH.match(row.get("id") or "")
    return int(m.group(1)) if m else None


def breaks(masts: Iterable[Mapping[str, str]], retired: Iterable[str] = ()) -> list[Break]:
    """Every rule each mast row (user_name, role, id, switch, dir) and each retired mast name breaks, in order."""
    out: list[Break] = []
    levers: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    for r in masts:
        name, role = r["user_name"], r.get("role", "")
        if role == "intermediate":
            if not MILEPOST.fullmatch(name):
                out.append(Break(name, "name", "an intermediate is named by milepost: Mast <letter><digits>"))
            continue
        m = LEVER.fullmatch(name)
        if not m:
            out.append(Break(name, "name", "Mast <even n><L|R>[A|B]"))
            continue
        n, side, letter = int(m.group(1)), m.group(2), m.group(3)
        if n % 2:
            out.append(Break(name, "even", "an even signal lever number"))
        s = _switch(r)
        if s is None:
            out.append(Break(name, "switch", "a switch column or a mast:block:<switch> ID to hold the lever to"))
        elif n != s + 1:
            out.append(Break(name, "switch", f"lever {s + 1} (Switch {s} + 1)"))
        want = SIDE.get(r.get("dir", ""))
        if want is None:
            out.append(Break(name, "direction", "a dir of east or west"))
        elif side != want:
            out.append(Break(name, "direction", f"{want} for a mast facing {r['dir']}"))
        levers[(m.group(1), side)].append((letter, name))
    for (lever, side), group in levers.items():
        letters = sorted(x for x, _ in group)
        expect = [""] if len(group) == 1 else [chr(ord("A") + i) for i in range(len(group))]
        if letters != expect:
            want = "no route letter" if len(group) == 1 else "letters " + ", ".join(expect)
            for _, name in sorted(group, key=lambda g: g[1]):
                out.append(Break(name, "route letter", f"lever {lever}{side} lists {len(group)} masts: {want}"))
    for name in retired:
        m = LEVER.fullmatch(name)
        if not m:
            out.append(Break(name, "name", "Mast <even n><L|R>[A|B] (retired)"))
        elif int(m.group(1)) % 2:
            out.append(Break(name, "even", "an even signal lever number (retired)"))
    return out


def report_text(live: int, retired: int, found: list[Break]) -> str:
    head = ("# Mast names and the lever plan\n\n"
            "Every signal mast name held to the US&S lever plan: even levers, the switch number plus one, L west and "
            "R east, route letters A, B, ... only when a lever lists two or more masts (Lever 120R lists three: 120RA, 120RB "
            "and the hidden 120RC). Intermediates are named by milepost and stand outside the lever plan. A retired "
            "mast has no direction, switch or lever left, so only its name shape and even number are checked.\n\n"
            "Written by `python3 -m hartlib.mast_names` from the device master and `retired_virtual_masts.csv`; "
            "`python3 -m hartlib.devices check` fails on a break. The rules are in `hartlib/mast_names.py` "
            "(ADR-005, ADR-024). Masts keep their names: a rename is the owner's call.\n\n")
    if not found:
        return head + f"{live} masts and {retired} retired masts checked: none breaks a rule.\n"
    counts: dict[str, int] = defaultdict(int)
    for b in found:
        counts[b.rule] += 1
    summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
    lines = [f"{live} masts and {retired} retired masts checked: {len(found)} breaks ({summary}).", "",
             "| Mast | Rule broken | The rule expects |", "|---|---|---|"]
    lines += [f"| {b.mast} | {b.rule} | {b.expects} |" for b in found]
    return head + "\n".join(lines) + "\n"


def current() -> tuple[str, list[Break]]:
    """The report as the data stands, and its breaks."""
    from . import devices, hand_lists
    masts = [r for r in devices.load() if r.layer == "mast"]
    rows = [{"user_name": r.user_name, "role": r.role, "id": r.id, "switch": r.switch, "dir": r.dir}
            for r in masts]
    retired = sorted(hand_lists.read_retired_masts())
    found = breaks(rows, retired)
    return report_text(len(rows), len(retired), found), found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python3 -m hartlib.mast_names", description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="exit 1 when the report is stale")
    args = ap.parse_args(argv)
    try:
        text, found = current()
    except HartlibError as exc:
        print(f"mast_names: {exc}", file=sys.stderr)
        return 2
    old = REPORT.read_text(encoding="utf-8") if REPORT.exists() else ""
    if args.check:
        if old != text:
            print(f"{REPORT.relative_to(paths.REPO_ROOT)} is stale: run python3 -m hartlib.mast_names",
                  file=sys.stderr)
            return 1
        print(f"mast names: {len(found)} breaks; report current")
        return 0
    if old != text:
        REPORT.write_text(text, encoding="utf-8")
    print(f"wrote {REPORT.relative_to(paths.REPO_ROOT)}: {len(found)} breaks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
