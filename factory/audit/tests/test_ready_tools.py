from __future__ import annotations

import subprocess
import sys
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
        for args in (["pr", "merge", "1"], ["pr", "edit", "1", "--title", "x"], ["pr", "list"]):
            with self.subTest(args=args), self.assertRaises(ReadyError):
                tools.gh(HERE, args)

    def test_lines_drops_empty_lines(self) -> None:
        self.assertEqual(ready_tools.lines("a\n\nb\n"), ["a", "b"])


class ChooseGate(unittest.TestCase):
    def gate(self, kind: str, touched: set[str], verdict: str, remote: bool = False) -> tuple[str, bool]:
        tools = ready_tools.Tools(gh_run=no_gh, private_gate=lambda _repo: verdict)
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

    def test_no_verdict_runs_remote(self) -> None:
        self.assertEqual(
            self.gate("full", {"www/a.html"}, "")[0], "remote: the private-reads check printed no verdict ('')"
        )


if __name__ == "__main__":
    unittest.main()
