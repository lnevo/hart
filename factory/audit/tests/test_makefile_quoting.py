"""Caller values reach the Makefile's recipes as plain words: lane RP-L1b of wiki/projects/repo-python.md."""

from __future__ import annotations

import json
import os
import shutil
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
# why: the programs a recipe runs by path rather than through $(PY); the stub takes their place before sh runs a line
PROGRAMS = (
    "./tools/hosts/win_run.sh",
    "./tools/hosts/deploy_status.sh",
    "./tools/hosts/redeploy_commit.sh",
    "ops/hart-ops/.venv/bin/python",
    "./factory/check.sh",
)
STUB = "import json, os, sys\nwith open(os.environ['STUB_LOG'], 'a') as f:\n    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"

ONE, WORDS = "one", "words"
CASES = [
    ("test", "TESTS", WORDS, {}),
    ("land", "PR", ONE, {}),
    ("triage", "PR", ONE, {"FINDINGS": "f.json"}),
    ("triage", "FINDINGS", ONE, {"PR": "1"}),
    ("triage", "OUT", ONE, {"PR": "1", "FINDINGS": "f.json"}),
    ("wt", "TOPIC", ONE, {}),
    ("wt", "AGENT", ONE, {"TOPIC": "t"}),
    ("wt", "WHAT", "--what", {"TOPIC": "t"}),
    ("job-start", "WHAT", "--what", {"PROJECT": "p", "LANE": "l"}),
    ("job-start", "WHERE", "--where", {"PROJECT": "p", "LANE": "l", "WHAT": "w"}),
    ("blocked", "WHY", "--why", {"KIND": "ci"}),
    ("ux-measure", "COMMIT", ONE, {}),
    ("ux-measure", "BASE", ONE, {}),
    ("ux-measure", "PAGES", WORDS, {}),
    ("ux-measure", "RUBRIC", ONE, {}),
    ("status-preview", "BRANCHES", WORDS, {}),
    ("status-preview", "OUT", ONE, {"BRANCHES": "b"}),
    ("capacity", "CAN", ONE, {}),
    ("capacity", "TIMEOUT", ONE, {"WAIT": "1"}),
    ("remote", "CMD", ONE, {}),
    ("wiring-freeze", "CP", ONE, {}),
    ("snapshot", "DIR", ONE, {}),
    ("snapshot", "REV", ONE, {"DIR": "d"}),
    ("snapshot", "A", ONE, {"B": "b"}),
    ("snapshot", "B", ONE, {"A": "a"}),
    ("sml-snapshot", "RUN", ONE, {}),
    ("drift", "JSON", ONE, {}),
    ("waybills", "ARGS", WORDS, {}),
    ("speedmatch", "ARGS", WORDS, {}),
    ("deploy-status", "HOSTS", WORDS, {}),
    ("redeploy", "COMMIT", ONE, {"HOSTS": "--pi"}),
    ("redeploy", "HOSTS", WORDS, {"COMMIT": "abc"}),
]
FLAGS = [
    ("test", ["TESTS=a", "LOCAL"]),
    ("static", ["TESTS"]),
    ("ready", ["TITLE=t", "BG", "REMOTE", "REPLACE_BODY", "NEW_PR", "PR", "ETA"]),
    ("sync-main", ["CONTINUE", "ABORT", "PR"]),
    ("panels", ["BG", "CHECK"]),
    ("drift", ["LIVE", "ALL"]),
    ("housekeeping", ["DRY"]),
    ("inflight", ["OFFLINE"]),
    ("wt-rm", ["FORCE_LOCK"]),
    ("snapshot", ["DIR=d", "PACKAGE"]),
    ("ux-measure", ["FRESH", "JSON", "LOCAL"]),
]


