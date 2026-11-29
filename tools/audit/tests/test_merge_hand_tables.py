"""tools/ops/merge_hand_tables.py: the git merge driver for tools/audit/hand_tables.csv, in-process and through real
git merges in a scratch repo (its own .gitattributes line; test_merge_pipeline_map.RepoTest checks the repo's)."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]


def load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod     # dataclasses look their module up by name
    spec.loader.exec_module(mod)
    return mod


MH = load("merge_hand_tables", "tools/ops/merge_hand_tables.py")
MPM = load("merge_pipeline_map_for_hand_tables", "tools/ops/merge_pipeline_map.py")
HAND = "tools/audit/hand_tables.csv"
HEAD = "file,table,entries,status,reason\n"


def csv(*rows: str) -> str:
    return HEAD + "".join(r + "\n" for r in rows)


class Driver(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_driver(self, base: str, ours: str, theirs: str) -> tuple[int, str, str]:
        paths = []
        for name, text in (("base", base), ("ours", ours), ("theirs", theirs)):
            (self.dir / name).write_text(text, encoding="utf-8")
            paths.append(str(self.dir / name))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = MH.main([*paths, HAND])
        return code, (self.dir / "ours").read_text(encoding="utf-8"), err.getvalue()

    def test_rows_added_on_both_sides_merge_sorted(self) -> None:
        code, out, err = self.run_driver(csv("b.py,B,4,keep,r"), csv("a.py,A,3,keep,r", "b.py,B,4,keep,r"),
                                         csv("b.py,B,4,keep,r", "c.py,C,5,move,s"))
        self.assertEqual(code, 0, err)
        self.assertEqual(out, csv("a.py,A,3,keep,r", "b.py,B,4,keep,r", "c.py,C,5,move,s"))

    def test_a_row_changed_on_both_sides_keeps_the_higher_count_and_both_reasons(self) -> None:
        code, out, err = self.run_driver(csv("a.py,A,9,keep,r"), csv("a.py,A,8,keep,ours why"),
                                         csv("a.py,A,12,keep,theirs why"))
        self.assertEqual(code, 0, err)
        self.assertEqual(out, csv("a.py,A,12,keep,ours why; theirs why"))
        self.assertIn("1 row(s) changed on both sides", err)
        self.assertIn("a.py A", err)

    def test_each_cell_one_side_left_alone_takes_the_other(self) -> None:
        """ours lowers the count, theirs rewords the reason: both changes kept, no join and no max."""
        code, out, _ = self.run_driver(csv("a.py,A,9,keep,r"), csv("a.py,A,7,keep,r"), csv("a.py,A,9,keep,r2"))
        self.assertEqual(code, 0)
        self.assertEqual(out, csv("a.py,A,7,keep,r2"))

    def test_a_reason_that_holds_the_other_is_kept_alone(self) -> None:
        code, out, _ = self.run_driver(csv("a.py,A,9,keep,r"), csv("a.py,A,8,keep,why"),
                                       csv("a.py,A,7,keep,why and more"))
        self.assertEqual(code, 0)
        self.assertEqual(out, csv("a.py,A,8,keep,why and more"))

    def test_a_row_both_sides_added_differently(self) -> None:
        code, out, _ = self.run_driver(csv(), csv("a.py,A,3,keep,x"), csv("a.py,A,5,keep,y"))
        self.assertEqual(code, 0)
        self.assertEqual(out, csv("a.py,A,5,keep,x; y"))

    def test_an_empty_base_reads_as_no_rows(self) -> None:
        code, out, _ = self.run_driver("", csv("a.py,A,3,keep,x"), csv("b.py,B,5,keep,y"))
        self.assertEqual(code, 0)
        self.assertEqual(out, csv("a.py,A,3,keep,x", "b.py,B,5,keep,y"))

    def test_a_delete_on_one_side_is_kept(self) -> None:
        code, out, _ = self.run_driver(csv("a.py,A,3,keep,x", "b.py,B,4,keep,y"), csv("b.py,B,4,keep,y"),
                                       csv("a.py,A,3,keep,x", "b.py,B,4,keep,y", "c.py,C,1,keep,z"))
        self.assertEqual(code, 0)
        self.assertEqual(out, csv("b.py,B,4,keep,y", "c.py,C,1,keep,z"))

    def test_two_statuses_are_a_conflict_with_markers(self) -> None:
        code, out, err = self.run_driver(csv("a.py,A,3,unreviewed,x", "b.py,B,4,keep,y"),
                                         csv("a.py,A,3,keep,x", "b.py,B,4,keep,y"),
                                         csv("a.py,A,3,move,x", "b.py,B,4,keep,y"))
        self.assertEqual(code, 1)
        self.assertEqual(out, HEAD + "<<<<<<< ours: a.py A\na.py,A,3,keep,x\n=======\na.py,A,3,move,x\n"
                                     ">>>>>>> theirs: a.py A\nb.py,B,4,keep,y\n")
        self.assertIn("a.py A: status keep on ours, move on theirs", err)

    def test_delete_against_change_is_a_conflict(self) -> None:
        code, out, err = self.run_driver(csv("a.py,A,3,keep,x"), csv(), csv("a.py,A,3,keep,x2"))
        self.assertEqual(code, 1)
        self.assertEqual(out, HEAD + "<<<<<<< ours: a.py A (deleted)\n=======\na.py,A,3,keep,x2\n"
                                     ">>>>>>> theirs: a.py A\n")
        self.assertIn("deleted on ours, changed on theirs", err)

    def test_a_side_the_loader_refuses_falls_back_to_a_line_merge(self) -> None:
        code, out, err = self.run_driver(csv("a.py,A,3,keep,x"), csv("a.py,A,3,keep,x", "a.py,A,4,keep,y"),
                                         csv("a.py,A,5,keep,z"))
        self.assertEqual(code, 2)
        self.assertIn("listed twice", err)
        self.assertIn("<<<<<<< ours", out)

    def test_a_substring_that_is_not_a_whole_reason_is_kept(self) -> None:
        """"data" sits inside "metadata ..." but is not held whole: both reasons are joined."""
        code, out, _ = self.run_driver(csv("a.py,A,9,keep,r"), csv("a.py,A,8,keep,data"),
                                       csv("a.py,A,7,keep,metadata for it"))
        self.assertEqual((code, out), (0, csv("a.py,A,8,keep,data; metadata for it")))

    def test_a_base_reason_both_sides_extended_is_written_once(self) -> None:
        code, out, _ = self.run_driver(csv("a.py,A,9,keep,r"), csv("a.py,A,8,keep,r; x"), csv("a.py,A,7,keep,r; y"))
        self.assertEqual((code, out), (0, csv("a.py,A,8,keep,r; x; y")))

    def test_a_clean_line_fallback_says_the_file_has_no_markers(self) -> None:
        base = csv("a.py,A,3,keep,x", "a.py,A,3,keep,x", "m.py,M,1,keep,m", "z.py,Z,1,keep,z")
        code, out, err = self.run_driver(base, base, base.replace("z.py,Z,1", "z.py,Z,2"))
        self.assertEqual(code, 2)
        self.assertNotIn("<<<<<<<", out)
        self.assertIn("has no conflict markers", err)
        self.assertIn("check_hand_tables.py", err)

    def test_a_failed_line_merge_says_ours_only(self) -> None:
        failed = subprocess.CompletedProcess([], 255, "", "boom")
        with unittest.mock.patch.object(MH.subprocess, "run", return_value=failed):
            code, _, err = self.run_driver(csv("a.py,A,3,keep,x", "a.py,A,3,keep,x"), csv(), csv())
        self.assertEqual(code, 2)
        self.assertIn("still holds ours only", err)

    def test_hartlib_that_does_not_load_still_leaves_markers(self) -> None:
        with unittest.mock.patch.object(MH, "IMPORT_ERROR", "hartlib could not be loaded: ImportError: x"):
            code, out, err = self.run_driver(csv("a.py,A,3,keep,x"), csv("a.py,A,4,keep,x"),
                                             csv("a.py,A,5,keep,x"))
        self.assertEqual(code, 2)
        self.assertIn("hartlib could not be loaded", err)
        self.assertIn("<<<<<<< ours", out)

    def test_quoted_cells_are_written_as_write_listed_writes_them(self) -> None:
        rows = csv('a.py,A,3,keep,"one, two"', 'b.py,B,4,keep,"say ""x"""')
        (self.dir / "w.csv").write_text(rows, encoding="utf-8")
        listed = MH.read_listed(self.dir / "w.csv")
        MH.sys.modules["hartlib.hand_tables"].write_listed(self.dir / "w2.csv", listed.values())
        self.assertEqual(MH.render(dict(listed)), (self.dir / "w2.csv").read_text(encoding="utf-8"))
        code, out, _ = self.run_driver(rows, rows, rows)
        self.assertEqual((code, out), (0, rows))


