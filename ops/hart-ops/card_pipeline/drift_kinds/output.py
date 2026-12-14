"""make drift, the text report and the JSON summary (ops/hart-ops/docs/drift.md)."""

from __future__ import annotations

from dataclasses import asdict

from drift_kinds import registry
from drift_kinds.core import Side

LIMIT = 20
PLURAL = {"industry": "industries"}


def totals(sides: list[Side], kind: str) -> dict[str, int]:
    mine = [s for s in sides if s.kind == kind and s.compared]
    return {
        "not_compared": sum(1 for s in sides if s.kind == kind and not s.compared),
        "duplicates": sum(len(s.duplicates) for s in mine),
        "missing": sum(len(s.missing) for s in mine),
        "extra": sum(len(s.extra) for s in mine),
        "mismatches": sum(len(s.mismatches) for s in mine),
    }


def kinds(sides: list[Side]) -> list[str]:
    return list(dict.fromkeys([*registry.names(), *(side.kind for side in sides)]))


def summary(sides: list[Side]) -> dict[str, object]:
    out: dict[str, object] = {kind: totals(sides, kind) for kind in kinds(sides)}
    out["sides"] = [asdict(s) | {"drift": s.drift} for s in sides]
    return out


def listed(values: list[str], show_all: bool) -> str:
    shown = values if show_all else values[:LIMIT]
    more = f" +{len(values) - len(shown)} more (--all)" if len(values) > len(shown) else ""
    return (" ".join(shown) + more).strip()


def report(sides: list[Side], show_all: bool = False) -> list[str]:
    lines = ["Drift of the masters against their copies (identity fields only; session state is not drift)"]
    for side in sides:
        lines.append(f"\n{side.kind}: {side.name} ({side.path})")
        if not side.compared:
            lines.append(f"  Not compared: {side.note}")
            continue
        if side.note:
            lines.append(f"  About this copy: {side.note}")
        lines.append(f"  Records there: {side.count}")
        lines.append(f"  Missing there: {len(side.missing)} {listed(side.missing, show_all)}".rstrip())
        lines.append(f"  Not in the master: {len(side.extra)} {listed(side.extra, show_all)}".rstrip())
        if side.duplicates:
            lines.append(f"  Listed twice or with no id: {len(side.duplicates)} {listed(side.duplicates, show_all)}")
        lines.append(f"  Field differences: {len(side.mismatches)}")
        shown = side.mismatches if show_all else side.mismatches[:LIMIT]
        lines += [f"    {d['car_id']} {d['field']}: master={d['repo']!r} there={d['tool']!r}" for d in shown]
        if len(side.mismatches) > len(shown):
            lines.append(f"    +{len(side.mismatches) - len(shown)} more (--all)")
    for kind in kinds(sides):
        t, plural = totals(sides, kind), PLURAL.get(kind, kind + "s")
        lines.append(
            f"\nTotal {plural}: {t['missing']} missing, {t['extra']} not in the master, {t['mismatches']} field differences, "
            f"{t['duplicates']} listed twice, {t['not_compared']} copies not compared"
        )
    return lines
