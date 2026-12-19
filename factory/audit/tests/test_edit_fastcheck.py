"""Tests of .claude/hooks/edit_fastcheck.py (wiki/projects/ci-repeat-work.md)."""

from __future__ import annotations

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

from guards_case import ROOT, load  # noqa: E402

HOOK = ROOT / ".claude/hooks/edit_fastcheck.py"
CHILD = {
    "ok": "raise SystemExit(0)",
    "fail": "print('FAIL: no row'); raise SystemExit(1)",
    "error": "raise SystemExit(2)",
}


def make_repo(root: Path, ceiling: str, docs: str = "ok") -> None:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    for rel, body in (
        ("factory/audit/check_factory_ceiling.py", CHILD[ceiling]),
        ("factory/audit/check_agent_docs.py", CHILD[docs]),
        ("factory/thing.py", "x = 1\n"),
        ("wiki/page.md", "text\n"),
        ("factory/audit/factory_ceiling.csv", "date,pr_or_branch,lines_added,reason\n"),
        ("jmri/other.xml", "<a/>\n"),
    ):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(body + "\n")


class EditFastcheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(os.path.realpath(self.tmp.name))
        self.addCleanup(self.tmp.cleanup)
        self.hook = load(HOOK, "edit_fastcheck")

    def start(self, path: Path | str, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
        payload = stdin if stdin is not None else json.dumps({"tool_input": {"file_path": str(path)}})
        return subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True, timeout=60)

    def context(self, done: subprocess.CompletedProcess[str]) -> str:
        return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"] if done.stdout else ""

    def test_failing_ceiling_warns_with_exit_0_and_no_stderr(self) -> None:
        make_repo(self.root, "fail")
        done = self.start(self.root / "factory/thing.py")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("factory-ceiling would fail ready", self.context(done))
        self.assertIn("FAIL: no row", self.context(done))

    def test_passing_check_says_nothing(self) -> None:
        make_repo(self.root, "ok")
        done = self.start(self.root / "factory/thing.py")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_csv_edit_runs_the_ceiling_check(self) -> None:
        make_repo(self.root, "fail")
        self.assertIn("factory-ceiling", self.context(self.start(self.root / "factory/audit/factory_ceiling.csv")))

    def test_markdown_edit_runs_agent_docs_not_ceiling(self) -> None:
        make_repo(self.root, "fail", docs="fail")
        text = self.context(self.start(self.root / "wiki/page.md"))
        self.assertIn("agent-docs would fail", text)
        self.assertNotIn("factory-ceiling", text)

    def test_other_files_run_nothing(self) -> None:
        make_repo(self.root, "fail", docs="fail")
        done = self.start(self.root / "jmri/other.xml")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertFalse((self.root / ".claude/logs/edit_fastcheck.log").exists())

    def test_a_check_that_cannot_run_is_skipped_not_a_warning(self) -> None:
        make_repo(self.root, "error")
        done = self.start(self.root / "factory/thing.py")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))
        self.assertIn("\tskipped\t", (self.root / ".claude/logs/edit_fastcheck.log").read_text())

    def test_each_run_is_logged_with_its_time(self) -> None:
        make_repo(self.root, "ok")
        self.start(self.root / "factory/thing.py")
        fields = (self.root / ".claude/logs/edit_fastcheck.log").read_text().splitlines()[0].split("\t")
        self.assertEqual((fields[1], fields[2], fields[4]), ("factory-ceiling", "ok", "factory/thing.py"))
        float(fields[3])
        self.assertIn("factory-ceiling: 1 run(s)", self.hook.report(str(self.root)))
        self.assertIn("not covered: boundaries", self.hook.report(str(self.root)))

    def test_unreadable_payloads_exit_0_silently(self) -> None:
        for stdin in ("", "not json", "[]", "null", '{"tool_input": 3}', '{"tool_input": {"file_path": 7}}'):
            done = self.start("", stdin)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), stdin)

    def test_a_file_outside_any_repo_or_missing_runs_nothing(self) -> None:
        make_repo(self.root, "fail")
        for path in (self.root / "factory/gone.py", Path(self.tmp.name).parent / "nowhere.py"):
            done = self.start(path)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""), str(path))

    def test_a_child_that_cannot_start_or_hangs_is_skipped(self) -> None:
        make_repo(self.root, "fail")
        for err in (OSError("no python"), subprocess.TimeoutExpired("x", 5)):
            with mock.patch.object(self.hook.subprocess, "run", side_effect=err):
                self.assertEqual(
                    self.hook.run_one(str(self.root), "factory/audit/check_factory_ceiling.py")[0], "skipped"
                )

    def test_main_swallows_any_error_and_writes_no_stderr(self) -> None:
        make_repo(self.root, "fail")
        payload = json.dumps({"tool_input": {"file_path": str(self.root / "factory/thing.py")}})
        err = mock.MagicMock()
        with (
            mock.patch.object(self.hook, "warnings_for", side_effect=RuntimeError("boom")),
            mock.patch.object(self.hook.sys, "stdin", mock.MagicMock(read=lambda: payload)),
            mock.patch.object(self.hook.sys, "stderr", err),
        ):
            self.assertEqual(self.hook.main(), 0)
        err.write.assert_not_called()

    def test_hook_is_registered_after_edits_and_never_blocks_in_ci(self) -> None:
        hooks = json.loads((ROOT / ".claude/settings.json").read_text())["hooks"]["PostToolUse"]
        commands = [h["command"] for entry in hooks if "Edit" in entry.get("matcher", "") for h in entry["hooks"]]
        self.assertTrue(any(c.endswith('run_hook.sh" edit_fastcheck.py') for c in commands), commands)
        self.assertNotIn("edit_fastcheck", (ROOT / "factory/pipeline/checks.toml").read_text())


if __name__ == "__main__":
    unittest.main()
