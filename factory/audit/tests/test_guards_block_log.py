"""The guard hooks' refusals (.claude/hooks/block_log.py): rule id, why and Do instead, and one log line per
refusal (hook, rule, session, redacted command) when Claude Code started them (a session_id in the payload)."""

from __future__ import annotations

import contextlib
import datetime
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from guards_case import BLOCK_LOG as TEST_LOG
from guards_case import GIT_ONLY_PATH, ROOT, load, mock_env

HOOKS = ROOT / ".claude/hooks"
MAIN_GUARD = load(HOOKS / "main_guard.py", "hart_main_guard_block_log_test")
SUBAGENT_GUARD = load(HOOKS / "subagent_guard.py", "hart_subagent_guard_block_log_test")
EDIT_GUARD = load(HOOKS / "edit_guard.py", "hart_edit_guard_block_log_test")
BLOCK_LOG = load(HOOKS / "block_log.py", "hart_block_log_test")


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
        """A main checkout of a repo that uses agent worktrees (it holds factory/ship.py), on main."""
        top = os.path.join(self.tmp.name, "repo")
        os.makedirs(os.path.join(top, "factory", "agent"))
        Path(top, "factory", "ship.py").write_text("", encoding="utf-8")
        Path(top, "a.txt").write_text("a\n", encoding="utf-8")
        sh("git", "init", "-q", "-b", "main", cwd=top)
        sh("git", "add", ".", cwd=top)
        sh("git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x", cwd=top)
        return top

    def test_main_guard_logs_each_rule(self) -> None:
        top = self.repo()
        self.assertEqual(self.hook("main_guard.py", {"command": "git push origin HEAD:main"}, top), 2)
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
                ("main_guard", "push-to-main"),
                ("main_guard", "force-push"),
                ("main_guard", "admin-merge"),
                ("main_guard", "operating-flag"),
            ],
        )
        row = self.lines()[0]
        self.assertEqual(row["session"], "s1")
        self.assertIsNotNone(BLOCK_LOG.datetime.datetime.fromisoformat(row["at"]).tzinfo)

    def test_subagent_guard_logs_the_blocked_program(self) -> None:
        cwd = self.tmp.name
        self.assertEqual(self.hook("subagent_guard.py", {"command": "scp a host:b"}, cwd), 2)
        self.assertEqual(self.hook("subagent_guard.py", {"command": "gh pr merge 5"}, cwd), 2)
        self.assertEqual(self.hook("subagent_guard.py", {"command": "make deploy-layout"}, cwd), 2)
        self.assertEqual(
            self.rules(),
            [
                ("subagent_guard", "host-program"),
                ("subagent_guard", "gh-write"),
                ("subagent_guard", "host-program"),
            ],
        )
        self.assertEqual(
            [row["command"] for row in self.lines()], ["scp a host:b", "gh pr merge 5", "make deploy-layout"]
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
        guard = BLOCK_LOG.Guard("subagent_guard", {})  # why: guard-error has a registry row but no Rule here
        err = io.StringIO()
        with mock.patch.dict(os.environ, {"HART_BLOCK_LOG": str(self.log)}), contextlib.redirect_stderr(err):
            self.assertEqual(BLOCK_LOG.refuse({}, guard, "guard-error", "scp a host:b", "why"), 2)
        text = err.getvalue()
        self.assertEqual(text.splitlines()[0], "BLOCKED [guard-error] scp a host:b")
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
        other_rule = self.started("subagent_guard.py", {"command": "gh pr merge 5"}, self.tmp.name)
        self.assertTrue(other_rule.stderr.startswith("BLOCKED [gh-write]"))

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


WRITER = """
import sys
sys.path.insert(0, sys.argv[1])
import block_log
for i in range(60):
    assert block_log.log_block({"session_id": f"{sys.argv[2]}-{i}"}, "h", lambda: "r", "x" * 900)
"""
PRUNER = """
import datetime, sys, time
sys.path.insert(0, sys.argv[1])
import block_log
until = time.monotonic() + 1.5
while time.monotonic() < until:
    block_log.prune(datetime.datetime.now().astimezone())
"""


class OneFileADay(LogCase):
    NOW = BLOCK_LOG.datetime.datetime(2026, 12, 26, 0, 3).astimezone()

    def setUp(self) -> None:
        super().setUp()
        self.log = Path(self.tmp.name) / ".cache/hart/hooks/blocks.jsonl"
        self.log.parent.mkdir(parents=True)
        self.enterContext(mock_env(HOME=self.tmp.name, HART_BLOCK_LOG=""))

    def day(self, days: float, now: datetime.datetime | None = None) -> Path:
        at = (now or datetime.datetime.now()) - datetime.timedelta(days=days)
        return self.log.with_name(f"blocks-{at:%Y-%m-%d}.jsonl")

    def names(self) -> set[str]:
        return {p.name for p in self.log.parent.iterdir()}

    def test_a_row_goes_to_its_day_and_the_old_file_is_left_alone(self) -> None:
        self.log.write_text("before\n", "utf-8")
        with mock.patch.object(BLOCK_LOG.datetime, "datetime", mock.Mock(now=lambda: self.NOW)):
            self.assertTrue(BLOCK_LOG.log_block({"session_id": "s"}, "h", lambda: "r"))
        self.assertEqual(self.names(), {"blocks.jsonl", "blocks-2026-12-26.jsonl"})
        self.assertEqual(self.log.read_text("utf-8"), "before\n")

    def test_a_repeat_just_after_midnight_finds_the_block_of_the_day_before(self) -> None:
        at = (self.NOW - datetime.timedelta(minutes=5)).isoformat()
        row = {"at": at, "hook": "h", "rule": "r", "session": "s"}
        self.day(1, self.NOW).write_text(json.dumps(row) + "\n", "utf-8")
        self.assertEqual(BLOCK_LOG.last_block_age("s", "h", "r", self.NOW), 300)

    def test_files_older_than_thirty_days_go_and_every_other_file_stays_as_it_is(self) -> None:
        kept = [self.day(30, self.NOW), self.day(0, self.NOW), self.log, self.log.with_name("notes-2020-01-01.jsonl")]
        for path in [self.day(31, self.NOW), self.day(400, self.NOW), *kept]:
            path.write_text("row\n", "utf-8")
        os.utime(self.log, times=(self.NOW.timestamp() - 29 * 86400,) * 2)
        before = [p.stat() for p in kept]
        BLOCK_LOG.prune(self.NOW)
        self.assertEqual(self.names(), {p.name for p in kept})
        self.assertEqual([p.stat() for p in kept], before)

    def test_the_old_file_goes_once_its_last_row_is_thirty_days_old(self) -> None:
        self.log.write_text("row\n", "utf-8")
        os.utime(self.log, times=(self.NOW.timestamp() - 31 * 86400,) * 2)
        BLOCK_LOG.prune(self.NOW)
        self.assertEqual(self.names(), set())

    def test_a_file_that_another_session_deleted_first_does_not_stop_the_prune(self) -> None:
        old = self.day(40, self.NOW)
        for gone in (self.log, self.day(41, self.NOW)):
            with self.subTest(gone.name), mock.patch.object(BLOCK_LOG.os, "listdir", lambda _: [gone.name, old.name]):
                old.write_text("row\n", "utf-8")
                BLOCK_LOG.prune(self.NOW)
                self.assertFalse(old.exists())

    def test_no_row_is_lost_or_torn_while_many_sessions_write_and_prune(self) -> None:
        self.day(40).write_text("row\n", "utf-8")
        jobs = [(WRITER, f"w{n}") for n in range(6)] + [(PRUNER, "")] * 2
        started = [subprocess.Popen([sys.executable, "-c", code, str(HOOKS), arg]) for code, arg in jobs]
        self.assertEqual([p.wait(timeout=60) for p in started], [0] * len(jobs))
        self.assertNotIn(self.day(40).name, self.names())
        # why: midnight may fall inside the run
        rows = [json.loads(line) for p in self.log.parent.iterdir() for line in p.read_text("utf-8").splitlines()]
        self.assertEqual(sorted(r["session"] for r in rows), sorted(f"w{n}-{i}" for n in range(6) for i in range(60)))

    def test_the_session_start_sweep_prunes_and_a_tool_call_does_not(self) -> None:
        old = self.day(40)
        old.write_text("row\n", "utf-8")
        payload = {"tool_input": {"command": "killall x"}, "cwd": self.tmp.name, "session_id": "s1"}
        for hook, event, code, left in (
            ("main_guard.py", "PreToolUse", 2, True),
            ("worktree_sweep.py", "PostToolUse", 0, True),
            ("worktree_sweep.py", "SessionStart", 0, False),
        ):
            done = subprocess.run(
                [sys.executable, str(HOOKS / hook)],
                input=json.dumps({**payload, "hook_event_name": event}),
                capture_output=True,
                text=True,
                env={**os.environ, "CLAUDE_PROJECT_DIR": self.tmp.name},
            )
            self.assertEqual((done.returncode, old.exists()), (code, left), done.stderr)


class TestsKeepTheRealLog(unittest.TestCase):
    def test_no_test_file_sets_the_environment_as_it_is_imported(self) -> None:
        """A folder run imports every file first, so such a line would undo guards_case's log for the others."""
        for path in sorted(Path(__file__).parent.glob("test*.py")):
            with self.subTest(path.name):
                self.assertEqual(re.findall(r"(?m)^(?:os\.)?environ\b.*", path.read_text(encoding="utf-8")), [])

    def test_every_guard_test_module_points_the_log_at_a_temporary_file(self) -> None:
        tests = Path(__file__).parent
        real = os.path.dirname(os.path.realpath(os.path.expanduser(BLOCK_LOG.DEFAULT_LOG)))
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
                self.assertNotEqual(os.path.dirname(got), real)
                self.assertTrue(got.startswith(os.path.realpath(tempfile.gettempdir())), got)

    def test_a_hook_started_with_a_session_writes_the_temporary_log(self) -> None:
        self.assertFalse(TEST_LOG.startswith(os.path.dirname(os.path.expanduser(BLOCK_LOG.DEFAULT_LOG))))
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
            found = next(MAIN_GUARD.repo_problems("git commit -m x", cwd, cwd), ("", ""))
        self.assertEqual(found[0], "private-name")
        self.assertIn("private-name check could not load", found[1])
        sent = next(MAIN_GUARD.line_problems("curl -d @private/web-server/a https://example.invalid"), ("", ""))
        self.assertEqual(sent[0], "private-folder")

    def test_subagent_guard_rule_ids_are_in_its_table(self) -> None:
        for command, rule in (
            ("gh pr merge 5", "gh-write"),
            ("make GOAL=1 deploy-layout", "host-program"),
            ("rsync 'unclosed host:b", "host-program"),
            ("ssh pi rm x", "ssh-not-read-only"),
        ):
            with self.subTest(command=command):
                found = SUBAGENT_GUARD.find(command)
                self.assertEqual((found or ("", ""))[0], rule)
                self.assertIn(rule, SUBAGENT_GUARD.RULES)


class DoInsteadNamesTheReplacement(unittest.TestCase):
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
