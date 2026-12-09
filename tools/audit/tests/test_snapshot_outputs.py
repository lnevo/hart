"""tools/pipeline/snapshot_outputs.py: compare on snapshot folders (identical, changed, added, removed, step results),
the manifest read back, the output list it derives from the manifests and the map, and a snapshot of a scratch repo
that leaves the repo's git status as it was. Offline and fast: the build steps here are stubs."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
_spec = importlib.util.spec_from_file_location("snapshot_outputs", ROOT / "tools/pipeline/snapshot_outputs.py")
assert _spec is not None and _spec.loader is not None
S = importlib.util.module_from_spec(_spec)
sys.modules["snapshot_outputs"] = S  # why: its dataclasses look their module up while the class is made
_spec.loader.exec_module(S)


def write(root: Path, files: dict[str, bytes]) -> None:
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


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
        self.assertEqual(S.compare(self.a, self.b), ["changed outputs/y.json"])
        code, out = self.run_main(str(self.a), str(self.b))
        self.assertEqual((code, out.strip()), (1, "changed outputs/y.json"))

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
        self.assertEqual(S.compare(self.a / S.MANIFEST_NAME, self.b), ["changed outputs/y.json"])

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


class OutputListTest(unittest.TestCase):
    def test_panels_manifest_outputs(self) -> None:
        outs = S.panel_outputs(ROOT / S.PANELS_TOML)
        for path in (
            "jmri/layouts/hart/output/tables.xml",
            "cats/panels/HART_ABS.xml",
            "cats/panels/HART_CTC.xml",
            "docs/ops/stations/*",
        ):
            self.assertIn(path, outs)
        self.assertEqual(len(outs), len(set(outs)))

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
        self.assertIn("docs/ops", S.publication_outputs())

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
    """A snapshot of a scratch repo with stub build steps: the outputs and changed files are kept, and the repo's
    git status, its HEAD and its worktree list stay as they were."""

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
            shot = S.snapshot(self.repo, dest, steps=steps, outputs=lambda copy: ["out"])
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
            S.snapshot(self.repo, again, steps=steps, outputs=lambda copy: ["out"])
        self.assertEqual(S.compare(dest, again), [])

    def test_plugin_step_skipped_without_the_plugin(self) -> None:
        steps = (S.BuildStep("panels", ("true",), needs_plugin=True),)
        with contextlib.redirect_stdout(io.StringIO()):
            shot = S.snapshot(self.repo, self.tmp / "snap", steps=steps, outputs=lambda copy: [])
        self.assertEqual(shot.steps[0].status, "skipped")
        self.assertIn("schematic-maps plugin", shot.steps[0].why)

    def test_refuses_a_folder_with_files(self) -> None:
        write(self.tmp, {"full/x": b"x"})
        with self.assertRaisesRegex(S.SnapshotError, "not an empty folder"):
            S.snapshot(self.repo, self.tmp / "full", steps=(), outputs=lambda copy: [])


if __name__ == "__main__":
    unittest.main()
