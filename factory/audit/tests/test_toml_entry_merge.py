from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from types import ModuleType

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SCRIPT = ROOT / "factory/agent/toml_entry_merge.py"


def load(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


MERGE = load(SCRIPT, "toml_entry_merge_under_test")
HOOK = load(ROOT / ".claude/hooks/worktree_sweep.py", "worktree_sweep_for_entry_merge")

HEAD = "# Rulings, one row each.\n\n"


def ruling(n: int, gap: str = "") -> str:
    return f'[[ruling]]\nid = "R{n}"\ntext = "rule {n}"\ngap = "{gap or f"no check for rule {n}"}"\n'


def rulings(*rows: str) -> str:
    return HEAD + "\n".join(rows)


def node(name: str, desc: str = "d") -> str:
    return f'[[node]]\nid = "{name}"\ndesc = "{desc}"\nlinks = [\n  {{ to = "x", label = "y" }},\n]\n'


def link(src: str, dst: str) -> str:
    return f'[[link]]\nfrom = "{src}"\nto = "{dst}"\nlabel = "l"\n'


class MergeEntries(unittest.TestCase):
    def test_two_rulings_appended_at_the_end_are_both_kept(self) -> None:
        base = rulings(ruling(1), ruling(2))
        merged = MERGE.merge_entries(
            base, rulings(ruling(1), ruling(2), ruling(3)), rulings(ruling(1), ruling(2), ruling(4))
        )
        self.assertEqual(merged, rulings(ruling(1), ruling(2), ruling(3), ruling(4)))

    def test_the_last_ruling_edited_beside_an_appended_one(self) -> None:
        base = rulings(ruling(1), ruling(2))
        ours = rulings(ruling(1), ruling(2, gap="a check now"))
        theirs = rulings(ruling(1), ruling(2), ruling(3))
        self.assertEqual(
            MERGE.merge_entries(base, ours, theirs), rulings(ruling(1), ruling(2, gap="a check now"), ruling(3))
        )

    def test_a_node_added_on_their_side_goes_after_the_node_it_follows_there(self) -> None:
        base = HEAD + "\n".join([node("a"), node("c")])
        ours = HEAD + "\n".join([node("a"), node("b1"), node("c")])
        theirs = HEAD + "\n".join([node("a"), node("b2"), node("c"), link("a", "c")])
        merged = MERGE.merge_entries(base, ours, theirs)
        self.assertEqual(merged, HEAD + "\n".join([node("a"), node("b1"), node("b2"), node("c"), link("a", "c")]))

    def test_the_same_entry_changed_on_both_sides_is_no_entry_merge(self) -> None:
        base = HEAD + node("a")
        self.assertIsNone(MERGE.merge_entries(base, HEAD + node("a", "one"), HEAD + node("a", "two")))

    def test_an_entry_removed_on_one_side_and_changed_on_the_other_is_no_entry_merge(self) -> None:
        base = HEAD + "\n".join([node("a"), node("b")])
        self.assertIsNone(MERGE.merge_entries(base, HEAD + node("a"), HEAD + "\n".join([node("a"), node("b", "new")])))

    def test_an_entry_removed_on_one_side_and_kept_on_the_other_goes(self) -> None:
        base = HEAD + "\n".join([node("a"), node("b"), node("c")])
        ours = HEAD + "\n".join([node("a"), node("c")])
        theirs = HEAD + "\n".join([node("a"), node("b"), node("c"), node("d")])
        self.assertEqual(MERGE.merge_entries(base, ours, theirs), HEAD + "\n".join([node("a"), node("c"), node("d")]))

    def test_the_same_new_key_on_both_sides_with_different_text_is_no_entry_merge(self) -> None:
        base = rulings(ruling(1))
        self.assertIsNone(
            MERGE.merge_entries(base, rulings(ruling(1), ruling(2, "x")), rulings(ruling(1), ruling(2, "y")))
        )

    def test_the_header_changed_on_both_sides_is_no_entry_merge(self) -> None:
        base = HEAD + ruling(1)
        self.assertIsNone(MERGE.merge_entries(base, "# one\n\n" + ruling(1), "# two\n\n" + ruling(1)))

    def test_an_entry_with_no_key_or_a_key_twice_is_no_entry_merge(self) -> None:
        base = HEAD + ruling(1)
        self.assertIsNone(MERGE.merge_entries(base, HEAD + ruling(1) + '\n[[ruling]]\ntext = "x"\n', base))
        self.assertIsNone(MERGE.merge_entries(base, HEAD + ruling(1) + "\n" + ruling(1), base))

    def test_a_result_toml_cannot_read_is_no_entry_merge(self) -> None:
        base = HEAD + ruling(1)
        broken = HEAD + ruling(1) + '\n[[ruling]]\nid = "R2"\ntext = "x\n'
        self.assertIsNone(MERGE.merge_entries(base, broken, HEAD + ruling(1) + "\n" + ruling(3)))

    def test_entries_moved_on_one_side_only_is_no_entry_merge(self) -> None:
        base = HEAD + "\n".join([node("a"), node("b"), node("c"), node("d")])
        theirs = HEAD + "\n".join([node("d"), node("a"), node("b"), node("c")])
        ours = HEAD + "\n".join([node("a"), node("b"), node("c", "x=2"), node("d"), node("e")])
        self.assertIsNone(MERGE.merge_entries(base, ours, theirs))
        self.assertIsNone(MERGE.merge_entries(base, theirs, ours))

    def test_the_same_move_on_both_sides_merges(self) -> None:
        base = HEAD + "\n".join([node("a"), node("b"), node("c")])
        ours = HEAD + "\n".join([node("c"), node("a", "one"), node("b")])
        theirs = HEAD + "\n".join([node("c"), node("a"), node("b", "two")])
        merged = MERGE.merge_entries(base, ours, theirs)
        self.assertEqual(merged, HEAD + "\n".join([node("c"), node("a", "one"), node("b", "two")]))

    def test_an_indented_inline_to_is_not_a_key(self) -> None:
        split = MERGE.split(HEAD + node("a"))
        assert split is not None
        self.assertEqual([key for key, _ in split[1]], ['[[node]]|id = "a"'])


class TwoBranchesChangingNeighbouringEntries(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.run_git("init", "-q", "-b", "main")
        self.run_git("config", "user.email", "t@example.invalid")
        self.run_git("config", "user.name", "t")
        (self.tmp / "factory/agent").mkdir(parents=True)
        (self.tmp / "factory/pipeline/map").mkdir(parents=True)
        (self.tmp / "wiki").mkdir()
        shutil.copy(SCRIPT, self.tmp / "factory/agent/toml_entry_merge.py")
        shutil.copy(ROOT / ".gitattributes", self.tmp / ".gitattributes")
        self.write(rulings(ruling(1), ruling(2)), HEAD + "\n".join([node("a"), node("c")]))
        self.commit("base")
        self.run_git("switch", "-q", "-c", "one")
        self.write(
            rulings(ruling(1), ruling(2, "edited"), ruling(3)), HEAD + "\n".join([node("a"), node("b1"), node("c")])
        )
        self.commit("one")
        self.run_git("switch", "-q", "main")
        self.write(rulings(ruling(1), ruling(2), ruling(4)), HEAD + "\n".join([node("a"), node("b2"), node("c")]))
        self.commit("two")

    def run_git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(self.tmp), *args], capture_output=True, text=True, timeout=60)

    def write(self, rules: str, nodes: str) -> None:
        (self.tmp / "wiki/rulings.toml").write_text(rules)
        (self.tmp / "factory/pipeline/map/factory.toml").write_text(nodes)

    def commit(self, message: str) -> None:
        self.run_git("add", "-A")
        self.assertEqual(self.run_git("commit", "-q", "-m", message).returncode, 0)

    def set_driver(self) -> None:
        self.run_git("config", f"merge.{HOOK.DRIVER_NAME}.driver", HOOK.DRIVER)

    def test_without_the_driver_both_files_conflict(self) -> None:
        tree = self.run_git("merge-tree", "--write-tree", "--name-only", "--no-messages", "main", "one")
        self.assertEqual(tree.returncode, 1)
        self.assertEqual(sorted(tree.stdout.split()[1:]), ["factory/pipeline/map/factory.toml", "wiki/rulings.toml"])

    def test_with_the_driver_merge_tree_is_clean(self) -> None:
        self.set_driver()
        tree = self.run_git("merge-tree", "--write-tree", "--name-only", "--no-messages", "main", "one")
        self.assertEqual(tree.returncode, 0, tree.stdout)

    def test_with_the_driver_a_merge_is_clean_and_keeps_every_entry(self) -> None:
        self.set_driver()
        done = self.run_git("merge", "-q", "--no-edit", "one")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        rules = tomllib.loads((self.tmp / "wiki/rulings.toml").read_text())["ruling"]
        self.assertEqual([r["id"] for r in rules], ["R1", "R2", "R4", "R3"])
        self.assertEqual(rules[1]["gap"], "edited")
        nodes = tomllib.loads((self.tmp / "factory/pipeline/map/factory.toml").read_text())["node"]
        self.assertEqual([n["id"] for n in nodes], ["a", "b2", "b1", "c"])

    def test_with_the_driver_one_entry_changed_twice_still_conflicts_with_markers(self) -> None:
        self.set_driver()
        self.write(
            rulings(ruling(1, "main side"), ruling(2), ruling(4)), HEAD + "\n".join([node("a"), node("b2"), node("c")])
        )
        self.commit("main edits R1")
        self.run_git("switch", "-q", "one")
        self.write(
            rulings(ruling(1, "branch side"), ruling(2, "edited"), ruling(3)),
            HEAD + "\n".join([node("a"), node("b1"), node("c")]),
        )
        self.commit("one edits R1")
        done = self.run_git("merge", "-q", "--no-edit", "main")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("<<<<<<<", (self.tmp / "wiki/rulings.toml").read_text())
        unmerged = self.run_git("diff", "--name-only", "--diff-filter=U").stdout.split()
        self.assertEqual(unmerged, ["wiki/rulings.toml"])

    def test_with_the_driver_a_move_on_one_side_beside_an_edit_still_conflicts(self) -> None:
        self.set_driver()
        self.write(rulings(ruling(1), ruling(2), ruling(4)), HEAD + "\n".join([node("c"), node("a"), node("b2")]))
        self.commit("main moves c first")
        self.run_git("switch", "-q", "one")
        self.write(
            rulings(ruling(1), ruling(2, "edited"), ruling(3)),
            HEAD + "\n".join([node("a"), node("b1"), node("c", "x=2")]),
        )
        self.commit("one edits c")
        done = self.run_git("merge", "-q", "--no-edit", "main")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("<<<<<<<", (self.tmp / "factory/pipeline/map/factory.toml").read_text())
        unmerged = self.run_git("diff", "--name-only", "--diff-filter=U").stdout.split()
        self.assertEqual(unmerged, ["factory/pipeline/map/factory.toml"])

    def test_a_branch_without_the_script_merges_by_line(self) -> None:
        self.set_driver()
        (self.tmp / "factory/agent/toml_entry_merge.py").unlink()
        self.commit("no script")
        done = self.run_git("merge", "-q", "--no-edit", "one")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("<<<<<<<", (self.tmp / "wiki/rulings.toml").read_text())


