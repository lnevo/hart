"""The guard hooks' refusals (.claude/hooks/block_log.py): rule id, why and Do instead, and one log line per
refusal (hook, rule, session, redacted command) when Claude Code started them (a session_id in the payload).
factory/agent/friction.py counts the lines."""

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
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import BLOCK_LOG as TEST_LOG  # noqa: E402
from guards_case import GIT_ONLY_PATH, ROOT, load, mock_env, run  # noqa: E402

HOOKS = ROOT / ".claude/hooks"
MAIN_GUARD = load(HOOKS / "main_guard.py", "hart_main_guard_block_log_test")
SUBAGENT_GUARD = load(HOOKS / "subagent_guard.py", "hart_subagent_guard_block_log_test")
EDIT_GUARD = load(HOOKS / "edit_guard.py", "hart_edit_guard_block_log_test")
BLOCK_LOG = load(HOOKS / "block_log.py", "hart_block_log_test")
UNSTAGE = "Nothing to unstage: make ready stages only the files you name in FILES; leave the index alone."
PUT_BACK_FORM = "git show HEAD:./<path> > <scratchpad>/x && cat <scratchpad>/x > <path>"
UNTRACK = "To stop tracking a file and keep it: add its line to .gitignore, mv <path> <scratchpad>/"
OWN_BRANCH = "Your worktree stays on its own branch"
CHECKOUT_PATH = "If the word after git checkout is a file path"
TALK = "gh pr view N --json comments,reviews"


def sh(*args: str, cwd: str) -> None:
    subprocess.run(args, cwd=cwd, check=True, capture_output=True)


class LogCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = Path(self.tmp.name) / "hooks" / "blocks.jsonl"

    def hook(self, name: str, tool_input: dict, cwd: str, session: str | None = "s1", **env: str) -> int:
        return self.started(name, tool_input, cwd, session, **env).returncode

    def started(
        self, name: str, tool_input: dict, cwd: str, session: str | None = "s1", **env: str
    ) -> subprocess.CompletedProcess[str]:
        payload: dict[str, object] = {"tool_input": tool_input, "cwd": cwd}
        if session:
            payload["session_id"] = session
        run_env = dict(os.environ, CLAUDE_PROJECT_DIR=cwd, PATH=GIT_ONLY_PATH, HART_BLOCK_LOG=str(self.log), **env)
        return subprocess.run(
            [sys.executable, str(HOOKS / name)], input=json.dumps(payload), capture_output=True, text=True, env=run_env
        )

    def lines(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def rules(self) -> list[tuple[str, str]]:
        return [(row["hook"], row["rule"]) for row in self.lines()]


class Hooks(LogCase):
    def repo(self) -> str:
        """A main checkout of a repo that uses agent worktrees (it holds factory/agent/worktrees.py), on main."""
        top = os.path.join(self.tmp.name, "repo")
        os.makedirs(os.path.join(top, "factory", "agent"))
        Path(top, "factory", "agent", "worktrees.py").write_text("", encoding="utf-8")
        Path(top, "a.txt").write_text("a\n", encoding="utf-8")
        sh("git", "init", "-q", "-b", "main", cwd=top)
        sh("git", "add", ".", cwd=top)
        sh("git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x", cwd=top)
        return top

    def test_main_guard_logs_each_rule(self) -> None:
        top = self.repo()
        self.assertEqual(self.hook("main_guard.py", {"command": "git commit -m x"}, top), 2)
        self.assertEqual(self.hook("main_guard.py", {"command": "git push --force origin x"}, top), 2)
        self.assertEqual(self.hook("main_guard.py", {"command": "gh pr merge 5 --admin"}, self.tmp.name), 2)
        self.assertEqual(
            self.hook(
                "main_guard.py",
                {"command": "./tools/hosts/sync_hart_package.sh --pi"},
                self.tmp.name,
                HART_GUARD_OPERATING="1",
            ),
            2,
        )
        self.assertEqual(
            self.rules(),
            [
                ("main_guard", "main-checkout"),
                ("main_guard", "force-push"),
                ("main_guard", "admin-merge"),
                ("main_guard", "operating-flag"),
            ],
        )
        row = self.lines()[0]
        self.assertEqual(row["session"], "s1")
        self.assertIsNotNone(BLOCK_LOG.datetime.datetime.fromisoformat(row["at"]).tzinfo)

    def test_edit_guard_logs_an_edit_in_the_main_checkout(self) -> None:
        top = self.repo()
        self.assertEqual(self.hook("edit_guard.py", {"file_path": os.path.join(top, "a.txt")}, top), 2)
        self.assertEqual(self.rules(), [("edit_guard", "edit-main-checkout")])

    def test_subagent_guard_logs_the_blocked_program(self) -> None:
        cwd = self.tmp.name
        self.assertEqual(self.hook("subagent_guard.py", {"command": "scp a host:b"}, cwd), 2)
        self.assertEqual(self.hook("subagent_guard.py", {"command": "git -C x push origin y"}, cwd), 2)
        self.assertEqual(self.hook("subagent_guard.py", {"command": "make ready FOO=1"}, cwd), 2)
        self.assertEqual(
            self.rules(),
            [
                ("subagent_guard", "host-program"),
                ("subagent_guard", "git-write"),
                ("subagent_guard", "make-ready-options"),
            ],
        )
        self.assertEqual(
            [row["command"] for row in self.lines()], ["scp a host:b", "git -C x push origin y", "make ready FOO=1"]
        )

    def test_the_message_names_the_rule_why_and_what_to_do_instead(self) -> None:
        done = self.started("subagent_guard.py", {"command": "scp a host:b"}, self.tmp.name)
        lines = done.stderr.strip().splitlines()
        self.assertEqual(lines[0], "BLOCKED [host-program] scp a host:b")
        self.assertTrue(lines[2].startswith("Do instead: ") and len(lines[2]) > len("Do instead: "))
        self.assertEqual(lines[3], BLOCK_LOG.VARIANT)
        self.assertEqual(
            lines[4],
            "If this blocks legitimate work, report it and stop; never rebuild the command or wrap it in a script to "
            "get around a guard.",
        )

    def test_a_refusal_whose_message_breaks_still_closes_with_stop_and_no_script(self) -> None:
        guard = BLOCK_LOG.Guard("subagent_guard", {})
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"HART_BLOCK_LOG": str(self.log)}), contextlib.redirect_stderr(err):
            self.assertEqual(BLOCK_LOG.refuse({}, guard, "no-such-rule", "scp a host:b", "why"), 2)
        text = err.getvalue()
        self.assertEqual(text.splitlines()[0], "BLOCKED [no-such-rule] scp a host:b")
        self.assertTrue(text.rstrip("\n").endswith(BLOCK_LOG.NO_WORKAROUND))
        self.assertIn("never rebuild the command or wrap it in a script", BLOCK_LOG.NO_WORKAROUND)

    def test_a_second_block_on_a_rule_within_ten_minutes_says_stop(self) -> None:
        self.assertEqual(self.hook("subagent_guard.py", {"command": "scp a host:b"}, self.tmp.name), 2)
        again = self.started("subagent_guard.py", {"command": "rsync a host:b"}, self.tmp.name)
        self.assertRegex(
            again.stderr.splitlines()[0], r"^Second block on this rule in \d+ s\. Stop and run the Do instead line\.$"
        )
        other_session = self.started("subagent_guard.py", {"command": "scp a host:b"}, self.tmp.name, session="s2")
        self.assertTrue(other_session.stderr.startswith("BLOCKED [host-program]"))
        other_rule = self.started("subagent_guard.py", {"command": "make ready FOO=1"}, self.tmp.name)
        self.assertTrue(other_rule.stderr.startswith("BLOCKED [make-ready-options]"))

    def test_an_old_block_does_not_count_as_a_repeat(self) -> None:
        self.log.parent.mkdir(parents=True)
        self.log.write_text(
            json.dumps(
                {"at": "2026-01-01T00:00:00+00:00", "hook": "subagent_guard", "rule": "host-program", "session": "s1"}
            )
            + "\n",
            encoding="utf-8",
        )
        done = self.started("subagent_guard.py", {"command": "scp a host:b"}, self.tmp.name)
        self.assertTrue(done.stderr.startswith("BLOCKED [host-program]"))

    def test_the_logged_command_is_cut_and_its_secrets_redacted(self) -> None:
        token = "ghp_" + "a" * 36
        command = f"GH_TOKEN={token} scp a host:b " + "x" * 400
        self.assertEqual(self.hook("subagent_guard.py", {"command": command}, self.tmp.name), 2)
        logged = self.lines()[0]["command"]
        self.assertNotIn(token, logged)
        self.assertIn("[redacted]", logged)
        self.assertLessEqual(len(logged), BLOCK_LOG.COMMAND_CHARS)
        for text in (
            "curl -H 'Authorization: Bearer abc.def' x",
            "git clone https://u:pw@example.invalid/r",
            "x --password hunter2",
            "API_KEY=xyz python3 a.py",
        ):
            with self.subTest(text=text):
                self.assertNotRegex(BLOCK_LOG.redact(text), r"abc\.def|pw@|hunter2|xyz")
        self.assertEqual(BLOCK_LOG.redact("gh auth status; git log --oneline"), "gh auth status; git log --oneline")

    def test_a_passing_command_logs_nothing(self) -> None:
        self.assertEqual(self.hook("main_guard.py", {"command": "git status"}, self.tmp.name), 0)
        self.assertEqual(self.hook("subagent_guard.py", {"command": "ls"}, self.tmp.name), 0)
        self.assertEqual(self.lines(), [])

    def test_no_session_id_logs_nothing(self) -> None:
        """A test's payload has no session_id: the guard tests leave the log alone."""
        self.assertEqual(self.hook("subagent_guard.py", {"command": "scp a host:b"}, self.tmp.name, session=None), 2)
        self.assertEqual(self.lines(), [])

    def test_a_log_that_cannot_be_written_keeps_the_block(self) -> None:
        Path(self.tmp.name, "hooks").write_text("a file where the folder goes", encoding="utf-8")
        self.assertEqual(self.hook("subagent_guard.py", {"command": "scp a host:b"}, self.tmp.name), 2)
        with mock_env(HART_BLOCK_LOG=str(self.log)):
            self.assertFalse(BLOCK_LOG.log_block({"session_id": "s"}, "h", lambda: "r"))

    def test_a_rule_that_raises_writes_nothing_and_raises_nothing(self) -> None:
        def broken() -> str:
            raise IndexError("x")

        with mock_env(HART_BLOCK_LOG=str(self.log)):
            self.assertFalse(BLOCK_LOG.log_block({"session_id": "s"}, "h", broken))
            self.assertFalse(BLOCK_LOG.log_block(["not", "a", "payload"], "h", lambda: "r"))
            self.assertTrue(BLOCK_LOG.log_block({"session_id": "s"}, "h", lambda: "r"))
        self.assertEqual(self.rules(), [("h", "r")])


