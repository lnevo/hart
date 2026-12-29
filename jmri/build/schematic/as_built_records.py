"""The records device_map_as_built_reader.py reads the lower level's rows into and gives its readers: the plugin's names
for the lower level band (LowerLevelNames), its masts as the plugin and build_signals.py read them, and the type names
of the shapes it passes on."""

from __future__ import annotations

from typing import Any, Literal, NotRequired, TypedDict

Row = dict[str, str]  # a device-master or masts.csv row as its reader gives it: column -> text
MastKind = Literal["turnout", "end bumper", "anchor"]  # the kind of slot a mast stands in (mast_kind)
TrackRuns = dict[str, dict[int, tuple[int, str]]]  # {piece: {k: (n, trial key)}} of the block rows' track keys


class Idents(TypedDict):
    """The Layout Editor idents load() gives the lower level band: each switch node's turnout ident (switches.csv's
    le_ident), and no boundary, end or segment idents."""

    turnouts: dict[str, str]
    boundaries: list[Any]
    ends: dict[str, Any]
    segments: dict[str, Any]


class LowerLevelMast(TypedDict):
    """A lower level mast as the plugin reads a drawn mast (load_masts)."""

    mast: str
    facing: str
    protects: list[str]
    kind: MastKind
    hidden: bool
    icon: list[int]
    leg: NotRequired[str]  # a turnout mast's leg (normal or diverging), when masts.csv gives one
    or_join: NotRequired[bool]  # an end bumper mast, which may stand at a helix join instead


class LowerLevelNames(TypedDict):
    """The plugin's names for the lower level band (load): {switch node: turnout name}, {switch node: OS block}, {strand
    id: its blocks from the strand's first end}, and as load() is asked, {plain switch node: normal leg}, the idents
    and the masts."""

    turnouts: dict[str, str]
    os: dict[str, str]
    blocks: dict[str, list[str]]
    normal: NotRequired[dict[str, str]]
    idents: NotRequired[Idents]
    masts: NotRequired[list[LowerLevelMast]]


class SignalMast(TypedDict):
    """A lower level mast as build_signals.py reads it (load_signal_masts): masts.csv's row with its plan facts."""

    mast: str
    kind: MastKind
    facing: str
    protects: list[str]
    signal: str
    toward: str
    run: list[str]
    names: list[str]
    edge_cm: float
    cm_from_toward: float
    dir: str
    signal_kind: str
    heads: int
    schematic_edge: str
    schematic_toward_node: str


class MastFact(TypedDict):
    """A lower level mast's slot, blocks and, for a turnout mast, its turnout's panel name (mast_facts)."""

    kind: MastKind
    facing: str
    protects: list[str]
    hidden: bool
    turnout: NotRequired[str]
