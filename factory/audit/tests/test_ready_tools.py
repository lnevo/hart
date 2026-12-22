from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from collections.abc import Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent")
import ready_github  # noqa: E402
import ready_tools  # noqa: E402
from ready_text import ReadyError, Request  # noqa: E402

HERE = Path(".")


def no_gh(_repo: Path, args: Sequence[str]) -> subprocess.CompletedProcess[str]:
    raise AssertionError(f"gh {args} ran")


class ToolsGh(unittest.TestCase):
    def test_gh_runs_only_the_allowed_calls(self) -> None:
        tools = ready_tools.Tools(gh_run=no_gh)
        body = ["--body-file", "b.md"]
        for args in (
            ["pr", "merge", "1"],
            ["pr", "close", "1"],
            ["pr", "comment", "1"],
            ["api", "-X", "PUT", "x"],
            ["pr", "edit", "1", "--title", "x"],
            ["pr", "edit", "1", *body, "--title", "x"],
            ["pr", "edit", "agent/claude/other", *body],
            ["pr", "list"],
            ["pr", "list", "--state", "all"],
        ):
            with self.subTest(args=args), self.assertRaises(ReadyError):
                tools.gh(HERE, args)

    def test_lines_drops_empty_lines(self) -> None:
        self.assertEqual(ready_tools.lines("a\n\nb\n"), ["a", "b"])


class ChooseGate(unittest.TestCase):
    def setUp(self) -> None:
        self.plan_runs: list[str] = []

    def gate(self, kind: str, touched: set[str], verdict: str, remote: bool = False) -> tuple[str, bool]:
        tools = ready_tools.Tools(gh_run=no_gh, private_gate=lambda _repo: verdict)
        tools.plan_checks = lambda _repo, _say: self.plan_runs.append(verdict)
        return ready_github.choose_gate(HERE, tools, Request((), "", remote=remote), kind, touched)

    def test_remote_asked(self) -> None:
        self.assertEqual(
            self.gate("full", {"www/a.html"}, "github: x", remote=True), ("remote: REMOTE=1 asks for it", False)
        )

    def test_docs_change_has_no_remote_run(self) -> None:
        line, draft = self.gate("docs: only docs", {"wiki/a.md"}, "remote: never read")
        self.assertTrue(line.startswith("no remote run: a docs change"))
        self.assertFalse(draft)

    def test_process_code_is_a_github_gated_draft(self) -> None:
        line, draft = self.gate("light: x", {"factory/agent/ready.py"}, "github: nothing private")
        self.assertIn("process code changed (factory/agent/ready.py)", line)
        self.assertTrue(draft)

    def test_no_verdict_runs_the_plan_checks_on_a_draft(self) -> None:
        line, draft = self.gate("full", {"www/a.html"}, "")
        want = f"plan checks: the private-reads check printed no verdict (''); {ready_github.PLAN_NOTE}"
        self.assertEqual((want, True), (line, draft))

    def test_a_private_read_runs_the_plan_checks_on_a_draft_even_for_process_code(self) -> None:
        verdict = "remote: x reads ext:anyrail-plan (check levels-page)"
        want = f"plan checks: x reads ext:anyrail-plan (check levels-page); {ready_github.PLAN_NOTE}"
        for touched in ({"jmri/build/schematic/plan_lengths.py"}, {"factory/agent/ready.py"}):
            with self.subTest(touched=touched):
                self.assertEqual((want, True), self.gate("full", touched, verdict))
        self.assertEqual([verdict, verdict], self.plan_runs)  # why: choose_gate runs them, before any push

    def test_no_other_gate_runs_the_plan_checks(self) -> None:
        self.gate("full", {"www/a.html"}, "github: x", remote=True)
        self.gate("docs: only docs", {"wiki/a.md"}, "remote: never read")
        self.gate("full", {"www/a.html"}, "github: nothing private")
        self.assertEqual([], self.plan_runs)

    def test_the_skip_line_names_the_plan_checks_only_when_they_ran(self) -> None:
        self.assertIn(ready_tools.PLAN_RAN, ready_tools.ci_skip_line(False, plan_ran=True))
        self.assertNotIn(ready_tools.PLAN_RAN, ready_tools.ci_skip_line(False))


class GateRun(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def tools(self, calls: list[str]) -> ready_tools.Tools:
        def remote(_repo: Path, log: Path, _cmd: Sequence[str]) -> int:
            calls.append("remote")
            log.write_text("ALL PASSED\n")
            return 0

        def plan(_repo: Path, _say: object) -> None:
            calls.append("plan")

        return ready_tools.Tools(gh_run=no_gh, remote=remote, plan_checks=plan, log_dir=self.dir, say=lambda _t: None)

    def test_each_gate_line_runs_its_one_check(self) -> None:
        for gate, want, logged in (
            ("remote: REMOTE=1 asks for it", ["remote"], True),
            (f"{ready_github.PLAN_GATE} a reads ext:plan; note", [], False),  # why: choose_gate ran them
            ("GitHub gate: process code changed", [], False),
            ("no remote run: a docs change", [], False),
        ):
            with self.subTest(gate=gate):
                calls: list[str] = []
                log = ready_github.gate_run(self.dir, self.tools(calls), "agent/claude/x", "0" * 40, gate)
                self.assertEqual((want, logged), (calls, log is not None))


if __name__ == "__main__":
    unittest.main()
