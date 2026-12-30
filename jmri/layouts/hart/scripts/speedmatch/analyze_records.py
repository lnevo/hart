"""The records and errors of analyze.py: a runner log's runs and steps, the profile rows, passes and block events.

The records are TypedDicts: parse_log fills a run while it reads the log, the rows are written to CSV by key, and
infer_block_lengths.py reads the passes by key. Positional tuples are NamedTuples. Standard library only: the Pi's
speed-match publisher imports analyze.py, and this file ships with it (tools/hosts/deploy/stage.sh), as liverule.py does.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Literal, NamedTuple, TypedDict

import liverule as lr

DEFAULT_ROUTE = "loop1"


class AnalyzeError(ValueError):
    """A log, routes.json or a lengths file this module cannot use as given; main() prints it and exits 1."""


class RoutesError(AnalyzeError):
    """routes.json is unreadable or not in the shape build_routes.py writes (rebuild it)."""


class UnknownRouteError(AnalyzeError):
    """A route name that routes.json does not have."""


class LengthsError(AnalyzeError):
    """A block lengths file without the columns load_lengths reads."""


class LogError(AnalyzeError):
    """A runner log that cannot be replayed: old block names, a sensor off its route, or no RUN line."""


class RouteStep(NamedTuple):
    """One switch on a route (routes.json steps): its number, the plan leg the route leaves by, the position the
    route needs, its OS sensor, and its fit (route_blocks.columns.csv)."""

    switch: int
    leave: Literal["points", "straight", "diverging"]
    set: Literal["closed", "thrown"]
    sensor: str
    fit: Literal["", "pinned", "located"]


class Routes(NamedTuple):
    """routes.json: each route's (block sensor, block name) pairs, its mid block's sensor and its switches from its
    start switch, every block's ID by name, and the sensors on no route that a runner takes only as guards."""

    pairs: dict[str, list[tuple[str, str]]]
    mid: dict[str, str]
    steps: dict[str, list[RouteStep]]
    ids: dict[str, str]
    guard_only: tuple[str, ...]


class PassStretch(NamedTuple):
    """The switches a timed pass places on a route: the pinned OS sensors before and after them, and theirs."""

    before: str
    targets: tuple[str, ...]
    after: str


class Event(NamedTuple):
    """A sensor went ACTIVE at epoch t."""

    t: float
    sensor: str


class _Step(TypedDict):
    step: int
    occurrence: int  # 1 for the first time the step runs in its run, 2 for its repeat
    events: list[Event]


class StepRecord(_Step, total=False):
    """One STEP of a run. measuring (distance mode only): events count from MEASURE to FREEZE or STEPDONE."""

    measuring: bool
    done_reason: str


class RunRecord(TypedDict):
    """One RUN of a log (parse_log). cfg holds the CFG line's settings by their CFG_KEYS names; lengths is the
    LENGTHS line (sensor -> mm), None in logs without one; complete is the runner's "STOP all steps complete"."""

    loco: str
    direction: str
    steps: list[StepRecord]
    cfg: dict[str, int | float | str]
    lengths: dict[str, float | None] | None
    log: str
    complete: bool
    t0: float


class ProfileRow(TypedDict):
    """One step of a run, as profile.csv writes it: median and rel_sd are None without readings."""

    loco: str
    direction: str
    step: int
    occurrence: int
    travel: str
    n: int
    blocks: int
    run: int
    used: int
    reason: str
    median: float | None
    rel_sd: float | None
    settled: bool


class RunSummary(TypedDict):
    """One run of summarize_runs: its number (oldest first) and its rows."""

    run: int
    loco: str
    direction: str
    route: str
    log: str
    complete: bool
    rows: list[ProfileRow]


class PassRecord(TypedDict):
    """One PASS of a pass-job log (parse_pass_log)."""

    loco: str
    direction: str
    step: int
    frm: str
    to: str
    path: list[str]
    events: list[Event]
    reason: str
    log: str


class BlockReading(NamedTuple):
    """One whole block of a distance-mode step, as the BLOCK line has it."""

    sensor: str
    mm: float
    s: float


class DistanceReplay(NamedTuple):
    """replay_distance's answer: reason is 'settled', 'timed', 'max' or '' (the data ended first)."""

    blocks: list[BlockReading]
    reason: str
    relsd: float | None
    extra: object  # liverule.DistanceStep.extra, passed through unread


class EventRow(TypedDict):
    """One block transit (block_events); a length or speed the run does not have is ''."""

    loco: str
    log: str
    step: int
    lap_index: int
    block: str
    block_len_mm: float | str
    entry_epoch: str
    next_entry_epoch: str
    transit_s: float
    mm_per_s: float | str


Lengths = Mapping[str, "float | None"]  # sensor -> block length in mm, None where no trusted length


class Course(NamedTuple):
    order: Sequence[str]
    lengths: Lengths


class ReaderSettings(NamedTuple):
    settle: int = lr.SETTLE_EVENTS
    low_max: int = lr.LOW_MAX
    high_span: int = lr.HIGH_SPAN


class WindowRule(NamedTuple):
    k: int
    rel: float
    max_n: int
    reader: ReaderSettings


class DistanceRule(NamedTuple):
    target_mm: float
    min_blocks: int
    max_s: float
    rel: float


class ReplaySettings(NamedTuple):
    k: int = lr.STOP_K
    rel: float = lr.STOP_REL
    max_n: int = lr.MAX_READINGS
    route: str = DEFAULT_ROUTE
    use_logged: bool = True
    csv_lengths: bool = False
