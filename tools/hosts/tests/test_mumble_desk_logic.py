"""The desk radio bridge's decisions (wiki/projects/remote-dispatch.md)."""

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
    root.use("tools/hosts/mac/mumble")
    from desk_logic import (
        RATE,
        SILENCE_DBFS,
        Transmitter,
        VoiceGate,
        dbfs,
        lead_in,
        should_send,
        static_bed,
        voice_level,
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

    def test_default_tone_is_the_level_that_keyed_the_radio(self) -> None:
        self.assertAlmostEqual(max(lead_in(400)), 32767 * 10 ** (-24 / 20), delta=2)


class StaticBed(unittest.TestCase):
    def test_bed_is_at_its_rms_level(self) -> None:
        bed = static_bed(1000, -54.0)
        self.assertEqual(len(bed), RATE)
        self.assertAlmostEqual(dbfs(bed), -54.0, delta=0.5)

    def test_bed_has_no_dc_or_hum_below_the_voice_band(self) -> None:
        bed = static_bed(1000, -30.0)
        self.assertLess(abs(sum(bed) / len(bed)), 5)
        # a 50 ms average stands in for content under 20 Hz
        step = RATE // 20
        means = [sum(bed[i : i + step]) / step for i in range(0, len(bed), step)]
        self.assertLess(max(abs(m) for m in means), 32768 * 10 ** (-30 / 20) / 10)

    def test_same_seed_same_bed(self) -> None:
        self.assertEqual(static_bed(20, -40.0), static_bed(20, -40.0))


class VoiceLevel(unittest.TestCase):
    def test_gain_turns_the_voice_down(self) -> None:
        self.assertEqual(voice_level([10000, -10000], -6.0206, 0.0), [5000, -5000])

    def test_peaks_are_held_under_the_ceiling(self) -> None:
        top = int(32767 * 10 ** (-13 / 20))
        out = voice_level([32767, -32768, 100], 0.0, -13.0)
        self.assertEqual(out, [top, -top, 100])


if __name__ == "__main__":
    unittest.main()
