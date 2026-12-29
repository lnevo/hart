#!/usr/bin/env python3
"""Speed profile analysis for the step runner logs (jython/step_runner.py).

Reads one or more runner logs and writes, per (loco, direction) and step, the speed over
known block lengths: a rolling median and relative standard deviation, found by replaying
the same stop rule the runner used live (liverule.py). Warm-up laps are discarded. It also
compares the two locos in the consist pairing (first loco forward against the second in
reverse, and the other way round), and reports the drift of the repeated top step.

    analyze.py LOG [LOG ...] [--route loop1|loop2] [--events-out CSV] [--lengths CSV] [--trusted timed] [--out DIR]
               [--pair "CSX 2121,CSX 2738"]
    analyze.py speed-by-step (--laps CSV | --log LOG) ... --out CSV    speed per loco and step from whole laps
                                                                       (speed_table.py)

Lengths come from jmri/layouts/hart/data/block_lengths.csv (the AnyRail plan 5.3c length, inches) and
block_lengths_measured.csv beside it (the lengths speed matching measured): a block's operating length is its
measured one where it has a row there (source `timed`), else its plan length (source `plan`). Only trusted
sources are used: --trusted defaults to timed; a plan length counts only if you pass plan.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import liverule as lr
from analyze_log import (  # noqa: F401  the log readers, re-exported as analyze.<name>
    CFG_KEYS,
    STATES,
    _LogParser,
    check_names,
    parse_pass_log,
)
from analyze_records import (  # noqa: F401  the records and errors, re-exported as analyze.<name>
    DEFAULT_ROUTE,
    AnalyzeError,
    BlockReading,
    Course,
    DistanceReplay,
    DistanceRule,
    Event,
    EventRow,
    Lengths,
    LengthsError,
    LogError,
    PassRecord,
    ProfileRow,
    ReaderSettings,
    ReplaySettings,
    RoutesError,
    RunRecord,
    RunSummary,
    StepRecord,
    UnknownRouteError,
    WindowRule,
)
from analyze_report import (  # noqa: F401  the outputs, re-exported as analyze.<name>
    EVENT_FIELDS,
    PROFILE_FIELDS,
    Comparison,
    Drift,
    Key,
    compare,
    first_by_step,
    fmt,
    latest_runs,
    pairings,
    step_label,
    top_drift,
    write_events,
    write_outputs,
)

HERE = Path(__file__).resolve().parent
DEFAULT_LENGTHS = HERE.parents[1] / "data" / "block_lengths.csv"
DEFAULT_TRUSTED = ("timed",)  # "plan" counts only when passed explicitly
MM_PER_INCH = 25.4

# The test routes: the lower level blocks in running order, each by its device ID (devices_generated.csv's id column,
# hartlib.layout.device_ids), so a rename in devices_field.csv changes no line here. Only the order is
# typed here. build_routes.py (--check in factory/check.sh) gives each block its name from the name store
# (hartlib.layout.devices.user_names) and its sensor from tables.xml, and writes both into routes.json, so this file needs
# neither hartlib nor tables.xml: the Pi's speed-match live publisher imports it. An ID the device master no longer
# has stops build_routes.py. loop1 is the 2026-11-08 loop, east from East Ext (block:5B-7A); loop2 runs through
# Scale, Barn and Track S-R and starts at Switch 5. A job, its log (the CFG line) and the analysis all name the route.
ROUTE_BLOCKS = {
    "loop1": [
        "block:5B-7A",
        "os:7:A-5B",
        "block:7B-33C",
        "os:33",
        "block:33A-35A",
        "os:35:A-33A",
        "os:37",
        "block:37C-39C#1",
        "block:37C-39C#2",
        "os:39",
        "os:35:A-39A",
        "block:23B-35B",
        "os:23:A-1A",
        "block:1A-23A#1+1A-23A#2",
        "os:1",
        "block:1C-5A",
        "os:5",
    ],
    "loop2": [
        "os:5",
        "block:5C-7B",
        "os:7:A-13C",
        "block:7A-13C",
        "os:13",
        "os:15",
        "block:15B-23B",
        "os:23:A-31B",
        "os:31",
        "os:33",
        "block:33A-35A",
        "os:35:A-33A",
        "os:37",
        "block:37C-39C#1",
        "block:37C-39C#2",
        "os:39",
        "os:35:A-39A",
        "block:23B-35B",
        "os:23:A-1A",
        "block:1A-23A#1+1A-23A#2",
        "os:1",
        "block:1C-5A",
    ],
}
# The warm-up lap counter counts REF (the route's first sensor) lit again after MID, the sensor
# of a block about half way round the route (OS Switch 23a on loop1, Track K-2 on loop2), by its ID.
ROUTE_MID_BLOCK = {"loop1": "os:23:A-1A", "loop2": "block:37C-39C#1"}


ROUTES_JSON = HERE / "routes.json"


def load_routes(
    path: Path = ROUTES_JSON,
    order: Mapping[str, Sequence[str]] = ROUTE_BLOCKS,
    mid: Mapping[str, str] = ROUTE_MID_BLOCK,
) -> tuple[dict[str, list[tuple[str, str]]], dict[str, str]]:
    """(ROUTES, ROUTE_MID) from routes.json: {route: [(block sensor, block name)]}, {route: sensor}.

    RoutesError when the file cannot be read or its block IDs (its `ids`, one per pair) or mid blocks are not the
    ones typed here (rebuild it)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise RoutesError("cannot read %s (%s); run speedmatch/build_routes.py" % (path, e)) from e
    try:
        routes = {r: [(str(pair[0]), str(pair[1])) for pair in pairs] for r, pairs in data["routes"].items()}
        mids = dict(data["mid"])
    except (KeyError, TypeError, AttributeError, IndexError) as e:
        raise RoutesError(
            "%s has no routes or mid in the expected shape (%r); run speedmatch/build_routes.py" % (path, e)
        ) from e
    ids = data.get("ids", {})
    stale = sorted(
        r
        for r in set(order) | set(routes)
        if list(ids.get(r, [])) != list(order.get(r, [])) or len(routes.get(r, [])) != len(order.get(r, []))
    )
    by_block = {r: dict(zip(ids[r], (s for s, _ in pairs))) for r, pairs in routes.items() if r not in stale}
    stale += sorted(r for r, b in mid.items() if r not in stale and mids.get(r) != by_block.get(r, {}).get(b))
    if stale:
        raise RoutesError(
            "%s does not match ROUTE_BLOCKS / ROUTE_MID_BLOCK for %s; run "
            "speedmatch/build_routes.py" % (path, ", ".join(stale))
        )
    return routes, mids


