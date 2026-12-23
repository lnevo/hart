#!/usr/bin/env hart-python
"""A PR that takes a report card or area below its base's letter is refused (R59): wiki/report-cards.md."""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

from git_cmd import git  # noqa: E402
import report_cards_adjust as adjust  # noqa: E402
import report_cards_code as cc  # noqa: E402
import report_cards_page as page  # noqa: E402
import report_cards_v2 as v2  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# why: check.yml's job runs `--ci`: a PR's merge commit against main, its first parent
CI_ARGS = ("--base", "HEAD^1", "--head", "HEAD")
RUBRIC = "factory/agent/report_cards_v2.toml"
SCORES = "docs/report-cards/scores.json"
DROPS = "docs/report-cards/drops.csv"
MEASURES = "docs/report-cards/measures"
ADVISOR = ".claude/skills/advisor"


class GateError(RuntimeError):
    pass


# why: drops.csv holds the owner's decisions on a drop: a PR that adds an accept row passes it, a reject row refuses it
COLUMNS = ("date", "card", "measures_fell", "baseline", "verdict", "reason")
VERDICTS = ("fix", "accept", "reject")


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


def baseline(point: Mapping[str, Any]) -> str:
    # why: a row names the card's last point; a hand-scored point has no provenance, so date and value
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


def live_row(rows: Sequence[Row], card: str, base: str) -> Row | None:
    # why: a row is spent once a newer point is recorded, because its baseline is then no longer the last point
    found = [r for r in rows if r.card == card and r.baseline == base]
    return found[-1] if found else None


# why: every failure to read or measure a side (a git error, a timed-out check, ruff missing) exits 2, never 1
CANNOT_RUN = (
    GateError,
    DropsError,
    cc.MeasureError,
    subprocess.SubprocessError,
    OSError,
    ValueError,
    KeyError,
)


@dataclass(frozen=True)
class Fell:
    card: str
    before: float
    after: float
    areas: tuple[str, ...]
    measures: tuple[str, ...]
    floor: float  # why: the cutoff of the letter the card holds on the base


@dataclass(frozen=True)
class CardDrop(Fell):
    baseline: str
    verdict: str  # why: "accept" when a new accept row covers it, "reject" when its row rejects it, else ""
    note: str = ""


@dataclass(frozen=True)
class Result:
    base: str
    head: str
    cards: dict[str, tuple[float | None, float | None]]
    drops: list[CardDrop]
    lost: list[str]

    @property
    def refused(self) -> list[CardDrop]:
        return [d for d in self.drops if d.verdict != "accept"]

    @property
    def passed(self) -> bool:
        return not self.refused and not self.lost


Measurer = Callable[[Path, str, Mapping[str, Any], int], dict[str, float]]


@contextmanager
def checkout(root: Path, commit: str) -> Iterator[Path]:
    tmp = Path(tempfile.mkdtemp(prefix="hart-rc-gate-"))
    tree = tmp / "tree"
    try:
        git(
            "worktree",
            "add",
            "--detach",
            "--quiet",
            str(tree),
            commit,
            cwd=root,
            error=GateError,
            strip=False,
            timeout=None,
        )
        yield tree
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=root, capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)


def measure_side(root: Path, commit: str, rubric: Mapping[str, Any], clock: int) -> dict[str, float]:
    with checkout(root, commit) as tree:
        # why: every side is measured with the ruff this checkout pins and CI installed, not the side's own pin
        return v2.tree_measures(tree, commit, rubric, v2.TreeOptions(clock=clock, live=False, ruff_root=root))


def kept_fill(scores: Mapping[str, Any], read: Callable[[str], str]) -> dict[str, float]:
    # why: the newest kept measures fill every measure the gate does not take, the same on both sides
    points = [s for c in scores["categories"] for s in c["scores"] if s.get("method") == "v2" and s.get("provenance")]
    if not points:
        raise GateError(f"{SCORES} has no v2 point, so there are no kept measures to fill both sides from")
    prov = sorted(points, key=lambda s: str(s.get("date")))[-1]["provenance"]
    return v2.flat(json.loads(read(f"{MEASURES}/{prov['commit']}-{prov['measures']}.json")))


def sides(fill: Mapping[str, float], *taken: Mapping[str, float]) -> tuple[list[dict[str, float]], list[str]]:
    # why: a measure only some sides took is filled on all; one the head (the last side) lost is refused
    lost = sorted(set().union(*taken[:-1]) - set(taken[-1]))
    every = set.intersection(*(set(t) for t in taken))
    return [{**fill, **{k: t[k] for k in every}} for t in taken], lost