def sh(*args: str, cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null",
                           *args], cwd=cwd, capture_output=True, text=True, check=check)


class GitMerge(unittest.TestCase):
    """The driver as git runs it: set by merge_pipeline_map.py --install, named in .gitattributes."""

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        sh("init", "-q", "-b", "main", cwd=self.repo)
        # only tools/ops is linked: a link to all of tools/ would put the scratch HAND on the repo's own file
        (self.repo / "tools").mkdir()
        (self.repo / "tools/ops").symlink_to(ROOT / "tools/ops")
        (self.repo / ".git/info/exclude").write_text("tools/ops\n")
        (self.repo / ".gitattributes").write_text(f"{HAND} merge=hand-tables\n")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(MPM.main(["--install", "--repo", str(self.repo)]), 0)
        self.assertIn("set git config merge.hand-tables.driver", out.getvalue())

    def commit(self, text: str) -> None:
        path = self.repo / HAND
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        sh("add", "-f", ".gitattributes", HAND, cwd=self.repo)
        sh("commit", "-q", "-m", "x", cwd=self.repo)

    def merge(self, base: str, ours: str, theirs: str) -> subprocess.CompletedProcess[str]:
        self.commit(base)
        sh("checkout", "-q", "-b", "side", cwd=self.repo)
        self.commit(theirs)
        sh("checkout", "-q", "main", cwd=self.repo)
        self.commit(ours)
        return sh("merge", "--no-edit", "side", cwd=self.repo, check=False)

    def test_a_row_both_branches_edit_merges_to_one_row_that_loads(self) -> None:
        done = self.merge(csv("a.py,A,9,keep,r"), csv("a.py,A,8,keep,r", "b.py,B,2,keep,s"),
                          csv("a.py,A,10,keep,r more", "c.py,C,1,keep,t"))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        path = self.repo / HAND
        self.assertEqual(path.read_text(encoding="utf-8"),
                         csv("a.py,A,10,keep,r more", "b.py,B,2,keep,s", "c.py,C,1,keep,t"))
        self.assertEqual(set(MH.read_listed(path)), {("a.py", "A"), ("b.py", "B"), ("c.py", "C")})

    def test_two_statuses_stop_the_merge(self) -> None:
        done = self.merge(csv("a.py,A,9,unreviewed,r"), csv("a.py,A,9,keep,r"), csv("a.py,A,9,move,r"))
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("status keep on ours, move on theirs", done.stderr)
        self.assertIn("<<<<<<< ours: a.py A", (self.repo / HAND).read_text(encoding="utf-8"))

    def test_a_branch_without_the_script_gets_a_union_merge(self) -> None:
        """git config is shared, but a branch from before the driver has no copy of it: union, as before."""
        (self.repo / "tools/ops").unlink()
        done = self.merge(csv("a.py,A,9,keep,r"), csv("a.py,A,9,keep,r", "b.py,B,2,keep,s"),
                          csv("a.py,A,9,keep,r", "c.py,C,1,keep,t"))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual((self.repo / HAND).read_text(encoding="utf-8"),
                         csv("a.py,A,9,keep,r", "b.py,B,2,keep,s", "c.py,C,1,keep,t"))


if __name__ == "__main__":
    unittest.main()
