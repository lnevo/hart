from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

import guards_case  # noqa: E402,F401  # why: points the hooks' block log at a temporary file

ROOT = hartlib.root.REPO_ROOT
LAUNCHER = ROOT / ".claude/hooks/run_hook.sh"
VERSION = (ROOT / ".python-version").read_text(encoding="utf-8").strip()
COMMAND = re.compile(r'"\$CLAUDE_PROJECT_DIR/\.claude/hooks/run_hook\.sh" [a-z_]+\.py')
FAKE = """#!/bin/sh
if [ "$1" = -c ]; then exit {code}; fi
echo "{name} ran $*"
IFS= read -r line
echo "$line"
"""


class Launcher(unittest.TestCase):
    def setUp(self) -> None:
        self.bin = Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.bin)])
        self.brew = self.bin / "brew-python3"

    def fake(self, name: str, new_enough: bool, path: Path | None = None) -> None:
        path = path or self.bin / name
        path.write_text(FAKE.format(code=0 if new_enough else 1, name=name), encoding="utf-8")
        path.chmod(0o755)

    def launch(self, hook: str, payload: str = "{}", **extra: str) -> subprocess.CompletedProcess[str]:
        env = {"PATH": str(self.bin), "HART_HOOK_BREW_PYTHON": str(self.brew), **extra}
        return subprocess.run(
            ["/bin/sh", str(LAUNCHER), hook], input=payload, capture_output=True, text=True, env=env, timeout=30
        )

    def test_python3_on_path_runs_when_new_enough(self) -> None:
        self.fake("python3", True)
        self.fake("python3.12", True)
        done = self.launch("main_guard.py", '{"x": 1}')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, f'python3 ran {LAUNCHER.parent / "main_guard.py"}\n{{"x": 1}}\n')

    def test_homebrew_comes_before_a_versioned_name(self) -> None:
        self.fake("python3", False)
        self.fake("python3.12", True)
        self.fake("brew", True, self.brew)
        self.assertTrue(self.launch("edit_guard.py").stdout.startswith("brew ran "))

    def test_the_first_new_enough_versioned_name_runs(self) -> None:
        self.fake("python3", False)
        self.fake("python3.13", False)
        self.fake("python3.12", True)
        self.fake("python3.11", True)
        self.assertTrue(self.launch("worktree_sweep.py").stdout.startswith("python3.12 ran "))

    def repo_venv(self, new_enough: bool = True, home: Path | None = None) -> Path:
        venv = (home / ".cache/hart" if home else self.bin) / f"venv-{VERSION}"
        (venv / "bin").mkdir(parents=True)
        self.fake("venv", new_enough, venv / "bin/python")
        return venv

    def test_the_repo_venv_comes_first(self) -> None:
        venv = self.repo_venv()
        self.fake("python3", True)
        self.fake(f"python{VERSION}", True)
        self.fake("brew", True, self.brew)
        done = self.launch("main_guard.py", '{"x": 1}', HART_VENV=str(venv))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, f'venv ran {LAUNCHER.parent / "main_guard.py"}\n{{"x": 1}}\n')

    def test_the_repo_venv_defaults_to_the_home_cache(self) -> None:
        home = self.bin / "home"
        self.repo_venv(home=home)
        self.fake("python3", True)
        self.assertTrue(self.launch("edit_guard.py", HOME=str(home)).stdout.startswith("venv ran "))

    def test_the_repo_version_comes_before_python3(self) -> None:
        self.fake("python3", True)
        self.fake(f"python{VERSION}", True)
        done = self.launch("subagent_guard.py", HART_VENV=str(self.bin / "no-venv"))
        self.assertTrue(done.stdout.startswith(f"python{VERSION} ran "), done.stdout)

    def test_an_old_repo_venv_is_passed_over(self) -> None:
        venv = self.repo_venv(new_enough=False)
        self.fake("python3", True)
        self.assertTrue(self.launch("main_guard.py", HART_VENV=str(venv)).stdout.startswith("python3 ran "))

    def test_a_guard_blocks_when_no_python_qualifies(self) -> None:
        self.fake("python3", False)
        self.fake("python3.11", False)
        for hook in ("main_guard.py", "edit_guard.py", "subagent_guard.py"):
            with self.subTest(hook):
                done = self.launch(hook)
                self.assertEqual(done.returncode, 2)
                self.assertIn(f"{hook} needs Python 3.11 or newer: install it or put it first on PATH", done.stderr)
                self.assertEqual(done.stdout, "")

    def test_a_guard_that_cannot_import_a_module_blocks_and_another_hook_does_not(self) -> None:
        hooks = self.bin / "hooks"
        hooks.mkdir()
        launcher = hooks / "run_hook.sh"
        launcher.write_bytes(LAUNCHER.read_bytes())
        for name, code in (("main_guard.py", 2), ("edit_guard.py", 2), ("subagent_guard.py", 2), ("eta_nudge.py", 1)):
            (hooks / name).write_text("import a_module_that_is_gone\n", encoding="utf-8")
            with self.subTest(name):
                done = subprocess.run(["/bin/sh", str(launcher), name], input="{}", capture_output=True, text=True)
                self.assertEqual(done.returncode, code)
                self.assertIn("a_module_that_is_gone", done.stderr)
                self.assertEqual("BLOCKED: " in done.stderr, code == 2)

    def test_another_hook_reports_and_lets_the_call_go(self) -> None:
        self.fake("python3", False)
        for hook in ("worktree_sweep.py", "context_gauge.py"):
            with self.subTest(hook):
                done = self.launch(hook)
                self.assertEqual(done.returncode, 0)
                self.assertIn("needs Python 3.11 or newer", done.stderr)
                self.assertIn("needs Python 3.11 or newer", json.loads(done.stdout)["systemMessage"])

    def test_a_missing_or_odd_hook_name_blocks(self) -> None:
        self.fake("python3", True)
        for hook in ("", "no_such_hook.py", "../hooks/main_guard.py", ".hidden"):
            with self.subTest(hook):
                done = self.launch(hook)
                self.assertEqual(done.returncode, 2)
                self.assertEqual(done.stdout, "")

    def test_the_real_guard_runs_through_it(self) -> None:
        payload = json.dumps({"tool_input": {"command": "git push --force origin main"}, "cwd": str(ROOT)})
        env = dict(os.environ, HART_OPERATING_FLAG="/nonexistent/hart-test-operating-flag")
        env.pop("HART_GUARD_OPERATING", None)
        done = subprocess.run(
            ["/bin/sh", str(LAUNCHER), "main_guard.py"], input=payload, capture_output=True, text=True, env=env
        )
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("BLOCKED", done.stderr)


