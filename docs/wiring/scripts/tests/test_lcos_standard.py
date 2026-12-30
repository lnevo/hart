"""lcos_standard.py and lcos_remote_slots.py: the LCOS standard (ruling 15) reproduces the reviewed lower level
plan (docs/wiring/lcos-lower-plan.json) head by head, its switch classes and statuses on small synthetic masts, and the
per-node remote slots (ruling 16): the reviewed lower level heads' fill, numbering and order, and overflow."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from repo_template import load_module  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
PLAN = ROOT / "docs/wiring/lcos-lower-plan.json"
WIRING = ROOT / "docs/wiring/scripts"
STD = load_module("lcos_standard", WIRING / "lcos_standard.py")
SLOTS = load_module("lcos_remote_slots", WIRING / "lcos_remote_slots.py")
SHEETS = load_module("lcos_sheets_data", WIRING / "lcos_sheets_data.py")
SNAP = sys.modules["sml_snapshot"]
SETUP = sys.modules["lcos_setup"]

# Unchecked switches the code lists that the plan leaves out. Each lies past a yard switch the head checks
# (clear away from it, otherwise Approach) on every route it is on: the plan watches nothing past that switch
# ("Nothing past Switch 13 is watched", 34L T's note), so it names no switch there either.
EXTRA_UNCHECKED = {"Mast 34L T": {"Switch 9", "Switch 11"}}


def pair(dest: str, blocks: list[tuple[str, str]], turnouts: dict[str, str]):
    return SNAP.Pair(
        "Mast X",
        dest,
        True,
        tuple(SNAP.Turnout(n, v) for n, v in turnouts.items()),
        tuple(SNAP.Block(n, s) for n, s in blocks),
        None,
    )


def ctx(by_source: dict | None = None, interlocking: frozenset[str] = frozenset()):
    return STD.Context(by_source or {}, interlocking)


class SyntheticTest(unittest.TestCase):
    """A two-head mast: Switch 1 picks the head; past it on the Normal side, Switch 2 sends one leg to a bumper
    (yard), Switch 3 leads to two masts (track pick) and Switch 4 to a mast through a crossover (change of line)."""

    def routes(self) -> list:
        os1, os2, os3, os4a, os4b = (
            ("OS Switch 1", "BS 1"),
            ("OS Switch 2", "BS 2"),
            ("OS Switch 3", "BS 3"),
            ("OS Switch 4a", "BS 4a"),
            ("OS Switch 4b", "BS 4b"),
        )
        pairs = [
            pair("Bumper Y", [os1, os2, ("Track Y", "BS Y")], {"Switch 1": "N", "Switch 2": "R"}),
            pair("Mast A", [os1, os2, os3, ("Track A", "BS A")], {"Switch 1": "N", "Switch 2": "N", "Switch 3": "N"}),
            pair("Mast B", [os1, os2, os3, ("Track B", "BS B")], {"Switch 1": "N", "Switch 2": "N", "Switch 3": "R"}),
            pair(
                "Mast C",
                [os1, ("Track C", "BS C"), os4a, os4b, ("Track D", "BS D")],
                {"Switch 1": "R", "Switch 4": "R"},
            ),
            pair("Mast E", [os1, ("Track C", "BS C"), os4a, ("Track E", "BS E")], {"Switch 1": "R", "Switch 4": "N"}),
        ]
        return [STD.Route.of(p) for p in pairs]

    def mast(self, level: int) -> dict[str, str]:
        return {
            "mast": "Mast X",
            "level": str(level),
            "system_name": "IF$shsm:basic:two-searchlight(IH:1)(IH:2)",
            "head_system_names": "IH:1=Head X Top;IH:2=Head X Bottom",
        }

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
        self.assertEqual(top.optional, ())  # Track Y lies past the yard switch's OS: not listed

    def test_one_route_head_stops_on_its_whole_route_and_takes_the_next_mast(self):
        r = [STD.Route.of(pair("Mast A", [("OS Switch 1", "BS 1"), ("Track A", "BS A")], {"Switch 1": "N"}))]
        by_source = {"Mast A": [pair("Mast Z", [("Track A2", "BS A2")], {})]}
        h = STD.head(STD.HeadSeat("Mast X", "S", "Head X", 1, "C1"), r, None, ctx(by_source))
        self.assertEqual((h.stop, h.approach, h.optional), (("BS 1", "BS A"), ("BS A2",), ()))

    def test_every_route_switch_stop_at_interlocking_else_approach(self):
        r = [STD.Route.of(pair("Mast A", [("OS Switch 1", "BS 1"), ("Track A", "BS A")], {"Switch 1": "N"}))]
        inside = STD.head(
            STD.HeadSeat("Mast X", "S", "Head X", 1, "C1"), r, None, ctx(interlocking=frozenset({"Switch 1"}))
        )
        yard = STD.head(STD.HeadSeat("Mast X", "S", "Head X", 1, "C1"), r, None, ctx())
        self.assertEqual(inside.checked[0].otherwise, "Stop")
        self.assertEqual(yard.checked[0].otherwise, "Approach")

    def test_block_classes_own_route_next_mast_and_optional(self):
        top = {b.sensor: b.cls for b in self.heads(1)["T"].blocks}
        self.assertEqual(top, {"BS 1": "S", "BS 2": "S", "BS 3": "S", "BS A": "A-own", "BS B": "A-own"})
        r = [STD.Route.of(pair("Mast A", [("OS Switch 1", "BS 1"), ("Track A", "BS A")], {"Switch 1": "N"}))]
        by_source = {"Mast A": [pair("Mast Z", [("Track A2", "BS A2")], {})]}
        h = STD.head(STD.HeadSeat("Mast X", "S", "Head X", 1, "C1"), r, None, ctx(by_source))
        self.assertEqual({b.sensor: b.cls for b in h.blocks}, {"BS 1": "S", "BS A": "S", "BS A2": "A-next"})

    def test_loop_half_takes_its_partners_class(self):
        r = [STD.Route.of(pair("Mast A", [("OS Switch 1", "BS 1")], {"Switch 1": "N"}))]
        by_source = {"Mast A": [pair("Mast Z", [("Loop 1", "BS L1")], {})]}
        c = STD.Context(by_source, frozenset(), {"BS L1": "BS L2", "BS L2": "BS L1"})
        h = STD.head(STD.HeadSeat("Mast X", "S", "Head X", 1, "C1"), r, None, c)
        self.assertEqual(
            {b.sensor: b.cls for b in h.blocks if b.set == "Approach"}, {"BS L1": "A-next", "BS L2": "A-next"}
        )

    def test_two_head_type_missing_a_head_is_noted_not_built(self):
        mast = {**self.mast(1), "head_system_names": "IH:1=Head X Top"}
        built, notes = STD.mast_heads(mast, self.routes(), {"T": "C1"}, ctx())
        self.assertEqual(built, [])
        self.assertEqual(len(notes), 1)
        self.assertIn("without a T or B head", notes[0])  # one listed head is role S (heads_of)

    def test_status_staging_ruled_main_proposed_past_the_pick(self):
        for h in self.heads(1).values():
            self.assertEqual({c.status for c in (*h.checked, *h.unchecked)}, {"ruled"})
        for h in (*self.heads(2).values(), *self.heads(3).values()):
            for c in (*h.checked, *h.unchecked):
                self.assertEqual(c.status, "ruled" if c.kind == "pick" else "proposed", (h.id, c.name))
            self.assertEqual(h.status, "proposed")


class StagingPlanTest(unittest.TestCase):
    """The repo's snapshot and masters give the reviewed lower level plan for all 11 heads."""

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
                self.assertEqual(
                    {(c.name, c.clear, c.otherwise) for c in g.checked},
                    {(t["name"], t["clear"], t["otherwise"]) for t in p["turnouts"]},
                )
                self.assertEqual(set(g.stop), {b["sensor"] for b in p["blocks"] if b["set"] == "Stop"})
                self.assertEqual(
                    set(g.approach),
                    {b["sensor"] for b in p["blocks"] if b["set"] == "Approach" and not b.get("optional")},
                )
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
        fit = {
            n: (len(ns.blocks.slots), sum(not s.want.required for s in ns.blocks.slots))
            for n, ns in nodes.items()
            if ns.blocks.slots
        }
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


