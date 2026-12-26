#!/usr/bin/env hart-python
"""Split factory/check.sh's jobs across GitHub runners, and merge what the shards leave for the `check` job.

    shards.py pick I/N NAMES [--count N] the 0-based places in NAMES (one queued job name per line, in queue order)
                                         of the jobs shard I of N runs, one per line, in queue order
    shards.py merge-results OUT --planned P... [--selected S] -- FILE...   join the shards' CHECK_RESULTS_TO files into OUT

check.sh calls `pick` when CHECK_SHARD=I/N is set (.github/workflows/check.yml runs one shard per runner; without it
every job runs). Every shard gets the same queue, so each computes the same split and every job is on one shard:

- the panels-* jobs (the panels steps, which share the schematic cache warm-up) are one unit, always on shard 1;
- every other job is a unit of its own, weighed by its seconds in shard_weights.tsv (1 when it is not listed);
- the units go, heaviest first (ties by name), to the shard with the least weight so far (ties to the lowest shard).

merge-results refuses a missing or empty shard file, a job named twice and, with P (a shard's CHECK_PLANNED_TO file), a
planned job with no result or a result nobody planned, and with S (the names the selection wrote) a name no job ran.

    shards.py weights                    rewrite shard_weights.tsv from the newest three green four-shard runs
    shards.py stale RUN                  one line: whether run RUN ran too many seconds of jobs the list does not name
"""

from __future__ import annotations

import argparse
import re
import statistics
import subprocess
import sys
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

WEIGHTS = Path(__file__).resolve().with_name("shard_weights.tsv")
MAX_SHARDS = 4  # each runner costs about a minute of setup
PANELS_PREFIX = "panels-"
STALE_SECONDS, LISTED_SECONDS = 60, 4  # unnamed job seconds that make the list stale; the shortest job listed
GROUP = re.compile(r"(?m)^\S+ ##\[group\](.+) \(([0-9]+)s, passed\)\r?$")  # check.sh's fold title of a passed job
SPEC = re.compile(r"(?P<i>[1-9][0-9]*)/(?P<n>[1-9][0-9]*)")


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


def read_weights(path: Path) -> dict[str, float]:
    out: dict[str, float] = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        if not line or line.startswith("#"):
            continue
        name, sep, seconds = line.rpartition("\t")
        if not sep or not name or "\t" in name or not re.fullmatch(r"[0-9]+(\.[0-9]+)?", seconds):
            raise ShardError(f"{path}: {line!r} is not '<job name>\\t<seconds>'")
        if name in out:
            raise ShardError(f"{path}: {name!r} is listed twice")
        out[name] = float(seconds)
    if not out:  # why: a shard that fell back to counting would split unlike the others, and a job could run nowhere
        raise ShardError(f"{path}: missing, or no job listed")
    return out


def assign(names: Sequence[str], n: int, weights: Mapping[str, float] | None = None) -> list[int]:
    """The shard (1..n) of each queued job, in queue order."""
    units: dict[str, list[int]] = {}
    for k, name in enumerate(names):
        units.setdefault("panels" if name.startswith(PANELS_PREFIX) else f"job {name}", []).append(k)

    def weigh(unit: str) -> float:
        return sum((weights or {}).get(names[k], 1) for k in units[unit])

    load = [0.0] * (n + 1)
    shard = [0] * len(names)
    rest = sorted((u for u in units if u != "panels"), key=lambda u: (-weigh(u), u))
    for u in (["panels"] if "panels" in units else []) + rest:
        to = 1 if u == "panels" else min(range(1, n + 1), key=lambda s: (load[s], s))
        load[to] += weigh(u)
        for k in units[u]:
            shard[k] = to
    return shard


def pick(spec: str, names: Sequence[str], count: int | None = None) -> list[int]:
    """Shard `spec`'s places in `names`. A name with a tab or a newline in it, an empty one, or a list of another
    length than `count` (check.sh's queue) is refused: the places would point at other jobs."""
    i, n = parse_spec(spec)
    if count is not None and len(names) != count:
        raise ShardError(
            f"{len(names)} job names for {count} queued jobs: a name holds a newline, or the list is short"
        )
    for k, name in enumerate(names):
        if not name or "\t" in name or "\n" in name or "\r" in name:
            raise ShardError(f"job {k}: name {name!r} is empty or holds a tab or a line break")
    return [k for k, s in enumerate(assign(names, n, read_weights(WEIGHTS))) if s == i]


def read_lines(f: Path, what: str) -> list[str]:
    try:
        got = [line for line in f.read_text(encoding="utf-8").splitlines() if line]
    except OSError as e:
        raise ShardError(f"{f}: cannot read the shard's {what} ({e})") from e
    if not got:
        raise ShardError(f"{f}: no job in the shard's {what} (its check.sh stopped before the end)")
    return got


def hold_to_plan(planned: Path, got: Sequence[str], results: Path) -> None:
    plan = read_lines(planned, "planned jobs")
    if len(set(plan)) != len(plan):
        raise ShardError(f"{planned}: a job is planned twice")
    ran = [line.rpartition("\t")[0] for line in got]
    dropped, unplanned = [n for n in plan if n not in ran], [n for n in ran if n not in plan]
    if dropped or unplanned:
        raise ShardError(
            f"{results}: planned and passed differ: no result for {dropped or 'none'}, no plan for {unplanned or 'none'}"
        )


