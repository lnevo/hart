"""build_device_map.py: dark masts, room-only boards, switch pairs: wiki/decisions/ADR-028-main-upper-virtual-devices.md"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from device_map_fixtures import BD, R, rows, track  # noqa: E402


class MastsLeaveOutDarkMasts(unittest.TestCase):
    """mast_rule.masts leaves out every home mast no route of which reaches another signal, again and again until
    none is left out, and never counts a mast as its own signal beyond (code review, 2026-11-19)."""

    @staticmethod
    def build(tracks, ends=None):
        """A main band from `tracks` [(id, (node, port), (node, port), cm)], every switch in CP 1 but 3 (CP 3) and 7
        (local); `ends` {node: sub} for the track ends (bumper by default)."""
        nodes = {}
        for sid, (a, pa), (b, pb), _cm in tracks:
            for n in (a, b):
                if n not in nodes:
                    if n.startswith("S"):
                        nodes[n] = dict(kind="switch", label=n[1:], ins={}, outs={})
                    else:
                        nodes[n] = dict(kind="end", sub=(ends or {}).get(n, "bumper"), ins={}, outs={})
            nodes[a]["outs"][pa] = sid
            nodes[b]["ins"][pb] = sid
        strands = {sid: dict(src=a, dst=b, cm=cm, main=False) for sid, a, b, cm in tracks}
        band = dict(nodes=nodes, strands=strands, R=dict(srow={}))
        found = []
        for sid, (a, pa), (b, pb), cm in tracks:
            ref = lambda n: ("sw", n[1:]) if n.startswith("S") else ("bumper", None)  # noqa: E731
            found.append(
                dict(
                    level=2,
                    ends=(ref(a), ref(b)),
                    legs=[(a, pa), (b, pb)],
                    band=0,
                    cm=cm,
                    loop=False,
                    main=False,
                    row=0,
                    strands=[sid],
                    trial=[f"Track {sid}"],
                    name=f"Track {sid}",
                    plan_ends=tuple(f"{n[1:]}{p}" if n.startswith("S") else "end" for n, p in ((a, pa), (b, pb))),
                )
            )
        return [("Main level", band, {})], found

    def masts(self, tracks, cp_of, ends=None):
        import mast_rule as mr

        bands, found = self.build(tracks, ends)
        rails = {0: {n: 1 for n in bands[0][1]["nodes"] if n.startswith("S")}}
        rule = mr.MastInputs(cp_of, {}, set(), set(), set(), rails=rails)
        return sorted((m["node"], m["leg"]) for m in mr.masts(bands, found, rule, joined={}, levels={"Main level": 2}))

    def test_two_masts_in_a_row_into_dark_track_both_go(self):
        # X (200 cm) - 1 - (200 cm) - 3, 1's C and 3's B and C short spurs to bumpers: 1's mast at A sees 3's mast
        # at A beyond it, but 3's routes end at bumpers, so 3's goes, and then 1's has nothing beyond it either
        tracks = [
            ("e0", ("X", "E"), ("S1", "A"), 200.0),
            ("e1", ("S1", "B"), ("S3", "A"), 200.0),
            ("e2", ("S1", "C"), ("W", "E"), 20.0),
            ("e3", ("S3", "B"), ("Y", "E"), 20.0),
            ("e4", ("S3", "C"), ("Z", "E"), 20.0),
        ]
        self.assertEqual(self.masts(tracks, {"1": "CP 1", "3": "CP 3"}), [])
        # with X a helix end, 1's mast at B (a train from 3 heading for X) runs on to another level and stays
        self.assertEqual(self.masts(tracks, {"1": "CP 1", "3": "CP 3"}, {"X": "helix"}), [("S1", "B")])

    def test_a_route_back_to_its_own_mast_is_no_signal_beyond(self):
        # 1 (CP 1) and local 7 joined twice, 1's A to 7's B and 1's B to 7's A: a reversing loop through 7 that
        # brings a train back to the mast it started at; 1's C and 7's C are dark spurs, so both of 1's masts go
        tracks = [
            ("e0", ("S1", "A"), ("S7", "B"), 200.0),
            ("e1", ("S1", "B"), ("S7", "A"), 200.0),
            ("e2", ("S1", "C"), ("Z", "E"), 20.0),
            ("e3", ("S7", "C"), ("W", "E"), 20.0),
        ]
        self.assertEqual(self.masts(tracks, {"1": "CP 1"}), [])


class NoBoardRoomOnly(unittest.TestCase):
    """Only the draft plant's lack of board room leaves a mast's heads unplaced; any other plant error stops."""

    def test_no_board_room_is_its_own_error(self):
        self.assertTrue(issubclass(BD.NoBoardRoom, BD.MapError))
        nodes = BD.Nodes([])
        with self.assertRaises(BD.NoBoardRoom):
            nodes.place_mast(2, "Nowhere", (3,))

    def test_a_mast_takes_free_pins_on_any_board_in_use_before_a_new_one(self):
        # first fit over every 5V board, not only the last (no head left out while room exists);
        # each head takes only the pins it lights
        nodes = BD.Nodes([R.LcosNode(0, 2, "North", 52)])
        place = lambda pins: [p.ports for p in nodes.place_mast(2, "North", pins)[1]]  # noqa: E731
        self.assertEqual(place((3,)), [((1, 1), (1, 2), (1, 3))])
        self.assertEqual(place((3, 3))[0][0], (2, 1))  # six pins: not after the one head on board 1
        self.assertEqual(place((1, 3)), [((1, 4),), ((1, 5), (1, 6), (1, 7))])  # back on board 1, not a third
        self.assertEqual(place((2,)), [((2, 7), (2, 8))])  # red and yellow: board 2's last two pins
        self.assertEqual(place((1,)), [((1, 8),)])

    def test_a_head_takes_a_board_in_use_in_its_zone_on_either_level_before_a_new_one(self):
        nodes = BD.Nodes([R.LcosNode(0, 2, "North", 42), R.LcosNode(0, 3, "North", 22), R.LcosNode(0, 2, "West", 33)])
        nodes.used[22]["block"] = 1  # node 22's first 5V board is in use (calibration)
        nodes.used[42]["block"] = 1
        nodes.used[33]["block"] = 1
        nodes.boards[42][1].update(range(1, 8))  # node 42's is full
        self.assertEqual(nodes.zone(2, "North"), [42, 22])
        node, (head,) = nodes.place_mast(2, "North", (3,), prefer=[42])
        self.assertEqual((node, head.ports), (22, ((1, 1), (1, 2), (1, 3))))
        nodes.boards[22][1].update(range(1, 9))
        node, (head,) = nodes.place_mast(2, "North", (3,), prefer=[42])
        self.assertEqual((node, head.ports), (42, ((2, 1), (2, 2), (2, 3))))

    def test_the_committed_map_places_every_main_and_upper_head(self):
        # every head has a place in its zone once the pins a head does not light are free
        heads = {r["user_name"]: r for r in rows() if r["layer"] == "head" and r["level"] != "1"}
        self.assertNotIn("Head 126L", heads)  # no route past it reaches a signal (reaches_signal)
        self.assertEqual([h for h, r in heads.items() if r["notes"] == BD.HEAD_NOT_WIRED], [])
        self.assertTrue(heads["Head 132RA Top"]["system_name"] and heads["Head 132RB Bottom"]["system_name"])

    def test_each_committed_head_has_the_pins_it_lights(self):
        from hartlib.layout import level_masts

        from hartlib.layout import head_lamps, wiring

        snap = head_lamps.read()
        by_source = head_lamps.routes(snap)
        masts = {r["mast"]: r for r in level_masts.read() if str(r["level"]) != "1" and r["head_system_names"]}
        heads = {r["user_name"]: r for r in rows() if r["layer"] == "head" and r["level"] != "1"}
        for name, m in masts.items():
            users = [n.split("=", 1)[1] for n in m["head_system_names"].split(";") if "=" in n]
            kind = m["system_name"].split(":")[2].split("(")[0]
            want = head_lamps.mast_pins(snap, name, kind, len(users), by_source)
            got = tuple(len(wiring.head_text(heads[u]["comment"]).pins) for u in users)
            with self.subTest(mast=name):
                self.assertEqual(got, want)


class SwitchPairLists(unittest.TestCase):
    """Hand lists (block_overrides.csv) name a track by its end switches, so a renumber does not break them (source
    data row 5). The rows below are level 2 rows; the tracks are level 2 tracks."""

    HEAD = ",".join(BD.block_override_rows.OVERRIDE_COLUMNS) + "\n"

    def names(self, text, found):
        """read_block_splits over block_overrides.csv split rows of level 2, one per line of `text` (switch_a,
        switch_b, parallel, notes)."""
        text = "".join(
            "2,split," + line.rsplit(",", 1)[0] + ",,,,," + line.rsplit(",", 1)[1] + "\n" for line in text.splitlines()
        )
        found = [dict(t, level=2) for t in found]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "list.csv"
            p.write_text(self.HEAD + text, encoding="utf-8")
            return BD.block_override_rows.read_block_splits(p, found, BD.LEVELS)

    def test_a_pair_names_its_track_whichever_way_the_ends_are_stored(self):
        found = [track("Track 119-121", "121", "119"), track("Track 121-123", "121", "123", row=1)]
        self.assertEqual(self.names("119,121,,\n", found), {"Track 119-121"})

    def test_a_spur_has_no_second_switch(self):
        found = [track("Track 241 Spur", "241"), track("Track 227-241", "241", "227", row=1)]
        self.assertEqual(self.names("241,,,\n", found), {"Track 241 Spur"})

    def test_two_tracks_between_one_pair_need_parallel(self):
        found = [
            track("Track 211-217 2", "211", "217", row=5, legs=("C", "A")),
            track("Track 211-217 1", "211", "217", row=6, legs=("B", "B")),
        ]
        with self.assertRaisesRegex(
            BD.MapError,
            r"list.csv: line 2: level 2: 2 tracks run Switch 211 to Switch 217 "
            r"\(Track 211-217 1, Track 211-217 2\): give parallel",
        ):
            self.names("211,217,,\n", found)
        self.assertEqual(self.names("211,217,2,\n", found), {"Track 211-217 2"})
        with self.assertRaisesRegex(BD.MapError, "parallel 3 of Switch 211 to Switch 217, but 2 tracks"):
            self.names("211,217,3,\n", found)

    def test_a_pair_with_no_track_names_the_tracks_at_its_switches(self):
        found = [track("Track 119-121", "119", "121")]
        with self.assertRaisesRegex(
            BD.MapError,
            r"line 3: level 2: no track runs Switch 119 to Switch 123 \(tracks at those "
            r"switches: Track 119-121\)",
        ):
            self.names("119,121,,\n119,123,,\n", found)

    def test_one_track_named_twice_and_bad_rows_stop(self):
        found = [track("Track 119-121", "119", "121")]
        for text, msg in (
            ("119,121,,\n119,121,,\n", "already split on line 2"),
            ("121,119,,\n", "lower first"),
            ("x,121,,\n", "are switch numbers"),
            ("119,121,5,\n", "parallel '5'"),
        ):
            with self.subTest(text=text), self.assertRaisesRegex(BD.MapError, msg):
                self.names(text, found)

    def test_a_renumber_leaves_the_row_resolving(self):
        """The same hand row follows its track when the generated name changes with a switch renumber, which the old
        name-keyed rows did not ("was Track 123-125")."""
        before = [track("Track 121-123", "121", "123", row=2)]
        after = [track("Track 125-127", "125", "127", row=2)]
        self.assertEqual(self.names("121,123,,\n", before), {"Track 121-123"})
        with self.assertRaisesRegex(BD.MapError, "no track runs Switch 121 to Switch 123"):
            self.names("121,123,,\n", after)  # the row is retyped with the switches, not a name
        self.assertEqual(self.names("125,127,,\n", after), {"Track 125-127"})

    def test_a_loop_is_keyed_by_its_one_switch_twice(self):
        found = [track("Track 107 Loop", "107", "107", loop=True)]
        self.assertEqual(self.names("107,107,,\n", found), {"Track 107 Loop"})

    def test_the_committed_splits_resolve_in_the_plan(self):
        found = BD.named_tracks()
        self.assertEqual(BD.split_tracks(found=found), {"Track 227-241"})


if __name__ == "__main__":
    unittest.main()
