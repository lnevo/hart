#!/usr/bin/env hart-python
"""The speed-match test routes on the AnyRail plan (ADR-026): each route's length and where its pinned turnouts
sit along it, read from the plan file with the schematic-maps plugin's plan reader.

    python3 jmri/layouts/hart/scripts/plan_routes.py [PLAN.any]     # print both routes' values

infer_block_lengths.py scales its timed lap shares to a route's length and pins the timed positions to its turnouts.
A route is walked from Switch 5's points: at each turnout it leaves by the leg ROUTE_STEPS names, and the plan's
joins decide which turnout comes next. The length adds each turnout's route through it (the straight distance
between its points end and the leg the route uses) and the flex track between turnouts (the reader's runs). A
pinned turnout sits at the centre of its route through it, in mm from Switch 5's points, rounded to the mm.

A plan turnout's switch number comes from the lower level's relabel edit of plan_overrides.json, by its position in the
committed plan graph, whose T numbers (a part's place in the file) are the plan file's. The walk stops with
PlanRouteError when a turnout is not the switch ROUTE_STEPS expects, when a leg it names is the one the route came
in on, when the route reaches a track end, or when it does not close at Switch 5's points.

The plan file is the owner's and never committed: PLAN (plan_lengths.PLAN; ANYRAIL_PLAN overrides it).
"""

from __future__ import annotations

import argparse
import functools
import math
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Literal, NamedTuple

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402
from hartlib.layout import railroad_facts  # noqa: E402
from hartlib.core import paths  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/speedmatch")
import analyze  # noqa: E402  the routes' switches (speedmatch/routes.json)

SCHEMATIC_TOOLS = paths.REPO_ROOT / "jmri/build/schematic"
MM_PER_CM = 10.0

Leg = Literal["points", "straight", "diverging"]
# A plan part as the plugin's reader gives it (schematic.anyplan.read): a dict of its ends, kind and legs. Any: the
# plugin's own untyped records.
Part = Mapping[str, Any]


class PlanRouteError(ValueError):
    """A route cannot be walked on the plan as ROUTE_STEPS gives it; the message names the switch and the part."""


class Step(NamedTuple):
    """One turnout on a route: its switch number, the leg the route leaves by, and the OS sensor pinned to its centre
    (None: not pinned)."""

    switch: str
    leave: Leg
    pin: str | None = None


class RoutePlan(NamedTuple):
    """A route on the plan: its length in mm, and each pinned OS sensor's centre in mm from Switch 5's points."""

    loop_mm: float
    turnouts: dict[str, int]


# The speed-match test routes' switches from their start switch (route_blocks.csv, whose notes say why a switch is not
# pinned).
ROUTE_STEPS: dict[str, tuple[Step, ...]] = {
    route: tuple(
        Step(str(s.switch), s.leave, s.sensor.removeprefix("BS ") if s.fit == "pinned" else None) for s in steps
    )
    for route, steps in analyze.ROUTE_STEPS.items()
}


def plan_path() -> Path:
    """The plan file: plan_lengths.PLAN (plan_source.PLAN)."""
    return Path(_plan_lengths().PLAN)


def plan_version() -> str:
    """The version of the plan file (plan_source.plan_version of plan_path); PlanRouteError when its name gives none."""
    try:
        return _plan_lengths().plan_source.plan_version(plan_path())
    except ValueError as exc:
        raise PlanRouteError(str(exc)) from exc


def _plan_lengths() -> Any:
    """jmri/build/schematic/plan_lengths.py, imported only when the plan is read. Any: a script module loaded by path."""
    if str(SCHEMATIC_TOOLS) not in sys.path:
        hartlib.root.use("jmri/build/schematic")
    import plan_lengths  # noqa: PLC0415  the plan path and the pinned plugin's reader

    return plan_lengths


def switch_labels(relabel: Mapping[str, str]) -> dict[int, str]:
    """{plan part index: switch number} from PlanOverrides.relabel {"T114": "5", ...}; PlanRouteError for a key that is
    no T number."""
    out: dict[int, str] = {}
    for key, switch in relabel.items():
        if not key.startswith("T") or not key[1:].isdigit():
            raise PlanRouteError(f"relabel key {key!r} is no plan T number (T<part index>)")
        out[int(key[1:])] = switch
    return out


def _leg_end(part: Part, leg: Leg) -> int:
    end = part.get(leg)
    if not isinstance(end, int):
        raise PlanRouteError(f"plan part T{part['index']} ({part.get('kind')}) has no {leg} leg")
    return end


def _through_mm(part: Part, a: int, b: int) -> float:
    """The straight distance between two ends of a part, in mm."""
    ea, eb = part["ends"][a], part["ends"][b]
    return math.hypot(ea["x"] - eb["x"], ea["y"] - eb["y"]) * MM_PER_CM


