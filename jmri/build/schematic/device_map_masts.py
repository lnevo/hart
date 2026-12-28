"""Staging's mast and head rows of the device master, from the one mast process (mast_plan.plan), for
build_device_map.py, so one writer makes every level's mast and head rows. build_masts.py reads the same plan
(staging_masts) for the plan facts it writes to masts.csv.

The rule (ADR-024): home masts, running track and exit dwarfs by rule, intermediates and virtual
masts only as destinations, over staging's interlockings (interlockings.csv, level 1: Brick 1, 3; Plane 5; Barn 7; East
End 23, 31, 33; Princess 35, 37, 39) and its block layer, read from the block rows build_device_map.py makes in the
same run (not from its last output) with block_lengths.csv. A mast's cp names the control point of its switch (the
stations the drawings group by). One anchor rule on every level:
- a home mast stands at its switch's leg when the block boundary is there (a turnout mast), else on the anchor where
  the switch's own OS block ends (an anchor mast, no switch). Main and upper's OS blocks end at their switches, so
  every home mast there is a turnout mast;
- intermediates carry no line code on staging (prototype numbering: MP 6.7 gives Mast 67 west and Mast 68 east).

Every device is keyed by its ID (hartlib.layout.device_ids), never by its name: a home mast by the switch label, leg and way
it looks (a staging crossover half's by its OS block's half too: mast:7:A-13C:B:east), an intermediate or hidden mast
by the block it faces, a head by its mast's ID and place. The owner's cells (devices_field.csv) are found by ID: a
mast's user_name (the owner's name wins: its heads take it, and so their internal names; staging's 6L and 8R pairs
keep their names so), a wired mast's node, a wired head's notes. A wired head is a level 1 head row of wiring.csv,
by its ID (the physical wiring source; today one: Head 6LB on IH432, Switch 5): its address, node and wiring text
(its JMRI comment, hartlib.layout.tables_build) come from there, its notes from its field row, else wiring.csv's, else
"wired". A field head row must be a wired head. The build stops on a wired head the rule does not place (its mast is
not placed, or the rule gives that mast other heads), and on a wired head's node that is not staging's.

Heads are internal, from the mast's name and level (level_masts.head_name: the level's prefix is data,
level_masts.HEAD_PREFIXES: IH:HART:C1:<n><L|R>[A|B][_Top|_Bottom] on staging, C3 on main and upper), so nothing
unwired reaches MQTT: signal_coordinator.py publishes only IH and digits.

Virtual masts (IF$vsm, hidden, one-low) only where a visible mast's route reaches a buffer stop first (mast_plan,
ADR-024): staging's 4LA, 4LB, 10LA, 10LB and 12L. Each keeps the system name its row had, by its ID; a new
one takes the next ordinal of its level's thousand (mast_plan.virtual_system_names); a dropped one's ordinal stays in
retired_virtual_masts.csv. The ordinals are the builder's one read-back of its own output (devices.allocated_names).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

import device_map_as_built_masts as dabm
import publish_draft as pd
import staging_device_map as sdm
from device_map_as_built_masts import (  # noqa: F401  the row rules; re-exported
    INTERNAL_HEAD_NOTE,
    LAYERS,
    check_control_points,
    device_rows,
    field_by_id,
    head_rows,
    internal_head,
    mast_ids,
    mast_node,
    mast_number,
    owner_names,
    plan_facts,
    wired_heads,
)
from device_map_level_masts import head_users, mast_system_name  # noqa: F401  re-exported
from device_map_mast_place import (  # noqa: F401  the placement rule; re-exported
    VIRTUAL_KIND,
    generate,
    home_entry,
    intermediate_entry,
    levels,
    plan,
    plan_edge,
    run_seqs,
    run_strands,
    virtual_masts,
    with_lengths,
)
from device_map_mast_records import (  # noqa: F401  the mast records; re-exported
    BlockNames,
    DeviceCells,
    MissingLengths,
    PlanFacts,
    Role,
    RuleError,
    Seqs,
    SolvedSheet,
    StagingLayer,
    StagingMast,
    StagingMasts,
    WiredHead,
)
from device_map_records import OldVirtual, VirtualNames
from hartlib.layout import devices, level_masts
from hartlib.layout import railroad
from plan_bands import Bands
from plan_tracks import Joined, Runs

WRITER = "build_device_map.py"  # the one writer of every level's mast and head rows
LEVEL = sdm.LEVEL  # staging
STATIONS = sdm.STATIONS
INTERLOCKINGS = pd.DATA / "interlockings.csv"  # the signal rule's control points, every level


def block_cm(rows: Iterable[Mapping[str, str]], path: Path | None = None) -> dict[str, float]:
    """{block: cm} of the plan lengths in block_lengths.csv (`path`, default the repo's; hartlib.layout.block_lengths), each
    found by its (level, id) and named by its row in `rows` (the master's rows as the builder writes them), not by
    the device master the last run wrote."""
    from hartlib.layout import block_lengths

    plan = block_lengths.read_plan(path or block_lengths.PLAN)
    by_id = {(b.level, b.id): b.plan_in * 2.54 for b in plan.values()}
    return {
        r["user_name"]: by_id[(r["level"], r["id"])]
        for r in rows
        if r["level"] == str(LEVEL) and r["layer"] == "block" and (r["level"], r["id"]) in by_id
    }


def interlockings(switches: set[str], path: Path = INTERLOCKINGS) -> dict[str, str]:
    """{switch: interlocking} of staging's interlockings (interlockings.csv, level 1; hartlib.layout.railroad
    .read_interlockings checks the whole file). Stops on a switch that is not a staging switch."""
    try:
        rows = railroad.read_interlockings(path, (1,))
    except railroad.FactsError as exc:
        raise RuleError(str(exc)) from exc
    out: dict[str, str] = {}
    bad: list[str] = []
    for r in rows:
        for s in r.switches:
            if s not in switches:
                bad.append(f"{r.name}: switch {s} is no staging switch")
            out[s] = r.name
    if bad:
        raise RuleError(f"{path.name}: " + "; ".join(bad))
    return out


def no_train_tracks(path: Path = INTERLOCKINGS) -> frozenset[frozenset[str]]:
    """The tracks inside staging's interlockings that the owner says hold no train, by their switch pairs
    (interlockings.csv's no_train, hartlib.layout.railroad.no_train_pairs)."""
    try:
        return railroad.no_train_pairs(railroad.read_interlockings(path, (1,)))
    except railroad.FactsError as exc:
        raise RuleError(str(exc)) from exc


def old_virtual(rows: Iterable[Mapping[str, str]]) -> VirtualNames:
    """{mast id: its old names} of the virtual masts among `rows`, staging's mast rows as last written."""
    return {
        r["id"]: OldVirtual(r["user_name"], r["system_name"])
        for r in rows
        if r["layer"] == "mast" and level_masts.virtual_ordinal(r["system_name"])
    }


def virtual_names(
    vgen: Sequence[StagingMast], ids: Mapping[str, str], old_rows: Iterable[Mapping[str, str]]
) -> dict[str, str]:
    """device_map_as_built_masts.virtual_names, the old names from `old_rows` (old_virtual)."""
    return dabm.virtual_names(vgen, ids, old_virtual(old_rows))


def staging_masts(
    bands: Bands, joined: Joined, runs: Runs, rows: Sequence[Mapping[str, str]], files: devices.Files
) -> StagingMasts:
    """Staging's masts by the rule over `rows` (the device master's rows as the builder writes them: its block layer,
    parts and block IDs; `bands`, `joined`, `runs` the solved sheet) and `files`' field file and its last generated
    rows (the virtual ordinals): {"placed": generate's and virtual_masts' masts, final names, in the rule's order,
    "rows": their mast and head rows (device_rows, role and id set), "facts": plan_facts}."""
    with pd.cache_on():
        band, _opts, _core = sdm.staging_band()
    names = sdm.load(band, sdm.LoadOptions(master_rows=rows, with_masts=False, turnout_idents=False, with_normal=False))
    cp_of = sdm.switch_areas(STATIONS)
    locks = interlockings(set(cp_of))
    field = field_by_id(files)
    wired = wired_heads(field, files=files)
    cm = block_cm(rows)
    missing = sorted({b for v in names["blocks"].values() for b in v} - set(cm))
    if missing:
        raise MissingLengths(
            f"block_lengths.csv has no plan length for {missing}: the masts are not placed again "
            "until it does (python3 jmri/build/schematic/plan_lengths.py)"
        )
    parts = sdm.staging_parts(rows=rows)
    stored = sdm.staging_names(band, pd.DATA)  # the name store's of the folder solved from, by each strand's ID
    layer = StagingLayer(band, names, cm, parts, stored)
    no_train = no_train_tracks()
    planned = plan(SolvedSheet(bands, joined, runs), layer, locks, no_train)
    old = old_virtual(devices.allocated_names((str(LEVEL),), "mast", files=files).values())
    inputs = dabm.MastInputs(layer, cp_of, locks, no_train)
    return dabm.made_masts(inputs, planned, rows, dabm.OwnerCells(field, wired), old)
