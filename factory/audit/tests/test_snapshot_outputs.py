from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", "factory/audit/tests")
import snapshot_outputs as S  # noqa: E402
from test_snapshot_golden import git, new_repo, write  # noqa: E402

ROOT = hartlib.root.REPO_ROOT


class CompareTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a, self.b = Path(tmp.name, "a"), Path(tmp.name, "b")
        base = {"outputs/x/tables.xml": b"<tables/>\n", "outputs/y.json": b"{}\n", "package/pi/a.txt": b"a"}
        write(self.a, base)
        write(self.b, base)

    def run_main(self, *args: str) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = S.main(["compare", *args])
        return code, out.getvalue()

    def test_identical(self) -> None:
        self.assertEqual(S.compare(self.a, self.b), [])
        self.assertEqual(self.run_main(str(self.a), str(self.b))[0], 0)

    def test_changed_same_size(self) -> None:
        write(self.b, {"outputs/y.json": b"[]\n"})
        self.assertEqual(S.compare(self.a, self.b), ["changed outputs/y.json (bytes)"])
        code, out = self.run_main(str(self.a), str(self.b))
        self.assertEqual((code, out.strip()), (1, "changed outputs/y.json (bytes)"))

    def test_added_and_removed(self) -> None:
        write(self.b, {"outputs/new.csv": b"n\n"})
        (self.b / "package/pi/a.txt").unlink()
        self.assertEqual(S.compare(self.a, self.b), ["removed package/pi/a.txt", "added outputs/new.csv"])

    def test_logs_and_manifest_are_not_compared_as_files(self) -> None:
        write(self.b, {"logs/panels.log": b"took 12 s\n"})
        S.write_manifest(self.a / S.MANIFEST_NAME, S.Snapshot("aaa", steps=[S.StepResult("panels", "ok", 0, 10.0)]))
        S.write_manifest(self.b / S.MANIFEST_NAME, S.Snapshot("bbb", steps=[S.StepResult("panels", "ok", 0, 99.0)]))
        self.assertEqual(S.compare(self.a, self.b), [])

    def test_step_results_and_deleted_files_differ(self) -> None:
        S.write_manifest(self.a / S.MANIFEST_NAME, S.Snapshot("a", steps=[S.StepResult("panels", "ok", 0)]))
        S.write_manifest(
            self.b / S.MANIFEST_NAME,
            S.Snapshot("b", steps=[S.StepResult("panels", "failed", 1)], deleted=["docs/x.md"]),
        )
        self.assertEqual(
            S.compare(self.a, self.b),
            ["step panels: ok (exit 0) in A, failed (exit 1) in B", "deleted only in B docs/x.md"],
        )

    def test_a_manifest_against_a_folder(self) -> None:
        S.write_manifest(self.a / S.MANIFEST_NAME, S.Snapshot("a", files=S.load_side(self.a)[0].files))
        self.assertEqual(S.compare(self.a / S.MANIFEST_NAME, self.b), [])
        write(self.b, {"outputs/y.json": b"{ }\n"})
        self.assertEqual(S.compare(self.a / S.MANIFEST_NAME, self.b), ["changed outputs/y.json (bytes)"])

    def test_skipped_on_both_sides_is_a_difference(self) -> None:
        for side in (self.a, self.b):
            S.write_manifest(side / S.MANIFEST_NAME, S.Snapshot("c", steps=[S.StepResult("panels", "skipped")]))
        self.assertEqual(
            S.compare(self.a, self.b), ["step panels: skipped in both A and B, so neither holds what it builds"]
        )
        self.assertEqual(self.run_main(str(self.a), str(self.b))[0], 1)

    def test_caches_and_finder_files_are_not_compared(self) -> None:
        write(self.b, {"outputs/.DS_Store": b"f", "outputs/x/__pycache__/m.pyc": b"p", "outputs/y.pyc": b"q"})
        self.assertEqual(S.compare(self.a, self.b), [])

    def office(self, side: Path, name: str, when: tuple[int, int, int, int, int, int], body: bytes) -> None:
        path = side / "outputs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr(zipfile.ZipInfo("word/document.xml", date_time=when), body)
            z.writestr(zipfile.ZipInfo("[Content_Types].xml", date_time=when), b"types")

    def test_office_files_that_differ_only_in_zip_timestamps_are_the_same(self) -> None:
        a, b = self.a, self.b
        self.office(a, "crew.docx", (2026, 1, 1, 0, 0, 0), b"<w/>")
        self.office(b, "crew.docx", (2026, 12, 9, 10, 30, 0), b"<w/>")
        notes: list[str] = []
        self.assertEqual(S.compare(a, b, notes), [])
        self.assertEqual(notes, ["same content (zip timestamps differ) outputs/crew.docx (zip)"])
        code, out = self.run_main(str(a), str(b))
        self.assertEqual(code, 0)
        self.assertIn("same content (zip timestamps differ) outputs/crew.docx (zip)", out)

    def test_office_files_that_differ_in_a_member_are_changed(self) -> None:
        a, b = self.a, self.b
        self.office(a, "deck.pptx", (2026, 1, 1, 0, 0, 0), b"<p>one</p>")
        self.office(b, "deck.pptx", (2026, 1, 1, 0, 0, 0), b"<p>two</p>")
        self.assertEqual(S.compare(a, b), ["changed outputs/deck.pptx (zip)"])

    def core(self, side: Path, name: str, created: str, modified: str, title: str = "") -> None:
        path = side / "outputs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        ns = 'xmlns:dcterms="http://purl.org/dc/terms/" xsi:type="dcterms:W3CDTF"'
        xml = (
            f"<cp:coreProperties><dc:title>{title}</dc:title><dcterms:created {ns}>{created}</dcterms:created>"
            f"<dcterms:modified {ns}>{modified}</dcterms:modified></cp:coreProperties>"
        )
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("docProps/core.xml", xml.encode())
            z.writestr("xl/workbook.xml", b"<workbook/>")

    def test_office_files_that_differ_only_in_core_dates_are_the_same(self) -> None:
        self.core(self.a, "plan.xlsx", "2026-12-13T12:02:37Z", "2026-12-13T12:02:37Z")
        self.core(self.b, "plan.xlsx", "2000-01-01T00:00:00Z", "2026-12-13T12:02:39Z")
        notes: list[str] = []
        self.assertEqual(S.compare(self.a, self.b, notes), [])
        self.assertEqual(notes, ["same content (zip timestamps differ) outputs/plan.xlsx (zip)"])

    def test_other_core_properties_still_count(self) -> None:
        self.core(self.a, "plan.xlsx", "2000-01-01T00:00:00Z", "2000-01-01T00:00:00Z", title="one")
        self.core(self.b, "plan.xlsx", "2000-01-01T00:00:00Z", "2000-01-01T00:00:00Z", title="two")
        self.assertEqual(S.compare(self.a, self.b), ["changed outputs/plan.xlsx (zip)"])

    def test_zip_content_survives_the_manifest(self) -> None:
        a, b = self.a, self.b
        self.office(a, "sheet.xlsx", (2026, 1, 1, 0, 0, 0), b"x")
        self.office(b, "sheet.xlsx", (2026, 2, 2, 0, 0, 0), b"x")
        for side in (a, b):
            shot, _ = S.load_side(side)
            S.write_manifest(side / S.MANIFEST_NAME, shot)
        self.assertEqual(S.compare(a / S.MANIFEST_NAME, b / S.MANIFEST_NAME), [])

    def test_other_zips_still_compare_byte_for_byte(self) -> None:
        a, b = self.a, self.b
        for side, when in ((a, (2026, 1, 1, 0, 0, 0)), (b, (2026, 2, 2, 0, 0, 0))):
            self.office(side, "bundle.zip", when, b"x")
        self.assertEqual(S.compare(a, b), ["changed outputs/bundle.zip (bytes)"])

    def test_not_a_snapshot(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            self.assertEqual(S.main(["compare", str(self.a), str(self.a / "missing")]), 2)
        self.assertIn("neither a snapshot folder", out.getvalue())


class ManifestTest(unittest.TestCase):
    def test_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, S.MANIFEST_NAME)
            shot = S.Snapshot(
                commit="0" * 40,
                files={"outputs/a.xml": (3, "ab" * 32), "package/win/b": (0, "cd" * 32)},
                steps=[S.StepResult("panels", "ok", 0, 1.5), S.StepResult("package", "skipped", why="no plugin")],
                deleted=["docs/gone.md"],
                uncommitted=2,
            )
            S.write_manifest(path, shot)
            self.assertEqual(S.read_manifest(path), shot)


class SnapshotTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = new_repo(self.tmp)
        write(self.repo, {"out/a.txt": b"old\n", "src/in.txt": b"in\n", "gone.txt": b"g\n"})
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "c")
        write(self.repo, {"src/in.txt": b"edited, not committed\n", "loose.txt": b"untracked\n"})

    def state(self) -> tuple[str, str, str]:
        return (
            git(self.repo, "status", "--porcelain", "--untracked-files=all"),
            git(self.repo, "rev-parse", "HEAD"),
            git(self.repo, "worktree", "list", "--porcelain"),
        )

    def test_snapshot_keeps_outputs_and_leaves_the_repo(self) -> None:
        stub = (
            "from pathlib import Path; Path('out/a.txt').write_text('new\\n'); Path('out/b.txt').write_text('b\\n');"
            " Path('stray.txt').write_text('s\\n'); Path('gone.txt').unlink()"
        )
        steps = (S.BuildStep("build", (sys.executable, "-c", stub)), S.BuildStep("broken", ("false",)))
        before = self.state()
        dest = self.tmp / "snap"
        with contextlib.redirect_stdout(io.StringIO()):
            shot = S.snapshot(self.repo, dest, build=S.Build(steps, lambda copy: ["out"]))
        self.assertEqual(self.state(), before)
        self.assertEqual(shot.commit, before[1].strip())
        self.assertEqual(shot.uncommitted, 1)
        self.assertEqual(sorted(shot.files), ["outputs/out/a.txt", "outputs/out/b.txt", "outputs/stray.txt"])
        self.assertEqual((dest / "outputs/out/a.txt").read_text(), "new\n")
        self.assertEqual(shot.deleted, ["gone.txt"])
        self.assertEqual([(s.name, s.status) for s in shot.steps], [("build", "ok"), ("broken", "failed")])
        self.assertTrue((dest / "logs/build.log").is_file())
        self.assertEqual(S.read_manifest(dest / S.MANIFEST_NAME), shot)
        again = self.tmp / "again"
        with contextlib.redirect_stdout(io.StringIO()):
            S.snapshot(self.repo, again, build=S.Build(steps, lambda copy: ["out"]))
        # why: the same files, but the step that failed in both still makes the compare fail
        self.assertEqual(
            S.compare(dest, again), ["step broken: failed (exit 1) in both A and B, so neither holds what it builds"]
        )
        steps_ok = steps[:1]
        one, two = self.tmp / "one", self.tmp / "two"
        with contextlib.redirect_stdout(io.StringIO()):
            S.snapshot(self.repo, one, build=S.Build(steps_ok, lambda copy: ["out"]))
            S.snapshot(self.repo, two, build=S.Build(steps_ok, lambda copy: ["out"]))
        self.assertEqual(S.compare(one, two), [])

    def test_snapshot_exit_zero_only_when_every_step_is_ok(self) -> None:
        shot = S.Snapshot("c", steps=[S.StepResult("panels", "ok", 0)])
        self.assertEqual(S.snapshot_exit(shot, self.tmp), 0)
        shot.steps.append(S.StepResult("publications", "failed", 1))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(S.snapshot_exit(shot, self.tmp / "logs"), 1)
        self.assertIn(f"its log is {self.tmp / 'logs/publications.log'}", out.getvalue())

    def test_uncommitted_counts_only_for_head_and_not_submodules(self) -> None:
        first = git(self.repo, "rev-parse", "HEAD").strip()
        write(self.repo, {"out/a.txt": b"second\n"})
        git(self.repo, "commit", "-q", "-am", "second")
        write(self.repo, {"src/in.txt": b"edited again\n"})
        self.assertEqual(S.uncommitted_paths(self.repo, S.resolve(self.repo, "HEAD")), 1)
        self.assertEqual(S.uncommitted_paths(self.repo, first), 0)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            shot = S.snapshot(self.repo, self.tmp / "old", rev=first, build=S.Build((), lambda copy: ["out"]))
        self.assertEqual(shot.uncommitted, 0)
        self.assertNotIn("uncommitted", out.getvalue())
        self.assertEqual((self.tmp / "old/outputs/out/a.txt").read_text(), "old\n")

    def test_git_ignores_the_callers_git_variables(self) -> None:
        other = self.tmp / "other"
        other.mkdir()
        git(other, "init", "-q")
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)}):
            top = S.git("rev-parse", "--show-toplevel", cwd=self.repo).strip()
            self.assertFalse([k for k in S.step_env() if k.startswith("GIT_")])
        self.assertEqual(Path(top).resolve(), self.repo.resolve())

    def test_a_build_step_never_places_the_live_build_times_feed(self) -> None:
        # why: the kept feed changes after each landing, so a base and a head built at two times would differ
        kept = self.tmp / ".cache/hart/build-times"
        write(kept, {"last-feed.json": b'{"series": []}\n'})
        code = "import sys, pathlib, build_times_last as b; b.place(*map(pathlib.Path, sys.argv[1:]))"
        feed = self.tmp / "site/admin/data/build-times.json"
        for name, value in (("HOME", self.tmp), ("HART_BUILD_TIMES_CACHE", kept)):
            with self.subTest(name), mock.patch.dict(os.environ, {name: str(value)}):
                argv = [sys.executable, "-c", code, str(self.tmp / "site"), str(self.tmp / "www")]
                subprocess.run(argv, cwd=ROOT / "www/scripts", env=S.step_env(), capture_output=True, check=True)
                self.assertFalse(feed.exists())

    def test_refuses_a_folder_with_files(self) -> None:
        write(self.tmp, {"full/x": b"x"})
        with self.assertRaisesRegex(S.SnapshotError, "not an empty folder"):
            S.snapshot(self.repo, self.tmp / "full", build=S.Build((), lambda copy: []))


