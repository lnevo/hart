"""factory/audit/test_classes.py: the classes check.sh runs as separate jobs for a BY_CLASS file."""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SCRIPT = ROOT / "factory/audit/test_classes.py"
CHECK = ROOT / "factory/check.sh"


def _ids(suite) -> list[str]:
    out = []
    for item in suite:
        out += _ids(item) if isinstance(item, unittest.TestSuite) else [item.id()]
    return out


def classes(source: str, *args: str) -> subprocess.CompletedProcess:
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "test_sample.py"
        path.write_text(source, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(path), *args], capture_output=True, text=True, timeout=30
        )


class TestClasses(unittest.TestCase):
    def test_only_classes_that_hold_tests_in_file_order(self) -> None:
        done = classes(
            "import unittest\n"
            "class Base(unittest.TestCase):\n    def setUp(self): pass\n"
            "class B(Base):\n    def test_one(self): pass\n"
            "class A(unittest.TestCase):\n    def test_two(self): pass\n    def test_three(self): pass\n"
        )
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["test_sample.A", "test_sample.B"], sorted(done.stdout.split()))

    def test_a_file_that_cannot_load_or_holds_no_tests_fails(self) -> None:
        self.assertEqual(1, classes("import nowhere_such_module\n").returncode)
        self.assertEqual(1, classes("import unittest\nclass A(unittest.TestCase):\n    pass\n").returncode)

    def test_methods_of_one_class_are_printed_as_test_ids(self) -> None:
        done = classes(
            "import unittest\n"
            "class A(unittest.TestCase):\n    def test_two(self): pass\n    def test_three(self): pass\n"
            "class B(unittest.TestCase):\n    def test_one(self): pass\n",
            "--methods",
            "test_sample.A",
        )
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual(["test_sample.A.test_three", "test_sample.A.test_two"], sorted(done.stdout.split()))
        self.assertEqual(
            1,
            classes(
                "import unittest\nclass A(unittest.TestCase):\n    def test_x(self): pass\n",
                "--methods",
                "test_sample.Nope",
            ).returncode,
        )

    def test_check_sh_selects_each_class_by_its_printed_name(self) -> None:
        self.assertIn('-p "$f" -k "$c."', CHECK.read_text(encoding="utf-8"))

    def test_every_by_class_file_exists_and_splits(self) -> None:
        text = CHECK.read_text(encoding="utf-8")
        # every line that sets BY_CLASS (BY_CLASS= or BY_CLASS+=, plain or behind a CI test), each file found in one
        # of the folders check.sh splits
        names = []
        for x in text.splitlines():
            if re.match(r"(\[\[.*\]\] \|\| )?BY_CLASS\+?=", x):
                m = re.search(r'BY_CLASS\+?="([^"]*)"', x)
                self.assertIsNotNone(m, f"check.sh: a BY_CLASS line with no double-quoted value: {x!r}")
                names += m.group(1).split()
        for need in ("test_worktrees.py", "test_panel_stamps.py", "test_deploy_gates.py", "test_deploy_preflight.py"):
            self.assertIn(need, names)
        folders = [ROOT / d for d in ("factory/audit/tests", "tools/hosts/tests", "jmri/build/schematic/tests")]
        for name in names:
            found = [d / name for d in folders if (d / name).is_file()]
            self.assertEqual(1, len(found), f"{name}: in one of {[str(d) for d in folders]}")
            path = found[0]
            done = subprocess.run([sys.executable, str(SCRIPT), str(path)], capture_output=True, text=True, timeout=60)
            self.assertEqual(0, done.returncode, done.stderr)
            printed = done.stdout.split()
            self.assertGreater(len(printed), 1, name)
            # check.sh's -k "$c." selects each class: together they hold every test of the file, each once
            everything = _ids(unittest.defaultTestLoader.discover(str(path.parent), pattern=name))
            picked = []
            for c in printed:
                loader = unittest.TestLoader()
                loader.testNamePatterns = [f"*{c}.*"]  # what unittest -k makes of a pattern with no *
                picked += _ids(loader.discover(str(path.parent), pattern=name))
            self.assertEqual(sorted(everything), sorted(picked))

    def test_the_deploy_files_split_everywhere_but_unsharded_ci(self) -> None:
        # check.sh's own BY_CLASS lines, run in bash: a sharded CI run splits the deploy files so shards.py can place
        # their classes on different runners; unsharded CI keeps one job per file
        lines = [
            x for x in CHECK.read_text(encoding="utf-8").splitlines() if re.match(r"(\[\[.*\]\] \|\| )?BY_CLASS\+?=", x)
        ]
        deploy = {"test_deploy_gates.py", "test_deploy_gates_ship.py", "test_deploy_preflight.py"}
        for ci, shard, split in (("", "", True), ("true", "2/3", True), ("true", "", False)):
            with self.subTest(CI=ci, SHARD=shard):
                env = {"PATH": "/usr/bin:/bin", "SHARD": shard, **({"CI": ci} if ci else {})}
                done = subprocess.run(
                    ["bash", "-c", "\n".join([*lines, 'echo "$BY_CLASS"'])],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=30,
                )
                self.assertEqual(0, done.returncode, done.stderr)
                got = set(done.stdout.split())
                self.assertIn("test_worktrees.py", got)
                self.assertEqual(split, deploy <= got, got)
                self.assertEqual(split, bool(deploy & got), got)


if __name__ == "__main__":
    unittest.main()
