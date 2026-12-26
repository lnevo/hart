from __future__ import annotations

import contextlib
import dataclasses
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import capacity  # noqa: E402

SCRIPT = Path(capacity.__file__)


def snap(
    cores: int = 8, load1: float = 0.0, claude: int = 0, max_agents: int | None = None, slots: int = 1, busy: int = 0
) -> capacity.Snapshot:
    return capacity.Snapshot(
        cores=cores,
        load1=load1,
        load5=load1,
        claude=claude,
        max_agents=cores if max_agents is None else max_agents,
        heavy_slots=slots,
        heavy_busy=busy,
    )


class Slots(unittest.TestCase):
    def test_an_idle_mac_takes_twice_as_many_read_only_agents_as_editing_ones(self) -> None:
        self.assertEqual((snap(load1=2.0).free_light, snap(load1=2.0).free_edit), (8, 6))

    def test_more_cores_raise_every_limit_with_no_rule_edit(self) -> None:
        small, big = snap(cores=8, load1=4.0), snap(cores=16, load1=4.0)
        self.assertGreater(big.free_edit, small.free_edit)
        self.assertGreater(big.free_heavy + 1, small.free_heavy)

    def test_the_agent_ceiling_caps_slots_even_with_idle_cores(self) -> None:
        self.assertEqual(snap(cores=32, claude=8, max_agents=8).free_light, 0)

    def test_a_load_over_the_core_count_leaves_no_slot(self) -> None:
        busy = snap(load1=9.5)
        self.assertEqual((busy.free_light, busy.free_edit, busy.free_heavy), (0, 0, 0))

    def test_a_heavy_job_needs_a_free_lock_and_no_overload_and_the_load_is_not_a_share(self) -> None:
        self.assertEqual(snap(load1=7.0).free_heavy, 1)
        self.assertEqual(snap(load1=8.0).free_heavy, 1)
        self.assertEqual(snap(load1=9.0).free_heavy, 0)
        self.assertEqual(snap(load1=0.0, busy=1).free_heavy, 0)

    def test_own_heavy_jobs_count_by_their_declared_cores(self) -> None:
        two_golden = dataclasses.replace(snap(load1=6.0), golden_busy=2)
        self.assertEqual((two_golden.own_cores, two_golden.free_heavy, two_golden.busy), (2, 1, False))
        self.assertEqual(dataclasses.replace(snap(load1=6.0, busy=1), golden_busy=1).own_cores, 5)
        wide = dataclasses.replace(snap(slots=3, busy=2), golden_busy=1)
        self.assertEqual(wide.free_heavy, 0, "4 + 4 + 1 cores held: one more heavy job would pass 8")
        self.assertIn("hold 9 of 8 cores", wide.can("heavy")[1])
        self.assertEqual(snap(cores=2).free_heavy, 1)  # why: a Mac smaller than the job still runs one

    def test_golden_slots_follow_their_two_locks_and_the_overload_guard(self) -> None:
        self.assertEqual(snap().free_golden, 2)
        self.assertEqual(dataclasses.replace(snap(), golden_busy=1).free_golden, 1)
        self.assertEqual(dataclasses.replace(snap(), golden_busy=2).free_golden, 0)
        self.assertEqual(snap(load1=9.0).free_golden, 0)
        self.assertIn("golden 0/2 busy (0 cores held)", snap().describe())

    def test_a_hold_names_its_reason(self) -> None:
        self.assertIn("heavy slot(s) taken", snap(busy=1).can("heavy")[1])
        self.assertIn("ceiling", snap(claude=8).can("light")[1])
        self.assertIn("load leaves", snap(load1=8.0).can("edit")[1])
        self.assertTrue(snap().can("edit")[0])


class Counting(unittest.TestCase):
    def test_the_caller_and_its_ancestors_are_not_counted(self) -> None:
        ps = "100 1 claude\n200 100 python3\n500 100 claude\n600 1 /usr/local/bin/claude\n"
        self.assertEqual(capacity.count_claude(ps, 200), 2)