def full_areas(card: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {a["area"]: a for a in card["areas"] if a["score"] is not None and not a["not_measured"]}


def floor(value: float) -> float:
    return page.cutoff(round(value, 3), 10)


Values = dict[str, tuple[float | None, float | None]]


def compare(
    base: Mapping[str, float], head: Mapping[str, float], rubric: Mapping[str, Any]
) -> tuple[Values, list[Fell]]:
    # why: a card is the mean of the areas measured in full on both sides; complete cards keep every area
    # why: R59: a card or area under the cutoff of its letter on the base falls; a dip inside the letter passes
    before, after = v2.score(base, rubric), v2.score(head, rubric)
    values: Values = {}
    fell = []
    for card in v2.CARDS:
        b, h = full_areas(before[card]), full_areas(after[card])
        names = sorted(b.keys() & h.keys())
        if not names:
            values[card] = (None, None)
            continue
        # why: the card's own area weights (report_cards_v2.weights), the same on both sides
        weight = v2.weights(rubric, card)
        was, now = (round(v2.weighted_mean({n: side[n]["score"] for n in names}, weight), 3) for side in (b, h))
        values[card] = (was, now)
        low = tuple(n for n in names if round(h[n]["score"], 3) < floor(b[n]["score"]))
        if now >= floor(was) and not low:
            continue
        areas = tuple(f"{n} {h[n]['score']:.3f} < {floor(b[n]['score']):.1f}" for n in low)
        measures = tuple(
            sorted(
                k
                for n in (low or names)
                for k, v in h[n]["parts"].items()
                if k in b[n]["parts"] and round(v, 3) < round(b[n]["parts"][k], 3)
            )
        )
        fell.append(Fell(card, was, now, areas, measures, floor(was)))
    return values, fell


def judge(
    card: str, measures: tuple[str, ...], baseline: str, rows: Sequence[Row], base_rows: Sequence[Row]
) -> tuple[str, str]:
    row = live_row(rows, card, baseline)
    if row is None:
        return "", ""
    if row.verdict == "reject":
        return "reject", f"drops.csv rejects this drop (its row of {row.date}): {row.reason}"
    if row.verdict != "accept":
        return "", f"drops.csv has a {row.verdict} row for it: the cause is still to be fixed"
    if row in base_rows:
        return "", f"the accept row of {row.date} is already on main; an accept row passes only the PR that adds it"
    named = {m for m in row.measures_fell.split(";") if m}
    missing = sorted(set(measures) - named)
    if missing:
        return "", f"the accept row of {row.date} does not name {', '.join(missing)} in measures_fell"
    return "accept", f"accepted by drops.csv (its row of {row.date}): {row.reason}"


def show(root: Path, commit: str, path: str) -> str:
    return git("show", f"{commit}:{path}", cwd=root, error=GateError, strip=False, timeout=None)


def rows_at(root: Path, commit: str) -> list[Row]:
    try:
        text = show(root, commit, DROPS)
    except GateError:
        return []  # why: a commit from before drops.csv existed has no rows
    return parse_rows(text)


def baselines_at(root: Path, commit: str) -> dict[str, str]:
    # why: R64: the baseline is the last scripted point; a one-off adjustment after it is never one
    cats = json.loads(show(root, commit, SCORES))["categories"]
    return {c["id"]: baseline(adjust.last_scripted(c["scores"])) for c in cats}


def gate(root: Path, base: str, head: str, measurer: Measurer = measure_side) -> Result:
    # why: R59: base and head are scored with the head's rubric; the letters on the base are the floors
    rubric = tomllib.loads(show(root, head, RUBRIC))
    scores = json.loads(show(root, head, SCORES))
    rows, baselines = rows_at(root, head), baselines_at(root, head)
    clock = int(git("log", "-1", "--format=%ct", head, cwd=root, error=GateError, strip=False, timeout=None).strip())
    fill = kept_fill(scores, lambda path: show(root, head, path))
    # why: most of a side's time is its checks' own processes (check_public_text), so the sides run at once
    with ThreadPoolExecutor(2) as pool:
        measured = [pool.submit(measurer, root, c, rubric, clock) for c in (base, head)]
        filled, lost = sides(fill, *(m.result() for m in measured))
    values, fell = compare(filled[0], filled[1], rubric)
    base_rows = rows_at(root, base)
    drops = []
    for f in fell:
        baseline = baselines.get(f.card, f"no point for {f.card}")
        verdict, note = judge(f.card, f.measures, baseline, rows, base_rows)
        drops.append(CardDrop(f.card, f.before, f.after, f.areas, f.measures, f.floor, baseline, verdict, note))
    return Result(base, head, values, drops, lost)


def refusal(d: CardDrop, today: date) -> str:
    areas = ", ".join(d.areas) or "none alone (the card's mean)"
    measures = ", ".join(d.measures) or "none alone"
    lines = [
        f"report cards gate: {d.card} fell {d.before:.3f} -> {d.after:.3f} (floor {d.floor:.1f}); "
        f"areas under their floor: {areas}; measures that fell: {measures}",
    ]
    if d.note:
        lines.append(f"  {d.note}")
    if d.verdict == "reject":
        lines.append("  The change is refused: fix the cause.")
        return "\n".join(lines)
    lines += [
        "  To proceed: fix the cause (an agent that sees and can fix it fixes it), or, when the cause is unclear or",
        f"  the drop may be worth taking, consult the advisor ({ADVISOR}) and add its verdict to {DROPS}:",
        f"  {today.isoformat()},{d.card},{';'.join(d.measures)},{d.baseline},accept,<why the drop is accepted>",
        "  (or reject: the change is then refused). An accept row passes only the PR that adds it.",
    ]
    return "\n".join(lines)


def report(result: Result, seconds: float, today: date) -> str:
    cards = ", ".join(
        f"{c} {'-' if was is None else f'{was:.3f}'} -> {'-' if now is None else f'{now:.3f}'}"
        for c, (was, now) in result.cards.items()
    )
    head = f"report cards gate (base {result.base[:12]} -> {result.head[:12]}, {seconds:.0f} s): {cards}"
    out = [head]
    if result.lost:
        out.append(
            "report cards gate: measured on the base, not on head (a check that no longer runs): "
            + ", ".join(result.lost)
            + "; fix it so the measure runs again"
        )
    out += [refusal(d, today) for d in result.refused]
    out += [f"report cards gate: {d.card} fell {d.before:.3f} -> {d.after:.3f}; {d.note}"
            for d in result.drops if d.verdict == "accept"]  # fmt: skip
    out.append("report cards gate: passed" if result.passed else "report cards gate: REFUSED")
    return "\n".join(out)


def warm(root: Path, sides: Sequence[str], measurer: Measurer = measure_side) -> None:
    # why: check.yml's push run measures main's tip (and the base given) so its saved per-file cache serves the next PRs
    rubric = tomllib.loads(show(root, sides[-1], RUBRIC))
    clock = int(
        git("log", "-1", "--format=%ct", sides[-1], cwd=root, error=GateError, strip=False, timeout=None).strip()
    )
    with ThreadPoolExecutor(len(sides)) as pool:
        for done in [pool.submit(measurer, root, c, rubric, clock) for c in dict.fromkeys(sides)]:
            done.result()


def main(argv: list[str] | None = None, root: Path = ROOT, measurer: Measurer = measure_side) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", help="the base commit (default: the merge base of --head and origin/main)")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--ci", action="store_true", help=f"CI's pull request run: {' '.join(CI_ARGS)}")
    ap.add_argument(
        "--warm",
        action="store_true",
        help="CI's push run: measure --base and --head, then drop every other per-file cache entry; no verdict",
    )
    args = ap.parse_args(argv)
    if args.ci:
        args = ap.parse_args([*CI_ARGS])
    started = time.monotonic()
    try:
        head = git(
            "rev-parse", "--verify", f"{args.head}^{{commit}}", cwd=root, error=GateError, strip=False, timeout=None
        ).strip()
        base_ref = (
            args.base
            or git("merge-base", head, "origin/main", cwd=root, error=GateError, strip=False, timeout=None).strip()
        )
        base = git(
            "rev-parse", "--verify", f"{base_ref}^{{commit}}", cwd=root, error=GateError, strip=False, timeout=None
        ).strip()
        if args.warm:
            warm(root, (base, head), measurer)
            # why: only CI's own cache folder (HART_REPORT_CARDS_CACHE) is pruned, never ~/.cache on a Mac
            gone = cc.prune() if os.environ.get("HART_REPORT_CARDS_CACHE") else 0
            print(f"report cards gate: warmed ({time.monotonic() - started:.0f} s, no verdict): {cc.cache_line()}")
            print(f"report cards gate: pruned {gone} cache entries neither side read")
            return 0
        result = gate(root, base, head, measurer)
    except CANNOT_RUN as err:
        print(f"report cards gate: could not run, so it refuses: {type(err).__name__}: {err}")
        return 2
    print(f"report cards gate: {cc.cache_line()}")
    print(report(result, time.monotonic() - started, date.today()))
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
