from __future__ import annotations

import importlib.util
import io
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


CHECK = load(ROOT / "factory/audit/check_goal_lines.py", "check_goal_lines")

GOOD = (
    "Goal: Builds the thing so the pages come from code. "
    "The first parts are done and the rest waits on the owner's go for the next step to start."
)


def page(goal: str, status: str = "active") -> str:
    return f"# T\n\nStatus: {status}\n{goal}\n\nBody.\n"


class Problem(unittest.TestCase):
    def test_good(self) -> None:
        self.assertEqual(CHECK.problem(page(GOOD)), "")

    def test_missing(self) -> None:
        self.assertEqual(CHECK.problem(page("")), "no Goal line")

    def test_one_sentence(self) -> None:
        self.assertIn("1 sentences", CHECK.problem(page("Goal: " + "word " * 30 + "end.")))

    def test_short(self) -> None:
        self.assertIn("words", CHECK.problem(page("Goal: Does a thing. It is early.")))

    def test_long(self) -> None:
        self.assertIn("words", CHECK.problem(page("Goal: " + "word " * 30 + "a. " + "word " * 30 + "b.")))


class Scan(unittest.TestCase):
    def test_findings_skip_done_and_report_bad(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a.md").write_text(page(GOOD))
            (d / "b.md").write_text(page(""))
            (d / "c.md").write_text(page("", status="done (2026-11-30)"))
            self.assertEqual(CHECK.findings(d), ["b.md: no Goal line"])

    def test_main_exits_zero_with_warnings(self) -> None:
        with (
            mock.patch.object(CHECK, "findings", return_value=["x.md: no Goal line"]),
            redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(CHECK.main(), 0)
        self.assertIn("warning: x.md", out.getvalue())


class WtNote(unittest.TestCase):
    def test_note_for_page_without_goal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp)
            (top / "p.md").write_text(page(""))
            (top / "q.md").write_text(page(GOOD))
            note = CHECK.form_note("p", top)
            self.assertIn("no Goal line", note)
            self.assertIn(CHECK.FORM, note)
            self.assertEqual(CHECK.form_note("q", top), "")
            self.assertEqual(CHECK.form_note("missing", top), "")

    def test_form_flag_prints_and_exits_zero(self) -> None:
        with mock.patch.object(CHECK, "form_note", return_value="note: x"), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(CHECK.main(["--form", "x"]), 0)
        self.assertEqual(err.getvalue(), "note: x\n")


if __name__ == "__main__":
    unittest.main()