class EveryHookUsesIt(unittest.TestCase):
    def test_settings_hooks_run_through_the_launcher(self) -> None:
        settings = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))
        commands = [h["command"] for groups in settings["hooks"].values() for g in groups for h in g["hooks"]]
        self.assertTrue(commands)
        for command in commands:
            with self.subTest(command):
                self.assertRegex(command, f"^{COMMAND.pattern}$")
                self.assertTrue((ROOT / ".claude/hooks" / shlex.split(command)[1]).is_file())

    def test_agent_hooks_run_through_the_launcher(self) -> None:
        for path in sorted((ROOT / ".claude/agents").glob("*.md")):
            lines = [line for line in path.read_text(encoding="utf-8").splitlines() if "command:" in line]
            hooks = [line for line in lines if ".claude/hooks/" in line and line.strip().startswith("command:")]
            with self.subTest(path.name):
                self.assertTrue(hooks)
                for line in hooks:
                    self.assertRegex(line, COMMAND.pattern)

    def test_the_launcher_is_executable_posix_sh(self) -> None:
        self.assertTrue(os.access(LAUNCHER, os.X_OK))
        self.assertTrue(LAUNCHER.read_text(encoding="utf-8").startswith("#!/bin/sh\n"))
        self.assertEqual(subprocess.run(["/bin/sh", "-n", str(LAUNCHER)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
