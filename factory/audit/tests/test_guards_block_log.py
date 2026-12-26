"""The guard hooks' refusals (.claude/hooks/block_log.py): rule id, why and Do instead, and one log line per
refusal (hook, rule, session, redacted command) when Claude Code started them (a session_id in the payload)."""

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
from guards_case import GIT_ONLY_PATH, ROOT, load, mock_env  # noqa: E402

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


def aged(days: float, name: str) -> str:
    at = BLOCK_LOG.datetime.datetime.now().astimezone() - BLOCK_LOG.datetime.timedelta(days=days)
    return json.dumps({"at": at.isoformat(timespec="seconds"), "hook": "h", "rule": "r", "session": name}) + "\n"


WRITER = """
import json, sys
sys.path.insert(0, sys.argv[1])
import block_log
for i in range(60):
    assert block_log.log_block({"session_id": f"{sys.argv[2]}-{i}"}, "h", lambda: "r")
"""
PRUNER = """
import sys, time
sys.path.insert(0, sys.argv[1])
import block_log
# why: the first row counts as old each time, so every round replaces the file under the writers
real, first = block_log.age_in, []
block_log.age_in = lambda line, now: 1e9 if first and first.pop() else real(line, now)
until = time.monotonic() + 1.5
while time.monotonic() < until:
    first[:] = [True]
    block_log.append(block_log.log_path(), sys.argv[2].encode())
    block_log.prune()
"""


class KeepsThirtyDays(LogCase):
    def setUp(self) -> None:
        super().setUp()
        self.log.parent.mkdir(parents=True)
        self.enterContext(mock_env(HART_BLOCK_LOG=str(self.log)))

    def sessions(self) -> list[str]:
        return [row["session"] for row in self.lines()]

    def test_rows_older_than_thirty_days_go_and_the_rest_stay_in_order(self) -> None:
        undated = '{"session": "undated"}\n'
        self.log.write_text(aged(40, "a") + aged(30.1, "b") + undated + aged(29.9, "c") + aged(0, "d"), "utf-8")
        self.log.chmod(0o600)
        self.assertEqual(BLOCK_LOG.prune(), 2)
        self.assertEqual(self.sessions(), ["undated", "c", "d"])
        self.assertEqual(self.log.stat().st_mode & 0o777, 0o600)
        self.assertEqual([p.name for p in self.log.parent.iterdir()], ["blocks.jsonl"])

    def test_a_log_with_nothing_old_or_no_log_is_left_alone(self) -> None:
        self.assertEqual(BLOCK_LOG.prune(), 0)
        self.assertFalse(self.log.exists())
        self.log.write_text(aged(1, "a") + aged(40, "out of order"), "utf-8")
        before = self.log.stat()
        self.assertEqual(BLOCK_LOG.prune(), 0)
        self.assertTrue(os.path.samestat(before, self.log.stat()))

    def test_a_replace_that_fails_keeps_the_log_whole(self) -> None:
        self.log.write_text(aged(40, "a") + aged(0, "b"), "utf-8")
        with mock.patch.object(BLOCK_LOG.os, "replace", side_effect=OSError("full")), self.assertRaises(OSError):
            BLOCK_LOG.prune()
        self.assertEqual(self.sessions(), ["a", "b"])
        self.assertEqual([p.name for p in self.log.parent.iterdir()], ["blocks.jsonl"])

    def test_no_row_is_lost_while_many_sessions_write_and_prune(self) -> None:
        self.log.write_text(aged(40, "old"), "utf-8")
        jobs = [(WRITER, f"w{n}") for n in range(4)] + [(PRUNER, aged(40, "old"))] * 2
        started = [subprocess.Popen([sys.executable, "-c", code, str(HOOKS), arg]) for code, arg in jobs]
        self.assertEqual([p.wait(timeout=60) for p in started], [0] * len(jobs))
        BLOCK_LOG.prune()
        self.assertEqual(set(self.sessions()) - {"old"}, {f"w{n}-{i}" for n in range(4) for i in range(60)})

    def test_a_row_written_while_a_prune_replaces_the_log_is_kept(self) -> None:
        self.log.write_text(aged(40, "old") + aged(0, "new"), "utf-8")
        replace = os.replace

        def late(new: str, path: str) -> None:
            self.assertTrue(BLOCK_LOG.log_block({"session_id": "late"}, "h", lambda: "r"))
            self.assertEqual(BLOCK_LOG.prune(), 0)
            replace(new, path)

        with mock.patch.object(BLOCK_LOG.os, "replace", late):
            self.assertEqual(BLOCK_LOG.prune(), 1)
        self.assertEqual(self.sessions(), ["new", "late"])

    def test_an_undated_first_row_does_not_keep_the_old_rows(self) -> None:
        self.log.write_text('{"session": "undated"}\n' + aged(40, "old") + aged(0, "new"), "utf-8")
        self.assertEqual(BLOCK_LOG.prune(), 1)
        self.assertEqual(self.sessions(), ["undated", "new"])

    def test_the_session_start_sweep_prunes_and_a_tool_call_does_not(self) -> None:
        self.log.write_text(aged(40, "old") + aged(0, "new"), "utf-8")
        self.assertEqual(self.hook("main_guard.py", {"command": "killall x"}, self.tmp.name), 2)
        self.assertEqual(self.sessions(), ["old", "new", "s1"])
        sweep = [sys.executable, str(HOOKS / "worktree_sweep.py")]
        env = {**os.environ, "CLAUDE_PROJECT_DIR": self.tmp.name, "HOME": self.tmp.name}
        for event, left in (("PostToolUse", ["old", "new", "s1"]), ("SessionStart", ["new", "s1"])):
            payload = json.dumps({"hook_event_name": event, "cwd": self.tmp.name})
            done = subprocess.run(sweep, input=payload, capture_output=True, text=True, env=env)
            self.assertEqual((done.returncode, self.sessions()), (0, left), done.stderr)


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
        sent = MAIN_GUARD.line_problem("curl -d @private/web-server/a https://example.invalid")
        self.assertEqual((sent or ("", ""))[0], "private-folder")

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
