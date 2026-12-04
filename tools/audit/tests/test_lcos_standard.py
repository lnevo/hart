"""lcos_standard.py and lcos_remote_slots.py: the LCOS standard (ruling 15) reproduces the reviewed staging plan
(docs/wiring/lcos-staging-plan.json) head by head, its switch classes and statuses on small synthetic masts, and the
per-node remote slots (ruling 16): the reviewed staging heads' fill, numbering and order, and overflow."""
from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PLAN = ROOT / "docs/wiring/lcos-staging-plan.json"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"tools/wiring/{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module        # its dataclasses look their module up while the module loads
    spec.loader.exec_module(module)
    return module


STD = _load("lcos_standard")
SLOTS = _load("lcos_remote_slots")
SNAP = sys.modules["sml_snapshot"]

# Unchecked switches the code lists that the plan leaves out. Each lies past a yard switch the head checks
# (clear away from it, otherwise Approach) on every route it is on: the plan watches nothing past that switch
# ("Nothing past Switch 13 is watched", 34L T's note), so it names no switch there either.
EXTRA_UNCHECKED = {"Mast 34L T": {"Switch 9", "Switch 11"}}


def pair(dest: str, blocks: list[tuple[str, str]], turnouts: dict[str, str]):
    return SNAP.Pair("Mast X", dest, True, tuple(SNAP.Turnout(n, v) for n, v in turnouts.items()),
                     tuple(SNAP.Block(n, s) for n, s in blocks), None)


def ctx(by_source: dict | None = None, interlocking: frozenset[str] = frozenset()):
    return STD.Context(by_source or {}, interlocking)