class HeavyLocks(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(
            os.environ,
            {
                "HART_HEAVY_DIR": str(self.dir),
                "HART_HEAVY_SLOTS": "1",
                "HART_STEP_TIMINGS_LOG": "",
                "HART_HEAVY_MAX_LOAD_WAIT": "600",
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_a_held_slot_shows_busy_to_another_process(self) -> None:
        with capacity.heavy_slot(self.dir, 1, say=lambda _: None):
            probe = subprocess.run(
                [sys.executable, str(SCRIPT), "--can", "heavy"],
                capture_output=True,
                text=True,
                env=os.environ | {"HART_CORES": "64", "HART_OPERATING_FLAG": __file__},
            )
        self.assertEqual(probe.returncode, capacity.EXIT_HOLD, probe.stdout)
        self.assertIn("heavy slot(s) taken", probe.stdout)
        self.assertEqual(capacity.heavy_busy(self.dir, 1), 0)

    def test_run_heavy_returns_the_command_exit_code_and_frees_the_slot(self) -> None:
        free = lambda: snap(cores=64)  # noqa: E731
        code = capacity.run_heavy([sys.executable, "-c", "raise SystemExit(3)"], say=lambda _: None, snap=free)
        self.assertEqual(code, 3)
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

    def test_run_heavy_runs_anyway_after_the_load_wait(self) -> None:
        lines: list[str] = []
        with mock.patch.dict(os.environ, {"HART_HEAVY_MAX_LOAD_WAIT": "30"}):
            code = capacity.run_heavy(
                [sys.executable, "-c", "pass"], say=lines.append, sleep=lambda _: None, snap=lambda: snap(load1=9.0)
            )
        self.assertEqual(code, 0)
        self.assertTrue(any("running anyway" in line for line in lines), lines)

    def test_a_load_under_the_cores_runs_at_once(self) -> None:
        slept: list[float] = []
        with mock.patch.object(capacity.timing_rows, "record") as record:
            code = capacity.run_heavy(
                [sys.executable, "-c", "pass"], say=lambda _: None, sleep=slept.append, snap=lambda: snap(load1=7.0)
            )
        self.assertEqual((code, slept), (0, []))
        self.assertNotIn("heavy-load", [c.args[1] for c in record.call_args_list], "no load row for no wait")

    def test_no_slot_is_held_while_the_load_wait_runs(self) -> None:
        loads = iter([9.0, 9.0, 3.0])
        held: list[int] = []

        def sleep(_seconds: float) -> None:
            held.append(capacity.heavy_busy(self.dir, 1))

        code = capacity.run_heavy(
            [sys.executable, "-c", "pass"], say=lambda _: None, sleep=sleep, snap=lambda: snap(load1=next(loads))
        )
        self.assertEqual((code, held), (0, [0, 0]))

    def test_two_golden_builds_run_at_once_and_never_wait_for_the_load(self) -> None:
        def no_snap() -> capacity.Snapshot:
            raise AssertionError("a golden build read the load")

        probe = (
            "import fcntl,sys; f=open(sys.argv[1],'a+')\n"
            "try: fcntl.flock(f, fcntl.LOCK_EX|fcntl.LOCK_NB)\n"
            "except BlockingIOError: sys.exit(0)\n"
            "sys.exit(9)"
        )
        golden = self.dir / capacity.GOLDEN_DIR
        with capacity.heavy_slot(golden, capacity.GOLDEN_SLOTS, say=lambda _: None):
            self.assertEqual(capacity.heavy_busy(golden, capacity.GOLDEN_SLOTS), 1)
            code = capacity.run_heavy(
                [sys.executable, "-c", probe, str(golden / "slot-1.lock")],
                say=lambda _: None,
                sleep=lambda _: self.fail("the second golden build waited"),
                snap=no_snap,
                pool="golden",
            )
        self.assertEqual(code, 0, "the second build ran holding the second golden lock")
        self.assertEqual(capacity.heavy_busy(self.dir, 1), 0, "the heavy pool's lock was not taken")

    def test_the_snapshot_counts_held_golden_locks(self) -> None:
        with (
            mock.patch.dict(os.environ, {"HART_CORES": "8"}),
            capacity.heavy_slot(self.dir / capacity.GOLDEN_DIR, capacity.GOLDEN_SLOTS, say=lambda _: None),
        ):
            got = capacity.snapshot(load=lambda: (1.0, 1.0, 1.0), claude=lambda: capacity.claude_busy.ClaudeCount(0, 0))
        self.assertEqual((got.golden_busy, got.heavy_busy, got.own_cores), (1, 0, 1))


def box(state: str = "up", slots: int = 2, busy: int = 0, cores: int = 8) -> capacity.Remote:
    return capacity.Remote(state, slots, busy, cores, "box.example")  # type: ignore[arg-type]


class RemoteBox(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.flag = self.dir / "operating"
        self.env = mock.patch.dict(
            os.environ,
            {
                "WIN_RUN_LOCK": str(self.dir / "lock"),
                "WIN_RUN_SLOTS": "2",
                "HART_OPERATING_FLAG": str(self.flag),
                "HART_WIN_SSH": "u@box.example",
                "HART_WIN_SSH_PORT": "1234",
                "HART_WIN_CORES": "8",
            },
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def hold(self, i: int, pid: int, since: float) -> None:
        folder = self.dir / f"lock.{i}"
        folder.mkdir()
        (folder / "owner").write_text(f"{pid} {int(since)} some-branch\n")

    def test_the_default_slot_count_is_win_run_sh_s(self) -> None:
        text = (SCRIPT.parents[2] / "tools/hosts/win_run.sh").read_text()
        self.assertIn(f'slots="${{WIN_RUN_SLOTS:-{capacity.REMOTE_SLOTS}}}"', text)

    def test_a_slot_held_by_a_live_run_is_busy_and_a_stale_one_is_not(self) -> None:
        now = 100_000.0
        self.hold(1, os.getpid(), now - 5000)
        self.hold(2, 999_999, now - capacity.REMOTE_STALE - 1)
        self.assertEqual(capacity.remote_busy(str(self.dir / "lock"), 2, now, alive=lambda p: p == os.getpid()), 1)

    def test_a_young_slot_whose_holder_is_gone_is_free_at_once(self) -> None:
        self.hold(1, 999_999, 100_000.0 - 60)
        self.assertEqual(capacity.remote_busy(str(self.dir / "lock"), 2, 100_000.0, alive=lambda _: False), 0)

    def test_a_slot_with_no_pid_yet_counts_until_it_is_old(self) -> None:
        folder = self.dir / "lock.1"
        folder.mkdir()
        now = folder.stat().st_mtime
        lock = str(self.dir / "lock")
        self.assertEqual(capacity.remote_busy(lock, 2, now + 60, alive=lambda _: False), 1)
        self.assertEqual(capacity.remote_busy(lock, 2, now + capacity.REMOTE_STALE + 1, alive=lambda _: False), 0)
        with mock.patch.dict(os.environ, {"WIN_RUN_LOCK_STALE": "30"}):
            self.assertEqual(capacity.remote_busy(lock, 2, now + 60, alive=lambda _: False), 0)

    def test_an_old_slot_whose_holder_lives_counts(self) -> None:
        self.hold(1, os.getpid(), 100_000.0 - capacity.REMOTE_STALE * 3)
        self.assertEqual(
            capacity.remote_busy(str(self.dir / "lock"), 2, 100_000.0, alive=lambda p: p == os.getpid()), 1
        )

    def test_free_slots_and_jobs_follow_the_win_run_split(self) -> None:
        self.hold(1, os.getpid(), time.time())
        up = capacity.remote_snapshot(probe=lambda host, port: (host, port) == ("box.example", 1234))
        self.assertEqual((up.state, up.free, up.jobs), ("up", 1, 4))
        self.assertIn("1 of 2 remote slot(s) free, 4 check jobs each", up.line())
        self.assertEqual(box(slots=8).jobs, 2)

    def test_the_box_s_cores_are_all_wsl_shows_with_none_held_back(self) -> None:
        logs = self.dir / "remote-logs"
        self.assertEqual(capacity.win_cores(logs), 16)
        logs.mkdir()
        (logs / "old.log").write_text("win_run.sh: abc on box (WSL, 8 CPUs, slot 0 of 2, 4 jobs): x\n")
        os.utime(logs / "old.log", (1000, 1000))
        self.assertEqual(capacity.win_cores(logs), 8)
        (logs / "new.log").write_text("win_run.sh: abc on box (WSL, 16 CPUs, slot 1 of 2, 8 jobs): x\n")
        self.assertEqual(capacity.win_cores(logs), 16)
        with mock.patch.dict(os.environ, {"HART_WIN_CORES": ""}), mock.patch.object(capacity, "win_cores", lambda: 12):
            self.assertEqual(capacity.remote_snapshot(probe=lambda host, port: True).cores, 12)

    def test_a_box_that_does_not_answer_is_unreachable_with_no_free_slot(self) -> None:
        down = capacity.remote_snapshot(probe=lambda host, port: False)
        self.assertEqual((down.state, down.free), ("unreachable", 0))
        self.assertIn("did not answer in 3 s", down.line())

    def test_the_operating_flag_leaves_the_box_alone_without_probing(self) -> None:
        self.flag.write_text("by=owner\n")
        probed: list[str] = []

        def probe(host: str, port: int) -> bool:
            probed.append(host)
            return True

        flagged = capacity.remote_snapshot(probe=probe)
        self.assertEqual((flagged.state, flagged.free, probed), ("operating", 0, []))

    def test_no_host_or_port_in_the_hosts_env_is_unset_with_no_probe(self) -> None:
        probed: list[str] = []

        def probe(host: str, port: int) -> bool:
            probed.append(host)
            return True

        def host_only(name: str) -> str:
            return "u@box.example" if name == "HART_WIN_SSH" else ""

        with mock.patch.object(capacity, "host_setting", side_effect=lambda name: ""):
            self.assertEqual(capacity.remote_snapshot(probe=probe).state, "unset")
        with mock.patch.object(capacity, "host_setting", side_effect=host_only):
            self.assertEqual(capacity.remote_snapshot(probe=probe).state, "unset")
        self.assertEqual(probed, [])

    def test_a_probe_result_holds_for_30_s_per_host(self) -> None:
        calls: list[tuple[str, int]] = []
        clock = [1000.0]

        def probe(host: str, port: int) -> bool:
            calls.append((host, port))
            return True

        def ask(host: str) -> bool:
            return capacity.cached_probe(host, 1234, probe, now=lambda: clock[0])

        with mock.patch.dict(os.environ, {"HART_PROBE_CACHE": str(self.dir / "probe.json")}):
            self.assertTrue(ask("box.example"))
            clock[0] += 29
            self.assertTrue(ask("box.example"))
            self.assertEqual(len(calls), 1)
            ask("other.example")
            clock[0] += 31
            ask("other.example")
        self.assertEqual(len(calls), 3)

    def test_the_probe_gives_up_after_its_timeout(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)

        def hang(address: tuple[str, int], timeout: float) -> contextlib.nullcontext[None]:
            release.wait(10)
            return contextlib.nullcontext()

        started = time.monotonic()
        with mock.patch.object(capacity.socket, "create_connection", hang):
            self.assertFalse(capacity.reachable("box.example", 22, timeout=0.2))
        self.assertLess(time.monotonic() - started, 2.0)

    def test_the_probe_is_true_when_the_port_answers_and_false_when_it_refuses(self) -> None:
        asked: list[tuple[tuple[str, int], float]] = []

        def answer(address: tuple[str, int], timeout: float) -> contextlib.nullcontext[None]:
            asked.append((address, timeout))
            return contextlib.nullcontext()

        with mock.patch.object(capacity.socket, "create_connection", answer):
            self.assertTrue(capacity.reachable("box.example", 22, timeout=1.0))
        self.assertEqual(asked, [(("box.example", 22), 1.0)])
        with mock.patch.object(capacity.socket, "create_connection", side_effect=ConnectionRefusedError):
            self.assertFalse(capacity.reachable("box.example", 22, timeout=1.0))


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

    def test_a_quiet_mac_runs_it_here_without_asking_the_box(self) -> None:
        def no_box() -> capacity.Remote:
            raise AssertionError("the box was probed")

        self.assertEqual(
            capacity.run_heavy_or_remote(
                ["x"],
                self.lines.append,
                capacity.HeavyProbes(lambda: snap(load1=3.0), no_box, lambda: ""),
                local=lambda c: 7,
            ),
            7,
        )

    def test_load_7_with_no_heavy_job_runs_on_the_mac_and_load_9_goes_to_windows(self) -> None:
        self.assertEqual(self.route(snap(load1=7.0), box(), code=1), 7)
        self.assertEqual((self.ran, self.local), ([], [["./factory/check.sh"]]))
        self.assertEqual(self.route(snap(load1=9.0), box(), code=1), 1)
        self.assertEqual(self.ran, [capacity.make_remote_argv(["./factory/check.sh"])])
        self.assertIn("the Mac is busy", self.lines[-1])

    def test_a_set_busy_load_keeps_a_slot_shortage_on_the_mac_without_asking_the_box(self) -> None:
        def no_box() -> capacity.Remote:
            raise AssertionError("the box was probed")

        taken = dataclasses.replace(snap(load1=0.5, busy=1), busy_load=100.0)
        self.assertEqual(
            capacity.run_heavy_or_remote(
                ["x"], self.lines.append, capacity.HeavyProbes(lambda: taken, no_box, lambda: ""), local=lambda c: 7
            ),
            7,
        )
        go, line = capacity.heavy_can(taken, no_box)
        self.assertFalse(go)
        self.assertIn("heavy slot(s) taken", line)
        self.assertIn("runs on the Mac", line)

    def test_a_load_over_a_set_busy_load_still_sends_it_to_windows(self) -> None:
        self.assertEqual(self.route(dataclasses.replace(snap(load1=2.5), busy_load=2.0), box(), code=1), 1)
        self.assertEqual(self.ran, [capacity.make_remote_argv(["./factory/check.sh"])])

    def test_a_full_mac_sends_it_to_win_run(self) -> None:
        self.assertEqual(self.route(snap(load1=9.0), box(), code=1), 1)
        self.assertEqual(self.route(snap(load1=0.0, busy=1), box(), code=1), 1)
        self.assertEqual(len(self.ran), 2)
        self.assertEqual(self.local, [])

    def test_a_checkout_with_uncommitted_files_runs_on_the_mac_with_the_reason(self) -> None:
        self.assertEqual(self.route(snap(load1=9.0), box(), unsendable="uncommitted changes"), 7)
        self.assertEqual((self.ran, self.local), ([], [["./factory/check.sh"]]))
        self.assertIn("not sent to Windows: uncommitted changes; running on the Mac", self.lines[-1])

    def test_no_free_remote_slot_waits_on_the_mac(self) -> None:
        for remote in (box(busy=2), box("unreachable"), box("operating")):
            self.local.clear()
            self.assertEqual(self.route(snap(load1=9.0), remote), 7)
            self.assertEqual(self.local, [["./factory/check.sh"]])
        self.assertEqual(self.ran, [])

    def test_a_box_that_cannot_take_it_falls_back_to_the_mac(self) -> None:
        self.assertEqual(self.route(snap(load1=9.0), box(), code=capacity.EXIT_BOX_DOWN), 7)
        self.assertEqual(len(self.ran), 1)

    def test_the_command_goes_to_win_run_whole_so_its_exit_3_means_the_box(self) -> None:
        argv = capacity.make_remote_argv(["bash", "-c", "echo $HOME"])
        self.assertEqual(argv[0], str(capacity.ROOT / "tools/hosts/win_run.sh"))
        self.assertEqual(argv[1:], ["--", "bash", "-c", "bash -c 'echo $HOME'"])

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

    def test_the_cli_takes_remote_ok_before_the_command(self) -> None:
        with mock.patch.object(capacity, "run_heavy_or_remote", return_value=5) as routed:
            self.assertEqual(capacity.main(["heavy", "--remote-ok", "--", "./factory/check.sh"]), 5)
        self.assertEqual(routed.call_args.args[0], ["./factory/check.sh"])
        self.assertEqual(capacity.main(["heavy", "--remote-ok", "--"]), capacity.EXIT_USAGE)

    def test_the_cli_takes_the_golden_pool_and_refuses_other_pools(self) -> None:
        with mock.patch.object(capacity, "run_heavy", return_value=4) as ran:
            self.assertEqual(capacity.main(["heavy", "--pool", "golden", "--", "make", "x"]), 4)
            self.assertEqual((ran.call_args.args[0], ran.call_args.kwargs), (["make", "x"], {"pool": "golden"}))
            self.assertEqual(capacity.main(["heavy", "--", "make", "x"]), 4)
            self.assertEqual(ran.call_args.kwargs, {"pool": "heavy"})
        with mock.patch("sys.stderr", io.StringIO()):
            for bad in (["--pool", "other", "--", "x"], ["--remote-ok", "--pool", "golden", "--", "x"]):
                self.assertEqual(capacity.main(["heavy", *bad]), capacity.EXIT_USAGE, bad)


class Cli(unittest.TestCase):
    def test_the_report_has_a_mac_line_a_windows_line_a_worktrees_line_and_json(self) -> None:
        with (
            mock.patch.object(capacity, "snapshot", return_value=snap(load1=2.0)),
            mock.patch.object(capacity, "remote_snapshot", return_value=box(busy=1)),
            mock.patch.object(capacity, "worktrees_live", return_value=4),
            tempfile.TemporaryDirectory() as home,
            mock.patch.dict(os.environ, {"HOME": home}),
        ):
            out = io.StringIO()
            self.assertEqual(capacity.main([], out), 0)
            mac, windows, *others, trees = out.getvalue().splitlines()
            self.assertTrue(mac.startswith("mac: free: ") and "6 editing free" in mac, mac)
            self.assertTrue(windows.startswith("windows: free: 1 of 2 remote slot(s) free"), windows)
            self.assertEqual([o.split(":")[0] for o in others], ["claude plan", "api", "codex", "grok", "cloud"])
            self.assertEqual(trees, "worktrees: 4 live besides the main checkout (unscored)")
            out = io.StringIO()
            capacity.main(["--json"], out)
            self.assertIn('"free_edit": 6', out.getvalue())
            self.assertIn('"worktrees_live": 4', out.getvalue())
            self.assertNotIn('"remote"', out.getvalue())
            out = io.StringIO()
            capacity.main(["--json", "--remote"], out)
            self.assertIn('"remote": {"state": "up"', out.getvalue())

    def test_json_and_can_edit_do_not_probe_the_box_and_can_heavy_does(self) -> None:
        with (
            mock.patch.object(capacity, "snapshot", return_value=snap(load1=2.0)),
            mock.patch.object(capacity, "remote_snapshot", return_value=box()) as remote,
        ):
            capacity.main(["--json"], io.StringIO())
            capacity.main(["--can", "edit"], io.StringIO())
            self.assertEqual(remote.call_count, 0)
            out = io.StringIO()
            capacity.main(["--can", "heavy"], out)
            self.assertEqual(remote.call_count, 1)
            self.assertIn("windows: 2 of 2", out.getvalue())

    def test_can_edit_prints_one_line_the_launchers_read(self) -> None:
        for load, code, start in (
            (2.0, capacity.EXIT_GO, "go: 6 edit slot(s) free; load 2.0/2.0"),
            (8.0, capacity.EXIT_HOLD, "hold: load leaves 0.0 of 8 cores; load 8.0/8.0"),
        ):
            out = io.StringIO()
            with mock.patch.object(capacity, "snapshot", return_value=snap(load1=load)):
                self.assertEqual(capacity.main(["--can", "edit"], out), code)
            self.assertEqual(
                out.getvalue(),
                f"{start} on 8 cores (overload over 8), 0 of 8 Claude busy (0 running), heavy 0/1 busy, "
                "golden 0/2 busy (0 cores held)\n",
            )

    def test_can_exits_one_on_hold(self) -> None:
        with mock.patch.object(capacity, "snapshot", return_value=snap(load1=8.0)):
            self.assertEqual(capacity.main(["--can", "edit"], io.StringIO()), capacity.EXIT_HOLD)

    def test_heavy_without_a_command_is_a_usage_error(self) -> None:
        self.assertEqual(capacity.main(["heavy", "--"]), capacity.EXIT_USAGE)


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0
        self.slept: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.t += seconds


class Wait(unittest.TestCase):
    def test_it_checks_every_30_s_until_the_class_fits(self) -> None:
        clock, lines = Clock(), list[str]()
        loads = iter([8.0, 8.0, 8.0, 2.0])
        go, line = capacity.wait_for(
            "edit",
            1800,
            snap=lambda: snap(load1=next(loads)),
            clock=capacity.Clock(clock.sleep, clock.now),
            say=lines.append,
        )
        self.assertTrue(go)
        self.assertTrue(line.startswith("go: 6 edit slot(s) free"), line)
        self.assertEqual(clock.slept, [30.0, 30.0, 30.0])
        self.assertEqual(len(lines), 1, lines)

    def test_a_timeout_returns_the_last_hold_line(self) -> None:
        clock, seen = Clock(), list[float]()

        def busy() -> capacity.Snapshot:
            seen.append(clock.t)
            return snap(load1=8.0 + len(seen) / 10)

        go, line = capacity.wait_for(
            "edit", 1200, snap=busy, clock=capacity.Clock(clock.sleep, clock.now), say=lambda _: None
        )
        self.assertFalse(go)
        self.assertEqual(len(seen), 41)
        self.assertLessEqual(seen[-1] - seen[0], 1200)
        self.assertTrue(line.startswith("hold: load leaves"), line)
        self.assertIn(f"load {8.0 + 41 / 10:.1f}", line)

    def test_the_cli_waits_with_the_default_or_given_timeout(self) -> None:
        with (
            mock.patch.object(capacity, "snapshot", return_value=snap(load1=8.0)),
            mock.patch.object(capacity, "wait_for", return_value=(False, "hold: x")) as wait,
        ):
            out = io.StringIO()
            self.assertEqual(capacity.main(["--can", "edit", "--wait"], out), capacity.EXIT_HOLD)
            self.assertEqual(out.getvalue(), "hold: x\n")
            self.assertEqual(wait.call_args.args, ("edit", 1800.0))
            capacity.main(["--can", "light", "--wait", "--timeout", "20m"], io.StringIO())
            self.assertEqual(wait.call_args.args, ("light", 1200.0))
            wait.return_value = (True, "go: y")
            out = io.StringIO()
            self.assertEqual(capacity.main(["--can", "edit", "--wait", "--timeout", "90s"], out), capacity.EXIT_GO)
            self.assertEqual((out.getvalue(), wait.call_args.args[1]), ("go: y\n", 90.0))

    def test_without_wait_one_check_and_no_sleep(self) -> None:
        with (
            mock.patch.object(capacity, "snapshot", return_value=snap(load1=8.0)) as sampled,
            mock.patch.object(capacity, "wait_for") as wait,
        ):
            self.assertEqual(capacity.main(["--can", "edit"], io.StringIO()), capacity.EXIT_HOLD)
            self.assertEqual((sampled.call_count, wait.call_count), (1, 0))

    def test_durations_and_misuse(self) -> None:
        self.assertEqual([capacity.duration(t) for t in ("45", "90s", "20m", "1h")], [45, 90, 1200, 3600])
        for bad in (["--wait"], ["--can", "edit", "--timeout", "5m"], ["--can", "edit", "--wait", "--timeout", "soon"]):
            with self.assertRaises(SystemExit) as raised, mock.patch("sys.stderr", io.StringIO()):
                capacity.main(bad, io.StringIO())
            self.assertEqual(raised.exception.code, capacity.EXIT_USAGE, bad)

    def test_non_finite_timeouts_are_refused(self) -> None:
        for text in ("nan", "inf", "-inf", "1e999", "nanm", "infh"):
            with self.assertRaises(capacity.argparse.ArgumentTypeError, msg=text):
                capacity.duration(text)
            with self.assertRaises(SystemExit) as raised, mock.patch("sys.stderr", io.StringIO()):
                capacity.main(["--can", "edit", "--wait", "--timeout", text], io.StringIO())
            self.assertEqual(raised.exception.code, capacity.EXIT_USAGE, text)

    def test_the_progress_line_comes_every_5_minutes_when_sleeps_overshoot(self) -> None:
        clock, said = Clock(), list[float]()

        def late(seconds: float) -> None:
            clock.sleep(seconds + 0.5)

        capacity.wait_for(
            "edit",
            3600,
            snap=lambda: snap(load1=8.0),
            clock=capacity.Clock(late, clock.now),
            say=lambda _: said.append(clock.t - 1000.0),
        )
        self.assertEqual(len(said), 12, said)
        for k, at in enumerate(said):
            self.assertGreaterEqual(at, k * 300)
            self.assertLess(at, k * 300 + 31)

    def test_the_make_target_quotes_timeout_and_reads_wait_as_a_flag(self) -> None:
        def dry(*assigns: str) -> str:
            out = subprocess.run(
                ["make", "--no-print-directory", "-n", "capacity", *assigns],
                cwd=hartlib.root.REPO_ROOT,
                capture_output=True,
                text=True,
            )
            return out.stdout.strip()

        self.assertTrue(dry("CAN=edit", "WAIT=0").endswith("capacity.py --can 'edit'"), dry("CAN=edit", "WAIT=0"))
        self.assertIn("--can 'edit' --wait --timeout '9m'", dry("CAN=edit", "WAIT=1", "TIMEOUT=9m"))
        self.assertIn("--timeout '5m; echo hi'", dry("CAN=edit", "WAIT=yes", "TIMEOUT=5m; echo hi"))
        self.assertIn("--timeout 'it'\"'\"'s'", dry("CAN=edit", "WAIT=true", "TIMEOUT=it's"))


if __name__ == "__main__":
    unittest.main()
