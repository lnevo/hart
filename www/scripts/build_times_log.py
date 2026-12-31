"""The step-timings log, read once: each line as a Row, and the rows of one run put together."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import NamedTuple

from build_times_util import number

HOSTS = ("mac", "windows", "cloud")
PANELS_FIRST = ("permanent-numbers", "hands")  # why: hands was the first step until 2026-12-30
PANELS_MIN_STEPS = 15
STAMP = re.compile(r"\d{4}-\d\d-\d\dT")
COLUMNS = 12


class Row(NamedTuple):
    # why: the log's columns in order; a line from before a column was added has "" there
    stamp: str
    runner: str
    step: str
    secs: str
    result: str
    mode: str
    place: str
    via: str
    tests: str
    load: str
    words: dict[str, str]
    cpu: str

    @classmethod
    def of(cls, cols: list[str]) -> Row:
        *front, detail, cpu = (cols + [""] * COLUMNS)[:COLUMNS]
        return cls(*front, dict(word.split("=", 1) for word in detail.split() if "=" in word), cpu)  # type: ignore[arg-type]

    @property
    def ok(self) -> bool:
        return self.result == "ok"

    @property
    def seconds(self) -> int:
        return int(float(self.secs or 0))

    @property
    def cache(self) -> str:
        return "cold" if self.mode == "cold" else "warm"

    def count(self, word: str) -> int | None:
        text = self.words.get(word, "")
        return int(text) if text.isdigit() else None


Log = Mapping[str, list[Row]]


def log_rows(path: Path | None) -> list[Row]:
    if path is None or not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    split = (line.split("\t") for line in lines if STAMP.match(line))
    return [Row.of(cols) for cols in split if len(cols) >= 5]


def by_runner(rows: Iterable[Row]) -> Log:
    found: Log = defaultdict(list)
    for row in rows:
        found[row.runner].append(row)
    return found


def ready_runs(rows: list[Row]) -> list[list[Row]]:
    # why: a run is the rows from one "start" on in one worktree; every worktree counts, not only workflow ones
    runs: list[list[Row]] = []
    open_run: dict[str, list[Row]] = {}
    for row in rows:
        if row.runner != "ready" or not row.place:
            continue
        if row.step == "start" or row.place not in open_run:
            open_run[row.place] = []
            runs.append(open_run[row.place])
        open_run[row.place].append(row)
    return runs


def panels_runs(rows: list[Row]) -> list[tuple[str, str, list[Row]]]:
    # why: one make panels run is the rows from its first step (PANELS_FIRST) on; only a whole run (all steps ok) is one: (mode, time of its last row, rows)
    new, old = PANELS_FIRST
    runs: list[list[Row]] = []
    for row in rows:
        if row.runner != "panels":
            continue
        if not runs or row.step == new or (row.step == old and runs[-1][-1].step != new):
            runs.append([])
        runs[-1].append(row)
    return [
        (run[0].cache, run[-1].stamp, run)
        for run in runs
        if len(run) >= PANELS_MIN_STEPS and all(row.ok for row in run)
    ]


def cpu_sum(rows: Iterable[Row]) -> float | None:
    # why: a run counts only when every step has the column
    spent = [number(row.cpu) for row in rows]
    known = [v for v in spent if v is not None]
    return round(sum(known), 1) if known and len(known) == len(spent) else None


def host_index(rows: list[Row]) -> dict[str, str]:
    # why: the host of a row by its time, from the host= word of its detail column; a row with no such word, a word that is not a host, or a time two hosts wrote in the same second, is left out (never guessed)
    seen: dict[str, str | None] = {}
    for row in rows:
        word = row.words.get("host", "")
        if word in HOSTS:
            seen[row.stamp] = word if seen.get(row.stamp, word) == word else None
    return {t: h for t, h in seen.items() if h}
