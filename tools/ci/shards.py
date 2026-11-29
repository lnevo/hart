#!/usr/bin/env python3
"""Split tools/check.sh's jobs across GitHub runners, and merge what the shards leave for the `check` job.

    shards.py pick I/N NAMES [--count N] the 0-based places in NAMES (one queued job name per line, in queue order)
                                         of the jobs shard I of N runs, one per line, in queue order
    shards.py merge-stamps OUT DIR...    copy each shard's recorded check stamps (DIR/*.json) into OUT
    shards.py merge-results OUT FILE...  join the shards' CHECK_RESULTS_TO files into OUT, one line per job
    shards.py audit FILE...              the weekly declaration audit over every shard: each FILE is a shard's
                                         "<passed>\t<audited>" (check.sh's CHECK_RESULTS_TO.audit); exit 1 when the
                                         shards passed step-manifest jobs and audited none of them

check.sh calls `pick` when CHECK_SHARD=I/N is set (.github/workflows/check.yml runs one shard per runner); without it
check.sh runs every job, as on the Mac, under make remote and in win_run.sh. Every shard gets the same queue (the same
commit and environment), so each computes the same split and every job lands on exactly one shard:

- the panels-* jobs (the panels steps, which share the schematic cache warm-up) are one unit, always on shard 1;
- every other job is a unit of its own, weighed by its seconds in shard_weights.tsv (DEFAULT_SECONDS when it is not
  listed, a job added since), plus START_SECONDS for its process start;
- the units go, heaviest first (ties by name), to the shard with the least weight so far (ties to the lowest shard).

merge-stamps refuses two shards that recorded one stamp file with different bytes, and merge-results refuses a
missing or empty shard file and a job named twice: either is a split that went wrong, never a merge to keep.
Exit 0 done, 1 an audit that audited nothing, 2 a bad call or input, with the reason on stderr.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

WEIGHTS = Path(__file__).resolve().with_name("shard_weights.tsv")
DEFAULT_SECONDS = 4.0      # about the mean job of the measured run (1,136 s over 310 jobs)
START_SECONDS = 0.5        # a job's process start, and the measured seconds' rounding down
MAX_SHARDS = 3             # each runner costs about a minute of setup
PANELS_PREFIX = "panels-"
SPEC = re.compile(r"(?P<i>[1-9][0-9]*)/(?P<n>[1-9][0-9]*)")
NOT_STAMPS = ("manifest.json", "filehash.json")     # stamp_gate.py's manifest, and this checkout's mtimes


class ShardError(Exception):
    """A bad shard spec or input."""


def parse_spec(spec: str) -> tuple[int, int]:
    m = SPEC.fullmatch(spec)
    if not m:
        raise ShardError(f"CHECK_SHARD={spec!r}: give I/N, shard I of N (1 <= I <= N <= {MAX_SHARDS})")
    i, n = int(m["i"]), int(m["n"])
    if not 1 <= i <= n <= MAX_SHARDS:
        raise ShardError(f"CHECK_SHARD={spec}: give I/N with 1 <= I <= N <= {MAX_SHARDS}")
    return i, n


def read_weights(path: Path = WEIGHTS) -> dict[str, float]:
    out: dict[str, float] = {}
    for k, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        name, sep, secs = line.rpartition("\t")
        try:
            seconds = float(secs)
        except ValueError:
            seconds = -1.0
        if not sep or not name or seconds < 0:
            raise ShardError(f"{path}: line {k} is not '<job name><TAB><seconds>': {line!r}")
        out[name] = seconds
    return out


def assign(names: Sequence[str], n: int, weights: dict[str, float]) -> list[int]:
    """The shard (1..n) of each queued job, in queue order."""
    units: dict[str, list[int]] = {}
    for k, name in enumerate(names):
        units.setdefault("panels" if name.startswith(PANELS_PREFIX) else f"job {name}", []).append(k)

    def weight(places: list[int]) -> float:
        return sum(weights.get(names[k], DEFAULT_SECONDS) + START_SECONDS for k in places)

    load = [0.0] * (n + 1)
    shard = [0] * len(names)
    rest = sorted((u for u in units if u != "panels"), key=lambda u: (-weight(units[u]), u))
    for u in (["panels"] if "panels" in units else []) + rest:
        to = 1 if u == "panels" else min(range(1, n + 1), key=lambda s: (load[s], s))
        load[to] += weight(units[u])
        for k in units[u]:
            shard[k] = to
    return shard


def pick(spec: str, names: Sequence[str], weights: dict[str, float], count: int | None = None) -> list[int]:
    """Shard `spec`'s places in `names`. A name with a tab or a newline in it, an empty one, or a list of another
    length than `count` (check.sh's queue) is refused: the places would point at other jobs."""
    i, n = parse_spec(spec)
    if count is not None and len(names) != count:
        raise ShardError(f"{len(names)} job names for {count} queued jobs: a name holds a newline, or the list is short")
    for k, name in enumerate(names):
        if not name or "\t" in name or "\n" in name or "\r" in name:
            raise ShardError(f"job {k}: name {name!r} is empty or holds a tab or a line break")
    return [k for k, s in enumerate(assign(names, n, weights)) if s == i]


def merge_stamps(out: Path, dirs: Sequence[Path]) -> int:
    out.mkdir(parents=True, exist_ok=True)
    seen: dict[str, Path] = {}
    for d in dirs:
        if not d.is_dir():
            raise ShardError(f"{d}: no such shard stamps folder")
        for f in sorted(d.glob("*.json")):
            if f.name in NOT_STAMPS:
                continue
            if f.name in seen and seen[f.name].read_bytes() != f.read_bytes():
                raise ShardError(f"{f.name}: recorded by two shards with different bytes ({seen[f.name]}, {f})")
            seen[f.name] = f
            shutil.copyfile(f, out / f.name)
    return len(seen)


def merge_results(out: Path, files: Sequence[Path]) -> int:
    lines: list[str] = []
    names: set[str] = set()
    for f in files:
        try:
            got = [line for line in f.read_text(encoding="utf-8").splitlines() if line]
        except OSError as e:
            raise ShardError(f"{f}: cannot read the shard's results ({e})") from e
        if not got:
            raise ShardError(f"{f}: no job in the shard's results (its check.sh stopped before the end)")
        for line in got:
            name = line.rpartition("\t")[0]
            if name in names:
                raise ShardError(f"{f}: job {name!r} is in two shards' results")
            names.add(name)
        lines += got
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return len(lines)


COUNTS = re.compile(r"(?P<passed>[0-9]+)\t(?P<audited>[0-9]+)")


def audit_counts(files: Sequence[Path]) -> tuple[int, int]:
    """The passing step-manifest jobs and the audited ones, summed over the shards' .audit files."""
    passed = audited = 0
    for f in files:
        try:
            m = COUNTS.fullmatch(f.read_text(encoding="utf-8").strip())
        except OSError as e:
            raise ShardError(f"{f}: cannot read the shard's audit counts ({e})") from e
        if not m or int(m["audited"]) > int(m["passed"]):
            raise ShardError(f"{f}: not '<passed><TAB><audited>' counts")
        passed, audited = passed + int(m["passed"]), audited + int(m["audited"])
    return passed, audited


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick")
    p.add_argument("spec")
    p.add_argument("names", type=Path)
    p.add_argument("--count", type=int, help="how many jobs check.sh queued: the names must be as many")
    s = sub.add_parser("merge-stamps")
    s.add_argument("out", type=Path)
    s.add_argument("dirs", type=Path, nargs="+")
    r = sub.add_parser("merge-results")
    r.add_argument("out", type=Path)
    r.add_argument("files", type=Path, nargs="+")
    au = sub.add_parser("audit")
    au.add_argument("files", type=Path, nargs="+")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "pick":
            names = a.names.read_text(encoding="utf-8").splitlines()     # line k is job k: none dropped
            for k in pick(a.spec, names, read_weights(), a.count):
                print(k)
        elif a.cmd == "merge-stamps":
            print(f"merged {merge_stamps(a.out, a.dirs)} stamps from {len(a.dirs)} shards into {a.out}")
        elif a.cmd == "audit":
            passed, audited = audit_counts(a.files)
            print(f"declaration audit: {audited} of {passed} passing step-manifest job(s) audited over "
                  f"{len(a.files)} shards")
            if passed > 0 and audited == 0:
                print("declaration audit: no step-manifest job was audited, so this run does not show the "
                      "declarations hold")
                return 1
        else:
            print(f"merged {merge_results(a.out, a.files)} job results from {len(a.files)} shards into {a.out}")
    except (ShardError, OSError) as e:
        print(f"shards.py {a.cmd}: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
