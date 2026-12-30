from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import NamedTuple, NotRequired, TypedDict, cast

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root
from hartlib.layout import block_lengths, plan_file, railroad
from hartlib.layout import paths

hartlib.root.use("speedmatch", root=paths.LAYOUT_SCRIPTS)
import analyze  # the test loop's blocks in running order (routes.json)

HELIX_SOURCE = railroad.Sources.under().plan_overrides  # the helix tracks: hartlib.layout.railroad.read_helix_tracks
CM_PER_IN = 2.54
FITTED = re.compile(r"AnyRail (\d+(?:\.\d+)*[A-Za-z]?) loop")
PASSES = re.compile(r"\(([^,()]+?), (Switch \d+ to Switch \d+), steps (\d+) and (\d+)\)")
PASSES_ANY = re.compile(r"\([^()]*\bsteps\b[^()]*\)")  # a note that names passes in any wording
SPREAD = re.compile(r"\+-(\d+(?:\.\d+)?) in over (\d+) laps")
LOOP_START = analyze.route_loop("loop2")[0][1]  # the page runs the test loop from where the timed run starts
NAMED = {row.name: row for row in plan_file.read().levels}
HELIX_PLAN_TOLERANCE_IN = 0.06  # block_lengths.csv holds one decimal
META_KEYS = ("plan", "levels", "helix", "ramps", "max_grade_pct")
LEVEL_KEYS = ("bbox", "crossovers", "threeways", "flex_m", "ramp_m", "height_cm", "heights", "switches", "labels")


class HeightCount(TypedDict):
    """The switches at one of a level's heights in levels_meta.json."""

    cm: float
    switches: int


class LevelMeta(TypedDict):
    """One level of levels_meta.json (levels_svg.py)."""

    bbox: list[float]
    crossovers: int
    threeways: int
    flex_m: float
    ramp_m: float
    height_cm: NotRequired[float]  # an empty level has none
    heights: list[HeightCount]  # lowest first
    switches: int
    labels: list[str]


class HelixRun(TypedDict):
    """A helix track's run in levels_meta.json: its end switches, the height of the top one, its length and
    the length below the cut."""

    foot: str
    top: str
    top_cm: float
    cm: float
    below_cut_cm: float
    cut_cm: NotRequired[float]


class Ramp(TypedDict):
    foot: str
    top: str
    flex_m: float


class Meta(TypedDict):
    """levels_meta.json: what levels_svg.py measured on the plan."""

    plan: str
    levels: dict[str, LevelMeta]
    helix: list[HelixRun]
    ramps: list[Ramp]
    max_grade_pct: float
    cut_cm: NotRequired[float]  # a plan with no helix has none


class TimedRow(NamedTuple):
    """A timed block: its plan and timed lengths, and for a loop block the spread and laps its note gives."""

    name: str
    plan_in: float
    timed_in: float
    spread_in: float | None
    laps: int | None


class HelixRow(NamedTuple):
    """A helix track by the name shown for it, its end switches, the height of the top one, its run, the run's share either
    side of the cut, the cut, and the levels it joins."""

    shown: str
    foot: str
    top: str
    top_cm: float
    run_in: float
    below_in: float
    above_in: float
    cut_cm: float
    levels: tuple[str, str]


class LevelsPageError(Exception):
    """The plan, the block tables or the drawings disagree with what the page says; the message names the source and the fix."""


def inches(cm: float) -> float:
    return cm / CM_PER_IN


NUMBER = (int, float)
LEVEL_TYPES: dict[str, type | tuple[type, ...]] = {
    "bbox": list,
    "crossovers": int,
    "threeways": int,
    "flex_m": NUMBER,
    "ramp_m": NUMBER,
    "height_cm": NUMBER,
    "heights": list,
    "switches": int,
    "labels": list,
}
HEIGHT_TYPES: dict[str, type | tuple[type, ...]] = {"cm": NUMBER, "switches": int}
HELIX_TYPES: dict[str, type | tuple[type, ...]] = {
    "foot": str,
    "top": str,
    "top_cm": NUMBER,
    "cm": NUMBER,
    "below_cut_cm": NUMBER,
}
RAMP_TYPES: dict[str, type | tuple[type, ...]] = {"foot": str, "top": str, "flex_m": NUMBER}