class TestsKeepTheRealLog(unittest.TestCase):
    def test_every_guard_test_module_points_the_log_at_a_temporary_file(self) -> None:
        tests = Path(__file__).parent
        real = os.path.realpath(os.path.expanduser(BLOCK_LOG.DEFAULT_LOG))
        env = {k: v for k, v in os.environ.items() if k != BLOCK_LOG.LOG_ENV}
        for path in sorted(tests.glob("test_guards*.py")):
            with self.subTest(path.name):
                code = (
                    f"import os, sys; sys.path[:0] = [{str(tests)!r}]; import {path.stem}; "
                    f"print(os.environ.get({BLOCK_LOG.LOG_ENV!r}, ''))"
                )
                done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=tests)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertTrue(done.stdout.strip(), "the module leaves the block log at its default")
                got = os.path.realpath(done.stdout.strip())
                self.assertNotEqual(got, real)
                self.assertTrue(got.startswith(os.path.realpath(tempfile.gettempdir())), got)

    def test_a_hook_started_with_a_session_writes_the_temporary_log(self) -> None:
        self.assertNotEqual(os.path.realpath(TEST_LOG), os.path.realpath(os.path.expanduser(BLOCK_LOG.DEFAULT_LOG)))
        before = Path(TEST_LOG).read_text(encoding="utf-8") if Path(TEST_LOG).exists() else ""
        with tempfile.TemporaryDirectory() as cwd:
            payload = json.dumps({"tool_input": {"command": "scp a host:b"}, "cwd": cwd, "session_id": "fixture"})
            env = dict(os.environ, CLAUDE_PROJECT_DIR=cwd, PATH=GIT_ONLY_PATH)
            done = subprocess.run(
                [sys.executable, str(HOOKS / "subagent_guard.py")],
                input=payload,
                capture_output=True,
                text=True,
                env=env,
            )
        self.assertEqual(done.returncode, 2)
        added = Path(TEST_LOG).read_text(encoding="utf-8")[len(before) :]
        self.assertEqual([json.loads(line)["session"] for line in added.splitlines()], ["fixture"])


