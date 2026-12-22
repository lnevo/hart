from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root

ROOT = root.REPO_ROOT


def load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


UE = load("hart_unit_env_test", "factory/ci/unit_env.py")
RT = load("hart_run_tests_unit_env_test", "factory/agent/run_tests.py")
DT = load("hart_data_tests_unit_env_test", "factory/ci/data_tests.py")

# why: main's push run had GITHUB_EVENT_NAME=push when #2005's test failed there
CI_VALUES = {name: "push" if name == "GITHUB_EVENT_NAME" else "x" for name in UE.CLEARED}
PROBE = f"""import os, unittest
class T(unittest.TestCase):
    def test_cleared(self):
        self.assertEqual([n for n in {list(UE.CLEARED)!r} if n in os.environ], [])
        self.assertEqual(os.environ.get("HART_KEPT"), "kept")
"""


def probe_root(tmp: str) -> Path:
    folder = Path(tmp) / "tests"
    folder.mkdir()
    (folder / "test_probe.py").write_text(PROBE)
    return Path(tmp)


class UnitEnv(unittest.TestCase):
    def test_github_event_variables_are_cleared(self) -> None:
        for name in (
            "GITHUB_EVENT_NAME",
            "GITHUB_ACTIONS",
            "GITHUB_EVENT_PATH",
            "GITHUB_REF",
            "GITHUB_HEAD_REF",
            "GITHUB_BASE_REF",
            "HART_PR_BODY",
            "HART_TABLES",
        ):
            self.assertIn(name, UE.CLEARED)

    def test_drops_the_cleared_and_keeps_the_rest(self) -> None:
        self.assertEqual(
            UE.unit_env({**CI_VALUES, "PATH": "/bin", "HART_KEPT": "kept"}),
            {
                "PATH": "/bin",
                "HART_KEPT": "kept",
                "HART_EVENTS_DIR": "off",
                "HART_WIN_SSH": "unit@x.invalid",
                "HART_STEP_TIMINGS_LOG": "",
            },
        )

    def test_prints_the_names_one_per_line(self) -> None:
        done = subprocess.run(
            [sys.executable, str(ROOT / "factory/ci/unit_env.py")], capture_output=True, text=True, check=True
        )
        self.assertEqual(tuple(done.stdout.split()), UE.CLEARED)


class Launchers(unittest.TestCase):
    def test_make_test_runs_a_test_without_them(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {**CI_VALUES, "HART_KEPT": "kept"}):
            here = probe_root(tmp)
            self.assertEqual(RT.run_here(["tests"], root=here), 0)

    def test_the_probe_fails_when_they_are_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {**CI_VALUES, "HART_KEPT": "kept"}):
            here = probe_root(tmp)
            done = subprocess.run(RT.unittest_argv("tests", root=here), cwd=here, capture_output=True, check=False)
            self.assertNotEqual(done.returncode, 0)

    def test_data_tests_runs_a_test_without_them(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {**CI_VALUES, "HART_KEPT": "kept"}):
            ok, out = DT.run_test("tests/test_probe.py", root=probe_root(tmp))
            self.assertTrue(ok, out)

    def test_check_sh_unit_jobs_run_without_them(self) -> None:
        text = (ROOT / "factory/check.sh").read_text()
        start = text.index("UNIT_UNSET=()")
        block = text[start : text.index("\n}\n", text.index("\nunit() {", start)) + 3]
        script = f'later() {{ shift; "$@"; }}\n{block}unit probe "{sys.executable}" -m unittest discover -s tests -p test_probe.py\n'
        with tempfile.TemporaryDirectory() as tmp:
            here = probe_root(tmp)
            (here / "factory/ci").mkdir(parents=True)
            (here / "factory/ci/unit_env.py").write_text((ROOT / "factory/ci/unit_env.py").read_text())
            (here / "factory/ci/unit_env.sh").write_text((ROOT / "factory/ci/unit_env.sh").read_text())
            done = subprocess.run(
                ["bash", "-c", script],
                cwd=here,
                # why: the block reads check.sh's PY, set above it; make exports one, a bare run (make remote) does not
                env={**os.environ, **CI_VALUES, "HART_KEPT": "kept", "PY": sys.executable},
                capture_output=True,
                text=True,
                check=False,
            )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_every_check_sh_unittest_goes_through_unit(self) -> None:
        lines = [ln.strip() for ln in (ROOT / "factory/check.sh").read_text().splitlines() if "-m unittest" in ln]
        self.assertTrue(lines)
        for line in lines:
            self.assertRegex(line, r"(?:^|; then |\|\| )unit ", line)  # why: unit_folder's calls are guarded

    def test_docs_checks_clears_them_before_its_unit_tests(self) -> None:
        text = (ROOT / "factory/ci/docs_checks.sh").read_text()
        self.assertLess(text.index('unset "$v"'), text.index('run_lines "$units"'))
        self.assertLess(text.index('run_lines "$kept"'), text.index('unset "$v"'))

    def test_random_order_suites_run_without_them(self) -> None:
        RO = load("hart_random_order_unit_env_test", "factory/ci/random_order.py")
        seen: dict[str, Any] = {}

        def fake_run(argv: list[str], **kw: Any) -> Any:
            seen.update(kw["env"])
            return subprocess.CompletedProcess(argv, 0, "", None)

        with (
            mock.patch.dict(os.environ, {**CI_VALUES, "HART_KEPT": "kept"}),
            mock.patch.object(RO.subprocess, "run", fake_run),
        ):
            RO.run_suite("factory/ci/tests", 1, None)
        self.assertEqual([n for n in UE.CLEARED if n in seen], [])
        self.assertEqual(seen.get("HART_KEPT"), "kept")


