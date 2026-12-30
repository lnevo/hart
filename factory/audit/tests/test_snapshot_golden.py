"""The golden contract: comparator kinds, the cache and the gate, Lane G0 of wiki/projects/repo-trim.md."""

from __future__ import annotations

import dataclasses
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
import agents_facts  # noqa: E402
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

    def commit(self, files: dict[str, bytes], remove: tuple[str, ...] = ()) -> None:
        write(self.repo, files)
        for rel in remove:
            (self.repo / rel).unlink()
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

    def diffed(self, a: dict[str, bytes], b: dict[str, bytes], changed: tuple[str, ...]) -> tuple[list[str], list[str]]:
        # why: compares with self.contract and the PR's diff, as snapshot_golden.golden does
        for side in (self.a, self.b):
            shutil.rmtree(side, ignore_errors=True)
            side.mkdir()
        write(self.a, a)
        write(self.b, b)
        notes: list[str] = []
        return S.compare(self.a, self.b, notes, self.contract, GC.Explain(None, GC.Counts(()), changed)), notes


class KindsTest(ContractCase):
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

    def test_the_hart_contract_uses_le_structure_for_the_le_panel(self) -> None:
        contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        kind = contract.kind_of("outputs/jmri/layouts/hart/output/tables.xml")
        self.assertEqual(("structure", "jmri/build/schematic/le_structure.py"), (kind.name, kind.module))
        mod = S.load_module(kind.module)
        self.assertEqual(str(ROOT / kind.module), mod.__file__)
        self.assertEqual("names", contract.kind_of("site/photos/a/b.jpg").name)
        self.assertEqual("zip", contract.kind_of("outputs/docs/wiring/Other.pptx").name)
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

    def test_the_hart_contract_lets_the_drawings_differ_with_the_tables_file_or_a_plan_graph(self) -> None:
        self.contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        layout = "jmri/layouts/hart/"
        tables = layout + "output/tables.xml"
        graphs = (layout + "data/schematic/inputs/lower.json", layout + "data/schematic/inputs/main.json")
        drawings = (
            "outputs/docs/ops/schematic-system-draft.pdf",
            "outputs/docs/ops/schematic-system-draft.svg",
            "outputs/docs/ops/stations/barn.svg",
            "site/crew/maps/generated-sheets/barn.svg",
            "site/crew/maps/index.html",
            "site/crew/maps/schematic/system-schematic.svg",
            "site/docs/index.html",
        )
        # why: outputs that a graph does not free; the tables file frees all but the schematic's note
        others = (
            "outputs/docs/ops/schematic-system-draft.md",
            "outputs/www/data/layout-index.json",
            "outputs/www/data/tables-browser.json",
            "outputs/www/data/wiring-inventory.json",
            "site/behind/tables-file.html",
            "site/behind/wiring.html",
            "site/crew/maps/archive/index.html",
            "site/crew/maps/barn/index.html",
            "site/data/crew.json",
            "site/data/publications.json",
            "site/layout/index.html",
            "site/roster/index.html",
        )
        # why: files the drawings also read, or that sit beside the graphs, and do not free them
        guarded = (
            layout + "data/schematic/inputs/parts.json",
            layout + "data/schematic/plan_overrides.json",
            layout + "data/schematic/preferences.json",
            layout + "data/devices_field.csv",
            layout + "data/devices_generated.csv",
            "jmri/build/schematic/publish_draft.py",
        )
        old, new = ({p: text for p in (*drawings, *others)} for text in (b"1", b"2"))
        note = "changed outputs/docs/ops/schematic-system-draft.md (source)"
        self.assertEqual([note], self.diffed(old, new, (tables,))[0])
        for graph in graphs:
            lines, notes = self.diffed(old, new, (graph,))
            self.assertEqual([f"changed {p} (source)" for p in others], lines, graph)
            self.assertEqual([f"the PR changes {graph}: {p} (source)" for p in drawings], notes)
        for other in guarded:
            lines, _ = self.diffed(old, new, (other,))
            self.assertEqual([f"changed {p} (source)" for p in sorted((*drawings, *others))], lines, other)

    def test_the_hart_contract_ties_the_mast_outputs_each_to_its_one_source(self) -> None:
        self.contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        layout = "jmri/layouts/hart/"
        tables, snapshot = layout + "output/tables.xml", layout + "data/schematic/sml_resolved.json"
        readme = "docs/wiring/README.md"
        tied = {
            tables: (
                "outputs/www/data/tables-browser.json",
                "outputs/www/data/wiring-inventory.json",
                "site/behind/wiring.html",
                "site/data/tables-browser.json",
                "site/data/wiring-inventory.json",
                "site/docs/index.html",
                "site/roster/index.html",
            ),
            "www/data/publications.json": ("site/docs/index.html",),
            "www/scripts/share-cards.json": ("site/build/track-plan.html",),
            "docs/ops/SCHEMATIC_SPEC.md": ("outputs/docs/ops/SCHEMATIC_SPEC.md",),
            "docs/ops/schematic-system-draft.md": ("outputs/docs/ops/schematic-system-draft.md",),
            "docs/ops/session4/facts.py": ("outputs/docs/ops/session4/out/cp-signs-A-plate.svg",),
            snapshot: (
                "outputs/www/data/lcos-sheets.json",
                "site/data/lcos-sheets.json",
                "site/library/lcos-differences.html",
                "site/library/lcos-sheets.html",
            ),
            readme: ("outputs/docs/wiring/Wiring_Schematic.pptx",),
            "docs/wiring/scripts/lcos_head_rules.py": (
                "outputs/www/data/lcos-sheets.json",
                "site/data/lcos-sheets.json",
                "site/library/lcos-sheets.html",
            ),
            "docs/wiring/scripts/lcos_head_ports.py": (
                "outputs/www/data/lcos-sheets.json",
                "site/data/lcos-sheets.json",
                "site/library/lcos-differences.html",
                "site/library/lcos-sheets.html",
            ),
            "docs/wiring/scripts/write_inventory.py": (
                "outputs/docs/wiring/Wiring_Schematic.pptx",
                "outputs/www/data/wiring-inventory.json",
                "site/behind/wiring.html",
                "site/data/wiring-inventory.json",
            ),
            layout + "data/schematic/lcos_nodes.csv": (
                "outputs/docs/wiring/Wiring_Schematic.pptx",
                "outputs/www/data/wiring-inventory.json",
                "site/behind/wiring.html",
                "site/data/wiring-inventory.json",
            ),
            "tools/hartlib/src/hartlib/layout/wiring.py": (
                "outputs/docs/wiring/lcos/lcos_signal_manager_config_plan.xlsx",
                "outputs/www/data/wiring-inventory.json",
                "site/data/wiring-inventory.json",
            ),
        }
        # why: files the builders also read, or that sit beside the sources, and do not free any of the outputs
        guarded = (
            layout + "data/schematic/masts.csv",
            layout + "data/devices_generated.csv",
            layout + "data/wiring.csv",
            layout + "output/signal_head_plan.csv",
            "docs/wiring/lcos-lower-plan.json",
            "docs/ops/README.md",
            "docs/ops/schematic-system-draft.svg",
            "www/data/gallery.json",
            "www/scripts/share_cards.py",
        )
        outputs = sorted({p for paths in tied.values() for p in paths})
        old, new = ({p: text for p in outputs} for text in (b"1", b"2"))
        for source in (*tied, *guarded):
            freed = tied.get(source, ())
            held = [f"changed {p} (source)" for p in outputs if p not in freed]
            notes = [f"the PR changes {source}: {p} (source)" for p in freed]
            self.assertEqual((held, notes), self.diffed(old, new, (source,)), source)

    def test_the_hart_contract_lets_the_rule_data_differ_only_with_the_rulings_files(self) -> None:
        self.contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        data = ("outputs/www/admin/data/rulings.json", "site/admin/data/rulings.json")
        old, new = ({p: text for p in data} for text in (b"1", b"2"))
        for source in ("wiki/rulings.toml", "archive/rulings-withdrawn.toml"):
            lines, notes = self.diffed(old, new, (source,))
            self.assertEqual(([], [f"the PR changes {source}: {p} (source)" for p in data]), (lines, notes))
        for source in ("factory/audit/check_rulings.py", "www/admin/site.css", ".claude/settings.json"):
            self.assertEqual([f"changed {p} (source)" for p in data], self.diffed(old, new, (source,))[0], source)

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


