#!/usr/bin/env hart-python
"""The Agent experience card, over made-up transcripts and events."""

import json
import os
import sys
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")

import report_cards_ax as ax  # noqa: E402
from report_cards_code import MeasureError, Tree  # noqa: E402

NOW = datetime.now(UTC)
AT = (NOW - timedelta(hours=3)).isoformat().replace("+00:00", "Z")
OLD = (NOW - timedelta(days=9)).isoformat().replace("+00:00", "Z")


def reply(mid: str, *tools: tuple, stop: str = "tool_use", at: str = AT) -> dict:
    uses = [{"type": "tool_use", "id": i, "name": n, "input": given} for i, n, given in tools]
    usage = {"input_tokens": 10, "cache_read_input_tokens": 990}
    message = {"id": mid, "model": "claude-x", "stop_reason": stop, "usage": usage, "content": uses}
    return {"type": "assistant", "timestamp": at, "message": message}


def error(call: str, text: str) -> dict:
    block = {"type": "tool_result", "tool_use_id": call, "is_error": True, "content": text}
    return {"type": "user", "timestamp": AT, "message": {"content": [block]}}


def write(path: Path, *rows: dict, age: float = 3) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows), encoding="utf-8")
    then = (NOW - timedelta(hours=age)).timestamp()
    os.utime(path, (then, then))


class AxTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = Path(folder.name)
        self.repo, self.main = top / "repo", top / "projects/-hart"
        self.events = top / "events"
        env = {"HART_CLAUDE_PROJECTS": str(top / "projects"), "HART_EVENTS_DIR": str(self.events)}
        for patch in (mock.patch.dict(os.environ, env), mock.patch.object(ax, "HOOKS_LOG", top / "hooks")):
            patch.start()
            self.addCleanup(patch.stop)
        for rel in (".claude/agents/fixer.md", ".claude/skills/used/SKILL.md", ".claude/skills/idle/SKILL.md"):
            write(self.repo / rel)

    def helper(self, name: str, side: dict, *rows: dict, age: float = 3) -> None:
        path = self.main / "s1/subagents" / f"{name}.jsonl"
        write(path, *rows, age=age)
        write(path.with_suffix(".meta.json"), side)

    def transcripts(self) -> dict:
        return ax.transcript_measures(self.repo, NOW)

    def test_helpers_count_by_their_end_and_forks_stand_apart(self):
        call = ("c1", "Bash", {})
        self.helper("a", {"agentType": "fixer", "toolUseId": "t"}, reply("m", ("h", "SubagentHandback", {})))
        self.helper("b", {"agentType": "general-purpose", "toolUseId": "t"}, reply("m", call))
        self.helper("c", {"agentType": "general-purpose", "name": "code-review"}, reply("m", stop="end_turn"))
        self.helper("web", {"agentType": "web-fetch", "toolUseId": "t"}, reply("m", stop="end_turn"))
        self.helper("running", {"agentType": "fixer", "toolUseId": "t"}, reply("m", call), age=0.1)
        write(self.main / "s1/subagents/workflows/w/d.jsonl", reply("m", call))
        got = self.transcripts()
        self.assertAlmostEqual(got["helpers_finished_share"], 3 / 4)
        self.assertAlmostEqual(got["named_agent_launch_share"], 2 / 3)
        self.assertEqual((got["helper_launches"], got["review_fork_launches"], got["web_reader_launches"]), (3, 1, 1))

    def test_only_a_failure_we_could_fix_counts_and_each_call_once(self):
        texts = ["Permission to use Bash with x", "Exit code 1 Permission to use x", "PreToolUse:Bash hook error: x"]
        texts.append("<tool_use_error>This call has not run")
        calls = [reply("m", (f"c{i}", "Bash", {})) for i in range(4)]
        old = reply("m0", ("c9", "Bash", {}), at=OLD)
        write(self.main / "s1.jsonl", old, *calls, calls[0], *[error(f"c{i}", t) for i, t in enumerate(texts)])
        self.assertEqual(self.transcripts()["fixable_failed_call_share"], 1 / 4)

    def test_a_timeout_counts_though_it_is_no_error(self):
        out = error("c1", "3 lines\nCommand did not complete within its 120s timeout and was moved to the background")
        del out["message"]["content"][0]["is_error"]
        write(self.main / "s1.jsonl", reply("m", ("c1", "Bash", {}), ("c2", "Bash", {})), out)
        self.assertEqual(self.transcripts()["fixable_failed_call_share"], 1 / 2)

    def test_an_odd_helper_or_record_costs_only_itself(self):
        write(self.main / "s1/subagents/a.jsonl", reply("m", ("c1", "Bash", {}), stop="end_turn"))
        self.helper(
            "b", {"agentType": "fixer", "toolUseId": "t"}, {"type": "assistant", "message": ["odd"]}, *[reply("m")] * 99
        )
        got = self.transcripts()
        self.assertEqual((got["named_agent_launch_share"], got["helper_launches_of_unknown_kind"]), (1, 1))
        self.assertEqual(got["fixable_failed_call_share"], 0)

    def test_a_source_whose_rows_changed_shape_is_an_error(self):
        odd = {"type": "assistant", "message": ["odd"]}
        write(self.main / "s1.jsonl", reply("m", ("c1", "Bash", {})), odd)
        write(self.events / f"{NOW.astimezone().date()}.jsonl", {"at": AT, "kind": "context", "session": "a"})
        write(self.repo / ".claude/hooks/guards.json", {"guard": [{"id": "push"}]})
        write(ax.HOOKS_LOG / "blocks.jsonl", {"at": AT, "id": "push"})
        sources = (self.transcripts, lambda: ax.event_measures(NOW), lambda: ax.guard_measures(self.repo, NOW))
        for source in sources:
            with self.assertRaisesRegex(MeasureError, "another shape"):
                source()

    def test_only_listed_guards_of_the_window_count(self):
        write(self.repo / ".claude/hooks/guards.json", {"guard": [{"id": "push"}]})
        rows = [{"at": AT, "rule": "push"}, {"at": AT, "rule": "free text"}, {"at": OLD, "rule": "push"}]
        write(ax.HOOKS_LOG / "blocks.jsonl", *rows)
        write(ax.HOOKS_LOG / "blocks-2026-01-01.jsonl", *rows[:1] * 99)
        with (ax.HOOKS_LOG / "blocks.jsonl").open("a") as log:
            log.write('{"at": "2026')
        self.assertEqual(ax.guard_measures(self.repo, NOW), {"guard_rule_push": 100})

    def test_a_session_start_is_fresh_or_after_a_clear(self):
        def hook(name: str) -> dict:
            fact = {"hookEvent": "SessionStart", "hookName": name, "durationMs": 1500}
            return {"type": "attachment", "timestamp": AT, "attachment": fact}

        skill = ("c1", "Skill", {"skill": "used"})
        started, cleared = hook("SessionStart:startup"), hook("SessionStart:clear")
        write(self.main / "s1.jsonl", hook("SessionStart"), started, hook("SessionStart:compact"), reply("m", skill))
        big = reply("m2", ("c2", "Bash", {}))
        big["message"]["usage"]["input_tokens"] = 1010
        typed = {
            "message": {"content": "<command-name>/used</command-name>"},
            "type": "user",
            "timestamp": AT,
            "uuid": "u",
        }
        other = reply("m4", ("c3", "Skill", {"skill": "private-name"}))
        write(self.main / "s2.jsonl", cleared, big, reply("m3"), reply("m", skill), typed, other)
        huge = reply("m5")
        huge["message"]["usage"]["input_tokens"] = 9010
        write(self.main / "s3.jsonl", huge)
        small = reply("m6") | {"entrypoint": "sdk-cli"}
        small["message"]["usage"]["input_tokens"] = 0
        write(self.main / "s4.jsonl", hook("SessionStart:startup"), small)
        got = self.transcripts()
        self.assertFalse([key for key in got if "private-name" in key])
        kinds = ("fresh_start_interactive", "fresh_start_sdk_cli", "after_clear")
        self.assertEqual([got[f"context_tokens_{kind}"] for kind in kinds], [1000, 990, 2000])
        self.assertEqual(got["session_start_hook_seconds"], 1.5)  # why: the median of 4.5, 1.5 and 1.5
        self.assertEqual((got["skills_used_1_day"], got["skill_idle_uses_30_days"]), (1, 0))
        self.assertEqual(got["skill_used_uses_1_day"], 2)

    def test_a_red_test_is_not_a_fault_of_make_ready(self):
        ready = [{"exit": 0}, {"exit": 0}, {"exit": 1, "step": "tests"}, {"exit": 1, "step": "push"}]
        rows = [{"kind": "ready", **r} for r in ready]
        rows += [{"kind": "context", "session": s, "context": n} for s, n in (("a", 90), ("a", 20), ("b", 84))]
        write(self.events / f"{NOW.astimezone().date()}.jsonl", *[{"at": AT, **r} for r in rows])
        got = ax.event_measures(NOW)
        self.assertEqual((got["ready_own_steps_pass_share"], got["ready_pass_share"]), (0.75, 0.5))
        self.assertEqual(got["sessions_context_full_share"], 0.5)

    def test_a_source_that_cannot_be_read_is_missing_never_zero(self):
        with (
            mock.patch.dict(os.environ, {"HART_JOBS_DIR": str(self.events / "none")}),
            mock.patch.object(ax.engineer, "read", return_value=[]),
        ):
            got, extra = ax.ax_measures(Tree(self.repo, self.repo, "x"), {})
        self.assertEqual((got, set(extra["errors"])), ({}, {"transcripts", "events", "jobs", "guards", "engineers"}))

    def test_the_engineers_have_their_own_number(self):
        with mock.patch.object(ax.engineer, "read", return_value=[{"context": 90}, {"context": 20}]):
            self.assertEqual(ax.engineer_measures(NOW), {"engineers_context_full_share": 0.5})


if __name__ == "__main__":
    unittest.main()