def _expect(path: Path, what: str, value: object, want: type | tuple[type, ...]) -> None:
    """Raise LevelsPageError naming `path` and `what` unless `value` is a `want` (a bool is never a number)."""
    ok = isinstance(value, want) and not isinstance(value, bool)
    if not ok:
        names = want if isinstance(want, tuple) else (want,)
        raise LevelsPageError(
            f"{path}: {what} is {type(value).__name__}, expected {' or '.join(t.__name__ for t in names)}; rerun levels_svg.py"
        )


def _expect_all(path: Path, what: str, values: list[object], want: type | tuple[type, ...]) -> None:
    for i, v in enumerate(values):
        _expect(path, f"{what}[{i}]", v, want)


def read_meta(levels: Path) -> Meta:
    """levels_meta.json in `levels`, with every key the page reads."""
    path = levels / "levels_meta.json"
    meta = _load_object(path)
    for need in META_KEYS:
        if need not in meta:
            raise LevelsPageError(f"{path} has no {need!r}; rerun levels_svg.py")
    _expect(path, "plan", meta["plan"], str)
    _expect(path, "max_grade_pct", meta["max_grade_pct"], NUMBER)
    if meta["helix"]:
        _expect(path, "cut_cm", meta.get("cut_cm"), NUMBER)
    _expect(path, "levels", meta["levels"], dict)
    for level in {**NAMED, **meta["levels"]}:
        _check_level(path, level, meta["levels"].get(level))
    for key, rows in (("helix", HELIX_TYPES), ("ramps", RAMP_TYPES)):
        _check_rows(path, key, meta[key], rows)
    return cast(Meta, meta)  # its keys are checked above


def _load_object(path: Path) -> dict:
    try:
        meta = json.loads(path.read_text())
    except OSError as exc:
        raise LevelsPageError(f"cannot read {path} ({exc.strerror}); run levels_svg.py") from exc
    except json.JSONDecodeError as exc:
        raise LevelsPageError(f"{path} is not JSON ({exc}); rerun levels_svg.py") from exc
    if not isinstance(meta, dict):
        raise LevelsPageError(f"{path} is not an object; rerun levels_svg.py")
    return meta


def _check_level(path: Path, level: str, lv: object) -> None:
    if lv is None:
        raise LevelsPageError(f"{path} has no {level} level; rerun levels_svg.py")
    _expect(path, level + " level", lv, dict)
    lv = cast(dict, lv)
    empty = lv.get("heights") == []
    missing = [k for k in LEVEL_KEYS if k not in lv and not (empty and k == "height_cm")]
    if missing:
        raise LevelsPageError(f"{path}: the {level} level has no {', '.join(missing)}; rerun levels_svg.py")
    for key, want in LEVEL_TYPES.items():
        if key in lv:
            _expect(path, f"{level} level {key!r}", lv[key], want)
    _expect_all(path, f"{level} level 'bbox'", lv["bbox"], NUMBER)
    if len(lv["bbox"]) != 4:
        raise LevelsPageError(
            f"{path}: {level} level 'bbox' has {len(lv['bbox'])} values, expected 4 "
            "(x0, y0, x1, y1); rerun levels_svg.py"
        )
    _expect_all(path, f"{level} level 'labels'", lv["labels"], str)
    _check_rows(path, f"{level} level heights", lv["heights"], HEIGHT_TYPES)


def _check_rows(path: Path, key: str, value: object, rows: Mapping[str, type | tuple[type, ...]]) -> None:
    _expect(path, key, value, list)
    for i, row in enumerate(cast(list, value)):
        _expect(path, f"{key}[{i}]", row, dict)
        for k, want in rows.items():
            if k not in row:
                raise LevelsPageError(f"{path}: {key}[{i}] has no {k!r}; rerun levels_svg.py")
            _expect(path, f"{key}[{i}] {k!r}", row[k], want)


