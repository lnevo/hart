from __future__ import annotations

import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from typing import Any
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import context_monitor as cm  # noqa: E402

HOOK = hartlib.root.REPO_ROOT / ".claude/hooks/context_gauge.py"
NOW = datetime.fromisoformat("2026-12-19T10:00:00-05:00")
SID = "aaaa1111-bbbb-2222-cccc-333333333333"


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def statusline(self, pct: int, at: datetime = NOW, session: str = SID) -> None:
        path = self.base / "statusline" / f"{session}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"*": {"pct": pct, "at": at.isoformat()}}), encoding="utf-8")


class Files(Fixture):
    def test_read_dict_is_empty_for_anything_but_an_object(self) -> None:
        path = self.base / "x.json"
        self.assertEqual(cm.read_dict(path), {})
        for text, want in (("{x", {}), ("[1]", {}), ('{"a": 1}', {"a": 1})):
            path.write_text(text, encoding="utf-8")
            self.assertEqual(cm.read_dict(path), want, text)

    def test_write_text_atomic_replaces_a_link_and_leaves_no_temp_file(self) -> None:
        other, path = self.base / "other", self.base / "new" / "x.json"
        other.write_text("other", encoding="utf-8")
        cm.write_text_atomic(path, "first")
        path.unlink()
        path.symlink_to(other)
        cm.write_text_atomic(path, "second")
        self.assertEqual((path.is_symlink(), path.read_text(), other.read_text()), (False, "second", "other"))
        with mock.patch.object(cm.os, "replace", side_effect=OSError), self.assertRaises(OSError):
            cm.write_text_atomic(path, "third")
        self.assertEqual([p.name for p in path.parent.iterdir()], ["x.json"])


class Gauge(Fixture):
    def test_reading_fresh_stale_and_bad(self) -> None:
        self.statusline(42)
        self.assertEqual(cm.reading(SID, NOW, self.base), 42)
        self.assertIsNone(cm.reading(SID, NOW + timedelta(minutes=31), self.base))
        self.assertIsNone(cm.reading("../x", NOW, self.base))
        self.assertIsNone(cm.reading("missing", NOW, self.base))

    def test_steps_follow_the_ladder(self) -> None:
        self.assertEqual((cm.MILESTONE, cm.NAME_HANDOFF, cm.HANDOFF), (30, 50, 70))
        self.assertIn("clear at the next milestone", cm.gauge_line(30))
        self.assertIn("name the hand-off point", cm.gauge_line(55))
        self.assertIn("hand off now", cm.gauge_line(70))
        self.assertTrue(all("make clear-self" in cm.gauge_line(p) for p in (30, 55, 70)))
        self.assertIn("no reading", cm.gauge_line(None))


class Forecast(Fixture):
    def climb(self, start: int, end: int, minutes: int) -> str:
        self.statusline(start, NOW - timedelta(minutes=minutes))
        cm.check_forecast(SID, NOW - timedelta(minutes=minutes), self.base)
        self.statusline(end)
        return cm.check_forecast(SID, NOW, self.base)

    def test_fast_climb_pushes_once(self) -> None:
        text = self.climb(30, 45, 15)
        self.assertIn("for the /clear recap", text)
        self.assertNotIn("PushNotification", text)
        self.assertIn("forecast to reach 75%", text)
        self.assertEqual(cm.check_forecast(SID, NOW, self.base), "")

    def test_slow_climb_is_quiet(self) -> None:
        self.assertEqual(self.climb(30, 33, 30), "")

    def test_already_past_sixty_pushes(self) -> None:
        self.statusline(62)
        self.assertIn("62%", cm.check_forecast(SID, NOW, self.base))

    def test_a_clear_arms_the_push_again(self) -> None:
        self.statusline(62)
        cm.check_forecast(SID, NOW, self.base)
        self.statusline(5, NOW + timedelta(minutes=5))
        self.assertEqual(cm.check_forecast(SID, NOW + timedelta(minutes=5), self.base), "")
        self.statusline(63, NOW + timedelta(minutes=20))
        self.assertTrue(cm.check_forecast(SID, NOW + timedelta(minutes=20), self.base))

    def test_no_reading_no_text_and_no_file(self) -> None:
        self.assertEqual(cm.check_forecast(SID, NOW, self.base), "")
        self.assertFalse((self.base / "context-monitor").exists())

    def test_forecast_needs_a_span(self) -> None:
        self.assertIsNone(cm.forecast([(NOW, 40), (NOW + timedelta(minutes=2), 50)], NOW + timedelta(minutes=2)))


