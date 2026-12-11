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
        for name in ("factory/check.sh", "README.md", "scratch.txt"):
            (top / name).write_text("", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(top)], check=True)
        subprocess.run(["git", "-C", str(top), "add", "factory/check.sh", "README.md"], check=True)
        return top

    def record(self, key: str, pid: int, **more: str) -> None:
        holds.claim_path(key).parent.mkdir(parents=True, exist_ok=True)
        holds.write(holds.claim_path(key), holds.Hold(key, "hart-99", pid, "", **more))

    def test_any_tracked_file_can_be_claimed_and_names_its_holder(self) -> None:
        pid = self.live_pid()
        code, text = holds.claim("README.md", pid, str(self.repo()))
        self.assertEqual(code, 0, text)
        self.assertIn("claimed README.md for", text)
        held = holds.holder("README.md")
        self.assertEqual(held.pid, pid)
        self.assertIn(f"README.md by {held.session} (process {pid}, {self.tmp / 'repo'}, since", held.describe())
        self.assertIn(", until ", held.describe())
        self.assertEqual(len(holds.claim_lines()), 1)
        self.assertEqual(holds.claim_lines(pid), [])

    def test_a_claim_whose_checkout_is_gone_is_dropped(self) -> None:
        pid = self.live_pid()
        holds.claim("README.md", pid, str(self.tmp / "gone-worktree"))
        self.assertIsNone(holds.holder("README.md"))
        self.assertEqual(holds.claim_lines(), [])
        code, text = holds.claim("README.md", self.live_pid())
        self.assertEqual(code, 0)
        self.assertIn("took over from README.md by", text)

    def test_a_dead_sessions_claim_is_dropped_by_the_readers(self) -> None:
        holds.claim("README.md", dead_pid(), str(self.tmp))
        self.assertIsNone(holds.holder("README.md"))
        self.assertEqual(holds.claim_lines(), [])

    def test_an_expired_claim_is_dropped(self) -> None:
        pid = self.live_pid()
        self.record("README.md", pid, since="2026-12-11T02:00:00+00:00", until="2026-12-11T03:00:00+00:00")
        self.assertIsNone(holds.holder("README.md"))
        self.assertEqual(holds.claim_lines(), [])
        self.assertEqual(holds.claim("README.md", self.live_pid())[0], 0)

    def test_a_record_with_no_expiry_ends_claim_hours_after_it_was_made(self) -> None:
        h = holds.Hold("README.md", "hart-99", self.live_pid(), "", "2026-12-11T02:00:00+00:00")
        at = holds.datetime.fromisoformat
        self.assertTrue(holds.claim_live(h, at("2026-12-11T09:59:00+00:00")))
        self.assertFalse(holds.claim_live(h, at("2026-12-11T10:00:00+00:00")))
        self.assertFalse(holds.claim_live(holds.Hold("x", "s", h.pid, "", "soon"), at("2026-12-11T03:00:00+00:00")))

    def test_a_new_claim_by_the_holder_renews_it(self) -> None:
        pid = self.live_pid()
        holds.claim("README.md", pid, hours=1)
        first = holds.read(holds.claim_path("README.md")).until
        self.assertEqual(holds.claim("README.md", pid, hours=5)[0], 0)
        self.assertGreater(holds.read(holds.claim_path("README.md")).until, first)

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
        self.assertEqual(holds.repo_key("factory/check.sh", str(top)), ("factory/check.sh", top))
        self.assertEqual(holds.repo_key("../check.sh", str(top / "factory/pipeline")), ("factory/check.sh", top))
        self.assertEqual(holds.repo_key("README.md", str(top)), ("README.md", top))
        link = self.tmp / "elsewhere.sh"
        link.symlink_to(top / "factory/check.sh")
        self.assertEqual(holds.repo_key(str(link), "/"), ("factory/check.sh", top.resolve()))

    def test_repo_key_refuses_an_untracked_or_missing_path_or_a_folder(self) -> None:
        top = str(self.repo())
        for path in ("scratch.txt", "missing.txt", "factory"):
            with self.subTest(path), self.assertRaisesRegex(holds.HoldError, "not a file git tracks"):
                holds.repo_key(path, top)

    def test_a_file_in_a_submodule_is_refused(self) -> None:
        top = self.repo()
        sub = self.tmp / "sub"
        sub.mkdir()
        (sub / "README.md").write_text("", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(sub)], check=True)
        subprocess.run(["git", "-C", str(sub), "add", "README.md"], check=True)
        who = ["-c", "user.email=t@t", "-c", "user.name=t"]
        subprocess.run(["git", "-C", str(sub), *who, "commit", "-qm", "s"], check=True)
        add = ["git", "-C", str(top), "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "ext/sub"]
        subprocess.run(add, check=True, capture_output=True)
        with self.assertRaisesRegex(holds.HoldError, "is a submodule; claims are for files of the repo itself"):
            holds.repo_key("ext/sub/README.md", str(top))

    def test_an_unclaim_works_after_the_file_was_moved(self) -> None:
        top = self.repo()
        pid = self.live_pid()
        holds.claim("README.md", pid, str(top))
        subprocess.run(["git", "-C", str(top), "mv", "README.md", "READ.md"], check=True)
        with mock.patch.object(os, "getcwd", return_value=str(top)), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(holds.main(["unclaim", "README.md", "--pid", str(pid)]), 0)
            self.assertEqual(holds.main(["unclaim", "README.md", "--pid", str(pid)]), 0)
        self.assertEqual(out.getvalue(), "README.md: claim removed\nREADME.md: no claim\n")
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(holds.main(["unclaim", "/", "--pid", str(pid)]), 2)
        self.assertIn("not inside a git checkout", err.getvalue())

    def test_renewing_an_own_ended_claim_takes_nothing_over(self) -> None:
        pid = self.live_pid()
        self.record("README.md", pid, since="2026-01-01T00:00:00+00:00", until="2026-01-01T01:00:00+00:00")
        code, text = holds.claim("README.md", pid)
        self.assertEqual(code, 0)
        self.assertNotIn("took over", text)

    def test_hours_out_of_range_is_a_bad_call(self) -> None:
        top = self.repo()
        pid = str(self.live_pid())
        with mock.patch.object(os, "getcwd", return_value=str(top)), redirect_stderr(io.StringIO()) as err:
            for hours in ("inf", "1e12", "nan", "-1", "169"):
                with self.subTest(hours):
                    self.assertEqual(holds.main(["claim", "README.md", "--pid", pid, "--hours", hours]), 2)
        self.assertIn("--hours must be more than 0 and at most 168", err.getvalue())

    def test_a_git_that_cannot_run_is_a_named_error(self) -> None:
        top = str(self.repo())
        with mock.patch.object(holds.subprocess, "run", side_effect=OSError("no git")):
            with self.assertRaisesRegex(holds.HoldError, "git rev-parse in .* failed \\(no git\\)"):
                holds.repo_key("README.md", top)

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
                self.assertEqual(holds.main(["claim", "scratch.txt", "--pid", str(pid)]), 2)
                self.assertEqual(holds.main(["claim", "README.md", "--pid", str(pid), "--hours", "0"]), 2)
                self.assertEqual(holds.main(["claim", "README.md", "--pid", str(pid), "--hours", "2"]), 0)
        self.assertIn("claimed factory/check.sh", out.getvalue())
        self.assertIn("File claims:\n  factory/check.sh by ", out.getvalue())
        self.assertIn(f"(process {pid}, {top}, since", out.getvalue())
        self.assertEqual(holds.holder("README.md").worktree, str(top))


if __name__ == "__main__":
    unittest.main()
