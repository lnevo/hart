"""The golden check's rename normalisation, Lane G0d of wiki/projects/repo-trim.md (D1213-81b2)."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", "factory/audit/tests", "www/scripts")
import golden_counts as GC  # noqa: E402
import golden_renames as GR  # noqa: E402
import repo_guide_page as RG  # noqa: E402
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
from test_snapshot_golden import git, write  # noqa: E402

# why: a build that writes the src/ and lib/ file list (by file name) plain, JSON with escaped slashes, as URLs, and a copy of each file
BUILD = b"""import json, pathlib, urllib.parse
found = [p for top in ("src", "lib") for p in pathlib.Path(top).rglob("*") if p.is_file()]
files = [p.as_posix() for p in sorted(found, key=lambda p: (p.name, p.as_posix()))]
out = pathlib.Path("out")
out.mkdir(exist_ok=True)
note = pathlib.Path("note.txt").read_text() if pathlib.Path("note.txt").is_file() else ""
(out / "list.txt").write_text("\\n".join(files) + "\\n" + note)
(out / "index.json").write_text(json.dumps(files).replace("/", "\\\\/"))
(out / "links.html").write_text("".join(f'<a href="/blob/{urllib.parse.quote(f)}?q={urllib.parse.quote(f, safe="")}">'
                                        f"{f}</a>\\n" for f in files))
for f in files:
    (out / f).parent.mkdir(parents=True, exist_ok=True)
    (out / f).write_bytes(pathlib.Path(f).read_bytes())