class OuterRunSelection(unittest.TestCase):
    def test_check_only_of_the_outer_run_never_reaches_a_unit_job(self) -> None:
        # why: F16c: a unit test that runs check.sh must see its own CHECK_ONLY, not the outer run's
        env = UE.unit_env({"CHECK_ONLY": "^(unit-|panels-)", "HART_KEPT": "kept"})
        self.assertNotIn("CHECK_ONLY", env)
        self.assertEqual("kept", env["HART_KEPT"])


# why: tests that ran ready.main() wrote fake "ready" rows into the real ~/.cache/hart/events (2026-12-14)
LOGGER = f"""import sys, unittest
sys.path.insert(0, {str(ROOT / "factory/agent")!r})
import events
class T(unittest.TestCase):
    def test_logs(self):
        events.append("ready", "probe")
"""


def logged(folder: Path) -> list[Path]:
    return sorted(folder.rglob("*.jsonl")) if folder.is_dir() else []


# why: a unit test that appends an event through a real runner writes nothing to HOME's event log, unless the caller
# why: set HART_EVENTS_DIR to a folder of its own, which then gets the event
class EventLogOff(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "tests").mkdir()
        (self.root / "tests/test_logger.py").write_text(LOGGER)
        self.home = self.root / "home"
        self.home.mkdir()
        self.real_log = self.home / ".cache/hart/events"
        self.mine = self.root / "mine"

    def env(self, given: str | None) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k != "HART_EVENTS_DIR"} | {"HOME": str(self.home)}
        return env | ({"HART_EVENTS_DIR": given} if given is not None else {})

    def check(self, given: str | None, run: Any) -> None:
        for folder in (self.real_log, self.mine):
            shutil.rmtree(folder, ignore_errors=True)
        with mock.patch.dict(os.environ, self.env(given), clear=True):
            run()
        self.assertEqual(logged(self.real_log), [])
        self.assertEqual(len(logged(self.mine)), 1 if given == str(self.mine) else 0)

    def test_unit_env_sets_off_unless_the_caller_set_a_value(self) -> None:
        self.assertEqual(UE.unit_env({})["HART_EVENTS_DIR"], "off")
        self.assertEqual(UE.unit_env({"HART_EVENTS_DIR": ""})["HART_EVENTS_DIR"], "off")
        self.assertEqual(UE.unit_env({"HART_EVENTS_DIR": "/x"})["HART_EVENTS_DIR"], "/x")

    def test_unit_env_replaces_an_exported_win_ssh(self) -> None:
        self.assertEqual(UE.unit_env({})["HART_WIN_SSH"], "unit@x.invalid")
        self.assertEqual(UE.unit_env({"HART_WIN_SSH": "me@real.host"})["HART_WIN_SSH"], "unit@x.invalid")

    def test_forced_prints_name_value_lines(self) -> None:
        script = str(ROOT / "factory/ci/unit_env.py")
        done = subprocess.run([sys.executable, script, "--forced"], capture_output=True, text=True, check=True)
        self.assertEqual(done.stdout.split(), ["HART_WIN_SSH=unit@x.invalid", "HART_STEP_TIMINGS_LOG="])

    def test_defaults_prints_name_value_lines(self) -> None:
        script = str(ROOT / "factory/ci/unit_env.py")
        done = subprocess.run([sys.executable, script, "--defaults"], capture_output=True, text=True, check=True)
        self.assertEqual(done.stdout.split(), ["HART_EVENTS_DIR=off"])
        bad = subprocess.run([sys.executable, script, "--other"], capture_output=True, text=True, check=False)
        self.assertEqual(bad.returncode, 2)

    def test_make_test(self) -> None:
        for given in (None, "", str(self.mine)):
            with self.subTest(given=given):
                self.check(given, lambda: self.assertEqual(RT.run_here(["tests"], root=self.root), 0))

    def test_data_tests(self) -> None:
        for given in (None, str(self.mine)):
            with self.subTest(given=given):
                self.check(given, lambda: self.assertTrue(*DT.run_test("tests/test_logger.py", root=self.root)))

    def test_check_sh_unit_jobs(self) -> None:
        text = (ROOT / "factory/check.sh").read_text()
        start = text.index("UNIT_UNSET=()")
        block = text[start : text.index("\n}\n", text.index("\nunit() {", start)) + 3]
        script = f'later() {{ shift; "$@"; }}\n{block}unit probe "{sys.executable}" -m unittest discover -s tests -p test_logger.py\n'
        (self.root / "factory/ci").mkdir(parents=True)
        (self.root / "factory/ci/unit_env.py").write_text((ROOT / "factory/ci/unit_env.py").read_text())
        (self.root / "factory/ci/unit_env.sh").write_text((ROOT / "factory/ci/unit_env.sh").read_text())

        def run() -> None:
            env = {**os.environ, "PY": sys.executable}
            done = subprocess.run(
                ["bash", "-c", script], cwd=self.root, env=env, capture_output=True, text=True, check=False
            )
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

        for given in (None, "", str(self.mine)):
            with self.subTest(given=given):
                self.check(given, run)

    def test_check_sh_stops_when_defaults_fail(self) -> None:
        text = (ROOT / "factory/check.sh").read_text()
        start = text.index("UNIT_UNSET=()")
        block = text[start : text.index("\nunit() {", start)]
        (self.root / "factory/ci").mkdir(parents=True)
        (self.root / "factory/ci/unit_env.sh").write_text((ROOT / "factory/ci/unit_env.sh").read_text())
        for body in (
            "import sys; sys.exit(1)",
            "print('GITHUB_REF')",
            "print('A B=1') if '--defaults' in sys.argv else print('X')",
            "print('HART_EVENTS_DIR=off') if '--defaults' in sys.argv else print('HART_WIN_SSH=unit@x.invalid\\nbad line') if '--forced' in sys.argv else print('X')",
            "print('HART_EVENTS_DIR=off') if '--defaults' in sys.argv else print('A B=1') if '--forced' in sys.argv else print('X')",
        ):
            with self.subTest(body=body):
                (self.root / "factory/ci/unit_env.py").write_text(f"import sys\n{body}\n")
                done = subprocess.run(
                    ["bash", "-c", block + "\necho reached\n"],
                    cwd=self.root,
                    env={**os.environ, "PY": sys.executable},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertNotIn("reached", done.stdout)

    def test_docs_checks_unit_tests(self) -> None:
        text = (ROOT / "factory/ci/docs_checks.sh").read_text()
        start = text.index("# and with the NAME=value lines")
        block = text[start : text.index('run_lines "$units"', start)]
        self.assertLess(text.index('unit_env_load "docs check"'), start)
        script = f'unit_defaults=HART_EVENTS_DIR=off\nunit_forced=HART_WIN_SSH=unit@x.invalid\n{block}"{sys.executable}" -m unittest discover -s tests -p test_logger.py\n'

        def run() -> None:
            done = subprocess.run(["bash", "-c", script], cwd=self.root, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

        for given in (None, "", str(self.mine)):
            with self.subTest(given=given):
                self.check(given, run)

    def test_random_order(self) -> None:
        RO = load("hart_random_order_events_test", "factory/ci/random_order.py")
        seen: dict[str, Any] = {}

        def fake_run(argv: list[str], **kw: Any) -> Any:
            seen.update(kw["env"])
            return subprocess.CompletedProcess(argv, 0, "", None)

        for given, want in ((None, "off"), (str(self.mine), str(self.mine))):
            seen.clear()
            with (
                mock.patch.dict(os.environ, self.env(given), clear=True),
                mock.patch.object(RO.subprocess, "run", fake_run),
            ):
                RO.run_suite("factory/ci/tests", 1, None)
            self.assertEqual(seen.get("HART_EVENTS_DIR"), want)


# why: check.sh's unit tests wrote fake ready and review rows into the real step-timings log (2026-12-22, timings T1)
STEP_LOGGER = f"""import os, subprocess, sys, unittest
sys.path.insert(0, {str(ROOT / "factory/agent")!r})
import run_progress
class T(unittest.TestCase):
    def test_logs(self):
        run_progress.record("ready", "probe", 1, "ok")
        run_progress.record("review", "start", 0, "ok")
        sh = 'source {ROOT / "factory/pipeline/step_timings.sh"}; step_timings_open . check; step_timing check probe 1 ok warm'
        subprocess.run(["bash", "-c", sh], check=True)
        self.assertIsNone(run_progress.store())  # why: never the default, the real log in the shared cache
"""


# why: a unit test run through a real runner writes no step-timings row: not to the shared cache's log and not to a log
# why: the calling shell named in HART_STEP_TIMINGS_LOG (standing in for the real one here)
class StepTimingsOff(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "tests").mkdir()
        (self.root / "tests/test_step_logger.py").write_text(STEP_LOGGER)
        self.real_log = self.root / "real-step-timings.tsv"

    def check(self, run: Any) -> None:
        self.real_log.write_text("")
        with mock.patch.dict(os.environ, {"HART_STEP_TIMINGS_LOG": str(self.real_log)}):
            run()
        self.assertEqual(self.real_log.read_text(), "")

    def test_unit_env_empties_an_exported_log(self) -> None:
        self.assertEqual(UE.unit_env({})["HART_STEP_TIMINGS_LOG"], "")
        self.assertEqual(UE.unit_env({"HART_STEP_TIMINGS_LOG": "/x/step-timings.tsv"})["HART_STEP_TIMINGS_LOG"], "")

    def test_the_probe_writes_the_log_without_unit_env(self) -> None:
        # why: shows the probe catches a leak: run bare, its three rows land in the log the shell named and it fails
        env = {**os.environ, "HART_STEP_TIMINGS_LOG": str(self.real_log)}
        argv = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", "test_step_logger.py"]
        done = subprocess.run(argv, cwd=self.root, env=env, capture_output=True, text=True, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(
            [row.split("\t")[1] for row in self.real_log.read_text().splitlines()], ["ready", "review", "check"]
        )

    def test_make_test(self) -> None:
        self.check(lambda: self.assertEqual(RT.run_here(["tests"], root=self.root), 0))

    def test_check_sh_unit_jobs(self) -> None:
        text = (ROOT / "factory/check.sh").read_text()
        start = text.index("UNIT_UNSET=()")
        block = text[start : text.index("\n}\n", text.index("\nunit() {", start)) + 3]
        script = f'later() {{ shift; "$@"; }}\n{block}unit probe "{sys.executable}" -m unittest discover -s tests -p test_step_logger.py\n'
        (self.root / "factory/ci").mkdir(parents=True)
        for name in ("unit_env.py", "unit_env.sh"):
            (self.root / "factory/ci" / name).write_text((ROOT / "factory/ci" / name).read_text())

        def run() -> None:
            env = {**os.environ, "PY": sys.executable}
            done = subprocess.run(
                ["bash", "-c", script], cwd=self.root, env=env, capture_output=True, text=True, check=False
            )
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

        self.check(run)

    def test_docs_checks_unit_tests(self) -> None:
        text = (ROOT / "factory/ci/docs_checks.sh").read_text()
        start = text.index("# and with the NAME=value lines")
        block = text[start : text.index('run_lines "$units"', start)]
        forced = subprocess.run(
            [sys.executable, str(ROOT / "factory/ci/unit_env.py"), "--forced"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        script = f'unit_defaults=HART_EVENTS_DIR=off\nunit_forced="{forced.strip()}"\n{block}"{sys.executable}" -m unittest discover -s tests -p test_step_logger.py\n'

        def run() -> None:
            done = subprocess.run(["bash", "-c", script], cwd=self.root, capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

        self.check(run)

    def test_random_order(self) -> None:
        RO = load("hart_random_order_step_timings_test", "factory/ci/random_order.py")
        seen: dict[str, Any] = {}

        def fake_run(argv: list[str], **kw: Any) -> Any:
            seen.update(kw["env"])
            return subprocess.CompletedProcess(argv, 0, "", None)

        with (
            mock.patch.dict(os.environ, {"HART_STEP_TIMINGS_LOG": str(self.real_log)}),
            mock.patch.object(RO.subprocess, "run", fake_run),
        ):
            RO.run_suite("factory/ci/tests", 1, None)
        self.assertEqual(seen.get("HART_STEP_TIMINGS_LOG"), "")


if __name__ == "__main__":
    unittest.main()
