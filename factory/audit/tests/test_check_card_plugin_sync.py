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

    def test_a_ledger_with_no_rows_fails(self):
        ledger = self.root / "card_plugin_sync.csv"
        sync.write_ledger(ledger, [])
        out = io.StringIO()
        with (
            mock.patch.object(sync, "ROOT", self.root),
            mock.patch.object(sync, "LEDGER", ledger.name),
            mock.patch.object(sync, "HART_DIR", self.hart.name),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(sync.main(["--plugin", str(self.plugin)]), 1)
        self.assertIn("card plugin sync: card_plugin_sync.csv has no rows", out.getvalue())

    def test_a_function_reading_no_constants_has_an_empty_fingerprint(self):
        self.assertEqual((self.rows[0]["hart_consts"], self.rows[0]["plugin_consts"]), ("", ""))
        self.assertEqual(sync.problems(self.rows, self.sides), [])

    def _constant_rows(self, hart_limit="0.85", plugin_limit="0.85"):
        (self.hart / "crop_runs.py").write_text(
            textwrap.dedent(
                """
                from crop_settings import CROP

                def trim(rows):
                    other = 2
                    return [r for r in rows if r > CROP.tone.limit + other]
                """
            )
        )
        (self.hart / "crop_settings.py").write_text(
            textwrap.dedent(
                f"""
                from dataclasses import dataclass, field

                @dataclass(frozen=True)
                class ToneSettings:
                    limit: float = {hart_limit}
                    unread: float = 1.0

                @dataclass(frozen=True)
                class CropSettings:
                    tone: ToneSettings = field(default_factory=ToneSettings)

                CROP = CropSettings()
                """
            )
        )
        (self.plugin / "_img_detect.py").write_text(
            textwrap.dedent(
                f"""
                ROW_FRAC = {plugin_limit}

                def trim(rows):
                    other = 2
                    return [r for r in rows if r > ROW_FRAC + other]
                """
            )
        )
        rows = [
            {
                "hart_function": "crop_runs.trim",
                "plugin_function": "_img_detect.trim",
                "status": "by-design",
                "hart_hash": "",
                "plugin_hash": "",
                "note": "same values",
            }
        ]
        return rows

    def test_a_constant_changed_in_the_plugin_fails(self):
        rows = self._constant_rows()
        self.assertEqual(sync.problems(rows, self.sides, write=True), [])
        self.assertTrue(rows[0]["hart_consts"] and rows[0]["plugin_consts"])
        self.assertEqual(sync.problems(rows, self.sides), [])
        self._constant_rows(plugin_limit="0.90")
        found = sync.problems(rows, self.sides)
        self.assertEqual(len(found), 1, found)
        self.assertIn("plugin function _img_detect.trim reads module constants that changed", found[0])
        sync.problems(rows, self.sides, write=True)
        self.assertEqual(sync.problems(rows, self.sides), [])

    def test_a_setting_changed_on_hart_side_fails_but_an_unread_one_does_not(self):
        rows = self._constant_rows()
        sync.problems(rows, self.sides, write=True)
        settings = self.hart / "crop_settings.py"
        settings.write_text(settings.read_text().replace("unread: float = 1.0", "unread: float = 2.0"))
        self.assertEqual(sync.problems(rows, self.sides), [])
        self._constant_rows(hart_limit="0.5")
        found = sync.problems(rows, self.sides)
        self.assertEqual(len(found), 1, found)
        self.assertIn("hart function crop_runs.trim reads module constants that changed", found[0])
        self.assertNotIn("function crop_runs.trim changed", found[0])

    def _alias_rows(self, body):
        rows = self._constant_rows()
        (self.hart / "crop_runs.py").write_text("from crop_settings import CROP\n\ndef trim(rows):\n" + body)
        return rows

    def test_a_setting_read_through_a_local_alias_is_fingerprinted(self):
        rows = self._alias_rows("    tone = CROP.tone\n    return [r for r in rows if r > tone.limit]\n")
        sync.problems(rows, self.sides, write=True)
        self._constant_rows(hart_limit="0.5")
        (self.hart / "crop_runs.py").write_text(
            "from crop_settings import CROP\n\ndef trim(rows):\n"
            "    tone = CROP.tone\n    return [r for r in rows if r > tone.limit]\n"
        )
        found = sync.problems(rows, self.sides)
        self.assertTrue(
            any("hart function crop_runs.trim reads module constants that changed" in f for f in found), found
        )

    def test_a_whole_settings_object_use_is_fingerprinted_by_value(self):
        body = "    tone = CROP.tone\n    return helper(rows, tone)\n"
        rows = self._alias_rows(body)
        sync.problems(rows, self.sides, write=True)
        self._constant_rows(hart_limit="0.5")
        (self.hart / "crop_runs.py").write_text("from crop_settings import CROP\n\ndef trim(rows):\n" + body)
        found = sync.problems(rows, self.sides)
        self.assertTrue(
            any("hart function crop_runs.trim reads module constants that changed" in f for f in found), found
        )

    def test_a_changed_field_of_a_nested_settings_object_fails_when_the_outer_one_is_used_whole(self):
        rows = self._alias_rows("    return helper(rows, CROP)\n")
        sync.problems(rows, self.sides, write=True)
        settings = self.hart / "crop_settings.py"
        settings.write_text(settings.read_text().replace("unread: float = 1.0", "unread: float = 2.0"))
        found = sync.problems(rows, self.sides)
        self.assertEqual(len(found), 1, found)
        self.assertIn("hart function crop_runs.trim reads module constants that changed", found[0])

    def test_a_constant_read_through_a_local_alias_of_a_module_is_fingerprinted(self):
        rows = self._constant_rows()
        (self.plugin / "loco.py").write_text("REF_WIDTH = 1400\n")
        (self.plugin / "sizes.py").write_text("import loco\n")
        (self.plugin / "picker.py").write_text(
            "import sizes\n\ndef view(rows):\n    ref = sizes.loco\n    return [r for r in rows if r < ref.REF_WIDTH]\n"
        )
        rows[0]["plugin_function"] = "picker.view"
        sync.problems(rows, self.sides, write=True)
        (self.plugin / "loco.py").write_text("REF_WIDTH = 1500\n")
        found = sync.problems(rows, self.sides)
        self.assertEqual(len(found), 1, found)
        self.assertIn("plugin function picker.view reads module constants that changed", found[0])

    def test_a_constant_imported_with_a_relative_import_is_followed(self):
        rows = self._constant_rows()
        (self.plugin / "image.py").write_text(
            textwrap.dedent(
                """
                from ._img_detect import ROW_FRAC

                def trim(rows):
                    return [r for r in rows if r > ROW_FRAC]
                """
            )
        )
        rows[0]["plugin_function"] = "image.trim"
        sync.problems(rows, self.sides, write=True)
        self.assertTrue(rows[0]["plugin_consts"])
        self._constant_rows(plugin_limit="0.90")
        found = sync.problems(rows, self.sides)
        self.assertEqual(len(found), 1, found)
        self.assertIn("plugin function image.trim reads module constants that changed", found[0])

    def test_a_constant_bound_by_tuple_unpacking_is_fingerprinted(self):
        rows = self._constant_rows()
        self._unpacked(plugin_pair="0.36, 0.90")
        rows[0]["plugin_function"] = "_img_detect.crop"
        sync.problems(rows, self.sides, write=True)
        self.assertTrue(rows[0]["plugin_consts"])
        self._unpacked(plugin_pair="0.36, 0.95")
        found = sync.problems(rows, self.sides)
        self.assertEqual(len(found), 1, found)
        self.assertIn("plugin function _img_detect.crop reads module constants that changed", found[0])

    def test_an_unpacked_value_of_another_shape_covers_every_name(self):
        rows = self._constant_rows()
        self._unpacked(plugin_pair="limits()")
        rows[0]["plugin_function"] = "_img_detect.crop"
        sync.problems(rows, self.sides, write=True)
        self.assertTrue(rows[0]["plugin_consts"])
        self._unpacked(plugin_pair="limits(2)")
        self.assertEqual(len(sync.problems(rows, self.sides)), 1)

    def _unpacked(self, plugin_pair):
        (self.plugin / "_img_detect.py").write_text(
            textwrap.dedent(
                f"""
                Y0, Y1 = {plugin_pair}

                def crop(rows):
                    return [r for r in rows if Y0 < r < Y1]
                """
            )
        )

    def test_an_attribute_of_a_module_imported_with_from_dot_import_is_followed(self):
        rows = self._constant_rows()
        (self.plugin / "loco.py").write_text("REF_WIDTH = 1400\n")
        (self.plugin / "picker.py").write_text(
            textwrap.dedent(
                """
                from . import loco as loco_mod

                def view(rows):
                    return [r for r in rows if r < loco_mod.REF_WIDTH]
                """
            )
        )
        rows[0]["plugin_function"] = "picker.view"
        sync.problems(rows, self.sides, write=True)
        self.assertTrue(rows[0]["plugin_consts"])
        (self.plugin / "loco.py").write_text("REF_WIDTH = 1500\n")
        found = sync.problems(rows, self.sides)
        self.assertEqual(len(found), 1, found)
        self.assertIn("plugin function picker.view reads module constants that changed", found[0])

    def test_the_ledger_columns_are_checked(self):
        ledger = self.root / "bad.csv"
        ledger.write_text("hart_function,plugin_function\n")
        with self.assertRaises(ValueError):
            sync.read_ledger(ledger)


if __name__ == "__main__":
    unittest.main()
