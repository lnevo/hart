"""build_device_map.py: placeholder control points and LCOS device names for the main and upper levels."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from device_map_fixtures import BD, R, cp, rows, track  # noqa: E402
import device_map_master as master  # noqa: E402


class Pure(unittest.TestCase):
    def test_base_drops_half_letter_and_star(self):
        self.assertEqual([BD.base(x) for x in ("129A", "135B", "223*", "105")], ["129", "135", "223", "105"])

    def test_a_split_track_is_named_and_its_edge_found_at_build_time(self):
        """block_overrides.csv splits tracks by level and end switches, which survive a new export; the plan edge
        each is drawn on is looked up when the map is built."""
        found = [
            dict(t, level=3)
            for t in (
                track("Track 227-241", "241", "227", trial=["Track e63"]),
                track("Track 241 Spur", "241", trial=["Track e64"]),
                track("Track 1-2", "1", "2", trial=["Track e1", "Track e2"]),
            )
        ]
        head = ",".join(BD.block_override_rows.OVERRIDE_COLUMNS) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "split.csv"
            for text, want in (
                (head + "3,split,227,241,,,,,,\n", {"e63": "Track 227-241"}),
                (head + "3,split,9,10,,,,,,\n", "no track runs Switch 9 to Switch 10"),
                (head + "3,split,1,2,,,,,,\n", "drawn on Track e1, Track e2"),
                (head + "3,split,227,241,,,,,,\n3,split,227,241,,,,,,\n", "already split on line 2"),
                (head + "2,split,227,241,,,,,,\n", "no track runs Switch 227 to Switch 241"),
                ("edge,track\ne63,Track 227-241\n", "columns"),
            ):
                p.write_text(text, encoding="utf-8")
                with self.subTest(text=text):
                    if isinstance(want, dict):
                        self.assertEqual(BD.split_edges(p, found=found), want)
                    else:
                        with self.assertRaisesRegex(BD.MapError, want):
                            BD.split_edges(p, found=found)

    def test_control_point_lists_only_its_own_band_halves(self):
        cps = [cp("CP 129", 2, "129", "135"), cp("CP 223", 3, "223")]
        by_level = {2: {"129A", "135A", "105"}, 3: {"129B", "135B", "223*"}}
        got = BD.overrides_keys(cps, by_level)
        self.assertEqual(got["CP 129"]["switches"], ["129A", "135A"])
        self.assertEqual(got["CP 223"]["switches"], ["223*"])  # the moved switch keeps its star

    def test_switch_missing_from_its_band_fails(self):
        with self.assertRaises(BD.MapError):
            BD.overrides_keys([cp("CP 9", 2, "9")], {2: {"105"}})

    def test_switch_in_two_control_points_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cps.csv"
            p.write_text('level,interlocking,switches,area,notes\n2,CP 1,"1,3",West,\n2,CP 3,3,West,\n')
            with self.assertRaisesRegex(BD.MapError, "switch 3 is in CP 1 and CP 3"):
                BD.load_cps(p)

    def test_every_switch_needs_a_control_point_or_a_local_row(self):
        bands = [
            (
                "Main level",
                {
                    "nodes": {"a": dict(kind="switch", label="101A"), "b": dict(kind="switch", label="105")},
                    "strands": {},
                    "R": {"srow": {}},
                    "rail": {},
                },
                {},
            )
        ]
        cps, drawing = [cp("CP 105", 2, "105")], BD.Drawing(bands, {}, lambda b: [], {})
        over = {"edits": [{"op": "relabel", "map": {}}]}
        with self.assertRaisesRegex(BD.MapError, "switch 101 is in no control point"):
            BD.build(drawing, BD.MapInputs(over, cps, []))
        with self.assertRaisesRegex(BD.MapError, "switch 105 is in a control point and in"):
            BD.build(drawing, BD.MapInputs(over, cps, [], [R.LocalSwitch(0, "105", 2, "West")]))

    def test_track_names(self):
        sw, hx, bump = (lambda n: ("sw", n)), (lambda h: ("helix", h)), ("bumper", None)
        # parallel tracks are numbered by their ends' plan legs (plan_tracks.plan_order), not by the drawn row
        found = [
            dict(ends=(sw("101"), sw("105")), row=1, plan_ends=("101C", "105A"), trial=["Track e2"]),
            dict(ends=(sw("105"), sw("101")), row=2, plan_ends=("105B", "101B"), trial=["Track e1"]),
            dict(ends=(sw("113"), bump), row=0, trial=["Track e3"]),
            dict(ends=(sw("107"), sw("107")), row=0, trial=["Track e4"]),
            dict(ends=(sw("135"), hx("H1")), row=0, trial=["Track e5"]),
        ]
        import plan_tracks  # on sys.path once build_device_map is loaded

        plan_tracks.track_names(found)
        self.assertEqual(
            [t["name"] for t in found],
            ["Track 101-105 2", "Track 101-105 1", "Track 113 Spur", "Track 107 Loop", "Track 135-H1"],
        )

    def test_a_staging_part_keeps_its_bean_names_and_a_new_one_takes_the_next_free(self):
        """A part of a level whose beans the generator writes (staging) is a JMRI block of its own (owner,
        2026-11-20): its block and layout block names stay as its row has them, and a new part takes the next number
        free for both (IB:AUTO:<n>, ILB<n>), in name order, so no name shifts."""
        taken = {"IB:AUTO:0051", "ILB51", "ILB53", "IB:AUTO:0054"}
        got = master.part_bean_names(
            ["Track 9-11", "Track 1-3 at 1", "Track 11-13"], {"Track 11-13": ("IB:AUTO:0060", "ILB60")}, taken
        )
        self.assertEqual(
            got,
            {
                "Track 1-3 at 1": ("IB:AUTO:0052", "ILB52"),
                "Track 9-11": ("IB:AUTO:0055", "ILB55"),
                "Track 11-13": ("IB:AUTO:0060", "ILB60"),
            },
        )
        with self.assertRaisesRegex(
            BD.MapError, "Track 9-11: its row has jmri_name IB:AUTO:0051, which another bean has"
        ):
            master.part_bean_names(["Track 9-11"], {"Track 9-11": ("IB:AUTO:0051", "ILB70")}, taken)
        with self.assertRaisesRegex(BD.MapError, "Track 9-11: its row has a jmri_name or a layout_block, not both"):
            master.part_bean_names(["Track 9-11"], {"Track 9-11": ("IB:AUTO:0070", "")}, taken)

    def test_nodes_pack_lcos_ids_and_overflow_in_area_order(self):
        nodes = BD.Nodes([R.LcosNode(0, 2, "West", 33), R.LcosNode(0, 2, "West", 43)])
        n = nodes.pick(2, "West", "turnout", 8)
        self.assertEqual(n, 33)
        self.assertEqual([nodes.take(n, "turnout")[1] for _ in range(8)][::7], [3308, 3315])
        self.assertEqual(nodes.pick(2, "West", "turnout"), 43)  # node 33 is full
        self.assertEqual(nodes.take(43, "block"), (0, 4300))
        self.assertEqual(nodes.take(43, "signal"), (0, 4332))
        self.assertEqual(nodes.take(43, "sensor"), (0, 4367))
        with self.assertRaises(BD.MapError):
            nodes.pick(2, "North", "block")


class Output(unittest.TestCase):
    """The committed map against the rules it was built to (run build_device_map.py after changing inputs)."""

    def hand_thrown(self):
        """The switches whose turnout row carries the hand-thrown mark (docs/wiring/README.md: only mainline
        turnouts and the owner's exceptions are wired)."""
        return {
            r["user_name"].removeprefix("Switch ")
            for r in rows()
            if r["layer"] == "turnout" and r["role"] == "turnout" and r["notes"].startswith(BD.HAND_THROWN)
        }

    def test_only_mainline_switches_and_the_owners_exceptions_are_wired(self):
        turnouts = {
            r["user_name"].removeprefix("Switch "): r
            for r in rows()
            if r["layer"] == "turnout" and r["role"] == "turnout"
        }
        unwired = self.hand_thrown()
        self.assertEqual(unwired, {s for s, r in turnouts.items() if not r["system_name"]})
        for s in unwired:
            self.assertEqual((turnouts[s]["node"], turnouts[s]["comment"]), ("", ""), s)
        # a hand-thrown switch is a local one switches.csv does not mark wired; no control point switch is
        local = {row.switch: row for row in R.read_local_switches(BD.SWITCHES)}
        self.assertEqual(sorted(unwired - {s for s, r in local.items() if not r.wired}), [])
        self.assertIn("205", unwired)  # an Industry 3 spur switch
        self.assertEqual({"107", "121", "241"} & unwired, set())  # a control point, the exception, a local mainline
        self.assertTrue(local["121"].wired)
        self.assertTrue(all(r["system_name"].startswith("M2T") for s, r in turnouts.items() if s not in unwired))

    def test_every_switch_has_a_turnout_two_feedbacks_and_an_os_block(self):
        have = rows()
        cp_sw = [s for c in BD.load_cps() for s in c.switches]
        local = [row.switch for row in R.read_local_switches(BD.SWITCHES)]
        unwired = self.hand_thrown()
        dx = {"225"}  # the double crossover: an OS block and a detector per corner
        halves = {label[:-1] for _level, label in BD.half_blocks()}  # a single crossover: an OS block per half
        for s in cp_sw + local:
            os = [f"{s}{c}" for c in "abcd"] if s in dx else [f"{s}a", f"{s}b"] if s in halves else [s]
            kinds = sorted(
                x["layer"]
                for x in have
                if x["user_name"]
                in [f"Switch {s}", f"DCC Switch {s}", f"FB Switch {s} N", f"FB Switch {s} R"]
                + [f"OS Switch {o}" for o in os]
                + [f"BS Switch {o}" for o in os]
            )
            fb = [] if s in unwired else ["fb", "fb"]
            want = sorted(["block"] * len(os) + fb + ["occupancy"] * len(os) + ["turnout", "turnout"])
            self.assertEqual(kinds, want, s)

    def test_no_block_is_a_stop_while_the_stations_are_parked(self):
        """The Dispatcher stations are parked with the stations topic: the helix rows marked a
        stop at Switch 131A and 131B until then (docs/parked/UNPARK.md)."""
        self.assertEqual([x["user_name"] for x in rows() if x["layer"] == "block" and x["stop"]], [])
        self.assertTrue(all(x["stop"] in ("", "yes") for x in rows()))

    def test_dcc_continues_from_120_in_switch_order(self):
        got = [
            (x["user_name"], int(x["dcc"]))
            for x in rows()
            if x["layer"] == "turnout" and x["user_name"].startswith("Switch ")
        ]
        got.sort(key=lambda g: int(g[0].split()[1]))
        self.assertEqual([d for _, d in got], list(range(120, 120 + len(got))))
        aliases = {x["user_name"]: x["system_name"] for x in rows() if x["user_name"].startswith("DCC Switch ")}
        self.assertEqual(aliases["DCC Switch 101"], "MTT120")

    def test_detection_only_on_the_main_line(self):
        occ = {y["user_name"]: y for y in rows() if y["layer"] == "occupancy"}
        for x in rows():
            if x["layer"] == "block" and "off the main line" in x["notes"]:
                bs = "BS " + x["user_name"].removeprefix("Track ").removeprefix("OS ")
                # a virtual sensor, but no detector planned: dark until decided
                self.assertEqual((occ[bs]["system_name"], occ[bs]["node"], occ[bs]["notes"]), ("", "", BD.NO_DETECTOR))

    def test_system_names_unique_and_in_lcos_bands(self):
        seen = set()
        for x in rows():
            if not x["system_name"] or x["layer"] == "mast":
                continue
            self.assertFalse(x["system_name"].startswith(("IS", "IT", "IH:")), x["user_name"])  # physical only
            self.assertNotIn(x["system_name"], seen)
            seen.add(x["system_name"])
            uid = int(x["system_name"][3:] if x["layer"] != "head" else x["system_name"][2:]) % 100
            if x["system_name"].startswith("MTT"):
                continue  # LCC alias: its number is the DCC address
            band = {"turnout": range(8, 16), "occupancy": range(8), "head": range(32, 48), "fb": range(67, 100)}
            self.assertIn(uid, band[x["layer"]], x["user_name"])

    def test_no_staging_node_reused(self):
        staging = {1, 2, 3, 4, 5, 11, 12, 13}
        self.assertFalse({int(x["node"]) for x in rows() if x["node"]} & staging)

    def test_mast_names_follow_adr005(self):
        import re
        from hartlib.layout import level_masts

        for x in rows():
            if x["layer"] == "mast" and level_masts.is_level_virtual(x["jmri_name"]):
                # a destination at a buffer stop: Bumper <track> (owner ruling 47, ADR-005)
                self.assertIsNotNone(level_masts.BUMPER_USER.fullmatch(x["user_name"]), x["user_name"])
                self.assertTrue(x["comment"].endswith(" | buffer stop"), x["user_name"])
            elif x["layer"] == "mast" and not x["comment"].endswith(" | intermediate"):
                m = re.fullmatch(r"Mast (\d+)([LR])([AB]?)", x["user_name"])
                self.assertIsNotNone(m, x["user_name"])
                self.assertEqual(int(m.group(1)) % 2, 0)
                self.assertEqual(x["comment"].split(" | Switch ")[1], str(int(m.group(1)) - 1))

    def test_boards_follow_the_wiring_rules(self):
        """The rule's boards: turnouts on the 12V boards, heads after them on three pins in a row, never on a detector
        node's calibration pin. A frozen device (wiring.csv) keeps its own pins, which may span two boards: only
        the board limit and the calibration pin hold for it."""
        import re

        have = rows()
        frozen = {w.device for w in BD.frozen_wires()}
        by_node = {}
        for x in have:
            if x["node"] and not x["system_name"].startswith("MTT"):
                by_node.setdefault(x["node"], []).append(x)
        for node, xs in by_node.items():
            turnouts = [x for x in xs if x["layer"] == "turnout"]
            n12 = -(-len(turnouts) // 4)
            detectors = any(x["layer"] == "occupancy" for x in xs)
            boards = set()
            for x in xs:
                groups = [
                    (int(b), [int(p) for p in ps.split(",")])
                    for b, ps in re.findall(r"OU: (\d+) Ports: ([\d,]+)", x["comment"])
                ]
                if not groups:
                    continue
                boards.update(b for b, _ps in groups)
                if detectors:
                    self.assertNotIn((n12 + 1, 8), [(b, p) for b, ps in groups for p in ps], x["user_name"])
                if x["user_name"] in frozen:
                    continue
                if x["layer"] == "head":
                    pins = [p for _b, ps in groups for p in ps]
                    self.assertIn(len(pins), (1, 2, 3), x["user_name"])  # the pins it lights
                    if x["notes"] != BD.TWELVE_NOTE:
                        self.assertTrue(all(b > n12 for b, _ps in groups), x["user_name"])  # 5V after the 12V
                    if len(groups) == 1:
                        self.assertEqual(pins, sorted(set(pins)), x["user_name"])  # R, Y, G on rising pins
                    continue
                [(board, pins)] = groups  # the rule's: one board
                if x["layer"] == "turnout":
                    self.assertLessEqual(board, n12, x["user_name"])
            self.assertLessEqual(max(boards, default=0), BD.MAX_OU, node)

    def test_a_loop_back_into_its_control_point_has_home_signals(self):
        loop = {
            x["user_name"]: x["notes"]
            for x in rows()
            if x["layer"] == "mast" and " Loop" in x["notes"] and x["notes"].startswith("home signal")
        }
        self.assertEqual(
            loop,
            {
                "Mast 108LA": "home signal from Track 107 Loop 1",  # the balloon at CP 107
                "Mast 108LB": "home signal from Track 107 Loop 2",
            },
        )

    def test_the_balloon_loop_is_two_blocks_and_loop_1_keeps_its_detector(self):
        """Two masts facing one loop block into one OS block would be one mast to JMRI (LayoutBlockManager.
        getFacingBean returns one per block pair), so the loop is two blocks, parted halfway.
        Loop 1 keeps the loop's detector (node 33 block 5); Loop 2's is the owner's pin, node 53 block 1."""
        have = {(x["layer"], x["user_name"]): x for x in rows()}
        self.assertNotIn(("block", "Track 107 Loop"), have)
        for half, leg in ((1, "B"), (2, "C")):
            block = have[("block", f"Track 107 Loop {half}")]
            self.assertEqual(block["trial_name"], f"Track 107B-107C #{half}")  # piece 1 from leg B
            self.assertTrue(block["notes"].startswith(f"388.1 cm, half of the balloon loop from leg {leg}"))
        self.assertEqual(have[("occupancy", "BS 107 Loop 1")]["system_name"], "M2S3302")
        loop2 = have[("occupancy", "BS 107 Loop 2")]
        self.assertEqual((loop2["system_name"], loop2["node"], loop2["detector"]), ("M2S5300", "53", "planned"))
        self.assertEqual(loop2["jmri_name"], "IS:HART:C3:B:107_Loop_2")

    def test_a_double_crossover_is_a_block_per_corner(self):
        """With one OS block, or two, JMRI 5.16 records a through path between the two legs on one side of a
        double crossover (LayoutBlock.addThroughPath) and discovery paired 226RA with 224LB across it. Each corner
        is its own block, corner a keeps the detector, b to d take the owner's pins, and each mast protects its own corner (226RA at A, 226RB at
        D: the two legs on the west side, in different blocks)."""
        have = {(x["layer"], x["user_name"]): x for x in rows()}
        self.assertNotIn(("block", "OS Switch 225"), have)
        self.assertEqual(have[("occupancy", "BS Switch 225a")]["system_name"], "M2S3107")
        for c, packed in zip("bcd", ("M2S3104", "M2S3105", "M2S3106")):
            corner = have[("occupancy", f"BS Switch 225{c}")]
            self.assertEqual((corner["system_name"], corner["detector"]), (packed, "planned"))
            self.assertEqual(corner["jmri_name"], f"IS:HART:C3:B:OS225{c}")
        self.assertEqual(have[("mast", "Mast 226RA")]["notes"], "home signal from Track 223-225 1 into OS Switch 225a")
        self.assertEqual(have[("mast", "Mast 226RB")]["notes"], "home signal from Track 223-225 2 into OS Switch 225d")

    def test_every_device_has_a_virtual_name_from_its_own_name(self):
        """jmri_name (the JMRI device the panels use) of every turnout, occupancy, head and mast row comes from the
        row's user name alone, never from its draft physical name or the order rows are drawn or numbered in: moving or
        inserting a block or switch elsewhere changes no other device's virtual name."""
        from hartlib.layout import level_masts

        have = rows()
        blocks = [x["user_name"] for x in have if x["layer"] == "block"]
        occ = {x["user_name"]: x["jmri_name"] for x in have if x["layer"] == "occupancy"}
        self.assertEqual(occ, {BD.occupancy_user(b): BD.block_sensor(b) for b in blocks})  # one per block
        heads = {x["system_name"]: x["jmri_name"] for x in have if x["layer"] == "head" and x["system_name"]}
        unwired = {x["jmri_name"]: x["notes"] for x in have if x["layer"] == "head" and not x["system_name"]}
        for x in have:
            with self.subTest(row=x["user_name"]):
                if x["layer"] == "turnout":
                    self.assertEqual(x["jmri_name"], "IT:HART:C3:" + x["user_name"].rpartition(" ")[2])
                elif x["layer"] == "head":
                    self.assertEqual(x["jmri_name"], level_masts.head_name(x["user_name"], int(x["level"])))
                elif x["layer"] == "mast" and level_masts.is_level_virtual(x["jmri_name"]):
                    self.assertEqual(x["system_name"], x["jmri_name"])  # a hidden virtual mast, no heads
                elif x["layer"] == "mast":
                    self.assertTrue(level_masts.is_level_mast(x["jmri_name"]))
                    if x["system_name"]:
                        self.assertEqual(
                            level_masts.mast_heads(x["jmri_name"]),
                            [heads[h] for h in level_masts.mast_heads(x["system_name"])],
                        )
                    else:  # heads not placed on a board yet: virtual heads only
                        self.assertTrue(level_masts.mast_heads(x["jmri_name"]))
                        for h in level_masts.mast_heads(x["jmri_name"]):
                            self.assertEqual(unwired.get(h), BD.HEAD_NOT_WIRED, h)
                elif x["layer"] == "fb" or (x["layer"] == "block" and x["role"] == "helix"):
                    self.assertEqual(x["jmri_name"], "")  # DIRECT feedback; a helix block's beans are staging's
                elif x["layer"] == "block":
                    # a block's: today's number, block_numbering.csv's (naming-layers step 8,
                    # hartlib.layout.block_numbering, whose tests pin the order and the layout block beside it)
                    self.assertRegex(x["jmri_name"], r"^IB:C3:\d{4}$")
                if x["layer"] != "fb" and x["layer"] != "block":
                    self.assertTrue(x["jmri_name"])
        self.assertEqual(len(set(occ.values())), len(occ))

    def test_apb_intermediates_are_named_from_the_milepost(self):
        """A pair at the turnback of the 107 balloon loop (line A) and of the split Track 227-241 (line B), named from
        the sheets' milepost count: odd westbound, even eastbound, one head each."""
        got = {
            x["user_name"]: (x["cp"], x["notes"])
            for x in rows()
            if x["layer"] == "mast" and x["comment"].endswith(" | intermediate")
        }
        self.assertEqual(
            got,
            {
                "Mast A83": ("CP 107", "intermediate signal from Track 107 Loop 2 into Track 107 Loop 1 at MP A 8.39"),
                "Mast A84": ("CP 107", "intermediate signal from Track 107 Loop 1 into Track 107 Loop 2 at MP A 8.39"),
                "Mast B92": ("CP 225", "intermediate signal from Track 227-241 2 into Track 227-241 1 at MP B 9.27"),
                "Mast B93": ("CP 225", "intermediate signal from Track 227-241 1 into Track 227-241 2 at MP B 9.27"),
            },
        )
        self.assertEqual(
            {
                x["user_name"]: x["dir"]
                for x in rows()
                if x["layer"] == "mast" and x["comment"].endswith(" | intermediate")
            },
            {"Mast A83": "west", "Mast A84": "east", "Mast B92": "east", "Mast B93": "west"},
        )
        for name in got:
            self.assertTrue(
                next(x for x in rows() if x["user_name"] == name)["jmri_name"].startswith(
                    "IF$shsm:basic:one-searchlight("
                ),
                name,
            )
        self.assertEqual([BD.mast_plan.signal_number(8.49, w, "A") for w in (True, False)], [85, 84])
        self.assertEqual([BD.mast_plan.signal_number(9.19, w, "B") for w in (True, False)], [91, 92])
        self.assertEqual([BD.mast_plan.signal_number(9.2, w, "B") for w in (True, False)], [93, 92])

    def test_virtual_names(self):
        self.assertEqual(
            [
                BD.block_sensor(b)
                for b in ("Track 107-109", "Track 107 Loop 2", "OS Switch 225b", "Track 135-H1", "Track 101 Spur 1")
            ],
            [
                "IS:HART:C3:B:107-109",
                "IS:HART:C3:B:107_Loop_2",
                "IS:HART:C3:B:OS225b",
                "IS:HART:C3:B:135-H1",
                "IS:HART:C3:B:101_Spur_1",
            ],
        )
        self.assertEqual(
            [BD.occupancy_user(b) for b in ("Track 107 Loop 2", "OS Switch 225b")], ["BS 107 Loop 2", "BS Switch 225b"]
        )
        for bad in ("Track 1/2", "Track ", "Yard"):
            with self.assertRaises(BD.MapError):
                BD.block_sensor(bad)

    def test_check_virtual_stops_on_a_block_without_occupancy_or_a_name_twice(self):
        row = lambda layer, user, jmri="": dict(level=2, layer=layer, user_name=user, jmri_name=jmri, role="track")
        ok = [row("block", "Track 1-3"), row("occupancy", "BS 1-3", "IS:HART:C3:B:1-3")]
        BD.check_virtual(ok)
        with self.assertRaisesRegex(BD.MapError, "blocks and occupancy rows differ"):
            BD.check_virtual(ok + [row("block", "Track 3-5")])
        with self.assertRaisesRegex(BD.MapError, "given twice"):
            BD.check_virtual(ok + [row("block", "Track 3-5"), row("occupancy", "BS 3-5", "IS:HART:C3:B:1-3")])

    def test_corner_blocks_need_one_corner_per_leg(self):
        self.assertEqual(
            BD.xover_corners("7", {"A": "C", "B": "D", "C": "A", "D": "B"}),
            {"A": "OS Switch 7c", "B": "OS Switch 7d", "C": "OS Switch 7a", "D": "OS Switch 7b"},
        )
        with self.assertRaisesRegex(BD.MapError, "not one corner per leg"):
            BD.xover_corners("7", {"A": "A", "B": "A", "C": "C", "D": "D"})

    def test_a_line_blocks_role_comes_from_its_ends_never_its_name(self):
        """build() states each row's role (hand-off row 8): a line block's from its track's ends and loop flag, so a
        name that reads like another kind gives no role."""
        t = lambda name, *ends, loop=False: dict(name=name, ends=list(ends), loop=loop)  # noqa: E731
        self.assertEqual(BD.line_role(t("Track 1-3", ("sw", "1"), ("sw", "3")), None), "track")
        self.assertEqual(BD.line_role(t("Track 1-3", ("sw", "1"), ("sw", "3")), 2), "track")  # a split half
        self.assertEqual(BD.line_role(t("Track Helix", ("bumper", None), ("sw", "1")), None), "spur")
        self.assertEqual(BD.line_role(t("Track 1 Spur", ("sw", "1"), ("helix", "H")), None), "helix")
        self.assertEqual(BD.line_role(t("Track 1-1", ("sw", "1"), ("sw", "1"), loop=True), 1), "loop_half")
        with self.assertRaisesRegex(BD.MapError, "a balloon loop is two blocks"):
            BD.line_role(t("Track 1 Loop", ("sw", "1"), ("sw", "1"), loop=True), None)
        for ends, said in (
            (((("bumper", None), ("bumper", None))), "bumper and bumper"),
            ((("sw", "1"),), "sw"),
            ((("sw", "1"), ("link", "x")), "link and sw"),
            ((), "nothing"),
        ):
            with self.subTest(ends=ends), self.assertRaisesRegex(BD.MapError, f"Track X: a line block ends at {said};"):
                BD.line_role(t("Track X", *ends), None)

    def test_helix_top_crossover_tracks_are_not_loops(self):
        names = {x["user_name"] for x in rows() if x["layer"] == "block"}
        self.assertFalse({"Track 129 Loop", "Track 135 Loop"} & names)

    def test_generated_keys_match_the_control_point_file(self):
        over = BD.layer_files.read("plan_generated", "main_upper", BD.OVERRIDES.parent)
        names = [c.name for c in BD.load_cps()]
        self.assertEqual(list(over["control_points"]), names)
        self.assertEqual(
            {k: v["switches"] for k, v in over["stations"].items()},
            {k: v["switches"] for k, v in over["control_points"].items()},
        )
        self.assertTrue(all(v["tracks"] == [] for v in over["stations"].values()))


class FacingOnRoute(unittest.TestCase):
    """mast_routes.facing_on_route: the facing points a home mast's routes meet inside its control point."""

    @staticmethod
    def band(inner_cm=20.0):
        """Bumper X - (A) switch 1 (B) - (A) switch 3, with switch 1's C leg and switch 3's B and C legs to bumpers."""
        nodes = {k: dict(kind="bumper", ins={}, outs={}) for k in "XWYZ"}
        nodes["S1"] = dict(kind="switch", label="1", ins={}, outs={})
        nodes["S3"] = dict(kind="switch", label="3", ins={}, outs={})
        strands = {}
        for sid, (a, pa), (b, pb), cm in (
            ("e0", ("X", "A"), ("S1", "A"), 200.0),
            ("e1", ("S1", "B"), ("S3", "A"), inner_cm),
            ("e2", ("S1", "C"), ("W", "A"), 200.0),
            ("e3", ("S3", "B"), ("Y", "A"), 200.0),
            ("e4", ("S3", "C"), ("Z", "A"), 200.0),
        ):
            strands[sid] = dict(src=(a, pa), dst=(b, pb), cm=cm)
            nodes[a]["outs"][pa] = sid
            nodes[b]["ins"][pb] = sid
        return dict(nodes=nodes, strands=strands)

    def test_routes_through_the_interlocking(self):
        import mast_routes  # on sys.path once build_device_map is loaded

        one_cp = {"1": "CP 1", "3": "CP 1"}
        self.assertEqual(mast_routes.facing_on_route(self.band(), "S1", "A", one_cp), ["1", "3"])
        self.assertEqual(mast_routes.facing_on_route(self.band(), "S3", "B", one_cp), [])  # trailing all the way
        self.assertEqual(mast_routes.facing_on_route(self.band(), "S1", "A", {"1": "CP 1", "3": "CP 3"}), ["1"])
        self.assertEqual(
            mast_routes.facing_on_route(self.band(mast_routes.LONG_CM + 1), "S1", "A", one_cp), ["1"]
        )  # own signals

    def test_a_double_crossover_is_facing_from_any_leg(self):
        import mast_routes

        b = self.band()
        b["nodes"]["S3"]["kind"] = "dx"  # a route into it from its B leg still has a choice
        self.assertEqual(mast_routes.facing_on_route(b, "S3", "B", {"3": "CP 3"}), ["3"])


class ReachesSignal(unittest.TestCase):
    """mast_routes.reaches_signal: a home mast is placed only when a route it governs reaches another signal (owner,
    2026-11-19), as Mast 126L into Switch 129's dark spurs is not."""

    band = staticmethod(FacingOnRoute.band)  # X - (A) 1 (B) - (A) 3, 1's C and 3's B and C to bumpers

    @staticmethod
    def reaches(b, node, leg, posts, joined=None, bands=None):
        import mast_routes as routes

        return routes.reaches_signal(bands or [("Main level", b, {})], (0, node, leg), {0: set(posts)}, joined or {})

    def test_a_mast_into_dark_spurs_is_not_kept(self):
        # entering 1 at A: on to 3 and its two spurs, or 1's own spur; no mast faces on anywhere
        self.assertFalse(self.reaches(self.band(), "S1", "A", {("S1", "A")}))

    def test_a_mast_with_a_signal_beyond_it_is_kept(self):
        b = self.band()
        # a mast on 3's B leg faces a train coming back from it, not one going out: still dark that way
        self.assertFalse(self.reaches(b, "S1", "A", {("S1", "A"), ("S3", "B")}))
        # a train from bumper Y entering 3 at B trails to 1 at B, where a mast stands: a signal beyond
        self.assertTrue(self.reaches(b, "S3", "B", {("S3", "B"), ("S1", "B")}))

    def test_ends_that_run_on_reach_a_signal_and_bumpers_do_not(self):
        b = self.band()
        for sub, want in (("helix", True), ("open", True), ("bumper", False), ("link", False)):
            with self.subTest(end=sub):
                b["nodes"]["Z"].update(kind="end", sub=sub)
                self.assertEqual(self.reaches(b, "S1", "A", {("S1", "A")}), want)

    def test_a_joined_connector_is_followed_to_the_other_band(self):
        # Z on band 0 is a connector joined to band 1's connector L, whose track runs to band 1's switch 5 at A
        b = self.band()
        b["nodes"]["Z"].update(kind="end", sub="link")
        other = dict(
            nodes={
                "L": dict(kind="end", sub="link", ins={}, outs={"E": "f0"}),
                "S5": dict(kind="switch", label="5", ins={"A": "f0"}, outs={}),
            },
            strands={"f0": dict(src=("L", "E"), dst=("S5", "A"), cm=50.0)},
        )
        bands = [("Main level", b, {}), ("Upper level", other, {})]
        import mast_routes

        joined = {(0, "Z"): (1, "L"), (1, "L"): (0, "Z")}
        self.assertTrue(mast_routes.reaches_signal(bands, (0, "S1", "A"), {0: {("S1", "A")}, 1: {("S5", "A")}}, joined))
        self.assertFalse(mast_routes.reaches_signal(bands, (0, "S1", "A"), {0: {("S1", "A")}, 1: set()}, joined))

    def test_a_turnback_is_followed(self):
        b = self.band()
        # 1's C leg runs to a turnback and on round to 3's C leg, entered there with a mast facing on
        b["nodes"]["T"] = dict(kind="turnL", ins={0: "e2"}, outs={1: "e4"})
        b["strands"]["e2"] = dict(src=("S1", "C"), dst=("T", 0), cm=100.0)
        b["strands"]["e4"] = dict(src=("T", 1), dst=("S3", "C"), cm=100.0)
        b["nodes"]["S1"]["outs"]["C"], b["nodes"]["S3"]["outs"]["C"] = "e2", "e4"
        self.assertTrue(self.reaches(b, "S1", "A", {("S1", "A"), ("S3", "C")}))


if __name__ == "__main__":
    unittest.main()