def block_ids(path: Path = ROUTES_JSON) -> dict[str, str]:
    """{block name: block ID} of every block on the routes (routes.json's pairs and their `ids`)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {
        name: ident
        for r, pairs in data["routes"].items()
        for (_sensor, name), ident in zip(pairs, data.get("ids", {}).get(r, []))
    }


ROUTES, ROUTE_MID = load_routes()
BLOCK_IDS = block_ids()
LOOP, LOOP2 = ROUTES["loop1"], ROUTES["loop2"]
ORDER = [s for s, _ in LOOP]  # loop1 aliases: LOOP and ORDER
DEFAULT_READER, DEFAULT_REPLAY = ReaderSettings(), ReplaySettings()

# Switch positions the owner sets by hand before a run (nothing here is ever sent to JMRI):
# (switch number, "closed" or "thrown"), checked against the legs of data/switches.csv by the tests.
ROUTE_LINEUP = {
    "loop1": [
        (5, "closed"),
        (7, "closed"),
        (33, "thrown"),
        (35, "closed"),
        (37, "thrown"),
        (39, "thrown"),
        (23, "closed"),
        (1, "thrown"),
    ],
    "loop2": [
        (5, "thrown"),
        (7, "closed"),
        (13, "closed"),
        (15, "closed"),
        (23, "closed"),
        (31, "closed"),
        (33, "closed"),
        (35, "closed"),
        (37, "thrown"),
        (39, "thrown"),
        (1, "thrown"),
    ],
}


def route_loop(route: str) -> list[tuple[str, str]]:
    """The (sensor, block name) list of a route; UnknownRouteError for a route routes.json does not have."""
    if route not in ROUTES:
        raise UnknownRouteError("unknown route %r: give one of %s" % (route, ", ".join(sorted(ROUTES))))
    return ROUTES[route]


def route_mid(route: str) -> str:
    """The sensor of the route's mid block (the warm-up lap counter's MID)."""
    mid = ROUTE_MID[route]
    if mid not in route_order(route):
        raise RoutesError(
            "routes.json: mid sensor %s of %s is not on the route; run speedmatch/build_routes.py" % (mid, route)
        )
    return mid


def route_order(route: str) -> list[str]:
    """The sensors of a route in running order."""
    return [s for s, _ in route_loop(route)]


def measured_path(path: str | Path) -> Path:
    """The measured file beside a plan file: block_lengths.csv -> block_lengths_measured.csv
    (hartlib.layout.block_lengths.measured_path)."""
    path = Path(path)
    return path.with_name(path.stem + "_measured.csv")


def _id_rows(path: str | Path, need: Iterable[str]) -> dict[str, dict[str, str]]:
    """The rows of a lengths file by id; LengthsError when a needed column is missing."""
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        missing = set(need) - set(reader.fieldnames or [])
        if missing:
            raise LengthsError(f"{path}: no column {', '.join(sorted(missing))}")
        return {r["id"]: r for r in reader}


def load_lengths(
    path: str | Path = DEFAULT_LENGTHS,
    trusted: Iterable[str] = DEFAULT_TRUSTED,
    loop: Iterable[tuple[str, str]] = LOOP,
    measured: str | Path | None = None,
) -> dict[str, float | None]:
    """dict sensor -> length in mm, None where the block has no row or its source is not trusted.

    The operating length (hartlib.layout.block_lengths.operating_lengths): a block with a row in the measured file
    (`measured`, default the one beside `path`) has source `timed` and its measured_in, any other its plan_in from
    `path` and source `plan`. Stops on a file without the id and length columns. A block is found by its ID, which
    routes.json gives each block of the loop (BLOCK_IDS). Read here with the standard library, not through hartlib:
    the Pi's live publisher runs this with copies of both files and no hartlib (tools/hosts/deploy/stage.sh), so
    factory/audit/check_data_readers.py lists this script by name; tools/hartlib/src/hartlib/layout/tests/test_block_lengths.py holds its
    answer to hartlib's."""
    trusted = tuple(trusted)
    plan = _id_rows(path, ("id", "plan_in"))
    timed = _id_rows(measured or measured_path(path), ("id", "measured_in"))
    out: dict[str, float | None] = {}
    for sensor, name in loop:
        ident = BLOCK_IDS.get(name)
        if ident is None:
            source, inches = "", ""
        elif ident in timed:
            source, inches = "timed", timed[ident]["measured_in"]
        elif ident in plan:
            source, inches = "plan", plan[ident]["plan_in"]
        else:
            source, inches = "", ""
        out[sensor] = float(inches) * MM_PER_INCH if source and source in trusted else None
    return out


