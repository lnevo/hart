from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/anyrail")
import levels_facts as LF  # noqa: E402

LEVELS = hartlib.root.REPO_ROOT / "jmri/build/anyrail/levels"
COMMITTED = json.loads((LEVELS / "levels_meta.json").read_text())


class ReadMeta(unittest.TestCase):
    def read(self, meta: object) -> LF.Meta:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "levels_meta.json").write_text(json.dumps(meta))
            return LF.read_meta(Path(tmp))

    def changed(self, edit) -> dict:
        meta = copy.deepcopy(COMMITTED)
        edit(meta)
        return meta

    def test_the_committed_meta_reads_whole(self) -> None:
        self.assertEqual(self.read(COMMITTED), COMMITTED)

    def test_a_meta_file_that_is_no_object_stops(self) -> None:
        with self.assertRaisesRegex(LF.LevelsPageError, "is not an object"):
            self.read([1, 2])

    def test_a_missing_level_stops(self) -> None:
        meta = self.changed(lambda m: m["levels"].pop("upper"))
        with self.assertRaisesRegex(LF.LevelsPageError, "has no upper level"):
            self.read(meta)

    def test_a_level_that_is_no_object_stops(self) -> None:
        meta = self.changed(lambda m: m["levels"].update(main=[]))
        with self.assertRaisesRegex(LF.LevelsPageError, "main level is list, expected dict"):
            self.read(meta)

    def test_a_level_key_missing_or_of_the_wrong_type_stops(self) -> None:
        meta = self.changed(lambda m: m["levels"]["main"].pop("switches"))
        with self.assertRaisesRegex(LF.LevelsPageError, "the main level has no switches"):
            self.read(meta)
        meta = self.changed(lambda m: m["levels"]["main"].update(switches=True))
        with self.assertRaisesRegex(LF.LevelsPageError, "main level 'switches' is bool, expected int"):
            self.read(meta)

    def test_a_bbox_of_other_than_four_numbers_stops(self) -> None:
        meta = self.changed(lambda m: m["levels"]["staging"].update(bbox=[0, 0, 1]))
        with self.assertRaisesRegex(LF.LevelsPageError, "staging level 'bbox' has 3 values, expected 4"):
            self.read(meta)

    def test_a_label_that_is_no_text_stops(self) -> None:
        meta = self.changed(lambda m: m["levels"]["staging"].update(labels=["5", 7]))
        with self.assertRaisesRegex(LF.LevelsPageError, r"staging level 'labels'\[1\] is int"):
            self.read(meta)

    def test_a_helix_or_ramp_row_missing_a_key_or_not_a_list_stops(self) -> None:
        meta = self.changed(lambda m: m["helix"][0].pop("cm"))
        with self.assertRaisesRegex(LF.LevelsPageError, r"helix\[0\] has no 'cm'"):
            self.read(meta)
        meta = self.changed(lambda m: m.update(ramps={}))
        with self.assertRaisesRegex(LF.LevelsPageError, "ramps is dict, expected list"):
            self.read(meta)


if __name__ == "__main__":
    unittest.main()
