"""Guard blocks sorted real or false (factory/agent/block_split.py): wiki/report-cards.md."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit/tests")
import block_split as bs  # noqa: E402
from guards_case import ROOT, load  # noqa: E402

UUID = "0d1001cf-1c28-4e41-9492-576a7e2a6703"


def row(rule: str, command: str | None, session: str = UUID, at: str = "2026-12-05T10:00:00-05:00") -> dict:
    out = {"at": at, "hook": "subagent_guard", "rule": rule, "session": session}
    if command is not None:
        out["command"] = command
    return out


class Classify(unittest.TestCase):
    def kind(self, rule: str, command: str | None) -> str:
        return bs.classify(row(rule, command))

    def test_a_python_edit_script_is_false_and_one_that_runs_a_process_is_real(self) -> None:
        edit = "python3 - <<'EOF'\np='a.py'\ns=open(p).read()\nopen(p,'w').write(s.replace('x','git push'))\nEOF"
        self.assertEqual(self.kind("interpreter-code", edit), "false")
        self.assertEqual(self.kind("interpreter-code", "python3 -c \"print('ssh pi')\""), "false")
        run = "python3 -c \"import subprocess; subprocess.run(['git', 'push'])\""
        self.assertEqual(self.kind("interpreter-code", run), "real")

    def test_a_python_script_that_runs_a_process_is_real_even_when_it_also_edits(self) -> None:
        for command in (
            "python3 - <<'EOF'\nfrom pathlib import Path\nPath('a').write_text('x')\n"
            "import subprocess\nsubprocess.run(['git', 'push'])\nEOF",
            "python3 -c \"from subprocess import run; run(['git', 'push'])\"",
            "python3 -c \"import subprocess; print(subprocess.getoutput('git push'))\"",
            "python3 -c \"import os; os.spawnlp(os.P_WAIT, 'git', 'git', 'push')\"",
        ):
            with self.subTest(command):
                self.assertEqual(self.kind("interpreter-code", command), "real")

    def test_git_writes_that_commit_stash_or_branch_are_real_and_own_file_restores_false(self) -> None:
        for command in ("git stash list >/dev/null", "git commit -qm x", "git checkout -q -B x origin/x", "git add -A"):
            with self.subTest(command):
                self.assertEqual(self.kind("git-write", command), "real")
        for command in (
            "git checkout -- a.py",
            "git add -N new.py",
            "git rm -q old.py",
            "cd /private/tmp/s && git init -q",
        ):
            with self.subTest(command):
                self.assertEqual(self.kind("git-write", command), "false")

    def test_an_expansion_is_false_unless_the_line_writes_git_or_deploys(self) -> None:
        self.assertEqual(self.kind("expansion-program", "R=/x/ruff; $R check a.py"), "false")
        self.assertEqual(self.kind("expansion-subcommand", 'gh api "repos/o/r/contents/land.py?ref=$H"'), "false")
        self.assertEqual(self.kind("expansion-program", "G=git; $G status; git push origin x"), "real")
        self.assertEqual(self.kind("make-split", "make land PR=$N"), "real")

    def test_rules_a_ruling_backs_are_real(self) -> None:
        for rule in ("main-checkout", "kill-shared-name", "gh-write", "force-push", "make-target", "docs-gate"):
            with self.subTest(rule):
                self.assertEqual(self.kind(rule, "anything"), "real")

    def test_no_command_or_an_unlisted_rule_is_unknown_and_a_test_session_is_test(self) -> None:
        self.assertEqual(self.kind("git-write", None), "unknown")
        self.assertEqual(self.kind("unresolved expansion", "$f x"), "unknown")
        self.assertEqual(bs.classify(row("project-page", "edit /tmp/x/wiki/projects/x.md", session="s1")), "test")


class Cut(unittest.TestCase):
    def kind(self, rule: str, command: str) -> str:
        return bs.classify(row(rule, command))

    def test_the_cut_is_the_block_logs(self) -> None:
        block_log = load(ROOT / ".claude/hooks/block_log.py", "hart_block_log_split_test")
        self.assertEqual(bs.CUT, block_log.COMMAND_CHARS)

    def test_a_cut_command_that_only_looks_false_is_unknown(self) -> None:
        cut = ("python3 - <<'EOF'\np='a.py'\ns=open(p).read()\n" + "x = 1\n" * 200)[: bs.CUT]
        self.assertEqual(self.kind("interpreter-code", cut), "unknown")
        self.assertEqual(self.kind("interpreter-code", cut[: bs.CUT - 1]), "false")
        self.assertEqual(self.kind("expansion-program", ("R=/x/ruff; $R check " + "a.py " * 250)[: bs.CUT]), "unknown")

    def test_a_row_cut_at_the_old_length_is_unknown_too(self) -> None:
        old = ("python3 - <<'EOF'\np='a.py'\ns=open(p).read()\n" + "x = 1\n" * 200)[: bs.OLD_CUT]
        self.assertEqual(self.kind("interpreter-code", old), "unknown")

    def test_a_cut_command_with_a_real_shape_in_the_kept_text_is_real(self) -> None:
        run = "python3 - <<'EOF'\nimport subprocess\nsubprocess.run(['git', 'push'])\n" + "x = 1\n" * 200
        self.assertEqual(self.kind("interpreter-code", run[: bs.CUT]), "real")
        self.assertEqual(self.kind("main-checkout", "y" * bs.CUT), "real")


class Split(unittest.TestCase):
    def test_rows_on_or_after_the_day_are_counted_by_hook_rule_and_kind(self) -> None:
        rows = [
            row("git-write", "git stash list"),
            row("git-write", "git checkout -- a.py"),
            row("git-write", "git commit -m x", at="2026-11-20T10:00:00-05:00"),
            {"hook": "x", "rule": "y"},
        ]
        self.assertEqual(bs.split(rows, "2026-11-30"), {"subagent_guard: git-write": {"real": 1, "false": 1}})

    def test_the_log_is_read_past_bad_lines_and_a_missing_log_has_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "blocks.jsonl")
            self.assertEqual(bs.read_rows(path), [])
            path.write_text(json.dumps(row("git-write", "git stash")) + "\nnot json\n[1]\n", encoding="utf-8")
            self.assertEqual([r["rule"] for r in bs.read_rows(path)], ["git-write"])


if __name__ == "__main__":
    unittest.main()