def parse_log(
    lines: Sequence[str], loco: str | None = None, direction: str | None = None, source: str = ""
) -> list[RunRecord]:
    """Split runner log lines into runs (RunRecord, its steps StepRecord).
    Every RUN line starts a new run (the same loco and direction twice stay two runs);
    complete is True when the runner logged "STOP all steps complete".

    Warm-up events (between WARMUP and the first STEP) are dropped. A log without a RUN
    line (older logs) needs loco and direction given."""
    check_names(lines, source)
    parser = _LogParser(loco, direction, source)
    for line in lines:
        parser.line(line)
    for run in parser.runs:
        check_route_sensors(parser.sensed.get(id(run), set()), str(run["cfg"].get("route", DEFAULT_ROUTE)), source)
    return parser.runs


def check_route_sensors(names: Iterable[str], route: str, source: str = "") -> None:
    """LogError for a sensor the route does not have: a log recorded before a block or sensor rename
    (its blocks would not match and laps would come out short), or a log of another route."""
    if route not in ROUTES:
        return  # route_loop() names the unknown route when the run is analysed
    known = {s for s, _ in ROUTES[route]}
    stray = sorted(set(names) - known)
    if stray:
        raise LogError(
            "%s logs sensor(s) not on route %s: %s. If a block or sensor was renamed, "
            "convert the log first (as speedmatch/rename_extension_tracks.py does for the "
            "extension tracks)" % (source or "a log", route, ", ".join(stray))
        )


