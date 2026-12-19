#!/usr/bin/env hart-python
"""A PR that takes a report card or one of its areas below its floor is refused (R59): wiki/report-cards.md."""

from __future__ import annotations

import argparse
import json
import os
import re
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
import report_cards_ratchet as ratchet  # noqa: E402
import report_cards_v2 as v2  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# why: check.yml's job runs `--ci`: a PR's merge commit against main, its first parent
CI_ARGS = ("--base", "HEAD^1", "--head", "HEAD", "--main", "HEAD^1")
RUBRIC = "factory/agent/report_cards_v2.toml"
SCORES = "docs/report-cards/scores.json"
DROPS = "docs/report-cards/drops.csv"
MEASURES = "docs/report-cards/measures"
ADVISOR = ".claude/skills/advisor"
# why: R59 (owner D1213-1e89): the floor is the letter each card and area holds at the clean baseline tag
# why: the tag is on a9b21cf83 (merge of #2585); check.yml's report-cards job fetches it (fetch-depth: 0)
FLOOR_TAG: str | None = "clean-baseline-20261214"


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
    origin: str = "this PR"  # why: "this PR: ..." or "already on main: ...", so an agent chases only its own drops


@dataclass(frozen=True)
class Result:
    base: str  # why: the floor side: the --floor commit, else FLOOR_TAG's commit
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
        # why: the card's own area weights (report_cards_v2.weights), the same on both sides
        weight, up = v2.weights(rubric, card), v2.lift(rubric, card)
        # why: R64: the rubric's floor lift is on both sides, so the card's floor is the letter it earned
        was, now = (round(min(v2.weighted_mean({n: side[n]["score"] for n in names}, weight) + up, 10.0), 3)
                    for side in (b, h))  # fmt: skip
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


def is_ancestor(root: Path, older: str, newer: str) -> bool:
    # why: an error reads as "no", which keeps the plain base -> head comparison (no drop is passed on it)
    done = subprocess.run(["git", "merge-base", "--is-ancestor", older, newer], cwd=root, capture_output=True)
    return done.returncode == 0


class Side:
    # why: one commit's drops.csv rows and card baselines, read from git without a checkout
    def __init__(self, root: Path, commit: str) -> None:
        self.root, self.commit = root, commit

    def read(self, path: str) -> str:
        return git("show", f"{self.commit}:{path}", cwd=self.root, error=GateError, strip=False, timeout=None)

    def rows(self) -> list[ratchet.Row]:
        try:
            text = self.read(DROPS)
        except GateError:
            return []  # why: a commit from before drops.csv existed has no rows
        return ratchet.parse_rows(text)

    def baselines(self) -> dict[str, str]:
        # why: R65: the baseline is the last scripted point; a one-off adjustment after it is never one
        cats = json.loads(self.read(SCORES))["categories"]
        return {c["id"]: ratchet.baseline(adjust.last_scripted(c["scores"])) for c in cats}


def landed_by(root: Path, base: str, main: str, row: ratchet.Row) -> str:
    # why: the first-parent commit on main that added the row; a GitHub merge subject names its PR
    needle = f"{row.card},{row.measures_fell},{row.baseline},{row.verdict}"
    out = git(
        "log", "--first-parent", "--format=%H%x09%s", f"-S{needle}", f"{base}..{main}", "--", DROPS,
        cwd=root, error=GateError, strip=False, timeout=None,
    ).strip().splitlines()  # fmt: skip
    if not out:
        return f"a commit in {base[:12]}..{main[:12]}"
    sha, _, subject = out[-1].partition("\t")
    pr = re.search(r"#(\d+)", subject)
    return f"PR #{pr.group(1)} ({sha[:12]})" if pr else f"commit {sha[:12]} ({subject})"


