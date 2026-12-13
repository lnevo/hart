#!/usr/bin/env hart-python
"""A PR that takes a report card or one of its areas below its floor is refused (R59): wiki/report-cards.md."""

from __future__ import annotations

import argparse
import json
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
import report_cards_code as cc  # noqa: E402
import report_cards_page as page  # noqa: E402
import report_cards_ratchet as ratchet  # noqa: E402
import report_cards_v2 as v2  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# why: check.yml's job runs `--ci`: a PR's merge commit against main, its first parent
CI_ARGS = ("--base", "HEAD^1", "--head", "HEAD")
RUBRIC = "factory/agent/report_cards_v2.toml"
SCORES = "docs/report-cards/scores.json"
DROPS = "docs/report-cards/drops.csv"
MEASURES = "docs/report-cards/measures"
ADVISOR = ".claude/skills/advisor"
# why: R59 (owner D1213-1e89): the floor is the letter each card and area holds at the clean baseline tag
# why: no such tag is made yet, so this is None and the PR's base stands as the floor; its name goes here once made
FLOOR_TAG: str | None = None


class GateError(RuntimeError):
    pass


# why: every failure to read or measure a side (a git error, a timed-out check, ruff missing) exits 2, never 1
CANNOT_RUN = (
    GateError,
    ratchet.DropsError,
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
    floor: float  # why: the cutoff of the letter the card holds on the floor side


@dataclass(frozen=True)
class CardDrop(Fell):
    baseline: str
    verdict: str  # why: "accept" when a new accept row covers it, "reject" when its row rejects it, else ""
    note: str = ""


@dataclass(frozen=True)
class Result:
    base: str  # why: the floor side: FLOOR_TAG's commit, or the PR's base until the tag is made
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
        return v2.tree_measures(tree, commit, rubric, clock=clock, live=False)


def kept_fill(scores: Mapping[str, Any], read: Callable[[str], str]) -> dict[str, float]:
    # why: the newest kept measures fill every measure the gate does not take, the same on both sides
    points = [s for c in scores["categories"] for s in c["scores"] if s.get("method") == "v2" and s.get("provenance")]
    if not points:
        raise GateError(f"{SCORES} has no v2 point, so there are no kept measures to fill both sides from")
    prov = sorted(points, key=lambda s: str(s.get("date")))[-1]["provenance"]
    return v2.flat(json.loads(read(f"{MEASURES}/{prov['commit']}-{prov['measures']}.json")))


def sides(
    fill: Mapping[str, float], base: Mapping[str, float], head: Mapping[str, float]
) -> tuple[dict[str, float], dict[str, float], list[str]]:
    # why: a measure only one side took is filled on both; one the head lost is refused (the gate fails closed)
    lost = sorted(set(base) - set(head))
    both = set(base) & set(head)
    return (
        {**fill, **{k: base[k] for k in both}},
        {**fill, **{k: head[k] for k in both}},
        lost,
    )


def full_areas(card: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {a["area"]: a for a in card["areas"] if a["score"] is not None and not a["not_measured"]}


def mean(values: Sequence[float]) -> float:
    return round(sum(values) / len(values), 3)


def floor(value: float) -> float:
    return page.cutoff(round(value, 3), 10)


Values = dict[str, tuple[float | None, float | None]]


def compare(
    base: Mapping[str, float], head: Mapping[str, float], rubric: Mapping[str, Any]
) -> tuple[Values, list[Fell]]:
    # why: a card is the mean of the areas measured in full on both sides; complete cards keep every area
    # why: R59: a card or area under the cutoff of its letter on the floor side falls; a dip inside the letter passes
    before, after = v2.score(base, rubric), v2.score(head, rubric)
    values: Values = {}
    fell = []
    for card in v2.CARDS:
        b, h = full_areas(before[card]), full_areas(after[card])
        names = sorted(b.keys() & h.keys())
        if not names:
            values[card] = (None, None)
            continue
        was, now = mean([b[n]["score"] for n in names]), mean([h[n]["score"] for n in names])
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
    card: str, measures: tuple[str, ...], baseline: str, rows: Sequence[ratchet.Row], base_rows: Sequence[ratchet.Row]
) -> tuple[str, str]:
    row = ratchet.live_row(rows, card, baseline)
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


def gate(root: Path, base: str, head: str, measurer: Measurer = measure_side, floor_side: str = "") -> Result:
    # why: base gives the drops.csv rows already on main; floor_side (the base when not given) is measured against head
    floor_side = floor_side or base
    read_head = lambda path: git("show", f"{head}:{path}", cwd=root, error=GateError, strip=False, timeout=None)  # noqa: E731
    try:
        base_drops = git("show", f"{base}:{DROPS}", cwd=root, error=GateError, strip=False, timeout=None)
    except GateError:
        base_drops = ""  # why: a base from before drops.csv existed has no rows
    rubric = tomllib.loads(read_head(RUBRIC))
    scores = json.loads(read_head(SCORES))
    rows = ratchet.parse_rows(read_head(DROPS))
    base_rows = ratchet.parse_rows(base_drops) if base_drops else []
    clock = int(git("log", "-1", "--format=%ct", head, cwd=root, error=GateError, strip=False, timeout=None).strip())
    fill = kept_fill(scores, read_head)
    # why: most of a side's time is its checks' own processes (check_public_text), so both sides run at once
    with ThreadPoolExecutor(2) as pool:
        measured = [pool.submit(measurer, root, c, rubric, clock) for c in (floor_side, head)]
        base_side, head_side, lost = sides(fill, measured[0].result(), measured[1].result())
    values, fell = compare(base_side, head_side, rubric)
    last = {c["id"]: c["scores"][-1] for c in scores["categories"]}
    drops = []
    for f in fell:
        baseline = ratchet.baseline(last[f.card]) if f.card in last else f"no point for {f.card}"
        verdict, note = judge(f.card, f.measures, baseline, rows, base_rows)
        drops.append(CardDrop(f.card, f.before, f.after, f.areas, f.measures, f.floor, baseline, verdict, note))
    return Result(floor_side, head, values, drops, lost)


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
    head = f"report cards gate (floor {result.base[:12]} -> {result.head[:12]}, {seconds:.0f} s): {cards}"
    out = [head]
    if result.lost:
        out.append(
            "report cards gate: measured on the floor side, not on head (a check that no longer runs): "
            + ", ".join(result.lost)
            + "; fix it so the measure runs again"
        )
    out += [refusal(d, today) for d in result.refused]
    out += [f"report cards gate: {d.card} fell {d.before:.3f} -> {d.after:.3f}; {d.note}" for d in result.drops
            if d.verdict == "accept"]  # fmt: skip
    out.append("report cards gate: passed" if result.passed else "report cards gate: REFUSED")
    return "\n".join(out)


def main(argv: list[str] | None = None, root: Path = ROOT, measurer: Measurer = measure_side) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", help="the base commit (default: the merge base of --head and origin/main)")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--floor", help="the commit whose letters are the floors (default: FLOOR_TAG, else the base)")
    ap.add_argument("--ci", action="store_true", help=f"CI's pull request run: {' '.join(CI_ARGS)}")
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
        base, floor_side = (
            git(
                "rev-parse", "--verify", f"{ref}^{{commit}}", cwd=root, error=GateError, strip=False, timeout=None
            ).strip()
            for ref in (base_ref, args.floor or FLOOR_TAG or base_ref)
        )
        result = gate(root, base, head, measurer, floor_side)
    except CANNOT_RUN as err:
        print(f"report cards gate: could not run, so it refuses: {type(err).__name__}: {err}")
        return 2
    print(report(result, time.monotonic() - started, date.today()))
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