def step_readings(
    events: Iterable[Event],
    step: int,
    lengths: Lengths,
    order: Sequence[str] = ORDER,
    reader: ReaderSettings = DEFAULT_READER,
) -> list[tuple[float, float, float, int]]:
    """Readings for one step, taken the way the runner took them live.

    Each is liverule.SpanReader's tuple (mm_per_s, seconds, mm, blocks); liverule runs in Jython too."""
    span = lr.SpanReader(order, lengths, reader.settle)
    span.restart(lr.span_for_step(step, reader.low_max, reader.high_span))
    out = []
    for t, sensor in events:
        r = span.feed(t, sensor)
        if r is not None:
            out.append(r)
    return out


def replay_distance(
    events: Iterable[Event], order: Sequence[str], lengths: Lengths, rule: DistanceRule
) -> DistanceReplay:
    """Distance mode, replayed as the runner took it: events are the ACTIVE events from the
    MEASURE one on."""
    reader = lr.SpanReader(order, lengths, 0, True)
    reader.restart(1)
    step = lr.DistanceStep(rule.target_mm, rule.min_blocks, rule.max_s, rule.rel)
    blocks: list[BlockReading] = []
    t0: float | None = None
    for t, sensor in events:
        if t0 is None:
            t0 = t
        done, why = step.check(t - t0)  # the clock may run out between two events
        if done and why in ("max", "timed"):
            return DistanceReplay(blocks, why, step.relsd, step.extra)
        b = reader.feed(t, sensor)
        if b is not None:
            blocks.append(BlockReading(b[4], b[2], b[1]))
            step.add(b[2], b[1])
            done, why = step.check(t - t0)
            if done:
                return DistanceReplay(blocks, why, step.relsd, step.extra)
    return DistanceReplay(blocks, "", step.relsd, step.extra)


def travel(events: Sequence[tuple[float, str]], order: Sequence[str] = ORDER) -> str:
    """'east' (the order of LOOP) or 'west', from the order the sensors lit; '' if unclear."""
    up = down = 0
    for (_, a), (_, b) in zip(events, events[1:]):
        if a in order and b in order:
            d = (order.index(b) - order.index(a)) % len(order)
            up += d == 1
            down += d == len(order) - 1
    return "east" if up > down else "west" if down > up else ""


