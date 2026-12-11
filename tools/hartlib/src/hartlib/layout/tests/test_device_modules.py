"""hartlib.layout.devices names every public name of its parts (wiki/decisions/ADR-033-generated-then-owner.md)."""

from __future__ import annotations

import ast
import inspect
import sys
import unittest
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import device_merge, device_read, device_schema, device_writes, devices  # noqa: E402

PARTS = (device_schema, device_merge, device_read, device_writes)


def own_names(module: ModuleType) -> list[str]:
    out = []
    for node in ast.parse(inspect.getsource(module)).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out.append(node.name)
        elif isinstance(node, ast.Assign):
            out += [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.append(node.target.id)
    return [n for n in out if not n.startswith("_")]


class Reexports(unittest.TestCase):
    def test_every_public_name_of_a_part_is_on_devices(self) -> None:
        for part in PARTS:
            for n in own_names(part):
                with self.subTest(module=part.__name__, name=n):
                    self.assertIs(getattr(devices, n), getattr(part, n))

    def test_the_caches_tests_clear_are_the_reader_s(self) -> None:
        self.assertIs(devices._read, device_read._read)
        self.assertIs(devices._merged, device_read._merged)

    def test_a_row_is_ranked_by_level_layer_then_writer(self) -> None:
        row = dict.fromkeys(device_schema.COLUMNS, "")
        row.update(level="2", layer="block", written_by=device_schema.WRITERS[0])
        self.assertEqual((1, device_schema.LAYERS.index("block"), 1), device_schema.row_rank(row))

    def test_a_templated_comment_matches_its_filled_text(self) -> None:
        self.assertTrue(device_merge.is_templated("{occupancy} spur", "occupancy Block 4-2 / M2S401 spur"))
        self.assertFalse(device_merge.is_templated("{occupancy} spur", "occupancy Block 4-2 spur"))

    def test_a_comment_is_the_wiring_when_there_is_no_jmri_comment(self) -> None:
        row = dict.fromkeys(device_schema.COLUMNS, "")
        row.update(role="spur", assignment="field", wiring="Node: 1")
        self.assertEqual("Node: 1", device_writes.comment_of(row))


if __name__ == "__main__":
    unittest.main()
