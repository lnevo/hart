"""The turnout each mast of masts.csv stands on (mast_turnouts), for the schematic plugin's mast check
(schematic.mast_check.check_masts), which build_layout_le.py runs on every level's masts."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from le_common import BuildError  # noqa: E402
from hartlib.layout import level_masts as level_masts_lib  # noqa: E402  masts.csv and its virtual masts


def mast_turnouts(rows: list[dict], facts: dict | None = None) -> dict[str, tuple[str | None, str]]:
    """{mast: (the turnout name the panel binds its switch by or None, its kind of slot)} of every mast of masts.csv,
    the turnout from its `switch`: a base level's (the lower level) through the device map's turnout row (`facts`,
    default device_map_as_built_reader.mast_facts: its jmri_name), an added level's (`rows`, read_level_masts) as the
    device map's turnout user name, "Switch <switch>" (le_names.level_names names those turnouts by it). Only a turnout
    mast has a switch; a virtual mast is an end bumper one. Stops on a mast given in both."""
    import device_map_as_built_reader as sdm

    if facts is None:
        try:
            facts = sdm.mast_facts()
        except sdm.LowerLevelMapError as exc:
            raise BuildError(f"lower level device map: {exc}") from exc
    name = level_masts_lib.PATH.name
    out = {mast: (f["turnout"] if f["kind"] == "turnout" else None, f["kind"]) for mast, f in facts.items()}
    both = sorted(set(facts) & {r["mast"] for r in rows})
    if both:
        raise BuildError(f"{name}: the base level's masts and the added levels' both give {', '.join(both)}")
    for r in rows:  # as le_names.level_masts gives each its kind of slot
        if level_masts_lib.is_level_virtual(r["system_name"]):
            out[r["mast"]] = (None, "end bumper")
        elif r["switch"]:
            out[r["mast"]] = (f"Switch {r['switch']}", "turnout")
        else:
            out[r["mast"]] = (None, "anchor")
    return out
