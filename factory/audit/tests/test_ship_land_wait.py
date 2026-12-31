# why: make land-wait: the wait for the merge and for main, and the site deploy after it (factory/ship_merge.py)

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import unittest
import unittest.mock

from repo_template import git_in as git
from ship_land_case import MERGE, PR, RED, SHA, SHIP, LandCase, raw


class LandWait(LandCase):
    def test_an_event_that_does_not_end_is_reported_and_holds_nothing(self) -> None:
        hung = subprocess.TimeoutExpired("events.py", 60)
        with unittest.mock.patch.object(MERGE.subprocess, "run", side_effect=hung) as ran:
            self.assertEqual(MERGE.event("notice", "x"), "x (event not written: no answer in 60 s)")
        self.assertEqual(ran.call_args.kwargs["timeout"], 60)

    def test_wait_gives_five_when_the_pr_cannot_be_read(self) -> None:
        self.set(pr_view="not json")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 5)

    def test_wait_ends_one_when_nothing_merged(self) -> None:
        self.pr(state="CLOSED")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 1)
        self.assertEqual(json.loads((self.root / "land/5.result").read_text())["code"], 1)

    def test_wait_green_fast_forwards_main_and_ends_zero(self) -> None:
        sha = self.land_a_change()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 0)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), sha)
        self.assertIn("main green", (self.root / "land/5.log").read_text())

    def test_an_ordinary_landing_of_a_site_change_keeps_its_lines_and_exit_codes(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.land(self.main, 5), 0)
            sha = self.land_a_change("www/x.html")
            self.set(api_repos=[raw("www/x.html")])
            self.assertEqual(MERGE.land_wait(self.main, 5), 0)
        lines = [
            "make land PR=5",
            f"auto-merge armed on #5 at {SHA[:12]}; GitHub merges once `check` passes",
            f"Merged #5: {sha}",
            "worktree: PR branch unknown, none removed",
            "main checkout: fast-forwarded 1 commit(s) to origin/main; build-times feed refreshed",
            "golden warm: skipped, golden_warm.py is missing",
            f"site deploy: deployed {sha[:12]}",
            f"land of #5 ended with exit 0: merged {sha}, main green",
        ]
        said = [ln for ln in out.getvalue().splitlines() if not ln.startswith("submodule pins: ")]  # why: none here
        self.assertEqual(said, lines)

    def test_an_armed_pr_that_changed_is_disarmed_and_does_not_merge(self) -> None:
        pushed, off = PR | {"headRefOid": "b" * 40}, {"autoMergeRequest": None}
        held = PR | {"labels": [{"name": "hold"}]}
        cases = (
            ("a push", SHA, [PR, pushed, pushed | off, pushed | off], 1, 1, "its head is bbbbbbbbbbbb"),
            ("a hold label", SHA, [PR, held, held | off, held | off], 1, 1, "it has the hold label"),
            ("a push, no record", "", [PR, pushed, pushed | off, pushed | off], 1, 1, "its head is bbbbbbbbbbbb"),
            ("a record that cannot be read", "\udcff", [PR, PR | off, PR | off], 1, 1, "unknown"),
            ("gh does not turn it off", SHA, [pushed] * 5, 5, 5, "gh pr merge 5 --disable-auto"),
            ("no change", SHA, [PR, PR | off, PR | off], 1, 0, "nothing merged: auto-merge is off\n"),
        )
        for name, record, reads, code, disarmed, text in cases:
            with self.subTest(name=name):
                self.calls.write_text("")
                self.armed(record) if record.isascii() else (self.root / "land/5.armed").write_bytes(b"\xff")
                if not record:
                    (self.root / "land/5.armed").unlink()
                with unittest.mock.patch.object(MERGE, "pr_data", side_effect=[dict(r) for r in reads]):
                    self.assertIn(text, self.wait(code))
                self.assertEqual(self.merged(), [["pr", "merge", "5", "--disable-auto"]] * disarmed)

    def test_a_new_make_land_during_the_wait_is_not_disarmed(self) -> None:
        pushed = PR | {"headRefOid": "b" * 40}
        for name, second in (("the read shows the new head", pushed), ("the read still shows the old head", PR)):
            self.armed()
            reads = [pushed | {"state": "CLOSED"}, pushed, second, PR]

            def read(*_: object, reads: list[dict] = reads) -> dict:
                if len(reads) == 3:
                    self.armed("b" * 40)
                return dict(reads.pop())

            with self.subTest(name=name), unittest.mock.patch.object(MERGE, "pr_data", side_effect=read):
                self.assertIn("nothing merged: it is closed\n", self.wait(1))
                self.assertEqual((self.merged(), reads), ([], []))

    def test_a_merge_of_what_make_land_did_not_check_is_said_and_the_rest_still_runs(self) -> None:
        for field, green in (({"headRefOid": "b" * 40}, True), ({"labels": [{"name": "hold"}]}, True), ({"headRefOid": "b" * 40}, False)):  # fmt: skip
            with self.subTest(field=field, green=green):
                self.armed()
                sha = self.land_a_change()
                self.set(pr=json.loads(json.loads(self.fake.read_text())["pr view"]) | field)
                if not green:
                    self.set(run_list=[{**RED[0], "headSha": sha}])
                said = self.wait(6 if green else 4)
                self.assertIn("PR #5 merged, but it", said)
                self.assertEqual("site deploy:" in said, green)
                git(self.main, "merge", "-q", "--ff-only", "origin/main")

    def test_a_head_that_cannot_be_written_down_is_not_armed(self) -> None:
        with unittest.mock.patch.object(MERGE, "put", side_effect=OSError("full")):
            self.fails(self.land, 5, text="its head could not be written down (full)")

    def test_the_merge_of_a_forks_pr_ends_no_lane_and_removes_no_worktree(self) -> None:
        jobs = MERGE.job_record
        self.land_a_change()
        pr = json.loads(json.loads(self.fake.read_text())["pr view"])
        body, at = "Lane: W1 of rerail\n", "2099-01-01T00:00:00Z"
        jobs.start("agent/claude/topic", ("rerail", "W1"), "t", {})
        jobs.save(jobs.read_all()[0][0] | {"pr": 5, "state": "review"})
        for field, state in (({}, "review"), ({"isCrossRepository": None}, "review"),
                             ({"isCrossRepository": True}, "review"), ({"isCrossRepository": False}, "merged")):  # fmt: skip
            ours = state == "merged"
            with self.subTest(field=field):
                named = {"body": body, "headRefName": "agent/claude/topic", "createdAt": at, "mergedAt": at}
                self.set(pr={**pr, **named, **field})
                with (
                    unittest.mock.patch.object(MERGE.ship_tidy, "sweep", return_value=[]) as sweep,
                    unittest.mock.patch.object(MERGE.ship_rows, "merge_event") as merged,
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(MERGE.land_wait(self.main, 5), 0)
                self.assertEqual([j["state"] for j in jobs.read_all()[0]], [state])
                self.assertEqual([c.args[1] for c in sweep.call_args_list], ["agent/claude/topic"] if ours else [])
                self.assertEqual(merged.call_args.args[2], body if ours else "")
        self.assertIn("isCrossRepository", MERGE.PR_FIELDS)

    def test_after_green_moves_the_pins_before_the_golden_warm_build(self) -> None:
        calls = unittest.mock.Mock()
        calls.update_pins.return_value = calls.warm_golden.return_value = "done"
        with (
            unittest.mock.patch.object(MERGE, "update_pins", calls.update_pins),
            unittest.mock.patch.object(MERGE.ship_tidy, "warm_golden", calls.warm_golden),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            MERGE.after_green(self.main, 5, SHA)
        call = unittest.mock.call
        self.assertEqual(calls.mock_calls, [call.update_pins(self.main), call.warm_golden(self.main)])

    def test_a_site_change_whose_merge_did_not_end_green_goes_out_with_the_next_green_merge(self) -> None:
        pending = self.root / "deploy/pending"
        for code, files, held in (
            (4, ["www/x.html"], True), (5, ["www/x.html"], True), (4, [{"message": "Not Found"}], True),
            (4, ["a.txt", "www/tests/x.py"], False), (5, ["a.txt"], False),
        ):  # fmt: skip
            with self.subTest(code=code, files=files):
                sha = self.land_a_change()
                self.set(api_repos=[raw(f) if isinstance(f, str) else f for f in files])
                self.set(run_list=[{**RED[0], "headSha": sha}] if code == 4 else [])
                with unittest.mock.patch.object(MERGE, "REGISTER_WAIT", 0):
                    said = self.wait(code)
                self.assertEqual("site deploy: skipped" in said, held)
                self.assertNotIn("site deploy: deployed", said)
                self.assertEqual(pending.exists() and pending.read_text(), held and sha + "\n")
                git(self.main, "merge", "-q", "--ff-only", "origin/main")
                sha = self.land_a_change()
                self.set(api_repos=[raw("a.txt")])
                self.assertEqual(f"site deploy: deployed {sha[:12]}" in self.wait(0), held)
                self.assertFalse(pending.exists())

    def test_a_mark_that_cannot_be_written_does_not_stop_the_wait(self) -> None:
        sha = self.land_a_change()
        self.set(run_list=[{**RED[0], "headSha": sha}], api_repos=[raw("www/x.html")])
        (self.root / "deploy").write_text("a file, no folder")
        self.assertIn("site deploy: not kept for the next merge", self.wait(4))

    def test_a_file_list_that_hangs_or_is_odd_still_gives_the_result(self) -> None:
        sha = self.land_a_change()
        self.set(run_list=[{**RED[0], "headSha": sha}], api_repos=[raw("a.txt") | {"filename": None}])
        self.assertIn("files could not be read", self.wait(4))
        with unittest.mock.patch.object(MERGE, "gh", side_effect=SHIP.ShipError("slow")) as ran:
            MERGE.leave_site(self.main, 5, sha)
        self.assertEqual(ran.call_args.kwargs["timeout"], 120)
        self.assertEqual(json.loads((self.root / "land/5.result").read_text())["code"], 4)

    def test_site_deploy_failure_or_held_lock_keeps_the_change_pending(self) -> None:
        sha = self.land_a_change("www/x.html")
        self.set(api_repos=[raw("www/x.html")])
        git(self.main, "fetch", "-q", "origin", "main")
        git(self.main, "merge", "-q", "--ff-only", "origin/main")
        with unittest.mock.patch.dict(os.environ, {"DEPLOY_EXIT": "3"}):
            self.assertIn("another deploy holds the lock", MERGE.deploy_site(self.main, 5, sha, ["www/x.html"]))
        self.assertTrue((self.root / "deploy/pending").exists())
        self.assertIn("deployed", MERGE.deploy_site(self.main, 5, sha, []))
        self.assertFalse((self.root / "deploy/pending").exists())


if __name__ == "__main__":
    unittest.main()
