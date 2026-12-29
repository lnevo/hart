"""The masts of every level, pinned mast by mast (archive/history/wiki/projects/level-unification-handoff.md, Masts). Two views:

- the committed mast file (masts.csv, every level with its `level` column: hartlib.layout.level_masts.FIELDS), read as plain CSV,
  so the pins do not depend on how the device maps are laid out;
- the one mast process's own output over the committed plan, under RepoReadOnly: build_masts.build() (the lower level's
  masts by device_map_as_built_masts, with the owner's names) for the lower level and build_device_map.plan_masts
  (mast_plan.plan, the function build() calls) for main and upper.

A change here is a change to where masts stand or what they show, which needs the owner's approval of the panel.
The rules the pins hold (ADR-024):
  running track is by rule, so the lower level's 6LA and 8RA on Scale are searchlights;
  virtual masts stand only as destinations (on the lower level 4LA, 4LB, 10LA, 10LB and 12L);
  a home mast stands at its switch where the switch's OS block ends there (the lower level's 8RA at Switch 7). Main and
  upper's links are parts of OS blocks but JMRI blocks of their own, so the masts facing them face the links;
  two masts of one number and direction are lettered A and B in the plan order of the tracks they face
  (plan_tracks.letter_order), not by drawn row. The lower level's 6L and 8R pairs keep
  their letters as owner names in the field file.
archive/history/wiki/STATUS_LOG.md and git log record when each of these changed.
"""

from __future__ import annotations

import contextlib
import csv
import re
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")  # repo_read_only.py

import build_device_map as bdm  # noqa: E402
import build_masts as bsm  # noqa: E402
import mast_rule  # noqa: E402  reaches_signal, patched out to see every mast the rule would place
from hartlib.layout import level_masts  # noqa: E402
from plugin_needed import skip_or_fail  # noqa: E402
from repo_read_only import RepoReadOnly  # noqa: E402

