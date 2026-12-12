"""The csv-rows merge driver for factory/audit/boundaries_baseline.csv (wiki/projects/clean-merges.md, CM-3)."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
BASELINE = "factory/audit/boundaries_baseline.csv"


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


MERGE = load(ROOT / "factory/agent/csv_rows_merge.py", "csv_rows_merge_under_test")
HOOK = load(ROOT / ".claude/hooks/worktree_sweep.py", "worktree_sweep_for_csv_rows")
HEADER = "from,to,kind,reason"


def csv(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


class MergeRows(unittest.TestCase):
    def test_two_added_rows_keep_the_header_first_and_sort(self) -> None:
        base = csv("a.py,b.py,import,", "m.py,n.py,path,")
        ours = csv("a.py,b.py,import,", "m.py,n.py,path,", "z.py,y.py,import,")
        theirs = csv("a.py,b.py,import,", "c.py,d.py,path,", "m.py,n.py,path,")
        got = MERGE.merge_rows(base, ours, theirs)
        self.assertEqual(got, csv("a.py,b.py,import,", "c.py,d.py,path,", "m.py,n.py,path,", "z.py,y.py,import,"))

    def test_a_row_removed_on_one_side_stays_removed(self) -> None:
        base = csv("a.py,b.py,import,", "m.py,n.py,path,")
        ours = csv("m.py,n.py,path,")
        theirs = csv("a.py,b.py,import,", "c.py,d.py,path,", "m.py,n.py,path,")
        self.assertEqual(MERGE.merge_rows(base, ours, theirs), csv("c.py,d.py,path,", "m.py,n.py,path,"))

    def test_a_reason_changed_on_one_side_takes_that_side(self) -> None:
        base = csv("a.py,b.py,import,")
        ours = csv("a.py,b.py,import,kept for now")
        theirs = csv("a.py,b.py,import,", "c.py,d.py,path,")
        self.assertEqual(MERGE.merge_rows(base, ours, theirs), csv("a.py,b.py,import,kept for now", "c.py,d.py,path,"))

    def test_a_reason_changed_on_both_sides_is_no_row_merge(self) -> None:
        base = csv("a.py,b.py,import,")
        self.assertIsNone(MERGE.merge_rows(base, csv("a.py,b.py,import,x"), csv("a.py,b.py,import,y")))

    def test_a_quoted_reason_across_lines_is_no_row_merge(self) -> None:
        base = csv('a.py,b.py,import,"x', 'y"')
        ours = csv('a.py,b.py,import,"x', 'y"', "a.py,b.py,path,r")
        theirs = csv('a.py,b.py,import,"x', 'y"', "a.py,b.py,assign,r")
        self.assertIsNone(MERGE.rows(base))
        self.assertIsNone(MERGE.merge_rows(base, ours, theirs))

    def test_quotes_within_one_line_still_merge_by_row(self) -> None:
        base = csv('a.py,b.py,import,"x, ""y"""')
        ours = csv('a.py,b.py,import,"x, ""y"""', "c.py,d.py,path,")
        self.assertEqual(MERGE.merge_rows(base, ours, base), ours)

    def test_a_header_changed_on_one_side_is_no_row_merge(self) -> None:
        self.assertIsNone(MERGE.merge_rows(csv(), csv(), "from,to,kind\n"))

    def test_the_order_is_check_boundaries_order(self) -> None:
        # why: by fields, so "a,..." sorts before "a-b,..." as write_list's sorted tuples do
        got = MERGE.merge_rows(csv(), csv("a-b.py,x,path,"), csv("a,x,path,"))
        self.assertEqual(got, csv("a,x,path,", "a-b.py,x,path,"))


class Driver(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(self.tmp), *args], capture_output=True, text=True, timeout=60)

    def put(self, text: str, message: str) -> None:
        (self.tmp / BASELINE).write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.assertEqual(self.git("commit", "-q", "-m", message).returncode, 0)

    def repo(self, driver: bool) -> None:
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        (self.tmp / "factory/agent").mkdir(parents=True)
        (self.tmp / "factory/audit").mkdir(parents=True)
        shutil.copy(ROOT / "factory/agent/csv_rows_merge.py", self.tmp / "factory/agent/csv_rows_merge.py")
        shutil.copy(ROOT / ".gitattributes", self.tmp / ".gitattributes")
        if driver:
            self.git("config", f"merge.{HOOK.CSV_DRIVER_NAME}.driver", HOOK.CSV_DRIVER)
        self.put(csv("a.py,b.py,import,", "m.py,n.py,path,"), "base")
        self.git("switch", "-q", "-c", "one")
        self.put(csv("a.py,b.py,import,", "m.py,n.py,path,", "q.py,r.py,import,"), "one adds a row")
        self.git("switch", "-q", "main")
        self.put(csv("a.py,b.py,import,", "m.py,n.py,path,", "x.py,y.py,path,"), "main adds a row")

    def test_two_branches_each_adding_a_row_merge_cleanly_with_the_driver(self) -> None:
        self.repo(driver=True)
        done = self.git("merge", "-q", "--no-edit", "one")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        got = (self.tmp / BASELINE).read_text(encoding="utf-8")
        self.assertEqual(got, csv("a.py,b.py,import,", "m.py,n.py,path,", "q.py,r.py,import,", "x.py,y.py,path,"))

    def test_without_the_driver_the_same_merge_conflicts(self) -> None:
        self.repo(driver=False)
        self.assertNotEqual(self.git("merge", "-q", "--no-edit", "one").returncode, 0)

    def test_gitattributes_names_the_baseline(self) -> None:
        got = subprocess.run(
            ["git", "-C", str(ROOT), "check-attr", "merge", "--", BASELINE], capture_output=True, text=True, check=True
        )
        self.assertTrue(got.stdout.rstrip().endswith(": merge: csv-rows"), got.stdout)

    def test_the_session_start_hook_sets_both_drivers_once(self) -> None:
        self.git("init", "-q")
        self.assertEqual(
            HOOK.driver_line(str(self.tmp)),
            [
                "Set merge.toml-entries in git config (factory/agent/toml_entry_merge.py)",
                "Set merge.csv-rows in git config (factory/agent/csv_rows_merge.py)",
            ],
        )
        self.assertEqual(HOOK.driver_line(str(self.tmp)), [])
        self.assertEqual(self.git("config", "--get", "merge.csv-rows.driver").stdout.rstrip("\n"), HOOK.CSV_DRIVER)

    def test_the_real_baseline_reads_as_one_row_per_line(self) -> None:
        text = (ROOT / BASELINE).read_text(encoding="utf-8")
        self.assertEqual(MERGE.merge_rows(text, text, text), text)


if __name__ == "__main__":
    unittest.main()
