"""The lower level's mast placement rule; never import build_device_map at load (wiki/pipelines/schematic-panels.md)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

import block_override_rows
import le_names as ln
import mast_inputs
import plan_bands
import publish_draft as pd
from device_map_inputs import LOWER_LEVEL_SHEET
from device_map_mast_records import BlockNames, RuleError, Seqs, SolvedSheet, LowerLevelLayer, LowerLevelMast
from hartlib.layout import layer_files, level_masts, railroad
from schematic import mast_plan, plan_tracks
from schematic.block_layer import BandBlocks, Layer
from schematic.block_overrides import mast_exceptions, split_edges
from schematic.mast_plan import Intermediate, MastPlan
from schematic.mast_rule import HomeMast, Rules
from schematic.plan_tracks import Band, Leg

VIRTUAL_KIND = "one-low"


def levels() -> dict[str, int]:
    """{band title: level} of the lower level's plan overrides, read on first use (not on import)."""
    if not _LEVELS:
        _LEVELS.update(plan_bands.band_levels(layer_files.read("plan_overrides", LOWER_LEVEL_SHEET, pd.DATA)))
    return _LEVELS


_LEVELS: dict[str, int] = {}


def with_lengths(runs: list[mast_plan.BlockRun], cm: Mapping[str, float]) -> list[mast_plan.BlockRun]:
    """`runs` (mast_plan.run_blocks) when `cm` gives every block on them a length; RuleError naming the blocks it does
    not (a block with no plan length has no place to put a mast)."""
    missing = sorted({b for _start, seq, _end in runs for b in seq} - set(cm))
    if missing:
        raise RuleError(f"block_lengths.csv has no plan length for {missing}")
    return runs


def plan_edge(band: Band, sids: Iterable[str], stored: Mapping[str, str]) -> tuple[str, list[str]]:
    """(the plan graph edge a run's strands come from, every track name the name store gives a strand of that edge:
    `stored`, {strand: name}, strand_keys.lower_level_names), as build_signals.py checks a mast's schematic run:
    one edge, a strand's own suffix (".0", ".1") dropped."""
    strands = band["strands"]
    edges = sorted({re.sub(r"\.\d+$", "", strands[s]["edge"]) for s in sids})
    if len(edges) != 1:
        raise RuleError(f"a mast's run spans plan edges {edges}")
    names = sorted(
        {stored[s] for s in strands if re.sub(r"\.\d+$", "", strands[s]["edge"]) == edges[0] and stored.get(s)}
    )
    return edges[0], names


def run_strands(band: Band) -> dict[Leg, list[str]]:
    """{(node, port): [strand ids]} of the run that leaves each switch leg (plan_tracks.runs, crossover insides left out)."""
    out: dict[Leg, list[str]] = {}
    for start, chain, end in plan_tracks.runs(band, ln.crossover_strands(band)):
        sids = [sid for sid, _rev in chain]
        out[(start[0], start[1])] = out[(end[0], end[1])] = sids
    return out


def run_seqs(band: Band, names: BlockNames, cm: Mapping[str, float]) -> Seqs:
    """{(node, leg): (the JMRI blocks from that switch leg along its run, the run's far end)} of every run of the
    band (mast_plan.run_blocks), each block with a length in `cm` (with_lengths)."""
    seqs: Seqs = {}
    for start, seq, end in with_lengths(mast_plan.run_blocks(band, names), cm):
        seqs[(start[0], start[1])] = (seq, (end[0], end[1]))
        seqs[(end[0], end[1])] = (seq[::-1], (start[0], start[1]))
    return seqs


def home_entry(layer: LowerLevelLayer, m: HomeMast, seqs: Seqs, chains: Mapping[Leg, list[str]]) -> LowerLevelMast:
    """One home mast of the plan (`m`) in generate's columns: at its switch's leg when the block boundary is there,
    else at the anchor where its OS block ends; RuleError when it has no block to face."""
    band, names, cm, parts = layer.band, layer.names, layer.cm, layer.parts
    strands, nodes = band["strands"], band["nodes"]
    n, p = m["node"], m["leg"]
    seq, far = seqs[(n, p)]
    own = names["os"][n]

    def inside(b: str) -> bool:  # the OS block or a part of it
        return parts.get(b, b) == own

    at_turnout = not seq or not inside(seq[0])
    facing = next((b for b in seq if not inside(b)), None)
    if facing is None:
        far_node = nodes[far[0]]
        facing = names["os"].get(far[0]) if far_node["kind"] == "switch" else None
    if facing is None:
        raise RuleError(f"switch {m['switch']} leg {p}: no block to face")
    edge, names_ = plan_edge(band, chains[(n, p)], layer.stored)
    track_cm = sum(cm[b] for b in seq)
    back = 0.0
    if not at_turnout:
        # the boundary from this switch by block lengths, or from the track's far end when the timed blocks (which
        # count the switches' own length) put it past the track the plan draws: build_signals.check_lengths takes
        # either end, and the plugin draws the mast at that distance from its toward end (draw.mast_piece)
        back = sum(cm[b] for b in seq[: seq.index(facing)])
        drawn = sum(strands[s]["cm"] for s in chains[(n, p)])
        if back > drawn:
            back = track_cm - back
    far_label = nodes[far[0]].get("label") if nodes[far[0]]["kind"] == "switch" else ""
    return LowerLevelMast(
        mast=f"Mast {m['name']}",
        cp=m["cp"],
        switch=m["switch"] if at_turnout else "",
        facing=facing,
        protects=own,
        kind=m["kind"],
        heads=m["heads"],
        dir=m["dir"],
        toward=m["switch"],
        run=f"{m['switch']};{railroad.switch_number(far_label) if far_label else ''}",
        names=names_,
        edge_cm=round(track_cm, 1),
        cm_from_toward=round(back, 1),
        edge=edge,
        node=n,
        leg=p,
        strand=m["strand"],
        running=m["running"],
        role="home",
    )


