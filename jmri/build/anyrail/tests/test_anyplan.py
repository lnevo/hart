"""The schematic-maps plugin's plan reader (`schematic anyplan`, its schematic.anyplan module) on the owner's plans
5.6I and 5.3c, where they are on this machine (never in CI: the .any files stay private): each committed parts list is
what it reads, each plan has the same runs as the graph built from it, and the checks the owner asked of
5.3c still hold. The reader's tests on made-up bytes and ends are the plugin's (plugins/schematic-maps/tests)."""

import collections
import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

REPO = hartlib.root.REPO_ROOT
hartlib.root.use("jmri/build/schematic")
import le_common  # noqa: E402  the pinned schematic-maps plugin
import plan_source  # noqa: E402

PLAN, PLAN_C = plan_source.PLAN, plan_source.MAIN_PLAN
INPUTS = REPO / "jmri/layouts/hart/data/schematic/inputs"


def reader():
    """schematic.anyplan from the pinned plugin (read only once a test needs it, so CI never looks for the plan)."""
    return le_common.plugin_module("anyplan")


@unittest.skipUnless(PLAN.exists() and PLAN_C.exists(), "the owner's plans 5.6I and 5.3c are not on this machine")
class PlanParts(unittest.TestCase):
    """inputs/parts.json is the plugin's parts list of 5.6I (`schematic anyplan PLAN --parts`), unchanged, and
    inputs/main_parts.json that of 5.3c."""

    def test_the_committed_parts_list_is_the_plans(self):
        A = reader()
        self.assertEqual(json.loads((INPUTS / "parts.json").read_text()), A.parts_list(A.read(PLAN)))
        self.assertEqual(json.loads((INPUTS / "main_parts.json").read_text()), A.parts_list(A.read(PLAN_C)))


@unittest.skipUnless(PLAN.exists() and PLAN_C.exists(), "the owner's plans 5.6I and 5.3c are not on this machine")
class PlanGraphs(unittest.TestCase):
    """Read from the .any file, each plan has the same switch-to-switch runs on its side of the -5 cm cut as the graph
    in inputs/ made from it: 5.6I below it (staging.json), 5.3c above it (main.json, from AnyRail's JMRI export, which
    draws the three-way as two turnouts the parts cannot name). Each run through the helix is a stub up to the cut."""

    def test_same_runs_as_the_plan(self):
        for name, plan, side in (("staging.json", PLAN, "low"), ("main.json", PLAN_C, "high")):
            with self.subTest(graph=name):
                self.same_runs(json.loads((INPUTS / name).read_text()), plan, side)

    def same_runs(self, g, plan, side):
        A = reader()
        parts = A.read(plan)
        links, _ = A.joins(parts)
        threeway = next(f"T{p['index']}" for p in parts if p["kind"] == "threeway")
        level_cuts = A.level_cuts(parts, links, -5.0)
        cuts = {frozenset((f"T{c['low'][0]}", f"T{c['high'][0]}")) for c in level_cuts}
        here = {f"T{p['index']}" for p in parts if (min(e["z"] for e in p["ends"]) < -5.0) == (side == "low")}

        def label(n):
            d = g["nodes"][n]
            if d["kind"] == "end":
                return "CUT" if "cut" in d else "END"
            return d["label"] if d["label"].startswith("T") else threeway

        want, stubs = collections.Counter(), collections.Counter()
        for e in g["edges"]:
            u, v = label(e["u"]), label(e["v"])
            if "CUT" in (u, v):
                stubs[u if v == "CUT" else v] += 1
            elif u != v or u != threeway:
                want[tuple(sorted((u, v)))] += 1
        got = collections.Counter()
        for a, _, b, _, _ in A.runs(parts, links):
            u, v = f"T{a}", (f"T{b}" if b is not None else "END")
            if u in here and frozenset((u, v)) not in cuts:
                got[tuple(sorted((u, v)))] += 1
        got = collections.Counter({k: (n if "END" in k else n // 2) for k, n in got.items()})
        self.assertEqual(+(want - got), collections.Counter(), "runs in the graph the .any file lacks")
        self.assertEqual(+(got - want), collections.Counter(), "runs in the .any file the graph lacks")
        self.assertEqual(stubs, collections.Counter(f"T{c[side][0]}" for c in level_cuts))


@unittest.skipUnless(PLAN_C.exists(), "the owner's plan 5.3c is not on this machine")
class Plan53c(unittest.TestCase):
    """What the owner fixed in 5.3c (2026-11-19) stays fixed: one connected railroad through the helix, every switch
    level, no track end that nearly meets another, and no flat track left between the main and upper levels."""

    @classmethod
    def setUpClass(cls):
        cls.A = A = reader()
        cls.parts = A.read(PLAN_C)
        cls.links, cls.free = A.joins(cls.parts)

    def test_one_connected_piece(self):
        self.assertEqual(len(self.A.components(self.parts, self.links)), 1)

    def test_every_switch_is_level(self):
        self.assertEqual(
            [
                p["index"]
                for p in self.parts
                if len(p["ends"]) > 2
                and max(e["z"] for e in p["ends"]) - min(e["z"] for e in p["ends"]) > self.A.LEVEL_CM
            ],
            [],
        )

    def test_no_free_end_nearly_meets_another(self):
        self.assertIn("none", self.A.report(self.parts)[-1])

    def test_no_flat_track_between_the_levels(self):
        flat = [
            p["index"]
            for p in self.parts
            if all(1.5 < e["z"] < 5 for e in p["ends"])
            and max(e["z"] for e in p["ends"]) - min(e["z"] for e in p["ends"]) <= self.A.LEVEL_CM
        ]  # grades pass
        self.assertEqual(flat, [])


if __name__ == "__main__":
    unittest.main()
