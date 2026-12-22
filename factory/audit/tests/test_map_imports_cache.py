from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline")
import map_imports as IMPORTS  # noqa: E402


class SavedImportNames(unittest.TestCase):
    # why: JOB 32 step 4: the import statements of a file are kept by the hash of its text, in a code-keyed file
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = unittest.mock.patch.dict(os.environ, {"HART_CACHE_DIR": tmp.name})
        patch.start()
        self.addCleanup(patch.stop)
        self.file = Path(tmp.name) / "map-imports" / "names.json"
        IMPORTS.reuse(True)
        self.addCleanup(IMPORTS.reuse, True)

    def run_names(self, text: str, reuse: bool = True) -> tuple[list, int]:
        IMPORTS.reuse(reuse)
        with unittest.mock.patch.object(IMPORTS, "_walk", wraps=IMPORTS._walk) as walk:
            got = IMPORTS._names(text)
        IMPORTS.save()
        return got, walk.call_count

    def test_a_text_is_parsed_once_and_never_again_in_the_next_run(self) -> None:
        text = "import os\nfrom a.b import c, d\nfrom . import e\n"
        first, parsed = self.run_names(text)
        self.assertEqual(1, parsed)
        self.assertEqual([(0, "os", ()), (0, "a.b", ("c", "d")), (1, "", ("e",))], first)
        again, parsed = self.run_names(text)
        self.assertEqual((first, 0), (again, parsed))
        self.assertEqual(1, len(json.loads(self.file.read_text(encoding="utf-8"))["names"]))

    def test_a_changed_text_is_parsed_and_only_the_texts_of_this_run_are_kept(self) -> None:
        self.run_names("import os\n")
        got, parsed = self.run_names("import sys\n")
        self.assertEqual(([(0, "sys", ())], 1), (got, parsed))
        self.assertEqual(1, len(json.loads(self.file.read_text(encoding="utf-8"))["names"]))

    def test_an_edit_to_the_module_drops_every_saved_entry(self) -> None:
        self.run_names("import os\n")
        with unittest.mock.patch.object(IMPORTS, "_code_key", return_value="other"):
            IMPORTS.reuse(True)
            _, parsed = self.run_names("import os\n")
        self.assertEqual(1, parsed)

    def test_a_missing_unreadable_or_wrong_row_is_parsed_again(self) -> None:
        self.run_names("import os\n")
        for bad in ("not json", json.dumps([1]), json.dumps({"code": IMPORTS._code_key(), "names": {"x": 1}})):
            with self.subTest(bad=bad):
                self.file.write_text(bad, encoding="utf-8")
                _, parsed = self.run_names("import os\n")
                self.assertEqual(1, parsed)
        self.file.unlink()
        self.assertEqual(1, self.run_names("import os\n")[1])

    def test_a_full_build_reads_none_of_them(self) -> None:
        self.run_names("import os\n")
        self.assertEqual(1, self.run_names("import os\n", reuse=False)[1])

    def test_a_file_that_does_not_parse_is_no_import_and_is_not_saved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "bad.py").write_text("def (:\n", encoding="utf-8")
            self.assertEqual([], IMPORTS.imported_files("bad.py", {"bad.py"}, Path(tmp)))
        self.assertFalse(self.file.exists())


if __name__ == "__main__":
    unittest.main()