PAGE, INDEX = "site/behind/agents.html", "site/search-index.json"
COUNTED = (
    "wiki/rulings.toml",
    ".claude/agents/new.md",
    ".claude/skills/new/SKILL.md",
    ".claude/commands/done.md",
    ".claude/workflows/new.js",
    ".claude/settings.json",
    "factory/pipeline/checks.toml",
    "factory/ci/guards.sh",
)
OTHERS = [{"title": "A", "url": "a.html", "text": "one"}, {"title": "B", "url": "b.html", "text": "two"}]
# why: a page of the test's own, so rewording the live page breaks nothing; its counts reach its search record
AGENTS_PAGE = """<html><head><title>Agents</title></head><body><h1>Agents</h1>
<p><b>{{agents}}</b><span>named agents</span>, with {{workflows}} saved {{workflows?workflow|workflows}}</p>
<p>This railroad runs {{checks}} checks.</p>
<h2>Checks ({{checks}})</h2>
<p>This paragraph is long enough for the search record to hold it.</p>
</body></html>
"""


class CountsKindTest(ContractCase):
    def setUp(self) -> None:
        super().setUp()
        self.contract = S.read_contract(ROOT / S.GOLDEN_TOML)
        self.found = dict.fromkeys(agents_facts.counts(), 7) | {"workflows": 1}
        write(self.tmp / "root", {"www/behind/agents.html": AGENTS_PAGE.encode()})
        patched = mock.patch.object(hartlib.root, "REPO_ROOT", self.tmp / "root")
        patched.start()
        self.addCleanup(patched.stop)

    def site(self, page: str, records: list[dict[str, str]] | None = None, **found: int) -> dict[str, bytes]:
        # why: the committed page filled as the site build fills it, with a line the head stage adds, and its record
        page = GC.ap.fill(page, self.found | found).replace("<head>", "<head>\n<meta name=stage>")
        record = GC.si._index_record(GC.ap.PAGE_REL, page)
        rows = [OTHERS[0], record, OTHERS[1]] if records is None else [*records, record]
        index = json.dumps({"version": 1, "records": rows}, ensure_ascii=False, separators=(",", ":")) + "\n"
        return {PAGE: page.encode(), INDEX: index.encode()}

    def committed(self) -> str:
        return AGENTS_PAGE

    def check(self, new: dict[str, bytes], source: str = COUNTED[1]) -> tuple[list[str], list[str]]:
        return self.diffed(self.site(self.committed()), new, (source,))

    def test_a_changed_count_passes_with_each_counted_file_and_is_named(self) -> None:
        new = self.site(self.committed(), checks=8, workflows=2)
        for source in COUNTED:
            with self.subTest(source=source):
                note = f"the PR changes {source}: workflows 1 to 2, checks 7 to 8 in"
                self.assertEqual(([], [f"{note} {p} (counts)" for p in (PAGE, INDEX)]), self.check(new, source))

    def test_a_changed_count_without_a_counted_file_fails(self) -> None:
        new = self.site(self.committed(), checks=8)
        for source in ("factory/audit/check_rulings.py", "archive/rulings-withdrawn.toml", "www/admin/site.css"):
            self.assertEqual([f"changed {p} (counts)" for p in (PAGE, INDEX)], self.check(new, source)[0], source)

    def test_another_word_of_the_page_fails(self) -> None:
        for old, word in (("<meta name=stage>", "<meta name=other>"), ("named agents</span>", "named helpers</span>")):
            new = {p: b.replace(old.encode(), word.encode()) for p, b in self.site(self.committed(), checks=8).items()}
            lines, _ = self.check(new)
            self.assertEqual([PAGE, INDEX], [line.split()[1] for line in lines], word)
            self.assertTrue(all("behind/agents.html d" in line for line in lines), lines)

    def test_a_count_that_does_not_agree_with_itself_fails(self) -> None:
        for old, wrong in ((b"saved workflows<", b"saved workflow<"), (b"<h2>Checks (7)", b"<h2>Checks (9)")):
            new = self.site(self.committed(), workflows=2)
            self.assertIn(old, new[PAGE])
            lines, _ = self.check(new | {PAGE: new[PAGE].replace(old, wrong)})
            self.assertIn("does not give one count of each name", lines[0])

    def test_another_record_added_removed_or_reordered_fails(self) -> None:
        a, b = OTHERS
        old = self.site(self.committed(), [a, b])
        cases = {"changed": [a, b | {"text": "2"}], "added": [a, b, b], "removed": [a], "reordered": [b, a]}
        for how, records in cases.items():
            for checks in (7, 8):
                with self.subTest(how=how, checks=checks):
                    lines, _ = self.diffed(old, self.site(self.committed(), records, checks=checks), (COUNTED[2],))
                    said = "it differs outside the counts in the record of behind/agents.html"
                    self.assertEqual([f"changed {INDEX} (counts): {said}"], lines)

    def test_the_pages_own_record_must_be_the_one_the_page_gives(self) -> None:
        old, new = self.site(self.committed()), self.site(self.committed(), checks=8)
        for side in (old, new):
            side[INDEX] = side[INDEX].replace(b'"kind":"page"', b'"kind":"other"')
        lines, _ = self.diffed(old, new, (COUNTED[1],))
        self.assertEqual(1, len(lines))
        self.assertIn("it differs outside the counts in the record of behind/agents.html", lines[0])

    def test_a_page_that_cannot_be_read_fails(self) -> None:
        for data, said in ((b"\xff", "'utf-8' codec"), (b"", "behind/agents.html does not hold the committed line")):
            lines, _ = self.check(self.site(self.committed()) | {PAGE: data})
            self.assertEqual(1, len(lines))
            self.assertTrue(lines[0].startswith(f"changed {PAGE} (counts): {said}"), lines)

    def test_a_www_page_edit_still_lets_them_differ(self) -> None:
        new = {p: b + b" " for p, b in self.site(self.committed()).items()}
        self.assertEqual([], self.check(new, "www/behind/agents.html")[0])
        self.assertEqual([f"changed {PAGE} (counts)"], self.check(new, "www/index.html")[0])

    def test_only_a_counts_kind_names_counted_globs(self) -> None:
        bad = self.tmp / "golden.toml"
        for name, extra in (("counts", ""), ("source", 'counted = ["b"]\n')):
            bad.write_text(f'[[kind]]\nname = "{name}"\npaths = ["a"]\nsource = ["a"]\n{extra}', encoding="utf-8")
            with self.assertRaisesRegex(S.SnapshotError, "a counts kind, and only it, names its counted globs"):
                S.read_contract(bad)


class CacheTest(GoldenCase):
    def setUp(self) -> None:
        super().setUp()
        step = S.BuildStep("copy", ("sh", "-c", "cp src.txt out.txt"), outputs=("out.txt",))
        self.build = S.Build((step,), outputs=lambda copy: [])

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

    def test_a_step_with_no_inputs_is_always_built(self) -> None:
        free = S.BuildStep("free", ("sh", "-c", "echo x > free.txt"), outputs=("free.txt",))
        self.commit({"www/p.html": b"<p>two\n"})
        self.cache = self.tmp / "cache"  # why: the shared base build has no free step
        _, heads = self.golden((*self.steps, free))
        self.assertRegex(heads["free"], r"^built \d+ s$")
        self.assertTrue(G.needs_build(("wiki/w.md",), (*self.steps, free), self.contract))

    def test_a_change_no_step_reads_needs_no_build(self) -> None:
        for changed in (("wiki/w.md",), ("docs/a.md", "wiki/w.md"), ("lib/x.py", "lib/tests/test_x.py")):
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
    step = SITE_STEP

    def setUp(self) -> None:
        super().setUp()
        self.cache = self.tmp / "isolated"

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
