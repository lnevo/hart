#!/usr/bin/env hart-python
"""Replay changed_tests.needs() on merged PRs and on CI reds: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import subprocess
import sys
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/audit")
import changed_tests
import data_tests
from hartlib.core.paths import main_checkout

REDS = Path(__file__).with_name("needs_replay_reds.tsv")
STATIC = "static:"  # why: a check.sh static job runs on every change, so a red there needs no test selected
FLAKE = "flake:"  # why: a red no change could cause (a git lock race in a temp repo); the PR body gives the evidence


@dataclass
class Case:
    label: str
    base: str
    head: str
    merge: bool = False  # why: a CI red ran on GitHub's merge of head into base, which the replay rebuilds
    failing: list[str] = field(default_factory=list)


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()


def merged_cases(root: Path, since: str, until: str, ref: str = "origin/main") -> list[Case]:
    fmt = "%H%x09%P%x09%s"
    out = git(root, "log", ref, "--first-parent", "--merges", f"--since={since}", f"--until={until}", f"--format={fmt}")
    cases = []
    for line in out.splitlines():
        sha, parents, subject = line.split("\t", 2)
        label = subject.split()[3] if subject.startswith("Merge pull request #") else sha[:10]
        cases.append(Case(label, parents.split()[0], sha))
    return cases


def red_cases(path: Path) -> list[Case]:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    return [Case(r["label"], r["base"], r["head"], merge=bool(r["base"]), failing=r["failing"].split()) for r in rows]


def tree_of(root: Path, case: Case) -> tuple[str, str]:
    if not case.merge:
        return case.base or git(root, "rev-parse", f"{case.head}^1"), case.head
    tree = git(root, "merge-tree", "--write-tree", case.base, case.head).splitlines()[0]
    return case.base, git(root, "commit-tree", tree, "-p", case.base, "-p", case.head, "-m", f"replay {case.label}")


def file_seconds(log: Path) -> dict[str, float]:
    per_test: dict[str, list[float]] = defaultdict(list)
    with log.open(encoding="utf-8") as f:
        for row in csv.reader(f, delimiter="\t"):
            if len(row) >= 6 and row[5] == "pass":
                per_test[row[2]].append(float(row[3]))
    seconds: dict[str, float] = defaultdict(float)
    for test, runs in per_test.items():
        seconds[test.split("::")[0]] += statistics.median(runs)
    return dict(seconds)


def missed(case: Case, got: changed_tests.Needs, tracked: Iterable[str]) -> list[str]:
    if got.everything:
        return []
    picked, known = set(got.tests), set(tracked)
    tests = [f for f in case.failing if not f.startswith((STATIC, FLAKE))]
    return [f if f in known else f"{f} (no such test file at the tree)" for f in tests if f not in picked]


@dataclass
class Checkout:
    case: Case
    wt: Path
    got: changed_tests.Needs | None = None
    skipped: str = (
        ""  # why: a case git cannot rebuild (a merge conflict, a commit not fetched) is reported, not dropped
    )


def checkouts(cases: list[Case], root: Path = ROOT) -> Iterator[Checkout]:
    # why: each case's tree checked out in one temporary worktree, with needs() for it; trace_misses.py reuses it
    graph = data_tests.load_graph(root)
    with tempfile.TemporaryDirectory() as tmp:
        wt = Path(tmp) / "replay"
        git(root, "worktree", "add", "-q", "--detach", str(wt), cases[0].head)
        try:
            for case in cases:
                try:
                    base, tree = tree_of(root, case)
                except subprocess.CalledProcessError as e:
                    yield Checkout(case, wt, skipped=f"{e.cmd[3:5]}: {e.stderr.strip()[:200]}")
                    continue
                git(wt, "checkout", "-q", "--detach", "-f", tree)
                yield Checkout(case, wt, changed_tests.needs(tree, base, wt, graph=lambda _root: graph))
        finally:
            git(root, "worktree", "remove", "--force", str(wt))


def replay(cases: list[Case], seconds: dict[str, float], root: Path = ROOT) -> list[dict]:
    rows = []
    for co in checkouts(cases, root):
        case, got = co.case, co.got
        if got is None:
            rows.append({"label": case.label, "skipped": co.skipped})
            print(json.dumps(rows[-1]), file=sys.stderr, flush=True)
            continue
        tracked = changed_tests.test_files(co.wt)
        full = sum(seconds.get(t, 0.0) for t in tracked)
        rows.append(
            {
                "label": case.label,
                "changed": len(got.changed),
                "everything": got.everything,
                "tests": len(tracked) if got.everything else len(got.tests),
                "seconds": round(full if got.everything else sum(seconds.get(t, 0.0) for t in got.tests), 1),
                "beyond_solo": bool(got.everything)
                or bool(set(got.tests) - {*changed_tests.SOLO, *changed_tests.SCANS}),
                "missed": missed(case, got, tracked),
            }
        )
        print(json.dumps(rows[-1]), file=sys.stderr, flush=True)
    return rows


def pct(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(q * (len(ordered) - 1)))] if ordered else 0.0


def summary(rows: list[dict]) -> dict:
    skipped = [(r["label"], r["skipped"]) for r in rows if "skipped" in r]
    rows = [r for r in rows if "skipped" not in r]
    secs = [r["seconds"] for r in rows]
    return {
        "cases": len(rows),
        "skipped": skipped,
        "everything": sum(1 for r in rows if r["everything"]),
        "no_test_beyond_solo": sum(1 for r in rows if not r["beyond_solo"]),
        "median_s": pct(secs, 0.5),
        "p75_s": pct(secs, 0.75),
        "p90_s": pct(secs, 0.9),
        "misses": [(r["label"], r["missed"]) for r in rows if r["missed"]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--since", help="replay the PRs merged to origin/main from this date")
    parser.add_argument("--until", default="now", help="and up to this date")
    parser.add_argument("--reds", type=Path, nargs="?", const=REDS, help=f"replay the CI reds of a TSV ({REDS.name})")
    parser.add_argument("--timings", type=Path, default=main_checkout(ROOT) / ".cache/hart/test-timings.tsv")
    parser.add_argument("--out", type=Path, help="write every case's row here as JSON")
    parser.add_argument("--shard", default="1/1", help="K/N: replay every Nth case from the Kth (parallel runs)")
    parser.add_argument("--merge", type=Path, nargs="+", help="summarize the --out files of earlier runs; replay none")
    args = parser.parse_args(argv)
    if args.merge:
        result = summary([r for f in args.merge for r in json.loads(f.read_text(encoding="utf-8"))])
        print(json.dumps(result, indent=1))
        return 1 if result["misses"] else 0
    cases = (merged_cases(ROOT, args.since, args.until) if args.since else []) + (
        red_cases(args.reds) if args.reds else []
    )
    k, n = (int(x) for x in args.shard.split("/"))
    cases = cases[k - 1 :: n]
    if not cases:
        parser.error("give --since, --reds or both")
    rows = replay(cases, file_seconds(args.timings) if args.timings.is_file() else {})
    if args.out:
        args.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    result = summary(rows)
    print(json.dumps(result, indent=1))
    return 1 if result["misses"] else 0


if __name__ == "__main__":
    sys.exit(main())
