"""The plan overrides name junctions the way the railroad does, not by the plan's part numbers where the plan has a
better handle: the milepost route names crossover 35's half by its track (35@East Lead), and the three-way's halves are
named by their part ids. Needs the schematic-maps plugin for the lookups (skipped without it)."""

import csv
import json
import re
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import publish_draft as pd  # noqa: E402
from hartlib.layout import layer_files, relabel_places, track_names  # noqa: E402

STAGING = layer_files.merged_section("staging", pd.DATA)
MAIN_UPPER = layer_files.merged_section("main_upper", pd.DATA)
PREFS = layer_files.dumps(layer_files.read("preferences", "main_upper", pd.DATA))
PART = re.compile(r"T\d+")
PART_REF = re.compile(r"T\d+|TO_\w+-\d")  # a plan part number or a three-way's part id


def strings(node):
    """Every string in a parsed JSON value, keys and values alike, comment entries (keys starting with _) left out."""
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from strings(item)
    elif isinstance(node, dict):
        for key, value in node.items():
            if not key.startswith("_"):
                yield key
                yield from strings(value)


def outside_relabel(overrides):
    """The overrides without the relabel edit, the one place that may hold a plan part number (an alias)."""
    return [e for e in overrides["edits"] if e["op"] != "relabel"] + [v for k, v in overrides.items() if k != "edits"]


class Refs(unittest.TestCase):
    def test_the_milepost_route_names_no_part_number(self):
        names = {n for hop in STAGING["milepost_route"] for n in hop}
        self.assertEqual([n for n in names if PART.fullmatch(n)], [])
        self.assertIn("35@East Lead", names)

    def test_the_relabel_places_are_the_switches_the_graph_has(self):
        for name, overrides in (("staging", STAGING), ("main_upper", MAIN_UPPER)):
            nodes = track_names.plan_graph(name, pd.DATA)["nodes"]
            switches = {d["label"] for d in nodes.values() if d["kind"] != "end"}
            self.assertEqual(set(relabel_places.relabel_map(overrides, nodes)), switches, name)

    def test_the_preferences_use_the_same_names_for_the_three_way(self):
        self.assertNotRegex(PREFS, r'^\s*"5[01]",?$')

    def test_only_the_relabel_edit_holds_a_part_number(self):
        found = {
            s
            for doc in (outside_relabel(STAGING), outside_relabel(MAIN_UPPER))
            for s in strings(doc)
            if PART_REF.fullmatch(s)
        }
        self.assertEqual(found, set())
        for name in ("staging", "main_upper"):
            prefs = layer_files.read("preferences", name, pd.DATA)
            self.assertEqual([s for s in strings(prefs) if PART_REF.fullmatch(s)], [], name)

    def test_the_name_edit_names_plan_junctions(self):
        """The `name` edit is the name store's (hartlib.layout.track_names), made when the view is: each track by the ids of
        the plan junctions at its ends, so a crossover's halves (23, 35, 7) need no number@neighbour ref, and a
        hand file never holds one."""
        nodes = json.loads((pd.GRAPHS / "staging.json").read_text())["nodes"]
        name = next(e for e in STAGING["edits"] if e["op"] == "name")
        refs = {r for t in name["tracks"] for r in t[:2]}
        self.assertTrue(refs)
        self.assertLessEqual(refs, set(nodes))
        self.assertFalse(
            [e for e in layer_files.read("plan_overrides", "staging", pd.DATA)["edits"] if e["op"] == "name"]
        )

    def test_the_main_upper_refs_resolve_by_label(self):
        import build_layout_le as bl

        try:
            sheet, _le, _core = bl.plugin()
        except bl.BuildError as exc:
            self.skipTest(str(exc))
        from schematic import edits

        graph = json.loads((pd.GRAPHS / "main.json").read_text())
        opts = dict(sheet.options("main_upper", pd.DATA))
        g = sheet.prepare(graph, opts, set())
        refs = list(opts["level_leg"]) + list(opts["levels"]["assign"]) + list(opts["helix"])
        refs += [r for e in opts["edits"] if e["op"] == "flip" for r in e["switches"]]
        refs += [r for h in opts["min_cells"] + opts["shorten"] for r in h[:2] if r != "bumper"]
        self.assertTrue(refs)
        for ref in refs:
            self.assertEqual(g["nodes"][edits.by_label(g, ref)]["label"], ref)

    def test_hands_are_written_for_the_three_way_halves(self):
        with open(pd.DATA.parent / "switches.csv", newline="") as fh:
            labels = {r["half"] for r in csv.DictReader(fh) if r["hand"] and r["level"] != "1"}
        self.assertLessEqual({"135", "137"}, labels)

    def test_both_names_resolve_in_the_plugin(self):
        import build_layout_le as bl

        try:
            sheet, _le, _core = bl.plugin()
        except bl.BuildError as exc:
            self.skipTest(str(exc))
        from schematic import edits

        graph = json.loads((pd.GRAPHS / "main.json").read_text())
        g = sheet.prepare(graph, dict(sheet.options("main_upper", pd.DATA)), set())
        three_way = next(n for n in graph["nodes"] if n.startswith("TO_3W") and n.endswith("-1"))
        self.assertEqual(g["nodes"][edits.by_label(g, three_way)]["label"], "135")
        try:
            sg = sheet.prepare(
                json.loads((pd.GRAPHS / "staging.json").read_text()), dict(sheet.options("staging", pd.DATA)), set()
            )
            half = edits.by_label(sg, "35@East Lead")
        except Exception as exc:  # a plugin older than label@track
            self.skipTest(f"the plugin does not know label@track yet: {exc}")
        self.assertEqual(sg["nodes"][half]["alias"], "35A")


if __name__ == "__main__":
    unittest.main()
