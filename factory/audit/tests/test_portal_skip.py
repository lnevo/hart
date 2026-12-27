"""portal_skip.py, the minute build's skip: wiki/pipelines/factory-status.md."""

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

hartlib.root.use("factory/agent")
import portal_skip as P  # noqa: E402

NOW = 1_000_000.0


class Skip(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.repo = self.tmp / "repo"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.events = self.tmp / "events"
        self.events.mkdir()
        env = {
            "HOME": str(self.tmp / "home"),
            "HART_EVENTS_DIR": str(self.events),
            "HART_CACHE_DIR": str(self.tmp / "cache"),
            "HART_NETDATA": str(self.tmp / "netdata.json"),
        }
        patch = mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop(P.MAX_AGE_ENV, None)
        self.state = self.tmp / "state.json"
        self.samples: list[Path] = []
        sample = mock.patch.object(P, "log_sample", self.samples.append)  # why: the real one probes the hosts
        sample.start()
        self.addCleanup(sample.stop)

    def built(self, at: float = NOW) -> None:
        self.assertEqual(0, P.check(self.repo, self.state, at)[0])
        self.assertEqual("", P.done(self.state))

    def test_unchanged_inputs_within_three_minutes_skip_the_build(self) -> None:
        self.built()
        code, line = P.check(self.repo, self.state, NOW + 60)
        self.assertEqual(P.SKIP, code)
        self.assertEqual("portal: inputs unchanged since the build 60 s ago, build skipped this minute", line)

    def test_a_hook_block_in_a_new_day_file_builds(self) -> None:
        folder = self.tmp / ".cache/hart/hooks"
        folder.mkdir(parents=True)
        with mock.patch.object(P.Path, "home", return_value=self.tmp):
            self.built()
            (folder / "blocks-2026-12-26.jsonl").write_text("row\n", encoding="utf-8")
            self.assertEqual(0, P.check(self.repo, self.state, NOW + 60)[0])

    def test_a_skip_logs_the_minute_s_host_load_sample(self) -> None:
        self.built()
        self.assertEqual([], self.samples)
        P.check(self.repo, self.state, NOW + 60)
        self.assertEqual([self.repo], self.samples)

    def test_a_new_event_builds_and_a_sample_does_not(self) -> None:
        day = self.events / "2026-12-20.jsonl"
        day.write_text('{"kind": "ready"}\n', encoding="utf-8")
        self.built()
        with day.open("a", encoding="utf-8") as out:
            out.write('{"at": "x", "kind": "sample", "mac_load1": 2.0}\n')
        self.assertEqual(P.SKIP, P.check(self.repo, self.state, NOW + 60)[0])
        with day.open("a", encoding="utf-8") as out:
            out.write('{"kind": "merge"}\n')
        self.assertEqual((0, ""), P.check(self.repo, self.state, NOW + 60))

    def test_a_log_file_does_not_count_and_a_file_in_a_nested_folder_does(self) -> None:
        jobs = self.tmp / "home/.cache/hart/api-jobs"
        (jobs / "nested").mkdir(parents=True)
        (jobs / "nested/a.json").write_text("1", encoding="utf-8")
        self.built()
        (jobs / "job.launch.log").write_text("launched\n", encoding="utf-8")
        self.assertEqual(P.SKIP, P.check(self.repo, self.state, NOW + 60)[0])
        (jobs / "nested/a.json").write_text("22", encoding="utf-8")
        self.assertEqual((0, ""), P.check(self.repo, self.state, NOW + 60))

    def test_a_run_whose_inputs_were_not_read_leaves_no_older_inputs_to_record(self) -> None:
        def broken(_repo: Path, args: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(["git"], 128, "", "busy")

        self.assertEqual(0, P.check(self.repo, self.state, NOW)[0])  # why: a run whose upload failed
        P.check(self.repo, self.state, NOW + 60, broken)
        self.assertEqual("portal: no saved inputs to record", P.done(self.state))

    def test_a_new_commit_on_any_branch_builds(self) -> None:
        self.built()
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "c"], check=True)
        self.assertEqual((0, ""), P.check(self.repo, self.state, NOW + 60))

    def test_a_session_spend_row_in_the_api_jobs_folder_builds(self) -> None:
        jobs = self.tmp / "jobs"
        jobs.mkdir()
        with mock.patch.dict(os.environ, {"HART_API_JOBS_DIR": str(jobs)}):
            self.built()
            (jobs / "sessions.tsv").write_text("s1\t0.10\n", encoding="utf-8")
            self.assertEqual((0, ""), P.check(self.repo, self.state, NOW + 60))

    def test_the_state_lives_in_the_shared_cache_of_the_repo(self) -> None:
        self.assertEqual(0, P.main(["check", "--repo", str(self.repo)]))
        self.assertTrue((self.tmp / "cache" / f"{P.STATE}.pending").is_file())

    def test_a_build_older_than_the_max_age_builds_again(self) -> None:
        self.built()
        self.assertEqual((0, ""), P.check(self.repo, self.state, NOW + P.MAX_AGE_S))
        with mock.patch.dict(os.environ, {P.MAX_AGE_ENV: "30"}):
            self.built(NOW + 400)
            self.assertEqual(P.SKIP, P.check(self.repo, self.state, NOW + 420)[0])
            self.assertEqual(0, P.check(self.repo, self.state, NOW + 431)[0])

    def test_a_build_whose_upload_did_not_finish_is_not_recorded(self) -> None:
        # why: deploy_hartrailroad.sh calls done only after a good upload, so a failed one is tried again next minute
        self.built()
        self.assertEqual(0, P.check(self.repo, self.state, NOW + 200)[0])
        self.assertEqual((0, ""), P.check(self.repo, self.state, NOW + 260))

    def test_git_that_cannot_say_builds(self) -> None:
        def broken(_repo: Path, args: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(["git"], 128, "", "not a git repository")

        self.built()
        code, line = P.check(self.repo, self.state, NOW + 60, broken)
        self.assertEqual(0, code)
        self.assertIn("inputs not read (git for-each-ref failed: not a git repository); building", line)

    def test_an_unreadable_state_or_nothing_pending_builds(self) -> None:
        self.state.write_text("{not json", encoding="utf-8")
        self.assertEqual((0, ""), P.check(self.repo, self.state, NOW))
        self.state.with_name(self.state.name + ".pending").unlink()
        self.assertEqual("portal: no saved inputs to record", P.done(self.state))

    def test_the_command_line_exits_3_on_a_skip(self) -> None:
        argv = ["--state", str(self.state), "--repo", str(self.repo)]
        self.assertEqual(0, P.main(["check", *argv]))
        self.assertEqual(0, P.main(["done", "--state", str(self.state)]))
        self.assertEqual(P.SKIP, P.main(["check", *argv]))


if __name__ == "__main__":
    unittest.main()
