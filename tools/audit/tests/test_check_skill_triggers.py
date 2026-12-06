from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/audit")
import check_skill_triggers as T  # noqa: E402

DESCRIBED = {
    "skill:deploy": "Use when live artifacts need to reach the Pi, or when deploy_hartrailroad.sh fails.",
    "agent:tool-fixer": "Fixes to repo tools and checks under tools/audit/.",
}


def table(pick=None, miss=None) -> dict:
    return {
        "pick": pick if pick is not None else [{"prompt": "Deploy to the Pi.", "keys": ["deploy", "Pi"]}] * 2,
        "miss": miss if miss is not None else [{"prompt": "Fix a check.", "instead": "agent:tool-fixer"}] * 2,
    }


def good() -> dict:
    return {
        "skill:deploy": table(
            pick=[
                {"prompt": "Deploy to the Pi.", "keys": ["deploy", "Pi"]},
                {"prompt": "deploy_hartrailroad.sh failed again.", "keys": ["deploy_hartrailroad.sh"]},
            ]
        ),
        "agent:tool-fixer": table(
            pick=[
                {"prompt": "Fix a check in tools/audit/.", "keys": ["check", "tools/audit/"]},
                {"prompt": "Fix one of the checks.", "keys": ["fix", "checks"]},
            ],
            miss=[{"prompt": "Deploy it."}, {"prompt": "Nothing fits.", "instead": "none"}],
        ),
    }


def problems(data: dict) -> list[str]:
    return T.problems(T.parse(data), DESCRIBED)


