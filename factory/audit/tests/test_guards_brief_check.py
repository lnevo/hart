"""Agent-launch brief check, .claude/hooks/brief_check.py (wiki/AGENTS_GIT.md)."""

from __future__ import annotations

import json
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

from guards_case import ROOT, load  # noqa: E402

HOOK = ROOT / ".claude/hooks/brief_check.py"
CHECK = load(HOOK, "brief_check_test")
SETTINGS = ROOT / ".claude/settings.json"


def launch(agent: str, prompt: str, tool: str = "Agent") -> dict:
    return {"tool_name": tool, "tool_input": {"subagent_type": agent, "prompt": prompt, "description": "x"}}


def start(payload: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True, timeout=30)


class Slips(unittest.TestCase):
    def test_make_land_in_a_lane_brief_warns(self) -> None:
        for prompt in (
            "Fix the page. Ship with make ready, then make land PR=N.",
            "Run make land-wait PR=2079 when the check is green.",
            "When done, run `make land PR=2079` yourself.",
            "Ship with make ready, then the main session reviews, and you run make land PR=N.",
            "If there is no conflict, run make land PR=5.",
            "Do not stop at make ready, run make land PR=5.",
            "Then run make -C . land PR=3.",
            "Then run make\nland PR=3.",
            "Then run python3 factory/agent/land.py 3.",
            "Then run make highball PR=3.",
            "Run make highball-wait PR=3 when green.",
        ):
            with self.subTest(prompt=prompt):
                text = CHECK.warning(launch("docs-keeper", prompt))
                self.assertIsNotNone(text)
                self.assertIn("lane agents stop at make ready", text)
                self.assertIn("docs-keeper", text)

    def test_finding_verifier_without_triage_warns(self) -> None:
        for prompt in (
            "Run /code-review high and send each finding to finding-verifier.",
            "Verify every finding with the finding-verifier agent before fixing.",
        ):
            with self.subTest(prompt=prompt):
                text = CHECK.warning(launch("process-engineer", prompt))
                self.assertIsNotNone(text)
                self.assertIn("make triage PR=N FINDINGS=<file>", text)

    def test_both_slips_name_both_fixes(self) -> None:
        text = CHECK.warning(launch("tool-fixer", "Send findings to finding-verifier. Then make land PR=1."))
        self.assertIn("make triage", text)
        self.assertIn("main session runs make land", text)

    def test_every_editing_agent_is_checked(self) -> None:
        for agent in (
            "process-engineer",
            "tool-fixer",
            "schematic-builder",
            "site-builder",
            "docs-keeper",
            "data-lane",
        ):
            with self.subTest(agent=agent):
                self.assertTrue(CHECK.is_editing_agent(agent))
                self.assertIsNotNone(CHECK.warning(launch(agent, "Then make land PR=5.")))

    def test_task_tool_name_is_checked(self) -> None:
        self.assertIsNotNone(CHECK.warning(launch("site-builder", "Then make land PR=5.", tool="Task")))


class Silent(unittest.TestCase):
    def test_negated_or_handed_off_land_is_silent(self) -> None:
        for prompt in (
            "Do NOT make land.",
            "Do not run make land; report the PR.",
            "Never run make land or make land-wait.",
            "The main session runs make land.",
            "Stop at make ready: subagents cannot run make land; the main session lands it.",
            "Report ready #N <head>; the coordinator runs make land PR=N.",
            "make land is the main session's step.",
            "You can't run make land, so stop at make ready.",
            "Stop at make ready, don't make land.",
            "Stop at make ready and don’t run make land.",
            "Subagents mustn't run make land-wait.",
            "Never edit tables.xml or run make land.",
            "Fix the retry loop in factory/agent/land.py and its tests.",
            "Read wiki/AGENTS_GIT.md: the main session runs make land.",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(CHECK.warning(launch("docs-keeper", prompt)))

    def test_triage_named_or_verifier_negated_is_silent(self) -> None:
        for prompt in (
            "Send findings to finding-verifier through make triage PR=N FINDINGS=f.json.",
            "Run make triage PR=N FINDINGS=<file>; it starts a headless finding-verifier per finding.",
            "You cannot launch finding-verifier; verify the findings yourself with the triage target.",
            "Do not send findings to finding-verifier.",
        ):
            with self.subTest(prompt=prompt):
                self.assertIsNone(CHECK.warning(launch("process-engineer", prompt)))

    def test_read_only_and_general_agents_are_silent(self) -> None:
        prompt = "Send each finding to finding-verifier, then make land PR=3."
        for agent in ("finding-verifier", "advisor", "site-reviewer", "voice-reviewer", "general-purpose", "Explore"):
            with self.subTest(agent=agent):
                self.assertFalse(CHECK.is_editing_agent(agent))
                self.assertIsNone(CHECK.warning(launch(agent, prompt)))

    def test_odd_agent_names_are_not_read_as_paths(self) -> None:
        for agent in ("../agents/tool-fixer", "tool-fixer.md", "", "a/b"):
            with self.subTest(agent=agent):
                self.assertIsNone(CHECK.warning(launch(agent, "Then make land PR=5.")))

    def test_other_tools_and_bad_payloads_are_silent(self) -> None:
        payloads: tuple[object, ...] = (
            None,
            [],
            "text",
            {},
            {"tool_name": "Bash", "tool_input": {"command": "make land PR=1"}},
            {"tool_name": "Agent", "tool_input": "x"},
            {"tool_name": "Agent", "tool_input": {"subagent_type": 3, "prompt": "make land"}},
            {"tool_name": "Agent", "tool_input": {"subagent_type": "tool-fixer", "prompt": None}},
        )
        for payload in payloads:
            with self.subTest(payload=payload):
                self.assertIsNone(CHECK.warning(payload))

    def test_missing_agents_folder_is_silent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(CHECK.warning(launch("tool-fixer", "Then make land PR=5."), agents_dir=tmp))


class AsAHook(unittest.TestCase):
    def test_warning_is_context_and_exit_zero(self) -> None:
        done = start(json.dumps(launch("docs-keeper", "Then make land PR=5.")))
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertNotIn("decision", out)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "PreToolUse")
        self.assertNotIn("permissionDecision", out["hookSpecificOutput"])
        self.assertIn("make ready", out["hookSpecificOutput"]["additionalContext"])

    def test_clean_brief_prints_nothing(self) -> None:
        done = start(json.dumps(launch("docs-keeper", "Stop at make ready; the main session lands.")))
        self.assertEqual((done.returncode, done.stdout), (0, ""))

    def test_unreadable_input_never_blocks(self) -> None:
        for raw in ("", "{not json", "\x00\xff", "[1, 2]"):
            with self.subTest(raw=raw):
                done = start(raw)
                self.assertEqual(done.returncode, 0)
                self.assertEqual(done.stdout, "")

    def test_registered_on_agent_launch(self) -> None:
        groups = json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
        found = [g for g in groups for h in g["hooks"] if h["command"].endswith('run_hook.sh" brief_check.py')]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["matcher"], "Agent|Task")


if __name__ == "__main__":
    unittest.main()
