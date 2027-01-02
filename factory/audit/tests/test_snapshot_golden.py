"""The golden contract: comparator kinds, the cache and the gate, Lane G0 of archive/history/wiki/projects/repo-trim.md."""

from __future__ import annotations

import io
import os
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
from repo_template import shared  # noqa: E402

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


def new_repo(folder: Path) -> Path:
    repo = folder / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    return repo


# why: the site stand-in copies www/ as is, writes site/gen.txt from www/data.txt, and fails on a LEAK line, as the
# why: real site build does on a leak; the check (isolated_argv) fails on the same word, for the files it is given
SITE_BUILD = (
    "if grep -rq LEAK www; then echo leak >&2; exit 1; fi; "
    "mkdir -p {snapshot}/site && cp -r www/. {snapshot}/site/ && wc -c < www/data.txt > {snapshot}/site/gen.txt"
)
SITE_CHECK = 'for f in "$@"; do if grep -q LEAK "$f"; then echo "leak in $f" >&2; exit 1; fi; done'
SITE_STEP = S.BuildStep(
    "site",
    ("sh", "-c", SITE_BUILD),
    keep="site",
    inputs=("www/**",),
    isolated=("www/admin/**",),
    isolated_argv=("sh", "-c", SITE_CHECK, "sh"),
)
STEPS = (
    S.BuildStep("gen", ("sh", "-c", "mkdir -p out && cp a/src.txt out/a.txt"), inputs=("a/**",)),
    S.BuildStep("down", ("sh", "-c", "cp out/a.txt out/b.txt"), inputs=("out/a.txt",)),
    S.BuildStep(
        "site",
        ("sh", "-c", "mkdir -p {snapshot}/site && cp www/p.html {snapshot}/site/q.html"),
        keep="site",
        inputs=("www/**",),
    ),
)


def golden_repo(folder: Path) -> None:
    # why: one repo per run, with its base commit already built for both step lists, so a test builds only its head
    repo = new_repo(folder)
    www = {"www/p.html": b"<p>\n", "www/admin/a.html": b"<a>\n", "www/admin/b.js": b"b\n", "www/data.txt": b"12\n"}
    write(repo, {"src.txt": b"one\n", "a/src.txt": b"one\n", "lib/x.py": b"x\n", "wiki/w.md": b"w\n", **www})
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "base")
    base = git(repo, "rev-parse", "HEAD")
    (folder / "base.txt").write_text(base)
    (folder / "engine.py").write_text("v1\n")
    for name, steps in (("steps", STEPS), ("isolated", (SITE_STEP,))):
        with redirect_stdout(io.StringIO()):
            G.cached(repo, base, folder / name, S.Build(steps, outputs=lambda copy: []), (folder / "engine.py",))


class GoldenCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = shared(golden_repo).fresh()
        self.repo, self.engine = self.tmp / "repo", self.tmp / "engine.py"
        self.base = (self.tmp / "base.txt").read_text()
        self.cache = self.tmp / "cache"

    def commit(self, files: dict[str, bytes]) -> None:
        write(self.repo, files)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "head")


class ContractCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.a, self.b = self.tmp / "a", self.tmp / "b"
        module = self.tmp / "mods" / "fake_structure_g0.py"
        write(module.parent, {module.name: FAKE_STRUCTURE.encode()})
        self.contract = S.Contract(kinds=(S.Kind("structure", ("outputs/tables.xml",), module=str(module)),))

    def compare(self, a: dict[str, bytes], b: dict[str, bytes]) -> tuple[list[str], list[str]]:
        write(self.a, a)
        write(self.b, b)
        notes: list[str] = []
        return S.compare(self.a, self.b, notes, self.contract), notes


class KindsTest(ContractCase):
    def test_bytes_is_the_default_and_names_the_kind(self) -> None:
        lines, _ = self.compare({"site/x.html": b"a"}, {"site/x.html": b"b"})
        self.assertEqual(["changed site/x.html (bytes)"], lines)

    def test_structure_passes_a_moved_panel_and_fails_a_new_item(self) -> None:
        old = b'<t><panel name="P"><turnout x="1"/></panel><mast/></t>'
        moved = b'<t><panel name="P"><turnout x="9"/></panel><mast/></t>'
        lines, notes = self.compare({"outputs/tables.xml": old}, {"outputs/tables.xml": moved})
        self.assertEqual([], lines)
        self.assertIn("same panel structure (R21), the drawing moved outputs/tables.xml (structure)", notes)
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

    def test_an_unknown_kind_is_refused(self) -> None:
        bad = self.tmp / "golden.toml"
        bad.write_text('[[kind]]\nname = "fuzzy"\npaths = ["*"]\n', encoding="utf-8")
        with self.assertRaisesRegex(S.SnapshotError, "name must be one of"):
            S.read_contract(bad)


