from __future__ import annotations

import importlib.util
import os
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
GP = load("hart_github_parity_unit_env_test", "factory/ci/github_parity.py")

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
            UE.unit_env({**CI_VALUES, "PATH": "/bin", "HART_KEPT": "kept"}), {"PATH": "/bin", "HART_KEPT": "kept"}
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

    def test_github_parity_env_drops_them(self) -> None:
        env = GP.github_env({**CI_VALUES, "HART_KEPT": "kept"}, "UTC")
        self.assertEqual(env, {"HART_KEPT": "kept", "TZ": "UTC"})

    def test_check_sh_unit_jobs_run_without_them(self) -> None:
        text = (ROOT / "factory/check.sh").read_text()
        start = text.index("UNIT_UNSET=()")
        block = text[start : text.index("\n}\n", text.index("\nunit() {", start)) + 3]
        script = f'later() {{ shift; "$@"; }}\n{block}unit probe "{sys.executable}" -m unittest discover -s tests -p test_probe.py\n'
        with tempfile.TemporaryDirectory() as tmp:
            here = probe_root(tmp)
            (here / "factory/ci").mkdir(parents=True)
            (here / "factory/ci/unit_env.py").write_text((ROOT / "factory/ci/unit_env.py").read_text())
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
            self.assertTrue(line.startswith("unit "), line)

    def test_docs_checks_clears_them_before_its_unit_tests(self) -> None:
        text = (ROOT / "factory/ci/docs_checks.sh").read_text()
        self.assertLess(text.index('unset "$v"'), text.index('run_lines "$units"'))
        self.assertLess(text.index('run_lines "$lines"'), text.index('unset "$v"'))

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


if __name__ == "__main__":
    unittest.main()
