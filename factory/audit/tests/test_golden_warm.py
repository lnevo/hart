"""golden_warm.py: docs/pipeline-map/checks-and-remote.md, "Golden warm build"."""

from __future__ import annotations

import fcntl
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", "factory/agent", "factory/audit/tests")
import golden_warm as W  # noqa: E402
import run_progress  # noqa: E402
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
from test_snapshot_golden import git, write  # noqa: E402


class Warm(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        self.engine = self.repo / "engine.py"
        self.commit({S.GOLDEN_TOML: b"# contract\n", "engine.py": b"v1\n", "www/p.html": b"<p>\n"})
        steps = (
            S.BuildStep(
                "site",
                ("sh", "-c", "mkdir -p {snapshot}/site && cp www/p.html {snapshot}/site/"),
                keep="site",
                inputs=("www/**",),
            ),
        )
        self.gate = G.Gate(self.tmp / "cache", S.Contract(), (self.engine,), S.Build(steps, outputs=lambda copy: []))
        log = mock.patch.dict(os.environ, {run_progress.LOG_ENV: str(self.tmp / "timings.tsv")})
        log.start()
        self.addCleanup(log.stop)

    def commit(self, files: dict[str, bytes]) -> str:
        write(self.repo, files)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "c")
        return git(self.repo, "rev-parse", "HEAD")

    def test_it_builds_main_s_snapshot_once_and_records_its_seconds(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")
        line = W.warm(self.repo, "HEAD", self.gate)
        self.assertTrue(line.startswith(f"golden warm: {head[:12]} built in "), line)
        self.assertTrue(G.all_ok(G.entry(self.repo, head, self.gate.cache, self.gate.engine)))
        self.assertEqual(f"golden warm: {head[:12]} already cached", W.warm(self.repo, "HEAD", self.gate))
        rows = [r.split("\t") for r in (self.tmp / "timings.tsv").read_text(encoding="utf-8").splitlines()]
        warm = [r for r in rows if r[1] == W.RUNNER]
        self.assertEqual(1, len(warm))
        self.assertEqual(["golden-warm", "build"], warm[0][1:3])
        # why: lane T6a; the build's own step rows (snapshot_golden.record_steps), one per step it ran
        self.assertEqual(
            [["golden", "site", "ok", "built"]], [[r[1], r[2], r[4], r[5]] for r in rows if r[1] == G.RUNNER]
        )

    def test_a_pr_based_on_the_warmed_commit_finds_its_base_cached(self) -> None:
        base = git(self.repo, "rev-parse", "HEAD")
        W.warm(self.repo, "HEAD", self.gate)
        git(self.repo, "checkout", "-q", "-b", "pr")
        self.commit({"www/p.html": b"<p>two\n"})
        _, notes = G.golden(self.repo, base, self.gate)
        self.assertEqual(f"base {base[:12]}: reused", next(n for n in notes if n.startswith("base ")))

    def test_an_engine_file_that_differs_from_the_commit_s_builds_nothing(self) -> None:
        self.engine.write_text("v2\n", encoding="utf-8")  # why: a main checkout behind or ahead of the commit
        line = W.warm(self.repo, "HEAD", self.gate)
        self.assertEqual(
            f"golden warm: skipped, engine.py here differs from {git(self.repo, 'rev-parse', 'HEAD')[:12]}'s "
            "(the cache key would not match)",
            line,
        )
        self.assertFalse((self.gate.cache).exists() and any(self.gate.cache.iterdir()))

    def test_a_commit_without_the_contract_builds_nothing(self) -> None:
        git(self.repo, "rm", "-q", S.GOLDEN_TOML)
        git(self.repo, "commit", "-q", "-m", "no contract")
        self.assertIn(f"has no {S.GOLDEN_TOML}", W.warm(self.repo, "HEAD", self.gate))

    def slot(self, script: str, timeout: float = 30.0) -> W.Slot:
        # why: a stand-in for capacity.py heavy --pool golden -- golden_warm.py build: a python3 -c script
        return W.Slot(lambda _src, commit: [sys.executable, "-c", script, commit], timeout, self.tmp / "warm.log")

    def test_the_queue_builds_in_a_golden_slot_only_when_needed(self) -> None:
        self.assertEqual(["heavy", "--pool", "golden", "--"], W.slot_argv(self.repo, "abc")[2:6])
        self.assertEqual(["build", "--rev", "abc"], W.slot_argv(self.repo, "abc")[-3:])
        seen = self.tmp / "seen"
        slot = self.slot(f"import sys; open({str(seen)!r}, 'a').write(sys.argv[1] + '\\n')")
        head = git(self.repo, "rev-parse", "HEAD")
        code, said = W.queue(self.repo, "HEAD", self.tmp / "warm.lock", self.gate, slot)
        # why: the stand-in exits 0 but caches nothing; the queue never builds the same commit twice in one run
        self.assertEqual((1, f"golden warm: {head[:12]} built but not cached"), (code, said[-1]))
        self.assertEqual([head], seen.read_text().split())
        W.warm(self.repo, "HEAD", self.gate)
        code, said = W.queue(self.repo, "HEAD", self.tmp / "warm.lock", self.gate, slot)
        self.assertEqual((0, [f"golden warm: {head[:12]} already cached"]), (code, said))
        self.assertEqual(1, len(seen.read_text().split()))

    def test_a_merge_during_the_build_is_warmed_by_the_same_queue(self) -> None:
        first = git(self.repo, "rev-parse", "HEAD")
        later = self.tmp / "later"
        # why: the stand-in warms the commit it is given, then a merge lands (main moves) before the queue looks again
        git(self.repo, "branch", "-q", "next")
        write(self.repo, {"www/p.html": b"<p>next\n"})
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "next")
        second = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "reset", "-q", "--hard", first)
        built: list[str] = []

        def argv(_src: Path, commit: str) -> list[str]:
            built.append(commit)
            W.warm(self.repo, commit, self.gate)
            if not later.exists():
                later.touch()
                git(self.repo, "reset", "-q", "--hard", second)
            return [sys.executable, "-c", "pass"]

        code, said = W.queue(self.repo, "HEAD", self.tmp / "warm.lock", self.gate, W.Slot(argv, 30, self.tmp / "l"))
        self.assertEqual(0, code)
        self.assertEqual([first, second], built)
        self.assertEqual(f"golden warm: {second[:12]} already cached", said[-1])

    def test_a_hung_build_is_killed_its_locks_go_free_and_a_row_is_logged(self) -> None:
        golden_lock = self.tmp / "golden.lock"  # why: stands in for the golden-pool lock capacity.py holds
        hang = (
            f"import fcntl, os, time; f = open({str(golden_lock)!r}, 'a'); fcntl.flock(f, fcntl.LOCK_EX); "
            "os.fork() or time.sleep(60); time.sleep(60)"
        )
        warm_lock = self.tmp / "warm.lock"
        began = time.monotonic()
        code, said = W.queue(self.repo, "HEAD", warm_lock, self.gate, self.slot(hang, timeout=1.0))
        self.assertLess(time.monotonic() - began, 20)
        self.assertEqual(1, code)
        self.assertIn("killed after 1 s", said[-1])
        for lock in (golden_lock, warm_lock):
            with lock.open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)  # why: raises if a killed child still held it
        row = (self.tmp / "warm.log").read_text(encoding="utf-8")
        head = git(self.repo, "rev-parse", "HEAD")
        self.assertRegex(
            row, rf"^\d{{4}}-\d\d-\d\dT\S+ golden warm: timed out: rev {head} \(HEAD\), limit 1 s, build killed\n$"
        )

    def test_a_failed_or_killed_warm_leaves_make_ready_to_build_its_base_as_before(self) -> None:
        base = git(self.repo, "rev-parse", "HEAD")
        code, _ = W.queue(self.repo, "HEAD", self.tmp / "warm.lock", self.gate, self.slot("raise SystemExit(4)"))
        self.assertEqual(1, code)
        # why: a killed build's leftover
        work = self.gate.cache / f".{G.entry(self.repo, base, self.gate.cache, self.gate.engine).name}.999999"
        (work / "site").mkdir(parents=True)
        git(self.repo, "checkout", "-q", "-b", "pr")
        self.commit({"www/p.html": b"<p>two\n"})
        lines, notes = G.golden(self.repo, base, self.gate)
        self.assertEqual([], lines)
        self.assertTrue(next(n for n in notes if n.startswith("base ")).startswith(f"base {base[:12]}: built in "))

    def test_a_held_lock_means_another_warm_build_waits_or_runs_and_nothing_is_done(self) -> None:
        lock = self.tmp / "warm.lock"
        with lock.open("a") as handle, mock.patch.object(W.subprocess, "Popen") as popen:
            fcntl.flock(handle, fcntl.LOCK_EX)
            self.assertEqual((0, [W.BUSY]), W.queue(self.repo, "HEAD", lock, self.gate))
            self.capacity()
            self.assertEqual(W.BUSY, W.start(self.repo, "origin/main", self.tmp / "warm.log", lock))
        popen.assert_not_called()
        self.assertFalse(self.gate.cache.exists())

    def capacity(self) -> None:
        (self.repo / W.CAPACITY).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / W.CAPACITY).write_text("", encoding="utf-8")

    def test_start_queues_detached_without_the_run_s_id(self) -> None:
        self.capacity()
        env = {run_progress.RUN_ENV: "r1", run_progress.WAITS_ENV: str(self.tmp / "waits")}
        needed = mock.patch.object(W, "not_needed", lambda *_a: "")  # why: Popen is mocked, so no git runs here
        resolved = mock.patch.object(W.G.so, "resolve", lambda _s, rev: rev)
        with mock.patch.dict(os.environ, env), needed, resolved, mock.patch.object(W.subprocess, "Popen") as popen:
            line = W.start(self.repo, "origin/main", self.tmp / "warm.log", self.tmp / "warm.lock")
        argv, kw = popen.call_args.args[0], popen.call_args.kwargs
        self.assertEqual(["queue", "--rev", "origin/main"], argv[-3:])
        self.assertTrue(kw["start_new_session"])
        self.assertFalse(set(env) & set(kw["env"]))
        self.assertIn("started for origin/main in the background", line)

    def test_start_for_a_commit_already_cached_starts_nothing(self) -> None:
        self.capacity()
        W.warm(self.repo, "HEAD", self.gate)
        head = git(self.repo, "rev-parse", "HEAD")
        with mock.patch.object(W.G, "Gate", lambda: self.gate):
            line = W.start(self.repo, head, self.tmp / "warm.log", self.tmp / "warm.lock")
        self.assertEqual(f"golden warm: {head[:12]} already cached", line)  # why: start returns before its Popen
        self.assertFalse((self.tmp / "warm.log").exists())

    def test_start_without_capacity_py_starts_nothing(self) -> None:
        with mock.patch.object(W.subprocess, "Popen") as popen:
            line = W.start(self.repo, "origin/main", self.tmp / "warm.log", self.tmp / "warm.lock")
        popen.assert_not_called()
        self.assertEqual(f"golden warm: not started, {W.CAPACITY} is missing here", line)

    def test_a_group_still_alive_after_sigkill_is_named_in_the_row_and_the_summary(self) -> None:
        stuck = mock.patch.object(W, "group_alive", return_value=True)  # why: no real process outlives SIGKILL
        # why: it ignores SIGTERM, so it is alive when SIGKILL is sent (a zombie-only group answers EPERM, counted as gone)
        hang = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"
        with stuck, mock.patch.multiple(W, KILL_GRACE_S=0.1, GROUP_GONE_S=0.1):
            code, said = W.queue(self.repo, "HEAD", self.tmp / "warm.lock", self.gate, self.slot(hang, 1.0))
        self.assertEqual(1, code)
        self.assertRegex(
            said[-1], r"killed after 1 s, but process group \d+ still had live processes 0\.1 s after SIGKILL$"
        )
        row = (self.tmp / "warm.log").read_text(encoding="utf-8")
        self.assertRegex(
            row, r"limit 1 s, build killed, but process group \d+ still had live processes 0\.1 s after SIGKILL\n$"
        )