class PublicPageSources(unittest.TestCase):
    def test_each_generated_behind_page_may_differ_only_with_its_own_source(self) -> None:
        # why: site/behind/jmri-additions.html needs no row: site/X may differ when the diff touches www/X
        contract = S.default_contract()
        agents = contract.kind_of("site/behind/agents.html")
        counted = {
            "wiki/rulings.toml",
            ".claude/agents/*.md",
            ".claude/skills/*/SKILL.md",
            ".claude/commands/done.md",
            ".claude/workflows/*.js",
            ".claude/settings.json",
            "factory/pipeline/checks.toml",
            "factory/ci/guards.sh",
        }
        self.assertEqual((agents.name, agents.source), ("counts", ("www/behind/agents.html",)))
        self.assertEqual(set(agents.counted), counted)
        self.assertEqual(contract.kind_of("site/behind/jmri-additions.html").name, "bytes")
        index = contract.kind_of("site/search-index.json")
        index_source = {
            "www/**/*.html",
            "www/data/gallery.json",
            "www/data/chartiers-lineage.json",
            "www/data/plants-lineage.json",
            "www/data/publications.json",
            "jmri/layouts/hart/output/tables.xml",
            "docs/benchwork/main_level/lumber_cut_list*.html",
            "www/scripts/repo_guide_page.py",
            "ops/hart-ops/data/crew.json",
        }
        self.assertEqual((index.name, set(index.source), set(index.counted)), ("counts", index_source, counted))
        self.assertEqual(contract.kind_of("site/behind/other.html").name, "bytes")


if __name__ == "__main__":
    unittest.main()