class DriverSetting(unittest.TestCase):
    def test_the_session_start_hook_sets_the_driver_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "-C", tmp, "init", "-q"], check=True)
            self.assertEqual(
                HOOK.driver_line(tmp), ["Set merge.toml-entries in git config (factory/agent/toml_entry_merge.py)"]
            )
            self.assertEqual(HOOK.driver_line(tmp), [])
            got = subprocess.run(
                ["git", "-C", tmp, "config", "--get", "merge.toml-entries.driver"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(got.stdout.rstrip("\n"), HOOK.DRIVER)

    def test_a_folder_that_is_not_a_repo_says_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(HOOK.driver_line(tmp), [])

    def test_gitattributes_names_the_rulings_and_every_map_file(self) -> None:
        for path in [
            "wiki/rulings.toml",
            *sorted(str(p.relative_to(ROOT)) for p in (ROOT / "factory/pipeline/map").glob("*.toml")),
        ]:
            got = subprocess.run(
                ["git", "-C", str(ROOT), "check-attr", "merge", "--", path], capture_output=True, text=True, check=True
            )
            self.assertTrue(got.stdout.rstrip().endswith(": merge: toml-entries"), got.stdout)

    def test_the_real_files_split_into_keyed_entries(self) -> None:
        for path in [ROOT / "wiki/rulings.toml", *sorted((ROOT / "factory/pipeline/map").glob("*.toml"))]:
            self.assertIsNotNone(MERGE.split(path.read_text(encoding="utf-8")), path)


if __name__ == "__main__":
    unittest.main()