# (mast without "Mast ", kind, heads, switch, facing, protects, dir) of the visible masts; heads 2 means Top and Bottom
LOWER_LEVEL_VISIBLE = (
    ("2L", "one-searchlight", 1, "1", "Track Brick-Plane", "OS Switch 1", "west"),
    ("2R", "two-searchlight", 2, "1", "Track Main West", "OS Switch 1", "east"),
    ("4LA", "one-low", 1, "3", "Track W-1", "OS Switch 3", "west"),
    ("4LB", "one-low", 1, "3", "Track W-2", "OS Switch 3", "west"),
    ("6LA", "one-searchlight", 1, "5", "Track Scale", "OS Switch 5", "west"),
    ("6LB", "one-searchlight", 1, "5", "Track East Ext", "OS Switch 5", "west"),
    ("6R", "two-searchlight", 2, "5", "Track Brick-Plane", "OS Switch 5", "east"),
    ("8LA", "two-low", 2, "7", "Track Barn", "OS Switch 7", "west"),
    ("8LB", "one-searchlight", 1, "7", "Track Main East", "OS Switch 7b", "west"),
    ("8RA", "one-searchlight", 1, "7", "Track Scale", "OS Switch 7", "east"),
    ("8RB", "two-searchlight", 2, "7", "Track East Ext", "OS Switch 7b", "east"),
    ("24L", "one-searchlight", 1, "23", "Track West Ext", "OS Switch 23a", "west"),
    ("24RA", "two-searchlight", 2, "23", "Track Main West", "OS Switch 23a", "east"),
    ("24RB", "one-low", 1, "23", "Track S-R", "OS Switch 23b", "east"),
    ("32R", "one-low", 1, "31", "Track 29-31", "OS Switch 31", "east"),  # a part, its own JMRI block
    ("34L", "two-searchlight", 2, "33", "Track East Lead", "OS Switch 33", "west"),
    ("34R", "one-searchlight", 1, "33", "Track Main East", "OS Switch 33", "east"),
    ("36RA", "two-searchlight", 2, "35", "Track West Ext", "OS Switch 35b", "east"),
    ("36RB", "two-searchlight", 2, "35", "Track East Lead", "OS Switch 35a", "east"),
    ("38LA", "one-searchlight", 1, "37", "Track Helix Inner", "OS Switch 37", "west"),
    ("38LB", "one-searchlight", 1, "37", "Track K-2", "OS Switch 37", "west"),
    ("40LA", "two-searchlight", 2, "39", "Track K-1", "OS Switch 39", "west"),
    ("40LB", "two-searchlight", 2, "39", "Track Helix Outer", "OS Switch 39", "west"),
    ("82", "one-searchlight", 1, "", "Track K-2", "Track K-1", "east"),
    ("81", "one-searchlight", 1, "", "Track K-1", "Track K-2", "west"),
)
# (mast, switch, facing, protects, dir) of the virtual masts (IF$vsm, one-low, no heads)
LOWER_LEVEL_VIRTUAL = (
    ("Bumper W-1", "", "Track W-1", "", "east"),
    ("Bumper W-2", "", "Track W-2", "", "east"),
    ("Bumper EH-2", "", "Track EH-2", "", "west"),
    ("Bumper EH-3", "", "Track EH-3", "", "west"),
    ("Bumper EH-1", "", "Track EH-1", "", "west"),
)
MAIN_UPPER_VISIBLE = (
    ("102LA", "one-searchlight", 1, "101", "Track 101-105", "OS Switch 101", "west"),
    ("102LB", "one-low", 1, "101", "Track 101-103", "OS Switch 101", "west"),
    ("102R", "two-searchlight", 2, "101", "Track Helix Outer", "OS Switch 101", "east"),
    ("106L", "two-searchlight", 2, "105", "Track 105-107", "OS Switch 105", "west"),
    ("106RA", "one-searchlight", 1, "105", "Track 101-105", "OS Switch 105", "east"),
    ("106RB", "one-low", 1, "105", "Track 103-105", "OS Switch 105", "east"),
    ("108R", "two-searchlight", 2, "107", "Track 105-107", "OS Switch 107", "east"),
    ("110LA", "one-searchlight", 1, "109", "Track 109-115", "OS Switch 109", "west"),
    ("110LB", "one-low", 1, "109", "Track 109-111", "OS Switch 109", "west"),
    ("116LA", "one-searchlight", 1, "115", "Track 115-121", "OS Switch 115", "west"),
    ("116LB", "one-low", 1, "115", "Track 115-119", "OS Switch 115", "west"),
    ("116R", "two-searchlight", 2, "115", "Track 109-115", "OS Switch 115", "east"),
    ("122L", "two-searchlight", 2, "121", "Track 121-123", "OS Switch 121", "west"),
    ("122RA", "one-searchlight", 1, "121", "Track 115-121", "OS Switch 121", "east"),
    ("122RB", "one-low", 1, "121", "Track 119-121", "OS Switch 121", "east"),
    ("124R", "two-searchlight", 2, "123", "Track 121-123", "OS Switch 123", "east"),
    ("126LA", "two-searchlight", 2, "125", "Track Helix Inner", "OS Switch 125", "west"),
    ("126LB", "two-low", 2, "125", "Track 125-127", "OS Switch 125", "west"),
)
MAIN_UPPER_VIRTUAL = (
    ("Bumper 103 Spur", "", "Track 103 Spur", "", "west"),
    ("Bumper 107 Spur", "", "Track 107 Spur", "", "east"),
    ("Bumper 111 Spur 1", "", "Track 111 Spur 1", "", "east"),
    ("Bumper 111 Spur 2", "", "Track 111 Spur 2", "", "east"),
    ("Bumper 113 Spur 1", "", "Track 113 Spur 1", "", "west"),
    ("Bumper 113 Spur 2", "", "Track 113 Spur 2", "", "west"),
    ("Bumper 117 Spur", "", "Track 117 Spur", "", "west"),
    ("Bumper 123 Spur", "", "Track 123 Spur", "", "west"),
    ("Bumper 137 Spur 1", "", "Track 137 Spur 1", "", "east"),
    ("Bumper 137 Spur 2", "", "Track 137 Spur 2", "", "east"),
    ("Bumper 143 Spur 1", "", "Track 143 Spur 1", "", "east"),
    ("Bumper 143 Spur 2", "", "Track 143 Spur 2", "", "east"),
    ("Bumper 145 Spur 1", "", "Track 145 Spur 1", "", "east"),
    ("Bumper 145 Spur 2", "", "Track 145 Spur 2", "", "east"),
)
INTERMEDIATES = {"81", "82"}

SYSTEM = re.compile(r"IF\$(shsm|vsm):basic:([\w-]+)\(")


LOWER, MAIN_UPPER = {"1"}, {"2", "3"}


