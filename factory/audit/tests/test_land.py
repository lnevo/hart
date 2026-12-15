"""make land (factory/agent/land.py) against a fake GitHub (FakeGitHub; one test puts a fake gh on PATH): refusals,
auto-merge, the merge wait, main's push run, the result line. Nothing reaches the network or merges a real PR."""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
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

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from land_case import (  # noqa: E402
    HEAD,
    LAND,
    MAIN,
    MERGE,
    NEW_HEAD,
    ROOT,
    FakeGitHub,
    check,
    land,
    lander,
    push_run,
)

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule


class Refusals(unittest.TestCase):
    def assert_refused(self, gh: FakeGitHub, words: str) -> str:
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn(words, out)
        self.assertIn("Nothing was merged", out)
        self.assertIsNone(gh.merge_call(), "auto-merge is never armed")
        return out

    def test_closed_pr(self) -> None:
        gh = FakeGitHub()
        gh.pr["state"] = "CLOSED"
        self.assert_refused(gh, "PR #12 is CLOSED, not open")

    def test_base_not_main(self) -> None:
        gh = FakeGitHub()
        gh.pr["baseRefName"] = "release"
        self.assert_refused(gh, "targets 'release', not main")

    def test_held_pr_is_refused(self) -> None:
        gh = FakeGitHub()
        gh.pr["labels"] = [{"name": "hold"}]
        self.assert_refused(gh, "PR #12 is held: remove the label only on a recorded owner decision")

    def test_conflict_is_refused_naming_the_branch(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeable"] = "CONFLICTING"
        self.assert_refused(
            gh,
            "conflicts with main: merge origin/main into agent/x and push (make sync-main; "
            "gh pr update-branch 12 once nothing conflicts)",
        )

    def test_unknown_mergeable_is_read_again_until_known(self) -> None:
        gh = FakeGitHub(before=[{"mergeable": "UNKNOWN"}, {"mergeable": "UNKNOWN"}, {"mergeable": "CONFLICTING"}])
        gh.pr["mergeable"] = "UNKNOWN"
        self.assert_refused(gh, "conflicts with main")
        # why: three reads until known, then one more after the gates, where a resync would push
        self.assertEqual(sum(c[:2] == ["pr", "view"] for c in gh.calls), 4)

    def test_mergeable_never_known(self) -> None:
        gh = FakeGitHub()
        gh.pr["mergeable"] = "UNKNOWN"
        self.assert_refused(gh, f"after {LAND.MERGEABLE_WAIT} s")

    def test_main_red_is_refused_before_arming(self) -> None:
        gh = FakeGitHub(main_conclusion="failure")
        gh.pr["isDraft"] = True
        self.assert_refused(gh, "main is red: only a fix-forward PR lands, and its description has no")
        self.assertFalse(any(c[:2] == ["pr", "ready"] for c in gh.calls), "a draft stays a draft")

    def test_main_green_is_a_line_and_the_land_goes_on(self) -> None:
        code, out = land(FakeGitHub(), watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"main red check: main's push run for {MAIN[:12]} passed", out)


class Merging(unittest.TestCase):
    def test_auto_merge_is_armed_with_the_head(self) -> None:
        gh = FakeGitHub()
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(gh.merge_call(), ["pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD])
        self.assertIn(f"Merged #12: {MERGE}", out)

    def test_squash_only_when_asked(self) -> None:
        gh = FakeGitHub()
        land(gh, squash=True, watch_main=False)
        self.assertIn("--squash", gh.merge_call() or [])
        self.assertNotIn("--merge", gh.merge_call() or [])

    def test_a_draft_is_marked_ready_before_auto_merge(self) -> None:
        gh = FakeGitHub()
        gh.pr["isDraft"] = True
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        verbs = [c[:2] for c in gh.calls if c[:2] in (["pr", "ready"], ["pr", "merge"])]
        self.assertEqual(verbs, [["pr", "ready"], ["pr", "merge"]])
        self.assertIn("PR #12 marked ready", out)

    def test_not_a_draft_is_never_marked_ready(self) -> None:
        gh = FakeGitHub()
        land(gh, watch_main=False)
        self.assertFalse(any(c[:2] == ["pr", "ready"] for c in gh.calls))

    def test_merged_after_a_long_pending_check(self) -> None:
        hours = int(3 * 3600 / 30)  # three hours of polls while `check` is queued, then running
        gh = FakeGitHub(
            polls=[{"statusCheckRollup": check("QUEUED")}] * (hours // 2)
            + [{"statusCheckRollup": check("IN_PROGRESS")}] * (hours // 2)
            + [{"state": "MERGED", "mergeCommit": {"oid": MERGE}}]
        )
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Merged #12: {MERGE}", out)
        beats = [line for line in out.splitlines() if "waiting for the merge" in line]
        self.assertGreater(len(beats), 50, "a heartbeat line every few minutes")
        self.assertLess(len(beats), hours // 5)
        self.assertIn("`check` queued", beats[0])

    def test_a_new_head_keeps_auto_merge_armed_once(self) -> None:
        gh = FakeGitHub(
            polls=[
                {"headRefOid": NEW_HEAD},
                {"statusCheckRollup": check("COMPLETED", "SUCCESS"), "state": "MERGED", "mergeCommit": {"oid": MERGE}},
            ]
        )
        code, out = land(gh, squash=True, watch_main=False)
        self.assertEqual(code, 0, out)
        arms = [c for c in gh.calls if c[:2] == ["pr", "merge"]]
        self.assertEqual(arms, [["pr", "merge", "12", "--auto", "--squash", "--match-head-commit", HEAD]])

    def test_the_newest_check_decides(self) -> None:
        old = {
            "name": "check",
            "status": "COMPLETED",
            "conclusion": "FAILURE",
            "startedAt": "2026-12-04T10:00:00Z",
            "completedAt": "2026-12-04T10:05:00Z",
        }
        new = {"name": "check", "status": "IN_PROGRESS", "conclusion": "", "startedAt": "2026-12-04T11:00:00Z"}
        self.assertEqual(LAND.check_state({"statusCheckRollup": [new, old]}), ("IN_PROGRESS", ""))
        self.assertEqual(LAND.check_state({"statusCheckRollup": [old]}), ("COMPLETED", "FAILURE"))
        self.assertEqual(LAND.check_state({"statusCheckRollup": []}), ("", ""))

    def test_one_read_without_auto_merge_then_the_merge_is_a_merge(self) -> None:
        gh = FakeGitHub(polls=[{"autoMergeRequest": None}, {"state": "MERGED", "mergeCommit": {"oid": MERGE}}])
        gh.polls[0]["autoMergeRequest"] = None
        code, out = land(gh, watch_main=False)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Merged #12: {MERGE}", out)

    def test_a_network_error_while_waiting_reads_again(self) -> None:
        gh = FakeGitHub()
        answers = iter([LAND.LandError("gh pr view failed (exit 1): dial tcp: i/o timeout")])

        def flaky(args: list[str]) -> str:
            if args[:2] == ["pr", "view"] and gh.pr["autoMergeRequest"] is not None:
                err = next(answers, None)
                if err is not None:
                    raise err
            return gh(args)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LAND.Lander(gh=flaky, sleep=lambda s: None, clock=lambda: 0.0).land(12, watch_main=False)
        self.assertEqual(code, 0, buf.getvalue())
        self.assertIn("reading again at the next poll", buf.getvalue())


class Stops(unittest.TestCase):
    def test_check_failed_turns_auto_merge_off(self) -> None:
        gh = FakeGitHub(polls=[{"statusCheckRollup": check("COMPLETED", "FAILURE")}])
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn(f"`check` on {HEAD[:12]} ended failure: not merged; auto-merge turned off", out)
        self.assertIn(["pr", "merge", "12", "--disable-auto"], gh.calls)

    def test_a_conflict_while_waiting_turns_auto_merge_off(self) -> None:
        gh = FakeGitHub(polls=[{"mergeable": "CONFLICTING"}])
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn("merge origin/main into agent/x and push (make sync-main; gh pr update-branch", out)
        self.assertIn(["pr", "merge", "12", "--disable-auto"], gh.calls)

    def test_a_hold_while_waiting_turns_auto_merge_off(self) -> None:
        gh = FakeGitHub(polls=[{"labels": [{"name": "hold"}]}])
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn("PR #12 is held: remove the label only on a recorded owner decision; auto-merge turned off", out)
        self.assertIn(["pr", "merge", "12", "--disable-auto"], gh.calls)

    def test_auto_merge_turned_off_on_github(self) -> None:
        gh = FakeGitHub(polls=[{"autoMergeRequest": None}])
        gh.polls[0]["autoMergeRequest"] = None
        code, out = land(gh)
        self.assertEqual(code, 1, out)
        self.assertIn("was turned off on GitHub", out)


class MainRun(unittest.TestCase):
    def test_main_green(self) -> None:
        code, out = land(FakeGitHub())
        self.assertEqual(code, 0, out)
        self.assertIn("main's push run 90 passed", out)

    def test_main_red_after_the_merge(self) -> None:
        gh = FakeGitHub(push_runs=[[], [push_run("in_progress")], [push_run("completed", "failure")]])
        code, out = land(gh)
        self.assertEqual(code, LAND.MAIN_RED_EXIT, out)
        self.assertIn("ended failure", out)
        self.assertIn("Main red: give no go", out)
        self.assertIn("--commit", next(c for c in gh.calls if c[:2] == ["run", "list"]))

    def test_a_run_for_another_sha_does_not_count(self) -> None:
        code, out = land(FakeGitHub(push_runs=[[push_run("completed", "failure", sha="e" * 40)]]))
        self.assertEqual(code, LAND.UNWATCHED_EXIT, out)
        self.assertIn("not watched to the end", out)

    def test_ships_line(self) -> None:
        lnd = lander(FakeGitHub())
        self.assertEqual(lnd.ships(["wiki/home.md"]), "ships: nothing")
        line = lnd.ships(["jmri/layouts/hart/output/tables.xml", "www/index.html", "wiki/home.md"])
        self.assertIn("layout hosts (jmri/layouts/hart/output/tables.xml)", line)
        self.assertIn("site (www/index.html)", line)
        self.assertNotIn("wiki/home.md", line)


class Ends(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))

    def run_job(self, gh: Any, **kw: Any) -> tuple[int, str, Path, list[dict[str, Any]]]:
        tmp = self.tmp
        lnd = lander(gh, events=True, events_folder=tmp / "events", **kw)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = LAND.run_job(lnd, 12, log_dir=tmp / "land")
        events = [json.loads(line) for f in (tmp / "events").glob("*.jsonl") for line in f.read_text().splitlines()]
        return code, buf.getvalue(), tmp / "land", events

    def test_an_exception_writes_the_result_line(self) -> None:
        def broken(args: list[str]) -> str:
            raise RuntimeError("gh exploded")

        code, out, logs, events = self.run_job(broken)
        self.assertEqual(code, 1, out)
        self.assertIn("STOP: RuntimeError: gh exploded. Nothing was merged.", out)
        self.assertTrue(out.rstrip().splitlines()[-1].startswith("land of #12 ended with exit 1"))
        self.assertEqual(json.loads((logs / "12.result").read_text())["code"], 1)
        self.assertEqual([(e["kind"], e["exit"]) for e in events], [("land", 1)])

    def test_an_exception_after_arming_is_unwatched(self) -> None:
        gh = FakeGitHub()

        def dies(args: list[str]) -> str:
            if args[:2] == ["pr", "view"] and gh.pr["autoMergeRequest"] is not None:
                raise KeyboardInterrupt
            return gh(args)

        code, out, logs, _ = self.run_job(dies)
        self.assertEqual(code, LAND.UNWATCHED_EXIT, out)
        self.assertIn("Auto-merge is armed: check PR #12 on GitHub", out)
        self.assertIn("land of #12 ended with exit 5", out)

    def test_a_signal_ends_with_a_result_line(self) -> None:
        def signalled(args: list[str]) -> str:
            LAND.on_signal(LAND.signal.SIGTERM, None)
            return ""

        code, out, logs, _ = self.run_job(signalled)
        self.assertEqual(code, 1, out)
        self.assertIn("stopped by signal SIGTERM", out)
        self.assertTrue((logs / "12.result").exists())

    def test_a_merge_is_a_merge_event_and_runs_housekeeping(self) -> None:
        got: list[dict[str, str]] = []

        def tidy(root: Path, **kw: str) -> list[str]:
            got.append(kw)
            self.assertFalse((self.tmp / "land/12.result").exists(), "the result comes after housekeeping")
            return ["swept 2"]

        (self.tmp / "land").mkdir()
        (self.tmp / "land/12.pid").write_text("1")
        code, out, logs, events = self.run_job(FakeGitHub(), housekeeping=tidy)
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads((logs / "12.result").read_text())["code"], 0)
        self.assertFalse((logs / "12.pid").exists(), "the PID file goes with the result")
        self.assertEqual([(e["kind"], e.get("commit")) for e in events], [("merge", MERGE), ("land", None)])
        self.assertIn(f"land of #12 ended with exit 0: merged {MERGE}, main green", out)
        self.assertEqual(got, [{"landed": "agent/x"}])
        self.assertIn("swept 2", out)

    def test_a_housekeeping_failure_leaves_the_exit_code(self) -> None:
        def broken(root: Path, **kw: str) -> list[str]:
            raise RuntimeError("sweep broke")

        code, out, _, _ = self.run_job(FakeGitHub(), housekeeping=broken)
        self.assertEqual(code, 0, out)
        self.assertIn("housekeeping not run (RuntimeError: sweep broke)", out)

    def test_a_refused_land_runs_no_housekeeping(self) -> None:
        gh = FakeGitHub()
        gh.pr["state"] = "CLOSED"
        called: list[Path] = []

        def tidy(root: Path, **kw: str) -> list[str]:
            called.append(root)
            return []

        code, _, _, _ = self.run_job(gh, housekeeping=tidy)
        self.assertEqual((code, called), (1, []))

    def test_the_real_after_land_loads(self) -> None:
        module = LAND.load_tool(ROOT / "factory/agent/housekeeping.py", "housekeeping")
        self.assertTrue(callable(getattr(module, "after_land", None)))


class Job(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))

    def sleeper(self, *argv: str) -> int:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", *argv])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc.pid

    def test_a_live_pid_counts_only_when_it_runs_land(self) -> None:
        (self.dir / "12.pid").write_text(str(self.sleeper("land.py")))
        self.assertIsNotNone(LAND.job_pid(12, self.dir))
        (self.dir / "12.pid").write_text(str(self.sleeper("other.py")))
        self.assertIsNone(LAND.job_pid(12, self.dir), "a reused PID is not the land job")
        (self.dir / "12.pid").write_text("999999")
        self.assertIsNone(LAND.job_pid(12, self.dir))

    def test_detach_starts_one_job_and_wait_reads_its_result(self) -> None:
        spawned: list[list[str]] = []
        job = self.sleeper("land.py")

        def spawn(argv: list[str], **kw: Any) -> SimpleNamespace:
            spawned.append(argv)
            return SimpleNamespace(pid=job)

        a = SimpleNamespace(pr=12, poll=15.0, squash=False, no_watch_main=False, eta="12:30", verbose=True)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(LAND.detach(a, self.dir, spawn), 0)
            self.assertEqual(LAND.detach(a, self.dir, spawn), 0)
        self.assertEqual(len(spawned), 1, "a PR whose job runs is not started again")
        wanted = ("--watch", "--eta", "12:30", "--verbose")
        self.assertEqual(list(wanted), [w for w in spawned[0] if w in wanted])
        self.assertIn("already has a land job", out.getvalue())
        (self.dir / "12.result").write_text(json.dumps({"code": 4, "at": 1}))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(LAND.wait(12, self.dir, sleep=lambda s: None), 4)

    def test_wait_when_the_job_ends_with_no_result(self) -> None:
        (self.dir / "12.pid").write_text(str(self.sleeper("land.py")))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(LAND.wait(12, self.dir, sleep=lambda s: (self.dir / "12.pid").unlink()), 2)
        self.assertIn("no result for a land of #12", out.getvalue())


class Runner(unittest.TestCase):
    def test_gh_on_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "gh"
            fake.write_text(
                '#!/bin/sh\nif [ "$1" = fail ]; then echo boom >&2; exit 3; fi\necho "args: $*"\n', encoding="utf-8"
            )
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            with mock.patch.dict(os.environ, {"PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}"}):
                self.assertEqual(LAND.run_gh(["pr", "view", "1"]).strip(), "args: pr view 1")
                with self.assertRaisesRegex(LAND.LandError, "exit 3.*boom"):
                    LAND.run_gh(["fail"])

    def test_help_and_bad_call(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(LAND.main(["--help"]), 0)
            self.assertEqual(LAND.main([]), 2)
            self.assertEqual(LAND.main(["twelve"]), 2)


if __name__ == "__main__":
    unittest.main()
