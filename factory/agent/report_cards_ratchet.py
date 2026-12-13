"""Report cards v2 recorded on improvement, a drop fixed or decided: wiki/projects/report-card-ratchet.md."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

COLUMNS = ("date", "card", "measures_fell", "baseline", "verdict", "reason")
VERDICTS = ("fix", "accept", "reject")
STALE_DAYS = 7
STALE_REASON = "not caused by code and unfixed {days} days after it was first seen on {seen} (owner's rule)"


class DropsError(ValueError):
    pass


@dataclass(frozen=True)
class Row:
    date: str
    card: str
    measures_fell: str
    baseline: str
    verdict: str
    reason: str


@dataclass(frozen=True)
class Point:
    card: str
    value: float
    label: str
    row: Row | None  # why: the accept row the 7-day rule writes beside its point, so the repo shows why


@dataclass(frozen=True)
class Drop:
    card: str
    value: float
    last: float
    measures_fell: tuple[str, ...] | None  # why: None when the last point has no kept measures to compare with
    code: bool
    baseline: str
    seen: str
    verdict: str  # why: the live row's verdict (fix or reject), or "" with no row


@dataclass(frozen=True)
class Measured:
    card: str
    value: float
    fell: tuple[str, ...] | None
    code: bool  # why: a fallen measure taken from the tree is caused by code; an unknown fall counts as code
    revoked: bool = False  # why: a fault came back after its close (D1213-29dc), so the 7-day rule never accepts it


@dataclass
class Ledger:
    rows: Sequence[Row]
    today: date
    seen: dict[str, str] = field(default_factory=dict)  # why: "<card> <baseline>" to the day the drop was first seen


def baseline(point: Mapping[str, Any]) -> str:
    # why: a drop is measured against the card's last point; a hand-scored point has no provenance, so date and value
    prov = point.get("provenance") or {}
    if all(k in prov for k in ("commit", "measures", "rubric")):
        return f"{prov['commit']}/{prov['measures']}/{prov['rubric']}"
    return f"{point.get('date')} {point.get('value')}"


def parse_rows(text: str) -> list[Row]:
    reader = csv.DictReader(io.StringIO(text))
    if tuple(reader.fieldnames or ()) != COLUMNS:
        raise DropsError(f"drops.csv: the header is {reader.fieldnames}, not {list(COLUMNS)}")
    rows = []
    for n, raw in enumerate(reader, start=2):
        row = Row(**{k: (raw.get(k) or "").strip() for k in COLUMNS})
        if row.verdict not in VERDICTS:
            raise DropsError(f"drops.csv line {n}: verdict {row.verdict!r} is not one of {VERDICTS}")
        try:
            date.fromisoformat(row.date)
        except ValueError as err:
            raise DropsError(f"drops.csv line {n}: bad date {row.date!r}") from err
        if not row.card or not row.baseline or not row.reason:
            raise DropsError(f"drops.csv line {n}: card, baseline and reason are needed")
        rows.append(row)
    return rows


def read_rows(path: Path) -> list[Row]:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    return parse_rows(text)


def append_rows(path: Path, rows: Sequence[Row]) -> None:
    if not rows:
        return
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    if not path.exists():
        writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([getattr(row, k) for k in COLUMNS])
    with path.open("a", encoding="utf-8") as fh:
        fh.write(out.getvalue())


def live_row(rows: Sequence[Row], card: str, base: str) -> Row | None:
    # why: a row is spent once a newer point is recorded, because its baseline is then no longer the last point
    found = [r for r in rows if r.card == card and r.baseline == base]
    return found[-1] if found else None


def read_seen(path: Path) -> dict[str, str]:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in got.items()} if isinstance(got, dict) else {}


def write_seen(path: Path, seen: Mapping[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(sorted(seen.items())), indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def decide(now: Measured, last: Mapping[str, Any], ledger: Ledger, label: str) -> Point | Drop | None:
    value = round(now.value, 3)
    if value > last["value"]:
        return Point(now.card, value, label, None)
    if value == last["value"]:
        return None
    base = baseline(last)
    row = live_row(ledger.rows, now.card, base)
    if row is not None and row.verdict == "accept":
        return Point(now.card, value, row.reason, None)
    first = ledger.seen.setdefault(f"{now.card} {base}", ledger.today.isoformat())
    days = (ledger.today - date.fromisoformat(first)).days
    if not now.code and not now.revoked and days >= STALE_DAYS and (row is None or row.verdict != "reject"):
        reason = STALE_REASON.format(days=days, seen=first)
        new = Row(ledger.today.isoformat(), now.card, ";".join(now.fell or ()), base, "accept", reason)
        return Point(now.card, value, reason, new)
    return Drop(now.card, value, last["value"], now.fell, now.code, base, first, row.verdict if row else "")


def drop_line(d: Mapping[str, Any]) -> str:
    fell = d.get("measures_fell")
    measures = "not compared" if fell is None else (", ".join(fell) or "none")
    why = f"; its row says {d['verdict']}" if d.get("verdict") else ""
    return (
        f"Report cards: {d['card']} fell {d['last']} -> {d['value']} against {d['baseline']} "
        f"(measures fell: {measures}; {'code' if d.get('code') else 'not code'}; first seen {d['seen']}{why}): "
        "triage it into a lane by priority (or add a row to docs/report-cards/drops.csv: accept, fix or reject); "
        f'once fixed: python3 factory/agent/report_cards_v2.py record --card {d["card"]} --label "after <fix>" (R62)'
    )
