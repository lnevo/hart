"""factory/agent/bgjob.py, the background make ready and make panels (wiki/projects/process-reset.md, P-L23b)."""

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
    spec = importlib.util.spec_from_file_location("hart_bgjob", ROOT / "factory/agent/bgjob.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bgjob = load()


def quiet(fn: Any, *args: Any, **kw: Any) -> tuple[Any, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        return fn(*args, **kw), out.getvalue()


class Command(unittest.TestCase):
    def test_ready_takes_ready_options(self) -> None:
        argv = bgjob.command("ready", ["--escaped", "--title", "t", "--files", "a b", "--remote"])
        self.assertEqual(
            argv[1:], ["factory/agent/ready.py", "--escaped", "--title", "t", "--files", "a b", "--remote"]
        )

    def test_panels_runs_build_panels_in_a_heavy_slot(self) -> None:
        for args in ([], ["--full"]):
            argv = bgjob.command("panels", args)
            self.assertEqual(
                argv[1:], ["factory/agent/capacity.py", "heavy", "--", "./jmri/build/schematic/build_panels.sh", *args]
            )

    def test_panels_check_may_go_to_the_windows_box_since_it_writes_nothing_back(self) -> None:
        argv = bgjob.command("panels", ["--check"])
        self.assertEqual(
            argv[1:],
            [
                "factory/agent/capacity.py",
                "heavy",
                "--remote-ok",
                "--",
                "./jmri/build/schematic/build_panels.sh",
                "--check",
            ],
        )

    def test_unknown_job_or_option_is_refused(self) -> None:
        for job, args in (
            ("deploy", []),
            ("ready", ["--force"]),
            ("panels", ["--x"]),
            ("panels", ["deploy-layout"]),
            ("ready", ["--title", "t", "stray"]),
            ("ready", ["--remote=1"]),
        ):
            with self.subTest(job=job, args=args), self.assertRaises(bgjob.JobError):
                bgjob.command(job, args)

    def test_a_value_that_starts_with_a_dash_is_a_value(self) -> None:
        args = ["--escaped", "--body", "- fixed the guard", "--msg", "-- note", "--title=-x", "--remote"]
        self.assertEqual(bgjob.command("ready", args)[2:], args)

    def test_an_option_in_value_position_is_still_refused(self) -> None:
        for args in (["--title", "--force"], ["--body", "-x"], ["--title"], ["--body", "--eta"]):
            with self.subTest(args=args), self.assertRaises(bgjob.JobError):
                bgjob.command("ready", args)


READY = ROOT / "factory/agent/ready.py"


class ReadyOptions(unittest.TestCase):
    def test_background_ready_takes_every_ready_py_option(self) -> None:
        parser = bgjob.script_parser(READY)
        flags, valued = bgjob.parser_options(READY)
        for action in parser._actions:
            for name in (o for o in action.option_strings if o.startswith("--") and o != "--help"):
                with self.subTest(option=name):
                    args = [name] if action.nargs == 0 else [name, "1"]
                    self.assertEqual(bgjob.command("ready", args)[2:], args)
        self.assertIn("--eta", valued)
        self.assertIn("--escaped", flags)

    def test_eta_starts_and_reaches_ready_py(self) -> None:
        args = ["--escaped", "--title", "t", "--body", "b", "--topic", "p-l45", "--eta", "+30m"]
        spawned: list[list[str]] = []
        ran: list[list[str]] = []

        def spawn(argv: list[str], **_kw: Any) -> SimpleNamespace:
            spawned.append(argv)
            return SimpleNamespace(pid=1)

        def run(argv: list[str], **_kw: Any) -> SimpleNamespace:
            ran.append(argv)
            return SimpleNamespace(returncode=0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "p-l45"
            root.mkdir()
            code, _ = quiet(bgjob.start, "ready", args, Path(tmp) / "jobs", root, spawn)
        self.assertEqual(code, 0)
        self.assertEqual(spawned[0][2:4], ["run", "ready"])
        with mock.patch.dict(os.environ, {bgjob.KEY_ENV: ""}), mock.patch.object(bgjob.subprocess, "run", run):
            self.assertEqual(bgjob.main(spawned[0][2:]), 0)
        self.assertEqual(ran[0][1], "factory/agent/ready.py")
        bgjob.script_parser(READY)
        ready_py = sys.modules["hart_bgjob_ready"]
        seen: list[Any] = []

        def fake_ready(_repo: Path, request: Any, *_: Any) -> Any:
            seen.append(request)
            raise ready_py.ReadyError("stop here")

        with (
            tempfile.TemporaryDirectory() as logs,
            mock.patch.dict(os.environ, {"HART_QUIET_LOGS": logs, "HART_EVENTS_DIR": "off"}),
        ):
            with mock.patch.object(ready_py, "ready", fake_ready):
                self.assertEqual(quiet(ready_py.main, ran[0][2:])[0], 1)
        self.assertEqual((seen[0].eta, seen[0].topic, seen[0].title, seen[0].body), ("+30m", "p-l45", "t", "b"))

    def test_options_that_cannot_be_read_refuse_the_job(self) -> None:
        broken = bgjob.Job(["factory/agent/no_such_ready.py"], set(), set(), "factory/agent/no_such_ready.py")
        with mock.patch.dict(bgjob.JOBS, {"ready": broken}), self.assertRaises(bgjob.JobError):
            bgjob.command("ready", ["--title", "t"])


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
        code, out = quiet(bgjob.start, "ready", ["--title", "t"], self.logs, self.root, self.spawn)
        self.assertEqual(code, 0)
        call = self.spawned[0]
        self.assertEqual(call["argv"][2:], ["run", "ready", "--title", "t"])
        self.assertTrue(call["start_new_session"])
        self.assertEqual(call["env"][bgjob.KEY_ENV], "ready-p-x")
        self.assertEqual((self.logs / "ready-p-x.pid").read_text(), "4242")
        self.assertIn("make ready-wait", out)

    def test_start_refuses_an_option_before_spawning(self) -> None:
        with self.assertRaises(bgjob.JobError):
            bgjob.start("ready", ["--force"], self.logs, self.root, self.spawn)
        self.assertEqual(self.spawned, [])

    def test_a_running_job_is_not_started_again(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.pid").write_text("1")
        with mock.patch.object(bgjob, "job_pid", return_value=1):
            code, out = quiet(bgjob.start, "panels", [], self.logs, self.root, self.spawn)
        self.assertEqual(code, bgjob.EXIT_ALREADY_RUNS)
        self.assertNotEqual(code, 0)
        self.assertEqual(self.spawned, [])
        self.assertIn("already runs", out)

    def test_start_clears_the_last_result(self) -> None:
        self.logs.mkdir()
        (self.logs / "panels-p-x.result").write_text(json.dumps({"code": 1}))
        quiet(bgjob.start, "panels", ["--check"], self.logs, self.root, self.spawn)
        self.assertFalse((self.logs / "panels-p-x.result").exists())

    def test_wait_prints_the_log_and_exits_with_the_job_code(self) -> None:
        self.logs.mkdir()
        (self.logs / "ready-p-x.log").write_text("PR #9 https://x\nhead abc\n")
        (self.logs / "ready-p-x.result").write_text(json.dumps({"code": 3}))
        code, out = quiet(bgjob.wait, "ready", self.logs, self.root, lambda _s: None)
        self.assertEqual(code, 3)
        self.assertIn("PR #9", out)

    def test_wait_without_a_job_or_result_is_2(self) -> None:
        code, out = quiet(bgjob.wait, "panels", self.logs, self.root, lambda _s: None)
        self.assertEqual(code, 2)
        self.assertIn("no result", out)

    def test_wait_waits_while_the_job_runs(self) -> None:
        self.logs.mkdir()
        result = self.logs / "panels-p-x.result"
        slept: list[float] = []

        def sleep(s: float) -> None:
            slept.append(s)
            result.write_text(json.dumps({"code": 0}))

        with mock.patch.object(bgjob, "job_pid", side_effect=lambda *_a: None if result.exists() else 7):
            code, _ = quiet(bgjob.wait, "panels", self.logs, self.root, sleep)
        self.assertEqual((code, len(slept)), (0, 1))


class Run(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.logs = Path(self.tmp.name)
        self.use("import sys; sys.exit(3)")

    def use(self, code: str) -> None:
        patcher = mock.patch.dict(bgjob.JOBS, {"panels": bgjob.Job(["-c", code], {"--check"}, set())})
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
        with mock.patch.dict(os.environ, {bgjob.KEY_ENV: "panels-p-x"}):
            code, out = quiet(bgjob.run, "panels", [], self.logs, Path(self.tmp.name))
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
        bgjob.stop_group(proc, grace=0.3)
        self.assertEqual(proc.returncode, -signal.SIGKILL)

    def test_background_run_writes_the_result_and_drops_the_pid(self) -> None:
        (self.logs / "panels-p-x.pid").write_text("1")
        with mock.patch.dict(os.environ, {bgjob.KEY_ENV: "panels-p-x"}):
            code, out = quiet(bgjob.run, "panels", [], self.logs, Path(self.tmp.name))
        self.assertEqual(code, 3)
        self.assertEqual(json.loads((self.logs / "panels-p-x.result").read_text())["code"], 3)
        self.assertFalse((self.logs / "panels-p-x.pid").exists())
        self.assertIn("ended with exit 3", out)

    def test_foreground_run_writes_no_result(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != bgjob.KEY_ENV}
        with mock.patch.dict(os.environ, env, clear=True):
            code, _ = quiet(bgjob.run, "panels", [], self.logs, Path(self.tmp.name))
        self.assertEqual(code, 3)
        self.assertEqual(list(self.logs.iterdir()), [])


class Makefile(unittest.TestCase):
    def dry(self, *args: str) -> str:
        return subprocess.run(["make", "-n", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout

    def test_bg_runs_ready_and_panels_through_bgjob(self) -> None:
        self.assertIn("factory/agent/bgjob.py start ready --escaped", self.dry("ready", "BG=1", "TITLE=t"))
        self.assertIn("factory/agent/ready.py --escaped", self.dry("ready", "TITLE=t"))
        self.assertIn("factory/agent/bgjob.py start panels --check", self.dry("panels", "BG=1", "CHECK=1"))
        self.assertIn("factory/agent/bgjob.py run panels", self.dry("panels"))
        self.assertIn("factory/agent/bgjob.py wait ready", self.dry("ready-wait"))
        self.assertIn("factory/agent/bgjob.py wait panels", self.dry("panels-wait"))


if __name__ == "__main__":
    unittest.main()