class ClearOrder(Fixture):
    def at(self, pct: int, minutes: int) -> str:
        when = NOW + timedelta(minutes=minutes)
        self.statusline(pct, when)
        return cm.check_forecast(SID, when, self.base)

    def test_fifty_orders_a_clear_at_the_next_milestone_once(self) -> None:
        self.assertEqual(self.at(45, 0), "")
        text = self.at(50, 60)
        self.assertIn("clear this session at the next milestone", text)
        self.assertIn("make clear-self", text)
        self.assertNotIn("clear this session now", text)
        self.assertNotIn("at the next milestone", self.at(55, 120))

    def test_seventy_orders_a_clear_now_once(self) -> None:
        self.at(52, 0)
        text = self.at(70, 60)
        self.assertIn("clear this session now", text)
        self.assertIn("make clear-self", text)
        self.assertNotIn("clear this session", self.at(75, 120))

    def test_a_jump_past_seventy_gives_only_the_clear_now_order(self) -> None:
        text = self.at(72, 0)
        self.assertIn("clear this session now", text)
        self.assertNotIn("at the next milestone", text)
        self.assertNotIn("clear this session", self.at(73, 60))

    def test_the_order_is_kept_per_session(self) -> None:
        other = "bbbb1111-bbbb-2222-cccc-333333333333"
        self.at(51, 0)
        self.statusline(51, NOW, other)
        self.assertIn("at the next milestone", cm.check_forecast(other, NOW, self.base))

    def test_a_clear_arms_the_orders_again(self) -> None:
        self.at(55, 0)
        self.at(10, 5)
        self.assertIn("at the next milestone", self.at(50, 120))

    def test_a_small_compaction_arms_the_steps_above_the_reading_again(self) -> None:
        self.at(65, 0)
        self.at(38, 5)  # why: a drop of 27, under the MILESTONE reset of the whole trend
        self.assertIn("at the next milestone", self.at(50, 60))
        self.assertIn("clear this session now", self.at(70, 120))

    def test_a_wobble_under_a_step_does_not_repeat_it(self) -> None:
        self.at(50, 0)
        self.at(49, 5)
        self.assertNotIn("at the next milestone", self.at(51, 10))

    def test_a_trend_file_from_before_the_orders_still_gets_them(self) -> None:
        path = cm.trend_path(SID, self.base)
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"points": [[NOW.isoformat(), 59]], "notified": True}), encoding="utf-8")
        self.assertIn("at the next milestone", self.at(59, 1))


class Hook(Fixture):
    def run_hook(self, payload: dict[str, object], env: dict[str, str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env={"PATH": "/usr/bin:/bin", "HART_CACHE": str(self.base), **env},
            check=False,
        )

    def load(self) -> Any:
        spec = importlib.util.spec_from_file_location("hook_under_test", HOOK)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        return module

    def test_session_start_shows_the_gauge(self) -> None:
        hook = self.load()
        self.statusline(55, datetime.now().astimezone())
        with mock.patch.dict("os.environ", {"HART_CACHE": str(self.base)}):
            out = hook.respond({"hook_event_name": "SessionStart", "session_id": SID}, datetime.now().astimezone(), cm)
        self.assertIn("Context gauge: 55%", out["hookSpecificOutput"]["additionalContext"])

    def test_the_events_an_older_session_still_sends_do_nothing(self) -> None:
        self.statusline(75, datetime.now().astimezone())
        for event in ("Stop", "PreCompact"):
            with self.subTest(event):
                done = self.run_hook({"hook_event_name": event, "session_id": SID}, {})
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertEqual([p.name for p in self.base.iterdir()], ["statusline"])

    def test_post_tool_use_without_reading_prints_nothing(self) -> None:
        done = self.run_hook({"hook_event_name": "PostToolUse", "session_id": SID}, {})
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_a_subagent_gets_no_forecast_or_clear_order_and_leaves_them_for_the_main_session(self) -> None:
        self.statusline(75, datetime.now().astimezone())
        payload: dict[str, object] = {"hook_event_name": "PostToolUse", "session_id": SID}
        done = self.run_hook({**payload, "agent_id": "a1"}, {})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertIn("clear this session now", self.run_hook(payload, {}).stdout)
        hook, now = self.load(), datetime.now().astimezone()
        call: dict[str, object] = {"hook_event_name": "PreToolUse", "session_id": SID, "tool_name": "Bash"}
        with mock.patch.object(hook, "spend_ready", return_value={"spent": True}) as spend:
            self.assertIsNone(hook.respond({**call, "agent_id": "a1"}, now, cm))
            spend.assert_not_called()
            self.assertEqual(hook.respond(call, now, cm), {"spent": True})

    def test_unreadable_payload_lets_the_call_through_and_says_why(self) -> None:
        done = subprocess.run([sys.executable, str(HOOK)], input="{", capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0)
        self.assertIn("context_monitor: skipped", done.stderr)

    def test_main_prints_json(self) -> None:
        hook = self.load()
        self.statusline(62, datetime.now().astimezone())
        buf = io.StringIO()
        with (
            mock.patch.dict("os.environ", {"HART_CACHE": str(self.base)}),
            mock.patch.object(
                sys, "stdin", io.StringIO(json.dumps({"hook_event_name": "PostToolUse", "session_id": SID}))
            ),
            redirect_stdout(buf),
        ):
            self.assertEqual(hook.main(), 0)
        context = json.loads(buf.getvalue())["hookSpecificOutput"]["additionalContext"]
        self.assertIn("forecast to reach", context)
        self.assertNotIn("PushNotification", context)
        self.assertIn("clear this session at the next milestone", context)


if __name__ == "__main__":
    unittest.main()
