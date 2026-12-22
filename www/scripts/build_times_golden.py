#!/usr/bin/env hart-python
"""The golden gate's per-step series of the build-times feed: lane T6a of wiki/projects/timings.md."""

from __future__ import annotations

# why: factory/pipeline/snapshot_golden.py record_steps writes a `golden <step>` row for each project step a golden
# why: build ran (make ready's gate, base and head, and the warm build after a landing); a reused step writes none.
# why: The steps are snapshot_outputs.py's built-in ones and golden.toml's [[step]] names, in build order, with their
# why: words for the label; test_build_times_golden.py checks the list against golden.toml
GOLDEN_STEPS = (
    ("publications", "publications"),
    ("site-data", "site data"),
    ("site", "the full site"),
    ("wiring-deck", "wiring deck"),
    ("lcos-signal-plan", "LCOS signal plan"),
    ("card-template", "card template"),
)
RUNNER = "golden"


def series_id(step: str) -> str:
    return f"golden-step-{step}"


# why: rows in build_times_feed.FLOW_ROWS' shape: (series id, group, step, the extra value); no extra word, as every
# why: row's mode is "built"
ROWS = tuple((series_id(step), RUNNER, step, "") for step, _words in GOLDEN_STEPS)
LABELS = {
    series_id(step): f"Golden gate build, {words} step (each build of a base or head)" for step, words in GOLDEN_STEPS
}
