"""tools/ci/nightly_due.py: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402


hartlib.root.use("tools/ci")
import nightly_due  # noqa: E402

NOW = datetime(2026, 12, 7, 18, 0, tzinfo=UTC)
SELF = 900


def run(run_id: int, at: str, status: str = "completed", conclusion: str = "success") -> dict:
    return {"databaseId": run_id, "createdAt": at, "status": status, "conclusion": conclusion}


class Decide(unittest.TestCase):
    def test_first_run_is_due(self) -> None:
        self.assertTrue(
            nightly_due.decide([run(SELF, "2026-12-07T17:59:00Z", "in_progress", "")], SELF, "schedule", NOW).due
        )

    def test_a_run_of_today_holds_off_the_slot(self) -> None:
        runs = [run(SELF, "2026-12-07T17:59:00Z", "in_progress", ""), run(800, "2026-12-07T03:00:00Z")]
        verdict = nightly_due.decide(runs, SELF, "schedule", NOW)
        self.assertFalse(verdict.due)
        self.assertIn("800", verdict.reason)

    def test_a_failed_run_counts(self) -> None:
        self.assertFalse(
            nightly_due.decide([run(800, "2026-12-07T03:00:00Z", conclusion="failure")], SELF, "schedule", NOW).due
        )

    def test_a_run_still_going_counts(self) -> None:
        self.assertFalse(
            nightly_due.decide([run(800, "2026-12-07T17:00:00Z", "in_progress", "")], SELF, "schedule", NOW).due
        )

    def test_cancelled_and_skipped_runs_do_not_count(self) -> None:
        runs = [
            run(801, "2026-12-07T15:00:00Z", conclusion="cancelled"),
            run(802, "2026-12-07T12:00:00Z", conclusion="skipped"),
        ]
        self.assertTrue(nightly_due.decide(runs, SELF, "schedule", NOW).due)

    def test_yesterdays_run_leaves_today_due(self) -> None:
        self.assertTrue(nightly_due.decide([run(700, "2026-12-06T21:59:00Z")], SELF, "schedule", NOW).due)

    def test_a_run_by_hand_is_always_due(self) -> None:
        self.assertTrue(nightly_due.decide([run(800, "2026-12-07T17:00:00Z")], SELF, "workflow_dispatch", NOW).due)


class Main(unittest.TestCase):
    def call(self, stdin: str, event: str = "schedule") -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(stdin)), redirect_stdout(out), redirect_stderr(err):
            code = nightly_due.main(["--run-id", str(SELF), "--event", event])
        return code, out.getvalue(), err.getvalue()

    def test_prints_the_output_line(self) -> None:
        code, out, err = self.call(json.dumps([run(800, datetime.now(UTC).isoformat())]))
        self.assertEqual((code, out), (0, "due=false\n"))
        self.assertIn("not due", err)

    def test_empty_list_is_due(self) -> None:
        self.assertEqual(self.call("[]")[:2], (0, "due=true\n"))

    def test_unreadable_input_fails(self) -> None:
        for bad in (
            "not json",
            '{"runs": []}',
            '[{"databaseId": 1}]',
            '[{"databaseId": 1, "createdAt": "2026-12-07T01:00:00"}]',
        ):
            with self.subTest(bad=bad):
                code, out, _ = self.call(bad)
                self.assertEqual((code, out), (2, ""))


if __name__ == "__main__":
    unittest.main()
