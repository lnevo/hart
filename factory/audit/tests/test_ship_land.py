# why: what make land refuses before it arms a PR (factory/ship_merge.py), and the risky list it reads

from __future__ import annotations

import contextlib
import csv
import io
import json
import unittest
import unittest.mock

from repo_template import git_in as git
from ship_land_case import GREEN, HOOK, MERGE, PR, RED, SHA, SHIP, LandCase, raw
import hartlib.root  # noqa: E402


class LandRefusals(LandCase):
    def test_a_closed_held_or_conflicting_pr_or_another_base_is_refused(self) -> None:
        base, conflict = "only an open PR into main", "conflicts with main"
        for field, value, text in (
            ("state", "CLOSED", base), ("baseRefName", "other", base), ("labels", [{"name": "hold"}], "is held"),
            ("mergeable", "CONFLICTING", conflict), ("mergeStateStatus", "DIRTY", conflict),
        ):  # fmt: skip
            with self.subTest(field=field):
                self.pr(**{field: value})
                self.fails(self.land, 5, text=text)

    def test_red_main_refused_unless_the_branch_is_its_fix(self) -> None:
        self.set(run_list=RED)
        self.fails(self.land, 5, text="main is red")
        self.pr(headRefName="agent/claude/main-red-8")
        self.fails(self.land, 5, text="main is red")
        self.pr(headRefName="agent/claude/main-red-9")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.land(self.main, 5), 0)
        self.assertEqual(self.merged(), [["pr", "merge", "5", "--auto", "--merge", "--match-head-commit", SHA]])

    def test_only_a_run_of_main_that_ended_green_lets_a_pr_through(self) -> None:
        waits, green = (
            {**RED[0], "status": s, "conclusion": c} for s, c in (("waiting", ""), ("completed", "success"))
        )
        for ended in ("failure", "cancelled", "timed_out", "startup_failure", "action_required"):
            with self.subTest(ended=ended):
                self.set(run_list=[waits, {**RED[0], "conclusion": ended}, green])
                self.fails(self.land, 5, text="main is red (run 9")
        self.set(run_list=[waits, green, *RED])
        MERGE.check_main_red(self.main, PR)

    def test_unreadable_or_in_progress_main_runs(self) -> None:
        self.set(run_list="not json")
        with self.assertRaises(SHIP.ShipError):
            MERGE.check_main_red(self.main, PR)
        running = [{"databaseId": 10, "status": "in_progress", "conclusion": "", "headSha": SHA}]
        self.set(run_list=[*running, *RED])
        self.fails(self.land, 5, text="main is red")

    def test_mixed_pr_refused(self) -> None:
        commit = {"oid": "b" * 40, "messageHeadline": "work"}
        own = {"number": 5, "author": {"login": "me"}, "commits": {"nodes": [{"commit": commit}]}}
        self.set(api_graphql=[own, {**own, "number": 6}])
        self.fails(self.land, 5, text="another open PR")

    def test_only_a_real_merge_of_main_is_left_out_of_the_comparison(self) -> None:
        for headline in ("Merge branch 'main' into x", "Merge remote-tracking branch 'origin/main'"):
            for parents, shared in ((1, ["b" * 40]), (2, [])):
                with self.subTest(headline=headline, parents=parents):
                    commit = {"oid": "b" * 40, "messageHeadline": headline, "parents": {"totalCount": parents}}
                    own = {"number": 5, "author": {"login": "me"}, "commits": {"nodes": [{"commit": commit}]}}
                    self.set(api_graphql=[own, {**own, "number": 6}])
                    self.assertEqual(MERGE.mixed(self.main, 5), shared)
        asked = [c for c in map(json.loads, self.calls.read_text().splitlines()) if c[1] == "graphql"]
        self.assertIn("messageHeadline parents{totalCount}", " ".join(asked[0]))

    def test_behind_branch_is_updated_and_stops(self) -> None:
        self.pr(mergeStateStatus="BEHIND")
        self.fails(self.land, 5, text="make land again when the check is green")
        self.assertIn(["pr", "update-branch", "5"], map(json.loads, self.calls.read_text().splitlines()))

    def test_draft_waits_for_its_check_then_is_marked_ready(self) -> None:
        self.pr(isDraft=True, statusCheckRollup=[GREEN[0] | {"conclusion": "FAILURE"}])
        self.fails(self.land, 5, text="draft and its check ended FAILURE")
        self.pr(isDraft=True)
        green = lambda _: self.pr(isDraft=True, statusCheckRollup=GREEN)  # noqa: E731
        with (
            contextlib.redirect_stdout(io.StringIO()),
            unittest.mock.patch.object(MERGE.time, "sleep", side_effect=green) as slept,
        ):
            self.assertEqual(self.land(self.main, 5), 0)
        slept.assert_called_once()
        self.assertEqual(len(self.merged()), 1)
        self.assertIn('["pr", "ready", "5"]', self.calls.read_text())

    def test_a_head_older_than_the_branch_is_waited_out(self) -> None:
        tip = self.elsewhere("refs/heads/agent/claude/t", "a.txt", "pushed\n")
        failed = [GREEN[0] | {"conclusion": "FAILURE"}]
        self.pr(isDraft=True, statusCheckRollup=failed)
        with contextlib.redirect_stdout(io.StringIO()), unittest.mock.patch.object(MERGE, "HEAD_WAIT", -1):
            self.fails(self.land, 5, text=f"its branch is at {tip[:12]}: nothing armed")
        caught_up = lambda _: self.pr(headRefOid=tip, isDraft=True, statusCheckRollup=GREEN)  # noqa: E731
        with (
            contextlib.redirect_stdout(io.StringIO()),
            unittest.mock.patch.object(MERGE.time, "sleep", side_effect=caught_up) as slept,
        ):
            self.assertEqual(self.land(self.main, 5), 0)
        slept.assert_called_once()
        self.assertEqual([c[-1] for c in self.merged()], [tip])

    def test_a_pending_rerun_is_the_newest_check(self) -> None:
        old = GREEN[0] | {"startedAt": "2026-12-30T10:00:00Z", "completedAt": "2026-12-30T10:10:00Z"}
        for zero in ("0001-01-01T00:00:00Z", "", None):
            new = {"name": "check", "status": "QUEUED", "conclusion": "", "startedAt": zero, "completedAt": zero}
            self.assertEqual(MERGE.check_state({"statusCheckRollup": [new, old]}), ("QUEUED", ""))

    def test_markdown_and_dependabot_outside_github_need_no_review_line(self) -> None:
        (self.main / MERGE.RISKY_CSV).write_text("prefix,why\n.claude/hooks/,hooks\n.github/workflows/,ci\n")
        git(self.main, "commit", "-qam", "list")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.lands(".claude/hooks/a b.md")
        bot, its = {"login": "app/dependabot"}, {"sha": SHA, "author": {"login": "dependabot[bot]"}, "m": "a\u2028b"}
        self.set(api_commits=[its])
        self.lands(".claude/hooks/x.py", author=bot)
        self.refused(".github/workflows/check.yml", author=bot, text="risky path(s) .github/workflows/check.yml")
        mine = {"sha": "b" * 40, "author": {"login": "me"}}
        for name, commits in (
            ("a person's commit", [mine, its]), ("no login", [{**mine, "author": None}, its]), ("no commit", []),
            ("not the head", [{**its, "sha": "b" * 40}]), ("no list", "not json"),
        ):  # fmt: skip
            with self.subTest(name=name):
                self.set(api_commits=commits)
                self.refused(".claude/hooks/x.py", author=bot, text="risky path(s) .claude/hooks/x.py")

    def test_an_incomplete_file_list_from_github_is_refused(self) -> None:
        moved = raw("www/b.html", old="www/a.html")
        self.lands(moved)
        self.refused(moved, changedFiles=2, text="GitHub listed 1 of the 2 files")
        for total in (None, "1", True):
            with self.subTest(total=total):
                self.refused(moved, changedFiles=total, text="GitHub gave no file count")
        self.refused(moved, changedFiles=3001, text="split the PR")
        self.refused({"message": "Not Found"}, text="cannot be read from GitHub")

    def test_the_risky_list_is_the_one_on_origins_main(self) -> None:
        listed = self.main / MERGE.RISKY_CSV
        listed.write_text("prefix,why\nother/,x\n")
        git(self.main, "commit", "-qam", "a list without the hooks")
        git(self.main, "branch", "origin/main")
        self.refused(HOOK, text="risky path(s)")

    def test_a_row_added_to_main_since_the_last_fetch_counts(self) -> None:
        for prefix, call in (("b/", lambda: self.fails(self.land, 5, text="risky path(s) b/x.py")),
                             ("c/", lambda: self.assertEqual("risky: true c/x.py\n", self.risky()))):  # fmt: skip
            self.elsewhere("refs/heads/main", MERGE.RISKY_CSV, f"prefix,why\n{prefix},new\n")
            self.changes(f"{prefix}x.py")
            call()

    def test_a_broken_risky_list_is_refused(self) -> None:
        hooks = ".claude/hooks/,hooks\n"
        for text in (
            "", "prefix,why\n", hooks, f'prefix,why\nb/,"open\n{hooks}', f'prefix,why\n"b/,x\n{hooks}c/",y\n',
            f"prefix,why\nb/\n{hooks}", f"prefix,why\nb/,\n{hooks}", f"prefix,why\n,x\n{hooks}",
            f"prefix,why\nb/,x,y\n{hooks}", f"prefix,why\n\n{hooks}",
        ):  # fmt: skip
            with self.subTest(text=text):
                self.elsewhere("refs/heads/main", MERGE.RISKY_CSV, text)
                self.refused("www/a.html", text="on origin/main cannot be read")
        for path in ('.claude/hooks/"', "'.claude/hooks/'"):
            with self.subTest(path=path):
                self.elsewhere("refs/heads/main", MERGE.RISKY_CSV, f"prefix,why\nb/,x\n{path},hooks\n")
                self.refused("www/a.html", text="line 3")
        git(self.root / "other", "rm", "-q", MERGE.RISKY_CSV)
        git(self.root / "other", "commit", "-qm", "gone")
        git(self.root / "other", "push", "-q", "origin", "HEAD:main")
        self.refused("www/a.html", text="on origin/main cannot be read")

    def test_the_risky_command_prints_the_verdict_for_the_lane_workflow(self) -> None:
        for name, said in ((HOOK, f"risky: true {HOOK}\n"), ("www/a.html", "risky: false\n")):
            self.changes(name)
            self.assertEqual(self.risky(), said)

    def test_every_risky_prefix_matches_a_tracked_file(self) -> None:
        root = hartlib.root.REPO_ROOT
        with (root / MERGE.RISKY_CSV).open(encoding="utf-8", newline="") as f:
            prefixes = [r["prefix"] for r in csv.DictReader(f)]
        tracked = git(root, "ls-files").splitlines()
        self.assertEqual([], [p for p in prefixes if not any(t.startswith(p) for t in tracked)])
        pi_scripts = {
            "jmri/layouts/hart/scripts/speedmatch/drop_job.sh", "jmri/scripts/pull_tables_pi.sh",
            "ops/hart-ops/bin/pull_ops.sh", "ops/hart-ops/bin/pull_roster.sh",
        }  # fmt: skip
        self.assertLessEqual({MERGE.RISKY_CSV, *pi_scripts}, set(prefixes))


if __name__ == "__main__":
    unittest.main()