def main_drop(root: Path, base: str, main: str, f: Fell, on_head: Side) -> CardDrop:
    # why: a drop merged on main passes when main's gate let it through, i.e. main gained an accept row for it
    on_main = Side(root, main)
    main_rows, main_baselines = on_main.rows(), on_main.baselines()
    baseline = main_baselines.get(f.card, f"no point for {f.card}")
    verdict, note = judge(f.card, f.measures, baseline, main_rows, Side(root, base).rows())
    if verdict == "accept":
        row = ratchet.live_row(main_rows, f.card, baseline)
        if row is None:
            raise GateError(f"judge accepted {f.card} on main with no live row for {baseline}")
        where = landed_by(root, base, main, row)
        note = f"main's gate let it through: {note}"
    else:
        # why: main took it with no accept row of its own, so the drop is refused here until this PR accepts it
        where = f"between {base[:12]} and {main[:12]}"
        baseline = on_head.baselines().get(f.card, f"no point for {f.card}")
        verdict, own = judge(f.card, f.measures, baseline, on_head.rows(), main_rows)
        note = "; ".join(
            n for n in ("main's drops.csv has no accept row for it, so main's gate did not let it through", own) if n
        )
    return CardDrop(f.card, f.before, f.after, f.areas, f.measures, f.floor, baseline, verdict, note,
                    f"already on main: {where}, before this PR")  # fmt: skip


def own_origin(base: str, main: str | None, split: bool) -> str:
    if split and main:
        return f"this PR: its own change on top of main {main[:12]}"
    if main == base:
        return f"this PR: the base {base[:12]} is main's tip, so a drop merged on main is on both sides"
    if main is None:
        return f"this PR: its own change from {base[:12]}"
    return f"this PR: its own change from {base[:12]} (main {main[:12]} is not between base and head)"


@dataclass(frozen=True)
class Points:
    main: str | None = None  # why: main's tip, to tell main's drops from this PR's
    floor: str = ""  # why: the commit whose letters are the floors; the base when empty


def gate(root: Path, base: str, head: str, measurer: Measurer = measure_side, points: Points = Points()) -> Result:
    # why: base gives the drops.csv rows already on main; the floor side (the base when not given) sets the letters
    main, floor_side = points.main, points.floor or base
    on_head = Side(root, head)
    rubric = tomllib.loads(on_head.read(RUBRIC))
    scores = json.loads(on_head.read(SCORES))
    rows, baselines = on_head.rows(), on_head.baselines()
    clock = int(git("log", "-1", "--format=%ct", head, cwd=root, error=GateError, strip=False, timeout=None).strip())
    fill = kept_fill(scores, on_head.read)
    # why: main strictly between base and head means the head holds drops merged on main since the base
    between = (
        main
        if main and main not in (base, head) and is_ancestor(root, base, main) and is_ancestor(root, main, head)
        else None
    )
    commits = (floor_side, between, head) if between else (floor_side, head)
    # why: most of a side's time is its checks' own processes (check_public_text), so the sides run at once
    with ThreadPoolExecutor(len(commits)) as pool:
        measured = [pool.submit(measurer, root, c, rubric, clock) for c in commits]
        filled, lost = sides(fill, *(m.result() for m in measured))
    values, fell = compare(filled[0], filled[-1], rubric)
    # why: with main between, this PR's own drops are main -> head and main's are floor -> main
    own = compare(filled[1], filled[-1], rubric)[1] if between else fell
    if between and floor_side != base:
        # why: with a tagged floor, a dip under main's letter that stays at or above the floor passes
        own = [f for f in own if f.card in {g.card for g in fell}]
    origin = own_origin(base, main, bool(between))
    base_rows = Side(root, between or base).rows()
    drops = []
    for f in own:
        baseline = baselines.get(f.card, f"no point for {f.card}")
        verdict, note = judge(f.card, f.measures, baseline, rows, base_rows)
        drops.append(CardDrop(f.card, f.before, f.after, f.areas, f.measures, f.floor, baseline, verdict, note, origin))
    if between:
        # why: a card main lowered that the head did not bring back above the floor
        net = {f.card for f in fell}
        on_main = compare(filled[0], filled[1], rubric)[1]
        drops += [main_drop(root, base, between, f, on_head) for f in on_main if f.card in net]
    return Result(floor_side, head, values, drops, lost)


