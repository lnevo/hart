"""le_structure, the Layout Editor panel structure: wiki/pipelines/schematic-panels.md"""

import copy
import sys
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic/tests", "jmri/build/schematic")

import le_common  # noqa: E402
import le_structure as S  # noqa: E402
from plugin_needed import skip_or_fail  # noqa: E402
from hartlib.layout import paths  # noqa: E402

PANEL = """<LayoutEditor name="HART Railroad">
  <layoutturnout ident="TO1" type="RH_TURNOUT" turnoutname="Switch 1" blockname="OS 1" xcen="100" ycen="100"
    xb="120" yb="100" xc="120" yc="110" connectaname="TG1" connectbname="TG2" connectcname="TG3"/>
  <tracksegment ident="TG1" blockname="Track A" connect1name="AG1" type1="POS_POINT" connect2name="TO1"
    type2="TURNOUT_A"/>
  <tracksegment ident="TG2" blockname="Track B" connect1name="TO1" type1="TURNOUT_B" connect2name="EB1"
    type2="POS_POINT"/>
  <tracksegment ident="TG3" blockname="Track C" connect1name="TO1" type1="TURNOUT_C" connect2name="AG2"
    type2="POS_POINT"/>
  <tracksegment ident="TG4" blockname="Track Z" connect1name="AG3" type1="POS_POINT" connect2name="AG1"
    type2="POS_POINT"/>
  <tracksegment ident="TG5" blockname="Track C" connect1name="AG2" type1="POS_POINT" connect2name="AG4"
    type2="POS_POINT" hidden="yes"/>
  <tracksegment ident="TG6" blockname="Track C" connect1name="AG4" type1="POS_POINT" connect2name="AG5"
    type2="POS_POINT"/>
  <positionablepoint ident="AG1" type="ANCHOR" x="60" y="100" connect1name="TG4" connect2name="TG1"
    eastboundsignalmast="Mast 2"/>
  <positionablepoint ident="AG2" type="ANCHOR" x="160" y="110" connect1name="TG3" connect2name="TG5"/>
  <positionablepoint ident="AG3" type="ANCHOR" x="20" y="100" connect1name="TG4"/>
  <positionablepoint ident="AG4" type="ANCHOR" x="160" y="300" connect1name="TG5" connect2name="TG6"/>
  <positionablepoint ident="AG5" type="ANCHOR" x="260" y="300" connect1name="TG6"/>
  <positionablepoint ident="EB1" type="END_BUMPER" x="200" y="100" connect1name="TG2" westboundsignalmast="Bumper B"/>
  <signalmasticon signalmast="Mast 2" x="60" y="90"/>
  <signalmasticon signalmast="Bumper B" x="200" y="90" hidden="yes"/>
  <positionablelabel text="B" size="12" x="150" y="85"/>
  <positionablelabel text="Z" size="12" x="30" y="85"/>
  <BlockContentsIcon blockcontents="Track B" x="150" y="105"/>
  <sensoricon sensor="SML Mode" x="5" y="5"/>
  <positionablelabel x="0" y="0"><icon url="preference:compass.png"/></positionablelabel>
</LayoutEditor>"""


class _Index:
    def __init__(self, le):
        self.le = le
        self.points = {p.get("ident"): p for p in le.findall("positionablepoint")}
        self.turnouts = {t.get("ident"): t for t in le.findall("layoutturnout")}
        self.segs = {s.get("ident"): s for s in le.findall("tracksegment")}

    def masts(self):
        out = []
        for p in self.points.values():
            for slot in ("east", "west"):
                m = p.get(f"{slot}boundsignalmast")
                if m:
                    ends = [
                        self.segs[p.get(f"connect{i}name")].get("blockname") for i in (1, 2) if p.get(f"connect{i}name")
                    ]
                    kind = "end bumper" if p.get("type") == "END_BUMPER" else "anchor"
                    out.append(dict(mast=m, kind=kind, slot=slot, facing=ends[0], protects=ends[1:]))
        return out

    def coords(self, name, kind):
        if kind == "POS_POINT":
            p = self.points[name]
            return (float(p.get("x")), float(p.get("y")))
        return self.leg_coords(self.turnouts[name], kind[-1])

    @staticmethod
    def leg_coords(t, leg):
        if leg in "BC":
            return (float(t.get(f"x{leg.lower()}")), float(t.get(f"y{leg.lower()}")))
        return (float(t.get("xcen")) - 20, float(t.get("ycen")))


FAKE_SLOTS = types.SimpleNamespace(Index=_Index)


def panel(text=PANEL):
    return ET.fromstring(text)


