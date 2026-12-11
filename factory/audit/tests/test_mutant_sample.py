"""factory/ci/mutant_sample.py on a tiny fixture repo: wiki/projects/repo-trim.md (T0)."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/ci")
import mutant_sample as ms  # noqa: E402

CALC = textwrap.dedent(
    """\
    def add(a, b):
        return a + b


    def big(x):
        label = "a == b"  # x == y
        return x > 3
    """
)
TESTS = textwrap.dedent(
    """\
    import sys
    import unittest
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import calc


    class Add(unittest.TestCase):
        def test_adds(self):
            self.assertEqual(calc.add(2, 3), 5)


    class Big(unittest.TestCase):
        def test_ten_is_big(self):
            self.assertTrue(calc.big(10))
    """
)
LINES = "calc.py:2 test_calc.Add.test_adds\ncalc.py:7 test_calc.Big.test_ten_is_big\n"


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "repo"
        self.out = Path(tmp.name) / "out"
        (self.root / "tests").mkdir(parents=True)
        (self.root / "calc.py").write_text(CALC, encoding="utf-8")
        (self.root / "tests/test_calc.py").write_text(TESTS, encoding="utf-8")
        (self.root / "lines.txt").write_text(LINES, encoding="utf-8")
        git(self.root, "init", "-q")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "fixture")

    def run_main(self, *extra: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = ["--suite", "tests", "--out", str(self.out), *extra]
        with redirect_stdout(out), redirect_stderr(err):
            code = ms.main(argv, root=self.root)
        return code, out.getvalue(), err.getvalue()

    def result(self) -> dict:
        return json.loads((self.out / "mutants-0.json").read_text(encoding="utf-8"))


class Candidates(unittest.TestCase):
    def test_operators_on_the_line_swap_and_strings_and_comments_do_not(self) -> None:
        got = [(m.before, m.after) for m in ms.candidates("calc.py", CALC, 6)]
        self.assertEqual(got, [])
        got = [(m.before, m.after) for m in ms.candidates("calc.py", CALC, 7)]
        self.assertEqual(got, [(">", "<="), ("3", "4")])

    def test_a_mutation_that_no_longer_fits_its_line_is_refused(self) -> None:
        m = ms.Mutation("calc.py", 2, 13, "-", "+")
        with self.assertRaises(ms.MutantError):
            m.apply(CALC)
        self.assertIn("a - b", ms.Mutation("calc.py", 2, 13, "+", "-").apply(CALC))

    def test_coverage_lines_skip_test_files_and_keep_only_redundant_tests_lines(self) -> None:
        data = {
            "files": {
                "calc.py": {"contexts": {"2": ["", "t.A.a"], "7": ["t.B.b"]}},
                "tests/test_calc.py": {"contexts": {"1": ["t.A.a"]}},
            }
        }
        self.assertEqual(ms.lines_from_coverage(data, None), {("calc.py", 2): ["t.A.a"], ("calc.py", 7): ["t.B.b"]})
        self.assertEqual(ms.lines_from_coverage(data, {"t.B.b"}), {("calc.py", 7): ["t.B.b"]})

    def test_a_line_list_row_without_a_test_is_refused(self) -> None:
        self.assertEqual(ms.lines_from_list("# note\ncalc.py:2 a b a\n"), {("calc.py", 2): ["a", "b"]})
        with self.assertRaises(ms.MutantError):
            ms.lines_from_list("calc.py:2\n")

    def test_the_same_seed_draws_the_same_mutants(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "calc.py").write_text(CALC, encoding="utf-8")
            lines = ms.lines_from_list(LINES)
            one = ms.draw(lines, Path(tmp), 2, 5, 1)
            self.assertEqual(one, ms.draw(lines, Path(tmp), 2, 5, 1))
            self.assertEqual(len(one), 2)


class Runs(Fixture):
    def test_kills_are_recorded_and_the_file_is_put_back(self) -> None:
        code, out, err = self.run_main("--lines", str(self.root / "lines.txt"), "--count", "10")
        self.assertEqual(code, 0, err)
        by_id = {m["id"]: m for m in self.result()["mutants"]}
        self.assertEqual(by_id["calc.py:2:13:+ to -"]["killed_by"], ["test_calc.Add.test_adds"])
        self.assertEqual(by_id["calc.py:7:15:3 to 4"]["status"], "survived")
        self.assertEqual(by_id["calc.py:7:13:> to <="]["status"], "killed")
        self.assertEqual((self.root / "calc.py").read_text(encoding="utf-8"), CALC)
        self.assertFalse((self.out / ms.PENDING).exists())
        self.assertIn("wrote", out)

    def test_a_replay_runs_the_same_mutants_again(self) -> None:
        self.run_main("--lines", str(self.root / "lines.txt"))
        first = self.result()
        (self.out / "first.json").write_text(json.dumps(first), encoding="utf-8")
        code, _, err = self.run_main("--replay", str(self.out / "first.json"))
        self.assertEqual(code, 0, err)
        self.assertEqual(
            [(m["id"], m["status"]) for m in self.result()["mutants"]],
            [(m["id"], m["status"]) for m in first["mutants"]],
        )

    def test_a_file_with_uncommitted_changes_is_refused_and_left_alone(self) -> None:
        dirty = CALC + "\n# local edit\n"
        (self.root / "calc.py").write_text(dirty, encoding="utf-8")
        code, _, err = self.run_main("--lines", str(self.root / "lines.txt"))
        self.assertEqual(code, 1)
        self.assertIn("not a clean tracked file", err)
        self.assertEqual((self.root / "calc.py").read_text(encoding="utf-8"), dirty)

    def test_results_inside_the_repo_are_refused(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            ms.main(["--lines", "x", "--out", str(self.root / "cache")], root=self.root)
        self.assertIn("inside the repo", err.getvalue())

    def test_the_macs_main_checkout_is_refused(self) -> None:
        err = io.StringIO()
        main = Path(ms.ROOT).resolve()
        with (
            mock.patch.object(ms.sys, "platform", "darwin"),
            mock.patch.object(ms.data_tests, "main_checkout", return_value=main),
            redirect_stderr(err),
            self.assertRaises(SystemExit),
        ):
            ms.main(["--lines", "x"])
        self.assertIn("main checkout", err.getvalue())

    def test_a_crash_mid_mutant_still_puts_the_file_back(self) -> None:
        def crash(folder: str, test_id: str) -> str:
            if (self.root / "calc.py").read_text(encoding="utf-8") != CALC:
                raise KeyboardInterrupt
            return "pass"

        self.out.mkdir()
        ws = ms.Workspace(self.root, self.out, ["tests"], crash)
        picked = ms.draw(ms.lines_from_list(LINES), self.root, 1, 0, 1)
        with self.assertRaises(KeyboardInterrupt):
            ms.sample(picked, ws, 30.0)
        self.assertEqual((self.root / "calc.py").read_text(encoding="utf-8"), CALC)
        self.assertFalse((self.out / ms.PENDING).exists())

    def test_restore_puts_back_a_mutant_a_killed_run_left(self) -> None:
        mutant = CALC.replace("a + b", "a - b")
        (self.root / "calc.py").write_text(mutant, encoding="utf-8")
        self.out.mkdir()
        note = {"path": "calc.py", "original": CALC, "mutant": mutant}
        (self.out / ms.PENDING).write_text(json.dumps(note), encoding="utf-8")
        code, _, err = self.run_main("--lines", str(self.root / "lines.txt"))
        self.assertEqual(code, 1)
        self.assertIn("--restore", err)
        code, out, _ = self.run_main("--restore")
        self.assertEqual((code, out.strip()), (0, "restored calc.py"))
        self.assertEqual((self.root / "calc.py").read_text(encoding="utf-8"), CALC)

    def test_a_test_failing_before_any_mutation_is_not_counted_as_a_kill(self) -> None:
        (self.root / "lines.txt").write_text("calc.py:2 test_calc.Add.test_missing\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "lines")
        code, out, _ = self.run_main("--lines", str(self.root / "lines.txt"))
        self.assertEqual(code, 0)
        self.assertEqual({m["status"] for m in self.result()["mutants"]}, {"no tests"})
        self.assertEqual(self.result()["tests_not_passing_before"], ["test_calc.Add.test_missing"])


if __name__ == "__main__":
    unittest.main()
