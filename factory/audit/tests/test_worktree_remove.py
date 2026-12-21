"""make wt-rm removes one named worktree only through the sweep's checks (wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", "factory/agent")
from worktrees_case import WT, sh  # noqa: E402
import worktree_patch  # noqa: E402
import worktree_remove  # noqa: E402
import worktree_git  # noqa: E402
import worktree_rescue_head  # noqa: E402

IDENT = ("-c", "user.email=t@example.invalid", "-c", "user.name=t")
BRANCH = "agent/claude/x"


class RemoveNamed(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = os.path.realpath(tmp.name)
        self.main = self.base + "/repo"
        sh("git", "init", "-q", "-b", "main", self.main, cwd=self.base)
        sh("git", *IDENT, "commit", "-q", "--allow-empty", "-m", "init", cwd=self.main)
        self.wt = self.main + "/.claude/worktrees/x"
        sh("git", "worktree", "add", "-q", "-b", BRANCH, self.wt, cwd=self.main)
        Path(self.wt, "f.txt").write_text("work\n")
        sh("git", "add", "f.txt", cwd=self.wt)
        sh("git", *IDENT, "commit", "-q", "-m", "work", cwd=self.wt)
        self.enterContext(mock.patch.dict(os.environ, {"HART_EVENTS_DIR": "off"}))  # why: never the real event log
        self.enterContext(mock.patch.object(WT, "ROOT", Path(self.main)))

    def remove(
        self, target: str, force_lock: bool = False, cwd: str | None = None, save_patch: bool = False, busy=None
    ) -> tuple[bool, str]:
        idle = busy or WT.Busy(
            [], me=os.getpid()
        )  # why: no process scan; a test's own processes never sit in the tmp folder
        self.patches = Path(self.base, "patches")
        return worktree_remove.remove_named(
            WT, target, worktree_remove.Lift(force_lock, self.patches if save_patch else False), cwd or self.base, idle
        )

    def push_branch(self) -> None:
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        sh("git", "update-ref", f"refs/remotes/origin/{BRANCH}", head, cwd=self.main)

    def branch(self) -> str:
        return sh("git", "branch", "--list", BRANCH, cwd=self.main)

    def lock(self, reason: str) -> None:
        sh("git", "worktree", "lock", "--reason", reason, self.wt, cwd=self.main)

    def add_submodule(self) -> str:
        src = self.base + "/subsrc"
        sh("git", "init", "-q", "-b", "main", src, cwd=self.base)
        sh("git", *IDENT, "commit", "-q", "--allow-empty", "-m", "s", cwd=src)
        sh("git", "-c", "protocol.file.allow=always", "submodule", "add", "-q", src, "ext/sub", cwd=self.wt)
        sh("git", *IDENT, "commit", "-q", "-m", "submodule", cwd=self.wt)
        return self.wt + "/ext/sub"

    def test_the_main_checkout_is_refused(self) -> None:
        for target in (self.main, self.main + "/"):
            removed, line = self.remove(target)
            self.assertFalse(removed)
            self.assertIn("main checkout", line)
        self.assertTrue(os.path.isdir(self.main + "/.git"))

    def test_a_path_git_does_not_list_is_refused(self) -> None:
        os.makedirs(self.main + "/.claude/worktrees/plain")
        for target in ("plain", self.base, "", "nosuch"):
            with self.subTest(target=target):
                removed, line = self.remove(target)
                self.assertFalse(removed)
                self.assertTrue("no worktree" in line, line)
        self.assertTrue(os.path.isdir(self.main + "/.claude/worktrees/plain"))

    def test_the_current_worktree_is_refused(self) -> None:
        os.makedirs(self.wt + "/sub")
        removed, line = self.remove("x", cwd=self.wt + "/sub")
        self.assertFalse(removed)
        self.assertIn("current folder", line)
        self.assertTrue(os.path.isdir(self.wt))

    def test_uncommitted_or_untracked_changes_are_refused(self) -> None:
        Path(self.wt, "notes.md").write_text("work\n")
        removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertIn("uncommitted or untracked", line)
        self.assertTrue(Path(self.wt, "notes.md").exists())

    def save_remove(self, open_branches=frozenset(), **kw) -> tuple[bool, str]:
        with mock.patch.object(worktree_patch.worktree_rules, "open_branches", return_value=open_branches):
            return self.remove("x", save_patch=True, **kw)

    def test_save_patch_writes_the_changes_then_removes(self) -> None:
        Path(self.wt, "f.txt").write_text("changed\n")
        Path(self.wt, "new.txt").write_text("fresh\n")
        self.push_branch()
        base = sh("git", "rev-parse", "HEAD~1", cwd=self.wt)
        sh("git", "update-ref", "refs/remotes/origin/main", base, cwd=self.main)
        subject = sh("git", "log", "-1", "--format=%H %s", cwd=self.wt)
        removed, line = self.save_remove()
        self.assertTrue(removed, line)
        self.assertFalse(os.path.exists(self.wt))
        (patch,) = self.patches.glob("x-*.patch")
        text = patch.read_text()
        self.assertIn("+changed", text)
        self.assertIn("+fresh", text)
        (notes,) = self.patches.glob("x-*-commits.txt")
        self.assertIn("new.txt", notes.read_text())
        self.assertTrue(notes.read_text().endswith(f"commits not on origin/main:\n{subject}\n"), notes.read_text())
        self.assertIn(str(patch), line)

    def test_save_patch_refuses_an_untracked_git_repository(self) -> None:
        nested = self.wt + "/nested"
        sh("git", "init", "-q", "-b", "main", nested, cwd=self.base)
        Path(nested, "only-here.txt").write_text("work\n")
        sh("git", "add", "only-here.txt", cwd=nested)
        sh("git", *IDENT, "commit", "-q", "-m", "nested", cwd=nested)
        self.push_branch()
        removed, line = self.save_remove()
        self.assertFalse(removed)
        self.assertIn("git repositories are not saved: nested", line)
        self.assertTrue(Path(nested, "only-here.txt").exists())
        self.assertFalse(self.patches.exists())

    def test_save_patch_keeps_a_dotted_folder_name_and_numbers_a_second_save(self) -> None:
        dotted = self.base + "/plan-5.3f"
        os.rename(self.wt, dotted)  # why: git still works in a moved worktree; only the folder name matters here
        self.addCleanup(os.rename, dotted, self.wt)
        tree = types.SimpleNamespace(path=dotted, branch=BRANCH)
        names = []
        for n in range(2):
            Path(dotted, "f.txt").write_text(f"changed {n}\n")
            saved, why = worktree_patch.save(tree, self.main, home=Path(self.base, "patches"))
            self.assertIsNone(why)
            self.assertTrue(saved.patch.exists())
            names.append(saved.patch.name)
        stamp = names[0].removeprefix("plan-5.3f-").removesuffix(".patch")
        self.assertEqual(names, [f"plan-5.3f-{stamp}.patch", f"plan-5.3f-{stamp}-2.patch"])

    def test_save_patch_writes_a_staged_version_edited_again(self) -> None:
        for key, value in (("diff.noprefix", "true"), ("color.ui", "always"), ("diff.external", "false")):
            sh("git", "config", key, value, cwd=self.main)  # why: the patches must still apply
        Path(self.wt, "f.txt").write_text("staged\n")
        sh("git", "add", "f.txt", cwd=self.wt)
        Path(self.wt, "f.txt").write_text("edited after\n")
        self.push_branch()
        removed, line = self.save_remove()
        self.assertTrue(removed, line)
        (patch,) = self.patches.glob("x-*[0-9].patch")
        (staged,) = self.patches.glob("x-*-staged.patch")
        self.assertIn("+edited after", patch.read_text())
        self.assertIn("+staged", staged.read_text())
        self.assertNotIn("edited after", staged.read_text())
        for made in (patch, staged):
            self.assertIn("--- a/f.txt\n+++ b/f.txt\n", made.read_text())
            self.assertNotIn("\x1b[", made.read_text())
        self.assertIn(str(staged), line)

    def test_save_patch_writes_no_staged_file_when_the_index_matches(self) -> None:
        Path(self.wt, "f.txt").write_text("staged\n")
        sh("git", "add", "f.txt", cwd=self.wt)
        self.push_branch()
        removed, line = self.save_remove()
        self.assertTrue(removed, line)
        self.assertEqual(list(self.patches.glob("*-staged.patch")), [])

    def test_without_the_flag_changes_still_refuse(self) -> None:
        Path(self.wt, "new.txt").write_text("fresh\n")
        removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertFalse(self.patches.exists())

    def test_save_patch_refuses_an_open_pr_and_a_lock(self) -> None:
        Path(self.wt, "new.txt").write_text("fresh\n")
        removed, line = self.save_remove(open_branches=frozenset({BRANCH}))
        self.assertFalse(removed)
        self.assertIn("open PR", line)
        removed, line = self.save_remove(open_branches=None)
        self.assertFalse(removed)
        self.lock("claude agent x (pid 1)")
        with mock.patch.object(WT, "lock_held", return_value=True):
            removed, line = self.save_remove()
        self.assertFalse(removed)
        self.assertIn("locked", line)
        self.assertTrue(Path(self.wt, "new.txt").exists())
        self.assertFalse(self.patches.exists())

    def test_save_patch_refuses_a_process_in_the_tree(self) -> None:
        Path(self.wt, "new.txt").write_text("fresh\n")
        busy = WT.Busy([(os.getpid() + 1, self.wt)], me=os.getpid(), procs=lambda: {})
        removed, line = self.save_remove(busy=busy)
        self.assertFalse(removed)
        self.assertIn("in use", line)
        self.assertTrue(Path(self.wt, "new.txt").exists())

    def test_save_patch_refuses_a_large_untracked_file(self) -> None:
        with mock.patch.object(worktree_patch, "MAX_UNTRACKED", 10):
            Path(self.wt, "big.bin").write_bytes(b"x" * 100)
            removed, line = self.save_remove()
        self.assertFalse(removed)
        self.assertIn("big.bin", line)
        self.assertTrue(Path(self.wt, "big.bin").exists())

    def ignore(self, *patterns: str) -> None:
        Path(self.main, ".git/info/exclude").write_text("".join(f"{p}\n" for p in patterns))

    def test_gitignored_work_is_refused_and_kept(self) -> None:
        self.ignore("*.log", "/media", "/.claude/progress/")
        Path(self.wt, "run.log").write_text("work\n")
        os.makedirs(self.wt + "/media")  # why: a real folder, not the mirror link, holds the worktree's own files
        Path(self.wt, "media/photo.jpg").write_text("work\n")
        os.makedirs(self.wt + "/.claude/progress/raw")
        Path(self.wt, ".claude/progress/raw/data.txt").write_text("work\n")
        self.push_branch()
        removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertIn("gitignored files that removal would delete", line)
        for name in ("run.log", "media", ".claude/progress/raw"):
            self.assertIn(name, line)
        self.assertTrue(Path(self.wt, "run.log").exists())

    def write_outputs(self, *names: str) -> None:
        for name in names:
            os.makedirs(os.path.dirname(f"{self.wt}/{name}"), exist_ok=True)
            Path(self.wt, name).write_text("built\n")

    def test_every_regenerable_output_is_a_gitignore_line_of_the_repo(self) -> None:
        lines = set((hartlib.root.find_root(__file__) / ".gitignore").read_text().splitlines())
        self.assertEqual([rel for rel in worktree_git.regenerable() if f"/{rel}" not in lines], [])

    def test_only_regenerable_build_outputs_do_not_block_removal(self) -> None:
        self.ignore(*(f"/{rel}" for rel in worktree_git.regenerable()))
        self.write_outputs(*worktree_git.regenerable())
        self.push_branch()
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        self.assertFalse(os.path.exists(self.wt))

    def test_a_regenerable_output_beside_other_ignored_work_keeps_it_and_names_only_that_work(self) -> None:
        self.ignore("/docs/pipeline-map/index.html", "/www/library/pipeline-map.html", "*.log")
        self.write_outputs("docs/pipeline-map/index.html", "www/library/pipeline-map.html", "run.log")
        self.push_branch()
        removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertTrue(line.endswith("it has gitignored files that removal would delete: run.log"), line)
        self.assertTrue(Path(self.wt, "docs/pipeline-map/index.html").exists())

    def test_a_regenerable_output_beside_uncommitted_tracked_changes_keeps_it(self) -> None:
        self.ignore("/docs/INDEX.md")
        self.write_outputs("docs/INDEX.md")
        Path(self.wt, "f.txt").write_text("edited\n")
        self.push_branch()
        removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertIn("uncommitted or untracked", line)
        self.assertEqual(Path(self.wt, "f.txt").read_text(), "edited\n")

    def test_mirror_links_caches_and_progress_notes_do_not_block_removal(self) -> None:
        self.ignore("/media", "__pycache__/", "/.claude/progress/")
        os.symlink(self.main, self.wt + "/media")
        os.makedirs(self.wt + "/tools/__pycache__")
        Path(self.wt, "tools/__pycache__/a.pyc").write_text("x")
        os.makedirs(self.wt + "/.claude/progress")
        Path(self.wt, ".claude/progress/process-engineer-x.md").write_text("note\n")
        self.push_branch()
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        self.assertFalse(os.path.exists(self.wt))
        self.assertTrue(Path(self.main, ".claude/progress/process-engineer-x.md").exists())

    def test_a_live_lock_is_refused_naming_its_pid_until_force_lock(self) -> None:
        reason = f"claude agent agent-x (pid {os.getpid()})"
        self.lock(reason)
        removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertIn(f"pid {os.getpid()}, which is still running", line)
        self.assertIn("FORCE_LOCK=1", line)
        self.assertTrue(os.path.isdir(self.wt))
        self.push_branch()
        removed, line = self.remove("x", force_lock=True)
        self.assertTrue(removed, line)
        self.assertFalse(os.path.exists(self.wt))

    def test_a_dead_sessions_lock_binds_until_idle_then_lifts_without_force_lock(self) -> None:
        self.lock("claude agent agent-x (pid 111 start Sat Nov 21 14:25:32 2026)")
        self.push_branch()
        with (
            mock.patch.object(WT, "pid_running", return_value=False),
            mock.patch.object(WT, "idle_since", return_value=None),
        ):
            removed, line = self.remove("x")
        self.assertFalse(removed)  # why: a gone session's lock still binds until the worktree sat an hour (lock_held)
        self.assertIn("pid 111, which has exited", line)
        with mock.patch.object(WT, "lock_held", return_value=False):
            removed, line = self.remove("x")
        self.assertTrue(removed, line)

    def test_a_submodule_with_an_unpushed_commit_is_kept(self) -> None:
        sub = self.add_submodule()
        sh("git", *IDENT, "commit", "-q", "--allow-empty", "-m", "local only", cwd=sub)
        sh("git", *IDENT, "commit", "-q", "-am", "bump", cwd=self.wt)  # why: the worktree itself stays clean
        reason = "claude agent agent-x (pid 111 start Sat Nov 21 14:25:32 2026)"
        self.lock(reason)
        removed, line = self.remove(self.wt, force_lock=True)
        self.assertFalse(removed)
        self.assertIn("submodule ext/sub has commits on no remote branch", line)
        self.assertTrue(os.path.isdir(sub))
        self.assertTrue(self.branch())
        locked = [t for t in WT.worktrees(self.main) if t.path == self.wt]
        self.assertEqual(locked[0].lock_reason, reason)  # why: a refusal puts the lock back as it was

    def main_copy_only(self, main_copy: bool = True) -> str:
        sub = self.add_submodule()
        for ref in sh("git", "for-each-ref", "--format=%(refname)", "refs/remotes/", cwd=sub).split():
            sh("git", "update-ref", "-d", ref, cwd=sub)
        if main_copy:
            sh("git", "clone", "-q", self.base + "/subsrc", self.main + "/ext/sub", cwd=self.base)
        self.push_branch()
        return sub

    def test_a_submodule_commit_held_only_by_the_main_checkouts_copy_is_removed(self) -> None:
        sub = self.main_copy_only()
        self.assertNotEqual(sh("git", "rev-list", "-n1", "HEAD", "--not", "--remotes", cwd=sub), "")
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        self.assertFalse(os.path.exists(self.wt))

    def test_a_new_submodule_commit_or_branch_beyond_the_main_copy_is_kept(self) -> None:
        sub = self.main_copy_only()
        sh("git", *IDENT, "commit", "-q", "--allow-empty", "-m", "local only", cwd=sub)
        sh("git", *IDENT, "commit", "-q", "-am", "bump", cwd=self.wt)
        self.push_branch()
        removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertIn("submodule ext/sub has commits on no remote branch, here or in the main checkout's copy", line)
        sh("git", "checkout", "-q", "-b", "side", cwd=sub)
        sh("git", "checkout", "-q", "HEAD~1", cwd=sub)  # why: HEAD back on the main copy's commit; branch side ahead
        sh("git", *IDENT, "commit", "-q", "-am", "unbump", cwd=self.wt)
        self.push_branch()
        removed, line = self.remove("x")
        self.assertFalse(removed, "a local branch of the clone ahead of every ref keeps the worktree")
        self.assertTrue(os.path.isdir(sub))

    def test_a_missing_empty_or_broken_main_copy_keeps_the_worktree(self) -> None:
        sub = self.main_copy_only(main_copy=False)
        os.makedirs(self.main + "/ext/sub")  # why: an empty folder must not answer for the superproject
        for state in ("empty", "broken", "missing"):
            removed, line = self.remove("x")
            self.assertFalse(removed, state)
            self.assertIn("in the main checkout's copy", line)
            if state == "empty":
                Path(self.main, "ext/sub/.git").write_text("gitdir: /nonexistent\n")
            elif state == "broken":
                shutil.rmtree(self.main + "/ext/sub")
        self.assertTrue(os.path.isdir(sub))

    def test_a_commit_the_main_copy_holds_only_as_a_dangling_object_is_kept(self) -> None:
        sub = self.main_copy_only()
        sh("git", *IDENT, "commit", "-q", "--allow-empty", "-m", "local only", cwd=sub)
        sh("git", *IDENT, "commit", "-q", "-am", "bump", cwd=self.wt)
        self.push_branch()
        sh("git", "fetch", "-q", sub, "HEAD", cwd=self.main + "/ext/sub")  # why: object and FETCH_HEAD only
        head = sh("git", "rev-parse", "HEAD", cwd=sub)
        self.assertEqual(sh("git", "cat-file", "-t", head, cwd=self.main + "/ext/sub"), "commit")
        removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertIn("submodule ext/sub has commits on no remote branch", line)

    def test_a_clean_worktree_with_a_submodule_is_removed_and_its_pushed_branch_deleted(self) -> None:
        self.add_submodule()
        self.push_branch()
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        self.assertEqual(line, f"removed {self.wt}; branch {BRANCH} deleted")
        self.assertFalse(os.path.exists(self.wt))
        self.assertEqual(self.branch(), "")
        self.assertNotIn(self.wt, [t.path for t in WT.worktrees(self.main)])

    def test_an_unpushed_branch_outlives_its_removed_worktree(self) -> None:
        removed, line = self.remove(self.wt)
        self.assertTrue(removed, line)
        self.assertFalse(os.path.exists(self.wt))
        self.assertIn(f"branch {BRANCH} kept", line)
        self.assertTrue(self.branch())

    def rescue_refs(self) -> list[str]:
        return sh(
            "git", "for-each-ref", "--format=%(refname) %(objectname)", "refs/rescue/", cwd=self.main
        ).splitlines()

    def test_unpushed_commits_get_a_rescue_ref_at_the_old_head_before_removal(self) -> None:
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        self.assertFalse(os.path.exists(self.wt))
        self.assertEqual(self.rescue_refs(), [f"refs/rescue/{BRANCH} {head}"])
        self.assertIn(f"refs/rescue/{BRANCH}", line)

    def test_a_pushed_branch_gets_no_rescue_ref(self) -> None:
        self.push_branch()
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        self.assertEqual(self.rescue_refs(), [])
        self.assertNotIn("rescue", line)

    def test_a_branch_merged_into_origin_main_gets_no_rescue_ref(self) -> None:
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        sh("git", "update-ref", "refs/remotes/origin/main", head, cwd=self.main)
        sh("git", "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main", cwd=self.main)
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        self.assertEqual(self.rescue_refs(), [])

    def test_a_dirty_tree_is_refused_and_writes_no_rescue_ref(self) -> None:
        Path(self.wt, "notes.md").write_text("work\n")
        removed, _ = self.remove("x")
        self.assertFalse(removed)
        self.assertEqual(self.rescue_refs(), [])

    def test_a_rescue_ref_that_cannot_be_written_keeps_the_worktree(self) -> None:
        real = worktree_rescue_head.git_run

        def refuse(*args: str, cwd: str):
            if "update-ref" in args:
                return subprocess.CompletedProcess(args, 128, "", "cannot lock ref")
            return real(*args, cwd=cwd)

        with mock.patch.object(worktree_rescue_head, "git_run", refuse):
            removed, line = self.remove("x")
        self.assertFalse(removed)
        self.assertIn("rescue ref failed", line)
        self.assertIn("cannot lock ref", line)
        self.assertTrue(os.path.isdir(self.wt))
        self.assertTrue(self.branch())

    def test_a_taken_rescue_ref_is_not_overwritten(self) -> None:
        other = sh("git", "rev-parse", "main", cwd=self.main)
        sh("git", "update-ref", f"refs/rescue/{BRANCH}", other, cwd=self.main)
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        refs = dict(r.split() for r in self.rescue_refs())
        self.assertEqual(refs[f"refs/rescue/{BRANCH}"], other)
        self.assertIn(head, refs.values())

    def test_a_detached_commit_on_no_remote_gets_a_rescue_ref_named_from_the_folder(self) -> None:
        head = sh("git", "rev-parse", "HEAD", cwd=self.wt)
        sh("git", "checkout", "-q", "--detach", cwd=self.wt)
        removed, line = self.remove("x")
        self.assertTrue(removed, line)
        self.assertFalse(os.path.exists(self.wt))
        self.assertEqual(self.rescue_refs(), [f"refs/rescue/x {head}"])

    def test_a_process_in_the_worktree_keeps_it(self) -> None:
        held = WT.Busy([(1, self.wt)], me=os.getpid())
        removed, line = worktree_remove.remove_named(WT, "x", worktree_remove.Lift(), self.base, held)
        self.assertFalse(removed)
        self.assertIn("process 1 runs in it", line)


if __name__ == "__main__":
    unittest.main()
