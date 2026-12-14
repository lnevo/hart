"""factory/agent/ready.py: wiki/projects/clear-session.md, the Process events graph."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import R, ReadyCase  # noqa: E402


class ReadyRunEvent(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        here = Path.cwd()
        os.chdir(self.wt)
        self.addCleanup(os.chdir, here)
        self.said: list[str] = []
        self.tee = SimpleNamespace(say=self.said.append, detail=self.said.append, write=self.said.append, path=None)
        probes = mock.patch.object(R, "check_probes", lambda repo: ())
        probes.start()
        self.addCleanup(probes.stop)

    def ship(self, ready: Any, *argv: str) -> int:
        with mock.patch.object(R, "ready", ready), redirect_stderr(io.StringIO()):
            return R.ship(R.build_parser().parse_args(["--msg", "m", *argv]), self.tee)

    def logged(self) -> list[dict[str, Any]]:
        folder = Path(os.environ["HART_EVENTS_DIR"])
        return [json.loads(line) for f in sorted(folder.glob("*.jsonl")) for line in f.read_text().splitlines()]

    def test_a_passed_run_logs_exit_0_and_its_branch(self) -> None:
        shipped = R.Shipped(7, "https://example.invalid/pull/7", "a" * 40, None, "draft")
        self.assertEqual(self.ship(lambda repo, req, tools: shipped), 0)
        (ev,) = self.logged()
        self.assertEqual((ev["kind"], ev["exit"], ev["branch"]), ("ready", 0, "agent/claude/topic"))
        self.assertNotIn("step", ev)

    def test_a_failed_check_logs_the_step_and_the_check(self) -> None:
        def fails(repo: Path, req: Any, tools: Any) -> None:
            tools.progress("checks")
            raise R.ReadyError("ruff failed (1):\nE501 line too long")

        self.assertEqual(self.ship(fails), 1)
        (ev,) = self.logged()
        self.assertEqual((ev["exit"], ev["step"], ev["check"]), (1, "checks", "ruff"))
        self.assertEqual(ev["text"], "make ready failed at checks: ruff")

    def test_a_refusal_before_any_step_logs_the_start_step(self) -> None:
        self.assertEqual(self.ship(None, "--msg-file", "m.md"), 1)
        (ev,) = self.logged()
        self.assertEqual((ev["exit"], ev["step"]), (1, "start"))
        self.assertNotIn("check", ev)

    def test_a_crash_still_logs_a_failed_run(self) -> None:
        def crashes(repo: Path, req: Any, tools: Any) -> None:
            tools.progress("push")
            raise KeyError("boom")

        with self.assertRaises(KeyError):
            self.ship(crashes)
        (ev,) = self.logged()
        self.assertEqual((ev["exit"], ev["step"]), (1, "push"))

    def test_an_unwritable_event_log_never_fails_make_ready(self) -> None:
        blocker = Path(os.environ["HART_EVENTS_DIR"])
        blocker.parent.mkdir(parents=True, exist_ok=True)
        blocker.write_text("a file where the folder should be")
        shipped = R.Shipped(7, "https://example.invalid/pull/7", "a" * 40, None)
        self.assertEqual(self.ship(lambda repo, req, tools: shipped), 0)


if __name__ == "__main__":
    unittest.main()
