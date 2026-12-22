"""make land-wait returns at the merge: wiki/projects/timings.md, lane speed-land-wait."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")
import land_case  # noqa: E402
from land_case import LAND, MERGE, FakeGitHub, lander, push_run  # noqa: E402

setUpModule, tearDownModule = land_case.setUpModule, land_case.tearDownModule
HK = LAND.load_tool(land_case.ROOT / "factory/agent/housekeeping.py", "housekeeping")
RED = [[push_run("in_progress")], [push_run("completed", "failure")]]


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.logs = self.tmp / "land"
        self.logs.mkdir()

    def live_job(self) -> None:
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", "land.py"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        (self.logs / "12.pid").write_text(str(proc.pid), encoding="utf-8")

    def wait(self, sleep: Any = lambda s: None, **kw: Any) -> tuple[int, str]:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = LAND.wait(12, self.logs, sleep=sleep, **kw)
        return code, out.getvalue()

    def events(self) -> list[dict[str, Any]]:
        return [json.loads(x) for f in (self.tmp / "events").glob("*.jsonl") for x in f.read_text().splitlines()]

    def run_job(self, gh: Any, **kw: Any) -> tuple[int, str]:
        lnd = lander(gh, events=True, events_folder=self.tmp / "events", **kw)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = LAND.run_job(lnd, 12, log_dir=self.logs)
        return code, out.getvalue()


class WaitReturnsAtTheMerge(Base):
    def test_wait_returns_0_at_the_merge_while_the_job_still_runs(self) -> None:
        self.live_job()
        (self.logs / "12.merged").write_text(json.dumps({"sha": MERGE, "at": 1}), encoding="utf-8")
        code, out = self.wait(sleep=lambda s: self.fail("waited past the merge mark"))
        self.assertEqual(code, 0, out)
        self.assertIn(f"#12 merged at {MERGE[:12]}; the land job still watches main's push run", out)
        self.assertIn("A red main still blocks make land and deploys", out)

    def test_main_1_waits_past_the_merge_for_the_job_s_code(self) -> None:
        self.live_job()
        (self.logs / "12.merged").write_text(json.dumps({"sha": MERGE}), encoding="utf-8")
        ends = iter([None, {"code": LAND.MAIN_RED_EXIT, "at": 1}])

        def sleep(_s: float) -> None:
            if (end := next(ends)) is not None:
                (self.logs / "12.result").write_text(json.dumps(end), encoding="utf-8")

        code, out = self.wait(sleep=sleep, main=True)
        self.assertEqual(code, LAND.MAIN_RED_EXIT, out)
        self.assertIn("ended with exit 4", out)

    def test_a_result_already_there_wins_over_the_mark(self) -> None:
        (self.logs / "12.merged").write_text(json.dumps({"sha": MERGE}), encoding="utf-8")
        for code in (LAND.MAIN_RED_EXIT, LAND.UNWATCHED_EXIT):
            with self.subTest(code=code):
                (self.logs / "12.result").write_text(json.dumps({"code": code}), encoding="utf-8")
                self.assertEqual(self.wait()[0], code)

    def test_a_refusal_still_returns_1(self) -> None:
        (self.logs / "12.result").write_text(json.dumps({"code": LAND.REFUSED_EXIT}), encoding="utf-8")
        self.assertEqual(self.wait()[0], LAND.REFUSED_EXIT)

    def test_the_job_writes_the_mark_before_it_reads_main_s_run(self) -> None:
        (self.logs / "12.merged").write_text("{}", encoding="utf-8")  # why: an old land's mark
        gh, seen = FakeGitHub(), list[bool]()

        def watched(args: list[str]) -> str:
            if args[:2] == ["run", "list"]:
                seen.append(LAND.land_merged.merged_sha(self.logs / "12.merged") == MERGE)
            elif args[:2] == ["pr", "view"]:
                assert not seen, "the old mark is gone before the land reads the PR"
                assert not (self.logs / "12.merged").exists()
            return gh(args)

        code, out = self.run_job(watched)
        self.assertEqual(code, 0, out)
        self.assertEqual([True], seen)

    def test_detach_drops_an_old_mark(self) -> None:
        (self.logs / "12.merged").write_text("{}", encoding="utf-8")
        a = mock.Mock(pr=12, poll=15.0, squash=False, no_watch_main=False, eta="", verbose=False)
        with contextlib.redirect_stdout(io.StringIO()):
            LAND.detach(a, self.logs, lambda *_a, **_k: mock.Mock(pid=1))
        self.assertFalse((self.logs / "12.merged").exists())


class AtTheMerge(Base):
    def test_the_landed_row_and_the_golden_warm_come_at_the_merge(self) -> None:
        order: list[str] = []
        gh = FakeGitHub()

        def watched(args: list[str]) -> str:
            if args[:2] == ["run", "list"]:
                order.append("main's run")
            return gh(args)

        with mock.patch.object(LAND.time_to_land, "landed", lambda pr, ok, cause: order.append(f"landed {ok}")):
            code, out = self.run_job(watched, warm=lambda: order.append("warm") or ["golden warm: started"])
        self.assertEqual(code, 0, out)
        self.assertEqual(["landed True", "warm", "main's run"], order)
        self.assertIn("golden warm: started", out)

    def test_a_refusal_still_writes_a_failed_landed_row(self) -> None:
        rows: list[tuple[bool, str]] = []
        gh = FakeGitHub()
        gh.pr["state"] = "CLOSED"
        with mock.patch.object(LAND.time_to_land, "landed", lambda pr, ok, cause: rows.append((ok, cause))):
            self.assertEqual(self.run_job(gh)[0], LAND.REFUSED_EXIT)
        self.assertEqual([(False, "other")], rows)
        self.assertFalse((self.logs / "12.merged").exists())


class RedMain(Base):
    def test_the_first_red_raises_the_owner_notice_naming_the_pr_and_its_lander(self) -> None:
        code, out = self.run_job(FakeGitHub(push_runs=RED), lander="hart-lead")
        self.assertEqual(code, LAND.MAIN_RED_EXIT, out)
        notices = [e for e in self.events() if e["kind"] == "notice"]
        self.assertEqual(1, len(notices), out)
        self.assertEqual(("main-red", "main-red:90"), (notices[0]["trigger"], notices[0]["key"]))
        self.assertIn("after PR #12 merged, landed by hart-lead", notices[0]["text"])
        self.assertIn("https://example.test/run/90", notices[0]["text"])

    def test_a_green_main_raises_no_notice(self) -> None:
        self.run_job(FakeGitHub())
        self.assertEqual([], [e for e in self.events() if e["kind"] == "notice"])

    def test_the_next_land_is_refused_from_github_whatever_the_files_say(self) -> None:
        self.run_job(FakeGitHub(push_runs=RED))
        (self.logs / "12.result").unlink()  # why: as if the job were still watching; the gate does not read the files
        code, out = self.run_job(FakeGitHub(main_conclusion="failure"))
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("main is red: only a fix-forward PR lands", out)


class JobDiesAfterTheMerge(Base):
    def dying(self) -> Any:
        gh = FakeGitHub()

        def dies(args: list[str]) -> str:
            if args[:2] == ["run", "list"]:
                raise KeyboardInterrupt  # why: a signal or crash while main's run is watched
            return gh(args)

        return dies

    def test_the_mark_stays_and_the_result_says_unwatched(self) -> None:
        code, out = self.run_job(self.dying())
        self.assertEqual(code, LAND.UNWATCHED_EXIT, out)
        self.assertEqual(MERGE, LAND.land_merged.merged_sha(self.logs / "12.merged"))
        self.assertEqual(LAND.UNWATCHED_EXIT, self.wait()[0])

    def test_a_killed_job_leaves_the_mark_and_the_gates(self) -> None:
        self.run_job(self.dying())
        (self.logs / "12.result").unlink()  # why: SIGKILL writes no result
        self.assertEqual(0, self.wait(sleep=lambda s: self.fail("no job runs: nothing to wait for"))[0])
        code, out = self.wait(main=True)
        self.assertEqual(LAND.UNWATCHED_EXIT, code, "MAIN=1's 0 means main green, which nobody read")
        self.assertIn("main's run not watched", out)
        self.assertFalse(LAND.land_merged.mid_watch(12, self.logs), "no live job: the sweep is not held")
        code, out = self.run_job(FakeGitHub(main_conclusion="failure"))
        self.assertEqual(code, LAND.REFUSED_EXIT, out)
        self.assertIn("main is red", out)

    def test_the_landed_sweep_waits_while_a_live_job_watches_main(self) -> None:
        (self.logs / "12.merged").write_text("{}", encoding="utf-8")
        self.live_job()
        self.assertTrue(LAND.land_merged.mid_watch(12, self.logs))
        with mock.patch.object(HK.land_merged, "log_dir", lambda: self.logs):
            lines = HK.after_wait(12, [], run=lambda *a, **k: self.fail("the sweep ran before main passed"))
        self.assertEqual(
            ["landed sweep: main's push run for #12 is still going; the land job sweeps it once it passes"], lines
        )


if __name__ == "__main__":
    unittest.main()
