"""The guards job's scan caches: lane L19 of wiki/projects/ci-trim.md."""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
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

    def test_it_restores_before_the_guards_and_saves_only_after_they_passed_and_wrote_entries(self) -> None:
        guards = step_with(self.steps, "run: bash factory/ci/guards.sh")
        before, after = step_with(self.steps, "id: scan-before\n"), step_with(self.steps, "id: scan-after\n")
        order = [self.steps.index(s) for s in (self.restore, before, guards, after, self.save)]
        self.assertEqual(order, sorted(order))
        self.assertTrue(
            self.save.startswith("if: success() && steps.scan-after.outputs.sum != steps.scan-before.outputs.sum\n")
        )
        for step in (before, after):
            with self.subTest(step=step.split("\n")[0]):
                self.assertEqual(sorted(cached_paths(self.save)), sorted(re.findall(r"\.cache/hart/[\w-]+", step)))

    def test_the_folders_sum_changes_when_an_entry_is_written(self) -> None:
        run = step_with(self.steps, "id: scan-before\n").split("run: ", 1)[1].strip()
        command = run.removeprefix('echo "sum=$(').removesuffix(')" >> "$GITHUB_OUTPUT"')
        self.assertNotEqual(command, run)
        with tempfile.TemporaryDirectory() as tmp:
            sums = []
            for content in (None, "a", "a", "b"):
                if content is not None:
                    (Path(tmp) / ".cache/hart/map-imports").mkdir(parents=True, exist_ok=True)
                    (Path(tmp) / ".cache/hart/map-imports/names.json").write_text(content)
                sums.append(
                    subprocess.run(["bash", "-c", command], cwd=tmp, capture_output=True, text=True, check=True).stdout
                )
        self.assertEqual(sums[1], sums[2])
        self.assertEqual(len({sums[0], sums[1], sums[3]}), 3)


if __name__ == "__main__":
    unittest.main()