class Rules(unittest.TestCase):
    def test_every_rule_in_every_hook_has_a_why_and_a_do_instead(self) -> None:
        for hook in (MAIN_GUARD, EDIT_GUARD, SUBAGENT_GUARD):
            for rule_id, rule in hook.RULES.items():
                with self.subTest(hook=hook.__name__, rule=rule_id):
                    self.assertRegex(rule_id, r"^[a-z]+(-[a-z]+)*$")
                    self.assertTrue(rule.why.strip())
                    self.assertTrue(rule.instead.strip())

    def test_main_guard_rule_ids(self) -> None:
        with tempfile.TemporaryDirectory() as cwd, mock.patch.object(MAIN_GUARD, "NAME_CHECK", "/nonexistent/x.py"):
            found = MAIN_GUARD.repo_problem("git commit -m x", cwd, cwd)
        self.assertEqual((found or ("", ""))[0], "private-name")
        self.assertIn("private-name check could not load", (found or ("", ""))[1])
        for command, rule in (("git add -A", "stage-everything"), ("pkill -f speedmatch.py", "kill-shared-name")):
            self.assertEqual((MAIN_GUARD.line_problem(command) or ("", ""))[0], rule)

    def test_subagent_guard_rule_ids_are_in_its_table(self) -> None:
        for command, rule in (
            ("$X push", "expansion-program"),
            ("gh pr merge 5", "gh-write"),
            ("make GOAL=1 deploy-layout", "make-target"),
            ("rsync 'unclosed", "host-program"),
            ("git push", "git-write"),
            ("ssh pi rm x", "ssh-not-read-only"),
            ("echo x | bash", "stdin-code"),
            ("git -c core.pager=x log", "git-runs-program"),
            ("GIT_PAGER=x git log", "git-environment"),
            ("hash -p /bin/git g", "hash-program"),
        ):
            with self.subTest(command=command):
                found = SUBAGENT_GUARD.find(command)
                self.assertEqual((found or ("", ""))[0], rule)
                self.assertIn(rule, SUBAGENT_GUARD.RULES)


