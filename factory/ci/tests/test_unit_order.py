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

hartlib.root.use("factory/ci")
import unit_order

SCRIPT = hartlib.root.REPO_ROOT / "factory/ci/unit_order.py"
TESTS = """import unittest
class A(unittest.TestCase):
{a}
class B(unittest.TestCase):
{b}
"""


def methods(prefix: str, n: int) -> str:
    return "".join(f"    def test_{prefix}{k}(self):\n        print('RAN {prefix}{k}')\n" for k in range(n))


class Runs(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        (self.dir / "tests").mkdir()
        (self.dir / "tests/test_m.py").write_text(TESTS.format(a=methods("a", 6), b=methods("b", 6)), "utf-8")
        (self.dir / "helper.py").write_text("X = 1\n", "utf-8")

    def run_it(self, *args: str) -> subprocess.CompletedProcess:
        cmd = [sys.executable, str(SCRIPT), *args]
        return subprocess.run(cmd, cwd=self.dir, capture_output=True, text=True, timeout=60, check=False)

    def order(self, seed: int) -> list[str]:
        done = self.run_it("--seed", str(seed), "discover", "-q", "-s", "tests", "-p", "test_m.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        return [line[4:] for line in done.stdout.splitlines() if line.startswith("RAN ")]

    def test_a_seed_gives_one_order_and_its_replay_line(self) -> None:
        first = self.order(5)
        self.assertEqual(first, self.order(5))
        self.assertEqual(12, len(first))
        self.assertGreater(len({tuple(self.order(s)) for s in range(6)}), 1)
        done = self.run_it("--seed", "5", "discover", "-q", "-s", "tests", "-p", "test_m.py")
        self.assertIn("unit order: seed 5; replay: python3 factory/ci/unit_order.py --seed 5 discover", done.stdout)

    def test_the_replay_line_carries_the_jobs_pythonpath(self) -> None:
        cmd = [sys.executable, str(SCRIPT), "--seed", "3", "-q", "test_m"]
        env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": "tests"}
        done = subprocess.run(cmd, cwd=self.dir, env=env, capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)
        self.assertIn("replay: PYTHONPATH=tests python3 factory/ci/unit_order.py --seed 3 -q test_m", done.stdout)

    def test_a_class_runs_its_tests_together(self) -> None:
        for seed in range(5):
            classes = [name[0] for name in self.order(seed)]
            self.assertEqual(1, sum(1 for k in range(1, 12) if classes[k] != classes[k - 1]), classes)

    def test_a_failing_test_exits_non_zero(self) -> None:
        (self.dir / "tests/test_bad.py").write_text(
            "import unittest\nclass C(unittest.TestCase):\n    def test_x(self):\n        self.fail('no')\n", "utf-8"
        )
        done = self.run_it("--seed", "1", "discover", "-q", "-s", "tests")
        self.assertEqual(1, done.returncode)
        self.assertIn("FAILED", done.stderr)

    def test_the_working_folder_is_first_on_the_path_as_under_python_m(self) -> None:
        (self.dir / "tests/test_path.py").write_text(
            "import unittest\nclass C(unittest.TestCase):\n    def test_x(self):\n        import helper\n", "utf-8"
        )
        done = self.run_it("--seed", "1", "discover", "-q", "-s", "tests", "-p", "test_path.py")
        self.assertEqual(0, done.returncode, done.stdout + done.stderr)

    def test_no_seed_is_a_usage_error(self) -> None:
        for args in ([], ["discover"], ["--seed", "x", "discover"]):
            self.assertEqual(2, unit_order.main(args), args)


if __name__ == "__main__":
    unittest.main()