class KillGroup(unittest.TestCase):
    def spawn(self, script: str) -> subprocess.Popen[bytes]:
        proc = subprocess.Popen([sys.executable, "-c", script], start_new_session=True)
        self.addCleanup(lambda: proc.poll() is None and (os.killpg(proc.pid, signal.SIGKILL), proc.wait()))
        return proc

    def test_the_leader_stays_unreaped_while_its_group_is_signalled_so_its_pgid_cannot_be_reused(self) -> None:
        proc = self.spawn("import os, time; os.fork() or time.sleep(60); time.sleep(60)")
        time.sleep(0.3)  # why: the fork has run
        unreaped: list[bool] = []
        real = W.group_alive

        def check(pgid: int) -> bool:
            # why: waitid with WNOWAIT raises ChildProcessError only once the leader has been reaped (its pid free for reuse)
            try:
                os.waitid(os.P_PID, pgid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
                unreaped.append(True)
            except ChildProcessError:
                unreaped.append(False)
            return real(pgid)

        with mock.patch.object(W, "group_alive", check):
            self.assertEqual("", W.kill_group(proc))
        self.assertTrue(unreaped)
        self.assertTrue(all(unreaped))
        self.assertIsNotNone(proc.returncode)  # why: reaped once the group is gone

    def test_sigkill_is_not_sent_once_sigterm_emptied_the_group(self) -> None:
        proc = self.spawn("import time; time.sleep(60)")
        sent: list[int] = []
        real = os.killpg

        def killpg(pgid: int, sig: int) -> None:
            sent.append(sig)
            real(pgid, sig)

        with mock.patch.object(W.os, "killpg", killpg):
            self.assertEqual("", W.kill_group(proc))
        self.assertIn(signal.SIGTERM, sent)
        self.assertNotIn(signal.SIGKILL, sent)

    def test_a_group_of_only_its_zombie_leader_is_gone(self) -> None:
        proc = self.spawn("pass")
        os.waitid(os.P_PID, proc.pid, os.WEXITED | os.WNOWAIT)  # why: waits for the exit without reaping it
        self.assertFalse(W.group_alive(proc.pid))
        self.assertIsNone(proc.returncode)

    def test_a_live_group_is_alive_and_a_failing_ps_counts_as_alive(self) -> None:
        proc = self.spawn("import time; time.sleep(60)")
        self.assertTrue(W.group_alive(proc.pid))
        with mock.patch.object(W.subprocess, "run", side_effect=OSError("no ps")):
            self.assertTrue(W.group_alive(proc.pid))

    def test_a_ps_that_exits_non_zero_or_times_out_counts_as_alive(self) -> None:
        proc = self.spawn("import time; time.sleep(60)")
        for err in (subprocess.CalledProcessError(1, "ps"), subprocess.TimeoutExpired("ps", 2)):
            with mock.patch.object(W.subprocess, "run", side_effect=err) as run:
                self.assertTrue(W.group_alive(proc.pid))
            self.assertEqual(2, run.call_args.kwargs["timeout"])

    def test_gone_needs_two_listings_in_a_row(self) -> None:
        # why: ps -A can miss a process forked during the listing, so one empty listing is not enough
        proc = self.spawn("import time; time.sleep(60)")
        answers = iter([False, True, False, False])
        with mock.patch.object(W, "group_alive", lambda _pgid: next(answers)), mock.patch.object(W.time, "sleep"):
            self.assertTrue(W.signal_until_gone(proc.pid, 0, 5.0))
        self.assertEqual([], list(answers))


if __name__ == "__main__":
    unittest.main()