class TheRepoFile(unittest.TestCase):
    def test_every_skill_and_agent_has_prompts_that_pass(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = T.main([])
        self.assertEqual(code, 0, out.getvalue())

    def test_ids_come_from_the_folder_or_the_file_name(self) -> None:
        self.assertEqual(T.entry_id("tools/wiring/.claude/skills/lcos-signals/SKILL.md"), "skill:lcos-signals")
        self.assertEqual(T.entry_id(".claude/agents/tool-fixer.md"), "agent:tool-fixer")


class KeyMatch(unittest.TestCase):
    def test_a_key_matches_at_a_word_start_in_any_case(self) -> None:
        self.assertTrue(T.has("A deploy failed", "Deploy"))
        self.assertTrue(T.has("it was deployed", "deploy"))
        self.assertTrue(T.has("see www.hartrailroad.com/x", "hartrailroad.com"))
        self.assertFalse(T.has("redeploy it", "deploy"))
        self.assertFalse(T.has("hand-off", "hand off"))


class Check(unittest.TestCase):
    def test_a_good_file_passes(self) -> None:
        self.assertEqual(problems(good()), [])

    def test_a_skill_with_no_entry_and_an_entry_with_no_skill_fail(self) -> None:
        data = good()
        data["agent:gone"] = data.pop("agent:tool-fixer")
        out = problems(data)
        self.assertTrue(any(p.startswith("agent:tool-fixer: no entry") for p in out), out)
        self.assertTrue(any(p.startswith("agent:gone: no skill or agent") for p in out), out)

    def test_too_few_prompts_fail(self) -> None:
        data = good()
        data["skill:deploy"]["pick"] = data["skill:deploy"]["pick"][:1]
        data["skill:deploy"]["miss"] = []
        out = problems(data)
        self.assertIn("skill:deploy: 1 pick prompt(s), at least 2", out)
        self.assertIn("skill:deploy: 0 near-miss prompt(s), at least 2", out)

    def test_a_key_missing_from_the_prompt_or_the_description_fails(self) -> None:
        data = good()
        data["skill:deploy"]["pick"][0] = {"prompt": "Deploy to the Pi.", "keys": ["deploy", "Windows"]}
        data["skill:deploy"]["pick"][1] = {"prompt": "Ship it.", "keys": []}
        out = problems(data)
        self.assertIn("skill:deploy: key 'Windows' is not in the prompt 'Deploy to the Pi.'", out)
        self.assertIn("skill:deploy: key 'Windows' is not in its description", out)
        self.assertIn("skill:deploy: pick prompt 'Ship it.' has no keys", out)

    def test_a_prompt_two_descriptions_claim_fails(self) -> None:
        data = good()
        data["agent:tool-fixer"]["pick"][0] = {"prompt": "Fix a check in tools/audit/.", "keys": ["fix"]}
        self.assertEqual(problems(data), [])
        described = {**DESCRIBED, "skill:deploy": DESCRIBED["skill:deploy"] + " A fix too."}
        out = T.problems(T.parse(data), described)
        self.assertEqual(len(out), 1, out)
        self.assertIn("agent:tool-fixer: skill:deploy also claims 'Fix a check in tools/audit/.'", out[0])

    def test_the_same_pick_prompt_in_two_entries_fails(self) -> None:
        data = good()
        data["agent:tool-fixer"]["pick"][1] = {"prompt": "Deploy to the Pi.", "keys": ["fixes"]}
        out = problems(data)
        self.assertTrue(any("is also a pick prompt of skill:deploy" in p for p in out), out)

    def test_a_bad_near_miss_fails(self) -> None:
        data = good()
        data["skill:deploy"]["miss"] = [
            {"prompt": "Run it.", "instead": "agent:nobody"},
            {"prompt": "Deploy to the Pi.", "instead": "none"},
        ]
        out = problems(data)
        self.assertTrue(any("instead='agent:nobody', not an entry" in p for p in out), out)
        self.assertIn("skill:deploy: near-miss 'Deploy to the Pi.' is also a pick for this entry", out)

    def test_a_prompt_with_no_text_is_refused(self) -> None:
        with self.assertRaises(T.TriggersError):
            T.parse({"skill:deploy": {"pick": [{"keys": ["deploy"]}]}})


class Live(unittest.TestCase):
    def entries(self) -> list:
        return T.parse(good())

    def test_cases_say_what_each_prompt_should_get(self) -> None:
        got = T.cases(self.entries(), {"agent:tool-fixer"})
        self.assertEqual(
            got,
            [
                ("Fix a check in tools/audit/.", "agent:tool-fixer", "=agent:tool-fixer"),
                ("Fix one of the checks.", "agent:tool-fixer", "=agent:tool-fixer"),
                ("Deploy it.", "agent:tool-fixer", "!agent:tool-fixer"),
                ("Nothing fits.", "agent:tool-fixer", "=none"),
            ],
        )
        self.assertTrue(T.passed("!agent:tool-fixer", "skill:deploy"))
        self.assertFalse(T.passed("=none", "skill:deploy"))

    def test_answers_read_the_json_array_from_the_result(self) -> None:
        raw = json.dumps({"result": 'Here:\n["skill:deploy", "none"]'})
        self.assertEqual(T.answers(raw, 2), ["skill:deploy", "none"])
        with self.assertRaises(T.TriggersError):
            T.answers(raw, 3)

    def test_the_run_uses_no_tools_and_reports_wrong_picks(self) -> None:
        picks = ["agent:tool-fixer", "skill:deploy", "agent:tool-fixer", "none"]
        done = subprocess.CompletedProcess([], 0, stdout=json.dumps({"result": json.dumps(picks)}), stderr="")
        out = io.StringIO()
        with mock.patch.object(T.subprocess, "run", return_value=done) as run, contextlib.redirect_stdout(out):
            code = T.live(self.entries(), DESCRIBED, {"agent:tool-fixer"}, "sonnet", dry=False)
        self.assertEqual(code, 1)
        argv = run.call_args.args[0]
        self.assertEqual(argv[:2], ["claude", "-p"])
        self.assertEqual(argv[argv.index("--tools") + 1], "")
        self.assertEqual(argv[-2:], ["--model", "sonnet"])
        self.assertIn("Fix one of the checks.", run.call_args.kwargs["input"])
        text = out.getvalue()
        self.assertIn("'Fix one of the checks.' picked skill:deploy; should pick agent:tool-fixer", text)
        self.assertIn("'Deploy it.' picked agent:tool-fixer; should not pick agent:tool-fixer", text)
        self.assertIn("2 of 4 prompts picked as the file says", text)

    def test_an_unknown_only_id_is_refused_before_any_call(self) -> None:
        with mock.patch.object(T.subprocess, "run") as run:
            for dry in (False, True):
                with self.assertRaisesRegex(T.TriggersError, "skill:deplyo"):
                    T.live(self.entries(), DESCRIBED, {"skill:deplyo"}, None, dry=dry)
        run.assert_not_called()

    def test_no_prompts_to_ask_is_refused(self) -> None:
        with self.assertRaisesRegex(T.TriggersError, "no prompts"):
            T.live([], DESCRIBED, set(), None, dry=False)

    def test_an_unknown_only_id_exits_2(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = T.main(["--live", "--dry-run", "--only", "skill:deplyo"])
        self.assertEqual(code, 2)
        self.assertIn("skill:deplyo", err.getvalue())

    def test_malformed_claude_output_is_a_triggers_error(self) -> None:
        for raw in (
            "not json",
            json.dumps({"subtype": "error_max_turns"}),
            json.dumps({"result": 'see [below]: ["a"]'}),
            json.dumps({"result": None}),
        ):
            with self.subTest(raw=raw), self.assertRaises(T.TriggersError):
                T.answers(raw, 1)

    def test_a_stalled_claude_is_a_triggers_error(self) -> None:
        stalled = subprocess.TimeoutExpired(["claude"], T.TIMEOUT)
        with mock.patch.object(T.subprocess, "run", side_effect=stalled) as run:
            with self.assertRaisesRegex(T.TriggersError, "no answer"):
                T.live(self.entries(), DESCRIBED, {"agent:tool-fixer"}, None, dry=False)
        self.assertEqual(run.call_args.kwargs["timeout"], T.TIMEOUT)

    def test_a_dry_run_calls_nothing(self) -> None:
        out = io.StringIO()
        with mock.patch.object(T.subprocess, "run") as run, contextlib.redirect_stdout(out):
            code = T.live(self.entries(), DESCRIBED, set(), None, dry=True)
        self.assertEqual(code, 0)
        run.assert_not_called()
        self.assertIn("claude -p --output-format json --tools '' --no-session-persistence <<EOF", out.getvalue())


if __name__ == "__main__":
    unittest.main()
