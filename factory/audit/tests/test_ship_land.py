# why: the refusals of factory/ship_merge.py (make land, land-wait) and ship.py's sync-main: git in a temporary repo, gh faked

from __future__ import annotations

import argparse
import contextlib
import csv
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

_spec = importlib.util.spec_from_file_location("hart_ship_land_under_test", hartlib.root.REPO_ROOT / "factory/ship.py")
SHIP = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(SHIP)
MERGE = SHIP.ship_merge

GH_FAKE = (
    f"#!{sys.executable}\nimport json, os, sys\n"
    "calls = open(os.environ['GH_CALLS'], 'a')\ncalls.write(json.dumps(sys.argv[1:]) + '\\n')\n"
    "key = sys.argv[1] + ' ' + (sys.argv[2] if sys.argv[1] != 'api' or sys.argv[2] == 'graphql' else 'repos')\n"
    "print(json.load(open(os.environ['GH_FAKE'])).get(key, ''))\n"
)
SHA = "a" * 40
PR = {
    "number": 5, "title": "t", "state": "OPEN", "baseRefName": "main", "headRefOid": SHA, "isDraft": False,
    "body": "", "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "statusCheckRollup": [], "labels": [],
    "author": {"login": "me"}, "autoMergeRequest": {"mergeMethod": "MERGE"},
}  # fmt: skip
GREEN = [{"name": "check", "status": "COMPLETED", "conclusion": "SUCCESS", "completedAt": "1"}]
RED = [{"databaseId": 9, "status": "completed", "conclusion": "failure", "url": "u", "headSha": SHA}]


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class LandCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.main, bare = root / "main", root / "origin.git"
        git(root, "init", "-q", "--bare", "-b", "main", str(bare))
        git(root, "clone", "-q", str(bare), str(self.main))
        for k, v in (("user.email", "t@example.com"), ("user.name", "t")):
            git(self.main, "config", k, v)
        (self.main / "factory/agent").mkdir(parents=True)
        (self.main / "factory/ci").mkdir(parents=True)
        (self.main / "factory/ci/risky_paths.csv").write_text("prefix,why\n.claude/hooks/,hooks\n")
        (self.main / "www/scripts").mkdir(parents=True)
        (self.main / "www/scripts/deploy_hartrailroad.sh").write_text("exit ${DEPLOY_EXIT:-0}\n")
        (self.main / "a.txt").write_text("one\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "base")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.tree = self.main / ".claude/worktrees/topic"
        git(self.main, "worktree", "add", "-q", "-b", "agent/claude/topic", str(self.tree), "origin/main")
        shim = root / "bin"
        shim.mkdir()
        (shim / "gh").write_text(GH_FAKE)
        (shim / "gh").chmod(0o755)
        self.fake, self.calls = root / "fake.json", root / "calls.txt"
        self.calls.write_text("")
        env = {
            "PATH": f"{shim}:{os.environ['PATH']}", "GH_FAKE": str(self.fake), "GH_CALLS": str(self.calls),
            "HART_LAND_LOGS": str(root / "land"), "HART_DEPLOY_STATE": str(root / "deploy"),
            "HART_EVENTS_DIR": "off", "HART_STEP_TIMINGS_LOG": "", "HART_JOBS_FILE": str(root / "jobs.tsv"),
        }  # fmt: skip
        patch = unittest.mock.patch.dict(os.environ, env)
        patch.start()
        self.addCleanup(patch.stop)
        poll = unittest.mock.patch.object(MERGE, "POLL", 0)
        poll.start()
        self.addCleanup(poll.stop)
        self.addCleanup(os.chdir, os.getcwd())
        self.root = root
        self.set(pr=PR)

    def set(self, pr: dict | None = None, **other: object) -> None:
        data = (
            {
                "pr view": json.dumps(pr if pr is not None else json.loads(self.fake.read_text())["pr view"]),
                "run list": json.dumps([]),
                "api graphql": json.dumps([{"number": 5, "author": {"login": "me"}, "commits": {"nodes": []}}]),
                "api repos": "",
            }
            if not self.fake.exists()
            else json.loads(self.fake.read_text())
        )
        if pr is not None:
            data["pr view"] = json.dumps(pr)
        data.update({k.replace("_", " "): v if isinstance(v, str) else json.dumps(v) for k, v in other.items()})
        self.fake.write_text(json.dumps(data))

    def pr(self, **fields: object) -> None:
        self.set(pr={**PR, **fields})

    def merged(self) -> list[list[str]]:
        return [c for c in map(json.loads, self.calls.read_text().splitlines()) if c[:2] == ["pr", "merge"]]

    def fails(self, call, *args, text: str) -> None:
        with self.assertRaises(SHIP.ShipError) as ctx:
            call(self.main, *args)
        self.assertIn(text, str(ctx.exception))
        self.assertEqual(self.merged(), [])

    def test_closed_pr_and_other_base_refused(self) -> None:
        self.pr(state="CLOSED")
        self.fails(MERGE.land, 5, text="only an open PR into main")
        self.pr(baseRefName="other")
        self.fails(MERGE.land, 5, text="only an open PR into main")

    def test_red_main_refused_unless_the_title_fixes_it(self) -> None:
        self.set(run_list=RED)
        self.fails(MERGE.land, 5, text="main is red")
        self.pr(title="Fixes main red: tweak")
        self.fails(MERGE.land, 5, text="main is red")
        self.pr(title="Fixes main red: tweak", body="Fixes main red: 9")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land(self.main, 5), 0)
        self.assertEqual(self.merged(), [["pr", "merge", "5", "--auto", "--merge", "--match-head-commit", SHA]])
        self.pr(number=6, title="Fixes main red: tweak", body="Fixes main red: 9")
        with self.assertRaisesRegex(SHIP.ShipError, "already used by #5"):
            MERGE.land(self.main, 6)
        self.assertEqual(len(self.merged()), 1)

    def test_unreadable_or_in_progress_main_runs(self) -> None:
        self.set(run_list="not json")
        with self.assertRaises(SHIP.ShipError):
            MERGE.check_main_red(self.main, PR)
        running = [{"databaseId": 10, "status": "in_progress", "conclusion": "", "headSha": SHA}]
        self.set(run_list=[*running, *RED])
        self.fails(MERGE.land, 5, text="main is red")

    def test_wait_gives_five_when_the_pr_cannot_be_read(self) -> None:
        self.set(pr_view="not json")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 5)

    def test_mixed_pr_refused(self) -> None:
        commit = {"oid": "b" * 40, "messageHeadline": "work"}
        own = {"number": 5, "author": {"login": "me"}, "commits": {"nodes": [{"commit": commit}]}}
        self.set(api_graphql=[own, {**own, "number": 6}])
        self.fails(MERGE.land, 5, text="another open PR")

    def test_behind_branch_is_updated_and_stops(self) -> None:
        self.pr(mergeStateStatus="BEHIND")
        self.fails(MERGE.land, 5, text="make land again when the check is green")
        self.assertIn(["pr", "update-branch", "5"], map(json.loads, self.calls.read_text().splitlines()))

    def test_draft_waits_for_its_check_then_is_marked_ready(self) -> None:
        self.pr(isDraft=True)
        self.fails(MERGE.land, 5, text="draft and its check has not passed")
        self.pr(isDraft=True, statusCheckRollup=GREEN)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land(self.main, 5), 0)
        self.assertEqual(len(self.merged()), 1)
        self.assertIn('["pr", "ready", "5"]', self.calls.read_text())

    def lands(self, files: str, **fields: object) -> None:
        self.calls.write_text("")
        self.pr(**fields)
        self.set(api_repos=files)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land(self.main, 5), 0)
        self.assertEqual(len(self.merged()), 1)

    def test_risky_path_without_a_high_review_line_is_refused(self) -> None:
        moved_from = ".claude/hooks/x_guard.py"
        self.set(api_repos=f"factory/x_guard.py\n{moved_from}\nwww/a.html")
        self.fails(MERGE.land, 5, text="risky path(s) .claude/hooks/x_guard.py and")
        for body in (
            "Reviewed: low review in the lane workflow, 0 finding(s)", "Reviewed: high", "Reviewed: high, no findings",
            "Reviewed: 3 findings, high", "Not Reviewed: high, 3 findings", "Reviewed: high\n3 findings",
        ):  # fmt: skip
            with self.subTest(body=body):
                self.pr(body=body)
                self.fails(MERGE.land, 5, text=MERGE.REVIEWED_EXAMPLE)

    def test_risky_path_with_a_high_review_line_lands(self) -> None:
        lane = "Reviewed: high review in the lane workflow, 0 finding(s): 0 confirmed"
        for line in (MERGE.REVIEWED_EXAMPLE, lane):
            with self.subTest(line=line):
                self.lands(".claude/hooks/x_guard.py", body=f"Lane: W1c of rerail\r\n\r\n{line}\r\n")

    def test_markdown_and_dependabot_outside_github_need_no_review_line(self) -> None:
        (self.main / MERGE.RISKY_CSV).write_text("prefix,why\n.claude/hooks/,hooks\n.github/workflows/,ci\n")
        git(self.main, "commit", "-qam", "list")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.lands(".claude/hooks/a b.md")
        self.lands(".claude/hooks/x.py", author={"login": "app/dependabot"})
        self.calls.write_text("")
        self.set(api_repos=".github/workflows/check.yml")
        self.fails(MERGE.land, 5, text="risky path(s) .github/workflows/check.yml")

    def test_a_short_file_list_from_github_is_refused(self) -> None:
        self.pr(changedFiles=2)
        self.set(api_repos="www/a.html")
        self.fails(MERGE.land, 5, text="GitHub listed 1 of the 2 files")

    def test_the_risky_list_is_mains_and_an_empty_or_missing_one_is_refused(self) -> None:
        self.set(api_repos=".claude/hooks/x_guard.py")
        listed = self.main / MERGE.RISKY_CSV
        listed.write_text("prefix,why\nother/,x\n")
        self.fails(MERGE.land, 5, text="risky path(s)")
        for change, text in ((lambda: listed.write_text("prefix,why\n"), "lists no prefix"), (listed.unlink, "cannot be read")):  # fmt: skip
            change()
            git(self.main, "commit", "-qam", "list")
            git(self.main, "push", "-q", "origin", "HEAD:main")
            self.fails(MERGE.land, 5, text=text)

    def test_the_risky_command_prints_the_verdict_for_the_lane_workflow(self) -> None:
        for files, said in ((".claude/hooks/x.py", "risky: true .claude/hooks/x.py\n"), ("www/a.html", "risky: false\n")):  # fmt: skip
            self.set(api_repos=files)
            out = io.StringIO()
            os.chdir(self.main)
            with contextlib.redirect_stdout(out):
                self.assertEqual(SHIP.main(["risky", "--pr", "5"]), 0)
            self.assertEqual(out.getvalue(), said)

    def test_every_risky_prefix_matches_a_tracked_file(self) -> None:
        root = hartlib.root.REPO_ROOT
        with (root / MERGE.RISKY_CSV).open(encoding="utf-8", newline="") as f:
            prefixes = [r["prefix"] for r in csv.DictReader(f)]
        tracked = git(root, "ls-files").splitlines()
        self.assertEqual([], [p for p in prefixes if not any(t.startswith(p) for t in tracked)])
        self.assertIn(MERGE.RISKY_CSV, prefixes)

    def test_gh_never_merges_with_admin_or_squash_or_unmatched(self) -> None:
        for bad in (("--admin",), ("--squash",), ()):
            with self.assertRaises(SHIP.ShipError):
                SHIP.gh(self.main, "pr", "merge", "5", "--auto", "--merge", *bad)
        for bad in ("-X", "--method=PUT", "-XPUT", "--raw-field", "--field", "-f"):
            with self.assertRaises(SHIP.ShipError):
                SHIP.gh(self.main, "api", "repos/x/y/pulls/5/merge", bad, "PUT")
        with self.assertRaises(SHIP.ShipError):
            SHIP.gh(self.main, "api", "graphql", "-f", "query=mutation{mergePullRequest(input:{})}")

    def test_wait_ends_one_when_nothing_merged(self) -> None:
        self.pr(state="CLOSED")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 1)
        self.assertEqual(json.loads((self.root / "land/5.result").read_text())["code"], 1)

    def land_a_change(self, name: str = "a.txt") -> str:
        (self.main / name).write_text("two\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "merged work")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        sha = git(self.main, "rev-parse", "HEAD")
        git(self.main, "reset", "-q", "--hard", "HEAD~1")
        self.pr(state="MERGED", mergeCommit={"oid": sha})
        self.set(
            run_list=[{"databaseId": 9, "status": "completed", "conclusion": "success", "url": "u", "headSha": sha}]
        )
        return sha

    def test_wait_green_fast_forwards_main_and_ends_zero(self) -> None:
        sha = self.land_a_change()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 0)
        self.assertEqual(git(self.main, "rev-parse", "HEAD"), sha)
        self.assertIn("main green", (self.root / "land/5.log").read_text())

    def test_after_green_moves_the_pins_before_the_golden_warm_build(self) -> None:
        calls = unittest.mock.Mock()
        calls.update_pins.return_value = calls.warm_golden.return_value = "done"
        with (
            unittest.mock.patch.object(MERGE.ship_tidy, "update_pins", calls.update_pins),
            unittest.mock.patch.object(MERGE.ship_tidy, "warm_golden", calls.warm_golden),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            MERGE.after_green(self.main, 5, SHA)
        call = unittest.mock.call
        self.assertEqual(calls.mock_calls, [call.update_pins(self.main), call.warm_golden(self.main)])

    def test_wait_red_main_ends_four(self) -> None:
        sha = self.land_a_change()
        self.set(run_list=[{**RED[0], "headSha": sha}])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(MERGE.land_wait(self.main, 5), 4)

    def test_site_deploy_failure_or_held_lock_keeps_the_change_pending(self) -> None:
        sha = self.land_a_change("www/x.html")
        self.set(api_repos="www/x.html")
        git(self.main, "fetch", "-q", "origin", "main")
        git(self.main, "merge", "-q", "--ff-only", "origin/main")
        with unittest.mock.patch.dict(os.environ, {"DEPLOY_EXIT": "3"}):
            self.assertIn("another deploy holds the lock", MERGE.deploy_site(self.main, 5, sha, ["www/x.html"]))
        self.assertTrue((self.root / "deploy/pending").exists())
        self.assertIn("deployed", MERGE.deploy_site(self.main, 5, sha, []))
        self.assertFalse((self.root / "deploy/pending").exists())

    def test_fast_forward_refuses_a_dirty_file_and_names_its_full_path(self) -> None:
        self.land_a_change("b.txt")
        (self.main / "a.txt").write_text("dirty\n")
        self.assertIn("changes ['a.txt']", MERGE.fast_forward(self.main))

    def test_ready_default_file_list_keeps_the_first_unstaged_path(self) -> None:
        (self.tree / "a.txt").write_text("two\n")
        (self.tree / "n.txt").write_text("new\n")
        args = argparse.Namespace(files="", body_file="", msg_file="")
        self.assertEqual(SHIP.change_files(self.tree, args), ["a.txt", "n.txt"])

    def test_paths_after_a_double_dash_has_no_trailing_newline(self) -> None:
        self.assertEqual(SHIP.paths(self.tree, "ls-files", "--cached", "--", "a.txt"), ["a.txt"])

    def test_link_and_init_links_the_mirrors(self) -> None:
        (self.main / "media").mkdir()
        SHIP.link_and_init(self.tree, self.main)
        self.assertTrue((self.tree / "media").is_symlink())

    def sync(self, *args: str) -> tuple[int, str]:
        os.chdir(self.tree)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return SHIP.main(["sync-main", *args]), out.getvalue()

    def diverge(self) -> None:
        (self.tree / "a.txt").write_text("tree\n")
        git(self.tree, "commit", "-qam", "tree side")
        (self.main / "a.txt").write_text("main\n")
        git(self.main, "commit", "-qam", "main side")
        git(self.main, "push", "-q", "origin", "HEAD:main")

    def test_sync_main_refuses_the_main_checkout_and_main(self) -> None:
        os.chdir(self.main)
        self.assertEqual(SHIP.main(["sync-main"]), 1)
        git(self.tree, "checkout", "-q", "--detach")
        code, text = self.sync()
        self.assertEqual(code, 1)
        self.assertIn("merges into a lane's branch only", text)

    def test_sync_main_conflict_continue_and_abort(self) -> None:
        self.diverge()
        code, text = self.sync()
        self.assertEqual((code, "a.txt" in text), (1, True))
        self.assertIn("a merge is in progress", self.sync()[1])
        code, text = self.sync("--continue")
        self.assertEqual((code, "a.txt" in text), (1, True))
        self.assertEqual(self.sync("--abort")[0], 0)
        self.assertEqual(self.sync("--abort")[0], 1)
        self.sync()
        (self.tree / "a.txt").write_text("both\n")
        self.assertEqual(self.sync("--continue")[0], 0)

    def test_sync_main_refuses_uncommitted_changes(self) -> None:
        (self.tree / "a.txt").write_text("edited\n")
        code, text = self.sync()
        self.assertEqual((code, "commit them first" in text), (1, True))

    def test_sync_main_continue_refuses_a_file_left_as_the_merge_stopped(self) -> None:
        git(self.main, "rm", "-q", "a.txt")
        git(self.main, "commit", "-qm", "main deletes it")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        (self.tree / "a.txt").write_text("tree\n")
        git(self.tree, "commit", "-qam", "tree edits it")
        self.assertEqual(self.sync()[0], 1)
        code, text = self.sync("--continue")
        self.assertEqual((code, "unchanged since the merge stopped" in text), (1, True))
        self.assertEqual(self.sync("--continue", "--keep", "a.txt")[0], 0)

    def test_sync_main_clean_merge(self) -> None:
        (self.main / "b.txt").write_text("b\n")
        git(self.main, "add", "b.txt")
        git(self.main, "commit", "-qm", "b")
        git(self.main, "push", "-q", "origin", "HEAD:main")
        self.assertEqual(self.sync()[0], 0)
        self.assertTrue((self.tree / "b.txt").exists())


if __name__ == "__main__":
    unittest.main()