class CacheTest(GoldenCase):
    def setUp(self) -> None:
        super().setUp()
        step = S.BuildStep("copy", ("sh", "-c", "cp src.txt out.txt"), outputs=("out.txt",))
        self.build = S.Build((step,), outputs=lambda copy: [])

    def golden(self) -> tuple[list[str], list[str]]:
        return G.golden(self.repo, self.base, G.Gate(self.cache, S.Contract(), (self.engine,), self.build))[:2]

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

    def test_an_entry_with_a_failed_step_is_built_again(self) -> None:
        failing = S.Build((S.BuildStep("bad", ("false",)),), outputs=lambda copy: [])
        G.cached(self.repo, self.base, self.cache, failing, (self.engine,))
        self.assertIn("built in", G.cached(self.repo, self.base, self.cache, self.build, (self.engine,))[1])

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
        self.commit({S.GOLDEN_TOML: b"[gate]\n"})
        self.assertTrue(G.has_contract(self.repo, "HEAD"))


class ReuseTest(GoldenCase):
    steps = STEPS

    def setUp(self) -> None:
        super().setUp()
        self.contract = S.Contract()
        self.cache = self.tmp / "steps"

    def golden(self, steps: tuple[S.BuildStep, ...] | None = None) -> tuple[list[str], dict[str, str]]:
        build = S.Build(steps or self.steps, outputs=lambda copy: [])
        lines, notes, _ = G.golden(self.repo, self.base, G.Gate(self.cache, self.contract, (self.engine,), build))
        heads = dict(n.removeprefix("head ").split(": ", 1) for n in notes if n.startswith("head ") and ": " in n)
        return lines, heads

    def test_a_step_whose_inputs_are_untouched_is_reused_and_its_files_compared(self) -> None:
        self.commit({"www/p.html": b"<p>two\n"})
        lines, heads = self.golden()
        self.assertEqual((G.REUSED, G.REUSED), (heads["gen"], heads["down"]))
        self.assertRegex(heads["site"], r"^built \d+ s$")
        self.assertEqual(["changed site/q.html (bytes)"], lines)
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

    def test_a_step_with_no_inputs_is_always_built(self) -> None:
        free = S.BuildStep("free", ("sh", "-c", "echo x > free.txt"), outputs=("free.txt",))
        self.commit({"www/p.html": b"<p>two\n"})
        self.cache = self.tmp / "cache"  # why: the shared base build has no free step
        _, heads = self.golden((*self.steps, free))
        self.assertRegex(heads["free"], r"^built \d+ s$")
        self.assertTrue(G.needs_build(("wiki/w.md",), (*self.steps, free), self.contract))

    def test_a_change_no_step_reads_needs_no_build(self) -> None:
        tests = ("www/scripts/tests/test_p.py", "www/tests/data/p.html")  # why: under an input, and no build reads it
        for changed in (("wiki/w.md",), ("docs/a.md", "wiki/w.md"), ("lib/x.py", "lib/tests/test_x.py"), tests):
            self.assertFalse(G.needs_build(changed, self.steps, self.contract), changed)
        for changed in (("www/p.html",), (S.PARKED[0] + "/x.xml",)):
            self.assertTrue(G.needs_build(changed, self.steps, self.contract), changed)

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
        self.assertFalse(hasattr(contract, "fallback"))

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


class IsolatedTest(GoldenCase):
    # why: a modified isolated file is checked on its own and the step is reused; anything else builds the step
    def setUp(self) -> None:
        super().setUp()
        self.cache = self.tmp / "isolated"

    def golden(self) -> tuple[list[str], list[str]]:
        build = S.Build((SITE_STEP,), outputs=lambda copy: [])
        gate = G.Gate(self.cache, S.Contract(), (self.engine,), build)
        return G.golden(self.repo, self.base, gate)[:2]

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

    def test_an_admin_edit_with_any_other_input_builds_the_whole_step(self) -> None:
        self.commit({"www/admin/a.html": b"<a>two\n", "www/p.html": b"<p>two\n"})
        lines, notes = self.golden()
        self.assertEqual(["changed site/admin/a.html (bytes)", "changed site/p.html (bytes)"], lines)
        self.assertTrue(any(n.startswith("head site: built") for n in notes), notes)


class StepRowsTest(unittest.TestCase):
    # why: lane T6a of archive/history/wiki/projects/timings.md; a golden row per project step built, none for a reused or skipped one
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
            os.environ.pop(G.timing_rows.RUN_ENV, None)
            log = Path(tmp) / "timings.tsv"
            G.record_steps(shot, log)
            rows = [r.split("\t") for r in log.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            [["golden", "site-data", "42", "ok", "built"], ["golden", "card-template", "3", "failed", "built"]],
            [r[1:6] for r in rows],
        )
        self.assertEqual(["commit=cccccccccccc", "host=mac"], rows[0][10].split())


if __name__ == "__main__":
    unittest.main()