class FillTest(unittest.TestCase):
    def want(self, name: str, rank: str, distance: int = 0, heads: int = 1):
        cls = {"Stop": "S", "Approach": "A-own", "optional": "O"}[rank]
        return SLOTS.Want(name, rank, distance, tuple(f"H{i}" for i in range(heads)), "C9", cls)

    def test_order(self):
        wants = [
            self.want("opt", "optional"),
            self.want("app", "Approach"),
            self.want("far", "Stop", 3),
            self.want("near", "Stop", 1),
            self.want("lone", "Stop", 2),
            self.want("shared", "Stop", 2, heads=2),
        ]
        got = SLOTS.fill(wants)
        self.assertEqual(
            [(s.slot, s.want.name) for s in got.slots],
            [(8, "near"), (9, "shared"), (10, "lone"), (11, "far"), (12, "app"), (13, "opt")],
        )

    def test_optional_overflow_is_not_entered(self):
        wants = [self.want(f"s{i}", "Stop", i) for i in range(7)] + [
            self.want(f"o{i}", "optional", i) for i in range(3)
        ]
        got = SLOTS.fill(wants)
        self.assertEqual([s.slot for s in got.slots], list(range(8, 16)))
        self.assertEqual([w.name for w in got.not_entered], ["o1", "o2"])
        self.assertEqual(got.overflow, ())

    def test_required_overflow_is_an_error(self):
        heads = []
        blocks = tuple(STD.HeadBlock(f"BS R{i}", "Stop", False, i, "S") for i in range(9))
        heads.append(STD.HeadStandard("Mast X", "S", "Head X", 1, "C1", None, ("Mast Y",), (), (), blocks))
        nodes = SLOTS.node_slots(heads, {f"BS R{i}": (2, i) for i in range(9)}, {})
        self.assertEqual(len(nodes["C1"].blocks.slots), 8)
        self.assertEqual([w.name for w in nodes["C1"].blocks.overflow], ["BS R8"])
        self.assertEqual(len(nodes["C1"].errors), 1)
        self.assertIn("BS R8", nodes["C1"].errors[0])

    def test_unknown_node_required_is_an_error_optional_a_note(self):
        h = STD.HeadStandard(
            "Mast X",
            "S",
            "Head X",
            1,
            "C1",
            None,
            ("Mast Y",),
            (STD.SwitchCall("Switch 9", "N", "Stop", "every_route", "ruled", 0),),
            (),
            (STD.HeadBlock("BS Lost", "Stop", False, 0, "S"), STD.HeadBlock("BS Far", "Approach", True, 3, "O")),
        )
        ns = SLOTS.node_slots([h], {}, {})["C1"]
        self.assertEqual((ns.blocks.slots, ns.turnouts.slots), ((), ()))
        self.assertEqual(len(ns.errors), 2)
        self.assertTrue(any("BS Lost" in e for e in ns.errors) and any("Switch 9" in e for e in ns.errors))
        self.assertEqual(len(ns.notes), 1)
        self.assertIn("BS Far", ns.notes[0])

    def test_shared_block_takes_the_most_required_rank_and_local_blocks_take_no_slot(self):
        a = STD.HeadStandard(
            "Mast X",
            "T",
            "Head XT",
            1,
            "C1",
            None,
            (),
            (),
            (),
            (STD.HeadBlock("BS L", "Stop", False, 0, "S"), STD.HeadBlock("BS R", "Approach", True, 4, "O")),
        )
        b = STD.HeadStandard(
            "Mast X", "B", "Head XB", 1, "C1", None, (), (), (), (STD.HeadBlock("BS R", "Stop", False, 2, "S"),)
        )
        nodes = SLOTS.node_slots([a, b], {"BS L": (1, 0), "BS R": (2, 0)}, {})
        (slot,) = nodes["C1"].blocks.slots
        self.assertEqual(
            (slot.slot, slot.want.name, slot.want.rank, slot.want.distance, slot.want.heads),
            (8, "BS R", "Stop", 2, ("Mast X T", "Mast X B")),
        )


