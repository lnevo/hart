"""The desk radio bridge's decisions (wiki/projects/remote-dispatch.md)."""
from __future__ import annotations

import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

with unittest.mock.patch.object(sys, "path", list(sys.path)):
    root.use("tools/hosts/mac/mumble")
    from desk_logic import (
        RATE,
        SILENCE_DBFS,
        Transmitter,
        VoiceGate,
        dbfs,
        lead_in,
        should_send,
    )


class Level(unittest.TestCase):
    def test_full_scale_square_is_zero_dbfs(self) -> None:
        self.assertAlmostEqual(dbfs([32767, -32767] * 10), 0.0, places=2)

    def test_silence_and_empty_are_floor(self) -> None:
        self.assertEqual(dbfs([0] * 960), SILENCE_DBFS)
        self.assertEqual(dbfs([]), SILENCE_DBFS)


class Gate(unittest.TestCase):
    def test_opens_on_speech_and_holds_through_the_hang_time(self) -> None:
        g = VoiceGate(open_dbfs=-40, close_dbfs=-48, hang_ms=100)
        self.assertFalse(g.feed(-60))
        self.assertTrue(g.feed(-30))
        for _ in range(4):
            self.assertTrue(g.feed(-60))
        self.assertFalse(g.feed(-60))

    def test_level_between_close_and_open_keeps_it_open(self) -> None:
        g = VoiceGate(open_dbfs=-40, close_dbfs=-48, hang_ms=40)
        g.feed(-30)
        for _ in range(10):
            self.assertTrue(g.feed(-44))


class OneTalker(unittest.TestCase):
    def test_first_talker_holds_the_radio_until_released(self) -> None:
        tx = Transmitter(release_s=0.5)
        self.assertTrue(tx.offer("ann", 0.0))
        self.assertFalse(tx.offer("bob", 0.1))
        self.assertTrue(tx.offer("ann", 0.2))
        tx.idle(0.6)
        self.assertTrue(tx.active)
        tx.idle(0.75)
        self.assertFalse(tx.active)
        self.assertTrue(tx.offer("bob", 0.8))
        kinds = [(e.kind, e.talker) for e in tx.events]
        self.assertEqual(kinds, [("tx start", "ann"), ("refused", "bob"), ("tx end", "ann"), ("tx start", "bob")])

    def test_repeated_refusals_log_once(self) -> None:
        tx = Transmitter()
        tx.offer("ann", 0.0)
        for t in range(5):
            tx.offer("bob", 0.01 * t)
        self.assertEqual(sum(e.kind == "refused" for e in tx.events), 1)

    def test_refusals_log_once_when_the_log_is_drained_between_packets(self) -> None:
        tx = Transmitter()
        tx.set_muted(True, 0.0)
        logged = []
        for t in range(5):
            tx.offer("bob", 0.01 * t)
            logged += tx.events
            tx.events = []
        self.assertEqual([(e.kind, e.detail) for e in logged], [("refused", "muted")])


class TimeOut(unittest.TestCase):
    def test_a_long_transmission_is_cut_until_the_talker_lets_go(self) -> None:
        tx = Transmitter(max_tx_s=2.0, release_s=0.5)
        t = 0.0
        while t <= 2.0:
            self.assertTrue(tx.offer("ann", t))
            t += 0.02
        self.assertFalse(tx.offer("ann", 2.1))
        self.assertFalse(tx.offer("ann", 2.2))
        self.assertTrue(tx.active)
        tx.idle(2.8)
        self.assertFalse(tx.active)
        self.assertTrue(tx.offer("ann", 3.0))
        self.assertIn("tx cut", [e.kind for e in tx.events])


class Mute(unittest.TestCase):
    def test_mute_cuts_the_talker_and_refuses_everyone(self) -> None:
        tx = Transmitter()
        tx.offer("ann", 0.0)
        tx.set_muted(True, 0.1)
        self.assertFalse(tx.active)
        self.assertFalse(tx.offer("ann", 0.2))
        self.assertFalse(tx.offer("bob", 0.3))
        tx.set_muted(False, 0.4)
        self.assertTrue(tx.offer("bob", 0.5))


class HalfDuplex(unittest.TestCase):
    def test_nothing_received_is_sent_while_transmitting(self) -> None:
        g, tx = VoiceGate(), Transmitter()
        tx.offer("ann", 0.0)
        self.assertFalse(should_send(g, tx, -10))
        self.assertFalse(g.is_open)
        tx.idle(5.0)
        self.assertTrue(should_send(g, tx, -10))


class Flush(unittest.TestCase):
    def test_mute_and_cut_ask_for_queued_audio_to_be_dropped(self) -> None:
        tx = Transmitter(max_tx_s=0.1)
        tx.offer("ann", 0.0)
        self.assertFalse(tx.flush)
        tx.offer("ann", 0.2)
        self.assertTrue(tx.flush)
        tx.flush = False
        tx.idle(1.0)
        tx.offer("bob", 1.1)
        tx.set_muted(True, 1.2)
        self.assertTrue(tx.flush)

    def test_nothing_is_sent_while_audio_still_plays(self) -> None:
        g, tx = VoiceGate(), Transmitter()
        self.assertFalse(should_send(g, tx, -10, playing=True))
        self.assertTrue(should_send(g, tx, -10, playing=False))


class LeadIn(unittest.TestCase):
    def test_lead_in_length_and_level(self) -> None:
        tone = lead_in(250, level_dbfs=-20)
        self.assertEqual(len(tone), RATE // 4)
        self.assertAlmostEqual(dbfs(tone), -23.0, delta=0.2)


if __name__ == "__main__":
    unittest.main()
