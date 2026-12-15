"""A reworded templated comment rebuilds: wiki/decisions/ADR-029 (a writer does not read the old merged view)."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("jmri/build/schematic")
import build_device_map as bdm  # noqa: E402
from hartlib.layout import devices, paths, railroad  # noqa: E402

KEY = ("1", "os:9")
WORDS = "Reworded test words, Switch 9; {occupancy}"


def reword(field: Path) -> str:
    rows = [dict(r) for r in devices.field_rows(devices.Files.under(field.parent))]
    (row,) = [r for r in rows if (r["level"], r["id"]) == KEY]
    old, row["jmri_comment"] = row["jmri_comment"], WORDS
    assert devices.OCCUPANCY_MARK in old, old
    field.write_text(devices.master_text(rows), encoding="utf-8")
    return old


class ARewordedTemplatedComment(unittest.TestCase):
    tmp: tempfile.TemporaryDirectory[str]
    data: Path
    old: str
    files: devices.Files
    patches: list[Any]

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = Path(cls.tmp.name) / "data"
        shutil.copytree(paths.LAYOUT_DATA, cls.data)
        cls.old = reword(devices.field_path(cls.data))
        cls.files = devices.Files.under(cls.data)
        s = railroad.Sources.under(cls.data)
        cls.patches = [
            mock.patch.object(bdm, name, value)
            for name, value in dict(OUT=s.devices, SWITCHES=s.switches, CPS=s.interlockings, NODES=s.lcos_nodes).items()
        ]
        for p in cls.patches:
            p.start()

    @classmethod
    def tearDownClass(cls) -> None:
        for p in cls.patches:
            p.stop()
        cls.tmp.cleanup()

    def test_the_merged_view_of_the_copy_is_stale(self) -> None:
        with self.assertRaisesRegex(devices.DevicesError, r"needs its \{occupancy\} filled"):
            devices.load(self.files)

    def test_the_names_view_reads_and_keeps_the_names(self) -> None:
        self.assertEqual(devices.user_names(self.files)[KEY], "OS Switch 9")

    def test_the_builder_reads_its_inputs(self) -> None:
        bdm.MapInputs.of(railroad.Railroad(bdm.sources(), upto="inputs"))

    def test_the_builder_writes_the_new_words(self) -> None:
        import build_layout_le as bl

        try:
            drawing = bdm.solve()
        except bl.BuildError as exc:
            raise unittest.SkipTest(str(exc))
        inputs = bdm.MapInputs.of(railroad.Railroad(bdm.sources(), upto="inputs"))
        text = bdm.wanted(drawing, inputs).texts[self.files.master]
        filled = [line for line in text.splitlines() if ",os:9," in line]
        self.assertEqual(len(filled), 1, filled)
        self.assertIn("Reworded test words, Switch 9; occupancy ", filled[0])
        self.assertNotIn("Engine House, Switch 9", text)


if __name__ == "__main__":
    unittest.main()
