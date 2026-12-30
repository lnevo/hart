"""Lead liveness by session id or name, and the session registry reads: archive/history/wiki/projects/multi-lead.md, its retro."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/repo")
import lanes  # noqa: E402
from job_record import Lead  # noqa: E402
import session_registry  # noqa: E402

NOW = datetime(2026, 12, 5, 20, 0).astimezone()


class SessionIds(unittest.TestCase):
    def registry(self, tmp: str) -> Path:
        folder = Path(tmp)
        me = {"pid": os.getpid(), "name": "passkey lead", "sessionId": "sid-live"}
        (folder / f"{os.getpid()}.json").write_text(json.dumps(me))
        (folder / "999999.json").write_text(json.dumps({"pid": 999999, "name": "hart-gone", "sessionId": "sid-dead"}))
        (folder / "list.json").write_text("[1]")
        return folder

    def test_a_live_session_is_keyed_by_name_and_id_and_a_dead_one_by_neither(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            running = lanes.running_sessions(self.registry(tmp))
        self.assertEqual(running, {"passkey lead": os.getpid(), "sid-live": os.getpid()})

    def test_a_renamed_lead_is_running_and_a_dead_pid_with_its_id_is_not(self) -> None:
        when = NOW.isoformat()
        with tempfile.TemporaryDirectory() as tmp:
            running = lanes.running_sessions(self.registry(tmp))
        assert running is not None
        renamed = Lead("p", "Telling the dispatcher", when, "sid-live")
        dead = Lead("p", "Telling the dispatcher", when, "sid-dead")
        by_name = Lead("p", "passkey lead", when)
        self.assertTrue(renamed.of(running, running))
        self.assertFalse(dead.of(running, running))
        self.assertTrue(by_name.of(running, running))
        self.assertFalse(Lead("p", "hart-gone", when).of(running, running))
        reused = Lead("p", "passkey lead", when, "sid-dead")
        self.assertFalse(reused.of(running, running), "a later session took the dead lead's name")

    def test_the_session_id_is_this_sessions_and_only_for_its_own_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.registry(tmp)
            with mock.patch.dict(os.environ, {"CLAUDE_PID": str(os.getpid())}):
                self.assertEqual(lanes.session_of("passkey lead", folder), "sid-live")
                self.assertEqual(lanes.session_of("hart-other", folder), "")

    def test_make_takeover_records_this_sessions_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lanes, "takeover", return_value=[]) as took:
            folder = self.registry(tmp)
            env = {"CLAUDE_PID": str(os.getpid()), "HART_SESSIONS_DIR": str(folder), "HART_TITLES_DIR": f"{tmp}/titles"}
            with (
                mock.patch.dict(os.environ, env),
                mock.patch.object(lanes, "require_project", side_effect=str),
                mock.patch.object(lanes.tab_title, "set_title") as titled,
            ):  # why: never retitle the tty running the tests
                self.assertEqual(lanes.main(["takeover", "process-reset"]), 0)
                self.assertEqual(lanes.main(["takeover", "process-reset", "--name", "passkey lead"]), 0)
        self.assertEqual([c.args[0].session for c in took.call_args_list], ["sid-live", "sid-live"])
        self.assertEqual([c.args for c in titled.call_args_list], [("passkey lead",)] * 2)
        self.assertEqual(took.call_args_list[0].args[0].name, "passkey lead")

    def test_make_takeover_with_another_sessions_name_stops_and_names_both(self) -> None:
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lanes, "takeover", return_value=[]) as took:
            env = {
                "CLAUDE_PID": str(os.getpid()),
                "HART_SESSIONS_DIR": str(self.registry(tmp)),
                "HART_TITLES_DIR": f"{tmp}/titles",
            }
            with (
                mock.patch.dict(os.environ, env),
                mock.patch.object(lanes, "require_project", side_effect=str),
                mock.patch.object(lanes.tab_title, "set_title") as titled,
                mock.patch.object(sys, "stderr", err),
            ):
                self.assertEqual(lanes.main(["takeover", "process-reset", "--name", "fresh"]), 2)
        took.assert_not_called()
        titled.assert_not_called()
        self.assertIn("NAME=fresh is not this session's name, passkey lead", err.getvalue())

    def test_a_name_the_registry_does_not_know_is_taken_as_given(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CLAUDE_PID": ""}):
            self.assertEqual(lanes.lead_name(" hart-9 ", "p", Path(tmp)), "hart-9")
            with self.assertRaises(lanes.LaneError):
                lanes.lead_name("", "p", Path(tmp))


class Registry(unittest.TestCase):
    def test_an_entry_that_is_not_an_object_or_has_no_name_is_a_registry_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            with mock.patch.dict(os.environ, {"CLAUDE_PID": "4242"}):
                (folder / "4242.json").write_text("[1]")
                with self.assertRaisesRegex(session_registry.RegistryError, "not a JSON object"):
                    session_registry.own_entry(folder)
                (folder / "4242.json").write_text(json.dumps({"pid": 4242, "sessionId": "sid-x"}))
                with self.assertRaisesRegex(session_registry.RegistryError, "has no name"):
                    session_registry.own_name(folder)
                self.assertEqual(session_registry.session_of("", folder), "")

    def test_no_registry_folder_is_none_not_an_empty_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(session_registry.running_sessions(Path(tmp) / "missing"))
            self.assertEqual(session_registry.running_sessions(Path(tmp)), {})

    def test_a_folder_that_cannot_be_listed_is_none_when_strict_and_empty_otherwise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(Path, "iterdir", side_effect=PermissionError):
            self.assertIsNone(session_registry.running_sessions(Path(tmp), strict=True))
            self.assertEqual(session_registry.running_sessions(Path(tmp)), {})


if __name__ == "__main__":
    unittest.main()
