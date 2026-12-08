"""layer_files._prune_views under repo_read_only() with the repo as the working folder."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/schematic/tests")

from hartlib import layer_files as L  # noqa: E402
from repo_read_only import REPO, repo_read_only  # noqa: E402


class PruneUnderGuard(unittest.TestCase):
    def test_old_views_go_by_full_path_so_a_read_only_check_with_the_repo_as_working_folder_passes(self) -> None:
        with tempfile.TemporaryDirectory() as cache:
            base = Path(cache) / "plan-merged"
            current = base / "ffffffffffff"
            current.mkdir(parents=True)
            target = REPO / "README.md"
            old_at = time.time() - 3600
            old = [base / f"{n:012x}" for n in range(L.VIEWS_KEPT + 5)]
            for folder in old:
                folder.mkdir()
                (folder / "plan_overrides.json").write_text("{}", encoding="utf-8")
                (folder / "lcos_nodes.csv").symlink_to(target)
                (folder / ".plan_overrides.json.1.tmp").write_text("{}", encoding="utf-8")
                os.utime(folder, (old_at, old_at))
            here = Path.cwd()
            os.chdir(REPO)
            try:
                with repo_read_only():
                    L._prune_views(current)
            finally:
                os.chdir(here)
            left = sorted(p.name for p in base.iterdir())
            self.assertEqual(len(left), L.VIEWS_KEPT)
            self.assertIn(current.name, left)
            self.assertTrue(target.is_file())


if __name__ == "__main__":
    unittest.main()
