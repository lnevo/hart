"""The railroad's fact files read by layer, each once (hartlib.layout.railroad has the layers and the rules)."""

from __future__ import annotations

from functools import cached_property
from typing import TYPE_CHECKING

from . import level_masts
from .lcos_nodes import LcosNode, read_lcos_nodes
from .railroad_facts import (
    LAYERS,
    LEVEL_NUMBERS,
    WRITERS,
    DeviceMap,
    FactsError,
    Hand,
    HelixTrack,
    Interlocking,
    LayerError,
    LocalSwitch,
    LowerLevelDevices,
    MainUpperSwitch,
    PlanOverrides,
    Sources,
    Switch,
    SwitchRow,
    TablesNames,
    hands,
    join_main_upper,
    local_switches,
    lower_level_switches,
    read_device_map,
    read_helix_tracks,
    read_interlockings,
    read_lower_level_devices,
    read_lower_level_rows,
    read_plan_overrides,
    read_switch_rows,
    read_tables,
)

if TYPE_CHECKING:
    from . import block_lengths as block_lengths_mod


class RailroadFacts:
    """The facts, each file read on first use, up to the layer `upto` (see hartlib.layout.railroad's module text)."""

    def __init__(self, sources: Sources | None = None, upto: str = LAYERS[-1]):
        if upto not in LAYERS:
            raise ValueError(f"upto is one of {', '.join(LAYERS)}, not {upto!r}")
        self.sources = sources or Sources.under()
        self.upto = upto

    def _need(self, layer: str, what: str) -> None:
        if LAYERS.index(layer) > LAYERS.index(self.upto):
            raise LayerError(
                f"{what} is the {layer} layer, written by {WRITERS[layer]}; this Railroad reads up to "
                f"the {self.upto} layer, so it may not read it (it would be a stale copy of a later step)"
            )

    def has(self, layer: str) -> bool:
        return LAYERS.index(layer) <= LAYERS.index(self.upto)

    # inputs
    @cached_property
    def lower_level_rows(self) -> list[tuple[int, dict[str, str]]]:
        """The lower level's rows of the device master as read, once: lower_level_devices checks every row, switches
        look only at theirs."""
        return read_lower_level_rows(self.sources.devices)

    @cached_property
    def lower_level_devices(self) -> LowerLevelDevices:
        return read_lower_level_devices(self.sources.devices, self.lower_level_rows)

    @cached_property
    def switch_rows(self) -> list[SwitchRow]:
        """switches.csv as read, once: the lower level switches, the local switches and the hands are views of it. Its
        lower level rows' names are the name store's of these sources' device master."""
        from . import devices

        return read_switch_rows(self.sources.switches, lambda: devices.user_names(self.sources.devices))

    @cached_property
    def switches(self) -> dict[int, Switch]:
        """The lower level switches (level 1 of switches.csv)."""
        return lower_level_switches(
            self.switch_rows, self.sources.switches, self.sources.devices, self.lower_level_rows
        )

    @cached_property
    def interlockings(self) -> list[Interlocking]:
        """Every level's interlockings (interlockings.csv)."""
        return read_interlockings(self.sources.interlockings)

    @cached_property
    def level_control_points(self) -> list[Interlocking]:
        """The main and upper interlockings, which are also their control points ("CP <lowest switch>")."""
        return [i for i in self.interlockings if i.level in LEVEL_NUMBERS]

    @cached_property
    def local_switches(self) -> list[LocalSwitch]:
        return local_switches(self.switch_rows)

    @cached_property
    def lcos_nodes(self) -> list[LcosNode]:
        return read_lcos_nodes(self.sources.lcos_nodes)

    @cached_property
    def helix_tracks(self) -> dict[str, HelixTrack]:
        return read_helix_tracks(self.sources.plan_overrides)

    @cached_property
    def plan_overrides(self) -> PlanOverrides:
        return read_plan_overrides(self.sources.plan_overrides)

    @cached_property
    def block_lengths(self) -> dict[str, block_lengths_mod.Block]:
        """{user name: hartlib.layout.block_lengths.Block} of the plan file: each block's plan length and names."""
        from . import block_lengths

        return block_lengths.plan_blocks(self.sources.block_lengths, self.sources.devices)

    @cached_property
    def main_upper_switches(self) -> dict[str, MainUpperSwitch]:
        """Switch number -> its control point or local row (join_main_upper)."""
        return join_main_upper(self.level_control_points, self.local_switches, self.sources.switches.name)

    # later layers
    @cached_property
    def hands(self) -> dict[str, Hand]:
        """The main and upper hands of switches.csv. The file is an input, but build_hands.py writes these cells (its
        plan rows), so they are read as the hands layer."""
        self._need("hands", f"the hands of {self.sources.switches.name}")
        return hands(self.switch_rows)

    @cached_property
    def device_map(self) -> DeviceMap:
        self._need("device_map", self.sources.devices.name)
        return read_device_map(self.sources.devices)

    @cached_property
    def masts(self) -> list[dict]:
        """masts.csv's rows, every level (hartlib.layout.level_masts.read: dicts with `level`, `line` and `heads` as
        (system, user) pairs)."""
        self._need("masts", self.sources.masts.name)
        try:
            return level_masts.read(self.sources.masts)
        except (OSError, ValueError) as exc:
            raise FactsError(str(exc)) from exc

    @cached_property
    def tables(self) -> TablesNames:
        self._need("tables", self.sources.tables.name)
        return read_tables(self.sources.tables)
