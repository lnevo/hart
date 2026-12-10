"""check_agent_docs.py's root AGENTS.md word ratchet, the ax card's root_agents_words (wiki/report-cards.md)."""

from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import check_agent_docs as C  # noqa: E402

BASE = "one two three\n"


class GrownTests(unittest.TestCase):
    def test_worse_fails_naming_the_file_both_counts_and_the_way_out(self) -> None:
        got = C.agents_grown(BASE, BASE + "four\n", "")
        self.assertEqual(len(got), 1)
        self.assertIn("AGENTS.md: 3 words at the base, 4 now", got[0])
        self.assertIn("`AGENTS.md grows:`", got[0])

    def test_same_and_better_pass(self) -> None:
        self.assertEqual(C.agents_grown(BASE, BASE, ""), [])
        self.assertEqual(C.agents_grown(BASE, "one\n", ""), [])

    def test_a_new_file_starts_at_zero(self) -> None:
        self.assertEqual(len(C.agents_grown(None, BASE, "")), 1)

    def test_a_reason_line_lets_it_grow_and_an_empty_or_inline_one_does_not(self) -> None:
        self.assertEqual(C.agents_grown(BASE, BASE + "four\n", "Intro.\nAGENTS.md grows: a new safety ruling\n"), [])
        self.assertEqual(len(C.agents_grown(BASE, BASE + "four\n", "AGENTS.md grows:   \n")), 1)
        self.assertEqual(len(C.agents_grown(BASE, BASE + "four\n", "so AGENTS.md grows: x\n")), 1)


class GrowthTests(unittest.TestCase):
    def run_growth(
        self, before: str, body: str, event: str = "pull_request", log: list[str] | None = None
    ) -> list[str]:
        env = {C.BODY_ENV: body, "GITHUB_EVENT_NAME": event}
        with (
            mock.patch.dict(os.environ, env),
            mock.patch.object(C.ratchet_base, "resolve", return_value="b" * 40),
            mock.patch.object(C.ratchet_base, "texts", return_value={"AGENTS.md": before}),
            mock.patch.object(C, "_git", return_value=log or []),
        ):
            return C.agents_growth()

    def test_the_pr_body_gives_the_reason(self) -> None:
        self.assertEqual(len(self.run_growth("x", "")), 1)
        self.assertEqual(self.run_growth("x", "AGENTS.md grows: R43 is a new safety ruling"), [])

    def test_a_commit_message_does_not_since_cis_shallow_checkout_holds_only_the_pr_tip(self) -> None:
        got = self.run_growth("x", "", log=["fix\n\nAGENTS.md grows: R43\n"])
        self.assertEqual(len(got), 1)
        self.assertNotIn("commit message", got[0])

    def test_a_push_run_on_main_is_not_held_since_its_pr_was(self) -> None:
        self.assertEqual(self.run_growth("x", "", event="push"), [])

    def test_with_no_pr_body_known_off_ci_it_says_so_and_passes(self) -> None:
        env = {k: v for k, v in os.environ.items() if k not in (C.BODY_ENV, "GITHUB_ACTIONS", "GITHUB_EVENT_NAME")}
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, env, clear=True),
            mock.patch.object(C.ratchet_base, "resolve", return_value="b" * 40),
            mock.patch.object(C.ratchet_base, "texts", return_value={"AGENTS.md": "x"}),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(C.agents_growth(), [])
            self.assertIn("growth not checked here", out.getvalue())
            os.environ["GITHUB_ACTIONS"] = "true"
            self.assertEqual(len(C.agents_growth()), 1)

    def test_no_base_cannot_pass(self) -> None:
        # why: on main's push run GITHUB_EVENT_NAME is "push" and agents_growth returns before resolve()
        with (
            mock.patch.dict(os.environ, {"GITHUB_EVENT_NAME": "pull_request"}),
            mock.patch.object(C.ratchet_base, "resolve", side_effect=C.ratchet_base.BaseError("no base")),
        ):
            with self.assertRaises(C.AgentDocsError):
                C.agents_growth()


if __name__ == "__main__":
    unittest.main()
