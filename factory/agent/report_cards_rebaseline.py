#!/usr/bin/env hart-python
"""Report card points re-measured when a measure's method changes, kept as a rebaseline: wiki/projects/repo-trim.md R1b."""

from __future__ import annotations

import argparse
import functools
import json
import re
import statistics
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

import report_cards_v2 as v2  # noqa: E402
import report_cards_v2_measures as m2  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def agents_md_chain_at(root: Path, commit: str) -> int:
    # why: read from the commit's tree with git show, so no checkout is needed to measure an old point
    names = m2.run(["git", "ls-tree", "-r", "--name-only", commit], root).splitlines()
    found = [p for p in names if p.rsplit("/", 1)[-1] == "AGENTS.md"]
    return m2.agents_md_chain({p: len(m2.run(["git", "show", f"{commit}:{p}"], root).split()) for p in found})


@functools.cache
def orient_cpu_at(root: Path, commit: str) -> float:
    # why: an old commit's orient cannot be re-run on this tree, so every point takes the current orient's CPU time
    return statistics.median(c for c, _ in m2.orient_runs(root))


# why: a measure renamed with its method keeps the old value under a new unscored name: new -> (old, kept as)
RENAMED = {"orient_cpu_seconds": ("orient_seconds", "orient_wall_seconds")}

# why: each measure whose method changed, with how to take it at a commit and the method named in the point
METHODS: dict[str, tuple[Callable[[Path, str], float], str]] = {
    "agents_md_words": (
        agents_md_chain_at,
        "agents_md_words: root AGENTS.md plus the longest chain (repo-trim R1, #2205)",
    ),
    "orient_cpu_seconds": (
        orient_cpu_at,
        "orient_cpu_seconds: CPU time of orient --short, not wall time (F20); the old wall time is orient_wall_seconds",
    ),
}


class RebaselineError(ValueError):
    pass


@dataclass(frozen=True)
class Change:
    card: str
    measure: str
    new_rubric: str  # why: the rubric text whose band for the measure goes with the new method
    why: str


def is_rebaseline(point: Mapping[str, Any]) -> bool:
    return isinstance(point.get("rebaseline"), dict)


def band_line(rubric_text: str, measure: str) -> str:
    lines = [ln for ln in rubric_text.splitlines() if re.match(rf"{re.escape(measure)}\s*=", ln)]
    if len(lines) != 1:
        raise RebaselineError(f"the rubric has {len(lines)} lines for {measure}, not one")
    return lines[0]


def rebaseline(point: Mapping[str, Any], taken: float, change: Change, kept: Path) -> dict[str, Any]:
    # why: only the changed measure and its band move; every other measure and band stays as the point recorded it
    prov = point["provenance"]
    got = json.loads((kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text("utf-8"))
    was, wall = RENAMED.get(change.measure, (change.measure, None))
    part = next((p for p in got["measures"].values() if was in (p or {})), None)
    if part is None:
        raise RebaselineError(f"{change.card} {point['date']}: its kept measures have no {was}")
    if wall:
        part[wall] = part.pop(was)
    part[change.measure] = taken
    old_rubric = (kept / "rubrics" / f"{prov['rubric']}.toml").read_text("utf-8")
    text = old_rubric.replace(band_line(old_rubric, was), band_line(change.new_rubric, change.measure))
    tmp = kept / "rubrics" / "rebaseline.toml.tmp"
    tmp.write_text(text, encoding="utf-8")
    rubric, digest = v2.load(tmp)
    rubric_path = kept / "rubrics" / f"{digest}.toml"
    tmp.replace(rubric_path)
    new_prov = v2.provenance(got, digest)
    v2.keep(got, rubric_path, new_prov, kept)
    value = v2.score(v2.flat(got), rubric)[change.card]["value"]
    if value is None:
        raise RebaselineError(f"{change.card} {point['date']}: the rebaselined measures leave the card incomplete")
    # why: a second rebaseline keeps the first one's from, so it always holds what the point first said
    old = point.get("rebaseline") or {"from": point["value"], "provenance": dict(prov)}
    return {**point, "value": round(value, 3), "provenance": new_prov, "rebaseline": {**old, "method": change.why}}


def is_before(root: Path, commit: str, change: str) -> bool:
    ids = [m2.run(["git", "rev-parse", c], root).strip() for c in (commit, change)]
    return ids[0] != ids[1] and m2.run(["git", "merge-base", commit, change], root).strip() == ids[0]


def plan(scores: Mapping[str, Any], change: Change, at: str, root: Path, kept: Path) -> list[dict[str, Any]]:
    # why: a point before the method change is re-taken; one at or after it must already hold the new method's value
    take, _ = METHODS[change.measure]
    cat = next(c for c in scores["categories"] if c["id"] == change.card)
    out = []
    for point in cat["scores"]:
        prov = point.get("provenance") or {}
        if point.get("method") != "v2" or "scaled" in point or not prov:
            continue
        got = json.loads((kept / "measures" / f"{prov['commit']}-{prov['measures']}.json").read_text("utf-8"))
        recorded = v2.flat(got).get(change.measure)
        taken = take(root, got["commit"])
        if recorded == taken:
            continue
        if not is_before(root, got["commit"], at):
            raise RebaselineError(
                f"{change.card} {point['date']} at {prov['commit']}: {change.measure} {recorded}, new method {taken}"
            )
        out.append({"point": point, "taken": taken, "recorded": recorded})
    return out


def replace_point(text: str, old: Mapping[str, Any], new: Mapping[str, Any]) -> str:
    # why: scores.json keeps one point per line; the line is swapped whole so the rest of the file is untouched
    line = json.dumps(old, ensure_ascii=False)
    if text.count(line) != 1:
        raise RebaselineError(f"scores.json has {text.count(line)} lines for the point {old.get('date')}, not one")
    return text.replace(line, json.dumps(new, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--card", required=True, choices=v2.CARDS)
    ap.add_argument("--measure", required=True, choices=sorted(METHODS))
    ap.add_argument("--change", required=True, help="the commit that changed the method; points before it are re-taken")
    ap.add_argument("--write", action="store_true", help="write scores.json, the measures and the rubrics")
    args = ap.parse_args(argv)
    text = v2.SCORES.read_text(encoding="utf-8")
    change = Change(args.card, args.measure, v2.RUBRIC.read_text(encoding="utf-8"), METHODS[args.measure][1])
    try:
        todo = plan(json.loads(text), change, args.change, ROOT, v2.KEPT)
        for t in todo:
            old = t["point"]
            line = f"{args.card} {old['date']} {old['provenance']['commit']}: {args.measure} {t['recorded']} -> {t['taken']}"
            if args.write:
                new = rebaseline(old, t["taken"], change, v2.KEPT)
                text = replace_point(text, old, new)
                line += f"; {args.card} {old['value']} -> {new['value']}"
            print(line)
    except RebaselineError as err:
        print(f"report_cards_rebaseline: {err}", file=sys.stderr)
        return 1
    if args.write and todo:
        v2.SCORES.write_text(text, encoding="utf-8")
        v2.tables.refresh(v2.SCORES, v2.scored_for)
    print(f"{len(todo)} point(s) {'rebaselined' if args.write else 'to rebaseline (run with --write)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
