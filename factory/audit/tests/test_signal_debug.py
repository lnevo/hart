"""tools/mqtt/signal_debug.py (R74's exception): who may run it, what it sends, and that JMRI always gets the head back.

A fake broker stands in for the mosquitto clients and a fake flag script for the Yardmaster flag; nothing connects.
"""

from __future__ import annotations

import contextlib
import io
import itertools
import os
import signal
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from collections.abc import Callable, Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/mqtt")
import mosquitto_cli as mc  # noqa: E402
import signal_debug as sd  # noqa: E402

HEAD = "track/signalhead/432"
MODE = "track/bridge/sml_mode"
OWNED = {
    "track/bridge/sml_mode": "enabled",
    "track/bridge/status": "online",
    "track/signalmast/432": "Clear; Lit; Held",
    HEAD: "Flashing Yellow",
}
BACK = [(HEAD, "Flashing Yellow")] * 2
STATUS = "operating: by=agent task=sig since=x layout_off=no reason="


class FakeBroker:
    def __init__(self, retained: dict[str, str]) -> None:
        self.kept = dict(retained)
        self.sent: list[tuple[str, str]] = []
        self.failures = 0
        self.after_send: Callable[[int], None] = lambda count: None

    def __call__(self, cmd: Sequence[str]) -> subprocess.CompletedProcess[str]:
        words = list(cmd)
        topic = words[words.index("-t") + 1]
        if words[0] == mc.SUB:
            out = f"{topic} {self.kept[topic]}\n" if topic in self.kept else ""
            return subprocess.CompletedProcess(words, 0 if out else mc.TIMED_OUT_STATUS, out, "")
        if "-r" in words or "-n" in words:
            raise AssertionError(f"a retained publish: {words}")
        if self.sent and self.failures:
            self.failures -= 1
            return subprocess.CompletedProcess(words, 1, "", "refused")
        self.sent.append((topic, words[words.index("-m") + 1]))
        self.after_send(len(self.sent))
        return subprocess.CompletedProcess(words, 0, "", "")


