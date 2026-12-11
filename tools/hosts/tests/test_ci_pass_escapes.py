from __future__ import annotations

import re
import unittest

from ci_pass_fixtures import PIN, PLUGIN_LINE, ci_pass, fixture, sharded

ESC = "\x1b"
STAMP = re.compile(r"(?m)^(\d{4}-\d\d-\d\dT[\d:.]+Z )")


def coloured(log: str) -> str:
    """The log as a terminal-fed job prints it: colour codes, cursor and erase codes, a title OSC, a bell and a
    carriage return on each line, one before the timestamp too."""
    return STAMP.sub(lambda m: f"{ESC}[K{ESC}]0;title\x07{m.group(1)}", log).replace(
        "\n", f"{ESC}[0m{ESC}[?25h\x07\r\n"
    )


def check_one(log: str, paint: bool = False) -> None:
    """ci_pass's log checks on `log` as shard 1/3, the only shard, painted with escapes after the shard line is set."""
    log = sharded(log, "1/3")
    ci_pass.check_logs([ci_pass.check_log(coloured(log) if paint else log, "1/3")], PIN)


class EscapesTest(unittest.TestCase):
    def test_a_passing_log_with_escape_sequences_passes(self) -> None:
        check_one(fixture("shard_pass.txt"), paint=True)

    def test_the_plain_log_is_the_log_without_its_escapes(self) -> None:
        log = fixture("shard_pass.txt")
        self.assertEqual(ci_pass.plain_log(log), ci_pass.plain_log(coloured(log)))

    def test_controls_go_and_newline_and_tab_stay(self) -> None:
        self.assertEqual("a\tb\nc", ci_pass.plain_log("a\t\x00b\x08\r\nc\x7f"))
        self.assertEqual("ab", ci_pass.plain_log(f"a{ESC}[1;31m{ESC}[2Kb"))
        self.assertEqual("ab", ci_pass.plain_log(f"a{ESC}]8;;http://x{ESC}\\b"))

    def test_a_failing_log_with_colour_still_fails(self) -> None:
        log = fixture("shard_pass.txt").replace(PLUGIN_LINE, "FAILED tables check: x")
        with self.assertRaisesRegex(ci_pass.NoPass, "skipped or failed"):
            check_one(log, paint=True)

    def test_a_skipped_log_with_colour_still_fails(self) -> None:
        log = fixture("shard_pass.txt").replace(PLUGIN_LINE, f"{ESC}[33mSKIPPED{ESC}[0m tables check: x")
        with self.assertRaisesRegex(ci_pass.NoPass, "skipped or failed"):
            check_one(log)

    def test_an_escape_inside_the_word_does_not_hide_it(self) -> None:
        log = fixture("shard_pass.txt").replace(PLUGIN_LINE, f"SKIP{ESC}[0mPED{ESC}[K tables check: x")
        with self.assertRaisesRegex(ci_pass.NoPass, "skipped or failed"):
            check_one(log)
        log = fixture("shard_pass.txt").replace(PLUGIN_LINE, "FAI\x00LED tables check: x")
        with self.assertRaisesRegex(ci_pass.NoPass, "skipped or failed"):
            check_one(log)

    def test_an_escape_that_carries_the_word_does_not_hide_it(self) -> None:
        for word in ("FAILED", "SKIPPED", "skipped"):
            log = fixture("shard_pass.txt").replace(PLUGIN_LINE, f"{PLUGIN_LINE}{ESC}]0;{word}\x07")
            with self.assertRaisesRegex(ci_pass.NoPass, "hides"):
                check_one(log)

    def test_a_log_that_is_not_a_check_log_is_still_unreadable(self) -> None:
        with self.assertRaises(ci_pass.Unreadable):
            check_one(f"{ESC}[31mnothing here{ESC}[0m\n")


if __name__ == "__main__":
    unittest.main()