def _head(mast: str, role: str, node: str, blocks: list[tuple[str, str]], start: int = 0):
    sets = {"S": ("Stop", False), "A-own": ("Approach", False), "A-next": ("Approach", False), "O": ("Approach", True)}
    hb = tuple(STD.HeadBlock(b, *sets[c], start + i, c) for i, (b, c) in enumerate(blocks))
    return STD.HeadStandard(mast, role, f"Head {mast} {role}", 1, node, None, (), (), (), hb)


class OverflowRuleTest(unittest.TestCase):
    def nodes(self, heads, approved=frozenset()):
        det = {b.sensor: (9, 0) for h in heads for b in h.blocks}
        return SLOTS.node_slots(heads, det, {}, approved)["C1"]

    def test_required_within_eight_is_ruling_16(self):
        blocks = [(f"S{i}", "S") for i in range(6)] + [("N", "A-next"), ("O", "O")]
        ns = self.nodes([_head("Mast X", "S", "C1", blocks)])
        self.assertEqual([s.want.name for s in ns.blocks.slots], ["S0", "S1", "S2", "S3", "S4", "S5", "N", "O"])
        self.assertEqual((ns.blocks.dropped, ns.caps, ns.errors), ((), [], []))

    def test_over_eight_drops_optional_then_a_next_and_caps_the_head(self):
        x = _head("Mast X", "S", "C1", [(f"S{i}", "S") for i in range(7)] + [("near", "A-next"), ("O", "O")])
        y = _head("Mast Y", "S", "C1", [("far", "A-next")], start=20)
        ns = self.nodes([x, y])
        self.assertEqual([w.name for w in ns.blocks.dropped], ["far"])
        self.assertEqual([w.name for w in ns.blocks.not_entered], ["O"])
        self.assertEqual([(c.head, c.block, c.status) for c in ns.caps], [("Mast Y S", "far", "proposed")])
        self.assertEqual(ns.caps[0].line, "Approach not entered: far, no free remote slot on C1")
        self.assertEqual(ns.errors, [])
        self.assertFalse(SLOTS.failed({"C1": ns}))

    def test_approved_heads_a_next_is_kept_first(self):
        x = _head("Mast X", "S", "C1", [(f"S{i}", "S") for i in range(7)] + [("near", "A-next")])
        y = _head("Mast Y", "S", "C1", [("far", "A-next")], start=20)
        ns = self.nodes([x, y], frozenset({"Mast Y S"}))
        self.assertEqual([w.name for w in ns.blocks.dropped], ["near"])
        self.assertEqual(ns.blocks.slots[-1].want.name, "far")
        self.assertEqual([s.slot for s in ns.blocks.slots], list(range(8, 16)))

    def test_a_left_out_block_drops_first_even_for_an_approved_head(self):
        x = _head("Mast X", "S", "C1", [(f"S{i}", "S") for i in range(7)] + [("near", "A-next")])
        y = _head("Mast Y", "S", "C1", [("far", "A-next")], start=20)
        det = {b.sensor: (9, 0) for h in (x, y) for b in h.blocks}
        ns = SLOTS.node_slots([x, y], det, {}, frozenset({"Mast Y S"}), {"C1": frozenset({"far"})})["C1"]
        self.assertEqual([w.name for w in ns.blocks.dropped], ["far"])
        self.assertEqual([c.head for c in ns.caps], ["Mast Y S"])
        self.assertEqual(ns.errors, [])

    def test_approved_heads_a_next_that_would_drop_is_an_error(self):
        x = _head("Mast X", "S", "C1", [(f"S{i}", "S") for i in range(7)] + [("a", "A-next"), ("b", "A-next")])
        ns = self.nodes([x], frozenset({"Mast X S"}))
        self.assertEqual([w.name for w in ns.blocks.overflow], ["b"])
        self.assertEqual(ns.caps, [])
        self.assertTrue(SLOTS.failed({"C1": ns}))
        self.assertIn("moves proposed: none", ns.errors[0])

    def test_stop_and_a_own_past_eight_is_an_error(self):
        x = _head("Mast X", "S", "C1", [(f"S{i}", "S") for i in range(8)] + [("own", "A-own"), ("n", "A-next")])
        ns = self.nodes([x])
        self.assertEqual([w.name for w in ns.blocks.overflow], ["own"])
        self.assertEqual([w.name for w in ns.blocks.dropped], ["n"])
        self.assertTrue(SLOTS.failed({"C1": ns}))

    def test_a_dropped_a_next_always_caps_a_three_lamp_head_at_approach(self):
        cap = SLOTS.Cap("Mast X S", "BS N", "C1")
        self.assertEqual(
            {a: cap.setup.shows(a) for a in ("Clear", "Approach", "Stop")},
            {"Clear": "Approach", "Approach": "Approach", "Stop": "Stop"},
        )

    def test_a_pinned_red_head_stays_red_when_capped(self):
        cap = SLOTS.Cap("Mast X T", "BS N", "C1", SETUP.setup_of(("red",)))
        self.assertEqual(dict(cap.setup.map), {"Stop": "red", "Clear": "red"})
        self.assertTrue(cap.setup.pinned_red)

    def test_only_heads_whose_own_class_is_a_next_are_capped(self):
        x = _head("Mast X", "S", "C1", [(f"S{i}", "S") for i in range(8)] + [("far", "O")])
        y = _head("Mast Y", "S", "C1", [("far", "A-next")], start=20)
        ns = self.nodes([x, y])
        self.assertEqual([w.name for w in ns.blocks.dropped], ["far"])
        self.assertEqual([c.head for c in ns.caps], ["Mast Y S"])

    def test_a_zone_no_move_set_fully_fixes_still_gets_its_best_partial_moves(self):
        west = SLOTS.Zone("staging", "West")
        zone = {"C1": (west, True), "C2": (west, True), "C3": (west, True)}
        heads = [
            _head("Mast X", "S", "C1", [(f"x{i}", "S") for i in range(8)]),
            _head("Mast Y", "S", "C1", [("y1", "S")]),
            _head("Mast Z", "S", "C2", [(f"z{i}", "S") for i in range(12)]),
        ]
        det = {b.sensor: (9, 0) for h in heads for b in h.blocks}
        moves = SLOTS.propose_moves(heads, det, {}, SLOTS.MoveBounds(frozenset({"Mast X S", "Mast Z S"}), zone))
        self.assertEqual([(m.masts, m.dst) for m in moves["C1"]], [(("Mast Y",), "C3")])
        self.assertEqual(moves["C2"], ())

    def test_masts_that_share_a_board_move_together(self):
        west = SLOTS.Zone("staging", "West")
        zone = {"C1": (west, True), "C2": (west, True)}
        heads = [
            _head("Mast X", "S", "C1", [(f"x{i}", "S") for i in range(7)]),
            _head("Mast Y", "S", "C1", [("y1", "S"), ("y2", "S")]),
            _head("Mast Z", "S", "C1", [("z1", "S")]),
        ]
        det = {b.sensor: (9, 0) for h in heads for b in h.blocks}
        boards = {"Mast X": {"C1-OU2"}, "Mast Y": {"C1-OU4"}, "Mast Z": {"C1-OU4"}}
        approved = frozenset({"Mast X S"})
        (m,) = SLOTS.propose_moves(heads, det, {}, SLOTS.MoveBounds(approved, zone, boards))["C1"]
        self.assertEqual((m.masts, m.boards, m.dst), (("Mast Y", "Mast Z"), ("C1-OU4",), "C2"))
        self.assertIn("Mast Y and Mast Z (C1-OU4) from C1 to C2", m.text)
        self.assertEqual(
            SLOTS.propose_moves(heads, det, {}, SLOTS.MoveBounds(approved, zone))["C1"][0].masts, ("Mast Y",)
        )

    def test_moves_whole_masts_within_the_zone_fewest_first(self):
        west, north = SLOTS.Zone("staging", "West"), SLOTS.Zone("staging", "North")
        zone = {"C1": (west, True), "C2": (west, True), "C3": (north, True), "C4": (west, False)}
        heads = [
            _head("Mast X", "T", "C1", [(f"S{i}", "S") for i in range(6)]),
            _head("Mast X", "B", "C1", [("S0", "S")]),
            _head("Mast Y", "S", "C1", [("y1", "S"), ("y2", "S"), ("y3", "A-next")]),
        ]
        det = {b.sensor: (9, 0) for h in heads for b in h.blocks}
        (m,) = SLOTS.propose_moves(heads, det, {}, SLOTS.MoveBounds(frozenset({"Mast X T"}), zone))["C1"]
        self.assertEqual((m.masts, m.src, m.dst, m.status), (("Mast Y",), "C1", "C2", "proposed"))
        self.assertEqual(m.after, (SLOTS.NodeCount("C1", 6, 0), SLOTS.NodeCount("C2", 3, 0)))
        self.assertIn("pins not checked", m.text)
        self.assertEqual(
            SLOTS.propose_moves(heads, det, {}, SLOTS.MoveBounds(frozenset({"Mast X B", "Mast Y S"}), zone)), {"C1": ()}
        )


