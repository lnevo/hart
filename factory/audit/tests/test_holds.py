from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import holds  # noqa: E402


def dead_pid() -> int:
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


class HoldsCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        env = mock.patch.dict(
            os.environ,
            {holds.HOLDS_ENV: str(self.tmp / "holds"), holds.SESSIONS_ENV: str(self.tmp / "sessions")},
        )
        env.start()
        self.addCleanup(env.stop)

    def live_pid(self) -> int:
        p = subprocess.Popen(["sleep", "60"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p.pid

    def hold(self, pid: int, what: str = "site deploy", started: str = "") -> holds.Hold:
        return holds.Hold(what, "hart-99", pid, started, "2026-12-11T02:00:00")


class LockTest(HoldsCase):
    def path(self) -> Path:
        return holds.holds_dir() / holds.DEPLOY

    def test_a_free_lock_is_taken_and_given_back(self) -> None:
        me = self.hold(self.live_pid())
        self.assertEqual(holds.take(self.path(), me, {me.pid}), (True, []))
        self.assertEqual(holds.read(self.path()), me)
        self.assertEqual(holds.release(self.path(), me.pid), "")
        self.assertIsNone(holds.read(self.path()))

    def test_a_live_holder_keeps_it_and_is_named(self) -> None:
        holds.take(self.path(), self.hold(self.live_pid()), set())
        got, lines = holds.take(self.path(), self.hold(self.live_pid(), "layout deploy"), set())
        self.assertFalse(got)
        self.assertIn("held: site deploy by hart-99 (process", lines[0])

    def test_a_dead_holder_is_taken_over_with_a_line(self) -> None:
        holds.take(self.path(), self.hold(dead_pid()), set())
        me = self.hold(self.live_pid(), "layout deploy")
        got, lines = holds.take(self.path(), me, {me.pid})
        self.assertTrue(got)
        self.assertIn("took over from site deploy by hart-99", lines[0])
        self.assertEqual(holds.read(self.path()), me)

    def test_a_reused_pid_counts_as_dead(self) -> None:
        old = self.hold(self.live_pid(), started="Thu Jan  1 00:00:00 2026")
        self.assertFalse(holds.live(old))
        self.assertTrue(holds.live(self.hold(old.pid, started=holds.process_start(old.pid))))

    def test_an_unreadable_record_is_replaced_with_a_line(self) -> None:
        self.path().parent.mkdir(parents=True)
        self.path().write_text("{half", encoding="utf-8")
        got, lines = holds.take(self.path(), self.hold(self.live_pid()), set())
        self.assertTrue(got)
        self.assertIn("replaced an unreadable record", lines[0])

    def test_a_release_leaves_another_holders_record(self) -> None:
        other = self.hold(self.live_pid())
        holds.take(self.path(), other, set())
        self.assertIn("left as it is", holds.release(self.path(), other.pid + 1))
        self.assertEqual(holds.read(self.path()), other)

    def test_a_deploy_started_by_the_holder_passes(self) -> None:
        parent = self.hold(self.live_pid())
        holds.take(self.path(), parent, set())
        got, _ = holds.take(self.path(), self.hold(self.live_pid()), {12345, parent.pid})
        self.assertTrue(got)
        self.assertEqual(holds.read(self.path()), parent)

    def test_ancestors_walk_up_to_init(self) -> None:
        chain = {50: 40, 40: 30, 30: 1}
        self.assertEqual(holds.ancestors(50, chain.__getitem__), {50, 40, 30})
        self.assertIn(os.getpid(), holds.ancestors(os.getpid()))

    def test_two_takers_at_once_one_wins(self) -> None:
        takers = [self.hold(self.live_pid()) for _ in range(8)]
        won: list[bool] = []
        start = threading.Barrier(len(takers))

        def go(h: holds.Hold) -> None:
            start.wait()
            won.append(holds.take(self.path(), h, {h.pid})[0])

        threads = [threading.Thread(target=go, args=(h,)) for h in takers]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(won), [False] * 7 + [True])

    def test_deploy_take_waits_then_refuses_naming_the_holder(self) -> None:
        holds.take(self.path(), self.hold(self.live_pid()), set())
        naps: list[float] = []
        err = io.StringIO()
        with redirect_stderr(err), mock.patch.object(holds.time, "monotonic", side_effect=[0.0, 0.0, 1.0, 9.0]):
            code = holds.deploy_take(self.live_pid(), "layout deploy", "/here", 5.0, naps.append)
        self.assertEqual(code, holds.HELD)
        self.assertEqual(len(naps), 1)
        self.assertIn("Refusing to deploy: the deploy lock is held: site deploy by hart-99", err.getvalue())
        self.assertIn(holds.WAIT_ENV, err.getvalue())
        self.assertIn(str(self.path()), err.getvalue())

    def test_the_start_time_reads_the_same_under_any_locale_or_time_zone(self) -> None:
        pid = self.live_pid()
        with mock.patch.dict(os.environ, {"LC_ALL": "C", "TZ": "UTC0"}):
            here = holds.process_start(pid)
        with mock.patch.dict(os.environ, {"LC_ALL": "en_GB.UTF-8", "TZ": "Asia/Tokyo"}):
            there = holds.process_start(pid)
        self.assertTrue(here)
        self.assertEqual(here, there)

    def test_an_empty_wait_value_means_no_wait(self) -> None:
        with mock.patch.dict(os.environ, {holds.WAIT_ENV: ""}), mock.patch.object(holds, "deploy_take") as take:
            take.return_value = 0
            self.assertEqual(holds.main(["deploy-take", "--pid", "1", "--what", "x"]), 0)
        self.assertEqual(take.call_args.args[3], 0.0)

    def test_deploy_take_gets_it_once_the_holder_goes(self) -> None:
        holder = subprocess.Popen(["sleep", "60"])
        self.addCleanup(holder.wait)
        holds.take(self.path(), self.hold(holder.pid), set())

        def nap(_: float) -> None:
            holder.kill()
            holder.wait()

        with redirect_stderr(io.StringIO()) as err:
            code = holds.deploy_take(self.live_pid(), "layout deploy", "/here", 60.0, nap)
        self.assertEqual(code, 0)
        self.assertIn("took over", err.getvalue())

    def test_a_bad_wait_value_is_a_bad_call(self) -> None:
        with mock.patch.dict(os.environ, {holds.WAIT_ENV: "soon"}), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(holds.main(["deploy-take", "--pid", "1", "--what", "x"]), 2)
        self.assertIn("must be a number of seconds", err.getvalue())


class ClaimTest(HoldsCase):
    def repo(self) -> Path:
        top = self.tmp / "repo"
        (top / "factory/pipeline").mkdir(parents=True)
        (top / ".git").mkdir()
        (top / "factory/check.sh").write_text("", encoding="utf-8")
        return top

    def test_a_second_claim_stops_and_names_the_holder(self) -> None:
        first = self.live_pid()
        self.assertEqual(holds.claim("factory/check.sh", first)[0], 0)
        code, text = holds.claim("factory/check.sh", self.live_pid())
        self.assertEqual(code, holds.HELD)
        self.assertIn("claim refused, held: factory/check.sh by", text)
        self.assertIn(f"process {first}", text)

    def test_the_same_session_may_claim_again(self) -> None:
        pid = self.live_pid()
        holds.claim("factory/check.sh", pid)
        self.assertEqual(holds.claim("factory/check.sh", pid)[0], 0)

    def test_a_dead_sessions_claim_is_free(self) -> None:
        holds.claim("factory/check.sh", dead_pid())
        self.assertIsNone(holds.holder("factory/check.sh"))
        code, text = holds.claim("factory/check.sh", self.live_pid())
        self.assertEqual(code, 0)
        self.assertIn("took over", text)

    def test_unclaim_refuses_another_live_sessions_claim(self) -> None:
        holder = self.live_pid()
        holds.claim("factory/ci/unit_decls.py", holder)
        self.assertEqual(holds.unclaim("factory/ci/unit_decls.py", self.live_pid())[0], holds.HELD)
        self.assertEqual(
            holds.unclaim("factory/ci/unit_decls.py", holder), (0, "factory/ci/unit_decls.py: claim removed")
        )
        self.assertEqual(holds.unclaim("factory/ci/unit_decls.py", holder), (0, "factory/ci/unit_decls.py: no claim"))

    def test_holder_skips_the_asking_session(self) -> None:
        pid = self.live_pid()
        holds.claim("factory/pipeline/checks.toml", pid)
        self.assertIsNone(holds.holder("factory/pipeline/checks.toml", pid))
        self.assertEqual(holds.holder("factory/pipeline/checks.toml").pid, pid)
        self.assertEqual(len(holds.claim_lines()), 1)
        self.assertIsNone(holds.holder("README.md"))

    def test_repo_key_from_a_worktree_a_relative_path_and_a_symlink(self) -> None:
        top = self.repo()
        self.assertEqual(holds.repo_key("factory/check.sh", str(top)), "factory/check.sh")
        self.assertEqual(holds.repo_key("../check.sh", str(top / "factory/pipeline")), "factory/check.sh")
        link = self.tmp / "elsewhere.sh"
        link.symlink_to(top / "factory/check.sh")
        self.assertEqual(holds.repo_key(str(link), "/"), "factory/check.sh")

    def test_repo_key_refuses_a_file_that_is_not_shared(self) -> None:
        with self.assertRaisesRegex(holds.HoldError, "not a shared file; claims are for factory/pipeline/checks.toml"):
            holds.repo_key("README.md", str(self.repo()))

    def test_a_claim_needs_the_session_pid(self) -> None:
        with self.assertRaisesRegex(holds.HoldError, "CLAUDE_PID is not set"):
            holds.own_pid(0, {})
        self.assertEqual(holds.own_pid(0, {"CLAUDE_PID": "42"}), 42)
        self.assertEqual(holds.own_pid(7, {"CLAUDE_PID": "42"}), 7)

    def test_the_session_name_comes_from_the_registry(self) -> None:
        folder = self.tmp / "sessions"
        folder.mkdir()
        (folder / "42.json").write_text(json.dumps({"name": "hart-62"}), encoding="utf-8")
        env = {"CLAUDE_PID": "42", holds.SESSIONS_ENV: str(folder)}
        self.assertEqual(holds.session_name(env), "hart-62")
        self.assertEqual(holds.session_name({"CLAUDE_CODE_SESSION_ID": "abcdef123456"}), "session abcdef12")
        self.assertEqual(holds.session_name({}), "a shell with no Claude session")

    def test_the_cli_claims_and_unclaims(self) -> None:
        top = self.repo()
        pid = self.live_pid()
        with mock.patch.object(os, "getcwd", return_value=str(top)), redirect_stderr(io.StringIO()):
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(holds.main(["claim", "factory/check.sh", "--pid", str(pid)]), 0)
                self.assertEqual(holds.main(["claims"]), 0)
                self.assertEqual(holds.main(["unclaim", "factory/check.sh", "--pid", str(pid)]), 0)
                self.assertEqual(holds.main(["claim", "README.md", "--pid", str(pid)]), 2)
        self.assertIn("claimed factory/check.sh", out.getvalue())
        self.assertIn("Shared-file claims:\n  factory/check.sh by", out.getvalue())


if __name__ == "__main__":
    unittest.main()
