"""build_device_map.py loaded once, with control points and rows: wiki/decisions/ADR-028-main-upper-virtual-devices.md"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SPEC = importlib.util.spec_from_file_location("build_device_map", ROOT / "jmri/build/schematic/build_device_map.py")
BD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BD)
R = BD.railroad


def cp(name, level, *switches):
    """An in-memory main or upper interlocking, its control point (an interlockings.csv row)."""
    return R.Interlocking(0, level, name, switches, "West")


def rows():
    """The main and upper rows the builder wrote into the master (hartlib.layout.devices.device_map_lines)."""
    return [r for _n, r in BD.devices.device_map_lines(("2", "3"), BD.OUT)]


def track(name, a, b=None, row=0, trial=None, loop=False, legs=("B", "A")):
    """An in-memory track entry as plan_tracks.tracks gives them: between switches a and b, or a spur when b is None;
    `legs` the legs it leaves a and b by (its plan_ends, which order parallel tracks)."""
    return dict(
        name=name,
        ends=(("sw", a), ("sw", b) if b else ("bumper", None)),
        row=row,
        plan_ends=(a + legs[0], b + legs[1] if b else "end"),
        trial=trial or [f"Track e{row}"],
        loop=loop,
    )