class AdvisorNodeCasesTest(unittest.TestCase):
    nodes: dict

    @classmethod
    def setUpClass(cls):
        cls.std = STD.build()
        cls.nodes = SLOTS.build(cls.std)
        cls.approved = SLOTS.approved_heads()

    def case(self, node: str):
        ns = self.nodes[node]
        return (
            ns.blocks.required,
            [(m.masts, m.dst) for m in ns.moves],
            [w.name for w in ns.blocks.dropped],
            sorted(c.head for c in ns.caps),
            [w.name for w in ns.blocks.overflow],
        )

    def test_c11_holds_seven_with_81_and_82_on_c1(self):
        self.assertEqual(self.case("C11"), (7, [], [], [], []))
        self.assertEqual(self.nodes["C11"].errors, [])
        self.assertEqual(self.case("C1"), (4, [], [], [], []))
        heads = {h.id: h for h in self.std.heads}
        self.assertEqual((heads["Mast 81 S"].node, heads["Mast 82 S"].node), ("C1", "C1"))
        reviewed = SLOTS.node_slots(
            [heads[h] for h in self.approved], self.std.inputs.detectors, self.std.inputs.turnout_wiring
        )["C11"]
        for got, want in ((self.nodes["C11"].blocks, reviewed.blocks), (self.nodes["C11"].turnouts, reviewed.turnouts)):
            self.assertEqual([(s.slot, s.want.name) for s in got.slots], [(s.slot, s.want.name) for s in want.slots])

    def test_c13_leaves_out_switch_33_and_caps_only_8rb_t(self):
        self.assertEqual(self.case("C13"), (9, [], ["BS Switch 33"], ["Mast 8RB T"], []))

    def test_c2_leaves_out_35b_and_caps_only_24ra_t(self):
        self.assertEqual(self.case("C2"), (9, [], ["BS Switch 35b"], ["Mast 24RA T"], []))

    def test_a_left_out_node_says_its_blocks_wont_fit(self):
        note = SHEETS.wont_fit(self.nodes["C2"])
        self.assertIn("need 9 remote blocks", note)
        self.assertIn("Left out: BS Switch 35b, the Approach block of Mast 24RA T", note)
        self.assertIsNone(SHEETS.wont_fit(self.nodes["C11"]))

    def test_the_sheets_lamps_and_differences_follow_the_pin_map(self):
        rules = SHEETS.rules
        doc = SHEETS.apply(rules.build(self.std.inputs), self.std.inputs)
        for h in doc["heads"]:
            wrong = 0
            for r in h["routes"]:
                for c in SHEETS.CONDITIONS:
                    aspect = r["lcos_aspect"][c]
                    pins = h["signal"]["map"]  # a STOP/CLEAR head has no Approach: red
                    lamp = SETUP.LCOS_ASPECT[pins.get(aspect, pins["Stop"])["lamp"]] if aspect else None
                    self.assertEqual(r["lcos"][c], lamp, (h["id"], r["dest"], c))
                    jmri = (r["jmri"][c] or {}).get("head")
                    if jmri and lamp != jmri:
                        wrong += 1
                        said = f"with {rules.CONDITION[c]} it shows {lamp}, JMRI {jmri}"
                        listed = [d for d in h["differences"] if f"toward {r['dest']}: " in d["text"]]
                        self.assertTrue(any(said in d["text"] for d in listed), (h["id"], r["dest"], c))
            self.assertEqual(h["compare"]["cases"] - h["compare"]["match"], wrong, h["id"])

    def test_c32_holds_switches_123_125_with_no_cap(self):
        self.assertEqual(self.case("C32"), (4, [], [], [], []))

    def test_each_mast_sits_on_its_switchs_node(self):
        heads = {h.id: h for h in self.std.heads}
        want = {
            "Mast 102R T": "C42",
            "Mast 106RB S": "C42",
            "Mast 108R T": "C33",
            "Mast 110LB S": "C33",
            "Mast 116LA S": "C24",
            "Mast 122L B": "C24",
            "Mast 124R T": "C32",
            "Mast 126LA T": "C32",
        }
        self.assertEqual({h: heads[h].node for h in want}, want)
        self.assertEqual(self.case("C24"), (3, [], [], [], []))

    def test_c42_caps_no_head(self):
        self.assertEqual(self.case("C42")[2:], ([], [], []))
        self.assertLessEqual(self.case("C12")[0], 8)

    def test_no_main_level_node_caps_a_head_or_moves_a_mast(self):
        for n in ("C24", "C32", "C33", "C42"):
            with self.subTest(node=n):
                self.assertEqual(self.case(n)[1:4], ([], [], []))

    def test_every_head_has_a_node(self):
        self.assertEqual([h.id for h in self.std.heads if not h.node], [])

    def test_no_approved_head_capped_or_moved(self):
        for ns in self.nodes.values():
            left = {h for r in json.loads(PLAN.read_text(encoding="utf-8"))["left_out"] for h in r["heads"]}
            self.assertEqual({c.head for c in ns.caps} & self.approved - left, set())
            moved = {x for m in ns.moves for x in m.masts}
            self.assertEqual({h for h in self.approved if h.rsplit(" ", 1)[0] in moved}, set())

    def test_every_dropped_block_is_a_next_and_caps_every_head_that_needs_it(self):
        heads = {h.id: h for h in self.std.heads}
        for ns in self.nodes.values():
            capped = {(c.head, c.block) for c in ns.caps}
            for c in ns.caps:
                self.assertNotEqual(c.setup.shows("Clear"), "Clear")
            for w in ns.blocks.dropped:
                self.assertEqual(w.cls, "A-next")
                for hid in w.heads:
                    self.assertIn((hid, w.name), capped)
                    self.assertIn(w.name, heads[hid].approach)

    def test_cli_fails_only_on_errors(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(SLOTS.main(["--level", "1"]), 0)
        self.assertTrue(SLOTS.failed(self.nodes))
        self.assertTrue(self.nodes["C32"].errors)
        self.assertEqual(self.nodes["C13"].errors, [])


if __name__ == "__main__":
    unittest.main()
