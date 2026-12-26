from __future__ import annotations

import importlib.util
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

ROOT = hartlib.root.REPO_ROOT


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


KEEP = load(ROOT / "factory/agent/progress_keep.py", "hart_progress_keep_test")


def write(path: Path, text: str, age: float = 0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


class OrientLine(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = Path(os.path.realpath(tmp.name)) / ".claude/worktrees/wf_abc-3"
        hartlib.root.use("factory/repo")
        self.orient = load(ROOT / "factory/repo/orient.py", "hart_orient_progress_test")

    def line(self) -> str:
        tree = self.orient.Tree(str(self.tree), "worktree-wf_abc-3", "a" * 40, "", 2)
        return self.orient.tree_line(tree, {}, "/")

    def test_a_worktree_line_names_each_progress_note_in_that_worktree(self) -> None:
        write(self.tree / ".claude/progress/process-engineer-p-l49.md", "21:45 start\n")
        write(self.tree / ".claude/progress/lane.log", "x\n")
        line = self.line()
        self.assertIn("worktree-wf_abc-3, 2 ahead, no commit, progress note process-engineer-p-l49.md,", line)
        self.assertNotIn("lane.log", line)
        self.assertEqual(KEEP.notes(self.tree), [self.tree / ".claude/progress/process-engineer-p-l49.md"])

    def test_a_worktree_without_notes_gets_no_progress_part(self) -> None:
        self.tree.mkdir(parents=True)
        self.assertNotIn("progress note", self.line())


if __name__ == "__main__":
    unittest.main()
