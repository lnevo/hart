from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import clear_self  # noqa: E402
import clear_session  # noqa: E402
from test_clear_session import EMPTY_SCREEN, NEW, PID, SESSION, Base  # noqa: E402


class SelfBase(Base):
    def setUp(self) -> None:
        super().setUp()
        self.statuses: list[str] = []  # why: the registry status after each sleep, in order; the last one stays
        self.world.sleep = self.step
        self.spawned: list[tuple[list[str], dict[str, Any]]] = []

    def step(self, seconds: float) -> None:
        self.tick(seconds)
        if self.statuses:
            self.registry(self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0])

    def spawn(self, args: list[str], **kw: Any) -> None:
        self.spawned.append((args, kw))

    def recap_on_clear(self) -> None:
        def typed() -> None:
            self.log_cleared()
            self.assertTrue(clear_session.recap({"source": "clear", "session_id": NEW}, self.world))

        self.fake.on_type = typed

    def run_wait(self, timeout: float = 60.0) -> int:
        return clear_self.wait_and_clear(PID, SESSION, self.world, timeout)


class Start(SelfBase):
    def test_start_writes_marker_and_spawns_a_detached_waiter(self) -> None:
        text = clear_self.start(self.handover(), True, False, self.world, spawn=self.spawn)
        self.assertEqual(self.marker()["tasks"], "closed")
        args, kw = self.spawned[0]
        self.assertEqual(args[-5:], ["wait", "--pid", str(PID), "--session", SESSION])
        self.assertTrue(kw["start_new_session"])
        self.assertIs(kw["stdin"], subprocess.DEVNULL)
        self.assertIn("End the turn now", text)

    def test_start_dry_spawns_nothing(self) -> None:
        self.assertIn("no waiter", clear_self.start(self.handover(), True, True, self.world, spawn=self.spawn))
        self.assertEqual(self.spawned, [])

    def test_start_refuses_without_tasks_closed_and_spawns_nothing(self) -> None:
        self.assertIn("TASKS=closed", self.refused(clear_self.start, self.handover(), False, False, self.world))
        self.assertEqual(self.spawned, [])

    def test_start_runs_in_a_main_session_whose_ai_agent_ends_in_agent(self) -> None:
        # why: a main Claude Code session sets AI_AGENT=claude-code_<version>_agent too; subagent_guard stops subagents
        self.world.env = {**self.world.env, "AI_AGENT": "claude-code_2-1-353_agent"}
        self.assertIn("waiter started", clear_self.start(self.handover(), True, False, self.world, spawn=self.spawn))
        self.assertEqual(len(self.spawned), 1)

    def test_start_refuses_with_a_background_shell(self) -> None:
        self.fake.children.append((70002, "/bin/bash -c source /x/.claude/shell-snapshots/snapshot-1.sh && sleep 9"))
        why = self.refused(clear_self.start, self.handover(), True, False, self.world)
        self.assertIn("a shell (PID 70002)", why)


class Wait(SelfBase):
    def test_types_only_once_the_session_is_idle(self) -> None:
        self.make_ready()
        self.registry("busy")
        self.statuses = ["busy", "busy", "idle"]
        self.recap_on_clear()
        self.assertEqual(self.run_wait(), 0)
        self.assertEqual(self.fake.typed, ["/clear", "/rename hart-test lead", clear_session.CONTINUE])
        self.assertEqual(self.marker()["by"], NEW)
        self.assertIn("done (exit 0)", self.out[-1])

    def test_never_idle_times_out_and_types_nothing(self) -> None:
        self.make_ready()
        self.registry("busy")
        self.statuses = ["busy"]
        self.assertEqual(self.run_wait(timeout=30.0), 1)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("gave up, nothing typed: the session never went idle", self.out[-1])

    def test_busy_past_the_first_idle_limit_types_nothing(self) -> None:
        # why: a Stop hook or a queued message kept the turn going after clear-self; the handover is out of date
        self.make_ready()
        self.registry("busy")
        self.statuses = [*["busy"] * int(clear_self.WAIT.total_seconds() / clear_self.POLL + 1), "idle"]
        self.assertEqual(clear_self.wait_and_clear(PID, SESSION, self.world), 1)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("never went idle in 2 min", self.out[-1])

    def test_busy_again_after_idle_types_nothing(self) -> None:
        self.make_ready()
        self.registry("idle")
        self.statuses = ["busy"]
        self.assertEqual(self.run_wait(), 1)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("took new work", self.out[-1])

    def test_giving_up_marks_the_marker_so_a_later_clear_gets_no_old_recap(self) -> None:
        self.make_ready()
        self.registry("idle")
        self.statuses = ["busy"]
        self.assertEqual(self.run_wait(), 1)
        self.assertIn("clear-self gave up", self.marker()["why"])
        self.assertEqual(clear_session.recap({"source": "clear", "session_id": NEW}, self.world), "")

    def test_one_unreadable_registry_read_is_waited_out(self) -> None:
        self.make_ready()
        self.registry("busy")
        path = self.base / "sessions" / f"{PID}.json"
        good = path.read_text(encoding="utf-8")
        reads = iter(["{half", good])

        def step(seconds: float) -> None:
            self.tick(seconds)
            text = next(reads, None)
            path.write_text(text if text is not None else good.replace('"busy"', '"idle"'), encoding="utf-8")

        self.world.sleep = step
        self.recap_on_clear()
        self.assertEqual(self.run_wait(), 0)
        self.assertEqual(self.fake.typed[0], "/clear")

    def test_text_on_the_input_line_types_nothing(self) -> None:
        self.make_ready()
        self.fake.screen = EMPTY_SCREEN.replace("│ >    │", "│ > half a question │")
        self.assertEqual(self.run_wait(), 1)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("not empty", self.out[-1])

    def test_open_shell_after_idle_types_nothing(self) -> None:
        self.make_ready()
        self.fake.children.append((70005, "/bin/bash -c source /x/.claude/shell-snapshots/snapshot-2.sh && sleep 9"))
        self.assertEqual(self.run_wait(), 1)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("a shell (PID 70005)", self.out[-1])

    def test_a_check_that_passes_within_the_grace_types(self) -> None:
        self.make_ready()
        self.fake.children.append((70006, "/bin/bash -c source /x/.claude/shell-snapshots/snapshot-3.sh"))
        real = self.world.sleep

        def exit_shell(seconds: float) -> None:
            real(seconds)
            if self.clock[0] > 10:
                self.fake.children[:] = [c for c in self.fake.children if c[0] != 70006]

        self.world.sleep = exit_shell
        self.recap_on_clear()
        self.assertEqual(self.run_wait(), 0)
        self.assertEqual(self.fake.typed[0], "/clear")

    def test_session_replaced_types_nothing(self) -> None:
        self.make_ready()
        self.registry("idle", session=NEW)
        self.assertEqual(self.run_wait(), 1)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("cleared or replaced", self.out[-1])

    def test_no_marker_types_nothing(self) -> None:
        self.assertEqual(self.run_wait(), 1)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("no ready marker", self.out[-1])

    def test_a_peer_clear_running_types_nothing(self) -> None:
        self.make_ready()
        (self.base / "clear" / f"{PID}.lock").write_text(str(PID), encoding="utf-8")
        self.assertEqual(self.run_wait(), 1)
        self.assertEqual(self.fake.typed, [])
        self.assertIn("another clear-session runs", self.out[-1])


if __name__ == "__main__":
    import unittest

    unittest.main()
