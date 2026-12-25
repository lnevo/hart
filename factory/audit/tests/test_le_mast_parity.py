"""Mast parity between the hand-drawn "HART Railroad" panel, as its masts are frozen in
jmri/layouts/hart/data/schematic/staging_le/masts.csv (retired) and now kept in the staging device map's form
(schematic/masts.csv, staging_device_map.mast_facts), and the generated panel of the three-level cut-over
candidate (staging), whose name is "HART Railroad".

Signal Mast Logic discovery, the Dispatcher System and Entry/Exit never read a mast icon: they read the slot a mast
is bound in and resolve its facing block (where the train stands when it reads the mast) and protected blocks (what
it guards). The generated panel replaces the hand-drawn one, so every staging mast must resolve to the same blocks,
from the same kind of slot, on both panels.

The rule, as JMRI 5.16 applies it (LayoutBlockManager.getFacingBlockByBeanByPanel and
getProtectingBlocksByBeanByPanel, LayoutEditorTools.isAtWestEndOfAnchor, LayoutTurnout.getProtectedBlocks; the
jmri-sml-nx skill's "Anchors: which slot", "End bumpers: which slot" and "Turnouts and crossings"), is implemented
once in the schematic-maps plugin's slots.py and read here from the XML of each panel:
- anchor or end bumper: JMRI compares the far ends of the point's two tracks (a bumper: the far end and the bumper);
  a gap more than twice as wide as tall is horizontal (west is left), more than twice as tall as wide is vertical
  (west is up), otherwise horizontal. An east bound mast faces the west track and protects the east track; a west
  bound mast the reverse. A bumper mast protects nothing.
- turnout leg X: faces the block of the track on X and protects the turnout's (leg) block, or, when that track is
  in the turnout's own block, the blocks beyond (crossovers pair A with C and B with D by type).

These checks read the three-level build (the all-levels viewing trial they also read
is retired). The staging-only drawing (levels staging) ends both helix tracks at end bumpers as live, so there every mast matches exactly, with no exception (test_le_cutover.py).
"""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import test_build_layout_le as T  # noqa: E402  the candidate is built once for every module

B = T.B
tables, paths = T.tables, T.paths


def masts_by_name(ix) -> dict:
    out = {}
    for m in ix.masts():
        if m["mast"] in out:
            raise AssertionError(f"mast {m['mast']} bound in two slots")
        out[m["mast"]] = m
    return out


class MastParity(unittest.TestCase):
    """The checks on the three-level cut-over candidate, whose panel is "HART Railroad"."""

    PANEL = "HART Railroad"

    @classmethod
    def setUpClass(cls) -> None:
        cls.data, cls.P, _names, _bands = T.built()
        cls.slots = B.slots_module()
        cls.root = tables.loads(cls.data).root
        cls.gen_le = tables.layout_editor(cls.root, cls.PANEL)
        # the staging masts' facts in the device map's form (masts.csv's staging rows): slot kind, blocks,
        # hidden, and a turnout mast's turnout
        cls.frozen = B.sdm.mast_facts()
        cls.live = {
            n: dict(
                mast=n,
                kind=m["kind"],
                facing=m["facing"],
                protects=m["protects"],
                **({"turnout": m["turnout"]} if m["kind"] == "turnout" else {}),
            )
            for n, m in cls.frozen.items()
        }
        cls.gen_ix = cls.slots.Index(cls.gen_le)
        cls.gen = masts_by_name(cls.gen_ix)

    def test_every_mast_is_placed_once(self) -> None:
        # staging's live masts and the main and upper control-point masts (masts.csv)
        level = {r["mast"] for r in B.read_level_masts()}
        self.assertEqual(set(self.gen), set(self.live) | level)
        self.assertFalse(set(self.live) & level)
        self.assertEqual(self.P.unplaced, [])

    def test_icons_beside_the_track_on_the_right_of_the_train(self) -> None:
        icons = {}
        for icon in self.gen_le.findall("signalmasticon"):
            self.assertNotIn(icon.get("signalmast"), icons, "two icons for one mast")
            icons[icon.get("signalmast")] = icon
        self.assertEqual(set(icons), set(self.gen))
        # hidden for a virtual mast (staging_device_map.mast_facts), as every icon of it was on the hand-drawn panel
        live_hidden = {n: "yes" if m["hidden"] else "no" for n, m in self.frozen.items()}
        # and for a main or upper virtual mast, a destination at a buffer stop (mast_plan)
        from hartlib.layout import level_masts

        live_hidden |= {
            r["mast"]: "yes" for r in level_masts.read(levels=(2, 3)) if level_masts.is_level_virtual(r["system_name"])
        }
        size = {m["mast"]: m["box"][2:] for m in self.P.masts}
        for name, m in sorted(self.gen.items()):
            with self.subTest(mast=name):
                icon = icons[name]
                self.assertEqual(icon.get("hidden"), live_hidden.get(name, "no"))
                p, d = self.gen_ix.travel(m["kind"], m["ident"], m["slot"])
                bw, bh = size[name]
                c = (float(icon.get("x")) + bw / 2, float(icon.get("y")) + bh / 2)
                v = (c[0] - p[0], c[1] - p[1])
                right = (-d[1], d[0])  # the train's right hand, y growing down
                across = v[0] * right[0] + v[1] * right[1]
                along = v[0] * d[0] + v[1] * d[1]
                self.assertGreater(across, 4, "on the right-hand side of the train")
                self.assertLessEqual(across, 20, "close to the rail")
                self.assertLess(along, 0, "before the boundary, where the train reads it")
                deg = math.degrees(math.atan2(d[0], -d[1])) % 360
                gap = abs((float(icon.get("degrees")) - deg + 180) % 360 - 180)
                self.assertLessEqual(gap, 3.5, "turned to the direction of travel")


if __name__ == "__main__":
    unittest.main()
