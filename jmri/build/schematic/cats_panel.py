"""build_cats_panel.py's desk bindings for every level: each switch's turnout and routes, each block's name, station,
discipline and occupancy sensor, each mast's JMRI name and template, and the main and upper masts placed on their
bands.

One builder for all three levels. A band's level says where its facts come from, never how a binding is made:

  level      band                         switches and OS blocks              blocks                    masts
  bound (1)  bound_bi (lower level)       switches.csv,                       cats_discipline blocks,     signals.json
                                          M2T turnouts (Facts.turnout_io)     M2S detectors             [lower]
  2 and 3    level_band (bdm.band_level)  the rows' turnouts (tables.xml),    the device master block rows,   main_upper_
                                          the drawing's crossover halves      virtual sensors           masts.csv

Every binding is made by the same helpers whatever its level: the schematic plugin's cats_devices (a switch's closed and
thrown legs and its close and throw IOSPECs, a block's OCCUPIEDSPEC / UNOCCUPIEDSPEC), block_entry (a block's name,
station plate and discipline) and mast_template (a mast's CATS template). The two sources stay apart until the device
master holds the lower level's switch legs and detectors as it holds main and upper's; reading them is the only level
difference left here.
"""

import sys
from collections.abc import Mapping
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_device_map as bdm  # noqa: E402  the device map's naming helpers (base, band_level)
from hartlib.layout import paths  # noqa: E402
from hartlib.core import paths as core_paths  # noqa: E402

hartlib.root.use("cats/scripts", core_paths.rel(paths.LAYOUT_SCRIPTS))
from cats_panel_facts import CatsPanelError  # noqa: E402
from schematic.cats_devices import split_system_name, switch_legs, turnout_routes  # noqa: E402

# The shapes every level shares and the bound level (the lower level), re-exported: build_cats_panel.py and the tests
# take them from here.
from cats_panel_shapes import (  # noqa: E402,F401
    LEVEL_SENSOR_PREFIX,
    MAIN_UPPER_DISCIPLINE,
    LOWER_LEVEL_DISCIPLINE,
    LOWER_LEVEL_SENSOR_PREFIX,
    LOWER_LEVEL_TURNOUT_PREFIX,
    block_entry,
    legs_of,
    level_band,
    level_bands,
    mast_template,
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
    half drawn commands and reports the turnout tables.xml holds as Switch <n> (its device-master row's bean), closed
    (NORMAL) and thrown on the legs the plugin gives (schematic.cats_devices.switch_legs); a crossover's halves, on one
    band or two, each take the one turnout.
    `dx_corners` ({switch number: {leg: Layout Editor corner}}, build_device_map.dx_corners) gives a double crossover
    a desk block per corner, named as the Layout Editor's (OS Switch <n>a to d, by the corner each leg reaches), and
    the middle of its X OS Switch <n>. A crossover half block_overrides.csv gives an OS block of its own
    (device_map_schematic.half_blocks: <n>A, OS Switch <n>a) is bound to it (`block`), as the lower level's halves
    are."""
    out: dict[str, SwitchBinding] = {}
    own = bdm.half_blocks()  # {(level, half's plan label): its OS block}: halves with blocks of their own
    for bi, band, _ in level_bands(bands, bound_bi):
        level = bdm.band_level(bands[bi][0])
        nodes = band["nodes"]
        for n, (closed, thrown) in switch_legs(band).items():
            d = nodes[n]
            label = str(d.get("label") or "")
            num = bdm.base(label)
            user = f"Switch {num}"
            system = F.turnouts.get(user)
            if not system:
                raise CatsPanelError(f"switch {label}: tables.xml has no turnout {user} (its device-master row's bean)")
            if label in out:
                raise CatsPanelError(f"switch {label} is drawn twice on main and upper")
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
