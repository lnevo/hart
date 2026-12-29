"""A frozen main or upper control point: freeze_wiring.py copies the rule's wiring into
wiring.csv, and build_device_map.py then gives those devices the same values and hands their node numbers and pins
to nothing else (Nodes.freeze, read_pins)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_device_map as bdm  # noqa: E402
import freeze_wiring as fw  # noqa: E402
from unittest import mock  # noqa: E402

from hartlib.layout import devices  # noqa: E402
from hartlib.layout import hand_lists, railroad  # noqa: E402

from hartlib.layout import wiring  # noqa: E402
from hartlib.layout.hand_lists import MastNode  # noqa: E402

HEAD = ",".join(wiring.COLUMNS) + "\n"


# wiring.csv keys a device by its ID; the test's own devices, which the device master does not
# have, are named here beside the repo's name store
TEST_NAMES = {
    ("2", "switch:9"): "Switch 9",
    ("2", "switch:999"): "Switch 999",
    ("2", "mast:1:A:west:single"): "Head 1L",
    ("2", "mast:9:A:west:single"): "Head 10L",
}


def names():
    return {**wiring.names_beside(wiring.PATH), **TEST_NAMES}


def wires(text: str) -> list:
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "wiring.csv"
        p.write_text(HEAD + text, encoding="utf-8")
        return wiring.read(p, names())


class TheNodes(unittest.TestCase):
    """Nodes.freeze holds a frozen device's number and pins; the rule gives the rest around them."""

    def nodes(self):
        return bdm.Nodes([railroad.LcosNode(2, 2, "North", 42), railroad.LcosNode(3, 2, "North", 52)])

    def test_a_frozen_turnout_keeps_its_number_and_the_rule_takes_the_next(self):
        nodes = self.nodes()
        nodes.freeze(wires('2,turnout,switch:123,,,,,,node:north-main-a,0,OU1,"1,2",wired,\n'))
        self.assertEqual(nodes.take(42, "turnout"), (1, 4209))
        self.assertEqual(nodes.take_frozen("turnout", "Switch 123").index, 0)
        self.assertIsNone(nodes.take_frozen("turnout", "Switch 123"))  # once

    def test_a_head_goes_round_frozen_pins(self):
        nodes = self.nodes()
        nodes.taken[(42, "turnout")] = {0, 1}  # one 12V board: OU1
        nodes.freeze(wires('2,head,mast:123:B:east:top,,,,,,node:north-main-a,0,OU2,"1,2,3",wired,\n'))
        place = lambda pins: nodes.place_mast(2, "North", pins, prefer=[42])  # noqa: E731
        self.assertEqual(place((3,)), (42, [(1, 4233, ((2, 4), (2, 5), (2, 6)))]))  # OU2-4..6, not on 1..3
        self.assertEqual(place((3,)), (42, [(2, 4234, ((3, 1), (3, 2), (3, 3)))]))  # OU2-7, 8 too few: OU3
        self.assertEqual(place((2,)), (42, [(3, 4235, ((2, 7), (2, 8)))]))  # red and yellow: OU2-7, 8
        nodes.used[42]["block"] = 1
        self.assertNotIn(8, nodes._free(42, 2))  # the calibration relay's pin

    def test_a_frozen_turnout_board_is_never_a_heads(self):
        """Switch 123 frozen on Turnout 7 (OU2): OU2 is a 12V board, so the rule's heads go on OU3."""
        nodes = self.nodes()
        nodes.freeze(wires('2,turnout,switch:123,,,,,,node:north-main-a,7,OU2,"7,8",wired,\n'))
        self.assertEqual(nodes.n12(42), 2)
        node, (top, _bottom) = nodes.place_mast(2, "North", (3, 3), prefer=[42])
        self.assertEqual((node, top.ports[0]), (42, (3, 1)))

    def test_the_rules_turnouts_go_round_a_frozen_heads_board(self):
        """A head frozen on OU2: the rule's turnouts take OU1 (Turnout 0 to 3) and not OU2 (4 to 7, LCOS's last),
        so a fifth turnout on the node stops, naming the frozen board."""
        nodes = self.nodes()
        nodes.freeze(wires('2,head,mast:1:A:west:single,,,,,,node:north-main-a,0,OU2,"1,2,3",wired,\n'))
        self.assertEqual([nodes.take(42, "turnout")[0] for _ in range(4)], [0, 1, 2, 3])
        nodes.check_boards()  # OU1 turnouts, OU2 the head
        with self.assertRaisesRegex(
            bdm.MapError,
            r"node 42: no turnout left \(frozen heads in wiring.csv hold "
            r"boards \[2\]\)",
        ):
            nodes.take(42, "turnout")

    def test_a_frozen_head_on_a_turnout_board_or_the_calibration_pin_stops(self):
        nodes = self.nodes()
        nodes.freeze(
            wires(
                '2,turnout,switch:123,,,,,,node:north-main-a,0,OU1,"1,2",wired,\n'
                '2,head,mast:1:A:west:single,,,,,,node:north-main-a,0,OU1,"3,4,5",wired,\n'
            )
        )
        with self.assertRaisesRegex(bdm.MapError, "node 42: heads on OU1, a 12V board a turnout is on"):
            nodes.check_boards()
        nodes = self.nodes()
        nodes.freeze(
            wires(
                '2,turnout,switch:123,,,,,,node:north-main-a,0,OU1,"1,2",wired,\n'
                '2,head,mast:1:A:west:single,,,,,,node:north-main-a,0,OU2,"6,7,8",wired,\n'
            )
        )
        nodes.used[42]["block"] = 1
        with self.assertRaisesRegex(bdm.MapError, "OU2-8, the calibration relay's pin"):
            nodes.check_boards()

    def test_a_frozen_head_above_the_last_board_stops(self):
        """One head on OU9 passes the count of boards (1 of 5) but the node has no OU9."""
        nodes = self.nodes()
        nodes.freeze(wires('2,head,mast:1:A:west:single,,,,,,node:north-main-a,0,OU9,"1,2,3",wired,\n'))
        with self.assertRaisesRegex(bdm.MapError, "node 42: a head is on OU9"):
            nodes.check_boards()

    def test_a_frozen_head_across_two_boards_holds_both(self):
        nodes = self.nodes()
        nodes.freeze(wires('2,head,mast:1:A:west:single,,,,,,node:north-main-a,0,OU2,"7,8,OU3-1",wired,\n'))
        self.assertEqual((nodes.boards[42][2], nodes.boards[42][3]), ({7, 8}, {1}))

    def test_a_frozen_device_on_a_node_the_rule_does_not_hold_stops(self):
        with self.assertRaisesRegex(bdm.MapError, "Switch 9 is on node 13, which lcos_nodes.csv does not list"):
            self.nodes().freeze(wires('2,turnout,switch:9,,,,,,node:west-lower-b,0,OU1,"1,2",wired,\n'))
        with self.assertRaisesRegex(bdm.MapError, "Switch 9 is on node 42, which .* does not list for the lower level"):
            self.nodes().freeze(wires('1,turnout,switch:9,,,,,,node:north-main-a,0,OU1,"1,2",wired,\n'))

    def test_what_a_node_gives_out_is_read_by_field(self):
        nodes = self.nodes()
        slot = nodes.take(42, "sensor")
        self.assertEqual((slot.slot, slot.packed), (0, 4267))
        _node, (top, bottom) = nodes.place_mast(2, "North", (1, 3), prefer=[42])
        self.assertEqual((top.signal, top.packed, top.ports), (0, 4232, ((1, 1),)))  # pinned red: one pin
        self.assertEqual((bottom.signal, bottom.ports), (1, ((1, 2), (1, 3), (1, 4))))
        self.assertEqual(bottom.text, "OU: 1 Ports: 2,3,4")
        nodes.pin({"Track A": (52, 3)})
        got = nodes.detector("Track A", 2, "North", 42, {})
        self.assertEqual((got.node, got.slot, got.packed), (52, 3, 5203))
        free = nodes.detector("Track B", 2, "North", 42, {})
        self.assertEqual((free.node, free.slot, free.packed), (42, 0, 4200))

    def test_a_mast_placed_on_a_node_with_no_board_run_stops_by_name(self):
        nodes = self.nodes()
        for _ in range(bdm.MAX_OU):  # a two-head mast a board: node 42's boards are full but pins 7, 8
            self.assertEqual(nodes.place_mast(2, "North", (3, 3), prefer=[42])[0], 42)
        self.assertEqual(nodes.place_mast(2, "North", (3,), prefer=[42])[0], 52)  # a board on 52, not a span
        nodes.pool = {(2, "North"): [42]}
        self.assertEqual(nodes.place_mast(2, "North", (3,), prefer=[42])[1][0].ports, ((1, 7), (1, 8), (2, 7)))
        nodes.place_mast(2, "North", (3, 3), prefer=[42])  # six of the seven pins left
        with self.assertRaisesRegex(
            bdm.NoBoardRoom, "level 2 North: no LCOS node of the zone has board room for a mast of 2 pins"
        ):
            nodes.place_mast(2, "North", (2,), prefer=[42])

    def test_a_listed_mast_goes_on_its_node_only(self):
        nodes = self.nodes()
        nodes.use_masts({"mast:9:B:west": MastNode(2, 52, False)})
        self.assertEqual(nodes.place_mast(2, "North", (3,), prefer=[42], mast="mast:9:B:west")[0], 52)
        nodes.boards[52].update({b: set(range(1, 9)) for b in range(1, bdm.MAX_OU + 1)})
        with self.assertRaisesRegex(bdm.NoBoardRoom, "mast:9:B:west: node 52 has no board room"):
            nodes.place_mast(2, "North", (3,), prefer=[42], mast="mast:9:B:west")
        with self.assertRaisesRegex(bdm.MapError, "mast:1:A:west on 99"):
            nodes.use_masts({"mast:1:A:west": MastNode(2, 99, False)})

    def homes(self, masts):
        nodes = bdm.Nodes(
            [
                railroad.LcosNode(2, 2, "North", 42),
                railroad.LcosNode(3, 2, "North", 52),
                railroad.LcosNode(4, 3, "North", 22),
                railroad.LcosNode(5, 3, "West", 23),
            ]
        )
        nodes.use_masts(masts)
        rows = [
            dict(layer="turnout", role="turnout", user_name=f"Switch {s}", node=42, id=f"switch:{s}", switch="", cp="")
            for s in ("9", "11")
        ]
        rows += [
            dict(layer="mast", role="home", user_name="", node="", id=m, switch=m.split(":")[1].rstrip("AB"), cp="CP 9")
            for m in masts
            if not m.startswith("mast:block")
        ]
        rows += [
            dict(layer="mast", role="home", user_name="", node="", id=m, switch="", cp="CP 9")
            for m in masts
            if m.startswith("mast:block")
        ]
        nodes.check_homes(rows, {"9": "CP 9", "11": "CP 9"})

    def test_a_mast_stays_on_its_switch_s_node_or_moves_whole_in_its_zone_with_notes(self):
        self.homes(
            {
                "mast:9A:B:west": MastNode(2, 42, False),
                "mast:9B:A:east": MastNode(2, 42, False),
                "mast:11:C:west": MastNode(2, 52, False, "full"),
                "mast:block:9B-11C#1:east": MastNode(2, 52, False, "full"),
            }
        )

    def test_a_mast_on_another_zone_s_node_stops(self):
        with self.assertRaisesRegex(bdm.MapError, "mast:11:C:west on node 23 is off its home's zone"):
            self.homes({"mast:11:C:west": MastNode(3, 23, False, "full")})
        with self.assertRaisesRegex(bdm.MapError, "mast:block:9B-11C#1:east on node 23 is off its home's zone"):
            self.homes({"mast:block:9B-11C#1:east": MastNode(3, 23, False, "full")})

    def test_a_zone_is_an_area_on_any_level(self):
        self.homes({"mast:11:C:west": MastNode(3, 22, False, "full")})
        nodes = bdm.Nodes(
            [
                railroad.LcosNode(2, 3, "North", 22),
                railroad.LcosNode(3, 2, "North", 42),
                railroad.LcosNode(4, 2, "North", 32),
                railroad.LcosNode(5, 2, "West", 33),
            ]
        )
        self.assertEqual(nodes.zone(2, "North"), [42, 32, 22])
        self.assertEqual(nodes.zone(3, "North"), [22, 42, 32])
        self.assertEqual(nodes.zone(3, "West"), [33])

    def test_one_switch_s_masts_on_two_nodes_stop(self):
        with self.assertRaisesRegex(bdm.MapError, "Switch 9's masts are on nodes 42, 52"):
            self.homes({"mast:9A:B:west": MastNode(2, 42, False), "mast:9B:A:east": MastNode(2, 52, False, "full")})

    def test_a_mast_off_its_home_with_no_notes_stops(self):
        with self.assertRaisesRegex(bdm.MapError, "mast:11:C:west on node 52 is off its home node 42 with no notes"):
            self.homes({"mast:11:C:west": MastNode(2, 52, False)})

    def test_a_12v_mast_takes_the_lowest_free_run_on_the_turnout_board(self):
        nodes = self.nodes()
        nodes.taken[(42, "turnout")] = {0, 1, 2, 3, 4}
        nodes.use_masts({"mast:9:B:east": MastNode(2, 42, True)})
        _node, (top, bottom) = nodes.place_mast(2, "North", (3, 3), mast="mast:9:B:east")
        self.assertEqual((top.ports, bottom.ports), (((2, 3), (2, 4), (2, 5)), ((2, 6), (2, 7), (2, 8))))
        nodes.check_boards()
        with self.assertRaisesRegex(bdm.NoBoardRoom, "no run of 3 free pins on a 12V board"):
            nodes.place_mast(2, "North", (3,), mast="mast:9:B:east")
        nodes.twelve_pins[42].clear()
        with self.assertRaisesRegex(bdm.MapError, "node 42: heads on OU2, a 12V board"):
            nodes.check_boards()

    def test_mast_nodes_csv_is_read_and_checked(self):
        p = Path(tempfile.mkdtemp()) / "mast_nodes.csv"
        p.write_text(
            "level,id,node,supply,notes\n2,mast:9:B:east,node:north-main-a,12V,x\n3,mast:201:C:east,node:west-upper-a,,\n"
        )
        self.assertEqual(
            hand_lists.read_mast_nodes(p),
            {
                "mast:9:B:east": MastNode(2, 42, True, "x", "node:north-main-a"),
                "mast:201:C:east": MastNode(3, 23, False, "", "node:west-upper-a"),
            },
        )
        for bad, why in (
            ("1,mast:9:B:east,node:north-main-a,,", "level"),
            ("2,switch:9,node:north-main-a,,", "no mast ID"),
            ("2,mast:9:B:east,42,,", "mast_nodes.csv line 2: node '42' is no node_id of lcos_nodes.csv"),
            ("2,mast:9:B:east,node:north-main-a,24V,", "supply"),
        ):
            p.write_text("level,id,node,supply,notes\n" + bad + "\n")
            with self.assertRaisesRegex(hand_lists.HandListError, why):
                hand_lists.read_mast_nodes(p)

    def test_switch_nodes_csv_is_read_and_checked(self):
        p = Path(tempfile.mkdtemp()) / "switch_nodes.csv"
        p.write_text("level,switch,node,notes\n2,123,node:north-upper-a,x\n3,201,node:west-upper-b,\n")
        self.assertEqual(
            hand_lists.read_switch_nodes(p),
            {
                "123": hand_lists.SwitchNode(2, 22, "x", "node:north-upper-a"),
                "201": hand_lists.SwitchNode(3, 53, "", "node:west-upper-b"),
            },
        )
        for bad, why in (
            ("1,123,node:north-upper-a,", "level"),
            ("2,,node:north-upper-a,", "empty"),
            ("2,123,x,", "switch_nodes.csv line 2: node 'x' is no node_id of lcos_nodes.csv"),
        ):
            p.write_text("level,switch,node,notes\n" + bad + "\n")
            with self.assertRaisesRegex(hand_lists.HandListError, why):
                hand_lists.read_switch_nodes(p)
        p.write_text("level,switch,node,notes\n2,123,node:north-upper-a,\n3,123,node:north-upper-a,\n")
        with self.assertRaisesRegex(hand_lists.HandListError, "listed twice"):
            hand_lists.read_switch_nodes(p)

    def test_a_copy_s_lcos_nodes_csv_beside_the_list_is_read(self):
        d = Path(tempfile.mkdtemp())
        (d / "lcos_nodes.csv").write_text("node_id,level,area,address,source\nnode:north-main-a,2,North,77,\n")
        (d / "switch_nodes.csv").write_text("level,switch,node,notes\n2,123,node:north-main-a,\n")
        self.assertEqual(hand_lists.read_switch_nodes(d / "switch_nodes.csv")["123"].node, 77)
        self.assertEqual(hand_lists.read_switch_nodes(d / "switch_nodes.csv", {"node:north-main-a": 5})["123"].node, 5)

    def test_a_listed_switch_stays_in_its_zone_on_a_listed_node(self):
        nodes = bdm.Nodes(
            [
                railroad.LcosNode(2, 2, "North", 42),
                railroad.LcosNode(3, 3, "North", 22),
                railroad.LcosNode(4, 3, "West", 23),
            ]
        )
        nodes.use_switches({"123": 22, "201": 42})
        self.assertEqual((nodes.switch_node("123", "North"), nodes.switch_node("125", "North")), (22, None))
        with self.assertRaisesRegex(bdm.MapError, "Switch 201 on node 42 is off its zone, West"):
            nodes.switch_node("201", "West")
        with self.assertRaisesRegex(bdm.MapError, "Switch 9 on 99, a node"):
            nodes.use_switches({"9": 99})

    def test_the_committed_switches_are_on_their_listed_nodes(self):
        listed = hand_lists.read_switch_nodes()
        placed = {
            r.user_name.split()[-1]: r.node
            for r in devices.load(bdm.OUT)
            if r.level_cell in ("2", "3") and r.layer == "turnout" and r.role == "turnout" and r.node
        }
        self.assertEqual({k: str(v.node) for k, v in listed.items()}, {k: placed[k] for k in listed})

    def test_the_committed_masts_are_on_their_listed_nodes(self):
        listed = hand_lists.read_mast_nodes()
        placed = {
            r.id: r.node
            for r in devices.load(bdm.OUT)
            if r.level_cell in ("2", "3") and r.layer == "mast" and r.role != "hidden"
        }
        self.assertEqual({k: str(v.node) for k, v in listed.items()}, placed)

    def test_a_frozen_row_with_no_lcos_number_stops_by_name(self):
        (wire,) = wires('2,turnout,switch:123,,,,,,node:north-main-a,0,OU1,"1,2",wired,\n')
        with self.assertRaisesRegex(bdm.MapError, "Switch 123 has no LCOS number to freeze"):
            self.nodes().freeze([wire._replace(index=None)])

    def test_a_frozen_row_the_map_does_not_use_stops(self):
        nodes = self.nodes()
        nodes.freeze(wires('2,turnout,switch:999,,,,,,node:north-main-a,0,OU1,"1,2",wired,\n'))
        with self.assertRaisesRegex(
            bdm.MapError,
            "frozen rows for devices the device map does not give: "
            r"\['turnout Switch 999'\]",
        ):
            nodes.check_frozen()


