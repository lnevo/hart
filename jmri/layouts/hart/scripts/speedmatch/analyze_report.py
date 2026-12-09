"""analyze.py's output files and comparisons, standard library only; docs/jmri/speedmatching/README.md"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import TypedDict

from analyze_records import DEFAULT_ROUTE, EventRow, ProfileRow, RunSummary


EVENT_FIELDS = [
    "loco",
    "log",
    "step",
    "lap_index",
    "block",
    "block_len_mm",
    "entry_epoch",
    "next_entry_epoch",
    "transit_s",
    "mm_per_s",
]


def write_events(rows: Iterable[EventRow], path: str | Path) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=EVENT_FIELDS)
        w.writeheader()
        w.writerows(rows)


def latest_runs(summaries: Iterable[RunSummary]) -> dict[tuple[str, str], list[ProfileRow]]:
    """dict (loco, direction) -> rows of the latest complete run (else the latest run)."""
    pick: dict[tuple[str, str], RunSummary] = {}
    for r in summaries:
        key = (r["loco"], r["direction"])
        old = pick.get(key)
        if old is None or (r["complete"] or not old["complete"]):
            pick[key] = r
    return {k: v["rows"] for k, v in pick.items()}


def step_label(row: ProfileRow) -> str:
    """The step as profile.csv names it: '96', or '96#2' for its repeat."""
    return str(row["step"]) if row["occurrence"] == 1 else "%d#%d" % (row["step"], row["occurrence"])


class Drift(TypedDict):
    """The highest step's last repeat against its first measurement (mm/s)."""

    step: int
    first: float
    last: float
    drift_pct: float


class Comparison(TypedDict):
    """One step of compare(): b's first median against a's."""

    step: int
    a: float
    b: float
    b_vs_a_pct: float
    same_travel: bool


def top_drift(rows: Sequence[ProfileRow]) -> Drift | None:
    """Percent change of the last repeat of the highest step against its first measurement."""
    if not rows:
        return None
    top = max(r["step"] for r in rows)
    same = [m for r in rows if r["step"] == top and (m := r["median"]) is not None]
    if len(same) < 2:
        return None
    return {"step": top, "first": same[0], "last": same[-1], "drift_pct": 100.0 * (same[-1] - same[0]) / same[0]}


def first_by_step(rows: Iterable[ProfileRow]) -> dict[int, float]:
    """step -> median of the first measurement of that step."""
    return {r["step"]: m for r in rows if r["occurrence"] == 1 and (m := r["median"]) is not None}


Key = tuple[str, str]  # (loco, direction)


def compare(result: Mapping[Key, Sequence[ProfileRow]], a: Key, b: Key) -> list[Comparison]:
    """Compare run key a = (loco, direction) with b: per step, b against a in percent.

    same_travel is False when the two ran in different physical directions round the loop."""
    ra, rb = result.get(a, []), result.get(b, [])
    sa, sb = first_by_step(ra), first_by_step(rb)
    ta = {r["step"]: r["travel"] for r in ra if r["occurrence"] == 1}
    tb = {r["step"]: r["travel"] for r in rb if r["occurrence"] == 1}
    out: list[Comparison] = []
    for step in sorted(set(sa) & set(sb)):
        out.append(
            {
                "step": step,
                "a": sa[step],
                "b": sb[step],
                "b_vs_a_pct": 100.0 * (sb[step] - sa[step]) / sa[step],
                "same_travel": ta.get(step) == tb.get(step) and ta.get(step) != "",
            }
        )
    return out


def pairings(first: str, second: str) -> list[tuple[Key, Key]]:
    """The consist pairings: first forward with second reversed, and the other way round."""
    return [((first, "forward"), (second, "reverse")), ((first, "reverse"), (second, "forward"))]


def fmt(x: float | None, nd: int = 1) -> float | str:
    """x rounded to nd places for a CSV cell, '' for None."""
    return "" if x is None else round(x, nd)


PROFILE_FIELDS = [
    "loco",
    "direction",
    "step",
    "travel",
    "blocks_per_reading",
    "readings",
    "readings_used",
    "median_mm_s",
    "rel_sd_pct",
    "settled",
    "reason",
    "run",
    "run_complete",
    "log",
    "route",
]


def _write_profile(path: Path, summaries: Sequence[RunSummary]) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(PROFILE_FIELDS)
        for sm in summaries:
            for r in sm["rows"]:
                w.writerow(
                    [
                        r["loco"],
                        r["direction"],
                        step_label(r),
                        r["travel"],
                        r["blocks"],
                        r["n"],
                        r["used"],
                        fmt(r["median"]),
                        fmt(None if r["rel_sd"] is None else 100 * r["rel_sd"], 2),
                        r["settled"],
                        r["reason"],
                        sm["run"],
                        sm["complete"],
                        sm["log"],
                        sm.get("route", DEFAULT_ROUTE),
                    ]
                )


def _write_drift(path: Path, summaries: Sequence[RunSummary]) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["loco", "direction", "run", "top_step", "first_mm_s", "last_mm_s", "drift_pct"])
        for sm in summaries:  # a run is compared with itself only
            d = top_drift(sm["rows"])
            if d:
                row = [sm["loco"], sm["direction"], sm["run"], d["step"]]
                w.writerow([*row, fmt(d["first"]), fmt(d["last"]), fmt(d["drift_pct"], 2)])


def _write_compare(path: Path, result: Mapping[Key, Sequence[ProfileRow]], pair: Sequence[str]) -> None:
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["pairing", "step", "a_mm_s", "b_mm_s", "b_vs_a_pct", "same_travel"])
        for a, b in pairings(*pair):
            for c in compare(result, a, b):
                pairing = "%s %s vs %s %s" % (a + b)
                w.writerow([pairing, c["step"], fmt(c["a"]), fmt(c["b"]), fmt(c["b_vs_a_pct"], 1), c["same_travel"]])


def write_outputs(
    result: Mapping[Key, list[ProfileRow]],
    pair: Sequence[str] | None,
    out_dir: str | Path,
    summaries: Sequence[RunSummary] | None = None,
) -> None:
    """profile.csv and drift.csv hold every run (one `run` number each); compare.csv uses the
    latest complete run of each loco and direction. Without summaries, result is one run."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if summaries is None:
        summaries = [
            {"run": 1, "loco": k[0], "direction": k[1], "log": "", "complete": True, "rows": rows}
            for k, rows in sorted(result.items())
        ]
    _write_profile(out_dir / "profile.csv", summaries)
    _write_drift(out_dir / "drift.csv", summaries)
    if pair:
        _write_compare(out_dir / "compare.csv", result, pair)
