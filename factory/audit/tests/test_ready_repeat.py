from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ready_repeat as RR  # noqa: E402
from ready_text import PrView, ReadyError  # noqa: E402

hartlib.root.use("factory/audit/tests")
from ready_case import R, ReadyCase  # noqa: E402

SHA = "a" * 40
SLUG = "o/r"
DEPLOY = "www/scripts/tests/test_deploy_script.py"
TRACKED = [DEPLOY, "factory/audit/tests/test_pipeline_map.py", "tools/hosts/tests/test_x.py"]
# why: lines of the real shard 3/3 log of run 48786988355 (PR #2195's third red head), trimmed
REAL_LOG = """2026-12-11T12:59:12.7872531Z --- unit-portal FAILED (45s)
2026-12-11T12:59:12.7902504Z FAIL: test_a_gh_error_does_not_block_and_is_named (test_deploy_script.DeployScriptTest.test_a_gh_error_does_not_block_and_is_named)
2026-12-11T12:59:12.7902600Z ----------------------------------------------------------------------
2026-12-11T12:59:12.7902700Z Traceback (most recent call last):
2026-12-11T12:59:12.7902800Z   File "/home/runner/work/hart/hart/www/scripts/tests/test_deploy_script.py", line 340, in test_a_gh_error_does_not_block_and_is_named
2026-12-11T12:59:12.7902900Z AssertionError: 'x' not found in ''
2026-12-11T12:59:12.7915709Z FAIL: test_a_red_main_stops_before_the_build_and_any_upload (test_deploy_script.DeployScriptTest.test_a_red_main_stops_before_the_build_and_any_upload) (conclusion='failure')
2026-12-11T12:59:12.7915800Z   File "/home/runner/work/hart/hart/www/scripts/tests/test_deploy_script.py", line 300, in test_a_red_main_stops_before_the_build_and_any_upload
2026-12-11T12:59:12.7918905Z FAIL: test_a_red_main_stops_before_the_build_and_any_upload (test_deploy_script.DeployScriptTest.test_a_red_main_stops_before_the_build_and_any_upload) (conclusion='cancelled')
2026-12-11T12:59:12.7932326Z FAILED (failures=7, skipped=4)
2026-12-11T12:59:12.8474382Z ##[error]FAIL: test_a_gh_error_does_not_block_and_is_named (test_deploy_script.DeployScriptTest.test_a_gh_error_does_not_block_and_is_named)
"""
GH_ERROR = RR.FailedTest(DEPLOY, "*.DeployScriptTest.test_a_gh_error_does_not_block_and_is_named")
RED_MAIN = RR.FailedTest(DEPLOY, "*.DeployScriptTest.test_a_red_main_stops_before_the_build_and_any_upload")


class FakeGh:
    def __init__(self, log: str = REAL_LOG, conclusion: str = "failure", jobs: list[dict[str, Any]] | None = None):
        self.log, self.conclusion, self.calls = log, conclusion, []  # type: ignore[var-annotated]
        self.jobs = jobs or [
            {"id": 11, "name": "check shard 3/3: portal tests", "conclusion": "failure"},
            {"id": 12, "name": "check shard 1/3: panels", "conclusion": "success"},
            {"id": 13, "name": "check", "conclusion": "failure"},
        ]

    def __call__(self, args: list[str], timeout: int) -> str:
        self.calls.append(args)
        path = args[-1]
        if "/workflows/check.yml/runs" in path:
            runs = [
                {
                    "id": 5,
                    "run_number": 9,
                    "head_sha": SHA,
                    "status": "completed",
                    "conclusion": self.conclusion,
                    "html_url": "https://example.invalid/runs/5",
                },
                {"id": 4, "run_number": 8, "head_sha": SHA, "status": "completed", "conclusion": "success"},
            ]
            return json.dumps({"workflow_runs": runs})
        if path.endswith("/jobs?filter=latest&per_page=100"):
            return json.dumps({"jobs": self.jobs})
        if path.endswith("/logs"):
            return self.log
        raise AssertionError(f"unexpected gh call {args}")


def view(check: str = "FAILURE") -> PrView:
    return PrView(7, "https://example.invalid/pull/7", "OPEN", "agent/claude/topic", oid=SHA, check=check)


