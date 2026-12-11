from __future__ import annotations

import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


CHECK = load(ROOT / "factory/agent/check_coordinator_lines.py", "check_coordinator_lines")


class CoordinatorLinesTest(unittest.TestCase):
    def found(self, **pages: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            for slug, text in pages.items():
                Path(tmp, f"{slug.replace('_', '-')}.md").write_text(text, encoding="utf-8")
            return [f.text for f in CHECK.findings(Path(tmp))]

    def test_an_active_page_with_a_good_line_passes(self):
        self.assertEqual([], self.found(live="# L\n\nStatus: active\nLead: hart-9f, since 2026-12-08 22:40\n"))

    def test_an_old_coordinator_line_is_refused_and_names_the_lead_form(self):
        for line in ("Coordinator: hart-9f, since 2026-12-08 22:40", "- **Coordinator:** hart-9f"):
            with self.subTest(line):
                got = self.found(live=f"# L\n\nStatus: active\n{line}\n")
                self.assertEqual(1, len(got), got)
                self.assertTrue(got[0].startswith("wiki/projects/live.md:4: an old Coordinator line"), got)
                self.assertIn(CHECK.orient_pages.LEAD_FORMAT, got[0])

    def test_a_coordinator_line_in_a_code_fence_is_left_alone(self):
        self.assertEqual([], self.found(live="# L\n\nStatus: active\n\n```\nCoordinator: x\n```\n"))

    def test_a_closed_page_that_keeps_its_line_fails_with_close_project(self):
        for status, fix in (
            ("done (2026-12-08)", "run make close-project PROJECT=data-phase3"),
            ("paused (by the owner)", "remove the Lead line, or set the Status back to active"),
        ):
            with self.subTest(status):
                got = self.found(data_phase3=f"# D\n\nStatus: {status}\nLead: hart-0a, since 2026-12-08 21:00\n")
                self.assertEqual(1, len(got), got)
                self.assertTrue(got[0].startswith("wiki/projects/data-phase3.md:4: "), got)
                self.assertIn(fix, got[0])

    def test_a_malformed_line_on_a_done_page_still_names_close_project(self):
        got = self.found(d="Status: done\nLead: hart-0a, since 2026-12-08\n")
        self.assertEqual(1, len(got), got)
        self.assertIn("run make close-project PROJECT=d", got[0])

    def test_a_stray_line_is_deleted_by_hand_since_close_project_leaves_it(self):
        for status in ("done (2026-12-08)", "active"):
            with self.subTest(status):
                got = self.found(d=f"Status: {status}\n\nLead: hart-0a, since 2026-12-08 21:00\n")
                self.assertEqual(1, len(got), got)
                self.assertTrue(got[0].startswith("wiki/projects/d.md:3: "), got)
                self.assertIn("not directly under the Status line; delete the line by hand", got[0])
                self.assertNotIn("close-project", got[0])

    def test_a_malformed_line_on_an_active_page_gives_the_form(self):
        got = self.found(p="Status: active\nLead: hart-0a, since 2026-12-08\n")
        self.assertEqual(1, len(got), got)
        self.assertTrue(got[0].startswith("wiki/projects/p.md:2: "), got)
        self.assertIn(f"the form is: {CHECK.orient_pages.LEAD_FORMAT}", got[0])
        self.assertEqual(1, got[0].count("the form is"), got)


DONE = "# D\n\nStatus: done (2026-12-08)\nLead: hart-0a, since 2026-12-08 21:00\n"
ACTIVE = "# A\n\nStatus: active\n"


def git(cwd: str, *args: str) -> None:
    subprocess.run(["git", "-C", cwd, *IDENT, *args], check=True, capture_output=True)


IDENT = ("-c", "user.email=t@example.invalid", "-c", "user.name=t")


class ChangedPagesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "wiki/projects").mkdir(parents=True)
        self.write("old.md", DONE)
        self.write("new.md", ACTIVE)
        git(tmp.name, "init", "-q", "-b", "main")
        git(tmp.name, "add", ".")
        git(tmp.name, "commit", "-q", "-m", "base")
        self.enterContext(mock.patch.dict(os.environ, {"CHECK_BASE": "main"}))

    def write(self, name: str, text: str) -> None:
        (self.root / "wiki/projects" / name).write_text(text, encoding="utf-8")

    def run_main(self) -> tuple[int, str]:
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
            return CHECK.main(self.root), err.getvalue()

    def test_an_untouched_bad_page_only_warns(self):
        code, err = self.run_main()
        self.assertEqual(0, code, err)
        self.assertEqual(
            "warning: wiki/projects/old.md:4: Lead hart-0a on a page whose Status is done, not active: it "
            "leads nothing; remove it; run make close-project PROJECT=old\n",
            err,
        )

    def test_a_changed_bad_page_fails(self):
        self.write("new.md", DONE.replace("# D", "# N"))
        code, err = self.run_main()
        self.assertEqual(1, code, err)
        self.assertIn("FAIL wiki/projects/new.md:4: ", err)
        self.assertIn("run make close-project PROJECT=new", err)
        self.assertIn("warning: wiki/projects/old.md:4: ", err)

    def test_a_committed_change_on_the_branch_fails_too(self):
        git(str(self.root), "checkout", "-q", "-b", "agent/claude/x")
        self.write("old.md", DONE + "\nMore.\n")
        git(str(self.root), "commit", "-q", "-am", "edit")
        code, err = self.run_main()
        self.assertEqual(1, code, err)
        self.assertIn("FAIL wiki/projects/old.md:4: ", err)

    def test_goal_line_warnings_print_and_never_fail(self):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            code = CHECK.main(self.root)
        self.assertEqual(0, code)
        self.assertIn("warning: new.md: no Goal line", out.getvalue())
        self.assertIn("check_goal_lines: 1 warning(s); never fails", out.getvalue())

    def test_no_base_fails_closed(self):
        self.write("new.md", DONE)
        with mock.patch.dict(os.environ, {"CHECK_BASE": "no-such-ref"}):
            code, err = self.run_main()
        self.assertEqual(2, code)
        self.assertIn("CHECK_BASE=no-such-ref is not a commit", err)


if __name__ == "__main__":
    unittest.main()
