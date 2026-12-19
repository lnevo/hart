from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import plan_usage  # noqa: E402
import statusline_context as sl  # noqa: E402

TZ = timezone(timedelta(hours=-5))
NOW = datetime(2026, 12, 19, 10, 29, tzinfo=TZ)
WEEK_RESET = int(datetime(2026, 12, 24, 19, 0, tzinfo=TZ).timestamp())
FIVE_RESET = int(datetime(2026, 12, 19, 12, 40, tzinfo=TZ).timestamp())
SESSION = "11111111-aaaa-4bbb-8ccc-222222222222"


def payload(five: object = 23, week: object = 16) -> dict[str, object]:
    return {
        "session_id": SESSION,
        "rate_limits": {
            "five_hour": {"used_percentage": five, "resets_at": FIVE_RESET},
            "seven_day": {"used_percentage": week, "resets_at": WEEK_RESET},
        },
    }


class PlanUsageTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "plan-usage.json"

    def test_save_keeps_both_windows_and_the_session(self) -> None:
        plan_usage.save(self.path, payload(), SESSION, NOW)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(
            saved["five_hour"], {"percent": 23, "resets_at": FIVE_RESET, "observed_at": int(NOW.timestamp())}
        )
        self.assertEqual(saved["seven_day"]["percent"], 16)
        self.assertEqual(saved["session"], SESSION)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_a_missing_window_keeps_its_old_reading(self) -> None:
        plan_usage.save(self.path, payload(), SESSION, NOW)
        later = NOW + timedelta(minutes=5)
        five = {"used_percentage": 30, "resets_at": FIVE_RESET}
        plan_usage.save(self.path, {"rate_limits": {"five_hour": five}}, None, later)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved["five_hour"]["percent"], 30)
        self.assertEqual(saved["seven_day"]["observed_at"], int(NOW.timestamp()))
        self.assertEqual(saved["session"], "-")

    def test_odd_input_writes_nothing(self) -> None:
        odd: list[Any] = [None, {}, {"rate_limits": []}, payload(True, "x"), payload(101, -1), payload(float("nan"), 5)]
        for bad in odd:
            if isinstance(bad, dict) and bad.get("rate_limits"):
                bad["rate_limits"]["five_hour"]["resets_at"] = 0
                bad["rate_limits"]["seven_day"]["resets_at"] = "soon"
            plan_usage.save(self.path, bad, SESSION, NOW)
        self.assertFalse(self.path.exists())

    def test_the_line_under_the_pace(self) -> None:
        plan_usage.save(self.path, payload(), SESSION, NOW)
        text = plan_usage.usage_line(plan_usage.load(self.path), NOW + timedelta(minutes=2))
        self.assertEqual(
            text,
            "plan: 5h 23% (resets 12:40) · week 16% (resets Thu 19:00) · seen 2 min ago"
            " · pace: 12%/day line = 19.8% by now, week under by 3.8 points",
        )

    def test_the_line_over_the_pace(self) -> None:
        plan_usage.save(self.path, payload(5, 40), SESSION, NOW)
        self.assertIn("OVER the line by 20.3 points", plan_usage.usage_line(plan_usage.load(self.path), NOW))

    def test_the_line_stops_at_80(self) -> None:
        plan_usage.save(self.path, payload(), SESSION, NOW)
        text = plan_usage.usage_line(plan_usage.load(self.path), datetime.fromtimestamp(WEEK_RESET - 60, TZ))
        self.assertIn("line = 80.0% by now", text)

    def test_stale_after_30_minutes(self) -> None:
        plan_usage.save(self.path, payload(), SESSION, NOW)
        saved = plan_usage.load(self.path)
        self.assertNotIn("STALE", plan_usage.usage_line(saved, NOW + timedelta(minutes=30)))
        self.assertIn("STALE", plan_usage.usage_line(saved, NOW + timedelta(minutes=31)))
        self.assertIn("seen 3 h ago", plan_usage.usage_line(saved, NOW + timedelta(hours=3)))

    def test_a_kept_window_is_stale_on_its_own(self) -> None:
        plan_usage.save(self.path, payload(), SESSION, NOW)
        later = NOW + timedelta(days=1)
        week = {"used_percentage": 20, "resets_at": WEEK_RESET}
        plan_usage.save(self.path, {"rate_limits": {"seven_day": week}}, None, later)
        line = plan_usage.usage_line(plan_usage.load(self.path), later + timedelta(minutes=1))
        self.assertIn("5h 23% (resets 12:40) STALE", line)
        self.assertNotIn("week 20% (resets Thu 19:00) STALE", line)
        self.assertIn("seen 24 h ago", line)
        self.assertIn("STALE (a window older", line)

    def test_no_file_or_unreadable_file_says_stale(self) -> None:
        with mock.patch.object(plan_usage, "usage_path", return_value=self.path), mock.patch("builtins.print") as out:
            self.assertEqual(plan_usage.main(), 0)
            self.path.write_text('{"five_hour": {"percent": "x"}}', encoding="utf-8")
            self.assertEqual(plan_usage.main(), 0)
            self.path.write_text("not json", encoding="utf-8")
            self.assertEqual(plan_usage.main(), 0)
        for call in out.call_args_list:
            self.assertIn("stale", call.args[0])

    def test_the_statusline_writes_it_and_survives_a_failed_write(self) -> None:
        raw = json.dumps(payload() | {"context_window": {"used_percentage": 5}})
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"HART_STATUSLINE_DIR": d}, clear=False):
            os.environ.pop("HART_EVENTS_DIR", None)
            with mock.patch.object(sl, "record", return_value=[]):
                self.assertEqual(sl.main(io.StringIO(raw), io.StringIO()), 0)
                self.assertEqual(
                    json.loads((Path(d) / "plan-usage.json").read_text(encoding="utf-8"))["session"], SESSION
                )
                out = io.StringIO()
                with mock.patch.object(plan_usage, "save", side_effect=RuntimeError("disk")):
                    self.assertEqual(sl.main(io.StringIO(raw), out), 0)
                self.assertIn("5h 23%", out.getvalue())

    def test_events_off_writes_nothing(self) -> None:
        with (
            tempfile.TemporaryDirectory() as d,
            mock.patch.dict(os.environ, {"HART_STATUSLINE_DIR": d, "HART_EVENTS_DIR": "off"}),
        ):
            sl.main(io.StringIO(json.dumps(payload())), io.StringIO())
            self.assertFalse((Path(d) / "plan-usage.json").exists())


if __name__ == "__main__":
    unittest.main()