def refusal(d: CardDrop, today: date) -> str:
    areas = ", ".join(d.areas) or "none alone (the card's mean)"
    measures = ", ".join(d.measures) or "none alone"
    lines = [
        f"report cards gate: {d.card} fell {d.before:.3f} -> {d.after:.3f} (floor {d.floor:.1f}); "
        f"areas under their floor: {areas}; measures that fell: {measures}",
    ]
    lines.append(f"  whose drop: {d.origin}")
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
    out += [f"report cards gate: {d.card} fell {d.before:.3f} -> {d.after:.3f} ({d.origin}); {d.note}"
            for d in result.drops if d.verdict == "accept"]  # fmt: skip
    out.append("report cards gate: passed" if result.passed else "report cards gate: REFUSED")
    return "\n".join(out)


def warm(root: Path, sides: Sequence[str], measurer: Measurer = measure_side) -> None:
    # why: check.yml's push run measures main's tip and the floor so its saved per-file cache serves the next PRs
    on_head = Side(root, sides[-1])
    rubric = tomllib.loads(on_head.read(RUBRIC))
    clock = int(
        git("log", "-1", "--format=%ct", sides[-1], cwd=root, error=GateError, strip=False, timeout=None).strip()
    )
    with ThreadPoolExecutor(len(sides)) as pool:
        for done in [pool.submit(measurer, root, c, rubric, clock) for c in dict.fromkeys(sides)]:
            done.result()


def main_tip(root: Path, ref: str) -> str | None:
    # why: an unknown main only loses the split; every drop is then judged as this PR's (fails closed)
    try:
        return git(
            "rev-parse", "--verify", f"{ref}^{{commit}}", cwd=root, error=GateError, strip=False, timeout=None
        ).strip()
    except GateError:
        return None


def main(argv: list[str] | None = None, root: Path = ROOT, measurer: Measurer = measure_side) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", help="the base commit (default: the merge base of --head and origin/main)")
    ap.add_argument("--head", default="HEAD")
    ap.add_argument("--main", default="origin/main", help="main's tip, to tell main's drops from this PR's")
    ap.add_argument("--floor", help="the commit whose letters are the floors (default: FLOOR_TAG, else the base)")
    ap.add_argument("--ci", action="store_true", help=f"CI's pull request run: {' '.join(CI_ARGS)}")
    ap.add_argument(
        "--warm",
        action="store_true",
        help="CI's push run: measure the floor and --head, then drop every other per-file cache entry; no verdict",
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
        base, floor_side = (
            git(
                "rev-parse", "--verify", f"{ref}^{{commit}}", cwd=root, error=GateError, strip=False, timeout=None
            ).strip()
            for ref in (base_ref, args.floor or FLOOR_TAG or base_ref)
        )
        if args.warm:
            warm(root, (floor_side, head), measurer)
            # why: only CI's own cache folder (HART_REPORT_CARDS_CACHE) is pruned, never ~/.cache on a Mac
            gone = cc.prune() if os.environ.get("HART_REPORT_CARDS_CACHE") else 0
            print(f"report cards gate: warmed ({time.monotonic() - started:.0f} s, no verdict): {cc.cache_line()}")
            print(f"report cards gate: pruned {gone} cache entries neither side read")
            return 0
        result = gate(root, base, head, measurer, Points(main_tip(root, args.main), floor_side))
    except CANNOT_RUN as err:
        print(f"report cards gate: could not run, so it refuses: {type(err).__name__}: {err}")
        return 2
    print(f"report cards gate: {cc.cache_line()}")
    print(report(result, time.monotonic() - started, date.today()))
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
