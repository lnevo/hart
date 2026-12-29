"""build_cats_panel.py's desk bindings for every level: each switch's turnout and routes, each block's name, station,
discipline and occupancy sensor, each mast's JMRI name and template, and the main and upper masts placed on their
bands.

One builder for all three levels. A band's level says where its facts come from, never how a binding is made:

  level      band                         switches and OS blocks              blocks                    masts
  bound (1)  bound_bi (lower level)       switches.csv,                       cats_discipline blocks,     signals.json
                                          M2T turnouts (Facts.turnout_io)     M2S detectors             [lower]
  2 and 3    level_band (bdm.band_level)  the rows' turnouts (tables.xml),    the device master block rows,   main_upper_
                                          the drawing's crossover halves      virtual sensors           masts.csv

Every binding is made by the same helpers whatever its level: turnout_routes (a switch's NORMAL leg and its close
and throw IOSPECs), occupancy_spec (a block's OCCUPIEDSPEC / UNOCCUPIEDSPEC), block_entry (a block's name, station
plate and discipline) and mast_template (a mast's CATS template). The two sources stay apart until the device
master holds the lower level's switch legs and detectors as it holds main and upper's; reading them is the only level
difference left here.
"""

import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_device_map as bdm  # noqa: E402  the device map's naming helpers (base, band_level)
from hartlib.layout import paths  # noqa: E402
from hartlib.core import paths as core_paths  # noqa: E402

hartlib.root.use("cats/scripts", core_paths.rel(paths.LAYOUT_SCRIPTS))
from le_common import BuildError, plugin as schematic_plugin  # noqa: E402  the plugin's core: crossover halves

from cats_panel_facts import CatsPanelError  # noqa: E402

# The shapes every level shares and the bound level (the lower level), re-exported: build_cats_panel.py and the tests
# take them from here.
from cats_panel_shapes import (  # noqa: E402,F401
    LEVEL_SENSOR_PREFIX,
    MAIN_UPPER_DISCIPLINE,
    LOWER_LEVEL_DISCIPLINE,
    LOWER_LEVEL_SENSOR_PREFIX,
    LOWER_LEVEL_TURNOUT_PREFIX,
    _SYSTEM_NAME,
    block_entry,
    legs_of,
    level_band,
    level_bands,
    mast_template,
    occupancy_spec,
    split_system_name,
    turnout_routes,
)
from cats_panel_bound import (  # noqa: E402,F401
    Band,
    Bands,
    BlockBinding,
    BlockKey,
    IoSpec,
    MastBinding,
    SwitchBinding,
    block_bindings,
    dest,
    half_label,
    mast_bindings,
    os_blocks,
    os_plates,
    lower_level_names,
    switch_bindings,
    switch_of,
    track_block,
)
from cats_panel_facts import Facts  # noqa: E402


def level_switch_bindings(
    bands: Bands, F: Facts, bound_bi: int, dx_corners: Mapping[str, Mapping[str, str]] | None = None
) -> dict[str, SwitchBinding]:
    """({switch label: binding}, {label: why not bound}) for the main and upper switches: each switch or crossover
    half drawn commands and reports the turnout tables.xml holds as Switch <n> (its device-master row's bean, by its
    system name: split_system_name), closed on leg B (NORMAL) and thrown on leg C. A crossover's halves, on one band or two,
    each take the one turnout, and each half is closed on the leg away from its other half and thrown on the leg
    toward it: on one band, the link leg the plugin pairs it by (schematic.core.crossover_halves: leg C for most
    halves, leg B for a half the plan joins by its leg B); on two bands, leg C, which must lead to
    the link between the levels. A lettered half that is neither stops the build, with the plugin's reason. A double
    crossover's one turnout moves all four of its points (the plugin: B along the through tracks, C into the X).
    `dx_corners` ({switch number: {leg: Layout Editor corner}}, build_device_map.dx_corners) gives a double crossover
    a desk block per corner, named as the Layout Editor's (OS Switch <n>a to d, by the corner each leg reaches), and
    the middle of its X OS Switch <n>. A crossover half block_overrides.csv gives an OS block of its own
    (device_map_schematic.half_blocks: <n>A, OS Switch <n>a) is bound to it (`block`), as the lower level's halves
    are."""
    try:
        core = schematic_plugin()[2]
    except BuildError as exc:  # the plugin not found, or not at its pinned commit
        raise CatsPanelError(str(exc)) from exc
    out: dict[str, SwitchBinding] = {}
    own = bdm.half_blocks()  # {(level, half's plan label): its OS block}: halves with blocks of their own
    for bi, band, _ in level_bands(bands, bound_bi):
        level = bdm.band_level(bands[bi][0])
        nodes = band["nodes"]
        why: list[str] = []
        half_legs = {n: got[0] for n, got in core.crossover_halves(nodes, band["strands"], why).items()}
        for n, d in sorted(nodes.items()):
            label = str(d.get("label") or "")
            if d["kind"] not in ("switch", "dx"):
                continue
            num = bdm.base(label)
            user = f"Switch {num}"
            system = F.turnouts.get(user)
            if not system:
                raise CatsPanelError(f"switch {label}: tables.xml has no turnout {user} (its device-master row's bean)")
            if label in out:
                raise CatsPanelError(f"switch {label} is drawn twice on main and upper")
            thrown = half_legs.get(n, "C")  # a crossover half: its link leg toward the other half; else leg C
            if re.search(r"\d[AB]$", label.rstrip("*")) and n not in half_legs:
                _check_unpaired_half(band, n, d, label, why)
            closed = "C" if thrown == "B" else "B"
            prefix, addr = split_system_name(system)
            out[label] = SwitchBinding(normal=closed, routes=turnout_routes(prefix, addr, user, closed, thrown))
            block = own.get((level, label.rstrip("*")))
            if block:  # a half with an OS block of its own, as the lower level's halves (os_blocks)
                out[label]["block"] = block
            if d["kind"] == "dx" and dx_corners is not None:
                out[label]["corners"] = _dx_corner_blocks(label, num, dx_corners)
    return out


def _dx_corner_blocks(label: str, num: str, dx_corners: Mapping[str, Mapping[str, str]]) -> dict[str, str]:
    if num not in dx_corners:
        raise CatsPanelError(f"double crossover {label}: no corners found for it")
    return dict(bdm.xover_corners(num, dx_corners[num]), X=f"OS Switch {num}")


def _check_unpaired_half(band: Band, n: str, d: Mapping[str, Any], label: str, why: list[str]) -> None:
    """A lettered half (125B, or 125B* with an added branch) the plugin did not pair has its other half on another
    band: its leg C must lead to the link between the levels. CatsPanelError otherwise, with the plugin's reasons
    (`why`)."""
    s = band["strands"].get(legs_of(d).get("C"))
    far = (s["dst"][0] if s["src"][0] == n else s["src"][0]) if s else ""
    if not far.startswith("LINK:"):
        raise CatsPanelError(
            f"switch {label}: a crossover half the plugin pairs with no other half, and its "
            "leg C does not lead to the link between the levels" + (f" ({'; '.join(why)})" if why else "")
        )
