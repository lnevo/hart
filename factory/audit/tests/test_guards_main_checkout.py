from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from guards_case import ROOT, call, mock_env, run, start

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
EDIT_GUARD = ROOT / ".claude/hooks/edit_guard.py"
IDENTITY = ("-c", "user.email=t@example.invalid", "-c", "user.name=t")


def git(*args: str, cwd: str) -> None:
    subprocess.run(["git", *IDENTITY, *args], cwd=cwd, check=True, capture_output=True)


class MainCheckout(unittest.TestCase):
    base: str
    main: str
    wt: str

    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.base = os.path.realpath(tmp.name)
        cls.main = cls.base + "/repo"
        for folder in ("factory", ".claude/progress"):
            os.makedirs(os.path.join(cls.main, folder))
        git("init", "-q", "-b", "main", cls.main, cwd=cls.base)
        for rel, text in {
            "factory/ship.py": "# marker\n",
            "f.txt": "one\n",
            "feed.json": "{}\n",
            ".gitignore": "/.claude/worktrees/\n/.claude/progress/\n/.claude/ready-attribution.json\n/feed.json\n",
        }.items():
            Path(cls.main, rel).write_text(text, encoding="utf-8")
        git("add", "-f", "factory", "f.txt", "feed.json", ".gitignore", cwd=cls.main)
        git("commit", "-q", "-m", "init", cwd=cls.main)
        git("branch", "other", cwd=cls.main)
        git("branch", "f.txt", cwd=cls.main)
        cls.wt = cls.main + "/.claude/worktrees/x"
        git("worktree", "add", "-q", "-b", "agent/claude/x", cls.wt, cwd=cls.main)

    def edit(self, path: str, tool: str = "Write", by=start, **env: str) -> subprocess.CompletedProcess[str]:
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        payload = {"tool_name": tool, "tool_input": {key: path}, "cwd": self.wt}
        return by(EDIT_GUARD, payload, **({"CLAUDE_PROJECT_DIR": self.main, "CLAUDE_CODE_REMOTE": ""} | env))

    def assert_edits(self, code: int, *paths: str) -> None:
        for path in paths:
            with self.subTest(path=path):
                self.assertEqual(self.edit(path, by=call).returncode, code)

    def assert_commands(self, code: int, cwd: str, *commands: str) -> None:
        for command in commands:
            with self.subTest(command=command, cwd=cwd), mock_env(CLAUDE_CODE_REMOTE=""):
                done = run(MAIN_GUARD, command, cwd, by=call)
                self.assertEqual(done.returncode, code, done.stderr)
                if code:
                    self.assertIn("BLOCKED [main-checkout]", done.stderr)


class Edits(MainCheckout):
    def test_a_tracked_or_trackable_file_is_refused_with_make_wt_as_the_way_out(self) -> None:
        for tool, rel in (("Edit", "f.txt"), ("Write", "tools/new.py"), ("NotebookEdit", "n.ipynb")):
            with self.subTest(tool=tool):
                done = self.edit(f"{self.main}/{rel}", tool)
                self.assertEqual(done.returncode, 2)
                self.assertIn("BLOCKED [edit-main-checkout]", done.stderr)
                self.assertIn("make wt TOPIC=<topic>", done.stderr)

    def test_a_tracked_file_that_gitignore_names_is_refused(self) -> None:
        self.assert_edits(2, f"{self.main}/feed.json")

    def test_ignored_files_worktree_files_and_files_outside_the_repo_pass(self) -> None:
        clone = self.base + "/clone"
        git("clone", "-q", self.main, clone, cwd=self.base)
        self.assert_edits(
            0,
            f"{self.main}/.claude/ready-attribution.json",
            f"{self.main}/.claude/progress/note.md",
            f"{self.wt}/f.txt",
            f"{self.wt}/tools/new.py",
            f"{self.base}/elsewhere.md",
            f"{clone}/f.txt",
        )

    def test_dot_dot_out_of_an_ignored_folder_is_refused(self) -> None:
        self.assert_edits(
            2, f"{self.main}/.claude/progress/../x.md", f"{self.wt}/../../../f.txt", "../../../factory/ship.py"
        )

    def test_a_link_is_judged_by_the_file_it_reaches(self) -> None:
        progress = f"{self.main}/.claude/progress"
        for name, target in {
            "tracked.md": f"{self.main}/f.txt",
            "folder": f"{self.main}/factory",
            "ignored.md": f"{progress}/real.md",
        }.items():
            os.symlink(target, f"{progress}/{name}")
            self.addCleanup(os.unlink, f"{progress}/{name}")
        self.assert_edits(2, f"{progress}/tracked.md", f"{progress}/folder/new.py", f"{progress}/folder/../f.txt")
        self.assert_edits(0, f"{progress}/ignored.md")

    def test_a_cloud_session_edits_and_commits_in_its_own_clone(self) -> None:
        self.assertEqual(self.edit(f"{self.main}/f.txt", CLAUDE_CODE_REMOTE="true").returncode, 0)
        with mock_env(CLAUDE_CODE_REMOTE="true"):
            self.assertEqual(run(MAIN_GUARD, "git switch other", self.main).returncode, 0)

    def test_git_that_fails_does_not_wave_a_tracked_file_through(self) -> None:
        self.assertEqual(self.edit(f"{self.main}/f.txt", PATH="/nonexistent").returncode, 2)


