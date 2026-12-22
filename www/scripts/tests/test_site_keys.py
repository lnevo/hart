import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts/tests")
import prepare_pages_support  # noqa: E402,F401  # why: puts www/scripts on the path

import site_keys  # noqa: E402


class OutputKey(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.code = self.dir / "stage.py"
        self.code.write_text("print(1)\n", encoding="utf-8")

    def key(self, inputs=None, code=None, settings=""):
        return site_keys.output_key({"page": b"<p>a</p>"} if inputs is None else inputs, code or [self.code], settings)

    def test_the_same_inputs_code_and_settings_give_the_same_key(self):
        self.assertEqual(self.key(), self.key())

    def test_a_changed_input_misses(self):
        self.assertNotEqual(self.key(), self.key({"page": b"<p>b</p>"}))

    def test_an_input_under_another_name_misses(self):
        self.assertNotEqual(self.key(), self.key({"other": b"<p>a</p>"}))

    def test_an_input_added_misses(self):
        self.assertNotEqual(self.key(), self.key({"page": b"<p>a</p>", "data": b"{}"}))

    def test_edited_stage_code_misses(self):
        before = self.key()
        self.code.write_text("print(2)\n", encoding="utf-8")
        self.assertNotEqual(before, self.key())

    def test_a_changed_setting_misses(self):
        self.assertNotEqual(self.key(settings="a"), self.key(settings="b"))

    def test_an_input_may_be_a_file_and_its_bytes_count(self):
        f = self.dir / "in.html"
        f.write_bytes(b"one")
        first = self.key({"page": f})
        f.write_bytes(b"two")
        self.assertNotEqual(first, self.key({"page": f}))
        self.assertEqual(self.key({"page": b"two"}), self.key({"page": f}))

    def test_a_missing_input_file_is_an_error_not_a_key(self):
        with self.assertRaises(OSError):
            self.key({"page": self.dir / "gone.html"})


class ManifestFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "cache/manifest.json"
        self.out = self.dir / "out.html"
        self.out.write_text("built", encoding="utf-8")

    def saved(self, key="k1"):
        m = site_keys.Manifest(self.path)
        m.record("out.html", key, self.out)
        m.save()
        return site_keys.Manifest(self.path)

    def test_a_recorded_output_with_its_key_and_bytes_is_reusable(self):
        self.assertTrue(self.saved().reusable("out.html", "k1", self.out))

    def test_another_key_is_not_reusable(self):
        self.assertFalse(self.saved().reusable("out.html", "k2", self.out))

    def test_an_output_changed_behind_the_cache_is_not_reusable(self):
        m = self.saved()
        self.out.write_text("edited", encoding="utf-8")
        self.assertFalse(m.reusable("out.html", "k1", self.out))
        self.out.write_text("builts", encoding="utf-8")  # why: the same size, other bytes
        self.assertFalse(m.reusable("out.html", "k1", self.out))

    def test_an_output_that_is_gone_is_not_reusable(self):
        m = self.saved()
        self.out.unlink()
        self.assertFalse(m.reusable("out.html", "k1", self.out))

    def test_an_output_never_recorded_is_not_reusable(self):
        self.assertFalse(self.saved().reusable("other.html", "k1", self.out))

    def test_a_missing_manifest_is_empty(self):
        self.assertEqual(site_keys.Manifest(self.path).rows, {})

    def test_an_unreadable_manifest_is_empty(self):
        self.path.parent.mkdir(parents=True)
        for text in ("{not json", "[]", '{"version": "1", "outputs": []}'):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(site_keys.Manifest(self.path).rows, {}, text)

    def test_another_version_is_empty(self):
        self.saved()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["version"] = "0"
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(site_keys.Manifest(self.path).rows, {})

    def test_a_malformed_row_is_dropped_and_the_rest_kept(self):
        self.saved()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["outputs"]["bad"] = ["only one"]
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(list(site_keys.Manifest(self.path).rows), ["out.html"])

    def test_forget_drops_an_output(self):
        m = self.saved()
        m.forget(["out.html", "never-there.html"])
        self.assertFalse(m.reusable("out.html", "k1", self.out))

    def test_saving_leaves_no_temporary_file(self):
        self.saved()
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["manifest.json"])


if __name__ == "__main__":
    unittest.main()