class SyntheticTest(unittest.TestCase):
    """A two-head mast: Switch 1 picks the head; past it on the Normal side, Switch 2 sends one leg to a bumper
    (yard), Switch 3 leads to two masts (track pick) and Switch 4 to a mast through a crossover (change of line)."""

    def routes(self) -> list:
        os1, os2, os3, os4a, os4b = (("OS Switch 1", "BS 1"), ("OS Switch 2", "BS 2"), ("OS Switch 3", "BS 3"),
                                     ("OS Switch 4a", "BS 4a"), ("OS Switch 4b", "BS 4b"))
        pairs = [
            pair("Bumper Y", [os1, os2, ("Track Y", "BS Y")], {"Switch 1": "N", "Switch 2": "R"}),
            pair("Mast A", [os1, os2, os3, ("Track A", "BS A")], {"Switch 1": "N", "Switch 2": "N", "Switch 3": "N"}),
            pair("Mast B", [os1, os2, os3, ("Track B", "BS B")], {"Switch 1": "N", "Switch 2": "N", "Switch 3": "R"}),
            pair("Mast C", [os1, ("Track C", "BS C"), os4a, os4b, ("Track D", "BS D")],
                 {"Switch 1": "R", "Switch 4": "R"}),
            pair("Mast E", [os1, ("Track C", "BS C"), os4a, ("Track E", "BS E")], {"Switch 1": "R", "Switch 4": "N"}),
        ]
        return [STD.Route.of(p) for p in pairs]

    def mast(self, level: int) -> dict[str, str]:
        return {"mast": "Mast X", "level": str(level), "system_name": "IF$shsm:basic:two-searchlight(IH:1)(IH:2)",
                "head_system_names": "IH:1=Head X Top;IH:2=Head X Bottom"}

    def heads(self, level: int) -> dict:
        by_source = {"Mast A": [pair("Mast Z", [("Track A2", "BS A2")], {})]}
        built, notes = STD.mast_heads(self.mast(level), self.routes(), {"T": "C1", "B": "C1"}, ctx(by_source))
        self.assertEqual(notes, [])
        return {h.role: h for h in built}

    def test_picking_switch_splits_the_heads(self):
        heads = self.heads(1)
        self.assertEqual(heads["T"].pick, "Switch 1")
        self.assertEqual(heads["T"].dests, ("Bumper Y", "Mast A", "Mast B"))
        self.assertEqual(heads["B"].dests, ("Mast C", "Mast E"))

    def test_switch_classes(self):
        heads = self.heads(1)
        top = {c.name: (c.clear, c.otherwise, c.kind) for c in heads["T"].checked}
        self.assertEqual(top, {"Switch 1": ("N", "Stop", "pick"), "Switch 2": ("N", "Approach", "yard")})
        self.assertEqual([(u.name, u.kind) for u in heads["T"].unchecked], [("Switch 3", "track_pick")])
        bottom = {c.name: (c.clear, c.otherwise, c.kind) for c in heads["B"].checked}
        self.assertEqual(bottom, {"Switch 1": ("R", "Stop", "pick"), "Switch 4": ("N", "Approach", "change_of_line")})

    def test_blocks_stop_through_first_unchecked_os(self):
        top = self.heads(1)["T"]
        self.assertEqual(top.stop, ("BS 1", "BS 2", "BS 3"))
        self.assertEqual(set(top.approach), {"BS A", "BS B"})
        self.assertEqual(top.optional, ())     # Track Y lies past the yard switch's OS: not listed

    def test_one_route_head_stops_on_its_whole_route_and_takes_the_next_mast(self):
        r = [STD.Route.of(pair("Mast A", [("OS Switch 1", "BS 1"), ("Track A", "BS A")], {"Switch 1": "N"}))]
        by_source = {"Mast A": [pair("Mast Z", [("Track A2", "BS A2")], {})]}
        h = STD.head("Mast X", "S", "Head X", 1, "C1", r, None, None, ctx(by_source))
        self.assertEqual((h.stop, h.approach, h.optional), (("BS 1", "BS A"), ("BS A2",), ()))

    def test_every_route_switch_stop_at_interlocking_else_approach(self):
        r = [STD.Route.of(pair("Mast A", [("OS Switch 1", "BS 1"), ("Track A", "BS A")], {"Switch 1": "N"}))]
        inside = STD.head("Mast X", "S", "Head X", 1, "C1", r, None, None, ctx(interlocking=frozenset({"Switch 1"})))
        yard = STD.head("Mast X", "S", "Head X", 1, "C1", r, None, None, ctx())
        self.assertEqual(inside.checked[0].otherwise, "Stop")
        self.assertEqual(yard.checked[0].otherwise, "Approach")

    def test_two_head_type_missing_a_head_is_noted_not_built(self):
        mast = {**self.mast(1), "head_system_names": "IH:1=Head X Top"}
        built, notes = STD.mast_heads(mast, self.routes(), {"T": "C1"}, ctx())
        self.assertEqual(built, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("without a T or B head", notes[0])     # one listed head is role S (heads_of)

    def test_status_staging_ruled_main_proposed_past_the_pick(self):
        for h in self.heads(1).values():
            self.assertEqual({c.status for c in (*h.checked, *h.unchecked)}, {"ruled"})
        for h in self.heads(2).values():
            for c in (*h.checked, *h.unchecked):
                self.assertEqual(c.status, "ruled" if c.kind == "pick" else "proposed", (h.id, c.name))
            self.assertEqual(h.status, "proposed")


class StagingPlanTest(unittest.TestCase):
    """The repo's snapshot and masters give the reviewed staging plan for all 11 heads."""

    @classmethod
    def setUpClass(cls):
        cls.plan = json.loads(PLAN.read_text(encoding="utf-8"))["heads"]
        cls.std = STD.build(levels=[1])
        cls.got = {h.id: h for h in cls.std.heads}

    def test_eleven_heads(self):
        self.assertEqual(len(self.plan), 11)
        self.assertLessEqual(set(self.plan), set(self.got))

    def test_each_head(self):
        for hid, p in self.plan.items():
            with self.subTest(hid):
                g = self.got[hid]
                self.assertEqual(g.node, p["node"])
                self.assertEqual({(c.name, c.clear, c.otherwise) for c in g.checked},
                                 {(t["name"], t["clear"], t["otherwise"]) for t in p["turnouts"]})
                self.assertEqual(set(g.stop), {b["sensor"] for b in p["blocks"] if b["set"] == "Stop"})
                self.assertEqual(set(g.approach), {b["sensor"] for b in p["blocks"]
                                                   if b["set"] == "Approach" and not b.get("optional")})
                self.assertEqual(set(g.optional), {b["sensor"] for b in p["blocks"] if b.get("optional")})
                self.assertEqual(g.status, "ruled")
                mine, theirs = {u.name for u in g.unchecked}, {t["name"] for t in p.get("unchecked", [])}
                self.assertLessEqual(theirs, mine)
                self.assertEqual(mine - theirs, EXTRA_UNCHECKED.get(hid, set()))

    def test_extra_unchecked_lie_past_a_checked_yard_switch(self):
        by_source: dict = {}
        for p in SNAP.pairs(self.std.inputs.snapshot):
            by_source.setdefault(p.source, []).append(p)
        for hid, extra in EXTRA_UNCHECKED.items():
            g = self.got[hid]
            yard = {c.name for c in g.checked if c.kind == "yard"}
            routes = [STD.Route.of(p) for p in by_source[g.mast] if p.dest in g.dests]
            for name in extra:
                for r in (r for r in routes if name in r.os_at):
                    self.assertTrue(any(y in r.os_at and r.os_at[y] < r.os_at[name] for y in yard), (hid, name, r.dest))

    def test_remote_slots_of_the_reviewed_heads(self):
        # Ruling 16: C13 8 (2 optional: BS S-1, BS Switch 29), C11 7, C12 6, C1 2.
        heads = [self.got[hid] for hid in self.plan]
        nodes = SLOTS.node_slots(heads, self.std.inputs.detectors, self.std.inputs.turnout_wiring)
        fit = {n: (len(ns.blocks.slots), sum(not s.want.required for s in ns.blocks.slots))
               for n, ns in nodes.items() if ns.blocks.slots}
        self.assertEqual(fit, {"C13": (8, 2), "C11": (7, 0), "C12": (6, 1), "C1": (2, 0)})
        for ns in nodes.values():
            self.assertEqual(ns.errors, [])
            self.assertEqual(ns.blocks.not_entered, ())
            for f in (ns.blocks, ns.turnouts):
                self.assertEqual([s.slot for s in f.slots], list(range(8, 8 + len(f.slots))))
                self.assertEqual(len({s.want.name for s in f.slots}), len(f.slots))
                keys = [s.want.key() for s in f.slots]
                self.assertEqual(keys, sorted(keys))
                self.assertTrue(all(s.want.home != ns.node for s in f.slots))


class MainUpperStatusTest(unittest.TestCase):
    def test_calls_past_the_pick_are_proposed(self):
        std = STD.build(levels=[2, 3])
        self.assertTrue(std.heads)
        for h in std.heads:
            for c in (*h.checked, *h.unchecked):
                self.assertEqual(c.status, "ruled" if c.kind == "pick" else "proposed", (h.id, c.name))


class FillTest(unittest.TestCase):
    def want(self, name: str, rank: str, distance: int = 0, heads: int = 1):
        return SLOTS.Want(name, rank, distance, tuple(f"H{i}" for i in range(heads)), "C9")

    def test_order(self):
        wants = [self.want("opt", "optional"), self.want("app", "Approach"), self.want("far", "Stop", 3),
                 self.want("near", "Stop", 1), self.want("lone", "Stop", 2), self.want("shared", "Stop", 2, heads=2)]
        got = SLOTS.fill(wants)
        self.assertEqual([(s.slot, s.want.name) for s in got.slots],
                         [(8, "near"), (9, "shared"), (10, "lone"), (11, "far"), (12, "app"), (13, "opt")])

    def test_optional_overflow_is_not_entered(self):
        wants = [self.want(f"s{i}", "Stop", i) for i in range(7)] + [self.want(f"o{i}", "optional", i) for i in range(3)]
        got = SLOTS.fill(wants)
        self.assertEqual([s.slot for s in got.slots], list(range(8, 16)))
        self.assertEqual([w.name for w in got.not_entered], ["o1", "o2"])
        self.assertEqual(got.overflow, ())

    def test_required_overflow_is_an_error(self):
        heads = []
        blocks = tuple(STD.HeadBlock(f"BS R{i}", "Stop", False, i) for i in range(9))
        heads.append(STD.HeadStandard("Mast X", "S", "Head X", 1, "C1", None, ("Mast Y",), (), (), blocks))
        nodes = SLOTS.node_slots(heads, {f"BS R{i}": (2, i) for i in range(9)}, {})
        self.assertEqual(len(nodes["C1"].blocks.slots), 8)
        self.assertEqual([w.name for w in nodes["C1"].blocks.overflow], ["BS R8"])
        self.assertEqual(len(nodes["C1"].errors), 1)
        self.assertIn("BS R8", nodes["C1"].errors[0])

    def test_unknown_node_required_is_an_error_optional_a_note(self):
        h = STD.HeadStandard("Mast X", "S", "Head X", 1, "C1", None, ("Mast Y",),
                             (STD.SwitchCall("Switch 9", "N", "Stop", "every_route", "ruled", 0),), (),
                             (STD.HeadBlock("BS Lost", "Stop", False, 0), STD.HeadBlock("BS Far", "Approach", True, 3)))
        ns = SLOTS.node_slots([h], {}, {})["C1"]
        self.assertEqual((ns.blocks.slots, ns.turnouts.slots), ((), ()))
        self.assertEqual(len(ns.errors), 2)
        self.assertTrue(any("BS Lost" in e for e in ns.errors) and any("Switch 9" in e for e in ns.errors))
        self.assertEqual(len(ns.notes), 1)
        self.assertIn("BS Far", ns.notes[0])

    def test_shared_block_takes_the_most_required_rank_and_local_blocks_take_no_slot(self):
        a = STD.HeadStandard("Mast X", "T", "Head XT", 1, "C1", None, (), (), (),
                             (STD.HeadBlock("BS L", "Stop", False, 0), STD.HeadBlock("BS R", "Approach", True, 4)))
        b = STD.HeadStandard("Mast X", "B", "Head XB", 1, "C1", None, (), (), (),
                             (STD.HeadBlock("BS R", "Stop", False, 2),))
        nodes = SLOTS.node_slots([a, b], {"BS L": (1, 0), "BS R": (2, 0)}, {})
        (slot,) = nodes["C1"].blocks.slots
        self.assertEqual((slot.slot, slot.want.name, slot.want.rank, slot.want.distance, slot.want.heads),
                         (8, "BS R", "Stop", 2, ("Mast X T", "Mast X B")))


if __name__ == "__main__":
    unittest.main()
