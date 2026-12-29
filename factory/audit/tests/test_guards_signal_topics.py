"""R74's signal-debugging exception in the guards: no raw publish to a signal topic, one script, its holder only."""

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

hartlib.root.use("factory/audit/tests", ".claude/hooks")

import test_guards_yardmaster as yard  # noqa: E402
from guards_case import load  # noqa: E402

PUB = "mosquitto_" + "pub"
RAW = tuple(
    f"{PUB} -h example.invalid -t {topic} -m {word}"
    for topic, word in (
        ("track/signalhead/432", "Red"),
        ("track/signalhead/IH432", "Unheld"),
        ("track/signalmast/432", "Stop"),
        ("track/bridge/sml_mode", "disabling"),
        ("track/bridge/sml_claim", "x"),
    )
)
WRAPPED = (
    f"bash -c '{RAW[0]}'",
    f"T=track/signalhead/432; {PUB} -h example.invalid -t $T -m Red",
    f"ssh fakepi.test {RAW[0]}",
    f"echo track/signalhead/432 | xargs -I X {PUB} -h example.invalid -t X -m Red",
    "hart-python -c \"import paho.mqtt.publish as p; p.single('track/signalhead/432', 'Red')\"",
    "hart-python - <<'X'\nimport mosquitto_cli as m\nm.set_retained('h', 'track/signalhead/432', 'Red')\nX",
)
READS = (
    "mosquitto_sub -h example.invalid -t track/signalhead/# -v",
    "git grep -n track/signalhead",
    "hart-python -c \"print('track/signalhead/432')\"",
    f"cat > n.md <<'EOF'\n{RAW[0]}\nEOF",
    "cat tools/mqtt/signal_debug.py",
    "git log --oneline tools/mqtt/signal_debug.py",
)
STARTS = (
    "tools/mqtt/signal_debug.py IH432 Red",
    "hart-python tools/mqtt/signal_debug.py IH432 Red --seconds 5",
    "cd tools/mqtt && python3 -m signal_debug IH432 Red",
    "bash -c 'tools/mqtt/signal_debug.py IH432 Red'",
    "cd tools/mqtt && python3 -c \"import signal_debug; signal_debug.main(['IH432', 'Red'])\"",
)


class MainSession(unittest.TestCase):
    setUp = yard.MainGuard.setUp
    code = yard.MainGuard.code

    def test_a_raw_publish_to_a_signal_topic_is_blocked_whoever_holds_the_flag(self) -> None:
        for cmd in (*RAW, *WRAPPED):
            for name, flag in {"idle": None, **yard.HOLDERS}.items():
                with self.subTest(cmd=cmd, holder=name):
                    self.assertEqual(self.code(cmd, flag, self.own), 2)
                    self.assertIn("[field-command]", self.out)

    def test_reads_and_text_that_name_a_signal_topic_or_the_script_pass(self) -> None:
        for cmd in READS:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, None, self.other), 0, self.out)

    def test_only_the_holder_session_in_its_worktree_runs_the_signal_test(self) -> None:
        for cmd in STARTS:
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd, yard.HOLDERS["agent"], self.own, session="s1"), 0, self.out)
                self.assertEqual(self.code(cmd, yard.HOLDERS["agent"], self.own, session="s2"), 2)
                self.assertEqual(self.code(cmd, yard.HOLDERS["agent"], self.other, session="s1"), 2)
                for flag in (None, yard.HOLDERS["owner"], yard.HOLDERS["speedmatch"]):
                    self.assertEqual(self.code(cmd, flag, self.own), 2)
                self.assertIn("[layout-command]", self.out)


class Subagent(unittest.TestCase):
    setUpClass = classmethod(yard.SubagentGuard.setUpClass.__func__)  # type: ignore[attr-defined]
    exit_code = yard.SubagentGuard.exit_code

    def test_a_subagent_never_publishes_or_runs_the_signal_test_even_in_the_holders_worktree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            own = Path(os.path.realpath(tmp)) / ".claude/worktrees/fix-l5"
            own.mkdir(parents=True)
            flag = Path(tmp) / "operating"
            flag.write_text(yard.HOLDERS["agent"], encoding="utf-8")
            for cmd in (*RAW, *WRAPPED, *STARTS):
                with self.subTest(cmd=cmd):
                    self.assertEqual(self.exit_code(cmd, own, flag), 2)


class Unreadable(unittest.TestCase):
    def test_a_line_that_cannot_be_split_and_names_the_script_or_a_publish_counts_as_the_act(self) -> None:
        ym = load(yard.MAIN_GUARD, "hart_main_guard_signal_test").yardmaster
        self.assertTrue(ym.signal_test("tools/mqtt/signal_debug.py IH432 'Red"))
        self.assertTrue(ym.signal_publish(f"{RAW[0]} 'x"))


if __name__ == "__main__":
    unittest.main()