def file_masts(path: Path, levels: set) -> tuple[list, list]:
    """(visible, virtual) pins of the committed mast file's rows of `levels`, one per row (a duplicated row shows), in
    the shape of the tables above. Fails on a system name
    that is no basic SignalHeadSignalMast or VirtualSignalMast."""
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != list(level_masts.FIELDS):
            raise AssertionError(f"{path.name}: columns {reader.fieldnames}, not {list(level_masts.FIELDS)}")
        rows = [r for r in reader if r["level"] in levels]
    visible, virtual = [], []
    for r in rows:
        hit = SYSTEM.match(r["system_name"])
        if not hit:
            raise AssertionError(f"{path.name}: {r['mast']} has system name {r['system_name']!r}")
        name = r["mast"].removeprefix("Mast ")
        heads = len([h for h in r["head_system_names"].split(";") if h])
        if hit.group(1) == "vsm":
            if (hit.group(2), heads) != ("one-low", 0):
                raise AssertionError(f"{path.name}: virtual {r['mast']} is {hit.group(2)} with {heads} heads")
            virtual.append((name, r["switch"], r["facing"], r["protects"], r["dir"]))
        else:
            visible.append((name, hit.group(2), heads, r["switch"], r["facing"], r["protects"], r["dir"]))
    return visible, virtual


class CommittedMastFiles(unittest.TestCase):
    """The committed mast files hold exactly the pinned masts (no plugin needed)."""

    def test_staging(self):
        visible, virtual = file_masts(level_masts.PATH, LOWER)
        self.assertEqual(sorted(visible), sorted(LOWER_LEVEL_VISIBLE))
        self.assertEqual(sorted(virtual), sorted(LOWER_LEVEL_VIRTUAL))

    def test_main_and_upper(self):
        visible, virtual = file_masts(level_masts.PATH, MAIN_UPPER)
        self.assertEqual(sorted(visible), sorted(MAIN_UPPER_VISIBLE))
        self.assertEqual(sorted(virtual), sorted(MAIN_UPPER_VIRTUAL))

    def test_mast_names_are_unique_on_every_level(self):
        names = [r[0] for part in file_masts(level_masts.PATH, LOWER | MAIN_UPPER) for r in part]
        self.assertEqual(len(names), len(set(names)), "masts.csv: a mast name is given twice")

    def test_virtual_mast_counts_per_level(self):
        self.assertEqual(len(file_masts(level_masts.PATH, LOWER)[1]), 5)
        levels = [
            level_masts.virtual_level(r["system_name"])
            for r in level_masts.read(levels=(2, 3))
            if r["system_name"].startswith("IF$vsm:")
        ]
        self.assertEqual((levels.count(2), levels.count(3)), (14, 0))  # by each level's ordinal thousand

    def test_the_intermediates_stand_at_no_switch_and_show_high(self):
        for table in (LOWER_LEVEL_VISIBLE, MAIN_UPPER_VISIBLE):
            for name, kind, heads, switch, *_ in table:
                if name in INTERMEDIATES:
                    self.assertEqual((kind, heads, switch), ("one-searchlight", 1, ""), name)
        got = {r[0] for t in (LOWER_LEVEL_VISIBLE, MAIN_UPPER_VISIBLE) for r in t if r[0] in INTERMEDIATES}
        self.assertEqual(got, INTERMEDIATES)


def main_upper_rule(no_pruning: bool = False) -> dict:
    """mast_plan.plan's main and upper masts over the committed plan, through build_device_map.plan_masts, the
    function build() calls. `no_pruning` turns reaches_signal off, to show what it leaves out."""
    import build_layout_le as bl

    try:
        bands, joined, runs, corners = bdm.solve()
    except bl.BuildError as exc:
        skip_or_fail(exc, "the rule pins")
    rr = bdm.railroad.Railroad(bdm.sources(), upto="inputs")
    found = bdm.named_tracks(bands, joined, runs, rr.plan_overrides.data)
    switches = bdm.railroad.join_main_upper(rr.level_control_points, rr.local_switches, bdm.SWITCHES.name)
    cp_of = {s: sw.cp for s, sw in switches.items() if sw.cp}
    with contextlib.ExitStack() as stack:
        if no_pruning:
            stack.enter_context(unittest.mock.patch.object(mast_rule, "reaches_signal", lambda *a, **k: True))
        planned, _corners, _split, _layer = bdm.plan_masts(bdm.Drawing(bands, joined, runs, corners), found, cp_of)
    return planned


