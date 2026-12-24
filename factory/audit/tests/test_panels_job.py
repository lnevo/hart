"""factory/repo/panels_job.py, the background make panels (wiki/projects/process-reset.md, P-L23b)."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("hart_panels_job", ROOT / "factory/repo/panels_job.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pj = load()
BUILD = ["factory/agent/capacity.py", "heavy", "--", "./jmri/build/schematic/build_panels.sh"]


def quiet(fn: Any, *args: Any, **kw: Any) -> tuple[Any, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        return fn(*args, **kw), out.getvalue()


class Command(unittest.TestCase):
    def test_panels_runs_build_panels_in_a_heavy_slot(self) -> None:
        self.assertEqual(pj.command([])[1:], BUILD)

    def test_check_may_go_to_the_windows_box_since_it_writes_nothing_back(self) -> None:
        self.assertEqual(pj.command(["--check"])[1:], [BUILD[0], "heavy", "--remote-ok", *BUILD[2:], "--check"])

    def test_an_unknown_option_or_a_word_is_refused(self) -> None:
        for args in (["--x"], ["deploy-layout"], ["--check", "--x"]):
            with self.subTest(args), self.assertRaises(pj.JobError):
                pj.command(args)

    def test_the_command_is_what_bgjob_built_for_the_panels_job(self) -> None:
        spec = importlib.util.spec_from_file_location("hart_bgjob_old", ROOT / "factory/agent/bgjob.py")
        assert spec and spec.loader
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        for args in ([], ["--check"]):
            self.assertEqual(pj.command(args), old.command("panels", args))


class StartAndWait(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.logs = Path(self.tmp.name) / "jobs"
        self.root = Path(self.tmp.name) / "p-x"
        self.root.mkdir()
        self.spawned: list[dict[str, Any]] = []

    def spawn(self, argv: list[str], **kw: Any) -> SimpleNamespace:
        self.spawned.append({"argv": argv, **kw})
        return SimpleNamespace(pid=4242)

    def test_start_runs_the_job_detached_and_keyed_by_the_folder(self) -> None:
        code, out = quiet(pj.start, ["--check"], self.logs, self.root, self.spawn)
        self.assertEqual(code, 0)
        call = self.spawned[0]
        self.assertEqual(call["argv"][2:], ["run", "--check"])
        self.assertTrue(call["start_new_session"])
        self.assertEqual(call["env"][pj.KEY_ENV], "panels-p-x")
        self.assertEqual((self.logs / "panels-p-x.pid").read_text(), "4242")
        self.assertIn("make panels-wait", out)

    def test_start_refuses_an_option_before_spawning(self) -> None:
        with self.assertRaises(pj.JobError):
            pj.start(["--force"], self.logs, self.root, self.spawn)
        self.assertEqual(self.spawned, [])

    def test_a_running_job_is_not_started_again(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.pid").write_text("1")
        with mock.patch.object(pj, "job_pid", return_value=1):
            code, out = quiet(pj.start, [], self.logs, self.root, self.spawn)
        self.assertEqual(code, pj.EXIT_ALREADY_RUNS)
        self.assertEqual(self.spawned, [])
        self.assertIn("already runs", out)

    def test_start_clears_the_last_result(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.result").write_text(json.dumps({"code": 1}))
        quiet(pj.start, ["--check"], self.logs, self.root, self.spawn)
        self.assertFalse((self.logs / "panels-p-x.result").exists())

    def test_wait_prints_the_log_and_exits_with_the_job_code(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.log").write_text("panel line\n")
        (self.logs / "panels-p-x.result").write_text(json.dumps({"code": 3}))
        code, out = quiet(pj.wait, self.logs, self.root, lambda _s: None)
        self.assertEqual(code, 3)
        self.assertIn("panel line", out)

    def test_wait_without_a_result_is_2(self) -> None:
        code, out = quiet(pj.wait, self.logs, self.root, lambda _s: None)
        self.assertEqual(code, 2)
        self.assertIn("no result", out)

    def test_wait_waits_while_the_job_runs(self) -> None:
        self.logs.mkdir()
        result = self.logs / "panels-p-x.result"
        slept: list[float] = []

        def sleep(s: float) -> None:
            slept.append(s)
            result.write_text(json.dumps({"code": 0}))

        with mock.patch.object(pj, "job_pid", side_effect=lambda *_a: None if result.exists() else 7):
            code, _ = quiet(pj.wait, self.logs, self.root, sleep)
        self.assertEqual((code, len(slept)), (0, 1))

    def test_a_result_written_by_bgjob_is_read_the_same(self) -> None:
        # why: a make panels BG=1 started before this change is waited for by the new script
        self.logs.mkdir()
        (self.logs / "panels-p-x.result").write_text(json.dumps({"code": 0, "at": 1.0}))
        self.assertEqual(quiet(pj.wait, self.logs, self.root, lambda _s: None)[0], 0)


class Run(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.logs = Path(self.tmp.name)
        self.use("import sys; sys.exit(3)")

    def use(self, code: str) -> None:
        patcher = mock.patch.object(pj, "SCRIPT", ["-c", code])
        patcher.start()
        self.addCleanup(patcher.stop)

    def alive(self, pid: int) -> bool:
        state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        return bool(state) and not state.startswith("Z")

    def test_a_stop_ends_the_whole_job_before_the_result_is_written(self) -> None:
        grandchild = Path(self.tmp.name) / "grandchild.pid"
        self.use(
            "import subprocess, sys, time\n"
            "p = subprocess.Popen(['sleep', '60'])\n"
            f"open({str(grandchild)!r}, 'w').write(str(p.pid))\n"
            "time.sleep(60)\n"
        )
        (self.logs / "panels-p-x.pid").write_text("1")

        def send_term() -> None:
            deadline = time.monotonic() + 20
            while not grandchild.exists() and time.monotonic() < deadline:
                time.sleep(0.05)
            os.kill(os.getpid(), signal.SIGTERM)

        saved = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
        self.addCleanup(lambda: [signal.signal(s, h) for s, h in saved.items()])
        threading.Thread(target=send_term, daemon=True).start()
        with mock.patch.dict(os.environ, {pj.KEY_ENV: "panels-p-x"}):
            code, out = quiet(pj.run, [], self.logs, Path(self.tmp.name))
        pid = int(grandchild.read_text())
        deadline = time.monotonic() + 5
        while self.alive(pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        self.assertFalse(self.alive(pid), "the job's grandchild outlived the stop")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads((self.logs / "panels-p-x.result").read_text())["code"], 1)
        self.assertFalse((self.logs / "panels-p-x.pid").exists())
        self.assertIn("stopped by signal SIGTERM", out)

    def test_stop_group_kills_a_job_that_ignores_sigterm(self) -> None:
        ready = Path(self.tmp.name) / "ready"
        code = (
            "import signal, time\n"
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            f"open({str(ready)!r}, 'w').close()\n"
            "time.sleep(60)\n"
        )
        proc = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        deadline = time.monotonic() + 20
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        pj.stop_group(proc, grace=0.3)
        self.assertEqual(proc.returncode, -signal.SIGKILL)

    def test_background_run_writes_the_result_and_drops_the_pid(self) -> None:
        (self.logs / "panels-p-x.pid").write_text("1")
        with mock.patch.dict(os.environ, {pj.KEY_ENV: "panels-p-x"}):
            code, out = quiet(pj.run, [], self.logs, Path(self.tmp.name))
        self.assertEqual(code, 3)
        self.assertEqual(json.loads((self.logs / "panels-p-x.result").read_text())["code"], 3)
        self.assertFalse((self.logs / "panels-p-x.pid").exists())
        self.assertIn("ended with exit 3", out)

    def test_foreground_run_writes_no_result(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != pj.KEY_ENV}
        with mock.patch.dict(os.environ, env, clear=True):
            code, _ = quiet(pj.run, [], self.logs, Path(self.tmp.name))
        self.assertEqual(code, 3)
        self.assertEqual(list(self.logs.glob("*.result")), [])

    def test_main_refuses_an_unknown_action_and_a_bad_option(self) -> None:
        self.assertEqual(quiet(pj.main, ["stop"])[0], 2)
        self.assertEqual(quiet(pj.main, ["start", "--x"])[0], 2)
        self.assertEqual(quiet(pj.main, ["wait", "extra"])[0], 2)


if __name__ == "__main__":
    unittest.main()
