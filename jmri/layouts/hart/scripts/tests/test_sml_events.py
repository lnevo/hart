from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/layouts/hart/scripts/tests")
import test_signal_coordinator_behaviour as base  # noqa: E402


class SmlEvents(unittest.TestCase):
    c: Any
    setUp = base.Coordinator.setUp

    def events(self) -> Any:
        import sml_events

        return sml_events

    def test_dest_changes_lists_off_and_on_and_skips_a_dest_on_one_side_only(self) -> None:
        was = {"A": True, "B": False, "C": True, "D": True}
        now = {"A": False, "B": True, "C": True, "E": False}
        self.assertEqual(self.events()._dest_changes(was, now), (["A"], ["B"]))
        self.assertEqual(self.events()._dest_changes({}, now), ([], []))

    def test_a_failed_call_prints_its_message_once_and_returns_false(self) -> None:
        def boom() -> None:
            raise RuntimeError("bean gone")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            got = [self.events()._try_or_log_once(lambda e: "events-test: %s" % e, boom) for _ in range(2)]
        self.assertEqual(got, [(False, None), (False, None)])
        self.assertEqual(out.getvalue().count("events-test: bean gone"), 1)
        self.assertEqual(self.events()._try_or_log_once(str, lambda: 7), (True, 7))

    def test_disabling_then_disabled_is_a_bridge_release(self) -> None:
        self.c._bridge_release_pending = False
        self.assertFalse(self.c._note_sml_mode("disabling"))
        self.assertTrue(self.c._bridge_release_pending)
        self.assertTrue(self.c._note_sml_mode("disabled"))
        self.assertFalse(self.c._bridge_release_pending)
        self.assertEqual(self.c._retained_mode, "disabled")

    def test_the_probe_query_keeps_the_retained_mode(self) -> None:
        self.c._probe_active = True
        self.c._probe_saw_enabled = False
        self.c._note_sml_mode("enabled")
        self.assertTrue(self.c._probe_saw_enabled)
        self.c._note_sml_mode("query")
        self.assertEqual(self.c._retained_mode, "enabled")
        self.c._note_sml_mode("bogus")
        self.assertEqual(self.c._retained_mode, "enabled")


if __name__ == "__main__":
    unittest.main()