class SignalsNameTracksAsTheDeviceMap(RepoReadOnly, unittest.TestCase):
    def test_build_signals_takes_the_device_maps_named_tracks(self):
        """build_signals.main_upper_rows names its tracks with build_device_map.named_tracks (the name store, then the
        rule), so a stored main or upper name cannot give the signals other track names than the device map's."""
        import build_layout_le as bl
        import build_signals as bs

        try:
            bdm.solve()
        except bl.BuildError as exc:
            skip_or_fail(exc, "the rule pins")
        calls = []
        real = bdm.named_tracks

        def spy(*a, **k):
            calls.append(a)
            return real(*a, **k)

        with unittest.mock.patch.object(bdm, "named_tracks", spy):
            rows = bs.main_upper_rows()
        self.assertTrue(calls)
        self.assertTrue(rows)


class RuleOutput(RepoReadOnly, unittest.TestCase):
    """The rule over the committed plan gives the pinned masts (needs the plugin at its pinned commit; skipped
    without it). Data checks: a failure can mean the plan changed, not the code."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            bsm.lc.plugin()
        except bsm.lc.BuildError as exc:
            skip_or_fail(exc, "the rule pins")
        _want, cls.gen, cls.virtual = bsm.build()
        cls.planned = main_upper_rule()
        cls.mu = cls.planned["home"] + cls.planned["intermediates"]

    def test_staging_visible(self):
        got = [
            (m["mast"].removeprefix("Mast "), m["kind"], m["heads"], m["switch"], m["facing"], m["protects"], m["dir"])
            for m in self.gen
        ]
        self.assertEqual(sorted(got), sorted(LOWER_LEVEL_VISIBLE))

    def test_staging_virtual(self):
        got = [
            (m["mast"].removeprefix("Mast "), m["switch"], m["facing"], m["protects"], m["dir"]) for m in self.virtual
        ]
        self.assertEqual(sorted(got), sorted(LOWER_LEVEL_VIRTUAL))

    def test_main_and_upper_visible(self):
        # a home mast's facing is its track's block (half), its protects the switch's OS block or, at a double
        # crossover, its corner block; an intermediate names both blocks
        got = [
            (
                m["name"],
                m["kind"],
                m["heads"],
                m["switch"],
                m["facing"],
                m["protects"] or f"OS Switch {m['switch']}",
                m["dir"],
            )
            for m in self.planned["home"]
        ]
        got += [
            (m["name"], "one-searchlight", 1, "", m["facing"], m["protects"], m["dir"])
            for m in self.planned["intermediates"]
        ]
        # the rule names a crossover half's switch; build_masts finds the half's own OS block from the mast's ID
        # (test_masts_file), so here a half block (block_overrides.csv crossover_half) reads as its switch's
        halves = set(bdm.half_blocks().values())
        want = [r[:5] + (f"OS Switch {r[3]}" if r[5] in halves else r[5], r[6]) for r in MAIN_UPPER_VISIBLE]
        self.assertEqual(sorted(got), sorted(want))

    def test_main_and_upper_virtual(self):
        got = [(m["name"], "", m["facing"], "", m["dir"]) for m in self.planned["virtual"]]
        self.assertEqual(sorted(got), sorted(MAIN_UPPER_VIRTUAL))

    def test_each_virtual_mast_is_a_destination_of_a_visible_mast(self):
        visible = {m["name"] for m in self.mu}
        for m in self.planned["virtual"]:
            self.assertTrue(m["needed_by"] and set(m["needed_by"]) <= visible, m["name"])

    def test_the_rule_gives_no_name_twice(self):
        for names in (
            [m["name"] for m in self.mu + self.planned["virtual"]],
            [m["mast"] for m in self.gen + self.virtual],
        ):
            self.assertEqual(len(names), len(set(names)), "a mast name is given twice")

    def test_the_reaches_signal_pruning_drops_no_mast_of_this_plan(self):
        """Every main level home mast reaches a signal or a bumper, so the rule without the pruning gives the same."""
        unpruned = {m["name"] for m in main_upper_rule(no_pruning=True)["home"]}
        self.assertEqual({m["name"] for m in self.planned["home"]}, unpruned)


if __name__ == "__main__":
    unittest.main()
