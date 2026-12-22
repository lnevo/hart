"""The golden contract: comparator kinds, the cache and make ready's gate, Lane G0 of wiki/projects/repo-trim.md."""

from __future__ import annotations

import dataclasses
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/agent", "factory/audit/tests")
import snapshot_outputs as S  # noqa: E402
import snapshot_golden as G  # noqa: E402
import golden_counts as GC  # noqa: E402
import ready_tools  # noqa: E402
from ready_case import R, ReadyCase  # noqa: E402

FAKE_STRUCTURE = """
import xml.etree.ElementTree as ET
from types import SimpleNamespace

PANEL = "P"
tables = SimpleNamespace(
    loads=lambda data: SimpleNamespace(root=ET.fromstring(data)),
    layout_editor=lambda root, name: root.find(f"panel[@name='{name}']"),
)


def main(argv):
    shapes = [sorted(el.tag for el in tables.layout_editor(ET.parse(p).getroot(), PANEL)) for p in argv]
    if shapes[0] == shapes[1]:
        return 0
    print("structure differs")
    return 1
"""


def write(root: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)


def git(cwd: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
        cwd=cwd,
        env=S.clean_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout.strip()


class KindsTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.a, self.b = self.tmp / "a", self.tmp / "b"
        module = self.tmp / "mods" / "fake_structure_g0.py"
        write(module.parent, {module.name: FAKE_STRUCTURE.encode()})
        self.contract = S.Contract(
            kinds=(
                S.Kind("names", ("site/**/*.jpg",)),
                S.Kind("structure", ("outputs/tables.xml",), module=str(module)),
            )
        )

    def compare(self, a: dict[str, bytes], b: dict[str, bytes]) -> tuple[list[str], list[str]]:
        write(self.a, a)
        write(self.b, b)
        notes: list[str] = []
        return S.compare(self.a, self.b, notes, self.contract), notes

    def test_bytes_is_the_default_and_names_the_kind(self) -> None:
        lines, _ = self.compare({"site/x.html": b"a"}, {"site/x.html": b"b"})
        self.assertEqual(["changed site/x.html (bytes)"], lines)

    def test_photos_compare_by_name_and_count_only(self) -> None:
        lines, _ = self.compare({"site/p/a.jpg": b"one"}, {"site/p/a.jpg": b"other bytes"})
        self.assertEqual([], lines)
        lines, _ = self.compare({"site/p/b.jpg": b"x"}, {"site/p/c.jpg": b"x"})
        self.assertEqual(["removed site/p/b.jpg", "added site/p/c.jpg"], lines)

    def test_structure_passes_a_moved_panel_and_fails_a_new_item(self) -> None:
        old = b'<t><panel name="P"><turnout x="1"/></panel><mast/></t>'
        moved = b'<t><panel name="P"><turnout x="9"/></panel><mast/></t>'
        lines, notes = self.compare({"outputs/tables.xml": old}, {"outputs/tables.xml": moved})
        self.assertEqual([], lines)
        self.assertIn("same panel structure (R63), the drawing moved outputs/tables.xml (structure)", notes)
        added = b'<t><panel name="P"><turnout x="1"/><mast/></panel><mast/></t>'
        lines, _ = self.compare({}, {"outputs/tables.xml": added})
        self.assertEqual(["changed outputs/tables.xml (structure): structure differs"], lines)

    def test_structure_fails_a_change_outside_the_panel(self) -> None:
        old = b'<t><panel name="P"><turnout/></panel><mast name="1"/></t>'
        lines, _ = self.compare({"outputs/tables.xml": old}, {"outputs/tables.xml": old.replace(b'"1"', b'"2"')})
        self.assertEqual(
            [
                "changed outputs/tables.xml (structure): the same panel structure, but the file differs outside the panel"
            ],
            lines,
        )

    def test_structure_that_cannot_load_its_module_fails_closed(self) -> None:
        self.contract = S.Contract(kinds=(S.Kind("structure", ("outputs/tables.xml",), module="no/such_mod_g0.py"),))
        lines, _ = self.compare({"outputs/tables.xml": b"<t/>"}, {"outputs/tables.xml": b"<t />"})
        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].startswith("changed outputs/tables.xml (structure): cannot compare"), lines)

    def test_the_hart_contract_uses_le_structure_for_the_le_panel(self) -> None:
        contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        kind = contract.kind_of("outputs/jmri/layouts/hart/output/tables.xml")
        self.assertEqual(("structure", "jmri/build/schematic/le_structure.py"), (kind.name, kind.module))
        mod = S.load_module(kind.module)
        self.assertEqual(str(ROOT / kind.module), mod.__file__)
        self.assertEqual("names", contract.kind_of("site/photos/a/b.jpg").name)
        self.assertEqual("zip", contract.kind_of("outputs/docs/wiring/Wiring_Schematic.pptx").name)
        self.assertEqual("bytes", contract.kind_of("site/index.html").name)
        self.assertIn("site", [s.name for s in contract.steps])

    def source(self, a: dict[str, bytes], b: dict[str, bytes], changed: tuple[str, ...]) -> tuple[list[str], list[str]]:
        # why: the source kind as golden.toml has it; changed is the PR's diff, passed as snapshot_golden.golden does
        self.contract = S.Contract(kinds=(S.Kind("source", ("site/admin/**",), source=("www/admin/**",)),))
        return self.diffed(a, b, changed)

    def test_source_lets_an_admin_only_pr_add_or_modify_admin_pages(self) -> None:
        old = {"site/admin/index.html": b"old", "site/admin/gone.html": b"x"}
        new = {"site/admin/index.html": b"new", "site/admin/jobs/new.html": b"y"}
        lines, notes = self.source(old, new, ("www/admin/index.html", "www/admin/jobs/new.html"))
        self.assertEqual([], lines)
        self.assertIn("the PR changes www/admin/index.html: site/admin/index.html (source)", notes)
        self.assertIn("the PR changes www/admin/index.html: added site/admin/jobs/new.html (source)", notes)

    def test_a_site_page_may_differ_when_the_diff_touches_its_www_page(self) -> None:
        lines, notes = self.source({"site/index.html": b"a"}, {"site/index.html": b"b"}, ("www/index.html",))
        self.assertEqual([], lines)
        self.assertIn("the PR changes www/index.html: site/index.html (bytes)", notes)
        lines, notes = self.source({}, {"site/new.html": b"b"}, ("www/new.html",))
        self.assertEqual([], lines)
        self.assertIn("the PR changes www/new.html: added site/new.html (source)", notes)

    def test_a_site_page_without_its_www_page_in_the_diff_is_compared_as_bytes(self) -> None:
        lines, _ = self.source({"site/index.html": b"a"}, {"site/index.html": b"b"}, ("www/scripts/prepare_site.py",))
        self.assertEqual(["changed site/index.html (bytes)"], lines)
        lines, _ = self.source({"site/index.html": b"a"}, {"site/index.html": b"b"}, ("www/other/index.html",))
        self.assertEqual(["changed site/index.html (bytes)"], lines)
        lines, notes = self.source({"site/a*b.html": b"a"}, {"site/a*b.html": b"b"}, ("www/aXb.html",))
        self.assertEqual((["changed site/a*b.html (bytes)"], []), (lines, notes))

    def test_source_with_admin_and_public_changes_fails_on_the_public_page(self) -> None:
        old = {"site/admin/a.html": b"1", "site/index.html": b"1"}
        new = {"site/admin/a.html": b"2", "site/index.html": b"2"}
        lines, _ = self.source(old, new, ("www/admin/a.html",))
        self.assertEqual(["changed site/index.html (bytes)"], lines)

    def test_the_hart_contract_lets_layout_outputs_differ_only_with_the_tables_file(self) -> None:
        self.contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        old = {"site/crew/maps/barn/index.html": b"1", "outputs/docs/ops/stations/barn.svg": b"1"}
        new = {"site/crew/maps/barn/index.html": b"2", "outputs/docs/ops/stations/barn.svg": b"2"}
        tables = "jmri/layouts/hart/output/tables.xml"
        lines, _ = self.diffed(old, new, (tables,))
        self.assertEqual([], lines)
        lines, _ = self.diffed(old, new, ("jmri/layouts/hart/data/other.json",))
        expected = [
            "changed outputs/docs/ops/stations/barn.svg (source)",
            "changed site/crew/maps/barn/index.html (source)",
        ]
        self.assertEqual(expected, lines)
        self.assertEqual("names", self.contract.kind_of("site/crew/maps/barn/photo.png").name)
        self.assertIn(tables, self.contract.kind_of("site/search-index.json").source)

    def diffed(self, a: dict[str, bytes], b: dict[str, bytes], changed: tuple[str, ...]) -> tuple[list[str], list[str]]:
        # why: compares with self.contract and the PR's diff, as snapshot_golden.golden does
        for side in (self.a, self.b):
            shutil.rmtree(side, ignore_errors=True)
            side.mkdir()
        write(self.a, a)
        write(self.b, b)
        notes: list[str] = []
        return S.compare(self.a, self.b, notes, self.contract, GC.Explain(None, GC.Counts(()), changed)), notes

    def test_source_fails_an_admin_change_from_a_file_outside_www_admin(self) -> None:
        old, new = {"site/admin/a.html": b"<head>1"}, {"site/admin/a.html": b"<head>2"}
        lines, _ = self.source(old, new, ("www/scripts/portal_head.py",))
        self.assertEqual(["changed site/admin/a.html (source)"], lines)
        lines, _ = self.source({}, {"site/admin/b.html": b"x"}, ("www/scripts/portal_head.py",))
        self.assertEqual(["added site/admin/b.html"], lines)

    def test_source_leaves_site_remote_as_bytes(self) -> None:
        old, new = {"site/remote/a.html": b"1"}, {"site/remote/a.html": b"2"}
        lines, _ = self.source(old, new, ("www/admin/a.html",))
        self.assertEqual(["changed site/remote/a.html (bytes)"], lines)

    def test_source_without_diff_data_compares_bytes(self) -> None:
        self.contract = S.Contract(kinds=(S.Kind("source", ("site/admin/**",), source=("www/admin/**",)),))
        lines, _ = self.compare({"site/admin/a.html": b"1"}, {"site/admin/a.html": b"2"})
        self.assertEqual(["changed site/admin/a.html (source)"], lines)
        with (
            mock.patch.object(S, "default_contract", return_value=self.contract),
            redirect_stdout(io.StringIO()) as out,
        ):
            self.assertEqual(1, S.main(["compare", str(self.a), str(self.b)]))
        self.assertIn("changed site/admin/a.html (source)", out.getvalue())

    def test_the_hart_contract_has_the_admin_source_kind_before_names(self) -> None:
        contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        kind = contract.kind_of("site/admin/logo.png")
        self.assertEqual(("source", ("www/admin/**", "www/admin-feed/**")), (kind.name, kind.source))
        self.assertEqual("names", contract.kind_of("site/remote/logo.png").name)

    def test_a_source_kind_without_source_globs_is_refused(self) -> None:
        bad = self.tmp / "golden.toml"
        bad.write_text('[[kind]]\nname = "source"\npaths = ["site/admin/**"]\n', encoding="utf-8")
        with self.assertRaisesRegex(S.SnapshotError, "a source kind names its source globs"):
            S.read_contract(bad)

    def test_an_unknown_kind_is_refused(self) -> None:
        bad = self.tmp / "golden.toml"
        bad.write_text('[[kind]]\nname = "fuzzy"\npaths = ["*"]\n', encoding="utf-8")
        with self.assertRaisesRegex(S.SnapshotError, "name must be one of"):
            S.read_contract(bad)


class CacheTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        write(self.repo, {"src.txt": b"one\n"})
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.engine = self.tmp / "engine.py"
        self.engine.write_text("v1\n")
        step = S.BuildStep("copy", ("sh", "-c", "cp src.txt out.txt"), outputs=("out.txt",))
        self.build = S.Build((step,), outputs=lambda copy: [])
        self.cache = self.tmp / "cache"

    def golden(self) -> tuple[list[str], list[str]]:
        return G.golden(self.repo, self.base, G.Gate(self.cache, S.Contract(), (self.engine,), self.build))

    def test_the_key_is_the_commit_and_the_engine(self) -> None:
        key = G.cache_key("c" * 40, (self.engine,))
        self.assertEqual(key, G.cache_key("c" * 40, (self.engine,)))
        self.assertTrue(key.startswith("c" * 40 + "-"))
        self.assertNotEqual(key, G.cache_key("d" * 40, (self.engine,)))
        self.engine.write_text("v2\n")
        self.assertNotEqual(key, G.cache_key("c" * 40, (self.engine,)))

    def test_the_base_is_built_once_and_reused(self) -> None:
        lines, notes = self.golden()
        self.assertEqual([], lines)
        self.assertRegex(notes[0], r"^base \w+: built in \d+ s$")
        with mock.patch.object(S, "snapshot", side_effect=AssertionError("built again")):
            lines, notes = self.golden()
        self.assertEqual(([], "reused"), (lines, notes[0].split(": ")[1]))

    def test_a_planted_difference_names_the_file_and_kind(self) -> None:
        write(self.repo, {"src.txt": b"two\n"})
        git(self.repo, "commit", "-q", "-am", "head")
        lines, _ = self.golden()
        self.assertEqual(["changed outputs/out.txt (bytes)"], lines)

    def test_an_entry_with_a_failed_step_is_built_again(self) -> None:
        failing = S.Build((S.BuildStep("bad", ("false",)),), outputs=lambda copy: [])
        G.golden(self.repo, self.base, G.Gate(self.cache, S.Contract(), (self.engine,), failing))
        _, notes = self.golden()
        self.assertIn("built in", notes[0])

    def test_prune_keeps_the_entries_in_use_and_the_newest(self) -> None:
        self.cache.mkdir()
        made = []
        for i in range(5):
            (self.cache / f"e{i}").mkdir()
            os.utime(self.cache / f"e{i}", (1000 + i, 1000 + i))
            made.append(self.cache / f"e{i}")
        (self.cache / ".building").mkdir()
        G.prune(self.cache, 3, (made[0],))
        self.assertEqual([".building", "e0", "e3", "e4"], sorted(p.name for p in self.cache.iterdir()))

    def test_an_interrupted_build_leaves_no_work_folder(self) -> None:
        def half_built(source: Path, dest: Path, *rest: Any) -> None:
            (dest / "outputs").mkdir(parents=True)
            raise KeyboardInterrupt

        with mock.patch.object(S, "snapshot", side_effect=half_built), self.assertRaises(KeyboardInterrupt):
            self.golden()
        self.assertEqual([], list(self.cache.iterdir()))

    def test_prune_removes_work_folders_of_ended_runs_and_old_ones(self) -> None:
        self.cache.mkdir()
        live = self.cache / f".k.{os.getpid()}"
        ended = self.cache / ".k.999999999"
        old = self.cache / ".building"
        for folder in (live, ended, old):
            folder.mkdir()
        os.utime(old, (1000, 1000))
        G.prune(self.cache, 3, ())
        self.assertEqual([live.name], [p.name for p in self.cache.iterdir()])

    def test_an_empty_submodule_is_read_from_the_main_checkout(self) -> None:
        main = self.tmp / "main"
        (main / "external/sub").mkdir(parents=True)
        git(main / "external/sub", "init", "-q")
        (self.repo / "external/sub").mkdir(parents=True)
        with mock.patch.object(S, "main_checkout", return_value=main):
            found = S.submodule_source(self.repo, "external/sub")
        self.assertEqual((main / "external/sub/.git").resolve(), found)
        self.assertIsNone(S.submodule_source(self.repo, "external/none"))

    def test_a_base_without_the_contract_is_skipped(self) -> None:
        self.assertFalse(G.has_contract(self.repo, self.base))
        write(self.repo, {S.GOLDEN_TOML: b"[gate]\n"})
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "contract")
        self.assertTrue(G.has_contract(self.repo, "HEAD"))


class ReuseTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        write(self.repo, {"a/src.txt": b"one\n", "www/p.html": b"<p>\n", "lib/x.py": b"x\n", "wiki/w.md": b"w\n"})
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.engine = self.tmp / "engine.py"
        self.engine.write_text("v1\n")
        self.steps = (
            S.BuildStep("gen", ("sh", "-c", "mkdir -p out && cp a/src.txt out/a.txt"), inputs=("a/**",)),
            S.BuildStep("down", ("sh", "-c", "cp out/a.txt out/b.txt"), inputs=("out/a.txt",)),
            S.BuildStep(
                "site",
                ("sh", "-c", "mkdir -p {snapshot}/site && cp www/p.html {snapshot}/site/q.html"),
                keep="site",
                inputs=("www/**",),
            ),
        )
        self.contract = S.Contract()
        self.cache = self.tmp / "cache"

    def commit(self, files: dict[str, bytes]) -> None:
        write(self.repo, files)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "head")

    def golden(self, steps: tuple[S.BuildStep, ...] | None = None) -> tuple[list[str], dict[str, str]]:
        build = S.Build(steps or self.steps, outputs=lambda copy: [])
        lines, notes = G.golden(self.repo, self.base, G.Gate(self.cache, self.contract, (self.engine,), build))
        heads = dict(n.removeprefix("head ").split(": ", 1) for n in notes if n.startswith("head ") and ": " in n)
        return lines, heads

    def test_a_step_whose_inputs_are_untouched_is_reused_and_its_files_compared(self) -> None:
        self.commit({"www/p.html": b"<p>two\n"})
        lines, heads = self.golden()
        self.assertEqual((G.REUSED, G.REUSED), (heads["gen"], heads["down"]))
        self.assertRegex(heads["site"], r"^built \d+ s$")
        self.assertEqual(["changed site/q.html (bytes)"], lines)  # why: not site/p.html, which www/p.html covers
        head = next(p for p in self.cache.iterdir() if p.name.startswith(git(self.repo, "rev-parse", "HEAD^{tree}")))
        shot = S.read_manifest(head / S.MANIFEST_NAME)
        self.assertIn("outputs/out/a.txt", shot.files)
        self.assertEqual("one\n", (head / "outputs/out/a.txt").read_text())

    def test_a_changed_input_builds_the_step_and_what_reads_its_output(self) -> None:
        self.commit({"a/src.txt": b"two\n"})
        lines, heads = self.golden()
        self.assertRegex(heads["gen"], r"^built \d+ s$")
        self.assertRegex(heads["down"], r"^built \d+ s$")
        self.assertEqual(G.REUSED, heads["site"])
        self.assertEqual(["changed outputs/out/a.txt (bytes)", "changed outputs/out/b.txt (bytes)"], lines)

    def test_a_file_no_step_reads_builds_nothing(self) -> None:
        self.assertFalse(G.needs_build(("lib/x.py", "lib/tests/test_x.py"), self.steps, self.contract))
        self.assertTrue(G.needs_build((S.PARKED[0] + "/x.xml",), self.steps, self.contract))
        self.commit({"lib/x.py": b"y\n", "www/p.html": b"<p>two\n"})
        _, heads = self.golden()
        self.assertEqual(G.REUSED, heads["gen"])

    def test_a_step_with_no_inputs_is_always_built(self) -> None:
        free = S.BuildStep("free", ("sh", "-c", "echo x > free.txt"), outputs=("free.txt",))
        self.commit({"www/p.html": b"<p>two\n"})
        _, heads = self.golden((*self.steps, free))
        self.assertRegex(heads["free"], r"^built \d+ s$")
        self.assertTrue(G.needs_build(("wiki/w.md",), (*self.steps, free), self.contract))

    def test_wiki_or_docs_only_skips_and_www_only_builds_the_site_alone(self) -> None:
        for changed in (("wiki/w.md",), ("docs/a.md", "wiki/w.md"), ("lib/tests/test_x.py",)):
            self.assertFalse(G.needs_build(changed, self.steps, self.contract), changed)
        self.assertTrue(G.needs_build(("www/p.html",), self.steps, self.contract))
        self.commit({"www/p.html": b"<p>two\n"})
        _, heads = self.golden()
        self.assertEqual(["site"], [s.name for s in self.steps if heads[s.name] != G.REUSED])

    def test_the_gate_skips_when_no_step_reads_the_change(self) -> None:
        self.commit({"wiki/w.md": b"x\n"})
        with (
            mock.patch.object(S, "ROOT", self.repo),
            mock.patch.object(S, "default_contract", return_value=self.contract),
            mock.patch.object(S, "contract_build", return_value=S.Build(self.steps)),
            mock.patch.object(G, "has_contract", return_value=True),
            mock.patch.object(G, "golden", side_effect=AssertionError("built")),
            mock.patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            self.assertEqual(0, G.main(["--base", self.base]))
        self.assertEqual(G.SKIPPED + "\n", out.getvalue())

    def test_the_hart_contract_gives_every_step_inputs(self) -> None:
        contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        steps = S.contract_build(contract).steps
        self.assertEqual([], [s.name for s in steps if not s.inputs])
        self.assertFalse(G.needs_build(("wiki/projects/repo-trim.md",), steps, contract))
        self.assertEqual(["site"], [s.name for s in steps if G.covers(s.inputs, "www/index.html")])
        self.assertNotIn("panels", [s.name for s in steps])
        self.assertNotIn("panels", dict(contract.inputs))

    def test_the_compared_outputs_hold_no_panels_output_and_keep_parked_ctc(self) -> None:
        with (
            mock.patch.object(S, "publication_outputs", return_value=[]),
            mock.patch.object(S, "site_view_outputs", return_value=[]),
        ):
            self.assertEqual(list(S.PARKED), S.output_paths(ROOT))

    def test_a_reused_file_under_a_linked_folder_is_built_not_written_through_the_link(self) -> None:
        base, copy, outside = self.tmp / "base", self.tmp / "copy", self.tmp / "checkout"
        write(base, {"outputs/media/a.txt": b"new\n"})
        write(outside, {"a.txt": b"original\n"})
        copy.mkdir()
        (copy / "media").symlink_to(outside)
        sha = S.file_digest(base / "outputs/media/a.txt")
        shot = S.Snapshot(
            "c",
            files={"outputs/media/a.txt": sha},
            steps=[S.StepResult("gen", "ok", 0)],
            owned={"gen": {"media/a.txt": sha[1]}},
        )
        reuse = G.Reuse(base, shot, ("www/p.html",), self.steps, self.contract)
        self.assertIsNone(reuse(self.steps[0], copy, self.tmp / "dest", {}))
        self.assertEqual("original\n", (outside / "a.txt").read_text())

    def test_inputs_for_a_step_that_does_not_exist_are_refused(self) -> None:
        with self.assertRaisesRegex(S.SnapshotError, "no build step is named nosuch"):
            S.contract_build(S.Contract(inputs=(("nosuch", ("a/**",)),)))

    def test_prune_keeps_ten(self) -> None:
        self.assertEqual(10, S.CACHE_KEEP)
        self.cache.mkdir()
        for i in range(12):
            (self.cache / f"e{i:02}").mkdir()
            os.utime(self.cache / f"e{i:02}", (1000 + i, 1000 + i))
        G.prune(self.cache, S.CACHE_KEEP, ())
        self.assertEqual([f"e{i:02}" for i in range(2, 12)], sorted(p.name for p in self.cache.iterdir()))


class IsolatedTest(unittest.TestCase):
    # why: a modified isolated file is checked on its own and the step is reused; anything else builds the step

    # why: the site stand-in copies www/ as is, writes site/gen.txt from www/data.txt, and fails on a LEAK line, as the
    # why: real site build does on a leak; the check (isolated_argv) fails on the same word, for the files it is given
    BUILD = (
        "if grep -rq LEAK www; then echo leak >&2; exit 1; fi; "
        "mkdir -p {snapshot}/site && cp -r www/. {snapshot}/site/ && wc -c < www/data.txt > {snapshot}/site/gen.txt"
    )
    CHECK = 'for f in "$@"; do if grep -q LEAK "$f"; then echo "leak in $f" >&2; exit 1; fi; done'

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
            {"www/p.html": b"<p>\n", "www/admin/a.html": b"<a>\n", "www/admin/b.js": b"b\n", "www/data.txt": b"12\n"},
        )
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-q", "-m", "base")
        self.base = git(self.repo, "rev-parse", "HEAD")
        self.engine = self.tmp / "engine.py"
        self.engine.write_text("v1\n")
        self.step = S.BuildStep(
            "site",
            ("sh", "-c", self.BUILD),
            keep="site",
            inputs=("www/**",),
            isolated=("www/admin/**",),
            isolated_argv=("sh", "-c", self.CHECK, "sh"),
        )
        self.cache = self.tmp / "cache"

    def commit(self, files: dict[str, bytes], remove: tuple[str, ...] = ()) -> None:
        write(self.repo, files)
        for rel in remove:
            (self.repo / rel).unlink()
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head")

    def golden(self, step: S.BuildStep | None = None) -> tuple[list[str], list[str]]:
        build = S.Build((step or self.step,), outputs=lambda copy: [])
        gate = G.Gate(self.cache, S.Contract(), (self.engine,), build)
        return G.golden(self.repo, self.base, gate)

    def head_entry(self) -> Path | None:
        tree = git(self.repo, "rev-parse", "HEAD^{tree}")
        return next((p for p in sorted(self.cache.iterdir()) if p.name.startswith(tree)), None)

    def test_a_modified_admin_file_reuses_the_site_and_names_the_check(self) -> None:
        self.commit({"www/admin/a.html": b"<a>two\n"})
        lines, notes = self.golden()
        self.assertEqual([], lines)
        self.assertIn(f"head site: {G.REUSED}", notes)
        entry = self.head_entry()
        self.assertTrue(entry is not None and entry.name.endswith(G.ISOLATED))  # why: kept apart, never a base
        self.assertFalse(G.all_ok(G.entry(self.repo, "HEAD", self.cache, (self.engine,))))

    def test_a_leak_in_a_modified_admin_file_is_caught_by_the_check_and_then_the_build(self) -> None:
        self.commit({"www/admin/a.html": b"LEAK\n"})
        lines, notes = self.golden()
        self.assertTrue(any(n.startswith("head site: built") for n in notes), notes)
        head = self.head_entry()
        self.assertIsNotNone(head)
        status = {s.name: s.status for s in S.read_manifest(head / S.MANIFEST_NAME).steps}
        self.assertEqual("failed", status["site"])  # why: the full build's own failure, as without isolation
        self.assertEqual(0, len(list(self.cache.glob(f"*{G.ISOLATED}"))))

    def test_a_changed_generated_input_builds_and_the_compare_catches_the_output(self) -> None:
        self.commit({"www/data.txt": b"1234567890\n"})
        lines, notes = self.golden()
        self.assertEqual(["changed site/gen.txt (bytes)"], lines)  # why: www/gen.txt is not in the diff
        self.assertTrue(any(n.startswith("head site: built") for n in notes), notes)

    def test_an_admin_edit_with_any_other_input_builds_the_whole_step(self) -> None:
        self.commit({"www/admin/a.html": b"<a>two\n", "www/p.html": b"<p>two\n"})
        lines, notes = self.golden()
        self.assertEqual([], lines)  # why: the diff touches www/p.html and www/admin/a.html, so both copies may differ
        self.assertTrue(any(n.startswith("head site: built") for n in notes), notes)

    def test_an_added_or_deleted_admin_file_builds_the_step(self) -> None:
        self.commit({"www/admin/new.html": b"<n>\n"})
        self.assertTrue(any(n.startswith("head site: built") for n in self.golden()[1]))
        shutil.rmtree(self.cache)
        git(self.repo, "reset", "-q", "--hard", self.base)
        self.commit({}, remove=("www/admin/b.js",))
        self.assertTrue(any(n.startswith("head site: built") for n in self.golden()[1]))

    # why: the check is given the base's copy of each page under {snapshot}/base; the real one compares noindex state
    MOVED = (
        'd=$1; shift; for f in "$@"; do [ "$(grep -c NOINDEX "$f")" = "$(grep -c NOINDEX "$d/$f" 2>/dev/null)" ] '
        '|| { echo "moved $f" >&2; exit 1; }; done'
    )

    def moved_step(self) -> S.BuildStep:
        return dataclasses.replace(self.step, isolated_argv=("sh", "-c", self.MOVED, "sh", "{snapshot}/base"))

    def test_a_modified_admin_page_whose_noindex_state_moves_builds_the_step(self) -> None:
        self.commit({"www/admin/a.html": b"<a>NOINDEX\n"})
        lines, notes = self.golden(self.moved_step())
        self.assertTrue(any(n.startswith("head site: built") for n in notes), notes)

    def test_a_modified_admin_page_with_the_same_noindex_state_is_still_reused(self) -> None:
        self.commit({"www/admin/a.html": b"<a>two\n"})
        self.assertIn(f"head site: {G.REUSED}", self.golden(self.moved_step())[1])

    def test_a_failing_check_builds_the_step_instead_of_reusing_it(self) -> None:
        bad = dataclasses.replace(self.step, isolated_argv=("sh", "-c", "exit 1", "sh"))
        self.commit({"www/admin/a.html": b"<a>two\n"})
        self.assertTrue(any(n.startswith("head site: built") for n in self.golden(bad)[1]))

    def test_a_base_built_from_an_ancestor_does_not_isolate_anything(self) -> None:
        reuse = G.Reuse(self.tmp, S.Snapshot(commit=""), ("www/admin/a.html",), (self.step,), S.Contract())
        self.assertEqual((), reuse.isolated(self.step))  # why: no modified paths given, as from_ancestor builds it
        reuse = G.Reuse(
            self.tmp, S.Snapshot(commit=""), ("www/admin/a.html", "www/p.html"), (self.step,), S.Contract(),
            frozenset({"www/admin/a.html"}),
        )  # fmt: skip
        self.assertEqual(("www/admin/a.html",), reuse.isolated(self.step))

    def test_isolated_and_its_check_go_together_and_the_hart_contract_declares_them(self) -> None:
        bad = self.tmp / "g.toml"
        bad.write_text('[[step]]\nname = "s"\nargv = ["x"]\ninputs = ["a"]\nisolated = ["a"]\n')
        with self.assertRaises(S.SnapshotError):
            S.read_contract(bad)
        site = next(s for s in S.default_contract().steps if s.name == "site")
        self.assertEqual(("www/admin/**", "www/admin-feed/**"), site.isolated)
        self.assertEqual("--pages", site.isolated_argv[-1])
        self.assertTrue(G.covers(site.inputs, "www/admin/x") and G.covers(site.inputs, "www/admin-feed/x"))


