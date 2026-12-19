#!/usr/bin/env hart-python
"""Split factory/check.sh's jobs across GitHub runners, and merge what the shards leave for the `check` job.

    shards.py pick I/N NAMES [--count N] the 0-based places in NAMES (one queued job name per line, in queue order)
                                         of the jobs shard I of N runs, one per line, in queue order
    shards.py merge-results OUT FILE...  join the shards' CHECK_RESULTS_TO files into OUT, one line per job
    shards.py weights LOG...             print shard_weights.tsv: each job's median seconds in `gh run view --log` files
    shards.py stale [LOG...]             warn (exit 1) when shard_weights.tsv is older than MAX_AGE_DAYS, or, given the
                                         logs of passed check runs, when a job's median seconds differ from the table's
                                         by more than DRIFT (and DRIFT_FLOOR seconds)

check.sh calls `pick` when CHECK_SHARD=I/N is set (.github/workflows/check.yml runs one shard per runner; without it
every job runs). Every shard gets the same queue, so each computes the same split and every job is on one shard:

- the panels-* jobs (the panels steps, which share the schematic cache warm-up) are one unit, always on shard 1;
- every other job is a unit of its own, weighed by its seconds in shard_weights.tsv (DEFAULT_SECONDS when it is not
  listed, a job added since), plus START_SECONDS for its process start;
- the units go, heaviest first (ties by name), to the shard with the least weight so far (ties to the lowest shard).

merge-results refuses a missing or empty shard file and a job named twice: either is a split that went wrong, never
a merge to keep. Exit 0 done, 2 a bad call or input, with the reason on stderr.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import statistics
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TypedDict

WEIGHTS = Path(__file__).resolve().with_name("shard_weights.tsv")
DEFAULT_SECONDS = 3.5  # about the mean job of the measured runs (1,901 s over 548 jobs)
START_SECONDS = 0.5  # a job's process start, and the measured seconds' rounding down
MAX_SHARDS = 3  # each runner costs about a minute of setup
PANELS_PREFIX = "panels-"
SPEC = re.compile(r"(?P<i>[1-9][0-9]*)/(?P<n>[1-9][0-9]*)")
LABEL_GROUPS = 3
LABEL_ENV = "CHECK_SHARD_LABEL"  # why: the plan job labels before any queue exists; pick checks the label against it
OWN_SECONDS = 10.0
DRIFT_SHOWN = 5
GUARDS_SUITE = "guards"  # why: check.sh's unit-guards jobs run factory/audit/tests, so their label says "audit tests"
# why: check.sh prints "--- <name> (<N>s)" as a job passes; gh's log prefixes each line with "<job>\t<step>\t<time> "
LOG_JOB = re.compile(r"^check shard [^\t]*\t[^\t]*\t\S+ --- (?P<name>.+) \((?P<secs>[0-9]+)s\)$")
LOG_FAILED = " FAILED"
GENERATED = re.compile(r"^# generated: (?P<day>\d{4}-\d{2}-\d{2})$", re.MULTILINE)
MAX_AGE_DAYS = 30
DRIFT = 0.5  # a job whose measured median is more than half off the table's
DRIFT_FLOOR = 10.0  # seconds: a smaller difference never counts (a 2 s job at 4 s is rounding)


class ShardLabel(TypedDict):  # why: one include entry of check.yml's shard matrix
    shard: int
    label: str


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
        raise ShardError(
            f"{len(names)} job names for {count} queued jobs: a name holds a newline, or the list is short"
        )
    for k, name in enumerate(names):
        if not name or "\t" in name or "\n" in name or "\r" in name:
            raise ShardError(f"job {k}: name {name!r} is empty or holds a tab or a line break")
    return [k for k, s in enumerate(assign(names, n, weights)) if s == i]


def group_of(name: str) -> str:
    if name.startswith(PANELS_PREFIX):
        return "panels"
    head = name.split(" ", 1)[0]
    if head.startswith("unit-"):
        suite = head.removeprefix("unit-")
        return f"{'audit' if suite == GUARDS_SUITE else suite} tests"
    return "static checks"


# why: every shard runs host and audit tests, so the groups one shard alone runs come first (map desc: the rule)
def labels(n: int, weights: dict[str, float], names: Sequence[str] | None = None) -> list[ShardLabel]:
    if not 1 <= n <= MAX_SHARDS:
        raise ShardError(f"labels for {n} shards: give 1 to {MAX_SHARDS}")
    names = list(weights) if names is None else list(names)
    load: list[dict[str, float]] = [{} for _ in range(n + 1)]
    for name, s in zip(names, assign(names, n, weights), strict=True):
        g = group_of(name)
        load[s][g] = load[s].get(g, 0.0) + weights.get(name, DEFAULT_SECONDS) + START_SECONDS
    out: list[ShardLabel] = []
    for i in range(1, n + 1):
        ranked = [g for g, _ in sorted(load[i].items(), key=lambda kv: (-kv[1], kv[0]))]
        alone = [
            g for g in ranked if load[i][g] >= OWN_SECONDS and not any(g in load[j] for j in range(1, n + 1) if j != i)
        ][:2]
        named = (alone + [g for g in ranked if g not in alone])[:LABEL_GROUPS]
        out.append({"shard": i, "label": ", ".join(named) or "no measured jobs"})
    return out


def label_drift(spec: str, names: Sequence[str], weights: dict[str, float], given: str) -> str | None:
    i, n = parse_spec(spec)
    real = labels(n, weights, names)[i - 1]["label"]
    if not given or given == real:
        return None
    queued = set(names)
    unlisted = [m for m in names if m not in weights]
    gone = [m for m in weights if m not in queued]
    why = []
    if unlisted:
        why.append(f"{len(unlisted)} queued jobs not in it ({', '.join(unlisted[:DRIFT_SHOWN])})")
    if gone:
        why.append(f"{len(gone)} jobs check.sh no longer queues ({', '.join(gone[:DRIFT_SHOWN])})")
    return (
        f"::warning::shard {spec} runs {real}, not the {given!r} its job name says: {WEIGHTS.name} has "
        f"{' and '.join(why) or 'other jobs than the queue'}; add or remove those rows"
    )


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
            name, sep, status = line.rpartition("\t")
            if not sep or not name or status not in ("passed", "failed"):
                raise ShardError(f"{f}: {line!r} is not '<name>\\t<passed|failed>' (check.sh runs every queued job)")
            if name in names:
                raise ShardError(f"{f}: job {name!r} is in two shards' results")
            names.add(name)
        lines += got
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    return len(lines)


def measured_weights(logs: dict[str, str]) -> dict[str, float]:
    seen: dict[str, list[int]] = {}
    for run, text in logs.items():
        got = [m for m in map(LOG_JOB.match, text.splitlines()) if m and not m["name"].endswith(LOG_FAILED)]
        if not got:
            raise ShardError(f"run {run}: no shard job time in its log (not a full check run, or not its log)")
        for m in got:
            seen.setdefault(m["name"], []).append(int(m["secs"]))
    return {name: float(round(statistics.median(secs))) for name, secs in sorted(seen.items())}


def weights_tsv(logs: dict[str, str], today: datetime.date | None = None) -> str:
    w = measured_weights(logs)
    day = (today or datetime.date.today()).isoformat()
    head = (
        f"# check.sh job seconds on 4-CPU GitHub runners: each job's median over {len(logs)} passed `check` runs "
        f"({', '.join(logs)}; {sum(w.values()):,.0f} s over {len(w)} jobs), written by `shards.py weights`.\n"
        f"# generated: {day}\n"
        "# factory/ci/shards.py balances CHECK_SHARD's shards by them; a job not listed counts DEFAULT_SECONDS. "
        "Each line: <job name><TAB><seconds>.\n"
    )
    return head + "".join(f"{name}\t{secs:g}\n" for name, secs in w.items())


def stale(logs: dict[str, str], today: datetime.date | None = None, path: Path = WEIGHTS) -> list[str]:
    """What is wrong with the table: its age, then each job whose measured median in `logs` is off by more than
    DRIFT of its listed seconds and by DRIFT_FLOOR seconds. Empty when it is current."""
    text = path.read_text(encoding="utf-8")
    problems: list[str] = []
    m = GENERATED.search(text)
    if not m:
        problems.append(f"{path.name} has no '# generated: YYYY-MM-DD' line (shards.py weights writes it)")
    else:
        age = ((today or datetime.date.today()) - datetime.date.fromisoformat(m["day"])).days
        if age > MAX_AGE_DAYS:
            problems.append(f"{path.name} was generated {m['day']}, {age} days ago (limit {MAX_AGE_DAYS})")
    if logs:
        table = read_weights(path)
        off = []
        for name, secs in measured_weights(logs).items():
            was = table.get(name, DEFAULT_SECONDS)
            if abs(secs - was) > DRIFT_FLOOR and abs(secs - was) > DRIFT * was:
                off.append((abs(secs - was), f"{name}: table {was:g} s, measured {secs:g} s"))
        problems += [line for _, line in sorted(off, reverse=True)[:DRIFT_SHOWN]]
        if off:
            problems.append(f"{len(off)} job(s) off by more than {DRIFT:.0%}; `shards.py weights LOG...` writes a new table")
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pick")
    p.add_argument("spec")
    p.add_argument("names", type=Path)
    p.add_argument("--count", type=int, help="how many jobs check.sh queued: the names must be as many")
    r = sub.add_parser("merge-results")
    r.add_argument("out", type=Path)
    r.add_argument("files", type=Path, nargs="+")
    lab = sub.add_parser("labels")
    lab.add_argument("n", type=int, nargs="?", default=MAX_SHARDS)
    wt = sub.add_parser("weights")
    wt.add_argument("logs", type=Path, nargs="+", help="gh run view <id> --log > <id>.log, of passed check runs")
    st = sub.add_parser("stale")
    st.add_argument("logs", type=Path, nargs="*", help="gh run view <id> --log files of passed check runs")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "pick":
            names = a.names.read_text(encoding="utf-8").splitlines()  # line k is job k: none dropped
            weights = read_weights()
            for k in pick(a.spec, names, weights, a.count):
                print(k)
            drift = label_drift(a.spec, names, weights, os.environ.get(LABEL_ENV, ""))
            if drift:
                print(drift, file=sys.stderr)
        elif a.cmd == "labels":
            print(json.dumps(labels(a.n, read_weights()), separators=(",", ":")))
        elif a.cmd == "weights":
            logs = {p.stem: p.read_text(encoding="utf-8", errors="replace") for p in a.logs}
            sys.stdout.write(weights_tsv(logs))
        elif a.cmd == "stale":
            found = stale({p.stem: p.read_text(encoding="utf-8", errors="replace") for p in a.logs})
            for line in found:
                print(f"shards.py stale: {line}")
            return 1 if found else 0
        else:
            print(f"merged {merge_results(a.out, a.files)} job results from {len(a.files)} shards into {a.out}")
    except (ShardError, OSError) as e:
        print(f"shards.py {a.cmd}: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