"""

# why: a toy inventory page: its count of src/ files in a marked region, then doc.txt, so an edit changes it too
COUNT_BUILD = b"""import pathlib
n = sum(1 for p in pathlib.Path("src").rglob("*") if p.is_file())
out = pathlib.Path("out")
out.mkdir(exist_ok=True)
text = f"<p>The tree holds <!--n:src-->{n}<!--/n--> source files.</p>\\n" + pathlib.Path("doc.txt").read_text()
(out / "count.html").write_text(text)
"""


def toy_inventory() -> GC.Inventory:
    return GC.Inventory(
        "out/count.html",
        lambda files: {"src": sum(1 for f in files if f.startswith("src/"))},
        lambda c: {"src": str(c["src"])},
        "<!--n:%s-->%s<!--/n-->",
    )


class RenamesTest(unittest.TestCase):
    def test_rename_rows_read_r_rows_and_skip_the_rest(self) -> None:
        diff = "M\0a.txt\0R100\0old/x.py\0new/x.py\0D\0gone.txt\0R087\0p q.md\0r/p q.md\0A\0n.txt\0"
        self.assertEqual([("old/x.py", "new/x.py"), ("p q.md", "r/p q.md")], GR.rename_rows(diff))
        self.assertEqual([], GR.rename_rows(""))

    def test_a_row_it_cannot_read_is_refused(self) -> None:
        for bad in ("R100\0old.py\0", "M\0", "\0a\0"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                GR.rename_rows(bad)

    def test_a_folder_maps_only_when_all_of_it_moved(self) -> None:
        rows = [("a/b/x.py", "z/b/x.py"), ("a/b/y.py", "z/b/y.py"), ("a/c/k.py", "z/c/k.py")]
        base = ["a/b/x.py", "a/b/y.py", "a/c/k.py", "a/c/stays.py", "keep.txt"]
        head = ["z/b/x.py", "z/b/y.py", "z/c/k.py", "a/c/stays.py", "keep.txt"]
        self.assertEqual({"a/b": "z/b"}, GR.folder_moves(rows, base, head))
        self.assertEqual({"a/b": "z/b", "a/c": "z/c", "a": "z"}, GR.folder_moves(rows, base[:3], head[:3]))
        self.assertEqual({}, GR.folder_moves(rows[:1], base[:2], head[1:2]))

    def test_longest_match_first_and_whole_names_only(self) -> None:
        r = GR.Renames({"a/b.py": "x/b.py", "a/b.py.bak": "y/b.py.bak"}, {"a/bc": "q/bc"})
        self.assertEqual(
            "x/b.py y/b.py.bak q/bc/k a/b.pyc ba/b.py x/b.py.",
            r.map_text("a/b.py a/b.py.bak a/bc/k a/b.pyc ba/b.py a/b.py."),
        )

    def test_json_url_and_html_forms_map_to_the_same_form(self) -> None:
        r = GR.Renames({"a b/c&d.md": "n/c&d.md"})
        self.assertEqual("n\\/c&d.md", r.map_text("a b\\/c&d.md"))
        self.assertEqual("/blob/n/c%26d.md", r.map_text("/blob/a%20b/c%26d.md"))
        self.assertEqual("?q=n%2Fc%26d.md", r.map_text("?q=a%20b%2Fc%26d.md"))
        self.assertEqual("<code>n/c&amp;d.md</code>", r.map_text("<code>a b/c&amp;d.md</code>"))

    def test_an_unmoved_path_ending_in_a_moved_one_is_kept_whole(self) -> None:
        diff = "R100\0README.md\0docs/README.md\0R100\0old/x\0new/x\0"
        base = ["README.md", "site/README.md", "docs/sub/README.md", "a/old/x", "old/x"]
        head = ["docs/README.md", "site/README.md", "docs/sub/README.md", "a/old/x", "new/x"]
        r = GR.Renames.from_git(diff, base, head)
        self.assertEqual(
            {"site/README.md", "docs/sub/README.md", "a/old", "a/old/x"},
            GR.shadowed([*r.files, *r.folders], base, r.folders),
        )
        self.assertEqual({"old": "new"}, r.folders)
        text = "site/README.md /blob/docs/sub/README.md README.md /blob/README.md a/old/x \\/old\\/x a%2Fold%2Fx"
        want = (
            "site/README.md /blob/docs/sub/README.md docs/README.md /blob/docs/README.md a/old/x \\/new\\/x a%2Fold%2Fx"
        )
        self.assertEqual(want, r.map_text(text))

    def test_a_swap_maps_each_path_once(self) -> None:
        r = GR.Renames({"p/a": "p/b", "p/b": "p/a"})
        self.assertEqual("p/b p/a", r.map_text("p/a p/b"))

    def test_no_renames_maps_nothing(self) -> None:
        r = GR.Renames()
        self.assertFalse(r)
        self.assertEqual("a/b", r.map_text("a/b"))
        self.assertEqual({}, r.pairs({"a"}, {"b"}))


class CompareTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b = Path(tmp.name) / "a", Path(tmp.name) / "b"
        self.contract = S.Contract(kinds=(S.Kind("names", ("**/*.jpg",)), S.Kind("zip", ("**/*.docx",))))

    def compare(self, a: dict[str, bytes], b: dict[str, bytes], r: GR.Renames | None) -> tuple[list[str], list[str]]:
        write(self.a, a)
        write(self.b, b)
        notes: list[str] = []
        return S.compare(self.a, self.b, notes, self.contract, r), notes

    def test_binary_text_is_not_rewritten(self) -> None:
        r = GR.Renames({"old/x.py": "new/x.py"})
        lines, _ = self.compare({"o/bin": b"\0old/x.py"}, {"o/bin": b"\0new/x.py"}, r)
        self.assertEqual(["changed o/bin (bytes)"], lines)

    def test_an_output_whose_own_path_moved_is_paired(self) -> None:
        r = GR.Renames({"old/x.py": "new/x.py", "old/p.jpg": "new/p.jpg"})
        lines, notes = self.compare(
            {"outputs/old/x.py": b"x\n", "outputs/old/p.jpg": b"1"},
            {"outputs/new/x.py": b"x\n", "outputs/new/p.jpg": b"2"},
            r,
        )
        self.assertEqual([], lines)
        self.assertIn("renames explain: moved from outputs/old/x.py to outputs/new/x.py (bytes)", notes)
        self.assertIn("renames explain: moved from outputs/old/p.jpg to outputs/new/p.jpg (names)", notes)

    def test_a_moved_output_whose_content_changed_still_fails(self) -> None:
        r = GR.Renames({"old/x.py": "new/x.py"})
        lines, _ = self.compare({"outputs/old/x.py": b"x\n"}, {"outputs/new/x.py": b"y\n"}, r)
        self.assertEqual(["changed outputs/new/x.py (bytes): compared with the base's outputs/old/x.py"], lines)

    def test_without_renames_a_move_is_removed_and_added(self) -> None:
        lines, _ = self.compare({"outputs/old/x.py": b"x\n"}, {"outputs/new/x.py": b"x\n"}, None)
        self.assertEqual(["removed outputs/old/x.py", "added outputs/new/x.py"], lines)


class GoldenTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        write(
            self.repo,
            {
                "build.py": BUILD,
                "src/tools/a.py": b"a\n" * 20,
                "src/tools/b.py": b"b\n" * 20,
                "src/tools/deep/c.py": b"c\n" * 20,
                "src/keep.py": b"k\n" * 20,
                "src/tools-old/z.py": b"z\n" * 20,
            },
        )
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.engine = self.tmp / "engine.py"
        self.engine.write_text("v1\n")
        step = S.BuildStep("list", ("{python}", "build.py"), inputs=("src/**", "build.py", "note.txt"))
        self.build = S.Build((step,), outputs=lambda copy: [])

    def head(self, moves: dict[str, str], files: dict[str, bytes] | None = None) -> None:
        for old, new in moves.items():
            (self.repo / new).parent.mkdir(parents=True, exist_ok=True)
            git(self.repo, "mv", old, new)
        write(self.repo, files or {})
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "head")

    def golden(self) -> tuple[list[str], list[str]]:
        gate = G.Gate(self.tmp / "cache", S.Contract(), (self.engine,), self.build)
        return G.golden(self.repo, self.base, gate)

    def test_a_pure_folder_move_passes_and_says_so(self) -> None:
        self.head({"src/tools": "lib/tools"})
        self.assertEqual(
            {"src/tools": "lib/tools", "src/tools/deep": "lib/tools/deep"},
            G.renames(self.repo, self.base, "HEAD").folders,
        )
        lines, notes = self.golden()
        self.assertEqual([], lines)
        explained = [n for n in notes if n.startswith(GR.EXPLAINED)]
        self.assertIn("renames explain: the same text after the renames in outputs/out/index.json (bytes)", explained)
        self.assertIn("renames explain: the same text after the renames in outputs/out/links.html (bytes)", explained)
        self.assertIn(
            "renames explain: moved from outputs/out/src/tools/deep/c.py to outputs/out/lib/tools/deep/c.py (bytes)",
            explained,
        )
        self.assertEqual(
            f"renames: {len(explained)} differences explained by the PR's own moves "
            "(3 renamed files, 2 moved folders, git diff -M); only bytes-kind text is rewritten, and lines a move "
            "reorders still differ",
            notes[-1],
        )

    def test_a_single_file_move_passes(self) -> None:
        self.head({"src/keep.py": "lib/keep.py"})
        lines, _ = self.golden()
        self.assertEqual([], lines)

    def test_a_move_plus_an_unrelated_change_fails(self) -> None:
        self.head({"src/tools": "lib/tools"}, {"note.txt": b"one more line\n"})
        lines, _ = self.golden()
        self.assertEqual(["changed outputs/out/list.txt (bytes)"], lines)

    def test_a_rename_that_edits_the_file_maps_the_path_and_fails_on_the_content(self) -> None:
        self.head({"src/keep.py": "lib/keep.py"}, {"lib/keep.py": b"k\n" * 19 + b"edited\n"})
        self.assertEqual({"src/keep.py": "lib/keep.py"}, G.renames(self.repo, self.base, "HEAD").files)
        lines, _ = self.golden()
        self.assertEqual(
            ["changed outputs/out/lib/keep.py (bytes): compared with the base's outputs/out/src/keep.py"], lines
        )

    def test_no_renames_behave_as_before(self) -> None:
        self.head({}, {"src/new.py": b"n\n"})
        self.assertFalse(G.renames(self.repo, self.base, "HEAD"))
        lines, notes = self.golden()
        self.assertFalse(any("renames" in n for n in notes), notes)
        self.assertEqual(
            [
                "added outputs/out/src/new.py",
                "changed outputs/out/index.json (bytes)",
                "changed outputs/out/links.html (bytes)",
                "changed outputs/out/list.txt (bytes)",
            ],
            lines,
        )


class CountsTest(unittest.TestCase):
    # why: G0e (D1213-7af2), inventory counts; the real repository guide: its counting over this checkout's file list, with files taken away
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b = Path(tmp.name) / "a", Path(tmp.name) / "b"
        self.page = "site/" + RG.PAGE_REL
        self.files = sorted(RG._index(RG.ROOT))
        self.scripts = [f for f in self.files if RG.counts([f])["scripts"]]
        self.script = self.scripts[0]
        self.text = (RG.ROOT / "www" / RG.PAGE_REL).read_text(encoding="utf-8")

    def guide(self, files: list[str]) -> str:
        c = RG.counts(files)
        return RG.fill(self.text, RG.Facts(subs=len(RG.SUBMODULES), scripts=c["scripts"], ops=c["ops"]))

    def compare(self, head: str, counts: GC.Counts) -> tuple[list[str], list[str]]:
        write(self.a, {self.page: self.guide(self.files).encode()})
        write(self.b, {self.page: head.encode()})
        notes: list[str] = []
        return S.compare(self.a, self.b, notes, S.Contract(), GC.Explain(GR.Renames(), counts)), notes

    def test_added_deleted_reads_a_and_d_rows(self) -> None:
        diff = "M\0a.txt\0D\0gone.txt\0A\0new dir/n.txt\0T\0link\0"
        self.assertEqual((["new dir/n.txt"], ["gone.txt"]), GC.added_deleted(diff))
        self.assertEqual(([], []), GC.added_deleted(""))

    def test_a_row_it_cannot_read_is_refused(self) -> None:
        for bad in ("D\0", "R100\0old.py\0new.py\0", "\0a\0", "D\0\0"):
            with self.assertRaises(ValueError, msg=repr(bad)):
                GC.added_deleted(bad)

    def test_a_deleted_script_explains_a_minus_one_count(self) -> None:
        n = len(self.scripts)
        head = [f for f in self.files if f != self.script]
        lines, notes = self.compare(self.guide(head), GC.Counts(self.files, deleted=[self.script]))
        self.assertEqual([], lines)
        self.assertIn(
            f"counts explain: scripts {n} to {n - 1} (-{self.script}): the PR's own deleted and added files, in "
            f"{self.page} (bytes)",
            notes,
        )

    def test_an_added_script_explains_a_plus_one_count(self) -> None:
        new = "jmri/layouts/hart/scripts/zz_new.py"
        lines, _ = self.compare(self.guide([*self.files, new]), GC.Counts(self.files, added=[new]))
        self.assertEqual([], lines)

    def test_an_unexplained_count_change_fails(self) -> None:
        head = [f for f in self.files if f not in self.scripts[:2]]
        changed = [f"changed {self.page} (bytes)"]
        self.assertEqual(changed, self.compare(self.guide(head), GC.Counts(self.files, deleted=self.scripts[:1]))[0])
        other = next(f for f in self.files if not any(RG.counts([f]).values()))
        self.assertEqual(changed, self.compare(self.guide(head), GC.Counts(self.files, deleted=[other]))[0])

    def test_a_count_change_plus_other_text_fails(self) -> None:
        head = self.guide([f for f in self.files if f != self.script])
        text = head.replace("Each has one purpose.", "Each has a purpose.", 1)
        self.assertNotEqual(head, text)
        lines, _ = self.compare(text, GC.Counts(self.files, deleted=[self.script]))
        self.assertEqual([f"changed {self.page} (bytes)"], lines)

    def test_no_added_or_deleted_files_explain_nothing(self) -> None:
        counts = GC.Counts(self.files)
        self.assertFalse(counts)
        lines, notes = self.compare(self.guide([f for f in self.files if f != self.script]), counts)
        self.assertEqual([f"changed {self.page} (bytes)"], lines)
        self.assertFalse(any(n.startswith(GC.EXPLAINED) for n in notes), notes)

    def test_a_page_without_the_regions_or_another_page_explains_nothing(self) -> None:
        counts = GC.Counts(self.files, deleted=[self.script])
        self.assertIsNone(counts.rewrite(self.page, "no regions here"))
        self.assertIsNone(counts.rewrite("site/other.html", self.text))


class GoldenCountsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        write(self.repo, {"build.py": COUNT_BUILD, "src/a.py": b"a\n", "src/b.py": b"b\n", "doc.txt": b"d\n"})
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.engine = self.tmp / "engine.py"
        self.engine.write_text("v1\n")
        step = S.BuildStep("count", ("{python}", "build.py"), inputs=("src/**", "build.py", "doc.txt"))
        self.build = S.Build((step,), outputs=lambda copy: [])
        patch = mock.patch.object(GC, "INVENTORIES", (toy_inventory,))
        patch.start()
        self.addCleanup(patch.stop)

    def golden(self) -> tuple[list[str], list[str]]:
        gate = G.Gate(self.tmp / "cache", S.Contract(), (self.engine,), self.build)
        return G.golden(self.repo, self.base, gate)

    def test_a_deleted_file_explains_the_count_and_says_so(self) -> None:
        git(self.repo, "rm", "-q", "src/b.py")
        git(self.repo, "commit", "-q", "-m", "head")
        lines, notes = self.golden()
        self.assertEqual([], lines)
        self.assertIn(
            "counts explain: src 2 to 1 (-src/b.py): the PR's own deleted and added files, in outputs/out/count.html "
            "(bytes)",
            notes,
        )
        self.assertTrue(notes[-1].startswith("counts: 1 inventory page whose count changes"), notes[-1])

    def test_a_deleted_file_plus_an_edit_fails(self) -> None:
        git(self.repo, "rm", "-q", "src/b.py")
        write(self.repo, {"doc.txt": b"edited\n"})
        git(self.repo, "commit", "-qam", "head")
        lines, _ = self.golden()
        self.assertEqual(["changed outputs/out/count.html (bytes)"], lines)

    def test_an_edit_with_no_added_or_deleted_files_behaves_as_before(self) -> None:
        write(self.repo, {"doc.txt": b"edited\n"})
        git(self.repo, "commit", "-qam", "head")
        self.assertFalse(G.counts(self.repo, self.base, "HEAD"))
        lines, notes = self.golden()
        self.assertEqual(["changed outputs/out/count.html (bytes)"], lines)
        self.assertFalse(any(n.startswith("counts") for n in notes), notes)


if __name__ == "__main__":
    unittest.main()