class Commands(MainCheckout):
    def test_a_commit_and_a_move_off_main_are_refused_in_every_form(self) -> None:
        self.assert_commands(
            2,
            self.main,
            "git commit -m x",
            "git add f.txt && git commit -qm x",
            "git -C . commit -m x",
            f"uv run cd {self.wt} && git commit -m x",
            f"poetry run pushd {self.wt} && git commit -m x",
            "git checkout FETCH_HEAD",
            "git fetch -q origin; git checkout -q FETCH_HEAD 2>&1 | tail -1",
            "git checkout FETCH_HEAD --",
            "git checkout other",
            "git checkout f.txt",
            "git checkout -q --detach origin/main",
            "git checkout -qb new",
            "git switch other",
            "git switch -d other",
            "git switch -",
            "git switch -q -- other",
            "git switch other #note",
            "git checkout '#x'",
            "gh pr checkout 1780 --detach",
            "(git checkout other)",
            "bash -c 'git checkout other'",
            "echo $(git checkout other)",
            "true && git checkout other || true",
        )

    def test_a_cd_or_git_c_into_the_main_checkout_is_judged_there(self) -> None:
        self.assert_commands(
            2,
            self.wt,
            f"cd {self.main} && git checkout other",
            f"cd {self.main} && git commit -m x",
            f"cd {self.main}; gh pr checkout 5",
            f"(cd {self.main} && git switch other)",
            f"git -C {self.main} checkout --detach",
            f"git -C {self.main} commit -m x",
            f"cd -P {self.main} && git checkout other",
            f"pushd {self.main} && git checkout other",
        )

    def test_a_git_option_and_its_value_come_before_the_subcommand(self) -> None:
        acts = {
            "stage-everything": "add -A",
            "push-to-main": "push origin main",
            "main-checkout": "commit -m x",
        }
        options = "--git-dir --work-tree --namespace --config-env --attr-source --shallow-file"
        for option in options.split():
            for rule, act in acts.items():
                with self.subTest(option=option, act=act), mock_env(CLAUDE_CODE_REMOTE=""):
                    done = run(MAIN_GUARD, f"git {option} v {act}", self.main, by=call)
                    self.assertIn(f"BLOCKED [{rule}]", done.stderr)
            self.assert_commands(0, self.main, f"git {option}", f"git {option} v status")

    def test_staying_on_main_and_restoring_files_pass(self) -> None:
        self.assert_commands(
            0,
            self.main,
            "git checkout main 2>&1 | tail -1",
            "git switch -- main",
            "git checkout main # back",
            "git checkout -- f.txt",
            "git checkout other -- f.txt",
            "git checkout HEAD f.txt",
            "git checkout factory",
            "git restore --source=other f.txt",
            "git merge --ff-only origin/main",
            "git pull --ff-only",
            "gh pr diff 1780",
            "git log --grep 'git commit'",
        )

    def test_a_worktree_and_a_separate_clone_may_commit_and_check_out(self) -> None:
        self.assert_commands(0, self.wt, "git commit -m x", "git switch --detach other", "gh pr checkout 5")
        self.assert_commands(
            0,
            self.main,
            f"cd {self.wt} && git checkout other",
            f"(cd {self.wt} && git commit -m x)",
            f"git -C {self.wt} commit -m x",
            f"cd {self.main}; (cd {self.wt} && git switch other)",
            f"pushd {self.wt} && git checkout other",
            "T=$(mktemp -d); cd $T && git init -q && git commit -m x --allow-empty",
            'S=/x/pad; git init -q "$S/r" && git -C "$S/r" commit -m x && git -C "$S/r" checkout -b y',
        )
        self.assert_commands(0, self.wt, "cd /tmp && cd - && git commit -m x")

    def test_a_cd_that_cannot_be_followed_counts_as_the_main_checkout(self) -> None:
        self.assert_commands(
            2,
            self.main,
            f"(cd {self.wt} && true); git checkout other",
            f"echo $(cd {self.wt}); git commit -m x",
            f"cd {self.wt} && cd - && git checkout other",
            'cd "$WT" && git checkout other',
            f"cd {self.wt} && popd && git checkout other",
            "git -C $HOME checkout other",
            f"T=$(mktemp -d); cd $T; cd {self.main} && git commit -m x",
            "T=$(mktemp -d); git init -q $T; git commit -m x",
            f"M={self.main}; cd $M && git checkout other",
        )

    def test_a_folder_the_text_does_not_show_is_refused_from_a_worktree_too(self) -> None:
        commands = (
            'cd "$MAIN" && git commit -m x',
            'git -C "$MAIN" commit -m x',
            'cd "$MAIN" && git switch other',
            'git -C "$MAIN" checkout --detach',
            "cd $(cat place) && git commit -m x",
            "cd - && git commit -m x",
        )
        self.assert_commands(2, self.main, *commands)
        self.assert_commands(2, self.wt, *commands)
        self.assert_commands(0, self.wt, 'git -C "$MAIN" log', 'cd "$MAIN" && git checkout -- f.txt')
        self.assert_commands(0, self.main, f'WT={self.wt}; cd "$WT" && git commit -m x')

    def test_a_cd_that_fails_leaves_the_rest_where_the_shell_was(self) -> None:
        self.assert_commands(2, self.main, "cd missing; git switch other", "cd missing; git commit -m x")
        self.assert_commands(0, self.wt, "cd missing; git switch other")
        self.assert_commands(0, self.main, "mkdir -p /x/new && cd /x/new && git init -q && git commit -m x")

    def test_a_folder_only_named_or_a_cd_that_may_not_run_counts_for_nothing(self) -> None:
        self.assert_commands(
            2,
            self.main,
            "echo missing; cd missing; git switch other",
            f"echo {self.wt}; git commit -m x",
            f"true || cd {self.wt} && git commit -m x",
            f"cd {self.wt} | cat; git commit -m x",
            f"cd {self.wt} & git commit -m x",
            f"if false; then cd {self.wt}; fi; git commit -m x",
        )
        self.assert_commands(
            0,
            self.main,
            f"cd {self.wt} || exit 1; git commit -m x",
            f"true && cd {self.wt} && git commit -m x",
            f"cd {self.wt}\ngit add f.txt && git commit -m x",
            f"cd {self.main} && true | tail -1 && cd {self.wt} && true; cd . && git commit -m x",
            "S=/x/pad.$$; cd $S && git init -q; git commit -m x",
            "cd /x/gone; git commit -m x",
        )

    def test_a_short_or_attached_option_that_moves_head_is_refused(self) -> None:
        self.assert_commands(
            2,
            self.main,
            "git checkout -d main",
            "git switch --create=new",
            "git switch --force-create=new main",
            "git switch -cfix-x",
            "git checkout -bfix/x main",
            "git checkout -qBnew-1 main",
        )

    def test_the_message_says_how_to_review_a_pr(self) -> None:
        with mock_env(CLAUDE_CODE_REMOTE=""):
            done = run(MAIN_GUARD, "git fetch origin pull/7/head && git checkout FETCH_HEAD", self.main)
        self.assertIn("A checkout to FETCH_HEAD in the main checkout", done.stderr)
        self.assertIn("gh pr diff N", done.stderr)
        self.assertIn("make wt TOPIC=review-N", done.stderr)


if __name__ == "__main__":
    unittest.main()