def _window_row(run: RunRecord, s: StepRecord, n: int, course: Course, rule: WindowRule) -> ProfileRow:
    """One step of a time-window run: the readings replayed through the runner's stop rule."""
    rd = step_readings(s["events"], s["step"], course.lengths, course.order, rule.reader)
    speeds = [r[0] for r in rd]
    used, reason, median, rel_sd = 0, "no readings", None, None
    if speeds:
        used, why, win = lr.replay(speeds, rule.k, rule.rel, rule.max_n)
        reason, median = why or "open", lr.median(win)
        rel_sd = lr.rel_stdev(win) if len(win) > 1 else None
    return {
        "loco": run["loco"],
        "direction": run["direction"],
        "step": s["step"],
        "occurrence": s["occurrence"],
        "travel": travel(s["events"], course.order),
        "n": len(speeds),
        "blocks": rd[-1][3] if rd else 0,
        "run": n,
        "used": used,
        "reason": reason,
        "median": median,
        "rel_sd": rel_sd,
        "settled": reason == "settled",
    }


def _distance_rule(logged: Mapping[str, int | float | str | None], rel: float) -> DistanceRule:
    """A value that is None or 0 takes liverule's default."""
    return DistanceRule(
        float(logged.get("target_mm") or lr.DIST_TARGET_MM),
        int(logged.get("min_blocks") or lr.DIST_MIN_BLOCKS),
        float(logged.get("max_s") or lr.DIST_MAX_S),
        rel,
    )


def _run_rows(
    run: RunRecord, n: int, course: Course, p: dict[str, int | float | str], use_logged: bool
) -> list[ProfileRow]:
    """The rows of one run; p is the stop-rule settings with route already taken out, and what is left of it
    after the stop rule and the distance settings are the SpanReader settings (settle, low_max, high_span)."""
    k_, rel_, max_ = int(p.pop("k")), float(p.pop("rel")), int(p.pop("max_n"))
    logged = {name: p.pop(name, None) for name in ("mode", "target_mm", "min_blocks", "max_s")}
    if (run.get("cfg") or {}).get("mode") == "distance":  # the log's own mode, whatever use_logged says
        rule = _distance_rule(logged, rel_) if use_logged else _distance_rule({}, lr.DIST_REL)
        return [distance_row(run, s, n, course, rule) for s in run["steps"]]
    window = WindowRule(k_, rel_, max_, ReaderSettings(**{name: int(v) for name, v in p.items()}))
    return [_window_row(run, s, n, course, window) for s in run["steps"]]


def summarize_runs(
    runs: Iterable[RunRecord],
    lengths: Lengths,
    settings: ReplaySettings = DEFAULT_REPLAY,
    route_lengths: Mapping[str, Lengths] | None = None,
) -> list[RunSummary]:
    """One entry per run, oldest first by the time in the log (the RUN line, else the first
    STEP line; equal or missing times keep input order), so the highest run number is the
    latest run whatever order the logs were given in.

    A run's own CFG line (stop rule settings) and LENGTHS line (the lengths the job was built
    with) are replayed as the runner had them; settings and lengths are used only for logs that lack
    them. use_logged=False ignores both; csv_lengths=True swaps only the lengths for the ones
    given (the logged stop-rule settings still apply). Each run is replayed over the route its
    CFG line names (settings.route for logs that do not); route_lengths (route -> lengths) gives
    csv_lengths a set per route."""
    out: list[RunSummary] = []
    runs = sorted(runs, key=lambda r: r.get("t0") or 0.0)  # stable
    for n, run in enumerate(runs, start=1):
        p: dict[str, int | float | str] = dict(zip(("k", "rel", "max_n", "route"), settings[:4]))
        if settings.use_logged:
            p.update(run.get("cfg") or {})
        route = str(p.pop("route"))
        try:
            order = route_order(route)
        except UnknownRouteError as e:
            print(
                "warning: run of %s %s in %s skipped: %s" % (run["loco"], run["direction"], run.get("log") or "log", e),
                file=sys.stderr,
            )
            continue
        run_lengths: Lengths = (route_lengths or {}).get(route, lengths)
        if settings.use_logged and not settings.csv_lengths:
            run_lengths = run.get("lengths") or run_lengths
        out.append(
            {
                "run": n,
                "loco": run["loco"],
                "direction": run["direction"],
                "route": route,
                "log": run.get("log", ""),
                "complete": bool(run.get("complete")),
                "rows": _run_rows(run, n, Course(order, run_lengths), p, settings.use_logged),
            }
        )
    return out


