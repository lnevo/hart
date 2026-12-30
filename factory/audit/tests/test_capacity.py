from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import capacity  # noqa: E402

SCRIPT = Path(capacity.__file__)


def snap(cores: int = 8, load1: float = 0.0) -> capacity.Snapshot:
    return capacity.Snapshot(
        cores=cores,
        load1=load1,
        load5=load1,
        claude=0,
        max_agents=cores,
        heavy_slots=1,
        heavy_busy=0,
    )


class Slots(unittest.TestCase):
    def test_a_load_over_the_core_count_leaves_no_slot(self) -> None:
        busy = snap(load1=9.5)
        self.assertEqual((busy.free_agents, busy.free_heavy), (0, 0))


class HeavyLocks(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        env = {
            "HART_HEAVY_DIR": str(self.dir),
            "HART_HEAVY_SLOTS": "1",
            "HART_STEP_TIMINGS_LOG": "",
            "HART_HEAVY_MAX_LOAD_WAIT": "600",
        }
        self.enterContext(mock.patch.dict(os.environ, env))

    def test_a_held_slot_shows_busy_to_another_process(self) -> None:
        # why: with ps failing the probe skips the 2 s window that counts Claude's CPU, which no heavy go or hold uses
        ps = self.dir / "bin/ps"
        ps.parent.mkdir()
        ps.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        ps.chmod(0o755)
        path = mock.patch.dict(os.environ, {"PATH": f"{ps.parent}{os.pathsep}{os.environ['PATH']}"})
        with path, capacity.heavy_slot(self.dir, 1, say=lambda _: None):
            probe = subprocess.run(
                [sys.executable, str(SCRIPT), "--can", "heavy"],
                capture_output=True,
                text=True,
                env=os.environ | {"HART_CORES": "64", "HART_OPERATING_FLAG": __file__},
            )
        self.assertEqual(probe.returncode, capacity.EXIT_HOLD, probe.stdout)
        self.assertIn("heavy slot(s) taken", probe.stdout)
        self.assertEqual(capacity.heavy_busy(self.dir, 1), 0)

    def test_the_child_keeps_the_slot_if_the_wrapper_dies(self) -> None:
        # why: a held lock exits 1 with no traceback, so the suite's log shows no BlockingIOError
        probe = (
            "import fcntl,sys; f=open(sys.argv[1],'a+')\n"
            "try: fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB)\n"
            "except BlockingIOError: sys.exit(1)"
        )
        code = capacity.run_heavy(
            [sys.executable, "-c", probe, str(self.dir / "slot-0.lock")],
            say=lambda _: None,
            snap=lambda: snap(cores=64),
        )
        self.assertNotEqual(code, 0)


def box() -> capacity.Remote:
    return capacity.Remote("up", 2, 0, 8, "box.example")


class RemoteBox(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.flag = self.dir / "operating"
        env = {
            "WIN_RUN_LOCK": str(self.dir / "lock"),
            "WIN_RUN_SLOTS": "2",
            "HART_OPERATING_FLAG": str(self.flag),
            "HART_WIN_SSH": "u@box.example",
            "HART_WIN_SSH_PORT": "1234",
            "HART_WIN_CORES": "8",
        }
        self.enterContext(mock.patch.dict(os.environ, env))

    def hold(self, i: int, pid: int, since: float) -> None:
        folder = self.dir / f"lock.{i}"
        folder.mkdir()
        (folder / "owner").write_text(f"{pid} {int(since)} some-branch\n")

    def test_a_slot_held_by_a_live_run_is_busy_and_a_stale_one_is_not(self) -> None:
        now = 100_000.0
        self.hold(1, os.getpid(), now - 5000)
        self.hold(2, 999_999, now - capacity.REMOTE_STALE - 1)
        self.assertEqual(capacity.remote_busy(str(self.dir / "lock"), 2, now, alive=lambda p: p == os.getpid()), 1)

    def test_the_operating_flag_leaves_the_box_alone_without_probing(self) -> None:
        self.flag.write_text("by=owner\n")
        probed: list[str] = []

        def probe(host: str, port: int) -> bool:
            probed.append(host)
            return True

        flagged = capacity.remote_snapshot(probe=probe)
        self.assertEqual((flagged.state, flagged.free, probed), ("operating", 0, []))


class RemoteHeavy(unittest.TestCase):
    def setUp(self) -> None:
        self.lines: list[str] = []
        self.ran: list[list[str]] = []
        self.local: list[list[str]] = []

    def route(self, mac: capacity.Snapshot, remote: capacity.Remote, unsendable: str = "", code: int = 0) -> int:
        def run(argv: list[str]) -> int:
            self.ran.append(argv)
            return code

        def local(cmd: list[str]) -> int:
            self.local.append(cmd)
            return 7

        return capacity.run_heavy_or_remote(
            ["./factory/check.sh"],
            self.lines.append,
            capacity.HeavyProbes(lambda: mac, lambda: remote, lambda: unsendable),
            run=run,
            local=local,
        )

    def test_a_checkout_with_uncommitted_files_runs_on_the_mac_with_the_reason(self) -> None:
        self.assertEqual(self.route(snap(load1=9.0), box(), unsendable="uncommitted changes"), 7)
        self.assertEqual((self.ran, self.local), ([], [["./factory/check.sh"]]))
        self.assertIn("not sent to Windows: uncommitted changes; running on the Mac", self.lines[-1])

    def test_a_box_that_cannot_take_it_falls_back_to_the_mac(self) -> None:
        self.assertEqual(self.route(snap(load1=9.0), box(), code=capacity.EXIT_BOX_DOWN), 7)
        self.assertEqual(len(self.ran), 1)

    def test_sendable_means_a_commit_and_a_clean_tree_pushed_or_not(self) -> None:
        def git(answers: dict[str, tuple[int, str]]):
            return lambda *args: answers[args[0]]

        clean = {"rev-parse": (0, "abc123"), "status": (0, "")}
        self.assertEqual(capacity.not_sendable(git(clean)), "")
        self.assertIn("no commit", capacity.not_sendable(git(clean | {"rev-parse": (128, "")})))
        self.assertIn("uncommitted", capacity.not_sendable(git(clean | {"status": (0, " M a.py")})))
        self.assertIn("untracked", capacity.not_sendable(git(clean | {"status": (0, "?? tests/test_new.py")})))
        asked: list[tuple[str, ...]] = []

        def recording(*args: str) -> tuple[int, str]:
            asked.append(args)
            return clean[args[0]]

        capacity.not_sendable(recording)
        self.assertEqual(asked, [("rev-parse", "--verify", "HEAD"), ("status", "--porcelain")])


if __name__ == "__main__":
    unittest.main()
