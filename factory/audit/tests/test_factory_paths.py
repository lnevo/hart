"""W5 of wiki/projects/platform-modularity.md: code that names a path moved to factory/ finds and loads it there."""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/agent")
import manifest_base  # noqa: E402
import ready_overlap  # noqa: E402
import takeover_resync  # noqa: E402


def loaded_from(module: object) -> Path:
    return Path(str(getattr(module, "__file__", ""))).resolve()


class ManifestBase(unittest.TestCase):
    def test_the_checks_manifest_is_read_from_factory_pipeline(self) -> None:
        self.assertEqual(manifest_base.MANIFEST, ROOT / "factory/pipeline/checks.toml")
        data, _shown = manifest_base.read()
        self.assertTrue(data.get("step"), "checks.toml read with no [[step]] tables")

    def test_the_map_builder_loads_from_factory_repo(self) -> None:
        self.assertEqual(loaded_from(manifest_base.pipeline_map()), ROOT / "factory/repo/build_pipeline_map.py")


class ReadyOverlap(unittest.TestCase):
    def test_the_overlap_check_loads_orient_overlap_from_factory_repo(self) -> None:
        def gh(args):
            return subprocess.CompletedProcess(list(args), 0, "[]", "")

        found, notes = ready_overlap.overlap_lines(ROOT, [], "agent/claude/none", gh, ROOT)
        self.assertEqual((found, notes), ([], []))
        self.assertEqual(loaded_from(sys.modules["orient_overlap"]), ROOT / "factory/repo/orient_overlap.py")


class TakeoverResync(unittest.TestCase):
    def test_it_loads_lanes_and_lanes_reads_orient_pages_from_factory_repo(self) -> None:
        self.assertEqual(loaded_from(takeover_resync.lanes), ROOT / "factory/agent/lanes.py")
        self.assertEqual(loaded_from(sys.modules["orient_pages"]), ROOT / "factory/repo/orient_pages.py")


if __name__ == "__main__":
    unittest.main()