def merge_results(out: Path, files: Sequence[Path], planned: Sequence[Path] = (), selected: Path | None = None) -> int:
    if planned and len(planned) != len(files):
        raise ShardError(f"{len(planned)} planned files for {len(files)} results files: one of each per shard")
    lines: list[str] = []
    names: set[str] = set()
    for k, f in enumerate(files):
        got = read_lines(f, "results")
        for line in got:
            name, sep, status = line.rpartition("\t")
            if not sep or not name or status not in ("passed", "failed"):
                raise ShardError(f"{f}: {line!r} is not '<name>\\t<passed|failed>' (check.sh runs every queued job)")
            if name in names:
                raise ShardError(f"{f}: job {name!r} is in two shards' results")
            names.add(name)
        if planned:
            hold_to_plan(planned[k], got, f)
        lines += got
    if selected:
        hold_to_plan(selected, lines, selected)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return len(lines)


def gh(*args: str) -> str:
    for extra in ((), ("--allow-escape-sequences",)):
        done = subprocess.run(["gh", "api", *extra, *args], capture_output=True, text=True, check=False, timeout=60)
        # why: a newer gh refuses to print a log with colour codes without the flag, and an older one does not know it
        if done.returncode == 0 or "--allow-escape-sequences" not in done.stderr:
            break
    done.check_returncode()
    return done.stdout


def shard_times(run: str) -> list[dict[str, int]]:
    pick_ids = f'.jobs[]|select((.name|test("^check shard ./{MAX_SHARDS}$")) and .conclusion=="success").id'
    ids = gh(f"repos/{{owner}}/{{repo}}/actions/runs/{run}/jobs", "--jq", pick_ids).split()
    if len(ids) != MAX_SHARDS:
        return []
    got = [{m: int(s) for m, s in GROUP.findall(gh(f"repos/{{owner}}/{{repo}}/actions/jobs/{j}/logs"))} for j in ids]
    return got if all(got) else []


def newest_weights() -> str:
    query = "repos/{owner}/{repo}/actions/workflows/check.yml/runs?status=success&per_page=60"
    used: list[str] = []
    seen: dict[str, list[int]] = {}
    for run in gh(query, "--jq", ".workflow_runs[].id").split():
        times = shard_times(run)
        if times:
            used.append(run)
            ran = Counter(name for shard in times for name in shard)
            for name, seconds in (kv for shard in times for kv in shard.items() if ran[kv[0]] == 1):
                seen.setdefault(name, []).append(seconds)
        if len(used) == 3:
            break
    if len(used) < 3:
        raise ShardError(f"only {len(used)} green four-shard runs among the newest: {WEIGHTS.name} is unchanged")
    head = (
        f"# Written by `factory/ci/shards.py weights` from runs {', '.join(used)}: each job's middle seconds, "
        f"{LISTED_SECONDS} s or more (others count 1). <job name><TAB><seconds>\n"
    )
    rows = sorted((name, round(statistics.median(got))) for name, got in seen.items() if len(got) == 3)
    listed = "".join(f"{name}\t{s}\n" for name, s in rows if s >= LISTED_SECONDS)
    if not listed:
        raise ShardError(f"no job of {LISTED_SECONDS} s or more in the three runs: {WEIGHTS.name} is unchanged")
    return head + listed


def stale_line(run: str) -> str:
    try:
        times = shard_times(run)
        listed = read_weights(WEIGHTS)
    except (ShardError, OSError, ValueError, subprocess.SubprocessError) as e:
        why = str(getattr(e, "stderr", None) or e).strip().splitlines()[-1:]
        return f"shard weights: not looked at ({type(e).__name__}: {''.join(why)})"
    if not times:
        return "shard weights: not looked at (not four passed shards with job times)"
    unnamed = sum(s for shard in times for name, s in shard.items() if s >= LISTED_SECONDS and name not in listed)
    said = f"shard weights: {unnamed} s of jobs the list does not name (stale from {STALE_SECONDS} s)"
    if unnamed < STALE_SECONDS:
        return said
    return f"::warning::{said}: {WEIGHTS.name} is stale, rewrite it with factory/ci/shards.py weights"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick")
    p.add_argument("spec")
    p.add_argument("names", type=Path)
    p.add_argument("--count", type=int, help="how many jobs check.sh queued: the names must be as many")
    r = sub.add_parser("merge-results")
    r.add_argument("out", type=Path)
    r.add_argument("--planned", type=Path, nargs="+", default=[], help="each shard's planned names, as many as FILE")
    r.add_argument("--selected", type=Path, help="the names the selection wrote, one per line: each must have a result")
    r.add_argument("files", type=Path, nargs="+")
    sub.add_parser("weights")
    sub.add_parser("stale").add_argument("run")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "weights":
            WEIGHTS.write_text(newest_weights(), encoding="utf-8")
        elif a.cmd == "stale":
            print(stale_line(a.run))
        elif a.cmd == "pick":
            names = a.names.read_text(encoding="utf-8").splitlines()  # line k is job k: none dropped
            for k in pick(a.spec, names, a.count):
                print(k)
        else:
            done = merge_results(a.out, a.files, a.planned, a.selected)
            print(f"merged {done} job results from {len(a.files)} shards into {a.out}")
    except (ShardError, OSError, subprocess.SubprocessError) as e:
        print(f"shards.py {a.cmd}: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
