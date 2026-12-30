"""Behaviour tests for publications/rebuild_crew_instructions.py: the refusals."""

import importlib
import sys
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

PUB = REPO_ROOT / "ops/hart-ops/publications"
use("ops/hart-ops/publications")


import rebuild_crew_instructions as rci  # noqa: E402


def crew(pub_id, photo="", revision="A"):
    return {
        "train": pub_id[3:],
        "pub_id": pub_id,
        "file": f"{pub_id}.docx",
        "subtitle": "Local",
        "engine": "HART 1",
        "photo": photo,
        "intro": "Work the island.",
        "steps": ["Pick up.", "Set out."],
        "publication": {"title": "Crew Instructions", "revision": revision, "effective": "1 May"},
    }


class LoadCrews(unittest.TestCase):
    def load(self, crews, photos_dir):
        with (
            mock.patch.object(rci.crew_master, "crews", lambda master: crews),
            mock.patch.object(rci, "ROSTER_PHOTOS", photos_dir),
        ):
            return rci.load_crews({})

    def test_missing_named_photo_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(rci.CrewSheetError, "CI-A: photo .*gone.jpg is not a file"):
                self.load([crew("CI-A", "gone.jpg")], Path(tmp))

    def test_no_crews_is_refused(self):
        with self.assertRaisesRegex(rci.CrewSheetError, "no crew jobs"):
            self.load([], Path("/nonexistent"))


class SharedPublication(unittest.TestCase):
    def test_disagreeing_revision_names_the_crew(self):
        with self.assertRaisesRegex(rci.CrewSheetError, "crew CI-B prints"):
            rci.shared_publication([crew("CI-A"), crew("CI-B", revision="B")])

    def test_import_reads_no_file(self):
        with mock.patch.object(rci.crew_master, "load", side_effect=AssertionError("read at import")):
            importlib.reload(rci)


class EngineBlockHeight(unittest.TestCase):
    def test_unreadable_photo_is_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.png"
            path.write_bytes(b"not an image")
            with self.assertRaisesRegex(rci.CrewSheetError, "cannot read photo") as ctx:
                rci._engine_block_height_in({"pub_id": "CI-A", "photo": path})
            self.assertIsNotNone(ctx.exception.__cause__)
