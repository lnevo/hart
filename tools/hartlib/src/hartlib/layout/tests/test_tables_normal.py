"""hartlib.layout.tables_normal: a Store's envelope and block paths taken out."""

from __future__ import annotations

import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import paths  # noqa: E402
from hartlib.layout import tables, tables_normal as tn  # noqa: E402
from hartlib.layout.tables_sections import finish  # noqa: E402
from xml_need import need  # noqa: E402


def store_of(data: bytes) -> bytes:
    """A Store as JMRI writes one: file history, the "Written by" comment, a clock time, derived block paths."""
    doc = tables.loads(data)
    need(doc.root, "timebase").set("time", "Fri Nov 20 17:36:00 EST 2026")
    for b in tables.blocks(doc.root):
        ET.SubElement(b, "path", block="IB1")
    ET.SubElement(doc.root, "filehistory")
    doc.root.append(ET.Comment("Written by JMRI"))
    finish(doc.root)
    return doc.tobytes()


class Normal(unittest.TestCase):
    def test_a_store_s_additions_come_out_and_twice_changes_nothing(self) -> None:
        doc = tables.loads(store_of(paths.REPO_TABLES_XML.read_bytes()))
        self.assertEqual(["filehistory", "the 'Written by' comment", "timebase@time"], tn.envelope_items(doc.root))
        tn.normalise_store(doc.root)
        self.assertEqual([], tn.envelope_items(doc.root))
        self.assertEqual([], [p for b in tables.blocks(doc.root) for p in b.findall("path")])
        once = doc.tobytes()
        tn.normalise_store(doc.root)
        self.assertEqual(once, doc.tobytes())


if __name__ == "__main__":
    unittest.main()
