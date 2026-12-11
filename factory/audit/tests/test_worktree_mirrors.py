from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


MIR = _load("hart_worktree_mirrors_test", ROOT / "factory/agent/worktree_mirrors.py")
WT = _load("hart_worktrees_mirrors_test", ROOT / "factory/agent/worktrees.py")
HOOK = _load("worktree_sweep_hook_mirrors_test", ROOT / ".claude/hooks/worktree_sweep.py")


def sh(*args: str, cwd: str | Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Checkout(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.main = Path(os.path.realpath(tmp.name)) / "repo"
        self.main.mkdir()
        sh("git", "init", "-q", "-b", "main", ".", cwd=self.main)
        sh("git", "config", "user.email", "t@example.invalid", cwd=self.main)
        sh("git", "config", "user.name", "t", cwd=self.main)
        Path(self.main, ".gitignore").write_text("/media\n/ops/car-cards\n.claude/worktrees/\n")
        Path(self.main, "README").write_text("x\n")
        sh("git", "add", ".", cwd=self.main)
        sh("git", "commit", "-q", "-m", "init", cwd=self.main)
        self.photo = self.main / "media/photos-layout/a.jpg"
        self.photo.parent.mkdir(parents=True)
        self.photo.write_bytes(b"jpeg")
        self.card = self.main / "ops/car-cards/car-images/1.jpg"
        self.card.parent.mkdir(parents=True)
        self.card.write_bytes(b"jpeg")
        self.tree = self.main / ".claude/worktrees/wf_run-1"
        sh("git", "worktree", "add", "-q", "--detach", str(self.tree), cwd=self.main)

    def status(self) -> str:
        return sh("git", "status", "--porcelain", cwd=self.tree)


class WorktreeOf(Checkout):
    def test_a_folder_in_a_worktree_names_the_worktree_and_the_main_checkout(self) -> None:
        (self.tree / "www/scripts").mkdir(parents=True)
        for cwd in (self.tree, self.tree / "www/scripts"):
            self.assertEqual(MIR.worktree_of(cwd), (self.tree, self.main))

    def test_the_main_checkout_and_a_stray_folder_are_not_worktrees(self) -> None:
        stray = self.main / ".claude/worktrees/stray"
        stray.mkdir()
        for cwd in (self.main, self.main / "media", stray, self.main / ".claude/worktrees"):
            self.assertIsNone(MIR.worktree_of(cwd), cwd)


class LinkMirrors(Checkout):
    def test_links_each_mirror_the_main_checkout_has_and_keeps_the_worktree_clean(self) -> None:
        self.assertEqual(MIR.link_mirrors(self.tree, self.main), ["media", "ops/car-cards"])
        self.assertTrue((self.tree / "media").is_symlink())
        self.assertEqual(os.readlink(self.tree / "media"), str(self.main / "media"))
        self.assertEqual((self.tree / "media/photos-layout/a.jpg").read_bytes(), b"jpeg")
        self.assertFalse(os.path.lexists(self.tree / "ops/hart-ops/.venv"))  # why: main has no venv here
        self.assertEqual(self.status(), "")
        self.assertEqual(MIR.link_mirrors(self.tree, self.main), [])

    def test_never_replaces_a_path_already_in_the_worktree(self) -> None:
        (self.tree / "media").mkdir()
        (self.tree / "ops").mkdir()
        os.symlink(
            self.tree / "gone", self.tree / "ops/car-cards"
        )  # why: a broken link is still a path, never replaced
        self.assertEqual(MIR.link_mirrors(self.tree, self.main), [])
        self.assertFalse((self.tree / "media").is_symlink())
        self.assertEqual(os.readlink(self.tree / "ops/car-cards"), str(self.tree / "gone"))

    def test_never_links_into_the_main_checkout(self) -> None:
        self.assertEqual(MIR.link_mirrors(self.main, self.main), [])
        self.assertFalse((self.main / "media/media").exists())

    def test_the_exclude_lists_each_mirror_once(self) -> None:
        MIR.link_mirrors(self.tree, self.main)
        other = self.main / ".claude/worktrees/wf_run-2"
        sh("git", "worktree", "add", "-q", "--detach", str(other), cwd=self.main)
        MIR.link_mirrors(other, self.main)
        lines = (self.main / ".git/info/exclude").read_text().splitlines()
        self.assertEqual([lines.count(f"/{rel}") for rel in MIR.MIRRORS], [1, 1, 1])


class Removal(Checkout):
    def test_remove_deletes_the_links_not_the_originals(self) -> None:
        MIR.link_mirrors(self.tree, self.main)
        self.assertIsNone(WT.remove_worktree(str(self.tree), str(self.main)))
        self.assertFalse(self.tree.exists())
        self.assertEqual(self.photo.read_bytes(), b"jpeg")
        self.assertEqual(self.card.read_bytes(), b"jpeg")

    def test_a_forced_remove_deletes_the_links_not_the_originals(self) -> None:
        MIR.link_mirrors(self.tree, self.main)
        (self.tree / "untracked.txt").write_text("x\n")
        sh("git", "worktree", "remove", "--force", str(self.tree), cwd=self.main)
        self.assertFalse(self.tree.exists())
        self.assertEqual(self.photo.read_bytes(), b"jpeg")
        self.assertEqual(sorted(p.name for p in (self.main / "media").rglob("*")), ["a.jpg", "photos-layout"])


class Submodules(Checkout):
    def test_the_submodules_command_links_the_mirrors(self) -> None:
        with mock.patch.object(WT, "init_check_submodules", return_value=True):
            self.assertEqual(WT.main(["submodules", str(self.tree)]), 0)
        self.assertTrue((self.tree / "media").is_symlink())
        self.assertEqual(self.status(), "")


class Hook(Checkout):
    def setUp(self) -> None:
        super().setUp()
        (self.main / "factory/agent").mkdir(parents=True)
        shutil.copy(ROOT / "factory/agent/worktree_mirrors.py", self.main / "factory/agent/worktree_mirrors.py")
        self.enterContext(mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.main)}))

    def call(self, payload: dict) -> str:
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), redirect_stdout(out):
            self.assertEqual(HOOK.main(), 0)
        return out.getvalue()

    def test_a_bash_call_in_a_worktree_links_the_mirrors(self) -> None:
        payload = {"hook_event_name": "PostToolUse", "cwd": str(self.tree), "tool_input": {"command": "ls"}}
        first = json.loads(self.call(payload))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Linked media/, ops/car-cards/", first)
        self.assertTrue((self.tree / "media").is_symlink())
        self.assertEqual(self.call(payload), "")

    def test_a_bash_call_in_the_main_checkout_links_nothing(self) -> None:
        payload = {"hook_event_name": "PostToolUse", "cwd": str(self.main), "tool_input": {"command": "ls"}}
        self.assertEqual(self.call(payload), "")
        self.assertFalse((self.main / "media/media").exists())

    def test_a_failed_link_is_one_line_and_never_blocks(self) -> None:
        (self.main / "factory/agent/worktree_mirrors.py").write_text(
            "def link_for(cwd):\n    raise OSError('denied')\n"
        )
        lines = HOOK.mirror_lines(str(self.main), str(self.tree))
        self.assertEqual(len(lines), 1)
        self.assertIn("denied", lines[0])

    def test_a_checkout_without_the_module_links_nothing(self) -> None:
        (self.main / "factory/agent/worktree_mirrors.py").unlink()
        self.assertEqual(HOOK.mirror_lines(str(self.main), str(self.tree)), [])


if __name__ == "__main__":
    unittest.main()
