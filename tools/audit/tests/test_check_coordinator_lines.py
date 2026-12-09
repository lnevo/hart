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


CHECK = load(ROOT / "tools/agent/check_coordinator_lines.py", "check_coordinator_lines")


class CoordinatorLinesTest(unittest.TestCase):
    def found(self, **pages: str) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            for slug, text in pages.items():
                Path(tmp, f"{slug.replace('_', '-')}.md").write_text(text, encoding="utf-8")
            return CHECK.findings(Path(tmp))

    def test_an_active_page_with_a_good_line_passes(self):
        self.assertEqual([], self.found(live="# L\n\nStatus: active\nCoordinator: hart-9f, since 2026-12-08 22:40\n"))

    def test_a_closed_page_that_keeps_its_line_fails_with_close_project(self):
        for status in ("done (2026-12-08)", "archived", "paused (by the owner)"):
            with self.subTest(status):
                got = self.found(data_phase3=f"# D\n\nStatus: {status}\nCoordinator: hart-0a, since 2026-12-08 21:00\n")
                self.assertEqual(1, len(got), got)
                self.assertTrue(got[0].startswith("wiki/projects/data-phase3.md:4: "), got)
                paused = status.startswith("paused")
                fix = "remove the Coordinator line" if paused else "run make close-project PROJECT=data-phase3"
                self.assertIn(fix, got[0])

    def test_a_malformed_line_on_an_active_page_gives_the_form(self):
        for text in (
            "Status: active\nCoordinator: hart-0a, since 2026-12-08\n",
            "Status: active\n\nCoordinator: hart-0a, since 2026-12-08 21:00\n",
        ):
            with self.subTest(text):
                got = self.found(p=text)
                self.assertEqual(1, len(got), got)
                self.assertTrue(got[0].startswith("wiki/projects/p.md:"), got)
                self.assertIn(f"the form is: {CHECK.orient_pages.COORDINATOR_FORMAT}", got[0])
                self.assertEqual(1, got[0].count("the form is"), got)

    def test_main_fails_on_a_finding_and_passes_without(self):
        for found, code in ((["wiki/projects/p.md:4: x"], 1), ([], 0)):
            with (
                self.subTest(found),
                mock.patch.object(CHECK, "findings", return_value=found),
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()) as err,
            ):
                self.assertEqual(code, CHECK.main())
                self.assertEqual("".join(f"{line}\n" for line in found), err.getvalue())


if __name__ == "__main__":
    unittest.main()
