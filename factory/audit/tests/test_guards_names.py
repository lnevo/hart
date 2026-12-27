"""The main guard keeps the private name out of publishing text and no longer blocks table work. Split from
test_guards.py, whose rule holds here too: command text is data, never run.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests")

from guards_case import ROOT, load, mock_env  # noqa: E402

MAIN_GUARD = ROOT / ".claude/hooks/main_guard.py"


class PrivateNameAndTables(unittest.TestCase):
    """The private name stays out of publishing text, and table work is no longer blocked.

    Checked in this process with the command as data. The name check is replaced by a stand-in
    for a marker word, so no test file holds the real name.
    """

    MARK = "zz-private-marker"

    def guard(self):
        guard = load(MAIN_GUARD, "hart_main_guard_names_test")
        guard.contains_private_name = lambda text: self.MARK in text
        guard.main_checkout = lambda target: False  # CI's clone is a main checkout; tested in test_guards_main_marker
        guard.on_main = lambda target, branched: (
            False
        )  # the checkout's branch must not matter; MainGuard tests the rule
        guard.gate_problem = lambda *_args: None
        return guard

    def code(self, command: str) -> int:
        guard = self.guard()
        saved = sys.stdin
        sys.stdin = io.StringIO(json.dumps({"tool_input": {"command": command}, "cwd": str(ROOT)}))
        try:
            with (
                mock_env(CLAUDE_PROJECT_DIR=str(ROOT)),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                return guard.main()
        finally:
            sys.stdin = saved

    def test_table_writers_and_deploys_pass(self) -> None:
        # Owner's call (2026-11-18): a PanelPro or CATS open on the Mac blocks nothing; JMRI changes
        # tables.xml only on a Store, and the Mac is expendable. What must be kept lives on the Pi.
        for cmd in (
            "make tables-pull",
            "make ops-pull",
            "make deploy-all",
            "make redeploy COMMIT=abc123 HOSTS=--pi",
            "./tools/hosts/sync_hart_package.sh --pi --win",
            "./jmri/scripts/pull_tables.sh",
        ):
            self.assertEqual(self.code(cmd), 0, cmd)

    def test_private_name_blocked_in_publishing_text(self) -> None:
        m = self.MARK
        for cmd in (
            f'git commit -m "fix {m} text"',
            f"git -C . commit --message='{m}'",
            f'gh pr create --title "{m}" --body ok',
            f'gh pr edit 3 --body "see {m}"',
            f'gh issue create --title t --body "{m}"',
            f'git commit -m "$(cat <<EOF\nfirst line\nmore {m}\nEOF\n)"',
        ):
            self.assertEqual(self.code(cmd), 2, cmd)

    def test_clean_publishing_text_passes(self) -> None:
        for cmd in ('gh pr create --title t --body "clean"', f"echo {self.MARK}", "gh pr view 3"):
            self.assertEqual(self.code(cmd), 0, cmd)

    def test_private_name_in_body_file_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad, good = Path(tmp, "bad.md"), Path(tmp, "good.md")
            bad.write_text(f"body {self.MARK}\n")
            good.write_text("body\n")
            self.assertEqual(self.code(f"gh pr create --title t --body-file {bad}"), 2)
            self.assertEqual(self.code(f"git commit -F {bad}"), 2)
            self.assertEqual(self.code(f"git merge -F {bad} other"), 2)
            self.assertEqual(self.code(f"git -C gist commit --file={bad}"), 2)
            self.assertEqual(self.code(f"git --git-dir gist commit -F{bad}"), 2)
            self.assertEqual(self.code(f"gh gist create {good} {bad}"), 2)
            self.assertEqual(self.code(f"gh gist create {good}"), 0)
            self.assertEqual(self.code(f"gh pr create --title t --body-file {good}"), 0)

    def test_more_publishing_text_checked(self) -> None:
        m = self.MARK
        for cmd in (
            f'gh pr comment 3 --body "{m}"',
            f'gh issue comment 3 --body "{m}"',
            f'gh issue edit 3 --body "{m}"',
            f'gh pr review 3 --comment --body "{m}"',
            f'gh release create v1 --notes "{m}"',
            f'git tag -a v1 -m "{m}"',
            f'gh pr reopen 3 -c "{m}"',
            f'gh issue reopen 3 -c "{m}"',
            f'gh repo edit --description "{m}"',
            f'gh repo create r --description "{m}"',
            f'gh gist create a.md -d "{m}"',
            f'gh label create x -d "{m}"',
            f'git merge -m "{m}" other',
            f"GIT_EDITOR='printf {m} >' git revert HEAD",
            f"GIT_EDITOR='printf {m} >' git cherry-pick -e other",
        ):
            with self.subTest(cmd=cmd):
                self.assertEqual(self.code(cmd), 2)
                self.assertEqual(self.code(cmd.replace(m, "clean")), 0)

    def test_attached_body_file_forms_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp, "bad.md")
            bad.write_text(f"body {self.MARK}\n")
            for cmd in (f"gh pr create --title t --body-file={bad}", f"git commit -F{bad}", f"git commit --file={bad}"):
                self.assertEqual(self.code(cmd), 2, cmd)

    def test_name_in_an_earlier_part_does_not_block_a_clean_commit(self) -> None:
        cmd = f"git grep -n {self.MARK} ; git commit -m 'remove the leaked name'"
        self.assertEqual(self.code(cmd), 0)

    def test_publishing_blocked_when_name_check_cannot_load(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_missing_check_test")
        guard.NAME_CHECK = str(ROOT / "no" / "such" / "private_name.py")
        saved = sys.stdin
        sys.stdin = io.StringIO(
            json.dumps({"tool_input": {"command": "gh pr create --title t --body ok"}, "cwd": str(ROOT)})
        )
        try:
            with mock_env(CLAUDE_PROJECT_DIR=str(ROOT)), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(guard.main(), 2)
        finally:
            sys.stdin = saved

    def test_real_name_check_loads_and_passes_clean_text(self) -> None:
        guard = load(MAIN_GUARD, "hart_main_guard_real_name_test")
        self.assertFalse(guard.contains_private_name("a clean commit message about masts"))


if __name__ == "__main__":
    unittest.main()
