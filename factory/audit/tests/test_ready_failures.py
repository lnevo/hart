"""factory/agent/ready_failures.py: wiki/projects/process-reset.md, lane ready-failures."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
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

hartlib.root.use("factory/agent", "factory/audit/tests")
import ready_failures as RF  # noqa: E402
from ready_case import BRANCH, R, ReadyCase, ToolsCase  # noqa: E402

ERROR = (
    "3 fast check(s) failed (manifest failed (1):; ruff ratchet failed (1):; make static failed (2):); "
    "nothing slow ran:\n\nmanifest failed (1):\nbad\n\nruff ratchet failed (1):\nE501\n\n"
    "make static failed (2):\n--- panels-golden FAILED (3s)\ndetail"
)


class Parsing(unittest.TestCase):
    def test_every_failed_check_is_named_once(self) -> None:
        self.assertEqual(RF.failed_checks(ERROR), ["manifest", "ruff ratchet", "make static"])

    def test_a_check_that_did_not_start_and_windows_names_count(self) -> None:
        self.assertEqual(RF.failed_checks("mypy ratchet did not start: no python"), ["mypy ratchet"])
        windows = "the checks on Windows failed (exit 1); failed: unit-a, unit-b; log: x"
        self.assertEqual(RF.failed_checks(windows), ["unit-a", "unit-b"])

    def test_a_keep_going_windows_failure_names_its_check(self) -> None:
        error = "2 fast check(s) failed (unit-a); nothing slow ran:\n\nunit-a failed on Windows (exit 1); log: x\nunit-b failed on Windows (exit -2); log: y"
        self.assertEqual(RF.failed_checks(error), ["unit-a", "unit-b"])
        self.assertEqual(RF.refusal_text(error), "")

    def test_the_failing_static_job_is_named(self) -> None:
        self.assertEqual(RF.static_jobs(ERROR), ["panels-golden"])
        self.assertEqual(RF.static_jobs("ruff failed (1):\nE501"), [])

    def test_a_refusal_has_a_reason_and_a_failed_check_does_not(self) -> None:
        self.assertEqual(RF.refusal_text("BODY needed\nmore"), "BODY needed")
        self.assertEqual(RF.refusal_text(ERROR), "")


class KeptLog(unittest.TestCase):
    def test_the_failed_log_is_copied_and_old_ones_go(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "ready-topic.log"
            log.write_text("run 1")
            for n in range(RF.KEPT + 2):
                kept = RF.keep_log(log, f"2026121{n}-000000")
            assert kept is not None
            self.assertEqual(kept.read_text(), "run 1")
            self.assertEqual(len(list(Path(tmp).glob("ready-topic-failed-*.log"))), RF.KEPT)
            self.assertTrue(log.exists())

    def test_no_log_keeps_nothing(self) -> None:
        self.assertIsNone(RF.keep_log(None, "x"))
        self.assertIsNone(RF.keep_log(Path("/nonexistent/ready.log"), "x"))


class Collect(unittest.TestCase):
    def test_every_refusal_shows_at_once(self) -> None:
        def refuse(text: str) -> Any:
            def call() -> None:
                raise RF.ReadyError(text)

            return call

        with self.assertRaises(RF.Refusals) as caught:
            RF.collect([refuse("BODY needed"), lambda: None, refuse("ONEOFF=1 needed"), refuse("BODY needed")])
        self.assertEqual(caught.exception.parts, ["BODY needed", "ONEOFF=1 needed"])
        self.assertIn("2 refusals", str(caught.exception))

    def test_one_refusal_keeps_its_text_and_none_passes(self) -> None:
        def refuse() -> None:
            raise RF.ReadyError("only")

        with self.assertRaises(RF.Refusals) as caught:
            RF.collect([refuse])
        self.assertEqual(str(caught.exception), "only")
        RF.collect([lambda: None])


class Recorded(ReadyCase):
    def setUp(self) -> None:
        super().setUp()
        here = Path.cwd()
        os.chdir(self.wt)
        self.addCleanup(os.chdir, here)
        self.logdir = tempfile.mkdtemp()
        self.said: list[str] = []
        self.tee = SimpleNamespace(
            say=self.said.append,
            detail=self.said.append,
            write=self.said.append,
            path=Path(self.logdir) / "ready-t.log",
        )
        self.tee.path.write_text("the failed run's lines")

    def events(self) -> list[dict[str, Any]]:
        folder = Path(os.environ["HART_EVENTS_DIR"])
        return [json.loads(line) for f in sorted(folder.glob("*.jsonl")) for line in f.read_text().splitlines()]

    def ship(self, ready: Any) -> int:
        with mock.patch.object(R, "ready", ready), redirect_stderr(io.StringIO()):
            return R.ship(R.build_parser().parse_args(["--msg", "m"]), self.tee)

    def test_a_failed_run_records_every_check_the_job_the_seconds_and_keeps_its_log(self) -> None:
        def fails(repo: Path, req: Any, tools: Any) -> None:
            tools.progress("checks")
            raise R.ReadyError(ERROR)

        self.assertEqual(self.ship(fails), 1)
        (ev,) = self.events()
        self.assertEqual((ev["exit"], ev["step"]), (1, "checks"))
        self.assertEqual(ev["check"], "manifest; ruff ratchet; make static")
        self.assertEqual(ev["static_job"], "panels-golden")
        self.assertNotIn("reason", ev)
        self.assertTrue(ev["seconds"].isdigit())
        self.assertEqual(Path(ev["kept_log"]).read_text(), "the failed run's lines")

    def test_a_start_refusal_records_its_reason_and_a_crash_its_step(self) -> None:
        def refuses(repo: Path, req: Any, tools: Any) -> None:
            raise R.ReadyError('BODY="..." or BODY_FILE=path is needed to open the PR')

        def crashes(repo: Path, req: Any, tools: Any) -> None:
            tools.progress("push")
            raise KeyError("boom")

        self.assertEqual(self.ship(refuses), 1)
        with self.assertRaises(KeyError):
            self.ship(crashes)
        refused, crashed = self.events()
        self.assertIn("BODY_FILE=path is needed", refused["reason"])
        self.assertEqual("start", refused["step"])
        self.assertNotIn("check", refused)
        self.assertEqual((crashed["exit"], crashed["step"]), (1, "push"))

    def test_a_passed_run_logs_its_branch_and_keeps_no_log(self) -> None:
        shipped = R.Shipped(7, "https://example.invalid/pull/7", "a" * 40, None)
        self.assertEqual(self.ship(lambda repo, req, tools: shipped), 0)
        (ev,) = self.events()
        self.assertEqual((ev["kind"], ev["exit"], ev["branch"]), ("ready", 0, BRANCH))
        self.assertEqual(list(Path(self.logdir).glob("*-failed-*")), [])

    def test_an_unwritable_event_log_never_fails_make_ready(self) -> None:
        Path(os.environ["HART_EVENTS_DIR"]).write_text("a file where the folder should be")
        shipped = R.Shipped(7, "https://example.invalid/pull/7", "a" * 40, None)
        self.assertEqual(self.ship(lambda repo, req, tools: shipped), 0)


class StartRefusals(ToolsCase):
    def run_start(self, scope: Any, body: Any, pending: str = "") -> Any:
        tools = SimpleNamespace(repeat_red=object())
        repeat = SimpleNamespace(pending=lambda repo, view: pending)
        with (
            mock.patch.object(R, "check_scope", scope),
            mock.patch.object(R, "check_text_first", body),
            mock.patch.object(R, "open_pr_of", lambda *a: None),
            mock.patch.object(R, "load", lambda name: repeat),
            mock.patch.object(R, "private_name_check", lambda repo: lambda text: False),
        ):
            return R.start_refusals(self.wt, tools, SimpleNamespace(), "agent/claude/t", SimpleNamespace())

    def test_the_scope_the_body_and_the_waiting_repeat_red_gate_show_together(self) -> None:
        def scope(*args: Any) -> None:
            raise R.ReadyError("this session also filed #5 under Unowned; ONEOFF=1 files it anyway")

        def body(*args: Any) -> str:
            raise R.ReadyError(R.BODY_NEEDED if hasattr(R, "BODY_NEEDED") else "BODY needed")

        with self.assertRaises(RF.Refusals) as caught:
            self.run_start(scope, body, "repeat-red gate: not run yet; 2 test(s)")
        self.assertEqual(len(caught.exception.parts), 3)
        self.assertIn("ONEOFF=1", caught.exception.parts[0])
        self.assertIn("repeat-red gate", caught.exception.parts[2])

    def test_no_refusal_returns_the_request_and_text(self) -> None:
        req, first = self.run_start(lambda *a: "scoped", lambda *a: "text")
        self.assertEqual((req, first), ("scoped", "text"))


if __name__ == "__main__":
    unittest.main()
