#!/usr/bin/env hart-python
"""The golden gate's per-step series of the build-times feed: lane T6a of wiki/projects/timings.md."""

from __future__ import annotations

import csv
from pathlib import Path

# why: factory/pipeline/snapshot_golden.py record_steps writes a `golden <step>` row for each project step a golden
# why: build ran (make ready's gate, base and head, and the warm build after a landing); a reused step writes none.
# why: build_times_golden.csv lists snapshot_outputs.py's built-in steps and golden.toml's [[step]] names, in build
# why: order, with their words for the label; test_build_times_golden.py checks it against golden.toml
with Path(__file__).with_name("build_times_golden.csv").open(encoding="utf-8", newline="") as _table:
    GOLDEN_STEPS = tuple((r["step"], r["words"]) for r in csv.DictReader(_table))
RUNNER = "golden"


def series_id(step: str) -> str:
    return f"golden-step-{step}"


# why: rows in build_times_feed.FLOW_ROWS' shape: (series id, group, step, the extra value); no extra word, as every
# why: row's mode is "built"
ROWS = tuple((series_id(step), RUNNER, step, "") for step, _words in GOLDEN_STEPS)
LABELS = {
    series_id(step): f"Golden gate build, {words} step (each build of a base or head)" for step, words in GOLDEN_STEPS
}
