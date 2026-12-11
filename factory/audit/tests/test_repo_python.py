"""The repo-Python check and make venv: lane RP-L1 of wiki/projects/repo-python.md."""

from __future__ import annotations

import ast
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

hartlib.root.use("factory/agent")
import repo_python  # noqa: E402

SCRIPT = Path(repo_python.__file__)
HERE = f"{sys.version_info[0]}.{sys.version_info[1]}"
REQUIREMENTS = "# a comment\nPillow==13.0.0  # images\n\nruff==0.17.6\nmypy==2.4.1\n"


class Problem(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / ".python-version").write_text("3.13\n", encoding="utf-8")
        (self.root / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8")
        self.have = {"Pillow": "13.0.0", "ruff": "0.17.6", "mypy": "2.4.1"}

    def problem(self, version: tuple[int, ...] = (3, 13, 7)) -> str:
        return repo_python.problem(self.root, "/venv/bin/python", version, self.have.get)

    def test_a_good_env_passes(self) -> None:
        self.assertEqual(self.problem(), "")

    def test_a_wrong_version_names_both(self) -> None:
        self.assertEqual(self.problem((3, 12, 4)), "repo python is /venv/bin/python 3.12.4, want 3.13: run make venv")

    def test_a_missing_package_is_named(self) -> None:
        del self.have["ruff"]
        self.assertEqual(self.problem(), "repo python is /venv/bin/python 3.13.7, missing ruff==0.17.6: run make venv")

    def test_another_pin_installed_only_notes_it(self) -> None:
        self.have["Pillow"] = "12.0.0"
        self.have["mypy"] = "2.0.0"
        self.assertEqual(self.problem(), "")
        self.assertEqual(
            repo_python.drift(self.root, self.have.get),
            "note: the venv has Pillow 12.0.0 (pin 13.0.0), mypy 2.0.0 (pin 2.4.1); "
            "make venv brings it to this checkout's pins",
        )

    def test_two_missing_packages_are_counted(self) -> None:
        del self.have["ruff"], self.have["mypy"]
        self.assertEqual(
            self.problem(), "repo python is /venv/bin/python 3.13.7, missing ruff==0.17.6 and 1 more: run make venv"
        )

    def test_a_requirement_line_the_check_cannot_read_fails(self) -> None:
        for line in ("trimesh[easy]==5.2.2", "pywin32==310 ; sys_platform == 'win32'", "numpy>=2"):
            with self.subTest(line):
                (self.root / "requirements.txt").write_text(REQUIREMENTS + line + "\n", encoding="utf-8")
                self.assertIn("is not name==version", self.problem())

    def test_a_missing_or_odd_version_file_fails(self) -> None:
        for text in (None, "python3\n", "3.13; rm\n"):
            with self.subTest(text):
                path = self.root / ".python-version"
                if text is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_text(text, encoding="utf-8")
                line = self.problem()
                self.assertTrue(line.startswith("repo python is /venv/bin/python 3.13.7, but "), line)
                self.assertNotIn("\n", line)

    def test_a_patch_version_in_the_file_is_refused(self) -> None:
        (self.root / ".python-version").write_text("3.13.7\n", encoding="utf-8")
        self.assertIn("not a version such as 3.13", self.problem())


class Command(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "requirements.txt").write_text("", encoding="utf-8")

    def check(self, version: str) -> subprocess.CompletedProcess[str]:
        (self.root / ".python-version").write_text(version, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "check", "--root", str(self.root)],
            capture_output=True,
            text=True,
            timeout=30,
        )

    def test_good_env_exits_0_quietly(self) -> None:
        done = self.check(HERE)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_wrong_version_prints_one_line_and_exits_1(self) -> None:
        done = self.check("3.99")
        self.assertEqual(done.returncode, 1)
        self.assertEqual(
            done.stderr, f"repo python is {sys.executable} {sys.version.split()[0]}, want 3.99: run make venv\n"
        )

    def test_missing_package_exits_1(self) -> None:
        (self.root / "requirements.txt").write_text("hart-no-such-package==1.0\n", encoding="utf-8")
        done = self.check(HERE)
        self.assertEqual(done.returncode, 1)
        self.assertIn("missing hart-no-such-package==1.0: run make venv", done.stderr)
        self.assertEqual(done.stderr.count("\n"), 1)