class DoInsteadNamesTheReplacement(unittest.TestCase):
    def test_each_refusal_from_the_block_log_names_its_replacement(self) -> None:
        for command, rule, wanted in (
            (
                "id=$(gh api repos/o/r/actions/runs/1/jobs --jq .jobs[0].id); gh api repos/o/r/actions/jobs/$id/logs",
                "expansion-subcommand",
                ("never resolves", "as its own command, then paste its literal value", "a literal id=123"),
            ),
            (
                'D=$(gh pr view 5 --json files -q .files[0].path) && gh api "repos/o/r/contents/$D?ref=main"',
                "expansion-subcommand",
                ("never resolves", "as its own command, then paste its literal value"),
            ),
            (
                "for s in $(ls factory/audit); do python3 factory/audit/$s; done",
                "expansion-program",
                ("or loop over plain words", "a list from $(ls) or *.py does not", "as its own command"),
            ),
            ("git stash", "git-write", ("cp <path> <scratchpad>/", PUT_BACK_FORM, "tracked in HEAD")),
            ("git checkout -- a.py", "git-write", ("git restore <path> also passes", "wiki/AGENTS_GIT.md")),
            ("git apply -R fix.diff", "git-write", (PUT_BACK_FORM, "cp <path> <scratchpad>/")),
            ("git restore --staged a.py", "git-write", (UNSTAGE,)),
            ("git restore -S a.py", "git-write", (UNSTAGE,)),
            ("git reset a.py", "git-write", (UNSTAGE,)),
            ("git reset HEAD a.py", "git-write", (UNSTAGE,)),
            ("git reset", "git-write", (UNSTAGE,)),
            ("git restore --staged --worktree a.py", "git-write", (PUT_BACK_FORM,)),
            ("git reset --hard", "git-write", (PUT_BACK_FORM,)),
            ("git reset --hard HEAD", "git-write", (PUT_BACK_FORM,)),
            ("git reset --hard origin/main", "git-write", ("git show origin/main:./<path> > <scratchpad>/x",)),
            ("git clean -fd", "git-write", ("Remove untracked files with plain rm <path>.",)),
            ("git revert abc123", "git-write", ("Report it to the main session.",)),
            ("git checkout origin/main -- a.py", "git-write", ("git show origin/main:./<path> > <scratchpad>/x",)),
            ("git restore -s abc123 a.py", "git-write", ("git show abc123:./<path> > <scratchpad>/x",)),
            ("git restore --source=v1 a.py", "git-write", ("git cat-file -e v1:./<path>",)),
            ("git checkout HEAD -- a.py", "git-write", (PUT_BACK_FORM,)),
            ("git apply fix.diff", "git-write", ("A subagent does not apply patches", "Edit tool, then make ready")),
            ("git add -N a.py", "git-write", ("make ready stages its FILES by name, new and deleted files too",)),
            ("git rm -q a.py", "git-write", ("delete or move with plain rm or mv",)),
            ("git rm --cached a.py", "git-write", (UNTRACK,)),
            ("git rm -r --cached out", "git-write", (UNTRACK,)),
            ("git switch main", "git-write", (OWN_BRANCH, "git diff HEAD <ref>")),
            ("git checkout main", "git-write", (OWN_BRANCH, CHECKOUT_PATH, PUT_BACK_FORM)),
            ("git checkout agent/claude/x", "git-write", (OWN_BRANCH,)),
            ("git checkout -bfoo", "git-write", ("Your branch comes with your worktree (make wt)",)),
            ("git checkout -qBfoo", "git-write", ("Your branch comes with your worktree (make wt)",)),
            ("git switch -cfoo", "git-write", ("Your branch comes with your worktree (make wt)",)),
            ("git switch --create=foo", "git-write", ("Your branch comes with your worktree (make wt)",)),
            ("gh api repos/o/r/pulls/5/comments -f per_page=100", "gh-write", (TALK, "'...?per_page=100'")),
            ("gh api repos/o/r/pulls/5/reviews -X GET", "gh-write", (TALK,)),
            ("gh api repos/o/r/issues/5/comments -F per_page=100", "gh-write", (TALK,)),
            ("gh api 'repos/o/r/pulls/5/comments?a=1=2' -X POST", "gh-write", (TALK,)),
            ("gh issue comment 5 -b x", "gh-write", (TALK,)),
            ("gh pr review 5 --approve", "gh-write", (TALK, "report it to the main session")),
            ("python3 -m $mod", "expansion-program", ("Write the module out after -m",)),
            (
                "python3 -X dev -m $mod",
                "expansion-program",
                ("Write the module out after -m", "long options written with ="),
            ),
            ("git commit -m x", "git-write", ("make ready commits the FILES you name and pushes the branch.",)),
            ("git push origin HEAD", "git-write", ("make ready commits the FILES you name",)),
            ("git merge -q origin/main", "git-write", ("make sync-main merges origin/main",)),
            ("git checkout -b x", "git-write", ("Your branch comes with your worktree (make wt)",)),
            ("git switch -c x", "git-write", ("Your branch comes with your worktree (make wt)",)),
            ("git branch -d x", "git-write", ("Your branch comes with your worktree (make wt)",)),
            ("git tag -a v1", "git-write", ("Tags are the lead's",)),
            ("git worktree add /tmp/x", "git-write", ("Worktrees are made with make wt",)),
            (
                "git submodule update --init external/x",
                "git-write",
                ("own agent-<id> worktree", "with no cd in the line (wiki/AGENTS_GIT.md)"),
            ),
            ("python3 -m $mod", "expansion-program", ("the module python3 -m runs", "an expanded module is blocked")),
            (
                "D=$(gh pr view 5 --json files -q .files[0].path); "
                'for f in a b; do gh api "r/o/contents/$D/$f?ref=main"; done',
                "expansion-subcommand",
                ("git fetch -q origin pull/N/head, then git show FETCH_HEAD:<path>", "gh run view <run-id>"),
            ),
            (
                "for t in factory/audit/tests/*.py; do python3 $t; done",
                "expansion-program",
                ("python3 -m unittest -q $t passes",),
            ),
            ("git fetch origin pull/5/head:x", "git-fetch-form", ("gh pr diff N",)),
            ("gh pr comment 5 -b x", "gh-write", ("for a comment, merge or rerun, report it to the main session",)),
            ("HART_READY_ATTRIBUTION=/tmp/a make ready TITLE=t", "make-ready-options", ("no env prefix",)),
            ("make -C /x ready TITLE=t", "make-ready-options", ("run from your worktree", "no -C <dir>")),
            (
                "python3 - <<'EOF'\nopen('x.py', 'w').write('import subprocess\\n')\nEOF",
                "interpreter-code",
                ("only in text the script writes into a file", "use the Edit or Write tool on that file"),
            ),
        ):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as cwd:
                done = run(HOOKS / "subagent_guard.py", command, cwd)
                self.assertEqual(done.returncode, 2)
                self.assertIn(f"BLOCKED [{rule}]", done.stderr)
                for text in wanted:
                    self.assertIn(text, done.stderr)

    def test_a_hint_that_does_not_fit_is_left_out(self) -> None:
        for command, rule, unwanted in (
            ("gh pr create --title review", "gh-write", TALK),
            ("gh pr create --body comment", "gh-write", TALK),
            ("gh api repos/o/r/pulls/5 -X POST -q comments", "gh-write", TALK),
            ("git switch main", "git-write", CHECKOUT_PATH),
            ("git switch -d main", "git-write", CHECKOUT_PATH),
            ("python3 -X dev -m $mod", "expansion-program", "short or long"),
        ):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as cwd:
                done = run(HOOKS / "subagent_guard.py", command, cwd)
                self.assertEqual(done.returncode, 2)
                self.assertIn(f"BLOCKED [{rule}]", done.stderr)
                self.assertNotIn(unwanted, done.stderr)

    def test_the_named_replacements_pass(self) -> None:
        for command in (
            "id=123; gh api repos/o/r/actions/jobs/$id/logs",
            "gh api repos/o/r/actions/jobs/123/logs",
            "f=a; python3 factory/audit/$f.py",
            "python3 factory/audit/a.py",
            "gh pr diff 5",
            "gh pr view 5",
            "git show abc123:tools/x.py",
            "git show HEAD:./tools/x.py > /private/tmp/s/x && cat /private/tmp/s/x > tools/x.py",
            "git show origin/main:./tools/x.py > /private/tmp/s/x && cat /private/tmp/s/x > tools/x.py",
            "git cat-file -e HEAD:./tools/x.py",
            "cp tools/x.py /private/tmp/s/x.py",
            "git fetch -q origin pull/5/head",
            "for f in a.py b.py; do git show FETCH_HEAD:tools/$f; done",
            "gh run view 123 --log-failed",
            "for j in 1 2; do gh run view --job $j --log; done",
            "for t in a b; do python3 -m unittest -q factory/audit/tests/$t.py; done",
            "for s in a b; do python3 factory/audit/$s.py; done",
            'for f in a.py b.py; do gh api "r/o/contents/$f?ref=abc123"; done',
            "git diff > /tmp/x.patch",
            "git fetch origin",
            'make ready TITLE="t" BODY_FILE=/tmp/b.md',
            "git log main",
            "git diff HEAD main",
            "mv out/a.txt /private/tmp/s/",
            "gh pr view 5 --json comments,reviews",
            "gh pr view 5 --comments",
            "gh api 'repos/o/r/pulls/5/comments?per_page=100'",
            "python3 -u -m unittest $t",
            "python3 -X dev -m unittest -q $t",
            "for t in a b; do pytest -q factory/audit/tests/$t.py; done",
        ):
            with self.subTest(command=command):
                self.assertIsNone(SUBAGENT_GUARD.find(command))


if __name__ == "__main__":
    unittest.main()