@unittest.skipUnless(shutil.which("make"), "no make")
class Recipes(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.stub = self.tmp / "stub"
        self.stub.write_text(f"#!{sys.executable}\n{STUB}", encoding="utf-8")
        self.stub.chmod(0o755)
        self.log = self.tmp / "argv.log"
        # why: a run under make test inherits its TESTS through MAKEFLAGS; the child make gets only what each case sets
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.tmp), "STUB_LOG": str(self.log)}
        marks = " ".join(f"{c}touch {self.tmp}/m{i}" for i, c in enumerate(";|&", 1))
        self.evil = f'a\'b "c" {marks} `touch {self.tmp}/m4` $(touch {self.tmp}/m5) $(shell touch {self.tmp}/m6) #h'

    def make_n(self, target: str, values: dict[str, str]) -> str:
        done = subprocess.run(
            ["make", "-n", "--no-print-directory", target, f"PY={self.stub}", *(f"{k}={v}" for k, v in values.items())],
            cwd=ROOT,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def run_recipe(self, target: str, values: dict[str, str]) -> list[list[str]]:
        script = self.make_n(target, values)
        for program in PROGRAMS:
            script = script.replace(program, str(self.stub))
        self.assertFalse(any(p in script for p in ("tools/hosts/", ".venv/bin/")), script)
        # why: in an empty folder, so a recipe that does run a word of the value leaves its files there, not in the repo
        here = self.tmp / "run"
        here.mkdir(exist_ok=True)
        subprocess.run(["/bin/sh", "-c", script], cwd=here, env=self.env, capture_output=True, timeout=60)
        self.assertEqual(sorted(p.name for p in here.iterdir()), [])
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def assert_nothing_ran(self) -> None:
        self.assertEqual(sorted(p.name for p in self.tmp.glob("m*")), [])

    def assert_received(self, calls: list[list[str]], want: list[str]) -> None:
        def holds(argv: list[str]) -> bool:
            return any(argv[i : i + len(want)] == want for i in range(len(argv)))

        self.assertTrue(any(holds(argv) for argv in calls), f"{want} not in {calls}")


class CallerValues(Recipes):
    def test_each_value_arrives_as_text_and_runs_nothing(self) -> None:
        for target, name, kind, others in CASES:
            for value in (self.evil, f"x\ntouch {self.tmp}/m7"):
                with self.subTest(target=target, name=name, value=value):
                    self.log.unlink(missing_ok=True)
                    calls = self.run_recipe(target, {**others, name: value})
                    self.assert_nothing_ran()
                    flat = value.replace("\n", " ")
                    want = [flat] if kind == ONE else flat.split() if kind == WORDS else [f"{kind}={flat}"]
                    self.assert_received(calls, want)

    def test_sync_main_gives_each_keep_path_its_own_option(self) -> None:
        calls = self.run_recipe("sync-main", {"CONTINUE": "1", "KEEP": self.evil})
        self.assert_nothing_ran()
        keeps = [argv[i + 1] for argv in calls for i, a in enumerate(argv) if a == "--keep"]
        self.assertEqual(keeps, self.evil.split())

    def test_a_shell_call_in_a_value_read_by_if_or_filter_is_not_expanded(self) -> None:
        for target, names in FLAGS:
            with self.subTest(target=target):
                values = dict(
                    n.partition("=")[::2] if "=" in n else (n, f"$(shell touch {self.tmp}/m6)") for n in names
                )
                self.make_n(target, values)
                self.assert_nothing_ran()


class RealRun(Recipes):
    def run_make(self, *args: str, target: str = "test") -> list[list[str]]:
        self.log.unlink(missing_ok=True)
        done = subprocess.run(
            ["make", "--no-print-directory", target, f"PY={self.stub}", *args],
            cwd=ROOT,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def test_a_list_of_paths_stays_a_list(self) -> None:
        self.assertEqual(self.run_make("TESTS=a  b/c.py"), [["factory/agent/run_tests.py", "a", "b/c.py"]])
        self.assertEqual(self.run_make("TESTS=a", "LOCAL=1"), [["factory/agent/run_tests.py", "--local", "a"]])

    def test_a_real_run_with_shell_syntax_runs_none_of_it(self) -> None:
        argv = self.run_make(f"TESTS=x; touch {self.tmp}/m1 $(shell touch {self.tmp}/m6)")
        self.assert_nothing_ran()
        self.assertEqual(
            argv,
            [["factory/agent/run_tests.py", "x;", "touch", f"{self.tmp}/m1", "$(shell", "touch", f"{self.tmp}/m6)"]],
        )

    def test_a_value_handed_over_in_the_environment_is_not_expanded_on_the_way(self) -> None:
        lane = f"$(shell touch {self.tmp}/m7)"
        argv = self.run_make(f"Q={self.evil}", f"PROJECT={lane}", target="decided")
        self.assert_nothing_ran()
        self.assertEqual(argv[0][:3], ["factory/agent/decisions_pick.py", "--project", lane])
        self.assertEqual(argv[0][argv[0].index("--question") + 1], self.evil)

    def test_a_value_set_in_the_callers_environment_is_not_expanded_either(self) -> None:
        lane = f"$(shell touch {self.tmp}/m8)"
        self.env = {**self.env, "Q": self.evil, "PROJECT": lane}
        argv = self.run_make(target="decided")
        self.assert_nothing_ran()
        self.assertFalse((self.tmp / "m8").exists())
        self.assertEqual(argv[0][:3], ["factory/agent/decisions_pick.py", "--project", lane])
        self.assertEqual(argv[0][argv[0].index("--question") + 1], self.evil)

    def test_land_checks_its_python_first_and_a_refusal_ends_it(self) -> None:
        check = ["factory/repo/repo_python.py", "check"]
        landing = ["-I", "factory/land/ship.py", "land", "--pr", "3"]
        self.assertEqual(self.run_make("PR=3", target="land"), [check, landing])
        refuse = "if 'check' in sys.argv:\n    sys.exit('repo python is old')\n"
        self.stub.write_text(f"#!{sys.executable}\n{STUB}{refuse}", encoding="utf-8")
        self.log.unlink()
        done = subprocess.run(
            ["make", "--no-print-directory", "land", f"PY={self.stub}", "PR=3"],
            cwd=ROOT,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertTrue(done.stderr.startswith("repo python is old\n"), done.stderr)
        self.assertEqual([json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()], [check])

    def test_no_tests_says_how_to_call_it(self) -> None:
        done = subprocess.run(
            ["make", "--no-print-directory", "test", f"PY={self.stub}", "TESTS= "],
            cwd=ROOT,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 2)
        self.assertIn("make test: set TESTS=", done.stderr)


class Static(Recipes):
    def test_static_reads_no_tests_value(self) -> None:
        # why: the TESTS=changed picker was removed (ci-trim L20, D1222-f722); any value leaves the recipe as it is
        plain = self.make_n("static", {})
        for value in ("changed", self.evil):
            self.assertEqual(plain, self.make_n("static", {"TESTS": value}))
        self.assert_nothing_ran()


if __name__ == "__main__":
    unittest.main()