def walk(
    parts: Sequence[Part],
    runs: Sequence[tuple[int, int, int | None, int | None, float]],
    labels: Mapping[int, str],
    steps: Sequence[Step],
    route: str = "route",
) -> RoutePlan:
    """The route's length and pinned centres. parts and runs are the plugin's (anyplan.read, anyplan.runs); labels is
    {part index: switch number}. The route starts at steps[0]'s points and must close there."""
    if not steps:
        raise PlanRouteError(f"{route}: no steps")
    first = [i for i, s in labels.items() if s == steps[0].switch]
    if len(first) != 1:
        raise PlanRouteError(f"{route}: Switch {steps[0].switch} is {len(first)} plan parts; a route starts at one")
    nxt = {(a, ka): (b, kb, cm) for a, ka, b, kb, cm in runs}
    start = parts[first[0]]
    here, came_in = start, _leg_end(start, "points")
    pos, pins = 0.0, {}
    for step in steps:
        name = f"{route}: Switch {step.switch} (plan T{here['index']})"
        if labels.get(here["index"]) != step.switch:
            raise PlanRouteError(f"{name}: the plan part reached is Switch {labels.get(here['index'], 'none')}")
        if here.get("kind") != "turnout":
            raise PlanRouteError(f"{name}: is a {here.get('kind')}, not a turnout")
        points = _leg_end(here, "points")
        if came_in == points:
            if step.leave == "points":
                raise PlanRouteError(f"{name}: the route comes in at the points and cannot leave by them")
            leave = _leg_end(here, step.leave)
        else:
            if step.leave != "points":
                raise PlanRouteError(
                    f"{name}: the route comes in on a leg, so it leaves by the points, not the {step.leave} leg"
                )
            leave = points
        through = _through_mm(here, came_in, leave)
        if step.pin:
            pins[step.pin] = round(pos + through / 2)
        pos += through
        if (here["index"], leave) not in nxt:
            raise PlanRouteError(f"{name}: no run leaves end {leave}")
        b, kb, cm = nxt[(here["index"], leave)]
        if b is None or kb is None:
            raise PlanRouteError(f"{name}: the route reaches a track end")
        pos += cm * MM_PER_CM
        here, came_in = parts[b], kb
    if here["index"] != start["index"] or came_in != _leg_end(start, "points"):
        raise PlanRouteError(
            f"{route}: the route ends at plan T{here['index']} end {came_in}, not at "
            f"Switch {steps[0].switch}'s points: it does not close"
        )
    return RoutePlan(round(pos, 1), pins)


def read_plan(plan: Path) -> dict[str, RoutePlan]:
    """{route: RoutePlan} of ROUTE_STEPS on the plan file `plan`. PlanRouteError when the schematic plugin's reader
    cannot be loaded (a missing or old submodule) or cannot read the file."""
    pl = _plan_lengths()
    import le_common  # noqa: PLC0415  beside plan_lengths: its BuildError is the plugin loader's

    try:
        reader = pl.anyplan()
        parts = reader.read(plan)
    except (le_common.BuildError, OSError, ValueError) as exc:
        raise PlanRouteError(f"{plan}: the plan reader failed: {exc}") from exc
    links, _free = reader.joins(parts)
    runs = reader.runs(parts, links)
    try:
        overrides = railroad_facts.read_plan_overrides(railroad_facts.Sources.under().plan_overrides, "lower")
    except railroad_facts.FactsError as exc:
        raise PlanRouteError(str(exc)) from exc
    labels = switch_labels(overrides.relabel)
    return {route: walk(parts, runs, labels, steps, route) for route, steps in ROUTE_STEPS.items()}


@functools.cache
def plan_routes() -> dict[str, RoutePlan]:
    """read_plan of the plan file (plan_path), read once."""
    plan = plan_path()
    if not plan.is_file():
        raise PlanRouteError(f"{plan}: the AnyRail plan is not on this machine (set ANYRAIL_PLAN to its path)")
    return read_plan(plan)


def main(argv: Sequence[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("plan", nargs="?", type=Path, help="the AnyRail plan (default: plan_lengths.PLAN)")
    a = ap.parse_args(argv)
    try:
        got = read_plan(a.plan) if a.plan else plan_routes()
    except PlanRouteError as exc:
        raise SystemExit(f"plan_routes: {exc}") from exc
    for route, rp in got.items():
        start = ROUTE_STEPS[route][0].switch
        print(f"{route}: {rp.loop_mm:.1f} mm; pinned centres (mm from Switch {start}'s points): {rp.turnouts}")


if __name__ == "__main__":
    main()