class Case(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.said: list[str] = []
        self.ran: list[list[str]] = []
        self.remote_argv: list[list[str]] = []
        self.friction: list[tuple[str, dict[str, Any]]] = []
        self.mac_fails: set[str] = set()
        self.remote_text, self.remote_code, self.busy = "ALL PASSED\n", 0, ""
        self.gh = FakeGh()
        self.env: dict[str, str] = {}

    def run_here(self, repo: Path, argv: Sequence[str]) -> tuple[int, str]:
        self.ran.append(list(argv))
        return (1, "FAIL: boom") if any(p in self.mac_fails for p in argv) else (0, "OK")

    def remote(self, repo: Path, argv: Sequence[str], log: Path) -> int:
        self.remote_argv.append(list(argv))
        log.write_text(self.remote_text)
        return self.remote_code

    def deps(self) -> RR.Deps:
        return RR.Deps(
            gh=self.gh,
            slug=lambda repo: SLUG,
            tracked=lambda repo: TRACKED,
            run_here=self.run_here,
            remote_free=lambda repo: self.busy,
            remote=self.remote,
            log_dir=self.tmp,
            environ=self.env,
            friction=lambda text, **f: self.friction.append((text, f)),
        )

    def gate(self, v: PrView | None = None) -> None:
        RR.gate(self.tmp, view() if v is None else v, "agent/claude/topic", self.said.append, self.deps())


class LogReader(unittest.TestCase):
    def test_the_real_log_names_each_failed_test_once_by_its_traceback_file(self) -> None:
        tests, unmatched = RR.failed_tests(REAL_LOG, TRACKED)
        self.assertEqual(tests, [GH_ERROR, RED_MAIN])
        self.assertEqual(unmatched, [])

    def test_an_import_error_runs_the_whole_file_and_a_class_fixture_its_class(self) -> None:
        log = (
            "ERROR: test_pipeline_map (unittest.loader._FailedTest.test_pipeline_map)\n"
            "ERROR: setUpClass (test_x.Slow)\n"
            "FAIL: test_old (test_x.Old)\n"
            "FAIL: test_gone (test_removed.T.test_gone)\n"
        )
        tests, unmatched = RR.failed_tests(log, TRACKED)
        self.assertEqual(
            tests,
            [
                RR.FailedTest("factory/audit/tests/test_pipeline_map.py", ""),
                RR.FailedTest("tools/hosts/tests/test_x.py", "*.Old.test_old"),
                RR.FailedTest("tools/hosts/tests/test_x.py", "*.Slow.*"),
            ],
        )
        self.assertEqual(unmatched, ["test_removed.T.test_gone"])

    def test_a_subtest_header_with_a_message_or_params_names_its_test(self) -> None:
        log = (
            "FAIL: test_a (test_x.C.test_a) [y]\n"
            "FAIL: test_b (test_x.C.test_b) [lbl x] (k=1)\n"
            "ERROR: test_c (test_x.C.test_c) (k=2)\n"
        )
        tests, unmatched = RR.failed_tests(log, TRACKED)
        self.assertEqual(
            tests,
            [RR.FailedTest("tools/hosts/tests/test_x.py", f"*.C.{n}") for n in ("test_a", "test_b", "test_c")],
        )
        self.assertEqual(unmatched, [])

    def test_the_argv_runs_exactly_that_test(self) -> None:
        self.assertEqual(
            GH_ERROR.argv("py"),
            [
                "py",
                "-m",
                "unittest",
                "discover",
                "-b",
                "-q",
                "-s",
                "www/scripts/tests",
                "-p",
                "test_deploy_script.py",
                "-k",
                "*.DeployScriptTest.test_a_gh_error_does_not_block_and_is_named",
            ],
        )

    def test_the_remote_script_names_each_test_that_fails_and_exits_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp, "t")
            folder.mkdir()
            (folder / "test_t.py").write_text(
                "import unittest\nclass T(unittest.TestCase):\n"
                "    def test_ok(self): pass\n    def test_bad(self): self.fail('no')\n"
            )
            tests = [RR.FailedTest("t/test_t.py", "*.T.test_ok"), RR.FailedTest("t/test_t.py", "*.T.test_bad")]
            script = RR.remote_script(tests).replace("python3", sys.executable)
            done = subprocess.run(["bash", "-c", script], cwd=tmp, capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertEqual([m["label"] for m in RR.FAILED_LINE.finditer(done.stdout)], ["t/test_t.py::T.test_bad"])


class Gate(Case):
    def test_no_earlier_failure_adds_nothing(self) -> None:
        self.gate(view("SUCCESS"))
        RR.gate(self.tmp, None, "b", self.said.append, self.deps())
        self.assertEqual((self.gh.calls, self.ran, self.remote_argv, self.friction), ([], [], [], []))
        self.assertEqual(len(self.said), 1, self.said)

    def test_a_failed_name_in_the_log_is_run_before_the_push_on_the_mac_and_linux(self) -> None:
        self.gate()
        self.assertEqual([a[-1] for a in self.ran], [GH_ERROR.pattern, RED_MAIN.pattern])
        self.assertEqual(len(self.remote_argv), 1)
        self.assertTrue(self.remote_argv[0][0].endswith("tools/hosts/win_run.sh"), self.remote_argv)
        self.assertIn(GH_ERROR.pattern, self.remote_argv[0][-1])
        self.assertEqual(self.friction, [])
        self.assertTrue(any("pass on Linux" in s for s in self.said), self.said)

    def test_still_failing_on_the_mac_refuses_and_names_it(self) -> None:
        self.mac_fails = {RED_MAIN.pattern}
        with self.assertRaisesRegex(ReadyError, "still fail on the Mac: .*test_a_red_main_stops"):
            self.gate()
        self.assertEqual(self.remote_argv, [])
        self.assertEqual(len(self.friction), 1)
        self.assertEqual(self.friction[0][1]["pr"], 7)

    def test_passing_on_the_mac_but_failing_on_linux_refuses(self) -> None:
        self.remote_text, self.remote_code = f"--- {GH_ERROR.label} FAILED\n", 1
        with self.assertRaisesRegex(ReadyError, "still fail on Linux .*test_a_gh_error_does_not_block_and_is_named"):
            self.gate()
        self.assertEqual(len(self.friction), 1)

    def test_no_remote_slot_refuses_in_one_line_unless_forced(self) -> None:
        self.busy = "no Windows slot (2 of 2 busy)"
        with self.assertRaisesRegex(ReadyError, "no Windows slot.*FORCE_PUSH_RED=1"):
            self.gate()
        self.assertEqual(self.remote_argv, [])

    def test_an_untracked_file_that_keeps_the_commit_from_windows_is_named(self) -> None:
        self.busy = "this checkout cannot go to Windows (uncommitted or untracked changes here would not be sent)"
        with self.assertRaisesRegex(ReadyError, "BODY_FILE in the worktree.*under /tmp"):
            self.gate()

    def test_force_push_red_goes_on_and_is_logged(self) -> None:
        self.busy, self.env = "no Windows slot (2 of 2 busy)", {RR.FORCE_ENV: "1"}
        self.gate()
        self.assertEqual(len(self.friction), 1)
        self.assertEqual(self.friction[0][1]["forced"], 1)
        self.assertTrue(any("FORCE_PUSH_RED=1" in s for s in self.said), self.said)

    def test_a_linux_run_that_ends_with_no_test_named_refuses_unless_forced(self) -> None:
        self.remote_text, self.remote_code = "win_run.sh: could not reach the box\n", 3
        with self.assertRaisesRegex(ReadyError, "exit 3"):
            self.gate()

    def test_an_unparsable_log_goes_on_with_one_line(self) -> None:
        self.gh.log = "\x1b]0;FAILED\x07"  # why: an escape that hides a word (ci_pass.HiddenWord)
        self.gate()
        self.assertEqual((self.ran, self.remote_argv, self.friction), ([], [], []))
        self.assertEqual(len(self.said), 1, self.said)
        self.assertIn("could not be read", self.said[0])

    def test_a_gh_answer_that_is_not_json_goes_on_with_one_line(self) -> None:
        self.gh = lambda args, timeout: "<html>"  # type: ignore[assignment]
        self.gate()
        self.assertEqual((self.ran, len(self.said)), ([], 1))
        self.assertIn("could not be read", self.said[0])

    def test_a_failure_with_no_test_names_goes_on_with_one_line(self) -> None:
        self.gh.jobs = [{"id": 11, "name": "guards", "conclusion": "failure"}]
        self.gh.log = "--- guards FAILED\n##[error]Process completed with exit code 1.\n"
        self.gate()
        self.assertEqual((self.ran, self.remote_argv), ([], []))
        self.assertEqual(len(self.said), 1, self.said)
        self.assertIn("guards with no test names", self.said[0])


class InReady(ReadyCase):
    def test_a_refusal_stops_before_the_push_and_the_pr(self) -> None:
        self.change()
        seen: list[Any] = []

        def refuse(repo: Path, v: Any, branch: str, say: Any) -> None:
            seen.append(v)
            raise ReadyError("repeat-red gate: refused")

        with self.assertRaisesRegex(ReadyError, "refused"):
            self.ship(repeat_red=refuse)
        self.assertEqual(seen, [None])  # why: no PR yet, so the gate sees none
        pushed = subprocess.run(
            ["git", "ls-remote", "--heads", "origin", "agent/claude/topic"], cwd=self.wt, capture_output=True, text=True
        ).stdout
        self.assertEqual(pushed, "")
        self.assertFalse(any(c[:2] == ["pr", "create"] for c in self.gh.calls))

    def test_force_push_red_is_kept_from_the_steps_make_runs(self) -> None:
        self.assertIn("FORCE_PUSH_RED", R.MAKE_VARS)


if __name__ == "__main__":
    os.environ.setdefault("HART_EVENTS_DIR", "off")
    unittest.main()