class TheBuild(unittest.TestCase):
    """build() over the committed inputs with frozen rows: the frozen devices keep their values."""

    @classmethod
    def setUpClass(cls):
        import build_layout_le as bl

        try:
            cls.solved = bdm.solve()
        except bl.BuildError as exc:
            if os.environ.get("SCHEMATIC_REQUIRED") == "1":
                raise
            raise unittest.SkipTest(str(exc))
        cls.rr = bdm.railroad.Railroad(bdm.sources(), upto="inputs")

    def build(self, frozen, pins=None, masts=None):
        _cp, rows, _parts = bdm.build(
            self.solved, bdm.MapInputs.of(self.rr), bdm.Supplied(frozen=frozen, pins=pins, masts=masts)
        )
        return {(r["layer"], r["user_name"]): r for r in rows}

    def freeze(self, cp, today="2026-11-21"):
        """wiring.csv as freezing `cp` writes it, read back: (the file, its rows' device wires, its detector pins)."""
        helix = {h["block"] for h in bdm.read_helix_tracks().values()}
        rows = fw.freeze_rows(cp, fw.device_rows(), fw.track_keys(), helix, today)
        text, _added, _turned = fw.merge(HEAD, rows)
        p = Path(tempfile.mkdtemp()) / "wiring.csv"
        p.write_text(text, encoding="utf-8")
        pins = bdm.read_pins() | bdm.read_pins(p)  # the committed file's pins, the frozen ones over them
        return p, bdm.frozen_wires(p), pins

    def test_frozen_where_the_rule_would_not_put_it(self):
        """Switch 123 frozen on node 22's Turnout 7 (OU2-7, 8) and Mast 124R on OU4: the build keeps both, and no
        other device takes those numbers or pins."""
        listed = bdm.read_mast_nodes()
        listed["mast:123:B:east"] = listed["mast:123:B:east"]._replace(node=22)  # its listed node, Switch 123's here
        got = self.build(
            wires(
                '2,turnout,switch:123,,,,,,node:north-upper-a,7,OU2,"7,8",wired,\n'
                '2,head,mast:123:B:east:top,,,,,,node:north-upper-a,8,OU4,"1,2,3",wired,\n'
                '2,head,mast:123:B:east:bottom,,,,,,node:north-upper-a,9,OU4,"4,5,6",wired,\n'
            ),
            masts=listed,
        )
        t = got[("turnout", "Switch 123")]
        self.assertEqual(
            (t["system_name"], str(t["node"]), t["comment"]),
            ("M2T2215", "22", "Node: 22 Turnout: 7 | OU: 2 Ports: 7,8"),
        )
        self.assertEqual(got[("turnout", "DCC Switch 123")]["comment"], t["comment"])
        top = got[("head", "Head 124R Top")]
        self.assertEqual((top["system_name"], top["comment"]), ("IH2240", "Node: 22 Signal: 8 | OU: 4 Ports: 1,2,3"))
        self.assertIn("(IH2240)(IH2241)", got[("mast", "Mast 124R")]["system_name"])
        on22 = [
            r
            for r in got.values()
            if str(r["node"]) == "22"
            and r["user_name"] not in ("Switch 123", "DCC Switch 123", "Head 124R Top", "Head 124R Bottom")
        ]
        self.assertNotIn("Node: 22 Turnout: 7", " ".join(r["comment"] for r in on22))
        self.assertFalse([r for r in on22 if "OU: 4 Ports: 1," in r["comment"]], "another head on OU4-1")
        self.assertFalse(
            [r for r in on22 if r["layer"] == "head" and "OU: 2 " in r["comment"] and r["notes"] != bdm.TWELVE_NOTE],
            "a head on OU2, the frozen turnout's 12V board",
        )

    def test_a_frozen_heads_ports_are_its_own(self):
        """Ports as wired, not three in a row: the comment gives them, and the rule's heads keep off them."""
        got = self.build(
            wires(
                '2,head,mast:123:B:east:top,,,,,,node:north-main-a,8,OU4,"2,4,6",wired,\n'
                '2,head,mast:123:B:east:bottom,,,,,,node:north-main-a,9,OU4,"1,3,5",wired,\n'
            )
        )
        self.assertEqual(got[("head", "Head 124R Top")]["comment"], "Node: 42 Signal: 8 | OU: 4 Ports: 2,4,6")

    def test_freezing_a_mast_by_halves_stops(self):
        with self.assertRaisesRegex(bdm.MapError, "Mast 124R: wiring.csv freezes 1 of its 2 head"):
            self.build(wires('2,head,mast:123:B:east:top,,,,,,node:north-main-a,8,OU4,"1,2,3",wired,\n'))

    def test_the_freeze_gives_the_same_map(self):
        """Freezing a control point as the rule has it changes no device row."""
        before = self.build([])
        p, frozen, pins = self.freeze("CP 123")
        self.assertEqual(wiring.digicon_rows(p), [])  # main and upper heads stay virtual: no Digicon head
        self.assertEqual(len([w for w in frozen if w.kind == "head"]), 6)
        self.assertEqual(self.build(frozen, pins), before)
        self.assertEqual(wiring.audit(p), [])  # what the freeze wrote passes the audit

    def test_a_frozen_control_point_reads_back_identically_with_its_detectors(self):
        """The proposal, frozen and read back from wiring.csv (devices and detector pins both), is the same rows."""
        before = self.build([])
        p, frozen, pins = self.freeze("CP 123")
        self.assertTrue(pins, "CP 123 has detectors to pin")
        self.assertEqual(wiring.held(p).cps, {"CP 123"})
        self.assertEqual(self.build(frozen, pins), before)

    def test_a_frozen_control_point_proposes_nothing_more(self):
        """A frozen control point with one device dropped from wiring.csv is no longer proposed for by the rule."""
        p, frozen, pins = self.freeze("CP 123")
        gone = next(w for w in frozen if w.kind == "fb")
        with self.assertRaisesRegex(bdm.MapError, f"CP 123 are frozen, but the rule proposes fb {gone.device}"):
            self.build([w for w in frozen if w is not gone], pins)
        block = "OS Switch 123"
        self.assertIn(block, bdm.read_pins(p))
        with self.assertRaisesRegex(bdm.MapError, "CP 123 are frozen, but the rule proposes .*occupancy of "):
            self.build(frozen, {k: v for k, v in pins.items() if k != block})


