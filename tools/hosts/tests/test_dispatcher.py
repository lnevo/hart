from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/mac/dispatcher")
    from decide import Desk, Track, decide
    from route_table import BETWEEN, Move, Step, moves_from, occupancy_topics, read_panel
    from understand import understand

TABLES = root.REPO_ROOT / "jmri/layouts/hart/output/tables.xml"
PANEL = read_panel(TABLES)
PLACES = sorted(
    {s.block for s in PANEL.segments.values() if s.block.startswith("Track ") and not BETWEEN.match(s.block)}
)
CREWS = ["D749", "NVL", "CK1"]


def ends(start: str, direction: str) -> dict[str, list[tuple[str, str]]]:
    return {m.end: [(s.switch, s.state) for s in m.switches] for m in moves_from(PANEL, start, direction)}  # type: ignore[arg-type]


class Routes(unittest.TestCase):
    def test_scale_east_goes_straight_through_the_barn_crossover(self) -> None:
        self.assertEqual(ends("Track Scale", "east"), {"Track Barn": [("Switch 7", "CLOSED")]})

    def test_a_left_hand_crossover_diagonal_runs_b_to_d(self) -> None:
        self.assertEqual(
            ends("Track Barn", "west"),
            {"Track East Ext": [("Switch 7", "THROWN")], "Track Scale": [("Switch 7", "CLOSED")]},
        )

    def test_main_east_east_takes_33_reversed_to_the_east_lead(self) -> None:
        self.assertEqual(ends("Track Main East", "east"), {"Track East Lead": [("Switch 33", "THROWN")]})

    def test_a_right_hand_crossover_diagonal_runs_a_to_c(self) -> None:
        routes = ends("Track Main West", "east")
        self.assertEqual(routes["Track West Ext"], [("Switch 23", "CLOSED")])
        self.assertEqual(routes["Track East Lead"][0], ("Switch 23", "THROWN"))

    def test_the_ladder_reaches_every_s_track_with_each_switch_set(self) -> None:
        routes = ends("Track East Lead", "west")
        self.assertTrue({"Track S-1", "Track S-2", "Track S-3", "Track S-4"} <= routes.keys())
        self.assertEqual(
            routes["Track S-1"], [("Switch 33", "CLOSED"), ("Switch 31", "THROWN"), ("Switch 29", "THROWN")]
        )

    def test_every_step_names_an_mqtt_turnout(self) -> None:
        for sw in PANEL.switches.values():
            self.assertTrue(sw.system.startswith("M2T"), sw)

    def test_blocks_map_to_occupancy_topics(self) -> None:
        self.assertTrue(occupancy_topics(TABLES)["Track Scale"].startswith("track/sensor/"))


class Understand(unittest.TestCase):
    def test_misheard_call_signs_still_find_the_crew(self) -> None:
        for text in ("NCK1 to dispatch.", "Dispatcher, this is train DK1."):
            c = understand(text, CREWS, PLACES)
            self.assertEqual((c.kind, c.crew), ("call-in", "CK1"), text)

    def test_a_code_run_into_the_word_before_it_is_found(self) -> None:
        self.assertEqual(understand("Dispatcher, this is TrainNVL.", CREWS, PLACES).crew, "NVL")
        self.assertEqual(understand("dispatcher this is train NPL", CREWS, PLACES).crew, "NVL")
        self.assertIsNone(understand("dispatcher this is the yard", CREWS, PLACES).crew)

    def test_a_crew_calling_is_a_call_in_even_when_dispatcher_is_misheard(self) -> None:
        self.assertEqual(understand("Train NVL, calling distance.", CREWS, PLACES).kind, "call-in")

    def test_the_last_direction_said_wins(self) -> None:
        c = understand("I'm sure SPK1 is on scale, heading westbound, sorry, eastbound.", CREWS, PLACES)
        self.assertEqual((c.kind, c.place, c.direction), ("request", "Track Scale", "east"))

    def test_main_east_is_not_main_west_and_east_alone_is_no_destination(self) -> None:
        c = understand(
            "Train CK1 would like to proceed eastbound on main east through switch 33 to east", CREWS, PLACES
        )
        self.assertEqual((c.place, c.destination, c.direction), ("Track Main East", None, "east"))

    def test_a_place_name_with_east_in_it_is_not_a_direction(self) -> None:
        c = understand("D 7 4 9 at Barn heading west to East Ext", CREWS, PLACES)
        self.assertEqual(
            (c.crew, c.place, c.destination, c.direction), ("D749", "Track Barn", "Track East Ext", "west")
        )

    def test_roger_is_a_read_back(self) -> None:
        self.assertEqual(understand("Roger, dispatch train TK1, proceeding", CREWS, PLACES).kind, "read-back")


