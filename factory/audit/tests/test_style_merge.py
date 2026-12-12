from __future__ import annotations

import importlib.util
import os
import shutil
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
from hartlib.root import REPO_ROOT as ROOT  # noqa: E402


def load() -> Any:
    spec = importlib.util.spec_from_file_location("hart_style_merge_test", ROOT / "factory/agent/style_merge.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SM = load()
OLD = "def f(a,b):\n    return a+b\n\nX = [1, 2,]\n"
FORMATTED = "def f(a, b):\n    return a + b\n\n\nX = [\n    1,\n    2,\n]\n"


class StyleMergeTests(unittest.TestCase):
    def setUp(self) -> None:
        try:
            ruff = SM.check_ruff.find_ruff(SM.check_ruff.pinned_version(ROOT), SM.check_ruff.candidates(ROOT))
        except SM.check_ruff.RuffSetupError as err:
            self.skipTest(str(err))
        patch = mock.patch.object(SM.check_ruff, "candidates", lambda root: [ruff])
        patch.start()
        self.addCleanup(patch.stop)
        self.repo = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.git("init", "-q", "-b", "main")
        for rel in ("ruff.toml", "mypy.ini", "requirements.txt"):
            shutil.copy(ROOT / rel, self.repo / rel)
        self.put("tools/a.py", OLD)
        self.put("notes.txt", "one\n")
        self.commit("base")

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            cwd=self.repo,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def put(self, rel: str, text: str) -> None:
        (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / rel).write_text(text, encoding="utf-8")

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def text(self, rel: str = "tools/a.py") -> str:
        return (self.repo / rel).read_text(encoding="utf-8")

    def merge(self, ref: str = "main") -> None:
        env = mock.patch.dict(
            os.environ,
            {
                "GIT_AUTHOR_NAME": "t",
                "GIT_AUTHOR_EMAIL": "t@example.invalid",
                "GIT_COMMITTER_NAME": "t",
                "GIT_COMMITTER_EMAIL": "t@example.invalid",
            },
        )
        with env:
            SM.merge(self.repo, ref, say=lambda line: None)

    def style_main(self) -> None:
        SM.check_ruff.fix(self.repo, [str(self.repo / "tools/a.py")])
        self.commit("style(ruff): ruff format")

    def test_a_branch_older_than_the_style_commit_merges_with_no_conflict_and_keeps_its_change(self) -> None:
        self.git("checkout", "-q", "-b", "topic")
        self.put("tools/a.py", OLD.replace("a+b", "a+b+1"))
        self.commit("topic: add one")
        self.git("checkout", "-q", "main")
        self.style_main()
        self.put("notes.txt", "one\ntwo\n")
        self.commit("main: another change")
        self.git("checkout", "-q", "topic")
        self.git("branch", "plain")
        self.git("checkout", "-q", "plain")
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        plain = subprocess.run(
            ["git", *identity, "merge", "--no-edit", "main"], cwd=self.repo, capture_output=True, text=True
        )
        self.assertIn("CONFLICT (content): Merge conflict in tools/a.py", plain.stdout)
        self.git("merge", "--abort")
        self.git("checkout", "-q", "topic")
        self.merge()
        self.assertEqual(self.text(), FORMATTED.replace("a + b", "a + b + 1"))
        self.assertEqual(self.text("notes.txt"), "one\ntwo\n")
        self.assertTrue(SM.is_ancestor(self.repo, "main", "HEAD"))
        self.assertIn("style(ruff): fix and format this branch's files", self.git("log", "--format=%s"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_branch_holding_the_style_commit_takes_mains_change_and_fixes_it(self) -> None:
        self.git("checkout", "-q", "-b", "topic")
        self.style_main()
        self.git("checkout", "-q", "main")
        self.put("tools/a.py", OLD.replace("a+b", "a+b+2"))
        self.commit("main: add two")
        self.git("checkout", "-q", "topic")
        self.merge()
        self.assertEqual(self.text(), FORMATTED.replace("a + b", "a + b + 2"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def hand_change_on_main(self) -> None:
        self.git("checkout", "-q", "main")
        self.style_main()
        self.put("tools/a.py", self.text().replace("    2,\n", "    3,\n"))
        self.commit("style(ruff): a hand change the fixer does not make, as 7c13d5bcf's setattr calls")
        self.git("checkout", "-q", "topic")

    def test_a_style_commits_change_beyond_the_fixer_is_carried_into_the_branchs_file(self) -> None:
        self.git("checkout", "-q", "-b", "topic")
        self.put("tools/a.py", OLD.replace("a+b", "a+b+1"))
        self.commit("topic: add one")
        self.hand_change_on_main()
        self.merge()
        self.assertEqual(self.text(), FORMATTED.replace("a + b", "a + b + 1").replace("    2,\n", "    3,\n"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_style_commits_change_beyond_the_fixer_on_a_line_the_branch_changed_stops(self) -> None:
        self.git("checkout", "-q", "-b", "topic")
        self.put("tools/a.py", OLD.replace("2,]", "4,]"))
        self.commit("topic: four")
        self.hand_change_on_main()
        head = self.git("rev-parse", "HEAD")
        with self.assertRaisesRegex(SM.StyleMergeError, "changes tools/a.py beyond what check_ruff --fix writes"):
            self.merge()
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertFalse(SM.is_ancestor(self.repo, "main", "HEAD"))
        self.assertTrue(SM.is_ancestor(self.repo, head, "HEAD"))

    def test_a_format_only_style_commit_formats_the_branchs_files_and_fixes_nothing(self) -> None:
        self.git("checkout", "-q", "-b", "topic")
        self.put("tools/b.py", "from typing import List\nY: List[int] = [ 1 ]\n")
        self.put("tools/a.py", OLD.replace("a+b", "a+b+1"))
        self.commit("topic: b")
        self.git("checkout", "-q", "main")
        with SM.config_of(self.repo, None):
            SM.check_ruff.fix(self.repo, [str(self.repo / "tools/a.py")], passes=SM.check_ruff.format_passes())
        self.commit("style(ruff): ruff format")
        self.git("checkout", "-q", "topic")
        self.merge()
        self.assertEqual(self.text("tools/b.py"), "from typing import List\n\nY: List[int] = [1]\n")
        self.assertEqual(self.text(), FORMATTED.replace("a + b", "a + b + 1"))

    def test_main_moved_with_no_shared_file_still_merges(self) -> None:
        origin = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, origin, True)
        self.git("clone", "-q", "--bare", str(self.repo), str(origin / "o.git"))
        self.git("remote", "add", "origin", str(origin / "o.git"))
        self.git("checkout", "-q", "-b", "topic")
        self.put("notes.txt", "one\nmine\n")
        self.commit("topic: notes")
        said: list[str] = []
        merge = lambda: SM.merge_if_needed(self.repo, "origin/main", said.append, SM.plain_commit(self.repo))  # noqa: E731
        self.assertFalse(merge())
        self.assertEqual(said, ["origin/main has not moved past this branch's merge base; no merge"])
        self.git("checkout", "-q", "main")
        self.put("tools/limit.py", "LIMIT = 1\n")
        self.commit("main: a new limit in a file the branch never touches")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "topic")
        who = {f"GIT_{r}_{k}": v for r in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@x.invalid"))}
        with mock.patch.dict(os.environ, who):
            self.assertTrue(merge())
        self.assertTrue((self.repo / "tools/limit.py").is_file())
        self.assertIn("merging origin/main: main changed 1 file(s) since the merge base", said)
        self.assertFalse(merge(), "once merged, main has not moved again")

    def test_merge_if_needed_names_the_files_both_sides_changed(self) -> None:
        origin = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, origin, True)
        self.git("clone", "-q", "--bare", str(self.repo), str(origin / "o.git"))
        self.git("remote", "add", "origin", str(origin / "o.git"))
        self.git("checkout", "-q", "-b", "topic")
        self.put("notes.txt", "one\nmine\n")
        self.commit("topic: notes")
        said: list[str] = []
        merge = lambda: SM.merge_if_needed(self.repo, "origin/main", said.append, SM.plain_commit(self.repo))  # noqa: E731
        self.git("checkout", "-q", "main")
        self.put("notes.txt", "zero\none\n")
        self.commit("main: notes")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "topic")
        who = {f"GIT_{r}_{k}": v for r in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@x.invalid"))}
        with mock.patch.dict(os.environ, who):
            self.assertTrue(merge())
        self.assertEqual(self.text("notes.txt"), "zero\none\nmine\n")
        self.assertIn("merging origin/main: main changed 1 file(s) since the merge base; both changed notes.txt", said)

    def test_a_branch_that_moves_a_file_merges_whenever_main_moved(self) -> None:
        origin = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, origin, True)
        self.git("clone", "-q", "--bare", str(self.repo), str(origin / "o.git"))
        self.git("remote", "add", "origin", str(origin / "o.git"))
        self.git("checkout", "-q", "-b", "topic")
        (self.repo / "tools/moved").mkdir()
        self.git("mv", "tools/a.py", "tools/moved/a.py")
        self.commit("topic: move a.py")
        said: list[str] = []
        merge = lambda: SM.merge_if_needed(self.repo, "origin/main", said.append, SM.plain_commit(self.repo))  # noqa: E731
        self.assertFalse(merge())
        self.git("checkout", "-q", "main")
        self.put("tools/new.py", "import a\n")
        self.commit("main: a file that names the old path")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "topic")
        who = {f"GIT_{r}_{k}": v for r in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@x.invalid"))}
        with mock.patch.dict(os.environ, who):
            self.assertTrue(merge())
        self.assertTrue((self.repo / "tools/new.py").is_file())
        self.assertIn("merging origin/main: main changed 1 file(s) since the merge base", said)

    def test_a_real_conflict_aborts_and_stops(self) -> None:
        self.git("checkout", "-q", "-b", "topic")
        self.style_main()
        self.put("notes.txt", "mine\n")
        self.commit("topic: notes")
        self.git("checkout", "-q", "main")
        self.put("notes.txt", "theirs\n")
        self.commit("main: notes")
        self.git("checkout", "-q", "topic")
        head = self.git("rev-parse", "HEAD")
        with self.assertRaisesRegex(SM.StyleMergeError, "aborted; conflicts in: notes.txt"):
            self.merge()
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
