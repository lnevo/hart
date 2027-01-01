"""cats_panel.py's shapes of the bindings, the same on every level (block_entry, mast_template), and the prefixes and
disciplines they are made with; cats_panel.py re-exports every name. The IOSPECs are schematic.cats_devices'."""

import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_device_map as bdm  # noqa: E402  the device map's naming helpers (base, band_level, natural)
from hartlib.layout.cats import station_plate  # noqa: E402

from cats_panel_facts import mast_type  # noqa: E402

# Main and upper: CTC on the CTC desk, CATS holds their signals and releases them; ABS on the twin
MAIN_UPPER_DISCIPLINE = "CTC"
# The discipline of a lower level block with no cats_discipline in the device master (hartlib.layout.occupancy_bindings)
LOWER_LEVEL_DISCIPLINE = "CTC"
# The lower level turnouts and detectors: LCOS over MQTT (M2T, M2S)
LOWER_LEVEL_TURNOUT_PREFIX = "M2T"
LOWER_LEVEL_SENSOR_PREFIX = "M2S"
# A main or upper switch is commanded and reported by the turnout tables.xml holds under its user name, Switch <n>:
# its device-master row's bean (hartlib.layout.tables_build.bean_name, the row's jmri_name; internal until the plant is
# wired, hartlib.layout.level_devices), so a swap to a physical turnout is one row edit (ADR-028) and the desk follows it.
# It is closed on the drawn leg B: the Layout Editor builder gives these levels no normal leg, so the plugin draws leg
# B as the route the turnout's closed state sets (continuing 2 when leg B is Layout Editor leg B, 4 when it is leg
# C), as the desk's NORMAL is leg B.
LEVEL_SENSOR_PREFIX = "IS"  # a main or upper block's virtual occupancy sensor (IS:HART:C3:B:...)


# --- every level: the shapes of the bindings -------------------------------------------------------------------


def legs_of(d):
    """{leg: strand} of a drawn node, its in and out legs together."""
    return d["ins"] | d["outs"]


def level_band(bands, bi, bound_bi) -> bool:
    """True for band `bi` when it is a main or upper band (bdm.band_level by its title), not the bound one."""
    return bi != bound_bi and bool(bdm.band_level(bands[bi][0]))


def level_bands(bands, bound_bi):
    """[(band index, band, options)] of the main and upper bands."""
    return [(bi, band, opts) for bi, (_title, band, opts) in enumerate(bands) if level_band(bands, bi, bound_bi)]


def block_entry(panel_name, name, discipline, plate=None) -> dict:
    """A desk block's binding before its sensor: the JMRI block `name` it takes (left out when it is the panel name
    `panel_name`), its station plate (`plate`, else station_plate of the name) and its CATS discipline."""
    e = {"name": name, "station": plate or station_plate(name), "discipline": discipline}
    if name == panel_name:
        del e["name"]
    return e


def mast_template(name, F, by_type):
    """The CATS template of mast `name` on any level: its own row in signal_head_plan.csv (a wired mast) wins, else
    the one masts of its appearance type take (`by_type`, template_by_type), by its system name in tables.xml; None
    when neither. One rule for every level: a main or upper mast given a row of its own takes that row's template."""
    return F.templates.get(name) or by_type.get(mast_type(F.mast_system.get(name)))