def distance_row(run: RunRecord, s: StepRecord, n: int, course: Course, rule: DistanceRule) -> ProfileRow:
    """One profile row for a distance-mode step: speed = sum(mm) / sum(s) over the whole blocks."""
    blocks, why, relsd, _ = replay_distance(s["events"], course.order, course.lengths, rule)
    cnt, mm, secs, v, rsd = lr.aggregate([(b.mm, b.s) for b in blocks])
    reason = why or s.get("done_reason") or ("open" if s["events"] else "no readings")
    return {
        "loco": run["loco"],
        "direction": run["direction"],
        "step": s["step"],
        "occurrence": s["occurrence"],
        "travel": travel(s["events"], course.order),
        "n": cnt,
        "blocks": 1,
        "run": n,
        "used": cnt,
        "reason": reason,
        "median": v if cnt else None,
        "rel_sd": rsd if cnt > 1 else None,
        "settled": lr.is_valid_reason(reason) and cnt > 0,
    }


def block_events(runs: Iterable[RunRecord], route: str = DEFAULT_ROUTE) -> list[EventRow]:
    """Rows in the shape of docs/jmri/speedmatching/profile-2026-11-08/block_events.csv, for
    infer_block_lengths.py. A block's transit is the time from its sensor lighting to the next
    sensor of the route lighting (the next one in the direction the loco ran, found from the
    order the sensors lit). A lap is one pass of the route's sensors, counted from its first
    sensor; per step, the run's own logged settle count of events after the step change and
    everything before the first sensor are dropped, and a block whose next sensor is not the
    expected one (a missed or doubled event) gets no row. A run's own CFG route wins over the
    route argument; a run with no rows is reported on stderr."""
    rows: list[EventRow] = []
    for run in runs:
        cfg = run.get("cfg") or {}
        try:
            order = route_order(str(cfg.get("route", route)))
        except UnknownRouteError as e:
            print("warning: events of a run in %s skipped: %s" % (run.get("log") or "log", e), file=sys.stderr)
            continue
        settle = 0 if cfg.get("mode") == "distance" else int(cfg.get("settle", lr.SETTLE_EVENTS))
        first = order[0]
        before = len(rows)
        for s in run["steps"]:
            ev = [(t, n) for t, n in s["events"][settle:] if n in order]
            step = 1 if travel(ev, order) != "west" else -1
            lap, started = -1, False
            for (t, n), (t2, n2) in zip(ev, ev[1:]):
                if n == first:
                    lap += 1
                    started = True
                if not started:
                    continue
                if n2 != order[(order.index(n) + step) % len(order)]:
                    continue
                dt = t2 - t
                mm = (run.get("lengths") or {}).get(n)
                rows.append(
                    {
                        "loco": run["loco"],
                        "log": run.get("log", ""),
                        "step": s["step"],
                        "lap_index": lap,
                        "block": n[3:],
                        "block_len_mm": "" if mm is None else round(mm, 1),
                        "entry_epoch": "%.3f" % t,
                        "next_entry_epoch": "%.3f" % t2,
                        "transit_s": round(dt, 2),
                        "mm_per_s": "" if mm is None or dt <= 0 else round(mm / dt, 1),
                    }
                )
        if len(rows) == before:
            print(
                "warning: no block events from the run of %s %s in %s (no complete pass of %s)"
                % (run["loco"], run["direction"], run.get("log") or "log", order[0]),
                file=sys.stderr,
            )
    return rows


def summarize(
    runs: Iterable[RunRecord], lengths: Lengths, settings: ReplaySettings = DEFAULT_REPLAY
) -> dict[tuple[str, str], list[ProfileRow]]:
    """dict (loco, direction) -> rows of the latest complete run of that loco and direction, with
    summarize_runs's settings. Runs are never merged; summarize_runs keeps all of them."""
    return latest_runs(summarize_runs(runs, lengths, settings))