def intermediate_entry(
    band: Band, x: Intermediate, chains: Mapping[Leg, list[str]], stored: Mapping[str, str]
) -> LowerLevelMast:
    """One intermediate of the plan (`x`) in generate's columns: one searchlight head, at no switch."""
    edge, track_names = plan_edge(band, chains[(x["start"][0], x["start"][1])], stored)
    return LowerLevelMast(
        mast=f"Mast {x['name']}",
        cp=x["cp"],
        switch="",
        facing=x["facing"],
        protects=x["protects"],
        kind="one-searchlight",
        heads=1,
        dir=x["dir"],
        toward=x["toward"],
        run=f"{x['toward']};{x['other']}",
        names=track_names,
        edge_cm=x["total"],
        cm_from_toward=x["dist"],
        edge=edge,
        node=x["to"][0],
        milepost=x["milepost"],
        role="intermediate",
    )


def generate(layer: LowerLevelLayer, planned: MastPlan) -> list[LowerLevelMast]:
    """The visible lower level masts in the columns the files take, from mast_plan.plan's home masts and intermediates
    on the lower level band (`layer`: its block layer `names` and block lengths `cm`, plan_cm): LowerLevelMast entries
    in the plan's order; role (hartlib.layout.devices.ROLES) is home or intermediate, as the plan places the mast. A
    home mast stands at its switch's leg when the block boundary is there (a turnout mast), else on the anchor where the
    switch's own OS block ends (an anchor mast, no switch); a part of the OS block (a JMRI block of its own, `parts`) is
    inside it, as mast_plan reads the layer (plan). It faces the JMRI block next to that boundary (Mast 32R: Track
    29-31), and its lengths are the JMRI blocks' (block_lengths.csv), as build_signals.check_lengths reads them. A
    mast's `names` are the name store's for its run's plan edge (`stored`: strand_keys.lower_level_names of
    `band`, plan_edge)."""
    seqs = run_seqs(layer.band, layer.names, layer.cm)
    chains = run_strands(layer.band)
    return [home_entry(layer, m, seqs, chains) for m in planned["home"]] + [
        intermediate_entry(layer.band, x, chains, layer.stored) for x in planned["intermediates"]
    ]


def virtual_masts(
    band: Band, planned: MastPlan, cps: Mapping[str, str], stored: Mapping[str, str]
) -> list[LowerLevelMast]:
    """The lower level's hidden routing masts in the columns generate() gives, from mast_plan.plan's virtual masts (only
    where a visible mast's route reaches a buffer stop first: 4LA, 4LB, 10LA, 10LB, 12L), `cps` naming
    each switch's control point (the drawings'), `stored` the name store's strand names (generate)."""
    chains = run_strands(band)
    out = []
    for m in planned["virtual"]:
        edge, track_names = plan_edge(band, chains[(m["node"], m["leg"])], stored)
        out.append(
            LowerLevelMast(
                mast=level_masts.user_name(m["name"]),
                cp=cps[m["switch"]],
                kind=VIRTUAL_KIND,
                heads=1,
                toward=m["switch"],
                run=f"{m['switch']};",
                names=track_names,
                edge_cm=m["total"],
                edge=edge,
                node=m["node"],
                signal_kind="virtual",
                switch="",
                facing=m["facing"],
                protects="",
                cm_from_toward=m["total"],
                dir=m["dir"],
                role="hidden",
            )
        )
    return out


def plan(
    sheet: SolvedSheet,
    layer: LowerLevelLayer,
    locks: Mapping[str, str],
    no_train: frozenset[frozenset[str]] = frozenset(),
) -> MastPlan:
    """mast_plan.plan over the lower level: its tracks by mast_rule (a helix end tagged H, no helix blocks), its
    interlockings (`locks`), `layer` (its parts inside their OS blocks; its band the lower level band of `sheet`)
    and its block lengths, the owner's block splits and mast exceptions, and the tracks inside an interlocking that
    hold no train (`no_train`, railroad.no_train_pairs). RuleError when the layer's band is not the lower level band `sheet` holds."""
    import device_map_schematic as dms

    bands, joined = sheet
    band = layer.band
    inside = {sid: [layer.parts.get(b, b) for b in held] for sid, held in layer.names["blocks"].items()}
    blocks = BandBlocks(os=layer.names["os"], blocks=inside)
    found = plan_tracks.tracks(bands, joined, {1: "H"}, levels=levels())
    plan_tracks.track_names(found)
    bi = [i for i, (title, _b, _o) in enumerate(bands) if plan_bands.band_level(title, levels())]
    if len(bi) != 1 or set(bands[bi[0]][1]["strands"]) != set(band["strands"]):
        raise RuleError(
            f"the solved sheet has {len(bi)} lower level band(s), or its lower level band is not the device map's"
        )
    given = block_override_rows.read_overrides(dms.block_overrides())
    return mast_plan.plan(
        mast_inputs.drawn(bands, joined, found, levels()),
        Rules(
            locks,
            mast_inputs.LONG_CM,
            split=frozenset(split_edges(found, levels(), given).values()),
            no_train=no_train,
            given=mast_exceptions(found, levels(), given),
        ),
        Layer(bands={bi[0]: blocks}, cm=dict(layer.cm)),
        mast_inputs.NAMING,
    )