class Makefile(unittest.TestCase):
    def test_no_recipe_runs_a_bare_python3(self) -> None:
        text = (repo_python.ROOT / "Makefile").read_text(encoding="utf-8")
        bare = [
            f"Makefile:{n}: {line.strip()[:80]}"
            for n, line in enumerate(text.splitlines(), 1)
            if re.search(r"(^|[\s@;(|&])python3\s", line) and not line.lstrip().startswith("#")
        ]
        self.assertEqual(bare, [], "use $(PY), the repo's Python (make venv)")

    def test_make_venv_looks_in_homebrew_opt_and_names_the_fix(self) -> None:
        done = subprocess.run(
            ["make", "-s", "venv", "PY_VERSION=3.99"],
            cwd=repo_python.ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not on PATH or in /opt/homebrew/opt/python@3.99/bin: brew install python@3.99", done.stderr)


class AgentArgv(unittest.TestCase):
    # why: ready_tools.py and run_tests.py are in open PRs (RP-L1b); ux_remote.py builds the command for the Windows box
    LEFT = {"ready_tools.py", "run_tests.py", "ux_remote.py"}

    def test_no_argv_in_factory_agent_starts_with_bare_python3(self) -> None:
        bare = []
        for path in sorted((repo_python.ROOT / "factory/agent").glob("*.py")):
            if path.name in self.LEFT:
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, (ast.List, ast.Tuple)) and len(node.elts) > 1:
                    first = node.elts[0]
                    if isinstance(first, ast.Constant) and first.value == "python3":
                        bare.append(f"{path.name}:{node.lineno}")
        self.assertEqual(bare, [], "start a repo script with sys.executable, the repo's Python")


class Venv(unittest.TestCase):
    def steps(self, venv_version: str | None) -> list[list[str]]:
        return repo_python.venv_steps(repo_python.ROOT, Path("/v"), "/usr/bin/py", venv_version)

    def test_a_new_venv_is_created_then_installed_then_checked(self) -> None:
        create, install, no_deps, check = self.steps(None)
        self.assertEqual(create, ["/usr/bin/py", "-m", "venv", "/v"])
        self.assertEqual(install[:3], ["/v/bin/python", "-m", "pip"])
        self.assertIn("Pillow==13.0.0", install)
        self.assertTrue(any(a.startswith("ruff==") for a in install), install)
        self.assertTrue(any(a.startswith("mypy==") for a in install), install)
        self.assertEqual(no_deps[:3], ["/v/bin/python", "-m", "pip"])
        self.assertEqual(check[:3], ["/v/bin/python", str(SCRIPT.resolve()), "check"])

    def test_pymupdf_is_installed_alone_without_its_dependencies(self) -> None:
        _, install, no_deps, _ = self.steps(None)
        self.assertFalse(any(a.lower().startswith("pymupdf") for a in install), install)
        pin = dict(repo_python.pins(repo_python.ROOT))["PyMuPDF"]
        self.assertEqual(no_deps[-2:], ["--no-deps", f"PyMuPDF=={pin}"])

    def test_every_pin_is_installed_once(self) -> None:
        argv = [a for step in self.steps(None) for a in step if "==" in a]
        names = [a.split("==")[0] for a in argv]
        wanted = {name for name, _ in repo_python.pins(repo_python.ROOT)}
        self.assertEqual(sorted(names), sorted(set(names)))
        self.assertLessEqual(wanted, set(names))

    def test_a_venv_of_this_version_is_only_updated(self) -> None:
        self.assertNotIn("venv", [step[2] for step in self.steps(HERE)])

    def test_a_venv_of_another_version_is_cleared(self) -> None:
        self.assertEqual(self.steps("3.9")[0], ["/usr/bin/py", "-m", "venv", "--clear", "/v"])

    def test_make_venv_refuses_another_python(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / ".python-version").write_text("3.99\n", encoding="utf-8")
        done = subprocess.run(
            [sys.executable, str(SCRIPT), "venv", "--venv", tmp.name + "/v", "--root", tmp.name, "--dry-run"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(done.returncode, 2)
        self.assertIn("make venv: run under python3.99", done.stderr)


if __name__ == "__main__":
    unittest.main()
