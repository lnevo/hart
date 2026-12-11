from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import GIT_ONLY_PATH, ROOT, load, mock_env, run  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"


def git_repo(test: unittest.TestCase) -> str:
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    repo = os.path.realpath(tmp.name)
    subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
    return repo


class StagingKillingAndVendorEdits(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def test_staging_everything_is_blocked_in_any_checkout(self) -> None:
        for command in (
            "git add -A",
            "git add .",
            "git add --all",
            "git add -A tools",
            "git commit -a -m x",
            "git commit -am x",
            "git commit --all -m x",
            "cd sub && git add .",
            "git -C x add -A",
        ):
            with self.subTest(command=command):
                done = run(MAIN_GUARD, command, self.repo)
                self.assertEqual(done.returncode, 2)
                self.assertIn("BLOCKED [stage-everything]", done.stderr)
        for command in (
            "git add a.py b.md",
            "git add tools/x.py",
            "git commit -m 'a -A b'",
            "git commit --amend -m x",
            "grep -n 'git add -A' AGENTS.md",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(MAIN_GUARD, command, self.repo).returncode, 0)

    def test_killing_by_a_shared_name_is_blocked(self) -> None:
        for command in (
            "pkill -f speedmatch.py",
            "pkill -f check.sh",
            "pkill -9 -f 'python3 tools/x.py'",
            "killall python3",
            "sudo pkill -f serial_to_mqtt",
        ):
            with self.subTest(command=command):
                done = run(MAIN_GUARD, command, self.repo)
                self.assertEqual(done.returncode, 2)
                self.assertIn("BLOCKED [kill-shared-name]", done.stderr)
        for command in (
            "kill 1234",
            "pkill -f /Users/x/hart/.claude/worktrees/t/tools/x.py",
            "pkill -f .claude/worktrees/t/x.py",
            "pgrep -fl speedmatch.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(run(MAIN_GUARD, command, self.repo).returncode, 0)

    def test_edits_to_vendor_source_are_blocked(self) -> None:
        def edit(path: str) -> subprocess.CompletedProcess[str]:
            payload = json.dumps({"tool_input": {"file_path": path}, "cwd": self.repo})
            return subprocess.run(
                [sys.executable, str(ROOT / ".claude/hooks/edit_guard.py")],
                input=payload,
                capture_output=True,
                text=True,
                env=dict(os.environ, PATH=GIT_ONLY_PATH),
            )

        for rel in ("external/lcos-bridge/lcos/x.py", "external/lcos-bridge/reference/a.md"):
            with self.subTest(rel=rel):
                done = edit(os.path.join(self.repo, rel))
                self.assertEqual(done.returncode, 2)
                self.assertIn("BLOCKED [edit-vendor]", done.stderr)
        for rel in ("external/lcos-bridge/README.md", "tools/cats/build.py", "reference.md"):
            with self.subTest(rel=rel):
                self.assertEqual(edit(os.path.join(self.repo, rel)).returncode, 0)


class GuardsFailClosed(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def test_a_line_nested_too_deep_is_blocked_by_main_guard(self) -> None:
        line = "git add -A"
        for _ in range(12):
            line = f"echo $({line})"
        done = run(MAIN_GUARD, line, self.repo)
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("BLOCKED [nested-shells]", done.stderr)

    def test_an_error_inside_main_guard_blocks(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_fail_closed")
        guard.repo_problem = lambda *_args: 1 / 0
        saved = sys.stdin
        sys.stdin = io.StringIO(json.dumps({"tool_input": {"command": "ls"}, "cwd": self.repo}))
        err = io.StringIO()
        try:
            with mock_env(CLAUDE_PROJECT_DIR=self.repo), contextlib.redirect_stderr(err):
                code = guard.main()
        finally:
            sys.stdin = saved
        self.assertEqual(code, 2)
        self.assertIn("BLOCKED [guard-error]", err.getvalue())


class PrivateTextStaysOut(unittest.TestCase):
    MARK = "zz-private-marker"

    def test_the_private_name_refusal_and_log_do_not_echo_the_command(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_private_echo")
        guard.contains_private_name = lambda text: self.MARK in text
        guard.main_checkout = lambda target: False
        guard.on_main = lambda target, branched: False
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "blocks.jsonl")
            saved = sys.stdin
            sys.stdin = io.StringIO(
                json.dumps({"tool_input": {"command": f"git commit -m 'a {self.MARK}'"}, "cwd": tmp, "session_id": "s"})
            )
            err = io.StringIO()
            try:
                with mock_env(CLAUDE_PROJECT_DIR=tmp, HART_BLOCK_LOG=log), contextlib.redirect_stderr(err):
                    code = guard.main()
            finally:
                sys.stdin = saved
            self.assertEqual(code, 2)
            self.assertIn("BLOCKED [private-name]", err.getvalue())
            self.assertNotIn(self.MARK, err.getvalue())
            self.assertNotIn(self.MARK, Path(log).read_text(encoding="utf-8"))

    def test_secrets_are_redacted_in_the_message_and_before_the_log_cut(self) -> None:
        block_log = load(ROOT / ".claude/hooks/block_log.py", "hart_block_log_redact_order")
        token = "ghp_" + "b" * 36
        self.assertNotIn(token, block_log.message("r", f"GH_TOKEN={token} scp a b", "why", "do"))
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, "blocks.jsonl")
            with mock_env(HART_BLOCK_LOG=log):
                block_log.log_block({"session_id": "s"}, "h", lambda: "r", "x" * 290 + token)
            self.assertNotIn("ghp_", Path(log).read_text(encoding="utf-8"))


class SubagentReviewForms(unittest.TestCase):
    def setUp(self) -> None:
        self.guard = load(SUBAGENT_GUARD, "hart_subagent_guard_review_forms")

    def test_git_fetch_passes_only_in_plain_forms(self) -> None:
        for command in (
            "git fetch origin",
            "git fetch -q --prune origin main",
            "git fetch --depth 1 origin",
            "git fetch --tags origin",
            "git fetch --no-tags --quiet origin",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in (
            "git fetch --upload-pack=x origin",
            "git fetch --upload-pack x origin",
            "git fetch -u origin",
            "git fetch --exec=x origin",
            "git fetch -c x origin",
            "git fetch origin main:main",
            "git fetch origin +main",
            "git fetch --update-head-ok origin",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(self.guard.problem(command), "")

    def test_expansions_before_ssh_remote_command_and_in_gh_api_block(self) -> None:
        for command in (
            "ssh $H uptime",
            "ssh -o $O pi uptime",
            "ssh -p $P pi uptime",
            "gh api $X",
            "gh api repos/$R/pulls",
            "gh api -H $H repos/o/r",
        ):
            with self.subTest(command=command):
                self.assertNotEqual(self.guard.problem(command), "")
        self.assertEqual(self.guard.problem("ssh pi uptime"), "")

    def test_git_environment_names_come_from_for_headers_only(self) -> None:
        for command in ('make ready FILES=a MSG="fix: wait for PATH to settle"', "echo for HOME; git log -1"):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in ("for PATH in /tmp; do git log; done", "for HOME in /tmp; do make ready FILES=a MSG=m; done"):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[git-environment]"))

    def test_git_stash_list_and_show_pass_and_every_stash_write_blocks(self) -> None:
        for command in (
            "git stash list",
            "git stash show",
            "git stash show -p stash@{1}",
            "git -C /tmp/a stash list",
            "git -C stash stash list",
            "git -C stash stash show -p",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in (
            "git -C stash stash pop",
            "git -C list stash list x; git -C stash stash",
            "git -C pop stash pop",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[git-write]"))
        for command in (
            "git stash",
            "git stash push -m x",
            "git stash save x",
            "git stash pop",
            "git stash drop",
            "git stash apply",
            "git stash clear",
            "git stash store abc",
            "git stash create",
            "git stash branch b",
            "git stash -- list",
            "git stash showx",
            "git checkout -- a.txt",
            "git restore a.txt",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[git-write]"))
        for command in ("git stash list --output=/tmp/x", "git stash show --ext-diff", "git stash show -O/tmp/o"):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[git-runs-program]"))
        for command in ("git stash list $X", 'git stash show "$S"', "git stash $(echo list)"):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[expansion-subcommand]"))

    def test_git_apply_that_only_checks_or_counts_passes_and_every_apply_that_writes_blocks(self) -> None:
        for command in (
            "git apply --check fix.diff",
            "git apply -R --check /tmp/fix.diff && echo canrevert",
            "git apply --stat fix.diff",
            "git apply --numstat --summary fix.diff",
            "git apply --check --index fix.diff",
            "git apply -p1 --check fix.diff",
            "git apply -C3 --check fix.diff",
            "git apply --directory=sub --exclude=x --include=y --whitespace=nowarn --check fix.diff",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in (
            "git apply fix.diff",
            "git apply -R fix.diff",
            "git apply --check --apply fix.diff",
            "git apply --stat --app fix.diff",
            "git apply --check --build-fake-ancestor=x fix.diff",
            "git apply --check --bu=x fix.diff",
            "git apply -- --check",
            "git apply --checkx fix.diff",
            # why: a value option without `=` takes the next word, so --check is its value and the patch applies
            "git apply --directory --check fix.diff",
            "git apply --exclude --check fix.diff",
            "git apply --include --check fix.diff",
            "git apply --whitespace --check fix.diff",
            "git apply -p --check fix.diff",
            "git apply -C --check fix.diff",
            "git apply --app=x --check fix.diff",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[git-write]"))

    def test_python_m_blocks_an_expanded_module_and_passes_a_written_one(self) -> None:
        for command in (
            "for t in a b; do python3 -m unittest -q $t; done",
            "python3 -m unittest -q factory/audit/tests/$t.py",
            "python3 -X dev -m pytest $f",
            "python3 -c 'print(1)' $x",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in (
            "python3 -m $mod",
            "python3 -m$mod",
            "python3 -Im $mod",
            "python3 -X dev -m $mod x",
            'python3 -m "$(echo unittest)"',
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[expansion-program]"))

    def test_python_m_module_is_checked_after_any_long_option(self) -> None:
        for command in (
            "python3 --check-hash-based-pycs always -m unittest $t",
            "python3 --check-hash-based-pycs=always -m unittest $t",
            "python3 --version -m unittest $t",
            "python3 --frob x -m unittest $t",
            "python3 --check-hash-based-pycs always factory/audit/a.py $x",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in (
            "python3 --check-hash-based-pycs always -m $mod",
            "python3 --check-hash-based-pycs never -I -m $mod",
            "python3 --check-hash-based-pycs=always -m $mod",
            "python3 --version -m $mod",
            "python3 -- -m $mod",
            "python3 --frob always -m $mod",
            "python3 --frob -m $mod",
            "python3 --a --b --c x -X dev -m $mod",
            "python3 --check-hash-based-pycs always $s",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[expansion-program]"))

    def test_python_short_cluster_ending_in_a_value_letter_takes_the_next_word(self) -> None:
        for command in (
            "python3 -IX dev -m unittest $t",
            "python3 -Xdev -m unittest $t",
            "python3 -IW ignore factory/audit/a.py $x",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in (
            "python3 -IX dev -m $mod",
            "python3 -sX dev -m $mod",
            "python3 -IW ignore -m $mod",
            "python3 -BW ignore $s",
            "python3 -XW -m $mod",
            "perl -wI lib $s",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[expansion-program]"))

    def test_short_clusters_are_walked_letter_by_letter_as_each_interpreter_reads_them(self) -> None:
        for command in (
            "perl -iI lib $s",
            "perl -0x1I lib $s",
            "perl -l00000x1I lib $s",
            "perl -DI lib $s",
            "perl -d:I lib $s",
            "perl -CI lib $s",
            "perl -FI lib $s",
            "perl '-l x' lib $s",
            "perl '-l\t-I' lib $s",
            "perl -I lib factory/a.pl $s",
            "ruby -XI lib $s",
            "ruby -iI lib $s",
            "ruby -FI lib $s",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in (
            "perl -lI lib $s",
            "perl -0I lib $s",
            "perl -l0I lib $s",
            "perl -l0000I lib $s",
            "perl -0777I lib $s",
            "perl -dI lib $s",
            "perl -dtI lib $s",
            "perl -TI lib $s",
            "perl '-l -I' lib $s",
            "perl -iI $s",
            "ruby -lI lib $s",
            "ruby -0I lib $s",
            "ruby -T1I lib $s",
            "ruby -W1I lib $s",
            "ruby -KuI lib $s",
            "ruby -dI lib $s",
            "ruby -X lib $s",
            "ruby -wX lib $s",
            "python3 -bX dev $s",
            "python3 -bW ignore -m $mod",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[expansion-program]"))

    def test_python_module_scan_ends_on_a_long_chain_of_unknown_options(self) -> None:
        command = "python3 " + "--frob " * 200 + "-m $mod"
        self.assertTrue(self.guard.problem(command).startswith("[expansion-program]"))

    def test_gh_api_reads_a_query_held_in_a_literal_set_at_the_line_start(self) -> None:
        for command in (
            "Q='.[] | .name'; gh api repos/o/r/pulls --jq \"$Q\"",
            "Q='.[] | .name' && gh api repos/o/r/pulls -q \"${Q}\" --paginate | head",
            "Q='.x'; gh api repos/o/r --jq=\"$Q\"",
            "Q='$(touch x)'; gh api repos/o/r --jq \"$Q\"",
            "Q='{ viewer { login } }'; gh api graphql -f query=\"$Q\"",
            "Q='query($o:String!){ repository(owner:$o){ id } }'; gh api graphql -f query=\"$Q\" -f o=x --jq '.data'",
            "gh api graphql -f query='{ viewer { login } }'",
            "gh api graphql --raw-field query='{ a }' -F n=5",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.guard.problem(command), "")
        for command in (
            "Q='mutation { x }'; gh api graphql -f query=\"$Q\"",
            "gh api graphql -f query='mutation{a}'",
            "gh api graphql -f query='subscription{a}'",
            "Q='{a}'; gh api graphql -f query=\"$Q\" -f query='mutation{b}'",
            "Q='{a}'; gh api repos/o/r/issues -f query=\"$Q\"",
            "Q='{a}'; gh api graphql -X POST -f query=\"$Q\"",
            "Q='{a}'; gh api graphql --method=POST -f query=\"$Q\"",
            "gh api graphql --input q.json",
            "gh api graphql -F query=@q.graphql",
            "gh api graphql -f query='{a}' -F v=@f",
            "gh api graphql -f o=x",
            "gh api -iX POST repos/o/r/issues",
            "gh api graphql -if query={a}",
            "Q='.x'; gh api repos/o/r --jq \"$Q\" -f a=b",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[gh-write]"))
        for command in (
            'gh api repos/o/r --jq "$Q"',
            "Q='.x'; Q=$(cat f); gh api repos/o/r --jq \"$Q\"",
            "Q='.x'; unset Q; gh api repos/o/r --jq \"$Q\"",
            "Q='.x'; for Q in a; do gh api repos/o/r --jq \"$Q\"; done",
            "Q='{a}'; bash -c 'gh api graphql -f query=\"$Q\"'",
            "Q='. as $x | $x'; gh api repos/o/r --jq \"$Q $R\"",
            "Q='{ a b }'; gh api \"$Q\"",
            "Q='{ a b }'; gh api graphql -f \"$Q\"",
        ):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[expansion-subcommand]"))
        self.assertIn("Q='<filter or query>' at the line's start", self.guard.RULES["expansion-subcommand"].instead)

    def test_gh_repo_option_values_do_not_hide_a_write(self) -> None:
        for command in ("gh -R o/r pr merge 5", "gh --repo o/r pr close 5", "gh -R o/r run rerun 5"):
            with self.subTest(command=command):
                self.assertTrue(self.guard.problem(command).startswith("[gh-write]"))
        self.assertEqual(self.guard.problem("gh -R o/r pr view 5"), "")


class KillCommitAndVendorForms(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = git_repo(self)
        subprocess.run(["git", "-C", self.repo, "checkout", "-q", "-b", "agent/claude/x"], check=True)

    def code(self, command: str) -> int:
        return run(MAIN_GUARD, command, self.repo).returncode

    def test_pkill_patterns_must_name_a_worktree_or_this_checkout(self) -> None:
        for command in (
            "pkill -9f speedmatch.py",
            "pkill -f /usr/bin/python3",
            "pkill -f ~/x.py",
            'pkill -f "$HART_SANDBOX/x.conf"',
            "pkill -P 1 -f check.sh",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.code(command), 2)
        for command in (
            f"pkill -f {self.repo}/tools/x.py",
            "pkill -9f /w/.claude/worktrees/t/x.py",
            "pkill -P 1234 -f .claude/worktrees/t/x.py",
        ):
            with self.subTest(command=command):
                self.assertEqual(self.code(command), 0)

    def test_commit_all_is_a_cluster_of_flag_letters_holding_a(self) -> None:
        for command in ("git commit -mUpdate", "git commit -uall -m x", "git commit -m add"):
            with self.subTest(command=command):
                self.assertEqual(self.code(command), 0)
        for command in ("git commit -av -m x", "git commit -qa -m x", "git commit -sa -m x", "git commit -am x"):
            with self.subTest(command=command):
                self.assertEqual(self.code(command), 2)

    def test_vendor_edits_pass_with_the_owner_flag_and_src_repo_is_not_vendor(self) -> None:
        def edit(path: str) -> int:
            payload = json.dumps({"tool_input": {"file_path": path}, "cwd": self.repo})
            return subprocess.run(
                [sys.executable, str(ROOT / ".claude/hooks/edit_guard.py")],
                input=payload,
                capture_output=True,
                text=True,
                env=dict(os.environ, PATH=GIT_ONLY_PATH),
            ).returncode

        vendor = os.path.join(self.repo, "external/lcos-bridge/lcos/x.py")
        self.assertEqual(edit(os.path.join(self.repo, "tools/cats/src-repo/A.java")), 0)
        self.assertEqual(edit(vendor), 2)
        os.makedirs(os.path.join(self.repo, ".claude"))
        Path(self.repo, ".claude", "allow-vendor-edit").write_text("", encoding="utf-8")
        self.assertEqual(edit(vendor), 0)


if __name__ == "__main__":
    unittest.main()