def block_rows() -> tuple[dict[str, block_lengths.Block], dict[str, block_lengths.Measured]]:
    """{user_name: Block} of block_lengths.csv (the plan lengths), and {user_name: Measured} of the timed blocks
    (block_lengths_measured.csv), which the page prints beside them."""
    try:
        return block_lengths.plan_blocks(), block_lengths.measured_lengths()  # this checkout's files
    except railroad.FactsError as exc:
        raise LevelsPageError(str(exc)) from exc


def timed_rows(
    blocks: Mapping[str, block_lengths.Block], measured: Mapping[str, block_lengths.Measured], names: Iterable[str]
) -> list[TimedRow]:
    """The TimedRow of each block in `names`, each of which must be a timed block with a plan length. A loop
    block's note gives its spread and laps ("+-0.4 in over 33 laps"); a run block's has none."""
    out = []
    for name in names:
        if name not in measured:
            raise LevelsPageError(f"block_lengths_measured.csv: {name} is not a timed block")
        if name not in blocks:
            raise LevelsPageError(f"block_lengths.csv has no plan length for the timed block {name}")
        m = SPREAD.search(measured[name].note)
        out.append(
            TimedRow(
                name,
                blocks[name].plan_in,
                measured[name].measured_in,
                float(m.group(1)) if m else None,
                int(m.group(2)) if m else None,
            )
        )
    return out


def loop_names() -> list[str]:
    """The test loop's blocks in running order from LOOP_START."""
    names = [name for _sensor, name in analyze.route_loop("loop1")]
    if LOOP_START not in names:
        raise LevelsPageError(f"{LOOP_START} is not in the test loop's blocks")
    first = names.index(LOOP_START)
    return names[first:] + names[:first]


def loop_fit_plan(names: Iterable[str], notes: Mapping[str, str]) -> str:
    """The plan version the loop timings were fitted to, from the blocks' notes ("timed share of the AnyRail 5.3b loop")."""
    found = {m.group(1) for name in names for m in [FITTED.search(notes[name])] if m}
    if len(found) != 1:
        raise LevelsPageError(f"the loop blocks' notes name {sorted(found) or 'no'} plan versions; expected one")
    return found.pop()


def run_passes(names: Iterable[str], notes: Mapping[str, str]) -> tuple[str, str, str, str]:
    """(loco, the run's name, first step, second step) of the timed passes, as the run blocks' notes in
    block_lengths_measured.csv give them ("timed passes of 2026-11-13 (CSX 2121, Switch 5 to Switch 15, steps 24 and 48)").
    A note that names passes in other words, or two equal steps, stops the build."""
    found: set[tuple[str, str, str, str]] = set()
    for name in names:
        for text in PASSES_ANY.findall(notes[name]):
            m = PASSES.fullmatch(text)
            if not m:
                raise LevelsPageError(
                    f"{name}'s note names passes as {text!r}; write it as "
                    "'(LOCO, Switch A to Switch B, steps N and M)'"
                )
            loco, run, a, b = m.groups()
            found.add((loco, run, a, b))
    if len(found) != 1:
        raise LevelsPageError(
            f"the run blocks' notes name {sorted(found) or 'no'} timed passes (loco, run and two steps); expected one"
        )
    loco, run, first, second = found.pop()
    if first == second:
        raise LevelsPageError(
            f"the run's two timed passes are both at step {first}; the page says they ran at different speeds"
        )
    return loco, run, first, second