def moved(el, dx=37.0, dy=-11.0):
    out = copy.deepcopy(el)
    for e in out.iter():
        for a in ("x", "y", "xcen", "ycen", "xb", "yb", "xc", "yc"):
            if e.get(a) is not None:
                e.set(a, str(float(e.get(a)) + (dx if a.startswith("x") else dy)))
        for a, v in list(e.attrib.items()):
            if a == "ident" or a.startswith("connect"):
                e.set(a, "N" + v)
    return out


def struct(el):
    return S.structure(el, FAKE_SLOTS)


class StructureTest(unittest.TestCase):
    def test_coordinates_and_generated_idents_do_not_count(self):
        self.assertEqual(S.differences(struct(panel()), struct(moved(panel()))), [])

    def test_each_section_reads_its_facts(self):
        s = struct(panel())
        self.assertEqual(s["turnouts"], ["Switch 1 RH_TURNOUT: A OS 1 > Track A; B OS 1 > Track B; C OS 1 > Track C"])
        self.assertIn("Track A | Track Z via anchor", s["block graph"])
        self.assertIn("OS 1 | Track B via Switch 1 B", s["block graph"])
        self.assertIn("Mast 2 at anchor eastbound: faces Track Z, protects Track A; icon", s["masts"])
        self.assertIn("Bumper B at end bumper westbound: faces Track B, protects -; hidden icon", s["masts"])
        self.assertEqual(s["end bumpers"], ["Track B west Bumper B"])
        self.assertEqual(s["joins"], ["Track C: Track C | Track C"])
        self.assertEqual(s["labels"], ["'B' by Track B", "'Z' by Track Z"])
        self.assertEqual(s["block contents"], ["Track B"])
        self.assertEqual(s["items"], ["picture preference:compass.png", "sensor icon SML Mode"])

    def test_a_change_of_structure_is_named_by_section(self):
        cases = {
            "turnouts": PANEL.replace('type="RH_TURNOUT"', 'type="LH_TURNOUT"'),
            "block graph": PANEL.replace('blockname="Track Z"', 'blockname="Track A"'),
            "masts": PANEL.replace('eastboundsignalmast="Mast 2"', 'westboundsignalmast="Mast 2"'),
            "labels": PANEL.replace('text="B" size="12" x="150" y="85"', 'text="B" size="12" x="30" y="85"'),
            "block contents": PANEL.replace('<BlockContentsIcon blockcontents="Track B" x="150" y="105"/>', ""),
            "items": PANEL.replace('<sensoricon sensor="SML Mode" x="5" y="5"/>', ""),
            "joins": PANEL.replace(' hidden="yes"/>', "/>"),
            "end bumpers": PANEL.replace('westboundsignalmast="Bumper B"', ""),
        }
        for section, text in cases.items():
            with self.subTest(section):
                diff = S.differences(struct(panel()), struct(panel(text)))
                self.assertTrue(diff, section)
                self.assertTrue(any(line.startswith(f"{section}: ") for line in diff), diff)

    def test_a_fact_held_twice_counts_twice(self):
        twice = PANEL.replace("</LayoutEditor>", '<BlockContentsIcon blockcontents="Track B"/></LayoutEditor>')
        self.assertEqual(S.differences(struct(panel()), struct(panel(twice))), ["block contents: + Track B"])

    def test_a_missing_panel_or_file_is_an_error(self):
        with self.assertRaisesRegex(S.StructureError, "nope.xml"):
            S.read_panel(Path("/nope/nope.xml"))


class LivePanelTest(unittest.TestCase):
    def setUp(self) -> None:
        try:
            le_common.plugin()
        except le_common.BuildError as exc:
            skip_or_fail(exc)

    def test_the_live_panel_moved_keeps_its_structure(self):
        slots = le_common.slots_module()
        live = S.read_panel(paths.REPO_TABLES_XML)
        self.assertEqual(S.differences(S.structure(live, slots), S.structure(moved(live, 5.0, 3.0), slots)), [])

    def test_a_turnout_on_another_block_is_a_change_in_the_live_panel(self):
        slots = le_common.slots_module()
        live = S.read_panel(paths.REPO_TABLES_XML)
        other = copy.deepcopy(live)
        t = next(t for t in other.findall("layoutturnout") if t.get("turnoutname") == "Switch 107")
        t.set("blockname", "OS Switch 109")
        diff = S.differences(S.structure(live, slots), S.structure(other, slots))
        self.assertIn("turnouts: - Switch 107 LH_TURNOUT", "\n".join(diff))


if __name__ == "__main__":
    unittest.main()
