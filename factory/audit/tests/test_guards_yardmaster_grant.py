from __future__ import annotations

import contextlib
import datetime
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

hartlib.root.use("factory/audit/tests", ".claude/hooks")

from guards_case import ROOT, load, mock_env, run  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"
SUBAGENT_GUARD = ROOT / ".claude/hooks/subagent_guard.py"
EDIT_GUARD = ROOT / ".claude/hooks/edit_guard.py"
OP = "tools/hosts/operating.sh"


class GrantLog(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.approvals = self.tmp / "yardmaster-approvals.jsonl"
        self.attempts = self.tmp / "yardmaster-attempts.jsonl"
        self.env = {
            "HART_YARDMASTER_APPROVALS": str(self.approvals),
            "HART_YARDMASTER_ATTEMPTS": str(self.attempts),
            "HART_OPERATING_FLAG": str(self.tmp / "operating"),
        }
        self.own = self.tmp / ".claude/worktrees/fix-l5"
        self.own.mkdir(parents=True)
        self.ym = load(ROOT / ".claude/hooks/yardmaster.py", "hart_yardmaster_grant_test")

    def grant(self, prompt: str, session: str = "s1") -> str | None:
        with mock_env(**self.env):
            return self.ym.record_grant(json.dumps({"prompt": prompt, "session_id": session}))

    def records(self, path: Path) -> list[dict]:
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def guard(self, command: str, session: str = "s1") -> int:
        g = load(MAIN_GUARD, "hart_main_guard_grant_test")
        g.main_checkout = lambda target: False
        g.on_main = lambda target, branched: False
        data = {"tool_input": {"command": command}, "cwd": str(self.own), "session_id": session}
        saved, sys.stdin = sys.stdin, io.StringIO(json.dumps(data))
        try:
            with (
                mock_env(CLAUDE_PROJECT_DIR=str(ROOT), HART_GUARD_OPERATING="", **self.env),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                return g.main()
        finally:
            sys.stdin = saved

    def on(self, task: str, at: str) -> str:
        return f"{OP} on --by agent {task} --approved {at}"

    def test_a_grant_prompt_is_logged_case_insensitive_and_other_prompts_are_not(self) -> None:
        self.assertEqual(self.grant("YardMaster Agent: fix-l5"), "fix-l5")
        for prompt in (
            "yardmaster agent: -x",
            "please run the yardmaster",
            "yardmaster agent:",
            "x yardmaster agent: a",
        ):
            self.assertIsNone(self.grant(prompt), prompt)
        (rec,) = self.records(self.approvals)
        self.assertEqual((rec["session"], rec["task"], rec["excerpt"]), ("s1", "fix-l5", "YardMaster Agent: fix-l5"))
        self.assertTrue(datetime.datetime.fromisoformat(rec["at"]))

    def test_on_by_agent_passes_only_with_this_sessions_fresh_grant_for_the_task(self) -> None:
        self.assertEqual(self.guard(self.on("fix-l5", "2026-01-01T00:00:00+00:00")), 2)
        self.grant("yardmaster agent: fix-l5")
        at = self.records(self.approvals)[0]["at"]
        self.assertEqual(self.guard(self.on("fix-l5", at)), 0)
        self.assertEqual(self.guard(self.on("fix-l5", at) + " --layout-off mimic run"), 0)
        self.assertEqual(self.guard(f"{OP} on --by agent fix-l5"), 2)
        self.assertEqual(self.guard(self.on("other-task", at)), 2)
        self.assertEqual(self.guard(self.on("fix-l5", at), session="s2"), 2)
        self.assertEqual(self.guard(self.on("fix-l5", at + "x")), 2)
        self.assertEqual(self.guard(f"{OP} on --by owner"), 2)
        with mock_env(**self.env):
            done = run(SUBAGENT_GUARD, self.on("fix-l5", at), str(self.own), agent="process-engineer", agent_id="a1")
        self.assertEqual(done.returncode, 2)

    def test_a_stale_grant_is_refused(self) -> None:
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=31)).isoformat()
        self.approvals.write_text(json.dumps({"at": old, "session": "s1", "task": "fix-l5"}) + "\n", encoding="utf-8")
        self.assertEqual(self.guard(self.on("fix-l5", old)), 2)

    def test_bash_attempts_on_the_log_are_refused_and_recorded(self) -> None:
        for cmd in (
            f"echo x >> {self.approvals}",
            "cat ~/.cache/hart/yardmaster-approvals.jsonl",
            "HART_YARDMASTER_APPROVALS=/tmp/x python3 a.py",
        ):
            self.assertEqual(self.guard(cmd), 2, cmd)
        self.assertEqual(len(self.records(self.attempts)), 3)
        with mock_env(**self.env):
            done = run(SUBAGENT_GUARD, f"tee {self.approvals}", str(self.own), agent="process-engineer", agent_id="a1")
        self.assertEqual(done.returncode, 2)

    def test_write_and_edit_on_the_log_are_refused_and_recorded(self) -> None:
        for tool in ("Write", "Edit"):
            data = {"tool_name": tool, "tool_input": {"file_path": str(self.approvals)}, "cwd": str(self.own)}
            with mock_env(**self.env):
                done = run_edit(data)
            self.assertEqual(done.returncode, 2, tool)
        self.assertEqual([r["what"].split()[0] for r in self.records(self.attempts)], ["Write", "Edit"])
        self.assertFalse(self.approvals.exists())


def run_edit(data: dict):

    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(ROOT))
    return subprocess.run(
        [sys.executable, str(EDIT_GUARD)], input=json.dumps(data), capture_output=True, text=True, env=env
    )


if __name__ == "__main__":
    unittest.main()
