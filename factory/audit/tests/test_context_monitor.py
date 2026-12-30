from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from typing import Any
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import context_monitor as cm  # noqa: E402

HOOK = hartlib.root.REPO_ROOT / ".claude/hooks/context_gauge.py"
SID = "aaaa1111-bbbb-2222-cccc-333333333333"


class Hook(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def statusline(self, pct: int, at: datetime) -> None:
        path = self.base / "statusline" / f"{SID}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"*": {"pct": pct, "at": at.isoformat()}}), encoding="utf-8")

    def run_hook(self, payload: dict[str, object]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(HOOK)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env={"PATH": "/usr/bin:/bin", "HART_CACHE": str(self.base)},
            check=False,
        )

    def load(self) -> Any:
        spec = importlib.util.spec_from_file_location("hook_under_test", HOOK)
        module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(module)  # type: ignore[union-attr]
        return module

    def test_a_subagent_gets_no_handover_order_and_leaves_it_for_the_main_session(self) -> None:
        self.statusline(75, datetime.now().astimezone())
        payload: dict[str, object] = {"hook_event_name": "PostToolUse", "session_id": SID}
        done = self.run_hook({**payload, "agent_id": "a1"})
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertIn("finish the step in hand", self.run_hook(payload).stdout)
        hook, now = self.load(), datetime.now().astimezone()
        call: dict[str, object] = {"hook_event_name": "PreToolUse", "session_id": SID, "tool_name": "Bash"}
        with mock.patch.object(hook, "spend_ready", return_value={"spent": True}) as spend:
            self.assertIsNone(hook.respond({**call, "agent_id": "a1"}, now, cm))
            spend.assert_not_called()
            self.assertEqual(hook.respond(call, now, cm), {"spent": True})

    def test_the_order_comes_once_at_the_threshold_and_again_only_after_a_real_fall(self) -> None:
        now = datetime.now().astimezone()
        climb = [(30, False), (69, False), (70, True), (85, False), (69, False), (71, False), (60, False), (70, True)]
        for pct, told in climb:
            self.statusline(pct, now)
            self.assertEqual(bool(cm.handover_order(SID, now, self.base)), told, pct)

    def test_unreadable_payload_lets_the_call_through_and_says_why(self) -> None:
        done = subprocess.run([sys.executable, str(HOOK)], input="{", capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0)
        self.assertIn("context_monitor: skipped", done.stderr)


if __name__ == "__main__":
    unittest.main()
