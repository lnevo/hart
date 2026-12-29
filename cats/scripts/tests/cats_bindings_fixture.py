"""The made-up bands, facts and device rows the build_cats_panel.py tests share (wiki/pipelines/cats-panels.md)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

root.use("jmri/build/schematic")
import build_cats_panel as B  # noqa: E402
from layout_facts import Leg, Switch  # noqa: E402


def node(label, alias, ins, outs, kind="switch"):
    return {"kind": kind, "label": label, "alias": alias, "ins": ins, "outs": outs}


def strand(src, dst, name="", trial=None):
    """A drawn strand; `trial` its switch-and-leg trial key, as cats_panel.name_loop_halves keys a main or upper
    strand (strand_keys.band_refs)."""
    return {"src": src, "dst": dst, "name": name, **({"trial": trial} if trial else {})}


def named(b) -> dict:
    """The name store's names of a hand-built band's strands, as cats_panel.lower_level_names gives the real band's: the
    test bands keep them in their strands' `name`, which the code under test no longer reads."""
    return {sid: st["name"] for sid, st in b["strands"].items() if st.get("name")}


def band():
    nodes = {
        "N1": node("1", "T1", {"A": "w"}, {"B": "s12", "C": "y"}),
        "N2a": node("2", "2a", {"A": "s12"}, {"B": "m", "C": "x"}),
        "N2b": node("2", "2b", {"A": "loop0", "C": "x"}, {"B": "e"}),
        "turn": node("", "", {}, {0: "loop0", 1: "loop1"}, kind="turnR"),
        "END:w": node("", "", {}, {}, kind="end"),
        "END:y": node("", "", {}, {}, kind="end"),
        "END:m": node("", "", {}, {}, kind="end"),
        "END:e": node("", "", {}, {}, kind="end"),
        "END:l": node("", "", {}, {}, kind="end"),
    }
    strands = {
        "w": strand(("END:w", "E"), ("N1", "A"), "West"),
        "y": strand(("N1", "C"), ("END:y", "E"), "Yard"),
        "s12": strand(("N1", "B"), ("N2a", "A")),
        "m": strand(("N2a", "B"), ("END:m", "E"), "Main"),
        "x": strand(("N2a", "C"), ("N2b", "C")),
        "e": strand(("N2b", "B"), ("END:e", "E"), "East"),
        "loop0": strand(("N2b", "A"), ("turn", 0)),
        "loop1": strand(("turn", 1), ("END:l", "E"), "Loop"),
    }
    return {"nodes": nodes, "strands": strands}


# the lower level tracks (device_map_as_built_reader.lower_level_chains): TO1 leg B to TO2 leg A holds
# OS Switch 1 then OS Switch 2a
CHAINS = [
    {"ends": [("TO1", "B"), ("TO2", "A")], "blocks": ["OS Switch 1", "OS Switch 2a"]},
    {"ends": [("TO1", "C"), ("END", "EB1")], "blocks": ["Track Yard"]},
    {"ends": [("TO2", "B"), ("TO3", "A")], "blocks": ["Track Main"]},
]


def facts(**kw):
    switches = {
        1: Switch(1, "1", "TO1", False, 1, True, (Leg("OS Switch 1", "OS Switch 2a", "Track Yard"),)),
        2: Switch(
            2,
            "1",
            "TO2",
            True,
            2,
            True,
            (
                Leg("OS Switch 2a", "Track Main", "OS Switch 2b", "os:2:A-1B"),
                Leg("OS Switch 2b", "Track East", "OS Switch 2a", "os:2:A-loop"),
            ),
        ),
    }
    occupancy = {
        n: (str(i), "BS " + n)
        for i, n in enumerate(
            [
                "OS Switch 1",
                "OS Switch 2a",
                "OS Switch 2b",
                "Track West",
                "Track Yard",
                "Track Main",
                "Track East",
                "Track Loop",
            ]
        )
    }
    f = B.Facts(
        switches=switches,
        turnout_io={"TO1": ("11", "Switch 1"), "TO2": ("12", "Switch 2")},
        occupancy=occupancy,
        discipline={},
        layout=B.LowerLevelTracks(CHAINS),
        templates={"Mast 1L": "single"},
        masts={"Mast 1L"},
        half_letters={("1", "os:2:A-1B"): "a", ("1", "os:2:A-loop"): "b"},
    )
    for k, v in kw.items():
        setattr(f, k, v)
    return f


def block(*trial):
    """A main level block row of the device map holding the schematic tracks `trial`."""
    return B.railroad.DeviceRow(level=2, layer="block", user_name="", role="track", trial_name=", ".join(trial))


def occupancy(user, jmri, block, role, planned=""):
    """A main level occupancy row: the block it serves (its blocks column), its virtual sensor and planned detector."""
    return B.railroad.DeviceRow(
        level=2, layer="occupancy", user_name=user, role=role, jmri_name=jmri, system_name=planned, blocks=block
    )


def device():
    rows = [
        occupancy("BS Switch 101", "IS:HART:C3:B:OS101", "OS Switch 101", "os", "M2S3300"),
        occupancy("BS Switch 103", "IS:HART:C3:B:OS103", "OS Switch 103", "os"),
        occupancy("BS 101-111", "IS:HART:C3:B:101-111", "Track 101-111", "track", "M2S3306"),
    ]
    return B.DeviceMap(
        rows=rows,
        blocks={
            "OS Switch 101": block("OS Switch 101"),
            "OS Switch 103": block("OS Switch 103"),
            "Track 101-111": block("Track 101BC-end"),
            "Track 101-103": block("Track 101AC-103AA"),
            "Track 135-H1": block("Track 101AB-end #1", "Track 101AB-end #2"),
        },
    )


def fit():
    """The cells the desks must fit, from the page's cats_window."""
    return desk_options()["fit"]


def desk_options():
    cats = plugin_cats()  # skips without the plugin
    s = B.pd.solved_sheet(B.plugin_modules(B.pd.plugin())[1])
    return B.desk_options(cats, s.opts, s.bands)


def plugin_cats():
    try:
        return B.plugin_modules(B.pd.plugin())[0]
    except B.pd.PluginMissing as e:
        raise unittest.SkipTest(f"no plugin: {e}") from e
