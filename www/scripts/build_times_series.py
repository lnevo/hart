"""The feed's series in order, from build_times_series.csv: one row each, with its label and where its points come from."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import NamedTuple


class Series(NamedTuple):
    id: str
    source: str
    label: str
    ci_job: str  # why: the check.yml job whose times it holds
    runner: str  # why: with step, the log rows it holds one point for each; two runners are two spellings over time
    step: str
    extra: str  # why: a point's third value: the row's mode column, or the word of its detail column with this name


with Path(__file__).with_name("build_times_series.csv").open(encoding="utf-8", newline="") as _table:
    SERIES = tuple(Series(**row) for row in csv.DictReader(_table))
