"""factory/agent/unit_timings.py, the per-test timing log: wiki/projects/test-cleanup.md."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/ci")
import data_tests  # noqa: E402
import unit_timings as U  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
# why: the file a run with HART_TEST_TIMINGS_LOG unset writes: the owner's log
REAL_LOG = U.paths.cache_dir("test-timings.tsv")
_MODULE: dict[str, Any] = {"tmp": None, "saved": None}
SCRIPT = ROOT / "factory/agent/unit_timings.py"
SAMPLE = """
import unittest

class Sample(unittest.TestCase):
    def test_a_passes(self):
        sum(range(1000))

    def test_b_fails(self):
        self.fail("no")

    def test_c_errors(self):
        raise ValueError("boom")

    @unittest.skip("not here")
    def test_d_skips(self):
        pass
"""


def setUpModule() -> None:
    # why: a run that forgets its own log still lands in a temp file, not the real one; tearDownModule puts the variable back
    _MODULE["saved"] = os.environ.get(U.LOG_ENV)
    _MODULE["tmp"] = tempfile.TemporaryDirectory()
    os.environ[U.LOG_ENV] = str(Path(_MODULE["tmp"].name) / "module-log.tsv")


def tearDownModule() -> None:
    _MODULE["tmp"].cleanup()
    if _MODULE["saved"] is None:
        os.environ.pop(U.LOG_ENV, None)
    else:
        os.environ[U.LOG_ENV] = _MODULE["saved"]


def stamp(path: Path) -> tuple[int, int] | None:
    return (path.stat().st_size, path.stat().st_mtime_ns) if path.exists() else None


class Recording(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "test_sample.py").write_text(textwrap.dedent(SAMPLE), encoding="utf-8")
        self.log = self.dir / "log.tsv"

    def run_timed(self, *extra: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        mine = {k: v for k, v in os.environ.items() if k != "HART_TESTS_RAN_FILE"}
        mine.update({"HART_TEST_TIMINGS_LOG": str(self.log), **(env or {})})
        return subprocess.run(
            [
                *data_tests.unittest_command(sys.executable, ROOT),
                "discover",
                "-b",
                "-q",
                "-s",
                ".",
                "-p",
                "test_sample.py",
                *extra,
            ],
            cwd=self.dir,
            capture_output=True,
            text=True,
            env=mine,
            check=False,
        )

    def rows(self) -> list[list[str]]:
        return [line.split("\t") for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_each_test_gets_one_row_with_its_outcome_and_the_failing_exit_is_passed_on(self) -> None:
        done = self.run_timed()
        self.assertEqual(done.returncode, 1)
        got = {r[2].split("::")[1]: r for r in self.rows()}
        self.assertEqual(
            {k: v[5] for k, v in got.items()},
            {
                "Sample.test_a_passes": "pass",
                "Sample.test_b_fails": "fail",
                "Sample.test_c_errors": "error",
                "Sample.test_d_skips": "skip",
            },
        )

    def test_a_test_that_fails_only_inside_a_subtest_is_a_fail_row_and_an_erroring_one_an_error(self) -> None:
        (self.dir / "test_sample.py").write_text(
            textwrap.dedent(
                """
                import unittest

                class Subs(unittest.TestCase):
                    def test_a_good(self):
                        for n in (1, 2):
                            with self.subTest(n):
                                self.assertTrue(n)

                    def test_b_one_bad(self):
                        for n in (1, 0):
                            with self.subTest(n):
                                self.assertTrue(n)

                    def test_c_one_raises(self):
                        for n in (1, 0):
                            with self.subTest(n):
                                1 / n
                """
            ),
            encoding="utf-8",
        )
        self.assertEqual(self.run_timed().returncode, 1)
        got = {r[2].rsplit(".", 1)[1]: r[5] for r in self.rows()}
        self.assertEqual(got, {"test_a_good": "pass", "test_b_one_bad": "fail", "test_c_one_raises": "error"})

    def test_a_row_names_the_file_from_the_working_folder_and_carries_wall_cpu_and_the_worktree(self) -> None:
        self.run_timed()
        first = self.rows()[0]
        self.assertEqual(len(first), 7)
        self.assertEqual(first[1], "test")
        self.assertTrue(first[2].startswith("test_sample.py::Sample.test_"))
        self.assertGreaterEqual(float(first[3]), 0.0)
        self.assertGreaterEqual(float(first[4]), 0.0)
        self.assertEqual(first[6], self.dir.name)

    def test_a_run_under_make_ready_says_ready(self) -> None:
        self.run_timed(env={"HART_TESTS_RAN_FILE": str(self.dir / "ran")})
        self.assertEqual({r[1] for r in self.rows()}, {"ready"})

    def test_an_empty_setting_writes_nothing_and_a_log_that_cannot_be_made_is_left_alone(self) -> None:
        self.assertEqual(self.run_timed(env={"HART_TEST_TIMINGS_LOG": ""}).returncode, 1)
        self.assertFalse(self.log.exists())
        blocked = self.dir / "file"
        blocked.write_text("x", encoding="utf-8")
        done = self.run_timed(env={"HART_TEST_TIMINGS_LOG": str(blocked / "inside.tsv")})
        self.assertEqual(done.returncode, 1)
        self.assertNotIn("unit_timings.py", done.stderr)

    def test_the_working_folder_is_first_on_the_path_as_python_m_unittest_has_it(self) -> None:
        (self.dir / "helper_mod.py").write_text("VALUE = 7\n", encoding="utf-8")
        (self.dir / "test_sample.py").write_text(
            "import unittest\nimport helper_mod\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.assertEqual(helper_mod.VALUE, 7)\n",
            encoding="utf-8",
        )
        self.assertEqual(self.run_timed().returncode, 0)

    def test_the_recorder_times_with_the_clock_it_is_given_and_writes_once(self) -> None:
        ticks = iter([10.0, 10.5])
        rec = U.Recorder(self.log, clock=lambda: next(ticks))
        case = unittest.TestCase()
        rec.start()
        rec.mark("fail")
        rec.stop(case)
        rec.flush()
        rec.flush()
        got = self.rows()
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0][3], got[0][5]), ("0.500", "fail"))

    def test_a_stop_without_a_start_records_nothing(self) -> None:
        rec = U.Recorder(self.log)
        rec.stop(unittest.TestCase())
        rec.flush()
        self.assertFalse(self.log.exists())

    def test_cpu_counts_the_commands_a_test_ran(self) -> None:
        before = U.cpu_seconds()
        subprocess.run([sys.executable, "-c", "sum(range(3_000_000))"], check=True)
        after = U.cpu_seconds()
        assert before is not None and after is not None
        self.assertGreater(after - before, 0.0)

    def test_without_the_resource_module_the_row_has_no_cpu(self) -> None:
        self.assertEqual(U.row("t", "test", "w", ("a::b", 1.0, None, "pass")), "t\ttest\ta::b\t1.000\t\tpass\tw\n")


class RealLogIsLeftAlone(unittest.TestCase):
    def test_a_run_that_sets_no_log_of_its_own_writes_to_the_module_log_and_never_to_the_real_one(self) -> None:
        self.assertIn(U.LOG_ENV, os.environ)
        module_log = Path(os.environ[U.LOG_ENV])
        self.assertNotEqual(module_log.resolve(), REAL_LOG.resolve())
        before = stamp(REAL_LOG)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "test_sample.py").write_text(textwrap.dedent(SAMPLE), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k != "HART_TESTS_RAN_FILE"}
            command = [
                *data_tests.unittest_command(sys.executable, ROOT),
                "discover",
                "-b",
                "-q",
                "-s",
                ".",
                "-p",
                "test_sample.py",
            ]
            subprocess.run(command, cwd=tmp, capture_output=True, text=True, env=env, check=False)
        self.assertEqual(stamp(REAL_LOG), before)
        self.assertEqual(len(module_log.read_text(encoding="utf-8").splitlines()), 4)

    def test_the_stamp_sees_a_log_that_is_made_or_grown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "real.tsv"
            self.assertIsNone(stamp(log))
            log.write_text("a\n", encoding="utf-8")
            first = stamp(log)
            self.assertIsNotNone(first)
            log.write_text("a\nb\n", encoding="utf-8")
            self.assertNotEqual(stamp(log), first)


class Swap(unittest.TestCase):
    def test_make_ready_runs_the_test_files_through_the_recorder_when_the_checkout_has_it(self) -> None:
        got = data_tests.unittest_command("py", ROOT)
        self.assertEqual(got[:2], ["py", "-c"])
        self.assertIn(str(SCRIPT), got[2])

    def test_a_checkout_without_the_recorder_runs_plain_unittest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(data_tests.unittest_command("py", Path(tmp)), ["py", "-m", "unittest"])


if __name__ == "__main__":
    unittest.main()
