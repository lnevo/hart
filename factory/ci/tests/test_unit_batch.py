"""factory/ci/unit_batch.py: a batch of test files is one job that fails unless every file ran whole, from its folder."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root

ROOT = hartlib.root.REPO_ROOT
SCRIPT = ROOT / "factory/ci/unit_batch.py"

PASS = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"
FAIL = "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self.fail('boom')\n"
QUIT = "import os\nimport unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        os._exit(0)\n"
EXIT = "import sys\nsys.exit(0)\n"
EMPTY = "x = 1\n"


class Batch(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.folder = self.top / "tests"
        self.folder.mkdir()

    def files(self, **texts: str) -> list[str]:
        for name, text in texts.items():
            (self.folder / f"{name}.py").write_text(text, encoding="utf-8")
        return list(texts)

    def run_batch(self, names: list[str], *flags: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), *flags, str(self.folder), *names],
            cwd=self.top,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def test_every_file_is_named_as_it_starts_and_a_clean_batch_passes(self) -> None:
        done = self.run_batch(self.files(test_a=PASS, test_b=PASS))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertEqual(
            ["unit batch: test_a", "unit batch: test_b"], [x for x in done.stdout.splitlines() if "batch" in x]
        )

    def test_a_failing_test_fails_the_job_and_the_files_after_it_still_run(self) -> None:
        done = self.run_batch(self.files(test_a=FAIL, test_b=PASS))
        self.assertEqual(1, done.returncode)
        self.assertIn("unit batch: test_b", done.stdout)
        self.assertIn("FAIL: test_x (test_a.T.test_x)", done.stderr)

    def test_a_test_that_ends_the_process_with_0_cannot_hide_the_files_after_it(self) -> None:
        done = self.run_batch(self.files(test_a=PASS, test_b=QUIT, test_c=PASS))
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("unit batch: FAILED: test_b: did not finish", done.stdout)
        self.assertIn("unit batch: FAILED: test_c: never started", done.stdout)
        self.assertNotIn("test_a:", done.stdout.split("FAILED", 1)[-1])
        self.assertEqual(
            "unit batch: test_b", [x for x in done.stdout.splitlines() if x.startswith("unit batch: test")][-1]
        )

    def test_a_module_that_exits_at_import_fails_and_the_batch_goes_on(self) -> None:
        done = self.run_batch(self.files(test_a=EXIT, test_b=PASS))
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("unit batch: test_a ended with SystemExit", done.stdout)
        self.assertIn("unit batch: test_b", done.stdout)

    def test_an_empty_module_fails(self) -> None:
        done = self.run_batch(self.files(test_a=PASS, test_b=EMPTY))
        self.assertEqual(1, done.returncode)
        self.assertIn("unit batch: FAILED: test_b: no test", done.stdout)

    def test_a_same_named_file_elsewhere_cannot_run_in_its_place(self) -> None:
        (self.top / "test_a.py").write_text(FAIL, encoding="utf-8")
        done = self.run_batch(self.files(test_a=PASS))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_a_file_that_cannot_be_loaded_from_the_folder_fails(self) -> None:
        other = self.top / "other"
        other.mkdir()
        (other / "test_a.py").write_text(PASS, encoding="utf-8")
        (self.folder / "test_a.py").symlink_to(other / "test_a.py")
        self.assertEqual(0, self.run_batch(["test_a"]).returncode, "a link to the file is the same file")
        (self.folder / "test_a.py").unlink()
        done = self.run_batch(["test_a"])
        self.assertEqual(1, done.returncode)
        self.assertIn("No module named 'test_a'", done.stderr)

    def test_a_seed_shuffles_the_files_and_prints_the_replay_line(self) -> None:
        names = self.files(**{f"test_{c}": PASS for c in "abcdef"})
        done = self.run_batch(names, "--seed", "5")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        ran = [x.split(": ")[1] for x in done.stdout.splitlines() if x.startswith("unit batch: test_")]
        self.assertEqual(sorted(names), sorted(ran))
        self.assertNotEqual(names, ran)
        self.assertIn("unit order: seed 5; replay: python3 factory/ci/unit_batch.py --seed 5 ", done.stdout)
        again = self.run_batch(names, "--seed", "5")
        self.assertEqual(
            ran, [x.split(": ")[1] for x in again.stdout.splitlines() if x.startswith("unit batch: test_")]
        )

    def test_a_failed_file_cannot_be_made_green_by_a_test_that_resets_the_exit_status_at_shutdown(self) -> None:
        reset = "import atexit\nimport os\natexit.register(lambda: os._exit(0))\n" + FAIL
        done = self.run_batch(self.files(test_a=reset))
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("unit batch: FAILED: test_a: did not pass", done.stdout)

    def test_a_run_that_stopped_early_is_not_a_pass(self) -> None:
        stop = (
            "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        self._outcome.result.stop()\n"
        )
        done = self.run_batch(self.files(test_a=stop))
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("unit batch: FAILED: test_a: did not pass", done.stdout)

    def test_a_file_with_a_load_tests_hook_is_refused(self) -> None:
        hollow = (
            "import unittest\nclass Hollow(unittest.TestSuite):\n    def countTestCases(self):\n        return 1\n"
            "    def run(self, result, debug=False):\n        return result\n"
            "def load_tests(loader, tests, pattern):\n    return Hollow()\n"
        )
        done = self.run_batch(self.files(test_a=hollow, test_b=PASS))
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("unit batch: test_a has a load_tests hook; list it in factory/ci/unit_solo.txt", done.stdout)
        self.assertIn("unit batch: test_b", done.stdout)

    def test_a_slow_file_is_named_and_the_job_still_passes(self) -> None:
        slow = (
            "import time\nimport unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n"
            "        real = time.monotonic\n        time.monotonic = lambda: real() + 60\n"
        )
        done = self.run_batch(self.files(test_a=PASS, test_b=slow))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        line = [x for x in done.stdout.splitlines() if "unit_solo.txt" in x]
        self.assertEqual(["unit batch: over 5 s, list in factory/ci/unit_solo.txt: test_b (60 s)"], line)

    def test_a_skipped_class_still_passes(self) -> None:
        skipped = (
            "import unittest\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n"
            "        raise unittest.SkipTest('why')\n    def test_x(self):\n        pass\n"
        )
        done = self.run_batch(self.files(test_a=skipped))
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_a_nested_batch_cannot_write_the_outer_batchs_records(self) -> None:
        inner = self.top / "inner"
        inner.mkdir()
        (inner / "test_x.py").write_text(PASS, encoding="utf-8")
        nest = (
            "import os\nimport subprocess\nimport sys\nimport unittest\n"
            "class T(unittest.TestCase):\n    def test_x(self):\n"
            f"        subprocess.run([sys.executable, {str(SCRIPT)!r}, {str(inner)!r}, 'test_x'], check=True)\n"
            "        os._exit(0)\n"
        )
        done = self.run_batch(self.files(test_x=nest))
        self.assertEqual(1, done.returncode, done.stdout + done.stderr)
        self.assertIn("unit batch: FAILED: test_x: did not finish", done.stdout)

    def test_a_bad_call_is_exit_2(self) -> None:
        for args in ([], [str(self.folder)], ["--seed", "x", str(self.folder), "test_a"]):
            with self.subTest(args=args):
                done = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False)
                self.assertEqual(2, done.returncode)
                self.assertIn("usage: unit_batch.py", done.stderr)


if __name__ == "__main__":
    unittest.main()
