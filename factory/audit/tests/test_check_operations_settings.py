"""check_operations_settings on fixture files (R31): wiki/projects/repo-trim.md, lane R3."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import check_operations_settings as C  # noqa: E402

HEAD = '<?xml version="1.0"?>\n<!DOCTYPE operations-config SYSTEM "/xml/DTD/operations-config.dtd">\n'


def ops_xml(settings: str) -> str:
    return f'{HEAD}<operations-config><operations><railRoad name="x" />{settings}</operations></operations-config>'


class OperationsSettings(unittest.TestCase):
    def run_on(self, text: str) -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "Operations.xml"
            path.write_text(text, encoding="utf-8")
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = C.main([str(path)])
        return code, err.getvalue()

    def test_both_true_passes(self):
        self.assertEqual(
            self.run_on(ops_xml('<settings mainMenu="true" closeOnSave="true" autoSave="true" />')), (0, "")
        )

    def test_main_menu_false_fails(self):
        code, err = self.run_on(ops_xml('<settings mainMenu="false" closeOnSave="true" />'))
        self.assertEqual(code, 1)
        self.assertIn("mainMenu='false'", err)
        self.assertNotIn("closeOnSave", err)

    def test_close_on_save_missing_fails(self):
        code, err = self.run_on(ops_xml('<settings mainMenu="true" />'))
        self.assertEqual(code, 1)
        self.assertIn("closeOnSave=None", err)

    def test_no_settings_element_fails(self):
        code, err = self.run_on(ops_xml(""))
        self.assertEqual(code, 1)
        self.assertIn("0 <operations><settings> elements", err)

    def test_unreadable_file_fails(self):
        code, err = self.run_on("<operations-config><operations>")
        self.assertEqual(code, 1)
        self.assertIn("cannot read it", err)

    def test_a_missing_file_fails(self):
        self.assertTrue(C.problems(Path("/no/such/Operations.xml")))

    def test_it_reads_the_file_a_deploy_installs(self):
        self.assertEqual(C.FILES, ("jmri/layouts/hart/operations/Operations.xml",))


if __name__ == "__main__":
    unittest.main()
