from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline")
import panels_job as J  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
BUILD = "./jmri/build/schematic/build_panels.sh"


def quiet(fn: Any, *args: Any) -> tuple[Any, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        return fn(*args), out.getvalue()


class Command(unittest.TestCase):
    def test_panels_run_build_panels_in_a_heavy_slot(self) -> None:
        self.assertEqual(J.command([])[1:], ["factory/agent/capacity.py", "heavy", "--", BUILD])

    def test_a_check_may_go_to_the_windows_box_since_it_writes_nothing_back(self) -> None:
        self.assertEqual(
            J.command(["--check"])[1:], ["factory/agent/capacity.py", "heavy", "--remote-ok", "--", BUILD, "--check"]
        )

    def test_any_other_argument_is_refused(self) -> None:
        for args in (["--x"], ["deploy-layout"], ["--check", "--x"]):
            with self.subTest(args=args), self.assertRaises(J.JobError):
                J.command(args)
        self.assertEqual(J.main(["start", "--x"]), 2)
        self.assertEqual(J.main(["wait", "extra"]), 2)


class StartAndWait(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.logs = Path(tmp.name) / "jobs"
        self.root = Path(tmp.name) / "p-x"
        self.root.mkdir()
        self.spawned: list[dict[str, Any]] = []

    def spawn(self, argv: list[str], **kw: Any) -> SimpleNamespace:
        self.spawned.append({"argv": argv, **kw})
        return SimpleNamespace(pid=4242)

    def test_start_runs_the_job_detached_and_keyed_by_the_folder(self) -> None:
        code, out = quiet(J.start, ["--check"], self.logs, self.root, self.spawn)
        self.assertEqual(code, 0)
        call = self.spawned[0]
        self.assertEqual(call["argv"][2:], ["run", "--check"])
        self.assertEqual(call["env"][J.KEY_ENV], "panels-p-x")
        self.assertEqual((self.logs / "panels-p-x.pid").read_text(), "4242")
        self.assertIn("make panels-wait", out)

    def test_a_running_job_is_not_started_again_and_exits_3(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.pid").write_text("1")
        with mock.patch.object(J, "job_pid", return_value=1):
            code, out = quiet(J.start, [], self.logs, self.root, self.spawn)
        self.assertEqual(code, J.EXIT_ALREADY_RUNS)
        self.assertEqual((self.spawned, "already runs" in out), ([], True))

    def test_start_clears_the_last_result(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.result").write_text(json.dumps({"code": 1}))
        quiet(J.start, ["--check"], self.logs, self.root, self.spawn)
        self.assertFalse((self.logs / "panels-p-x.result").exists())

    def test_wait_prints_the_log_end_and_exits_with_the_job_code(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.log").write_text("step one\nstep two\n")
        (self.logs / "panels-p-x.result").write_text(json.dumps({"code": 3}))
        code, out = quiet(J.wait, self.logs, self.root, lambda _s: None)
        self.assertEqual((code, "step two" in out), (3, True))

    def test_wait_without_a_result_is_2(self) -> None:
        code, out = quiet(J.wait, self.logs, self.root, lambda _s: None)
        self.assertEqual((code, "no result" in out), (2, True))

    def test_a_background_run_writes_the_result_and_drops_the_pid(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.pid").write_text("1")
        with (
            mock.patch.dict(os.environ, {J.KEY_ENV: "panels-p-x"}),
            mock.patch.object(J, "command", return_value=[sys.executable, "-c", "raise SystemExit(3)"]),
        ):
            code, out = quiet(J.run, [], self.logs, self.root)
        self.assertEqual(code, 3)
        self.assertEqual(json.loads((self.logs / "panels-p-x.result").read_text())["code"], 3)
        self.assertFalse((self.logs / "panels-p-x.pid").exists())
        self.assertIn("ended with exit 3", out)


class Makefile(unittest.TestCase):
    def dry(self, *args: str) -> str:
        return subprocess.run(["make", "-n", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout

    def test_make_panels_runs_the_script_by_path(self) -> None:
        self.assertIn("factory/pipeline/panels_job.py start --check", self.dry("panels", "BG=1", "CHECK=1"))
        self.assertIn("factory/pipeline/panels_job.py run", self.dry("panels"))
        self.assertIn("factory/pipeline/panels_job.py wait", self.dry("panels-wait"))


if __name__ == "__main__":
    unittest.main()
