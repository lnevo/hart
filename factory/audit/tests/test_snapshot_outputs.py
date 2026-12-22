from __future__ import annotations

import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from collections.abc import Iterable
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.core.paths  # noqa: E402
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
_spec = importlib.util.spec_from_file_location("snapshot_outputs", ROOT / "factory/pipeline/snapshot_outputs.py")
assert _spec is not None and _spec.loader is not None
S = importlib.util.module_from_spec(_spec)
sys.modules["snapshot_outputs"] = S  # why: its dataclasses look their module up while the class is made
_spec.loader.exec_module(S)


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
    return done.stdout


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

    def test_bad_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, S.MANIFEST_NAME)
            path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(S.SnapshotError, "not a snapshot manifest"):
                S.read_manifest(path)

    def test_an_inputs_entry_that_is_not_a_list_of_strings_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            golden = Path(tmp) / "golden.toml"
            golden.write_text('[inputs]\npublications = "a/**"\n')
            with self.assertRaisesRegex(S.SnapshotError, "publications must be a list of strings"):
                S.read_contract(golden)


class OutputListTest(unittest.TestCase):
    def test_written_by_follows_content_links_only(self) -> None:
        graph = {
            "nodes": [
                {"id": "w", "kind": "generator", "path": "tools/w.sh"},
                {"id": "o", "kind": "output", "path": "docs/out"},
                {"id": "c", "kind": "structured", "path": "data/checked.csv"},
                {"id": "g", "kind": "generator", "path": "tools/next.py"},
            ],
            "edges": [
                {"from": "w", "to": "o"},
                {"from": "w", "to": "c", "side": "check"},
                {"from": "w", "to": "g"},
            ],
        }
        self.assertEqual(S.written_by(graph, ["tools/w.sh"]), ["docs/out"])

    def test_publications_from_the_map(self) -> None:
        self.assertIn("docs/ops", S.publication_outputs(ROOT))

    def test_publications_come_from_the_copys_own_map(self) -> None:
        graph = {
            "nodes": [
                {"id": "w", "kind": "generator", "path": "ops/hart-ops/bin/rebuild_publications.sh"},
                {"id": "o", "kind": "output", "path": "docs/only-in-this-copy"},
            ],
            "edges": [{"from": "w", "to": "o"}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp)
            builder = f"import json, sys\nassert sys.argv[1:] == ['--json']\nprint(json.dumps({graph!r}))\n"
            write(copy, {S.MAP_BUILDER: builder.encode()})
            self.assertEqual(S.publication_outputs(copy), ["docs/only-in-this-copy"])
            write(copy, {S.MAP_BUILDER: b"import sys\nsys.exit('no map')\n"})
            with self.assertRaisesRegex(S.SnapshotError, "no map"):
                S.publication_outputs(copy)

    def test_a_glob_never_walks_into_git(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, {".git/config": b"c", "docs/config": b"d"})
            self.assertEqual(S.files_under(root, "*/config"), ["docs/config"])

    def test_description_is_whole_in_help(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            S.main(["--help"])
        self.assertIn(S.DESCRIPTION, " ".join(out.getvalue().split()))

    def test_files_under_glob_folder_and_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(
                root,
                {
                    "www/crew/maps/a/index.html": b"a",
                    "www/crew/maps/a/other.html": b"o",
                    "www/crew/maps/b/index.html": b"b",
                    "docs/ops/x.docx": b"x",
                    "docs/ops/__pycache__/m.cpython-313.pyc": b"p",
                },
            )
            self.assertEqual(
                S.files_under(root, "www/crew/maps/*/index.html"),
                ["www/crew/maps/a/index.html", "www/crew/maps/b/index.html"],
            )
            self.assertEqual(S.files_under(root, "docs/ops"), ["docs/ops/x.docx"])
            self.assertEqual(S.files_under(root, "docs/ops/x.docx"), ["docs/ops/x.docx"])
            self.assertEqual(S.files_under(root, "missing"), [])


class SnapshotTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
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

    def test_the_machines_settings_reach_the_copy_and_never_the_snapshot(self) -> None:
        (self.repo / "tools/env").mkdir(parents=True)
        (self.repo / S.HART_ENV).write_text("HART_MQTT_BROKER=secret-broker\n")
        steps = (S.BuildStep("package", ("grep", "-q", "HART_MQTT_BROKER", S.HART_ENV)),)
        dest = self.tmp / "snap"
        with contextlib.redirect_stdout(io.StringIO()):
            shot = S.snapshot(self.repo, dest, build=S.Build(steps, lambda copy: ["out", "tools"]))
        self.assertEqual([(s.name, s.status) for s in shot.steps], [("package", "ok")])
        self.assertNotIn(f"{S.OUTPUTS}/{S.HART_ENV}", shot.files)
        for f in dest.rglob("*"):
            if f.is_file():
                self.assertNotIn("secret-broker", f.read_text(errors="replace"), f)

    def test_a_worktree_with_no_settings_uses_the_main_checkouts(self) -> None:
        (self.repo / "tools/env").mkdir(parents=True)
        (self.repo / S.HART_ENV).write_text("HART_MQTT_BROKER=b\n")
        tree = self.tmp / "tree"
        git(self.repo, "worktree", "add", "--quiet", "--detach", str(tree))
        found = S.machine_settings(tree)
        self.assertIsNotNone(found)
        # why: git prints the physical path; on macOS the temp folder /var/... is a link to /private/var/...
        self.assertEqual(found.resolve(), (self.repo / S.HART_ENV).resolve())

    def test_with_no_settings_the_step_fails_as_before(self) -> None:
        steps = (S.BuildStep("package", ("test", "-f", S.HART_ENV)),)
        with contextlib.redirect_stdout(io.StringIO()):
            shot = S.snapshot(self.repo, self.tmp / "snap", build=S.Build(steps, lambda copy: ["out"]))
        self.assertEqual([(s.name, s.status) for s in shot.steps], [("package", "failed")])

    def test_plugin_step_skipped_without_the_plugin(self) -> None:
        steps = (S.BuildStep("panels", ("true",), needs_plugin=True),)
        with contextlib.redirect_stdout(io.StringIO()):
            shot = S.snapshot(self.repo, self.tmp / "snap", build=S.Build(steps, lambda copy: []))
        self.assertEqual(shot.steps[0].status, "skipped")
        self.assertIn("schematic-maps plugin", shot.steps[0].why)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(S.snapshot_exit(shot, self.tmp / "snap/logs"), 1)
        self.assertIn("not built: panels, skipped: no schematic-maps plugin", out.getvalue())

    def test_snapshot_exit_zero_only_when_every_step_is_ok(self) -> None:
        shot = S.Snapshot("c", steps=[S.StepResult("panels", "ok", 0)])
        self.assertEqual(S.snapshot_exit(shot, self.tmp), 0)
        shot.steps.append(S.StepResult("publications", "failed", 1))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(S.snapshot_exit(shot, self.tmp / "logs"), 1)
        self.assertIn(f"its log is {self.tmp / 'logs/publications.log'}", out.getvalue())

    def test_an_output_list_that_fails_still_keeps_the_changed_files(self) -> None:
        def broken(copy: Path) -> list[str]:
            raise S.SnapshotError("the map did not build")

        stub = "from pathlib import Path; Path('out/a.txt').write_text('new\\n')"
        dest = self.tmp / "snap"
        with contextlib.redirect_stdout(io.StringIO()):
            shot = S.snapshot(
                self.repo, dest, build=S.Build((S.BuildStep("build", (sys.executable, "-c", stub)),), broken)
            )
        self.assertEqual([(s.name, s.status) for s in shot.steps], [("outputs", "failed"), ("build", "ok")])
        self.assertIn("the map did not build", shot.steps[0].why)
        self.assertEqual(sorted(shot.files), ["outputs/out/a.txt"])
        self.assertEqual(S.read_manifest(dest / S.MANIFEST_NAME), shot)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(S.snapshot_exit(shot, dest / "logs"), 1)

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

    def test_a_moved_submodule_pointer_is_not_uncommitted(self) -> None:
        sub = self.tmp / "sub"
        sub.mkdir()
        git(sub, "init", "-q", "-b", "main")
        git(sub, "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "a")
        pin = git(sub, "rev-parse", "HEAD").strip()
        git(self.repo, "checkout", "-q", "--", "src/in.txt")
        git(self.repo, "update-index", "--add", "--cacheinfo", f"160000,{pin},ext/sub")
        git(self.repo, "commit", "-q", "-m", "submodule")
        git(self.repo, "clone", "-q", str(sub), "ext/sub")
        git(sub, "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "b")
        git(self.repo / "ext/sub", "pull", "-q", "origin", "main")
        self.assertIn("ext/sub", git(self.repo, "status", "--porcelain", "--untracked-files=no"))
        self.assertEqual(S.uncommitted_paths(self.repo, S.resolve(self.repo, "HEAD")), 0)

    def test_git_ignores_the_callers_git_variables(self) -> None:
        other = self.tmp / "other"
        other.mkdir()
        git(other, "init", "-q")
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)}):
            top = S.git("rev-parse", "--show-toplevel", cwd=self.repo).strip()
            self.assertFalse([k for k in S.step_env() if k.startswith("GIT_")])
        self.assertEqual(Path(top).resolve(), self.repo.resolve())

    def test_step_env_points_the_cache_at_the_main_checkouts(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("HART_CACHE_DIR", None)
            want = hartlib.core.paths.main_checkout() / ".cache" / "hart"
            self.assertEqual(Path(S.step_env()["HART_CACHE_DIR"]), want)
            os.environ["HART_CACHE_DIR"] = str(self.tmp / "cache")
            self.assertEqual(Path(S.step_env()["HART_CACHE_DIR"]), self.tmp / "cache")

    def test_keep_names_no_copy_when_the_copy_failed(self) -> None:
        out = io.StringIO()
        with (
            mock.patch.object(S, "make_copy", side_effect=S.SnapshotError("clone failed")),
            contextlib.redirect_stdout(out),
            self.assertRaisesRegex(S.SnapshotError, "clone failed"),
        ):
            S.snapshot(self.repo, self.tmp / "snap", build=S.Build((), lambda copy: []), keep_copy=True)
        self.assertNotIn("the copy is kept", out.getvalue())

    def test_refuses_a_folder_with_files(self) -> None:
        write(self.tmp, {"full/x": b"x"})
        with self.assertRaisesRegex(S.SnapshotError, "not an empty folder"):
            S.snapshot(self.repo, self.tmp / "full", build=S.Build((), lambda copy: []))


class GitAdapter(unittest.TestCase):
    def test_env_is_read_at_each_call_without_git_variables(self) -> None:
        done = subprocess.CompletedProcess([], 0, "out\n", "")
        with (
            mock.patch.dict(os.environ, {"GIT_DIR": "/x", "HART_SNAPSHOT_T": "1"}),
            mock.patch.object(S.git_cmd.subprocess, "run", return_value=done) as run,
        ):
            self.assertEqual(S.git("status", cwd=Path("/r")), "out\n")
        env = run.call_args.kwargs["env"]
        self.assertEqual(env.get("HART_SNAPSHOT_T"), "1")
        self.assertNotIn("GIT_DIR", env)

    def test_an_exit_is_a_snapshot_error_and_a_hang_or_missing_git_its_cause(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(S.SnapshotError, "git status in .* failed"):
                S.git("status", cwd=Path(tmp))
        for err in (subprocess.TimeoutExpired("git", 1), FileNotFoundError("git")):
            with mock.patch.object(S.git_cmd.subprocess, "run", side_effect=err):
                with self.assertRaises(type(err)) as caught:
                    S.git("status", cwd=Path("/r"))
            self.assertIs(caught.exception, err)


class PublicPageSources(unittest.TestCase):
    def test_each_generated_behind_page_may_differ_only_with_its_own_source(self) -> None:
        # why: site/behind/jmri-additions.html needs no row: site/X may differ when the diff touches www/X
        contract = S.default_contract()
        agents = contract.kind_of("site/behind/agents.html")
        self.assertEqual((agents.name, agents.source), ("source", ("www/behind/agents.html", "wiki/rulings.toml")))
        self.assertEqual(contract.kind_of("site/behind/jmri-additions.html").name, "bytes")
        index = contract.kind_of("site/search-index.json")
        index_source = {
            "www/**/*.html",
            "www/data/gallery.json",
            "www/data/chartiers-lineage.json",
            "www/data/plants-lineage.json",
            "wiki/rulings.toml",
            "jmri/layouts/hart/output/tables.xml",
        }
        self.assertEqual(set(index.source), index_source)
        self.assertEqual(contract.kind_of("site/behind/other.html").name, "bytes")

    def test_the_gallery_outputs_may_differ_only_with_gallery_json(self) -> None:
        # why: an added gallery picture adds its thumbnails and changes the no-JS Photos page; the other thumbs stay by name
        contract = S.default_contract()
        page = contract.kind_of("site/photos/index.html")
        self.assertEqual((page.name, page.source), ("source", ("www/data/gallery.json",)))
        for path in ("site/assets/gallery/thumbs/plans/a.webp", "site/assets/search/assets-gallery-thumbs-plans-a.jpg"):
            kind = contract.kind_of(path)
            self.assertEqual((kind.name, kind.source), ("source-names", ("www/data/gallery.json",)), path)
        self.assertEqual(contract.kind_of("site/assets/fleet/thumbs/a.webp").name, "names")
        self.assertEqual(contract.kind_of("site/assets/gallery/plans/a.jpg").name, "names")

    def compare_thumbs(
        self, a_files: dict[str, bytes], b_files: dict[str, bytes], changed: tuple[str, ...]
    ) -> list[str]:
        class Diff:
            # why: the parts of golden_counts.Explain that compare() calls, with the PR's changed files given
            def __bool__(self) -> bool:
                return False

            def pairs(self, a: object, b: object) -> dict[str, str]:
                return {}

            def sourced(self, globs: Iterable[str]) -> str:
                found = [g for g in globs if any(S.manifest.glob_regex(g).fullmatch(c) for c in changed)]
                return changed[0] if found else ""

            def recheck(self, pair: object, kind: str, same: bool, note: str) -> tuple[bool, str]:
                return same, note

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        a, b = Path(tmp.name, "a"), Path(tmp.name, "b")
        keep = {"outputs/keep.txt": b"k"}  # why: a snapshot folder needs a file
        write(a, {**keep, **a_files})
        write(b, {**keep, **b_files})
        return S.compare(a, b, None, None, Diff())

    def test_a_thumb_with_other_bytes_passes_without_a_gallery_json_change(self) -> None:
        for thumb in (
            "site/assets/gallery/thumbs/plans/a.webp",
            "site/assets/search/assets-gallery-thumbs-plans-a.jpg",
        ):
            self.assertEqual(self.compare_thumbs({thumb: b"1"}, {thumb: b"2"}, ()), [], thumb)

    def test_an_added_thumb_passes_only_when_gallery_json_changed(self) -> None:
        for thumb in (
            "site/assets/gallery/thumbs/plans/new.webp",
            "site/assets/search/assets-gallery-thumbs-plans-new.jpg",
        ):
            self.assertEqual(self.compare_thumbs({}, {thumb: b"2"}, ("www/data/gallery.json",)), [], thumb)
            self.assertEqual(self.compare_thumbs({}, {thumb: b"2"}, ()), [f"added {thumb}"], thumb)


if __name__ == "__main__":
    unittest.main()
