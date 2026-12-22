#!/usr/bin/env hart-python
"""Tests that read a changed file but were left out: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci", "factory/audit")
import changed_kind
import changed_tests
import needs_replay
import path_gate

SELECTOR, GATE = "selector", "path_gate"


@dataclass
class Miss:
    kind: str  # why: SELECTOR (needs() left the test out) or GATE (path_gate skipped its job)
    label: str
    file: str
    test: str
    via: list[str]  # why: the scripts between the test and the read: two or more is a two-step run chain


@dataclass
class Traces:
    commit: str
    reads: dict[str, dict[str, list[str]]]  # why: test file -> {file read: shortest chain}

    @classmethod
    def load(cls, path: Path) -> Traces:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data["commit"], {t: r["reads"] for t, r in data["modules"].items()})


def misses_of(
    label: str, got: changed_tests.Needs, tests_here: set[str], gate: path_gate.Gate, traces: Traces
) -> tuple[list[Miss], int]:
    # why: also counts the two-step reads of a changed file that a selected test made (covered chains)
    changed, out, covered = set(got.changed), [], 0
    for test, reads in traces.reads.items():
        hit = sorted(changed.intersection(reads))
        if not hit or test not in tests_here:
            continue
        picked = bool(got.everything) or test in got.tests
        covered += sum(1 for f in hit if picked and len(reads[f]) >= 2)
        if not picked:
            out += [Miss(SELECTOR, label, f, test, reads[f]) for f in hit]
        if path_gate.kind_of(test) in gate.skip and test not in gate.keep:
            out += [Miss(GATE, label, f, test, reads[f]) for f in hit]
    return out, covered


def check(cases: list[needs_replay.Case], traces: Traces, root: Path = ROOT) -> list[dict]:
    decl, enforcers = changed_kind.load_declarations(), path_gate.enforcer_tests()
    rows = []
    for co in needs_replay.checkouts(cases, root):
        if co.got is None:
            rows.append({"label": co.case.label, "skipped": co.skipped})
            continue
        gate = path_gate.plan(co.got.changed, "pull_request", decl, enforcers)
        found, covered = misses_of(co.case.label, co.got, set(changed_tests.test_files(co.wt)), gate, traces)
        rows.append(
            {
                "label": co.case.label,
                "everything": bool(co.got.everything),
                "gated": sorted(gate.skip),
                "covered_two_step": covered,
                "misses": [asdict(m) for m in found],
            }
        )
        print(json.dumps({k: v for k, v in rows[-1].items() if k != "misses"} | {"n": len(found)}), flush=True)
    return rows


def chain_text(test: str, via: list[str], file: str) -> str:
    return " -> ".join(f"`{p}`" for p in (test, *via, file))


def table(rows: list[dict], traces: Traces, top: int = 40) -> str:
    done = [r for r in rows if "skipped" not in r]
    misses = [Miss(**m) for r in done for m in r["misses"]]
    count = Counter(m.kind for m in misses)
    two = [m for m in misses if len(m.via) >= 2]
    pairs = sum(1 for reads in traces.reads.values() for via in reads.values() if len(via) >= 2)
    lines = [
        f"Traced at `{traces.commit[:10]}`: {len(traces.reads)} test modules. Cases: {len(done)} replayed,"
        f" {len(rows) - len(done)} skipped ({', '.join(r['label'] for r in rows if 'skipped' in r) or 'none'}).",
        "",
        "| kind | misses | PRs |",
        "|---|---|---|",
        *(f"| {k} | {count[k]} | {len({m.label for m in misses if m.kind == k})} |" for k in (SELECTOR, GATE)),
        "",
        f"Two-step run chains: {pairs} (test, file) reads in the trace reach the file through two or more scripts;"
        f" PR changes to such a file read by a selected test: {sum(r['covered_two_step'] for r in done)};"
        f" missed: {len(two)}.",
    ]
    chains: dict[tuple[str, ...], set[str]] = {}
    for m in two:
        chains.setdefault((m.kind, m.test, *m.via, m.file), set()).add(m.label)
    if chains:
        lines += ["", "| kind | PRs | test (run chain) |", "|---|---|---|"]
        lines += [
            f"| {k[0]} | {' '.join(sorted(l))} | {chain_text(k[1], list(k[2:-1]), k[-1])} |" for k, l in chains.items()
        ]
    lines += by_test(misses, top)
    return "\n".join(lines) + "\n"


def by_test(misses: list[Miss], top: int) -> list[str]:
    # why: one line per (kind, test), the most misses first; top 0 lists every test
    groups: dict[tuple[str, str], list[Miss]] = {}
    for m in misses:
        groups.setdefault((m.kind, m.test), []).append(m)
    ranked = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    shown = ranked[:top] if top else ranked
    if not shown:
        return []
    out = ["", f"Misses by test ({len(shown)} of {len(ranked)}):", ""]
    out += ["| kind | test | misses | PRs | files | e.g. PR | e.g. file (run chain) |", "|---|---|---|---|---|---|---|"]
    for (kind, test), ms in shown:
        m = max(ms, key=lambda x: len(x.via))
        files, prs = len({x.file for x in ms}), len({x.label for x in ms})
        out.append(
            f"| {kind} | `{test}` | {len(ms)} | {prs} | {files} | {m.label} | {chain_text(test, m.via, m.file)} |"
        )
    return out


def shard_main(args: argparse.Namespace, traces: Traces) -> list[dict]:
    if args.jobs <= 1:
        cases = needs_replay.merged_cases(ROOT, args.since, args.until)
        k, n = (int(x) for x in args.shard.split("/"))
        return check(cases[k - 1 :: n], traces)
    with tempfile.TemporaryDirectory() as tmp:
        procs = []
        for k in range(1, args.jobs + 1):
            out = Path(tmp) / f"{k}.json"
            cmd = [sys.executable, __file__, "--traces", str(args.traces), "--since", args.since]
            cmd += ["--until", args.until, "--shard", f"{k}/{args.jobs}", "--jobs", "1", "--out", str(out)]
            procs.append((subprocess.Popen(cmd, stdout=subprocess.DEVNULL), out))
        for proc, _ in procs:
            proc.wait()
        if bad := [str(out) for proc, out in procs if proc.returncode not in (0, 1) or not out.is_file()]:
            raise RuntimeError(f"trace_misses shards failed: {bad}")
        return [r for _, out in procs for r in json.loads(out.read_text(encoding="utf-8"))]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--traces", type=Path, required=True, help="trace_tests.py's --out file")
    ap.add_argument("--since", help="the PRs merged to origin/main from this date (needs_replay.py)")
    ap.add_argument("--until", default="now", help="and up to this date")
    ap.add_argument("--shard", default="1/1", help="K/N: every Nth case from the Kth")
    ap.add_argument("--jobs", type=int, default=1, help="shards side by side, each in its own worktree")
    ap.add_argument("--out", type=Path, help="write every case's row here as JSON")
    ap.add_argument("--table", type=Path, help="write the Markdown table here")
    ap.add_argument("--top", type=int, default=40, help="tests listed by miss count (0: every test)")
    ap.add_argument("--rows", type=Path, help="table an earlier run's --out file; replay none")
    args = ap.parse_args(argv)
    if not (args.since or args.rows):
        ap.error("give --since or --rows")
    traces = Traces.load(args.traces)
    rows = json.loads(args.rows.read_text(encoding="utf-8")) if args.rows else shard_main(args, traces)
    if args.out:
        args.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    text = table(rows, traces, args.top)
    if args.table:
        args.table.write_text(text, encoding="utf-8")
    print(text)
    return 1 if any(r.get("misses") for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
