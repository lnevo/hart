# why: D1214-8f89: the SessionEnd hook logs an 'ended' row with the reason and the last context %, and the readers of the four-field rows skip it
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/status")
import ctx_trial  # noqa: E402
import session_line  # noqa: E402

HOOK = hartlib.root.REPO_ROOT / ".claude/hooks/session_end.py"
SID = "11111111-2222-3333-4444-555555555555"


class Ended(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.env = {
            "HART_SESSION_EVENTS": str(base / "session-events.log"),
            "HART_STATUSLINE_DIR": str(base / "statusline"),
            "HART_SESSIONS_DIR": str(base / "sessions"),
            "CLAUDE_PID": "4242",
        }
        (base / "statusline").mkdir()
        (base / "sessions").mkdir()
        (base / "sessions" / "4242.json").write_text(json.dumps({"pid": 4242, "sessionId": SID, "name": "hart-7a"}))
        self.log = base / "session-events.log"

    def rows(self) -> list[list[str]]:
        return [r.split("\t") for r in self.log.read_text(encoding="utf-8").splitlines()]

    def state(self, pct: int) -> None:
        reading = {"*": {"pct": pct, "at": "2026-12-14T15:00:00-05:00"}}
        Path(self.env["HART_STATUSLINE_DIR"], f"{SID}.json").write_text(json.dumps(reading))

    def test_the_row_has_reason_and_last_context(self) -> None:
        self.state(42)
        session_line.ended(SID, "clear", self.env, Path(self.env["HART_SESSIONS_DIR"]))
        ((at, ref, name, kind, reason, ctx),) = self.rows()
        self.assertEqual((ref, name, kind, reason, ctx), (SID[:8], "hart-7a", "ended", "clear", "42%"))
        self.assertTrue(datetime.fromisoformat(at).tzinfo)

    def test_no_reading_or_an_odd_reason(self) -> None:
        session_line.ended(SID, "prompt_input_exit\tx", self.env)
        self.assertEqual(self.rows()[0][4:], ["prompt_input_exitx", "-"])
        self.assertEqual(session_line.last_context("../x", self.env), "-")

    def test_the_four_field_readers_skip_it(self) -> None:
        self.state(10)
        session_line.ended(SID, "clear", self.env, Path(self.env["HART_SESSIONS_DIR"]))
        since = datetime.now().astimezone() - timedelta(minutes=1)
        self.assertEqual(session_line.idle_since(since, self.env), [])
        counts, _ = ctx_trial.clear_days(self.log)
        self.assertEqual(counts, {})

    def test_the_hook_logs_and_never_fails(self) -> None:
        self.state(63)
        env = {**os.environ, **self.env, "CLAUDE_PROJECT_DIR": str(hartlib.root.REPO_ROOT)}
        for raw in (json.dumps({"session_id": SID, "reason": "logout"}), "not json"):
            run = subprocess.run(
                [sys.executable, str(HOOK)], input=raw, capture_output=True, text=True, env=env, timeout=30
            )
            self.assertEqual(run.returncode, 0)
        self.assertEqual([r[3:] for r in self.rows()], [["ended", "logout", "63%"]])


if __name__ == "__main__":
    unittest.main()
