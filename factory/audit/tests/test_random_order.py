"""factory/ci/random_order.py: docs/pipeline-map/checks-and-remote.md."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/ci")
import random_order  # noqa: E402

LEAKY = textwrap.dedent(
    """
    import unittest
    import shared

    class A(unittest.TestCase):
        def test_sets(self):
            shared.STATE.append(1)

    class B(unittest.TestCase):
        def test_needs_clean(self):
            self.assertEqual(shared.STATE, [])
    """
)


def scratch_suite(folder: Path) -> Path:
    tests = folder / "tests"
    tests.mkdir()
    (tests / "shared.py").write_text("STATE = []\n", encoding="utf-8")
    (tests / "test_leak.py").write_text(LEAKY, encoding="utf-8")
    for n in range(3):
        body = "".join(f"    def test_{k}(self):\n        pass\n" for k in range(4))
        (tests / f"test_plain{n}.py").write_text(
            f"import unittest\n\nclass P{n}(unittest.TestCase):\n{body}", encoding="utf-8"
        )
    return tests


def ids(suite: unittest.TestSuite) -> list[str]:
    return [t.id() for t in random_order._tests(suite)]


class Shuffled(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = str(scratch_suite(Path(tmp.name)))
        for patch in (mock.patch.object(sys, "path", list(sys.path)), mock.patch.dict(sys.modules)):
            patch.start()
            self.addCleanup(patch.stop)

    def load(self) -> unittest.TestSuite:
        return unittest.defaultTestLoader.discover(self.folder, top_level_dir=self.folder)

    def test_a_seed_gives_one_order_and_keeps_every_test(self) -> None:
        first = ids(random_order.shuffled(self.load(), 7))
        self.assertEqual(first, ids(random_order.shuffled(self.load(), 7)))
        self.assertEqual(sorted(first), sorted(ids(self.load())))
        orders = {tuple(ids(random_order.shuffled(self.load(), s))) for s in range(12)}
        self.assertGreater(len(orders), 1)

    def test_a_class_keeps_its_tests_together(self) -> None:
        for seed in range(12):
            classes = [i.rsplit(".", 1)[0] for i in ids(random_order.shuffled(self.load(), seed))]
            runs = [c for k, c in enumerate(classes) if k == 0 or classes[k - 1] != c]
            self.assertEqual(len(runs), len(set(runs)), f"seed {seed}: {classes}")


class RunSuite(unittest.TestCase):
    def test_a_leak_fails_in_one_order_passes_in_another_and_the_seed_replays_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = scratch_suite(root)
            codes = {seed: random_order.run_suite(str(folder), seed, None, root).code for seed in range(8)}
            self.assertEqual(set(codes.values()), {0, 1}, codes)
            bad = next(s for s, c in codes.items() if c == 1)
            again = random_order.run_suite(str(folder), bad, None, root)
            self.assertEqual(again.code, 1)
            self.assertIn("test_needs_clean", again.output)
            self.assertIn(f"seed {bad}", again.output)

    def test_report_names_the_replay_line_and_fails(self) -> None:
        outcomes = [
            random_order.Outcome("a/tests", 0, 1.0, "ok\n"),
            random_order.Outcome("b/tests", 1, 2.0, "FAIL: x\n"),
            random_order.Outcome("c/tests", None, 0.0, "skipped: no venv\n"),
        ]
        out = io.StringIO()
        with redirect_stdout(out):
            code = random_order.report(outcomes, 42, github=True)
        text = out.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("replay: python3 factory/ci/random_order.py --seed 42 b/tests", text)
        self.assertIn("::warning title=random order::b/tests failed", text)
        self.assertIn("::group::a/tests", text)
        self.assertIn("1 of 3 suites passed, 1 failed, 1 skipped", text)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(random_order.report(outcomes[:1], 42, github=False), 0)

    def test_a_suite_killed_by_a_signal_fails_with_its_replay_line(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = random_order.report([random_order.Outcome("k/tests", -9, 1.0, "")], 42, github=True)
        self.assertEqual(code, 1)
        self.assertIn("FAILED (killed by SIGKILL)", out.getvalue())
        self.assertIn("::warning title=random order::k/tests failed", out.getvalue())
        self.assertIn("0 of 1 suites passed, 1 failed", out.getvalue())

    def test_a_skipped_suite_warns_and_fails_on_github_only(self) -> None:
        skipped = [random_order.Outcome("c/tests", None, 0.0, "skipped: no venv\n")]
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(random_order.report(skipped, 42, github=True), 1)
        self.assertIn("::warning title=random order::c/tests skipped: no venv", out.getvalue())
        self.assertIn("0 of 1 suites passed, 0 failed, 1 skipped", out.getvalue())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(random_order.report(skipped, 42, github=False), 0)

    def test_a_suite_that_cannot_start_fails_without_stopping_the_others(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            outcome = random_order.run_suite("x/tests", 1, None, Path(tmp) / "missing")
        self.assertEqual(outcome.code, 1)
        self.assertIn("could not start:", outcome.output)

    def test_a_hung_suite_times_out_and_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tests = root / "tests"
            tests.mkdir()
            (tests / "test_hang.py").write_text(
                "import time, unittest\n\nclass H(unittest.TestCase):\n"
                "    def test_hang(self):\n        time.sleep(60)\n",
                encoding="utf-8",
            )
            outcome = random_order.run_suite(str(tests), 1, None, root, timeout=3)
        self.assertEqual(outcome.code, 1)
        self.assertIn("timed out after 3s", outcome.output)
        self.assertLess(outcome.seconds, 30)

    def test_the_seed_comes_from_head(self) -> None:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout
        self.assertEqual(random_order.head_seed(), int(sha[:8], 16))
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(random_order.head_seed(Path(tmp)))

    def test_coverage_runs_the_suite_under_coverage(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc = random_order.coverage_rc(Path(tmp), Path(tmp))
            cmd = random_order.command("x/tests", 5, "py", rc)
            self.assertEqual(cmd[:5], ["py", "-m", "coverage", "run", f"--rcfile={rc}"])
            self.assertEqual(cmd[-4:], ["--seed", "5", "--one", "x/tests"])
            self.assertIn(f"source = {tmp}", rc.read_text(encoding="utf-8"))

    def test_branch_coverage_on_a_python_without_sysmon_branches_writes_no_warning_tests_could_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rc = random_order.coverage_rc(Path(tmp), Path(tmp), branch=True)
            warnings = next(line for line in rc.read_text(encoding="utf-8").splitlines() if "disable_warnings" in line)
            self.assertIn("no-sysmon", warnings.split("=", 1)[1].replace(",", " ").split())


class Progress(unittest.TestCase):
    def tally(self, root: Path, history: dict[str, float]) -> tuple[random_order.Tally, list[str]]:
        for name, tests in (("a/tests", 3), ("b/tests", 5)):
            (root / name).mkdir(parents=True)
            body = "".join(f"    def test_{k}(self):\n        pass\n" for k in range(tests))
            (root / name / "test_x.py").write_text(f"import unittest\nclass X(unittest.TestCase):\n{body}")
        with mock.patch.object(random_order.run_progress, "past", return_value=history):
            tally = random_order.Tally(["a/tests", "b/tests"], 2, "", root)
        said: list[str] = []
        tally.say = said.append
        return tally, said

    def test_each_suite_that_ends_prints_suites_and_tests_run_of_the_total(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tally, said = self.tally(Path(tmp), {})
            tally.done(random_order.Outcome("b/tests", 0, 2.0, "Ran 6 tests in 0.1s\n"))
            tally.done(random_order.Outcome("a/tests", 0, 1.0, "Ran 3 tests in 0.1s\n"))
        self.assertEqual(
            said,
            [
                "progress: random order 1 of 2 suites, 6 of ~9 tests (66%); ETA unknown (no past runs)",
                "progress: random order 2 of 2 suites, 9 of 9 tests (100%); done",
            ],
        )

    def test_the_eta_comes_from_the_past_seconds_of_the_suites_left(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tally, said = self.tally(Path(tmp), {"a-tests": 600.0, "b-tests": 60.0})
            tally.done(random_order.Outcome("b/tests", 0, 2.0, "Ran 5 tests\n"))
        self.assertIn("(~10m left, from past runs)", said[0])


class MapDrawGate(unittest.TestCase):
    NO_MAP_CODE = (False, "3 changed paths, none the map page's code")

    def test_a_local_run_leaves_the_drawing_tests_out_when_the_gate_says_no_map_code_changed(self) -> None:
        left = random_order.skipped_modules({}, lambda env: self.NO_MAP_CODE)
        self.assertEqual(left, {"test_pipeline_map_draw": self.NO_MAP_CODE[1]})

    def test_a_local_run_keeps_them_when_the_gate_says_run(self) -> None:
        self.assertEqual(random_order.skipped_modules({}, lambda env: (True, "x changed")), {})

    def test_the_real_gate_runs_them_on_a_map_code_change_and_on_map_draw_1(self) -> None:
        paths = ["factory/repo/pipeline_map_layout.js"]
        self.assertTrue(random_order.map_draw_gate.decide({}, ROOT, local=lambda r: paths)[0])
        self.assertEqual(random_order.skipped_modules({"MAP_DRAW": "1"}), {})

    def test_ci_never_leaves_a_module_out(self) -> None:
        # why: the nightly and every pull request job keep running the drawing tests; the gate is a local saving only
        called: list[object] = []

        def gate(env):
            called.append(env)
            return self.NO_MAP_CODE

        for env in ({"CI": "true"}, {"CI": "true", "GITHUB_EVENT_NAME": "schedule"}):
            self.assertEqual(random_order.skipped_modules(env, gate), {})
        self.assertEqual(called, [])

    def test_a_suite_run_with_a_module_named_leaves_its_tests_out_and_runs_the_rest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = scratch_suite(root)
            both = random_order.run_suite(str(folder), 1, None, root)
            with mock.patch.dict("os.environ", {random_order.SKIP_ENV: "test_plain0"}):
                left = random_order.run_suite(str(folder), 1, None, root)
            self.assertIn(": 14 tests,", both.output)
            self.assertIn(": 10 tests,", left.output)


class Suites(unittest.TestCase):
    def test_every_tracked_test_folder_runs_or_says_why_not(self) -> None:
        listed = subprocess.run(
            ["git", "ls-files", "*/tests/test*.py"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.split()
        folders = {str(Path(p).parent) for p in listed if not p.startswith(("external/", "reference/"))}
        known = set(random_order.SUITES) | set(random_order.NOT_RUN)
        self.assertEqual(sorted(folders - known), [])
        self.assertEqual(sorted(known - folders), [])
        self.assertIn(random_order.HART_OPS, random_order.SUITES)


if __name__ == "__main__":
    unittest.main()