class TheCommand(unittest.TestCase):
    """freeze_wiring.py's rows and merge."""

    ROWS = [
        dict(
            level="2",
            cp="",
            layer="turnout",
            role="turnout",
            user_name="Switch 9",
            system_name="M2T4208",
            node="42",
            comment="Node: 42 Turnout: 0 | OU: 1 Ports: 1,2",
            blocks="",
            id="switch:9",
        ),
        dict(
            level="2",
            cp="",
            layer="turnout",
            role="lcc_alias",
            user_name="DCC Switch 9",
            system_name="MTT150",
            node="42",
            comment="Node: 42 Turnout: 0 | OU: 1 Ports: 1,2",
            blocks="",
            id="dcc:9",
        ),
        dict(
            level="2",
            cp="CP 9",
            layer="occupancy",
            role="os",
            user_name="BS Switch 9",
            system_name="M2S4200",
            node="42",
            comment="Node: 42 Block: 1",
            blocks="OS Switch 9",
            id="det:os:9",
        ),
        dict(
            level="2",
            cp="CP 9",
            layer="occupancy",
            role="track",
            user_name="BS 9-11",
            system_name="M2S4201",
            node="42",
            comment="Node: 42 Block: 2",
            blocks="Track 9-11",
            id="det:block:9B-11A",
        ),
        dict(
            level="2",
            cp="CP 9",
            layer="occupancy",
            role="spur",
            user_name="BS 9 Spur",
            system_name="",
            node="",
            comment="",
            blocks="Track 9 Spur",
            id="det:block:9C-end",
        ),
    ]
    KEYS = {"Track 9-11": dict(switch_a="9", switch_b="11", parallel="", half="")}

    def setUp(self):
        # a turnout row has no cp: its place is its switch's in the switch lists (devices.place), here CP 9's
        # (places.of stops on a place that is no id of the lists, so the stand-in is devices.place itself)
        patch = mock.patch.object(
            fw.devices,
            "place",
            lambda r, schematic=None: (
                r["cp"]
                if r["layer"] != "turnout"
                else "CP 9"
                if (r["level"], r["id"].split(":")[1]) == ("2", "9")
                else ""
            ),
        )
        patch.start()
        self.addCleanup(patch.stop)

    def test_rows(self):
        got = fw.freeze_rows("CP 9", self.ROWS, self.KEYS, set(), "2026-11-21")
        # each by its id, a track's detector by its switches; device stays empty
        self.assertEqual(
            [
                (r["kind"], r["id"], r["device"], r["switch_a"], r["node"], r["index"], r["board"], r["ports"])
                for r in got
            ],
            [
                ("turnout", "switch:9", "", "", "node:north-main-a", "0", "OU1", "1,2"),  # the LCC alias follows it
                ("detector", "det:os:9", "", "", "node:north-main-a", "1", "", ""),
                ("detector", "det:track:9-11", "", "9", "node:north-main-a", "2", "", ""),
            ],
        )  # its own id, the track key; the node by its node_id, not the address the wiring text gives
        self.assertTrue(all(r["status"] == "wired" for r in got))

    def test_a_node_lcos_nodes_csv_does_not_list_stops_the_freeze(self):
        with self.assertRaisesRegex(fw.FreezeError, "CP 9: switch:9: node 42 is no address of lcos_nodes.csv"):
            fw.freeze_rows("CP 9", self.ROWS, self.KEYS, set(), "2026-11-21", {"52": "node:north-main-b"})

    def test_a_planned_row_turns_wired_and_a_second_freeze_adds_nothing(self):
        planned = HEAD + "2,detector,det:track:9-11,,9,11,,,node:north-main-a,2,,,planned,the owner's pin\n"
        rows = fw.freeze_rows("CP 9", self.ROWS, self.KEYS, set(), "2026-11-21")
        text, added, turned = fw.merge(planned, rows)
        self.assertEqual((len(added), len(turned)), (2, 1))
        self.assertIn(
            "2,detector,det:track:9-11,,9,11,,,node:north-main-a,2,,,wired,\"the owner's pin; frozen from", text
        )
        again, added, turned = fw.merge(text, rows)
        self.assertEqual((again, added, turned), (text, [], []))

    def test_a_planned_row_the_map_does_not_follow_stops(self):
        planned = HEAD + "2,detector,det:track:9-11,,9,11,,,node:north-main-a,5,,,planned,the owner's pin\n"
        rows = fw.freeze_rows("CP 9", self.ROWS, self.KEYS, set(), "2026-11-21")
        with self.assertRaisesRegex(
            fw.FreezeError, "wiring.csv plans node:north-main-a input 5, the device map has node:north-main-a input 2"
        ):
            fw.merge(planned, rows)

    def test_stray_spaces_are_read_as_wiring_csv_reads_them(self):
        planned = HEAD + " 2 ,detector,det:track:9-11,,9,11,,,node:north-main-a,2,,,planned ,\n"
        rows = fw.freeze_rows("CP 9", self.ROWS, self.KEYS, set(), "2026-11-21")
        _text, added, turned = fw.merge(planned, rows)
        self.assertEqual((len(added), len(turned)), (2, 1))

    def test_a_line_block_is_frozen_with_its_own_levels_place(self):
        """A line block's cp lists its own level's places first (build_device_map.line_cp): a main level helix
        detector, "CP 127;Princess", is frozen with CP 127, never with the lower level station."""
        rows = [
            dict(
                level="2",
                cp="CP 127;Princess",
                layer="occupancy",
                role="helix",
                user_name="BS Helix Outer",
                system_name="M2S3101",
                node="31",
                comment="Node: 31 Block: 2",
                blocks="Track Helix Outer",
                id="det:block:101A-helix",
            )
        ]
        got = fw.freeze_rows("CP 127", rows, {}, {"Track Helix Outer"}, "2026-11-21")
        self.assertEqual(
            [(r["kind"], r["id"], r["node"], r["index"]) for r in got],
            [("detector", "det:block:101A-helix", "node:helix-upper-b", "2")],
        )
        with self.assertRaisesRegex(fw.FreezeError, "no main or upper control point 'Princess'"):
            fw.freeze_rows("Princess", rows, {}, {"Track Helix Outer"}, "2026-11-21")

    def test_a_head_across_two_boards_is_frozen_as_wired(self):
        rows = self.ROWS + [
            dict(
                level="2",
                cp="CP 9",
                layer="head",
                role="head",
                user_name="Head 10L",
                system_name="IH4232",
                node="42",
                comment="Node: 42 Signal: 0 | OU: 2 Ports: 7 | OU: 3 Ports: 8,7",
                blocks="",
                id="mast:9:A:west:single",
            )
        ]
        head = next(r for r in fw.freeze_rows("CP 9", rows, self.KEYS, set(), "2026-11-21") if r["kind"] == "head")
        self.assertEqual((head["board"], head["ports"]), ("OU2", "7,OU3-8,OU3-7"))
        [w] = wires(",".join(head[c] if "," not in head[c] else f'"{head[c]}"' for c in wiring.COLUMNS) + "\n")
        self.assertEqual(w.wiring_text, "Node: 42 Signal: 0 | OU: 2 Ports: 7 | OU: 3 Ports: 8,7")

    def test_the_kind_is_the_rows_role_not_its_name(self):
        """An OS block's detector is frozen by its block (role os), a track's by its end switches, whatever the
        names say; the LCC alias is skipped by its role (hand-off row 8)."""
        rows = [dict(self.ROWS[2], role="track"), dict(self.ROWS[1], role="turnout")]
        keys = {"OS Switch 9": dict(switch_a="9", switch_b="11", parallel="", half="")}
        got = fw.freeze_rows("CP 9", rows, keys, set(), "2026-11-21")
        self.assertEqual(
            [(r["kind"], r["id"], r["switch_a"]) for r in got],
            [("detector", "det:track:9-11", "9"), ("turnout", "dcc:9", "")],
        )

    def test_a_row_with_no_role_stops(self):
        rows = [{k: v for k, v in self.ROWS[2].items() if k != "role"}]
        with self.assertRaisesRegex(fw.devices.DevicesError, "occupancy 'BS Switch 9' has no role"):
            fw.freeze_rows("CP 9", rows, self.KEYS, set(), "2026-11-21")

    def test_wiring_text_with_no_pin_group_or_an_empty_pin_is_a_freeze_error(self):
        for comment in (
            "Node: 42 Turnout: 0",
            "Node: 42 Turnout: 0 | OU: 1",
            "Node: 42 Turnout: 0 | OU: 1 Ports:",
            "Node: 42 Turnout: 0 | OU: 1 Ports: ,",
            "Node: 42 Turnout: 0 | OU: 1 Ports: 1,,2",
            "Node: 42 Turnout: 0 | OU: 1 Ports: 1,",
        ):
            with self.subTest(comment):
                rows = [dict(self.ROWS[0], comment=comment)]
                with self.assertRaisesRegex(fw.FreezeError, "turnout Switch 9: its wiring .* gives no port"):
                    fw.freeze_rows("CP 9", rows, self.KEYS, set(), "2026-11-21")
        base = fw.wiring_row(level="2", status="wired")
        with self.assertRaises(fw.Skip):
            fw.pin_row(dict(self.ROWS[0], comment="Node: 42 Turnout: 0 | OU: 1 Ports: 1,,2"), base)
        row = fw.pin_row(dict(self.ROWS[0], comment="Node: 42 Turnout: 0 | OU: 1 Ports: 1,2"), base)
        self.assertEqual((row["board"], row["ports"]), ("OU1", "1,2"))

    def test_an_unreadable_device_master_exits_2_naming_the_file_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            missing = Path(d) / "no_such_master.csv"
            real_load = fw.devices.load
            with (
                mock.patch.object(fw.devices, "load", lambda files=None: real_load(missing)),
                mock.patch.object(fw.bdm, "read_helix_tracks", return_value={}),
                mock.patch.object(fw, "track_keys", return_value=self.KEYS),
                mock.patch("sys.stderr") as err,
            ):
                self.assertEqual(fw.main(["--cp", "CP 9", "--dry-run"]), 2)
        said = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertTrue(said.startswith(f"freeze_wiring.py: {missing}: "), said)

    def test_a_turnout_across_two_boards_stops(self):
        rows = [dict(self.ROWS[0], comment="Node: 42 Turnout: 0 | OU: 1 Ports: 1 | OU: 2 Ports: 2")]
        with self.assertRaisesRegex(fw.FreezeError, "spans two boards; only a head's pins may"):
            fw.freeze_rows("CP 9", rows, self.KEYS, set(), "2026-11-21")

    def test_what_cannot_be_frozen_stops(self):
        with self.assertRaisesRegex(fw.FreezeError, "no main or upper control point 'CP 8'; they are CP 9"):
            fw.freeze_rows("CP 8", self.ROWS, self.KEYS, set(), "2026-11-21")
        unplaced = self.ROWS + [
            dict(
                level="2",
                cp="CP 9",
                layer="head",
                role="head",
                user_name="Head 10L",
                system_name="",
                node="",
                comment="CP 9 | Switch 9",
                blocks="",
                id="mast:9:A:west:single",
            )
        ]
        with self.assertRaisesRegex(fw.FreezeError, "Head 10L has no node .*place it first"):
            fw.freeze_rows("CP 9", unplaced, self.KEYS, set(), "2026-11-21")

    def test_every_device_that_cannot_be_frozen_is_named_in_one_error(self):
        rows = [dict(self.ROWS[0], comment="CP 9 | Switch 9"), dict(self.ROWS[2], comment="Node: 42"), self.ROWS[3]]
        with self.assertRaises(fw.FreezeError) as cm:
            fw.freeze_rows("CP 9", rows, {}, set(), "2026-11-21")
        self.assertEqual(
            str(cm.exception).split("; "),
            [
                "CP 9: turnout Switch 9: its wiring 'CP 9 | Switch 9' gives no port",
                "occupancy BS Switch 9: its wiring 'Node: 42' gives no input",
                "BS 9-11: no track key for Track 9-11",
            ],
        )

    def test_a_row_holds_every_column_in_order_and_no_other(self):
        row = fw.wiring_row(level="2", kind="fb")
        self.assertEqual(list(row), wiring.COLUMNS)
        self.assertEqual((row["level"], row["kind"], row["node"]), ("2", "fb", ""))
        with self.assertRaisesRegex(fw.FreezeError, "no wiring.csv column cp"):
            fw.wiring_row(cp="CP 9")

    def test_an_unreadable_wiring_csv_exits_2_without_a_traceback(self):
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.object(fw.bdm, "read_helix_tracks", return_value={}),
            mock.patch.object(fw, "device_rows", return_value=self.ROWS),
            mock.patch.object(fw, "track_keys", return_value=self.KEYS),
            mock.patch.object(fw.wiring, "PATH", Path(d) / "wiring.csv"),
            mock.patch("sys.stderr") as err,
        ):
            self.assertEqual(fw.main(["--cp", "CP 9", "--dry-run"]), 2)
        self.assertIn("cannot read", "".join(c.args[0] for c in err.write.call_args_list))


class OsPins(unittest.TestCase):
    def test_an_os_block_is_pinned_by_its_id(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "wiring.csv"
            p.write_text(HEAD + "2,detector,det:os:123,,,,,,node:north-main-a,1,,,wired,\n", encoding="utf-8")
            self.assertEqual(bdm.read_pins(p, found=[], split=set()), {"OS Switch 123": (42, 0)})


if __name__ == "__main__":
    unittest.main()
