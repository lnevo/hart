"""The guards job's scan caches: lane L19 of wiki/projects/ci-trim.md."""

from __future__ import annotations

import importlib.util
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root

ROOT = root.REPO_ROOT
root.use("factory/audit", "factory/pipeline")
import scan_cache

KEY = "guards-scan-py${{ steps.python.outputs.python-version }}-"


def load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def guards_steps() -> list[str]:
    text = (ROOT / ".github/workflows/check.yml").read_text(encoding="utf-8")
    job = re.search(r"\n  guards:\n(.*?)\n  [\w-]+:\n", text, re.S)
    assert job is not None, "check.yml has no guards job"
    return re.split(r"\n      - ", job.group(1).split("\n    steps:\n", 1)[1])


def step_with(steps: list[str], part: str) -> str:
    found = [s for s in steps if part in s]
    if len(found) != 1:
        raise AssertionError(f"{len(found)} guards steps hold {part!r}, not one")
    return found[0]


def cached_paths(step: str) -> list[str]:
    block = re.search(r"path: \|\n((?:            .+\n?)+)", step)
    assert block is not None, step
    return block.group(1).split()


class GuardsScanCache(unittest.TestCase):
    def setUp(self) -> None:
        self.steps = guards_steps()
        self.restore = step_with(self.steps, "actions/cache/restore@")
        self.save = step_with(self.steps, "actions/cache/save@")

    def test_the_folders_are_the_ones_the_scanners_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_CACHE_DIR": tmp}):
            boundaries = scan_cache.ScanCache("boundaries", Path(__file__)).store.folder
            imports = load("map_imports_under_test", "factory/pipeline/map_imports.py")._store_path().parent
        want = sorted(f".cache/hart/{p.relative_to(tmp)}" for p in (boundaries, imports))
        self.assertEqual(want, [".cache/hart/map-imports", ".cache/hart/scan-boundaries"])
        self.assertEqual(want, sorted(cached_paths(self.restore)))
        self.assertEqual(want, sorted(cached_paths(self.save)))

    def test_the_key_names_the_python_version_and_restores_the_nearest_save(self) -> None:
        self.assertTrue(any(s.startswith("id: python\n        uses: actions/setup-python@") for s in self.steps))
        self.assertIn(f"key: {KEY}${{{{ github.run_id }}}}-${{{{ github.run_attempt }}}}", self.restore)
        self.assertIn(f"restore-keys: {KEY}\n", self.restore + "\n")
        self.assertNotIn("lookup-only", self.restore)
        self.assertIn("key: ${{ steps.scan-cache.outputs.cache-primary-key }}", self.save)
        self.assertTrue(self.restore.startswith("id: scan-cache\n"))

    def test_it_restores_before_the_guards_and_saves_only_after_they_passed(self) -> None:
        guards = step_with(self.steps, "run: bash factory/ci/guards.sh")
        order = [self.steps.index(s) for s in (self.restore, guards, self.save)]
        self.assertEqual(order, sorted(order))
        self.assertTrue(self.save.startswith("if: success()\n"))


if __name__ == "__main__":
    unittest.main()
