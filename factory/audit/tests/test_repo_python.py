"""The repo-Python check and make venv: lane RP-L1 of wiki/projects/repo-python.md."""

from __future__ import annotations

import ast
import re
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/repo")
import repo_python  # noqa: E402

SCRIPT = Path(repo_python.__file__)
LAUNCHER = repo_python.ROOT / repo_python.LAUNCHER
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

    def check(self, version: str, path: str = "") -> subprocess.CompletedProcess[str]:
        (self.root / ".python-version").write_text(version, encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "check", "--root", str(self.root)],
            capture_output=True,
            text=True,
            timeout=30,
            env={**os.environ, "PATH": path or f"{LAUNCHER.parent}{os.pathsep}{os.environ.get('PATH', '')}"},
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
        root = repo_python.ROOT
        bare = [
            f"{path.relative_to(root)}:{n}: {line.strip()[:80]}"
            for path in (root / "Makefile", *sorted((root / "factory/mk").glob("*.mk")))
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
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


# why: archive/ and parked/ never run; ops/hart-ops runs under its own .venv (ops/hart-ops/README.md)
HOST_SIDE_FOLDERS = ("tools/hosts/", "archive/", "ops/hart-ops/")
# why: the hosts have no hart-python; these are the scripts tools/hosts/deploy/stage.sh ships outside tools/hosts/
HOST_SIDE_FILES = {
    "cats/scripts/patch_jmri_startup.py",
    "cats/scripts/rewrite_button_icon_paths.py",
    "jmri/scripts/mqtt_overlay/install_overlay.py",
    "jmri/layouts/hart/scripts/speedmatch/analyze.py",
    "jmri/layouts/hart/scripts/speedmatch/dashboard/export_site_runs.py",
    "jmri/layouts/hart/scripts/speedmatch/dashboard/publish_live.py",
}
# why: an open worktree deletes it; a shebang change here would conflict with the delete
LEFT = {"jmri/layouts/hart/scripts/fix_traininfo_detection.py"}


def bare_shebang(first_line: str) -> bool:
    return first_line.startswith("#!") and "python" in first_line and "hart-python" not in first_line


class Shebangs(unittest.TestCase):
    def test_repo_side_scripts_run_under_hart_python(self) -> None:
        from hartlib.core.files import tracked_files

        bare = []
        for rel in tracked_files(repo_python.ROOT, submodules=False):
            if rel.startswith(HOST_SIDE_FOLDERS) or rel in HOST_SIDE_FILES or rel in LEFT:
                continue
            try:
                with open(repo_python.ROOT / rel, "rb") as fh:
                    first = fh.readline(200).decode("utf-8", "replace")
            except (FileNotFoundError, IsADirectoryError):
                continue
            if bare_shebang(first):
                bare.append(rel)
        self.assertEqual(bare, [], "use #!/usr/bin/env hart-python, or add a host-side script to HOST_SIDE_FILES")

    def test_the_host_side_files_exist(self) -> None:
        missing = sorted(f for f in HOST_SIDE_FILES if not (repo_python.ROOT / f).is_file())
        self.assertEqual(missing, [])

    def test_the_shebang_forms(self) -> None:
        for line, want in (
            ("#!/usr/bin/env python3\n", True),
            ("#!/usr/bin/python3\n", True),
            ("#!/usr/bin/env python\n", True),
            ("#!/usr/bin/env hart-python\n", False),
            ("#!/bin/sh\n", False),
            ('"""python"""\n', False),
        ):
            with self.subTest(line):
                self.assertEqual(bare_shebang(line), want)


class Launcher(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        (self.repo / "sub").mkdir(parents=True)
        (self.repo / ".python-version").write_text("3.99\n", encoding="utf-8")
        self.script = self.repo / "sub" / "x.py"
        self.script.write_text("", encoding="utf-8")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()

    def fake(self, path: Path, name: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'#!/bin/sh\necho "{name} $*"\n', encoding="utf-8")
        path.chmod(0o755)

    def run_launcher(self, *args: str, cwd: Path | None = None, venv: str = "") -> subprocess.CompletedProcess[str]:
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "HOME": str(self.tmp / "home")}
        if venv:
            env["HART_VENV"] = venv
        return subprocess.run(
            [str(LAUNCHER), *args], capture_output=True, text=True, timeout=30, env=env, cwd=cwd or self.tmp
        )

    def test_the_venv_of_the_scripts_repo_runs_it_with_every_argument(self) -> None:
        self.fake(self.tmp / "home/.cache/hart/venv-3.99/bin/python", "venv")
        done = self.run_launcher(str(self.script), "a b", "-c")
        self.assertEqual((done.returncode, done.stdout), (0, f"venv {self.script} a b -c\n"), done.stderr)

    def test_hart_venv_wins(self) -> None:
        self.fake(self.tmp / "home/.cache/hart/venv-3.99/bin/python", "venv")
        self.fake(self.tmp / "other/bin/python", "other")
        done = self.run_launcher(str(self.script), venv=str(self.tmp / "other"))
        self.assertEqual(done.stdout, f"other {self.script}\n", done.stderr)

    def test_without_a_venv_python_of_the_version_on_path_runs(self) -> None:
        self.fake(self.bin / "python3.99", "py399")
        done = self.run_launcher(str(self.script))
        self.assertEqual(done.stdout, f"py399 {self.script}\n", done.stderr)

    def test_without_a_script_the_working_folder_names_the_repo(self) -> None:
        self.fake(self.bin / "python3.99", "py399")
        done = self.run_launcher("-c", "pass", cwd=self.repo / "sub")
        self.assertEqual(done.stdout, "py399 -c pass\n", done.stderr)

    def test_no_python_of_the_version_fails_naming_make_venv(self) -> None:
        done = self.run_launcher(str(self.script))
        self.assertEqual(done.returncode, 127)
        self.assertIn("run make venv", done.stderr)

    def test_no_version_file_or_an_odd_one_fails(self) -> None:
        self.fake(self.bin / "python3.99", "py399")
        outside = self.tmp / "y.py"
        outside.write_text("", encoding="utf-8")
        done = self.run_launcher(str(outside))
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("no .python-version", done.stderr)
        (self.repo / ".python-version").write_text("3.99; rm -rf\n", encoding="utf-8")
        done = self.run_launcher(str(self.script))
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("not a version such as 3.13", done.stderr)


class Link(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "bin"
        self.dir.mkdir()
        # why: a folder outside git is its own main checkout (hartlib.core.paths.main_checkout)
        self.root = Path(tmp.name) / "checkout"
        self.target = self.root / repo_python.LAUNCHER
        self.target.parent.mkdir(parents=True)
        self.target.write_text("#!/bin/sh\n", encoding="utf-8")

    def link(self, path_env: str, dry_run: bool = False) -> str:
        return repo_python.link_launcher(self.root, self.dir, path_env, dry_run)

    def test_a_main_checkout_without_the_launcher_gets_no_link(self) -> None:
        self.target.unlink()
        self.assertIn("is not there yet", self.link(str(self.dir)))
        self.assertFalse((self.dir / "hart-python").is_symlink())

    def test_a_folder_not_on_path_is_named_and_nothing_is_linked(self) -> None:
        line = self.link("/usr/bin")
        self.assertIn(f"add {self.target.parent} to PATH", line)
        self.assertFalse((self.dir / "hart-python").is_symlink())

    def test_a_folder_on_path_gets_the_link_to_the_main_checkout(self) -> None:
        self.assertEqual(
            self.link(f"/usr/bin:{self.dir}"), f"make venv: linked {self.dir}/hart-python -> {self.target}"
        )
        self.assertEqual(os.readlink(self.dir / "hart-python"), str(self.target))
        self.assertEqual(self.link(str(self.dir)), f"make venv: {self.dir}/hart-python -> {self.target}")

    def test_a_stale_link_is_replaced_and_a_file_is_kept(self) -> None:
        (self.dir / "hart-python").symlink_to("/gone/worktree/factory/bin/hart-python")
        self.link(str(self.dir))
        self.assertEqual(os.readlink(self.dir / "hart-python"), str(self.target))
        (self.dir / "hart-python").unlink()
        (self.dir / "hart-python").write_text("mine", encoding="utf-8")
        self.assertIn("left as is", self.link(str(self.dir)))
        self.assertEqual((self.dir / "hart-python").read_text(encoding="utf-8"), "mine")

    def test_a_dry_run_links_nothing(self) -> None:
        self.assertTrue(self.link(str(self.dir), dry_run=True).startswith("+ ln -sf "))
        self.assertFalse((self.dir / "hart-python").is_symlink())


class LauncherNote(unittest.TestCase):
    def test_a_missing_launcher_is_a_note(self) -> None:
        self.assertEqual(repo_python.launcher_note(lambda _: None), repo_python.LAUNCHER_NOTE)
        self.assertEqual(repo_python.launcher_note(lambda _: "/bin/hart-python"), "")

    def test_the_check_passes_with_the_note_when_hart_python_is_not_on_path(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "requirements.txt").write_text("", encoding="utf-8")
        (root / ".python-version").write_text(HERE, encoding="utf-8")
        done = subprocess.run(
            [sys.executable, str(SCRIPT), "check", "--root", str(root)],
            capture_output=True,
            text=True,
            timeout=30,
            env={**os.environ, "PATH": "/usr/bin:/bin"},
        )
        self.assertEqual((done.returncode, done.stderr), (0, repo_python.LAUNCHER_NOTE + "\n"))


class Workflows(unittest.TestCase):
    def test_every_job_with_setup_python_puts_factory_bin_on_path(self) -> None:
        for wf in sorted((repo_python.ROOT / ".github/workflows").glob("*.yml")):
            text = wf.read_text(encoding="utf-8")
            with self.subTest(wf.name):
                self.assertEqual(
                    text.count("actions/setup-python@"),
                    text.count('echo "$GITHUB_WORKSPACE/factory/bin" >> "$GITHUB_PATH"'),
                )


class OldPath(unittest.TestCase):
    def test_the_forwarder_at_the_old_path_runs_the_moved_script(self) -> None:
        # why: tools/hosts/win_run.sh runs on a host whose checkout may still name factory/agent/repo_python.py
        old = repo_python.ROOT / "factory/agent/repo_python.py"
        runs = [
            subprocess.run([sys.executable, str(path), "check"], cwd=repo_python.ROOT, capture_output=True, text=True)
            for path in (SCRIPT, old)
        ]
        self.assertEqual(
            [(r.returncode, r.stdout, r.stderr) for r in runs[:1]],
            [(r.returncode, r.stdout, r.stderr) for r in runs[1:]],
        )


if __name__ == "__main__":
    unittest.main()