def main(argv: Sequence[str] | None = None) -> None:
    """The CLI; an AnalyzeError stops with its message (exit status 1)."""
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        if args[:1] == ["speed-by-step"]:
            # imported here, not at the top: the Pi's publisher imports this module and the bundle does not ship
            # speed_table.py (tools/hosts/deploy/stage.sh)
            try:
                import speed_table
            except ImportError as e:
                raise AnalyzeError("speed-by-step runs on the Mac: speed_table.py is not in this bundle") from e
            speed_table.main(args[1:])
        else:
            _main(args)
    except AnalyzeError as e:
        raise SystemExit(str(e)) from e


def _arg_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("logs", nargs="+")
    ap.add_argument(
        "--lengths",
        default=str(DEFAULT_LENGTHS),
        help="the plan lengths file; its measured file is read beside it (measured_path)",
    )
    ap.add_argument(
        "--trusted",
        default=",".join(DEFAULT_TRUSTED),
        help="length sources that count as trusted (timed: block_lengths_measured.csv, plan: "
        "block_lengths.csv); default timed, add plan only on purpose",
    )
    ap.add_argument("--out", default=".")
    ap.add_argument(
        "--pair", default="CSX 2121,CSX 2738", help="the consist pair: leader,follower (follower runs reversed)"
    )
    ap.add_argument("--loco", help="for logs without a RUN line")
    ap.add_argument("--direction", help="for logs without a RUN line")
    ap.add_argument(
        "--route",
        default=DEFAULT_ROUTE,
        choices=sorted(ROUTES),
        help="route for logs whose CFG line does not name one (a logged route wins)",
    )
    ap.add_argument(
        "--events-out", help="also write block_events-style rows (for infer_block_lengths.py --events) to this CSV"
    )
    ap.add_argument(
        "--csv-lengths",
        action="store_true",
        help="use the lengths from --lengths, not the ones logged by the runner (the logged\n                         stop-rule settings still apply)",
    )
    ap.add_argument("--k", type=int, default=lr.STOP_K)
    ap.add_argument("--rel", type=float, default=lr.STOP_REL)
    ap.add_argument("--max", type=int, default=lr.MAX_READINGS, dest="max_n")
    return ap


def _main(argv: Sequence[str] | None) -> None:
    a = _arg_parser().parse_args(argv)
    trusted = tuple(a.trusted.split(","))
    route_lengths = {r: load_lengths(a.lengths, trusted, loop) for r, loop in ROUTES.items()}
    lengths = route_lengths[a.route]
    n_ok = sum(v is not None for v in lengths.values())
    print("trusted block lengths: %d of %d %s blocks" % (n_ok, len(lengths), a.route))
    runs = []
    for p in a.logs:
        runs += parse_log(Path(p).read_text().splitlines(), a.loco, a.direction, Path(p).name)
    settings = ReplaySettings(a.k, a.rel, a.max_n, a.route, csv_lengths=a.csv_lengths)
    summaries = summarize_runs(runs, lengths, settings, route_lengths)
    result = latest_runs(summaries)
    pair = tuple(a.pair.split(",")) if a.pair else None
    write_outputs(result, pair, a.out, summaries)
    if a.events_out:
        rows = block_events(runs, a.route)
        write_events(rows, a.events_out)
        print("wrote %d block events to %s" % (len(rows), a.events_out))
    for key, rows in sorted(result.items()):
        d = top_drift(rows)
        print(
            "%s %s: %d steps%s"
            % (key[0], key[1], len(rows), "" if not d else ", step %d drift %+.1f%%" % (d["step"], d["drift_pct"]))
        )
    print("wrote profile.csv, drift.csv%s in %s" % (", compare.csv" if pair else "", a.out))


if __name__ == "__main__":
    main()