def helix_rows(meta: Meta, blocks: Mapping[str, block_lengths.Block]) -> list[HelixRow]:
    """The HelixRow of each helix track by the name shown for it (preferences.json track_labels), from the plan's
    runs; every run must match its block's plan length."""
    try:
        helix = railroad.read_helix_tracks(HELIX_SOURCE)
    except railroad.FactsError as exc:
        raise LevelsPageError(str(exc)) from exc
    named = {(h.lower_level_switch, h.level_switch): h for h in helix.values()}
    rows = []
    for t in meta["helix"]:
        h = named.get((t["foot"], t["top"]))
        if h is None:
            raise LevelsPageError(
                f"{HELIX_SOURCE.name} has no helix track from Switch {t['foot']} to Switch {t['top']}"
            )
        if h.block not in blocks:
            raise LevelsPageError(f"block_lengths.csv has no plan length for the helix block {h.block}")
        run = inches(t["cm"])
        if abs(run - blocks[h.block].plan_in) > HELIX_PLAN_TOLERANCE_IN:
            raise LevelsPageError(
                f"the plan's run from Switch {t['foot']} to {t['top']} is {run:.1f} in; "
                f"block_lengths.csv has {blocks[h.block].plan_in} in for {h.block}"
            )
        below = inches(t["below_cut_cm"])
        cut = t.get("cut_cm", meta["cut_cm"])
        joins = (level_of(meta, t["foot"]), level_of(meta, t["top"]))
        rows.append(HelixRow(h.shown, t["foot"], t["top"], t["top_cm"], run, below, run - below, cut, joins))
    return rows


def drawn_levels(meta: Meta) -> list[str]:
    """The levels that hold track, lowest first."""
    return sorted(
        (k for k, lv in meta["levels"].items() if lv["heights"]), key=lambda k: meta["levels"][k]["height_cm"]
    )


def title(level: str) -> str:
    """The word for a level: plan.json's, or its own name for one plan.json does not name."""
    return NAMED[level].title if level in NAMED else level.capitalize()


def base_level(meta: Meta) -> str:
    """The level the others are measured from: the lowest with track at the plan's zero, else the lowest."""
    drawn = drawn_levels(meta)
    return next((k for k in drawn if any(h["cm"] == 0 for h in meta["levels"][k]["heights"])), drawn[0])


def level_of(meta: Meta, switch: str) -> str:
    """The level that draws a switch."""
    for level in drawn_levels(meta):
        if switch in meta["levels"][level]["labels"]:
            return level
    raise LevelsPageError(f"levels_meta.json: Switch {switch} of a helix track is on no level; rerun levels_svg.py")


def helix_pairs(meta: Meta) -> dict[tuple[str, str], int]:
    """{(lower level, upper level): how many helix tracks join them}, lowest first."""
    drawn = drawn_levels(meta)
    pairs = [(level_of(meta, t["foot"]), level_of(meta, t["top"])) for t in meta["helix"]]
    return {p: pairs.count(p) for p in sorted(set(pairs), key=lambda p: (drawn.index(p[0]), drawn.index(p[1])))}


def level_climbs(meta: Meta) -> list[Ramp]:
    """The ramps from one level to another that are no helix: of those that join two levels, the longest are the helix
    tracks."""
    helixes = helix_pairs(meta)
    out = []
    for pair in dict.fromkeys((r["foot"], r["top"]) for r in meta["ramps"] if r["foot"] != r["top"]):
        mine = sorted((r for r in meta["ramps"] if (r["foot"], r["top"]) == pair), key=lambda r: r["flex_m"])
        out += mine[: len(mine) - helixes.get(pair, 0)]
    return out


def line_climbs(meta: Meta, level: str) -> list[Ramp]:
    """The ramps that stay on a level, shortest first."""
    return [r for r in meta["ramps"] if r["foot"] == r["top"] == level]


def timed_groups(
    blocks: Mapping[str, block_lengths.Block], measured: Mapping[str, block_lengths.Measured]
) -> tuple[list[TimedRow], list[TimedRow]]:
    """(the test loop's rows, the timed run's rows), each in running order. Every timed block is on one."""
    loop = timed_rows(blocks, measured, loop_names())
    on_loop = {r.name for r in loop}
    run_names = [
        n for _sensor, n in analyze.route_loop("loop2") if n not in on_loop and n in measured
    ]  # in running order
    stray = sorted(n for n in measured if n not in on_loop and n not in run_names)
    if stray:
        raise LevelsPageError(
            f"timed blocks on neither the test loop nor the timed run:{', '.join(stray)}; "
            "the lengths section needs a row group for them"
        )
    return loop, timed_rows(blocks, measured, run_names)