MOVE = Move("Track Scale", "east", "Track Barn", (Step("Switch 7", "M2T1308", "CLOSED"),), ())


class Decide(unittest.TestCase):
    def run_call(self, text: str, desk: Desk, states: dict[str, str], busy: set[str] = frozenset()):  # type: ignore[assignment]
        return decide(
            understand(text, CREWS, PLACES),
            desk,
            Track(
                lambda p, d: [MOVE] if (p, d) == ("Track Scale", "east") else [],
                states,
                lambda b: b in busy,
                {"7": "Barn"},
            ),
        )

    def test_a_whole_exchange(self) -> None:
        desk = Desk()
        self.assertEqual(self.run_call("CK1 to dispatcher", desk, {}).text, "C K 1, dispatcher. Go ahead, over.")
        r = self.run_call("on scale eastbound", desk, {"M2T1308": "THROWN"})
        self.assertIn("Switch 7 at Barn normal", r.text)
        self.assertIn("authorized eastbound, Scale to Barn", r.text)
        self.assertEqual(r.commands, ("track/cmd/turnout/1308 CLOSED",))
        self.assertIn("Read back correct, Scale to Barn", self.run_call("roger, scale to barn", desk, {}).text)

    def test_a_lined_switch_needs_no_command(self) -> None:
        r = self.run_call("CK1 on scale eastbound", Desk(), {"M2T1308": "CLOSED"})
        self.assertEqual((r.commands, r.lined), ((), ("Switch 7",)))

    def test_an_occupied_block_holds_the_train(self) -> None:
        r = self.run_call("CK1 on scale eastbound", Desk(), {}, {"Track Barn"})
        self.assertIn("Hold at Scale, Barn is occupied", r.text)
        self.assertEqual(r.commands, ())

    def test_chatter_not_addressed_to_the_dispatcher_gets_no_reply(self) -> None:
        self.assertEqual(self.run_call("okay coming back now", Desk(), {}).text, "")
        self.assertIn("say again", self.run_call("dispatcher, mumble mumble", Desk(), {}).text)

    def test_say_again_repeats_the_last_transmission(self) -> None:
        desk = Desk(last="C K 1, dispatcher. Go ahead, over.")
        self.assertEqual(self.run_call("Dispatcher, you cut off after scale to where?", desk, {}).text, desk.last)

    def test_scale_to_east_main_is_refused_not_turned_into_barn(self) -> None:
        r = self.run_call("train D749 is at scale, heading east to East Main.", Desk(), {})
        self.assertIn("Unable, no route from Scale to Main East", r.text)

    def test_a_far_destination_gets_the_first_leg_en_route(self) -> None:
        r = decide(
            understand("NVL at K-1 headed to Main West", CREWS, PLACES),
            Desk(),
            Track(lambda p, d: moves_from(PANEL, p, d), {}, lambda b: False, {}),
        )
        self.assertIn("westbound to Main West via West Ext", r.text)
        self.assertIn("authorized westbound, K-1 to West Ext", r.text)

    def test_a_crew_with_no_place_is_where_it_last_said(self) -> None:
        desk = Desk()

        def live(p: str, d: str) -> list[Move]:
            return moves_from(PANEL, p, d)  # type: ignore[arg-type]

        decide(understand("NVL is clear at Barn", CREWS, PLACES), desk, Track(live, {}, lambda b: False, {}))
        call = understand(
            "Dispatcher, we're still at Barn. We need to head west onto Main East Extension.", CREWS, PLACES
        )
        self.assertEqual((call.place, call.direction, call.destination), ("Track Barn", "west", "Track East Ext"))
        call = understand(
            "This is NVL. We need to head west onto the main to East Main Extension to continue to K-2.", CREWS, PLACES
        )
        self.assertEqual((call.place, call.direction, call.destination), (None, "west", "Track K-2"))
        r = decide(call, desk, Track(live, {}, lambda b: False, {}))
        self.assertIn(
            "Your route to K-2: westbound to East Ext, reverse, eastbound to K-2 via Main East and East Lead", r.text
        )
        self.assertIn("authorized westbound, Barn to East Ext, on the signal. Report clear at East Ext", r.text)

    def test_a_through_route_stays_out_of_the_yard(self) -> None:
        cps = {"1": "Brick Plane", "3": "Brick Plane", "5": "Brick Plane", "7": "Barn"}
        cps |= dict.fromkeys(("23", "31", "33"), "East End") | dict.fromkeys(("35", "37", "39"), "Princess")

        def live(p: str, d: str) -> list[Move]:
            return moves_from(PANEL, p, d)  # type: ignore[arg-type]

        r = decide(
            understand("NVL at Barn headed to K-2", CREWS, PLACES), Desk(), Track(live, {}, lambda b: False, cps)
        )
        self.assertIn("authorized westbound, Barn to East Ext", r.text)
        self.assertNotIn("S-1", r.text)

    def live(self, p: str, d: str) -> list[Move]:
        return moves_from(PANEL, p, d)  # type: ignore[arg-type]

    def call(self, text: str, desk: Desk) -> str:
        return decide(understand(text, CREWS, PLACES), desk, Track(self.live, {}, lambda b: False, {"7": "Barn"})).text

    def test_report_clear_gets_the_next_piece_toward_the_goal(self) -> None:
        desk = Desk()
        self.call("NVL at Barn headed to K-2", desk)
        self.assertIn("eastbound, East Ext to Main East", self.call("NVL clear at East Ext", desk))

    def test_a_wrong_read_back_is_corrected(self) -> None:
        desk = Desk()
        self.call("NVL at Barn headed to K-2", desk)
        self.assertIn(
            "Negative. Your authority is westbound, Barn to East Ext", self.call("roger, NVL to Main East", desk)
        )
        self.assertIn("Read back correct", self.call("roger, NVL Barn to East Ext", desk))

    def test_track_under_another_crews_authority_holds_the_train(self) -> None:
        desk = Desk()
        self.call("NVL on scale eastbound", desk)
        self.assertIn("under authority of N V L", self.call("CK1 at East Ext heading east to Barn", desk))

    def test_a_garbled_call_from_a_known_crew_gets_say_again(self) -> None:
        self.assertEqual(self.call("Train NVL is heading 2-bar.", Desk()), "N V L, dispatcher. Say again, over.")

    def test_clear_to_the_limit_is_a_read_back_and_clear_at_is_arrival(self) -> None:
        desk = Desk()
        self.call("NVL at scale heading east to K-2", desk)
        self.assertIn("Read back correct, Scale to Barn", self.call("Train NVL is clear to barn.", desk))
        self.assertIn("authorized westbound, Barn to East Ext", self.call("NVL clear at Barn", desk))

    def test_no_legal_move_is_refused(self) -> None:
        self.assertIn("Unable", self.run_call("CK1 on scale westbound to barn", Desk(), {}).text)


if __name__ == "__main__":
    unittest.main()