class SignalDebug(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "logs/signal.log"
        self.flag_script = Path(tmp.name) / "flag"
        self.slept: list[float] = []
        self.sleep: Callable[[float], None] = self.slept.append
        self.out = self.err = ""
        self.grant(sd.GRANT)

    def grant(self, reason: str, holder: int = 0) -> None:
        self.flag_script.write_text(
            f"#!/bin/sh\ncase $1 in status) echo '{STATUS}{reason}' ;; holder) echo why >&2; exit {holder} ;; esac\n",
            encoding="utf-8",
        )
        self.flag_script.chmod(0o755)

    def go(self, broker: FakeBroker, *args: str) -> int:
        out, err = io.StringIO(), io.StringIO()
        with (
            unittest.mock.patch.object(sd, "LOG", self.log),
            unittest.mock.patch.object(sd, "FLAG_SCRIPT", self.flag_script),
            unittest.mock.patch.object(sd, "mqtt_broker", lambda: "broker.invalid"),
            unittest.mock.patch.object(sd.time, "sleep", lambda s: self.sleep(s)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = sd.main(list(args or ("IH432", "Red", "--seconds", "1")), run=broker)
        self.out, self.err = out.getvalue(), err.getvalue()
        return code

    def refused(self, broker: FakeBroker, word: str) -> None:
        self.assertEqual(self.go(broker), 2)
        self.assertIn(word, self.err)
        self.assertEqual(broker.sent, [])

    def test_the_head_gets_the_test_aspect_then_jmris_own_and_both_are_logged_first(self) -> None:
        broker = FakeBroker(OWNED)
        logged: list[int] = []
        broker.after_send = lambda count: logged.append(len(self.log.read_text(encoding="utf-8").splitlines()))
        self.assertEqual(self.go(broker, "IH432", "Red", "--seconds", "7"), 0, self.err)
        self.assertEqual(broker.sent, [(HEAD, "Red"), *BACK])
        self.assertEqual((logged, len(self.slept)), ([1, 2, 3], 7 + 1))
        self.assertEqual(broker.kept, OWNED)
        lines = self.log.read_text(encoding="utf-8").splitlines()
        self.assertIn(f"task=sig topic={HEAD} payload=Red test 7s", lines[0])
        self.assertIn(f"task=sig topic={HEAD} payload=Flashing Yellow give back", lines[1])

    def test_only_the_holder_with_the_owners_signal_debugging_grant_sends(self) -> None:
        self.grant(sd.GRANT, holder=3)
        self.refused(FakeBroker(OWNED), "why")
        for reason in ("", "speed matching", "signal debugging", f"not {sd.GRANT}"):
            with self.subTest(reason=reason):
                self.grant(reason)
                self.refused(FakeBroker(OWNED), "the owner's grant does not say")

    def test_the_real_flag_script_refuses_an_idle_layout(self) -> None:
        broker = FakeBroker(OWNED)
        self.flag_script = hartlib.root.REPO_ROOT / "tools/hosts/operating.sh"
        with unittest.mock.patch.dict(os.environ, {"HART_OPERATING_FLAG": str(self.log.parent / "none")}):
            self.refused(broker, "no Yardmaster holds the layout")

    def test_nothing_is_sent_unless_jmri_drives_the_head_and_the_bridge_is_up(self) -> None:
        for topic, value, word in (
            ("track/bridge/sml_mode", "disabled", "sml_mode is disabled"),
            ("track/bridge/sml_mode", "enabling", "sml_mode is enabling"),
            ("track/bridge/sml_mode", "", "sml_mode is not set"),
            ("track/state", "OFFLINE", "JMRI is offline"),
            ("track/bridge/status", "offline", "bridge is offline"),
            ("track/signalmast/432", "", "never reported"),
            (HEAD, "Unheld", "JMRI does not drive"),
            (HEAD, "", "JMRI does not drive"),
        ):
            with self.subTest(topic=topic, value=value):
                kept = {t: v for t, v in {**OWNED, topic: value}.items() if v}
                self.refused(FakeBroker(kept), word)

    def test_only_an_lcos_head_and_a_plain_aspect_are_taken(self) -> None:
        for args in (
            ("IH451", "Red"),
            ("IH0432", "Red"),
            ("IH832", "Red"),
            ("432", "Red"),
            ("IH432/x", "Red"),
            ("IH#", "Red"),
            ("IH432", "Unheld"),
            ("IH432", "THROWN"),
            ("IH432", "IH433", "Red"),
            ("IH432", "Red", "--seconds", "61"),
            ("IH432", "Red", "--seconds", "0"),
        ):
            broker = FakeBroker(OWNED)
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.go(broker, *args)
            self.assertEqual(broker.sent, [])

    def test_a_second_head_waits_until_the_first_is_given_back(self) -> None:
        first, second = FakeBroker(OWNED), FakeBroker(OWNED)
        codes: list[int] = []
        self.sleep = lambda s: codes.append(self.go(second, "IH433", "Red"))
        self.assertEqual(self.go(first), 0)
        self.assertEqual((codes, second.sent, len(first.sent)), ([2, 2], [], 3))

    def test_a_stop_signal_still_gives_the_head_back(self) -> None:
        for stop in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(stop=stop):
                broker = FakeBroker(OWNED)
                self.sleep = lambda s, stop=stop: os.kill(os.getpid(), stop)
                before = signal.getsignal(stop)
                self.assertEqual(self.go(broker), 1)
                self.assertEqual(broker.sent[-1], (HEAD, "Flashing Yellow"))
                self.assertEqual(signal.getsignal(stop), before)

    def test_two_stop_signals_at_once_still_give_the_head_back(self) -> None:
        for pair in itertools.permutations(sd.STOPS, 2):
            with self.subTest(pair=pair):
                broker = FakeBroker(OWNED)

                def both(seconds: float, pair: tuple[signal.Signals, ...] = pair) -> None:
                    signal.pthread_sigmask(signal.SIG_BLOCK, pair)
                    for stop in pair:
                        os.kill(os.getpid(), stop)
                    signal.pthread_sigmask(signal.SIG_UNBLOCK, pair)

                self.sleep = both
                self.assertEqual(self.go(broker), 1)
                self.assertEqual(broker.sent, [(HEAD, "Red"), *BACK])
                self.assertIn("was given back", self.out)

    def test_a_stop_signal_during_the_give_back_does_not_end_it(self) -> None:
        for stop in sd.STOPS:
            with self.subTest(stop=stop):
                broker = FakeBroker(OWNED)
                broker.after_send = lambda count, stop=stop: os.kill(os.getpid(), stop) if count == 2 else None
                self.assertEqual(self.go(broker), 0)
                self.assertEqual(broker.sent[-1], (HEAD, "Flashing Yellow"))

    def test_a_stop_before_anything_is_sent_claims_no_give_back(self) -> None:
        broker = FakeBroker(OWNED)
        with unittest.mock.patch.object(sd, "check_ready", lambda head: os.kill(os.getpid(), signal.SIGTERM)):
            self.assertEqual(self.go(broker), 1)
        self.assertEqual(broker.sent, [])
        self.assertNotIn("given back", self.out + self.err)

    def test_the_give_back_waits_while_the_bridge_drops_head_messages(self) -> None:
        for mode in ("query", "disabling", "enabling", "aborted"):
            for after, back, code in (("enabled", "Flashing Yellow", 0), ("disabled", "Unheld", 1)):
                with self.subTest(mode=mode, after=after):
                    broker = FakeBroker(OWNED)
                    steps = iter([mode, mode, after])
                    self.sleep = lambda s, b=broker, st=steps: b.kept.update({MODE: next(st, b.kept[MODE])})
                    self.assertEqual(self.go(broker), code)
                    self.assertEqual(broker.sent, [(HEAD, "Red"), (HEAD, back), (HEAD, back)])
                    self.assertEqual(list(steps), [])

    def test_a_give_back_sent_as_the_mode_changes_is_sent_again(self) -> None:
        broker = FakeBroker(OWNED)
        broker.after_send = lambda count: broker.kept.update({MODE: "query"}) if count == 2 else None
        self.sleep = lambda s: broker.kept.update({MODE: "enabled"})
        self.assertEqual(self.go(broker), 0)
        self.assertEqual([p for _, p in broker.sent], ["Red", *["Flashing Yellow"] * 3])

    def test_a_mode_that_never_settles_is_reported_and_nothing_more_is_sent(self) -> None:
        broker = FakeBroker(OWNED)
        self.sleep = lambda s: broker.kept.update({MODE: "disabling"})
        self.assertEqual(self.go(broker), 1)
        self.assertEqual(broker.sent, [(HEAD, "Red")])
        self.assertIn("may still show the test aspect", self.err)
        self.assertNotIn("given back", self.out)

    def test_a_read_that_timed_out_is_tried_again_and_never_taken_for_unheld(self) -> None:
        for topic in (MODE, HEAD):
            with self.subTest(topic=topic):
                broker = FakeBroker(OWNED)
                self.sleep = lambda s, b=broker, t=topic: b.kept.pop(t, None)
                self.assertEqual(self.go(broker), 1)
                self.assertEqual(broker.sent, [(HEAD, "Red")])
                self.assertIn("trying again (no answer from the broker", self.err)
                broker = FakeBroker(OWNED)
                steps = iter([lambda b=broker, t=topic: b.kept.pop(t), lambda b=broker: b.kept.update(OWNED)])
                self.sleep = lambda s, st=steps: next(st, lambda: None)()
                self.assertEqual(self.go(broker), 0)
                self.assertEqual(broker.sent[-1], (HEAD, "Flashing Yellow"))

    def test_a_bridge_that_goes_offline_during_the_test_is_named_and_the_head_is_not_called_given_back(self) -> None:
        broker = FakeBroker(OWNED)
        self.sleep = lambda s: broker.kept.update({"track/bridge/status": "offline"})
        self.assertEqual(self.go(broker), 1)
        self.assertEqual(len(broker.sent), 1 + sd.TRIES)
        self.assertIn("tell the owner now (the LCOS bridge is offline)", self.err)
        self.assertNotIn("given back", self.out)

    def test_a_bridge_that_comes_back_gets_two_good_sends(self) -> None:
        broker = FakeBroker(OWNED)
        states = iter(["offline", "online"])
        self.sleep = lambda s: broker.kept.update({"track/bridge/status": next(states, "online")})
        self.assertEqual(self.go(broker), 0)
        self.assertEqual(broker.sent, [(HEAD, "Red"), (HEAD, "Flashing Yellow"), *BACK])

    def test_a_dead_terminal_does_not_stop_the_tries(self) -> None:
        broker = FakeBroker(OWNED)
        broker.failures = sd.TRIES - 1
        head = sd.Head("IH432", "sig", "broker.invalid", self.log / "no-such-folder", broker)
        broker.sent.append((HEAD, "Red"))
        dead = unittest.mock.Mock(**{"write.side_effect": OSError(5, "Input/output error")})
        with (
            unittest.mock.patch.object(sd.time, "sleep", self.slept.append),
            contextlib.redirect_stderr(dead),
        ):
            self.assertEqual(sd.give_back(head), "Flashing Yellow")
        self.assertTrue(dead.write.called)
        self.assertEqual(broker.sent, [(HEAD, "Red"), *BACK])

    def test_one_good_send_is_not_enough(self) -> None:
        broker = FakeBroker(OWNED)
        broker.after_send = lambda count: setattr(broker, "failures", 99) if count == 2 else None
        self.assertEqual(self.go(broker), 1)
        self.assertEqual(broker.sent, [(HEAD, "Red"), (HEAD, "Flashing Yellow")])
        self.assertIn("may still show the test aspect", self.err)

    def lose_the_flag(self, how: str) -> None:
        said = {"takeover": "echo 'operating: by=owner since=y layout_off=no reason=ops'", "cleared": "exit 1"}
        if how == "gone":
            self.flag_script.unlink()
            return
        first = "exec sleep 30" if how == "hangs" else f"case $1 in status) {said[how]} ;; esac"
        self.flag_script.write_text(f"#!/bin/sh\n{first}\necho lost >&2\nexit 3\n", encoding="utf-8")

    def test_losing_the_flag_ends_the_test_within_a_second_and_still_gives_the_head_back(self) -> None:
        for how in ("takeover", "cleared", "gone", "hangs"):
            with self.subTest(how=how), unittest.mock.patch.object(sd, "FLAG_TIMEOUT", 1):
                self.grant(sd.GRANT)
                broker, slept = FakeBroker(OWNED), []

                def lose(seconds: float, how: str = how, slept: list[float] = slept) -> None:
                    slept.append(seconds)
                    if len(slept) == 2:
                        self.lose_the_flag(how)

                self.sleep = lose
                self.assertEqual(self.go(broker, "IH432", "Green", "--seconds", "60"), 1)
                self.assertEqual(broker.sent, [(HEAD, "Green"), *BACK])
                self.assertEqual(len(slept), 2 + 1)
                self.assertIn("test ended early", self.err)
                self.assertNotIn("nothing sent", self.err)
                self.assertIn("given back to JMRI", self.out)
                self.assertIn("ended early: ", self.log.read_text(encoding="utf-8"))

    def test_a_flag_lost_just_before_the_first_send_sends_nothing(self) -> None:
        broker = FakeBroker(OWNED)
        with unittest.mock.patch.object(sd, "check_ready", lambda head: self.lose_the_flag("takeover")):
            self.refused(broker, "REFUSED, nothing sent: lost")

    def test_another_tasks_grant_ends_the_test(self) -> None:
        broker = FakeBroker(OWNED)
        other = self.flag_script.read_text(encoding="utf-8").replace("task=sig", "task=other")
        self.sleep = lambda s: self.flag_script.write_text(other, encoding="utf-8") and None
        self.assertEqual(self.go(broker), 1)
        self.assertEqual(broker.sent, [(HEAD, "Red"), *BACK])
        self.assertIn("task other holds the layout now", self.err)

    def test_jmris_newer_aspect_wins_over_the_one_it_had_at_the_start(self) -> None:
        broker = FakeBroker(OWNED)
        self.sleep = lambda s: broker.kept.update({HEAD: "Red"})
        self.assertEqual(self.go(broker, "IH432", "Green"), 0)
        self.assertEqual(broker.sent[-1], (HEAD, "Red"))

        def change_during_the_give_back(count: int) -> None:
            if count == 2:
                broker.kept[HEAD] = "Green"

        broker = FakeBroker(OWNED)
        self.sleep = lambda s: None
        broker.after_send = change_during_the_give_back
        self.assertEqual(self.go(broker), 0)
        self.assertEqual([p for _, p in broker.sent], ["Red", "Flashing Yellow", "Green", "Green"])

    def test_a_head_jmri_let_go_of_goes_to_lcos_and_the_run_says_so(self) -> None:
        broker = FakeBroker(OWNED)
        self.sleep = lambda s: broker.kept.update({"track/bridge/sml_mode": "disabled"})
        self.assertEqual(self.go(broker), 1)
        self.assertEqual(broker.sent[-1], (HEAD, "Unheld"))
        self.assertIn("went to LCOS, not JMRI", self.err)

    def test_a_failed_give_back_is_tried_again_then_reported(self) -> None:
        broker = FakeBroker(OWNED)
        broker.failures = 2
        self.assertEqual(self.go(broker), 0)
        self.assertEqual(broker.sent[-1], (HEAD, "Flashing Yellow"))
        broker = FakeBroker(OWNED)
        broker.failures = 99
        self.assertEqual(self.go(broker), 1)
        self.assertIn("may still show the test aspect", self.err)

    def test_no_test_message_goes_out_when_it_cannot_be_logged(self) -> None:
        broker = FakeBroker(OWNED)
        self.log.mkdir(parents=True)
        self.assertEqual(self.go(broker), 1)
        self.assertEqual(broker.sent, [])


if __name__ == "__main__":
    unittest.main()
