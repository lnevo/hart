from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import check_card_plugin_sync as sync  # noqa: E402

HART = '''
def norm(text):
    """HART's wording."""
    return "".join(ch for ch in text.upper() if ch.isalnum())


class Box:
    def width(self):
        return self.x1 - self.x0
'''
PLUGIN = '''
def norm(text: str) -> str:
    """The plugin's wording."""
    return "".join(
        ch for ch in text.upper()
        if ch.isalnum()
    )
'''


class Ledger(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.hart, self.plugin = self.root / "card_pipeline", self.root / "cards"
        self.hart.mkdir()
        self.plugin.mkdir()
        (self.hart / "intake_stages.py").write_text(textwrap.dedent(HART))
        (self.plugin / "batch.py").write_text(textwrap.dedent(PLUGIN))
        self.sides = [sync.Side("hart", self.hart), sync.Side("plugin", self.plugin)]
        self.rows = [
            {"hart_function": "intake_stages.norm", "plugin_function": "batch.norm", "status": "same", "note": ""},
            {"hart_function": "intake_stages.Box.width", "plugin_function": "batch.norm", "status": "by-design"},
        ]
        for row in self.rows:
            row.update(hart_hash="", plugin_hash="", note="")
        self.assertEqual(sync.problems(self.rows, self.sides, write=True), [])

    def test_bodies_that_differ_only_in_docstring_and_layout_hash_the_same(self):
        self.assertEqual(self.rows[0]["hart_hash"], self.rows[0]["plugin_hash"])
        self.assertEqual(sync.problems(self.rows, self.sides), [])

    def test_a_changed_function_fails_until_its_row_changes(self):
        (self.plugin / "batch.py").write_text(textwrap.dedent(PLUGIN).replace("isalnum()", "isalpha()"))
        found = sync.problems(self.rows, self.sides)
        self.assertEqual(len(found), 2)
        self.assertIn("plugin function batch.norm changed", found[0])
        sync.problems(self.rows, self.sides, write=True)
        self.assertEqual(sync.problems(self.rows, self.sides), [])

    def test_a_changed_default_or_signature_fails(self):
        for old, new in [("(text: str)", "(text: str, keep=1)"), ("def norm(text", "@cache\ndef norm(text")]:
            with self.subTest(new=new):
                (self.plugin / "batch.py").write_text(textwrap.dedent(PLUGIN).replace(old, new))
                found = sync.problems(self.rows, self.sides)
                self.assertTrue(any("plugin function batch.norm changed" in line for line in found), found)
        (self.plugin / "batch.py").write_text("def norm(text, keep=1):\n    return text\n")
        sync.problems(self.rows, self.sides, write=True)
        (self.plugin / "batch.py").write_text("def norm(text, keep=2):\n    return text\n")
        self.assertTrue(
            any("plugin function batch.norm changed" in line for line in sync.problems(self.rows, self.sides))
        )

    def test_a_method_is_found_by_class_and_name(self):
        (self.hart / "intake_stages.py").write_text(textwrap.dedent(HART).replace("self.x1 - self.x0", "0"))
        found = sync.problems(self.rows, self.sides)
        self.assertEqual(len(found), 1)
        self.assertIn("hart function intake_stages.Box.width changed", found[0])

    def test_a_missing_function_a_bad_status_and_a_repeated_pair_fail(self):
        rows = [
            {**self.rows[0], "hart_function": "intake_stages.gone"},
            {**self.rows[0], "status": "maybe"},
            dict(self.rows[0]),
        ]
        found = sync.problems(rows, self.sides)
        self.assertIn("hart function intake_stages.gone is not in card_pipeline/", found[0])
        self.assertIn("status 'maybe' is not one of", found[1])
        self.assertIn("the pair is listed twice", found[2])

    def test_without_the_submodule_the_plugin_side_is_skipped(self):
        (self.plugin / "batch.py").write_text("def norm(text):\n    return text\n")
        ledger = self.root / "card_plugin_sync.csv"
        sync.write_ledger(ledger, self.rows)
        out = io.StringIO()
        with (
            mock.patch.object(sync, "ROOT", self.root),
            mock.patch.object(sync, "LEDGER", ledger.name),
            mock.patch.object(sync, "HART_DIR", self.hart.name),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(sync.main(["--plugin", str(self.root / "absent")]), 0)
            self.assertEqual(sync.main(["--plugin", str(self.plugin)]), 1)
        self.assertIn("is not checked out; the plugin side is skipped", out.getvalue())

    def test_the_ledger_columns_are_checked(self):
        ledger = self.root / "bad.csv"
        ledger.write_text("hart_function,plugin_function\n")
        with self.assertRaises(ValueError):
            sync.read_ledger(ledger)

    def test_the_tracked_ledger_reads_and_every_status_is_known(self):
        rows = sync.read_ledger(sync.ROOT / sync.LEDGER)
        self.assertTrue(rows)
        self.assertLessEqual({r["status"] for r in rows}, sync.STATUSES)


if __name__ == "__main__":
    unittest.main()
