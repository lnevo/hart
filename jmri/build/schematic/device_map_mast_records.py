"""The lower level's mast records; never import build_device_map at load (wiki/pipelines/schematic-panels.md)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal, NamedTuple, NotRequired, TypedDict

from map_error import MapError
from block_layer import Runs
from schematic.plan_tracks import Band, Bands, Joined, Leg


class RuleError(MapError):
    """A lower level mast or head the rule cannot place or name; the message names it."""


Role = Literal["home", "intermediate", "hidden"]
BlockNames = Mapping[str, Any]  # device_map_as_built_reader.load's names of the lower level band: os, blocks, ...
DeviceCells = dict[str, str]  # a mast or head row of the device map, its cells by column


class LowerLevelMast(TypedDict):
    """One lower level mast as generate and virtual_masts place it, in the columns the files take: `run` is
    "<toward>;<far switch>", `edge` and `node` the plan graph's edge and the node it is measured from. A home mast
    has its leg, strand and running; an intermediate its milepost; device_rows sets signal_kind and owner_names
    `generated` (the rule's name when the owner's differs)."""

    mast: str
    cp: str
    switch: str
    facing: str
    protects: str
    kind: str
    heads: int
    dir: str
    toward: str
    run: str
    names: list[str]
    edge_cm: float
    cm_from_toward: float
    edge: str
    node: str
    role: Role
    leg: NotRequired[str]
    strand: NotRequired[str]
    running: NotRequired[bool]
    milepost: NotRequired[float]
    signal_kind: NotRequired[str]
    generated: NotRequired[str]


class WiredHead(TypedDict):
    """A wired head's values from wiring.csv (wired_heads): its address as system and JMRI name, node, wiring text
    (comment) and notes."""

    system_name: str
    jmri_name: str
    node: str
    comment: str
    notes: str


class PlanFacts(TypedDict):
    """A lower level mast's plan facts as masts.csv writes them (level_masts.PLAN_FIELDS), each cell text."""

    toward: str
    run: str
    names: str
    edge_cm: str
    cm_from_toward: str
    schematic_edge: str
    schematic_toward_node: str


class LowerLevelMasts(TypedDict):
    """lower_level_masts' result: the masts placed (final names, number then name order), their mast and head rows and
    their plan facts by (level, mast)."""

    placed: list[LowerLevelMast]
    rows: list[DeviceCells]
    facts: dict[tuple[int, str], PlanFacts]


class MissingLengths(RuleError):
    """Lower level blocks with no plan length in block_lengths.csv: no mast can be placed on their runs. The device map
    still writes its rows (build_device_map.master_outputs keeps the last mast rows and stops after the write), so
    plan_lengths.py can add the lengths of a new block."""


class LowerLevelLayer(NamedTuple):
    band: Band
    names: BlockNames
    cm: Mapping[str, float]
    parts: Mapping[str, str]
    stored: Mapping[str, str]


class SolvedSheet(NamedTuple):
    bands: Bands
    joined: Joined
    runs: Runs


Seqs = dict[
    Leg, tuple[list[str], Leg]
]  # (node, leg) -> the JMRI blocks from that switch leg along its run, its far end