class StepRowsTest(unittest.TestCase):
    # why: lane T6a of wiki/projects/timings.md; a golden row per project step built, none for a reused or skipped one
    def test_a_row_per_step_built_with_its_seconds_result_and_host(self) -> None:
        shot = S.Snapshot(
            "c" * 40,
            steps=[
                S.StepResult("outputs", "failed", why="no list"),
                S.StepResult("site-data", "ok", 0, 41.6),
                S.StepResult("site", "ok", 0, 0.0, why=G.REUSED),
                S.StepResult("wiring-deck", "skipped", why="no plugin"),
                S.StepResult("card-template", "failed", 1, 3.2),
            ],
        )
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"HART_TIMINGS_HOST": "mac"}):
            os.environ.pop(G.run_progress.RUN_ENV, None)
            log = Path(tmp) / "timings.tsv"
            G.record_steps(shot, log)
            rows = [r.split("\t") for r in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            [["golden", "site-data", "42", "ok", "built"], ["golden", "card-template", "3", "failed", "built"]],
            [r[1:6] for r in rows],
        )
        self.assertEqual(["commit=cccccccccccc", "host=mac"], rows[0][10].split())


class ReadyGateTest(unittest.TestCase):
    def changed(self, *paths: str) -> Any:
        # why: default_golden reads the real HART contract; the diff and the base's golden.toml are planted
        return mock.patch.multiple(
            G, has_contract=mock.Mock(return_value=True), changed_files=mock.Mock(return_value=paths)
        )

    def test_a_trim_pr_that_differs_stops_make_ready_naming_file_and_kind(self) -> None:
        done = subprocess.CompletedProcess([], 1, "changed outputs/www/data/x.json (bytes)\n", "")
        with (
            mock.patch.object(ready_tools, "load", return_value=G),
            self.changed("jmri/x"),
            mock.patch.object(ready_tools.subprocess, "run", return_value=done) as run,
        ):
            with self.assertRaisesRegex(ready_tools.ReadyError, r"changed outputs/www/data/x.json \(bytes\)"):
                ready_tools.default_golden(ROOT, "b" * 40, lambda _l: None)
        self.assertEqual([*ready_tools.GOLDEN_GATE, "b" * 40], run.call_args.args[0])

    def test_a_pr_no_build_reads_takes_no_heavy_slot_and_says_the_prefix_once(self) -> None:
        said: list[str] = []
        with (
            mock.patch.object(ready_tools, "load", return_value=G),
            self.changed("wiki/projects/repo-trim.md"),
            mock.patch.object(ready_tools.subprocess, "run", side_effect=AssertionError("took the heavy slot")),
        ):
            ready_tools.default_golden(ROOT, "b" * 40, said.append)
        self.assertEqual([G.SKIPPED], said)
        self.assertEqual(1, said[0].count("golden contract:"))

    def test_a_base_without_the_contract_takes_no_heavy_slot(self) -> None:
        said: list[str] = []
        with (
            mock.patch.object(ready_tools, "load", return_value=G),
            self.changed("jmri/x"),
            mock.patch.object(G, "has_contract", return_value=False),
            mock.patch.object(ready_tools.subprocess, "run", side_effect=AssertionError("took the heavy slot")),
        ):
            ready_tools.default_golden(ROOT, "b" * 40, said.append)
        self.assertEqual(
            [f"golden contract: skipped, the base {'b' * 12} has no {S.GOLDEN_TOML} (the PR that adds it)"], said
        )

    def test_the_gate_line_has_one_prefix(self) -> None:
        said: list[str] = []
        text = "base bbbbbbbbbbbb: reused\nhead cccccccccccc: built\ngolden contract: the outputs equal the base's"
        done = subprocess.CompletedProcess([], 0, text + "\n", "")
        with (
            mock.patch.object(ready_tools, "load", return_value=G),
            self.changed("jmri/x"),
            mock.patch.object(ready_tools.subprocess, "run", return_value=done),
        ):
            ready_tools.default_golden(ROOT, "b" * 40, said.append)
        self.assertEqual([text], said)
        self.assertEqual(1, said[0].count("golden contract:"))

    def test_a_failed_skip_test_runs_the_gate(self) -> None:
        done = subprocess.CompletedProcess([], 0, "golden contract: the outputs equal the base's\n", "")
        with (
            mock.patch.object(ready_tools, "load", return_value=G),
            self.changed("jmri/x"),
            mock.patch.object(G, "has_contract", side_effect=S.SnapshotError("no such commit")),
            mock.patch.object(ready_tools.subprocess, "run", return_value=done) as run,
        ):
            ready_tools.default_golden(ROOT, "b" * 40, lambda _l: None)
        self.assertEqual([*ready_tools.GOLDEN_GATE, "b" * 40], run.call_args.args[0])

    def test_a_pr_changing_only_factory_agent_skips_the_gate_without_a_heavy_slot(self) -> None:
        said: list[str] = []
        with (
            mock.patch.object(ready_tools, "load", return_value=G),
            self.changed("factory/agent/x.py"),
            mock.patch.object(ready_tools.subprocess, "run", side_effect=AssertionError("ran")),
        ):
            ready_tools.default_golden(ROOT, "b" * 40, said.append)
        self.assertEqual([G.SKIPPED], said)

    def test_a_pr_changing_jmri_x_runs_the_gate_whatever_its_project(self) -> None:
        done = subprocess.CompletedProcess([], 0, "golden contract: the outputs equal the base's\n", "")
        with (
            mock.patch.object(ready_tools, "load", return_value=G),
            self.changed("jmri/x"),
            mock.patch.object(ready_tools.subprocess, "run", return_value=done) as run,
        ):
            ready_tools.default_golden(ROOT, "b" * 40, lambda _l: None)
        self.assertEqual([*ready_tools.GOLDEN_GATE, "b" * 40], run.call_args.args[0])


class ReadyShipTest(ReadyCase):
    def test_make_ready_stops_before_the_push_on_a_difference(self) -> None:
        def planted(repo: Path, base: str, say: Any) -> None:
            raise R.ReadyError("golden contract: changed outputs/out.txt (bytes)")

        self.change()
        with self.assertRaisesRegex(R.ReadyError, r"changed outputs/out.txt \(bytes\)"):
            self.ship(golden=planted)
        self.assertEqual("", git(self.wt, "ls-remote", "--heads", "origin", "agent/claude/topic"))

    def test_make_ready_gives_the_gate_the_merge_base(self) -> None:
        seen: list[str] = []
        self.change()
        self.ship(golden=lambda r, b, s: seen.append(b))
        self.assertEqual(git(self.main, "rev-parse", "origin/main"), seen[0])


if __name__ == "__main__":
    unittest.main()
