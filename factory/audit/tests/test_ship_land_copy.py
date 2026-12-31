# why: the copy of main a landing runs, and what ship.py does in a checkout (sync-main, links)

from __future__ import annotations

import argparse
import os
import unittest
import unittest.mock

from repo_template import git_in as git
from ship_land_case import HOOK, MERGE, PR, PULL, SHIP, LandCase


class LandCopy(LandCase):
    def test_the_code_of_origins_main_lands(self) -> None:
        self.main_holds_the_real_code()
        own = "import sys\nsys.exit('not the code of main')\n"
        for name in ("ship.py", "ship_merge.py", "repo/job_record.py", "agent/ship_merge.py", "land/json.py"):
            (self.main / "factory" / name).write_text(own)
        for name in ("subprocess.py", "ship_merge.py", "job_record.py", "main.tar"):
            (self.main / name).write_text(own)
        self.refuses_the_hook(PYTHONPATH=str(self.main))
        self.changes("www/a.html")
        done = self.lands_from_the_checkout(PYTHONPATH=str(self.main))
        self.assertEqual((done.returncode, len(self.merged())), (0, 1), done.stdout + done.stderr)

    def test_a_landing_reads_main_as_one_commit(self) -> None:
        self.main_holds_the_real_code()
        self.elsewhere("refs/heads/newer", MERGE.RISKY_CSV, "prefix,why\nother/,x\n")
        self.refuses_the_hook(GH_MEANWHILE="git fetch -q origin && git push -q origin origin/newer:main")

    def test_every_comparison_reads_the_commit_of_the_landing(self) -> None:
        began = git(self.main, "rev-parse", "HEAD")
        reviewed = self.elsewhere(PULL, "a.txt", "ours\n")
        newer = self.elsewhere("refs/heads/main", HOOK, "main's\n")
        head = self.elsewhere(PULL, "", "", merge="refs/heads/main")
        git(self.main, "fetch", "-q", "origin", f"+refs/heads/main:{MERGE.MAIN_REF}", PULL)
        commit = {"oid": newer, "messageHeadline": "work"}
        own = {"number": 5, "author": {"login": "me"}, "commits": {"nodes": [{"commit": commit}]}}
        self.set(api_graphql=[own, {**own, "number": 6}])
        for at, shared, late in ((began, [newer], f"{HOOK} changed after"), (newer, [], "")):
            with self.subTest(at=at), unittest.mock.patch.dict(os.environ, HART_LAND_COMMIT=at):
                self.assertEqual(MERGE.mixed(self.main, 5), shared)
                said = MERGE.since_review(self.main, {**PR, "headRefOid": head}, reviewed)
                self.assertEqual(said[: len(late) or None], late)

    def test_a_landing_reads_this_repository(self) -> None:
        self.main_holds_the_real_code()
        mirror, stale = self.root / "mirror.git", self.root / "stale"
        git(self.root, "clone", "-q", "--bare", str(self.root / "origin.git"), str(mirror))
        git(self.root, "clone", "-q", str(mirror), str(stale))
        (stale / MERGE.RISKY_CSV).write_text("prefix,why\nother/,x\n")
        git(stale, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "other list")
        git(stale, "push", "-q", "origin", "HEAD:main")
        self.refuses_the_hook(GIT_DIR=str(stale / ".git"))

    def test_a_landing_reads_the_objects_as_committed(self) -> None:
        self.main_holds_the_real_code()
        other = self.root / "other.py"
        other.write_text("import sys\nsys.exit('not the code of main')\n")
        blob = git(self.main, "hash-object", "-w", str(other))
        git(self.main, "replace", git(self.main, "rev-parse", "HEAD:factory/ship_merge.py"), blob)
        self.refuses_the_hook()

    def test_the_copy_of_main_is_exact_and_its_exit_code_is_passed_on(self) -> None:
        self.main_holds_the_real_code()
        said = "import os, sys\nraw = open(__file__, 'rb').read()\n"
        said += "print(os.environ['HART_LAND_COMMIT'], sys.argv[1:], sys.flags.isolated, raw.count(b'\\r'), os.environ.get('GH_REPO'))\nsys.exit(7)\n"
        commit = self.elsewhere("refs/heads/main", "factory/ship.py", said)
        git(self.main, "config", "core.autocrlf", "true")
        done = self.lands_from_the_checkout(GH_REPO="o/other")
        self.assertEqual((done.returncode, done.stdout), (7, f"{commit} ['land', '--pr', '5'] 1 0 None\n"), done.stderr)

    def test_a_landing_not_started_by_make_land_is_refused(self) -> None:
        self.fails(MERGE.land, 5, text="start it with make land PR=N")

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

    def test_sync_main_keeps_uncommitted_work_through_an_abort(self) -> None:
        self.diverge()
        work = {HOOK: "mine\n", "new.txt": "new\n"}
        for name, text in work.items():
            (self.tree / name).write_text(text)
        self.assertIn("stopped on 1 conflicted", self.sync()[1])
        git(self.tree, "add", *work)
        self.assertEqual(self.sync("--abort")[0], 0)
        self.assertEqual({name: (self.tree / name).read_text() for name in work}, work)
        (self.tree / "a.txt").write_text("edited\n")
        code, text = self.sync()
        self.assertEqual((code, "commit these files" in text, text.endswith("\n  a.txt\n")), (1, True, True))
        self.assertEqual((self.tree / "a.txt").read_text(), "edited\n")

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
