from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit/tests", "factory")
from repo_template import load_module, plain_repo, shared  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
MIR = load_module("hart_worktree_mirrors_test", ROOT / "factory/agent/worktree_mirrors.py")
SHIP = load_module("hart_ship_mirrors_test", ROOT / "factory/ship.py")
LOCKS = load_module("hart_ship_locks_mirrors_test", ROOT / "factory/ship_locks.py")
HOOK = load_module("worktree_sweep_hook_mirrors_test", ROOT / ".claude/hooks/worktree_sweep.py")


def sh(*args: str, cwd: str | Path) -> str:
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class Checkout(unittest.TestCase):
    PHOTO, CARD = "media/photos-layout/a.jpg", "ops/car-cards/car-images/1.jpg"

    @staticmethod
    def build(base: Path) -> None:
        plain_repo(base)
        main = base / "repo"
        (main / ".gitignore").write_text("/media\n/ops/car-cards\n.claude/worktrees/\n")
        sh("git", "add", ".", cwd=main)
        sh("git", "commit", "-q", "-m", "ignore", cwd=main)
        for rel in (Checkout.PHOTO, Checkout.CARD):
            (main / rel).parent.mkdir(parents=True)
            (main / rel).write_bytes(b"jpeg")
        sh("git", "worktree", "add", "-q", "--detach", str(main / ".claude/worktrees/wf_run-1"), cwd=main)

    def setUp(self) -> None:
        self.main = shared(Checkout.build).fresh() / "repo"
        self.photo, self.card = self.main / self.PHOTO, self.main / self.CARD
        self.tree = self.main / ".claude/worktrees/wf_run-1"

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


class Lists(unittest.TestCase):
    def test_make_ready_and_the_worktree_hook_link_the_same_mirrors(self) -> None:
        self.assertEqual(set(LOCKS.MIRRORS), set(MIR.MIRRORS))
        self.assertEqual(SHIP.ship_tidy.SUBMODULES, MIR.SUBMODULES)


class Submodules(Checkout):
    def setUp(self) -> None:
        super().setUp()
        allow = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.file.allow", "GIT_CONFIG_VALUE_0": "always"}
        self.enterContext(mock.patch.dict(os.environ, allow))
        self.rel, source = MIR.SUBMODULES[0], self.main.parent / "source"
        sh("git", "init", "-q", str(source), cwd=self.main)
        (source / "f.txt").write_text("x\n")
        sh("git", "add", ".", cwd=source)
        sh("git", "commit", "-q", "-m", "one", cwd=source)
        sh("git", "submodule", "add", "-q", str(source), self.rel, cwd=self.main)
        sh("git", "commit", "-q", "-m", "sub", cwd=self.main)
        sh("git", "checkout", "-q", "--detach", sh("git", "rev-parse", "HEAD", cwd=self.main), cwd=self.tree)
        self.file, self.git = self.tree / self.rel / "f.txt", MIR.git_dir(self.tree) / "modules" / self.rel

    def test_a_stopped_checkout_is_not_done_and_is_done_again(self) -> None:
        for link in (True, False):
            SHIP.link_and_init(self.tree, self.main)
            self.assertTrue(MIR.checked_out(self.tree, self.rel))
            for path in (self.file, self.git / "index", *([] if link else [self.tree / self.rel / ".git"])):
                path.unlink()
            (self.git / "index.lock").touch()
            self.assertFalse(MIR.checked_out(self.tree, self.rel))
            SHIP.link_and_init(self.tree, self.main)
            self.assertTrue(self.file.exists())

    def test_the_hook_starts_a_missing_one_with_no_link_made_and_once(self) -> None:
        (self.tree / "factory").mkdir()
        (self.tree / "factory/ship.py").touch()
        MIR.link_mirrors(self.tree, self.main)
        with mock.patch.object(MIR.subprocess, "Popen") as popen:
            self.assertEqual([len(MIR.link_for(self.tree)) for _ in range(2)], [1, 0])
            old = time.time() - MIR.RETRY - 1
            os.utime(MIR.submodule_lock(self.tree), (old, old))
            self.assertEqual(len(MIR.link_for(self.tree)), 1)
        self.assertEqual(popen.call_count, 2)


class Removal(Checkout):
    def test_a_forced_remove_deletes_the_links_not_the_originals(self) -> None:
        MIR.link_mirrors(self.tree, self.main)
        (self.tree / "untracked.txt").write_text("x\n")
        sh("git", "worktree", "remove", "--force", str(self.tree), cwd=self.main)
        self.assertFalse(self.tree.exists())
        self.assertEqual(self.photo.read_bytes(), b"jpeg")
        self.assertEqual(sorted(p.name for p in (self.main / "media").rglob("*")), ["a.jpg", "photos-layout"])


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
