"""Lane G2 of wiki/projects/ci-repeat-work.md: a changed file no step reads reuses the fallback step from the base."""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/pipeline", "factory/audit/tests")
import golden_reads as R  # noqa: E402
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
import test_snapshot_golden as T  # noqa: E402


STAMPS = ".cache/stamps"
MAP, MAP_SCRIPT = "factory/pipeline/map/", "factory/repo/build_pipeline_map.py"
# why: the step-list paths build_panels.sh and panel_stamps.py take, with every file they open printed (repo-relative)
DRIVER = """
import contextlib, io, os, sys
root, seen = os.getcwd() + "/", set()
sys.addaudithook(lambda ev, a: seen.add(str(a[0])) if ev == "open" and isinstance(a[0], str) else None)
sys.path[:0] = ["factory/pipeline", "jmri/build/schematic"]
import manifest, panel_stamps
with contextlib.redirect_stdout(io.StringIO()):
    assert manifest.main(["jobs", "panels"]) == 0
assert panel_stamps.steps()
print("\\n".join(sorted(f.removeprefix(root) for f in seen)))
"""


def stamp(files: tuple[str, ...] = (), dirs: tuple[str, ...] = (), **meta: object) -> dict[str, object]:
    state = {"files": dict.fromkeys(files, "x"), "missing": {}, "dirs": dict.fromkeys(dirs, "x"), "present": {}}
    return {"version": R.STAMP_VERSION, "key": "k", "programs": [], "git": [], "state": state} | meta


def panels_toml(*steps: tuple[str, str]) -> bytes:
    return "".join(f'[[step]]\nname = "{n}"\nmode = "{m}"\n' for n, m in steps).encode()


class UnreadTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.where = Path(tmp.name)

    def put(self, name: str, data: dict[str, object]) -> None:
        (self.where / f"{name}.json").write_text(json.dumps(data))

    def test_a_file_no_stamp_names_is_unread(self) -> None:
        self.put("a", stamp(("jmri/x.csv",), ("jmri/data",)))
        self.put("b", stamp(("cats/y.py",)))
        changed = ["factory/agent/ready.py", "tools/AGENTS.md"]
        self.assertEqual("", R.unread(self.where, {"a", "b"}, changed, ()))

    def test_a_listed_folder_counts_only_for_a_file_added_or_removed_below_it(self) -> None:
        self.put("a", stamp(dirs=(".", "factory/agent")))
        edited = {"factory/agent/ready.py", "tools/AGENTS.md"}
        self.assertEqual("", R.unread(self.where, {"a"}, sorted(edited), edited))
        why = "factory/agent/new.py may be read: a step listed its folder"
        self.assertEqual(why, R.unread(self.where, {"a"}, ["factory/agent/new.py"], edited))

    def test_the_real_stamps_git_rows_name_their_paths(self) -> None:
        rows = (
            ["{root}", "git", "-C", "{root}", "rev-parse", "--git-common-dir"],
            ["{root}", "git", "-C", "{root}/external/model-railroad-skills", "rev-parse", "HEAD"],
            ["{root}", "git", "-C", "{root}", "ls-files", "-s", "external/model-railroad-skills"],
        )
        self.put("a", stamp(git=[list(r) for r in rows]))
        self.assertEqual("", R.unread(self.where, {"a"}, ["factory/agent/ready.py"], ()))

    def test_a_git_row_that_lists_unnamed_paths_counts_every_file_as_read(self) -> None:
        # why: review of #2606: a bare ls-files, a pathspec without a slash, a glob or REV:path may list any file
        why = "factory/agent/ready.py may be read: a step's git command lists paths it does not name"
        for row in (
            ["{root}", "git", "-C", "{root}", "ls-files"],
            ["{root}", "git", "ls-files", "data"],
            ["{root}", "git", "ls-files", "jmri/*.xml"],
            ["{root}", "git", "rev-parse", "HEAD:jmri/x.csv"],
            ["{root}", "git", "status"],
        ):
            with self.subTest(row=row):
                self.put("a", stamp(git=[row]))
                self.assertEqual(why, R.unread(self.where, {"a"}, ["factory/agent/ready.py"], ()))

    def test_a_read_listed_hook_or_git_named_file_counts_as_read(self) -> None:
        self.put("a", stamp(("lib/x.py",), ("jmri/data",), git=[["{root}", "git", "ls-files", "{root}/ext/sub"]]))
        for path, why in (
            ("lib/x.py", "a step read it"),
            ("jmri/data/new.csv", "a step listed its folder"),
            ("jmri/data/deep/new.csv", "a step listed its folder"),
            ("factory/audit/trace_hook/sitecustomize.py", "it is trace hook code"),
            ("factory/audit/traced_read.py", "it is trace hook code"),
            ("ext/sub", "a step's git command names it"),
        ):
            self.assertEqual(f"{path} may be read: {why}", R.unread(self.where, {"a"}, [path], ()), path)

    def test_a_missing_odd_or_untraced_stamp_counts_as_read(self) -> None:
        self.put("a", stamp())
        self.assertIn("kept no stamp of b", R.unread(self.where, {"a", "b"}, ["lib/x.py"], ()))
        self.assertIn("kept no stamp", R.unread(self.where, set(), ["lib/x.py"], ()))
        self.put("b", stamp(version=99))
        self.assertIn("not in a known format", R.unread(self.where, {"a", "b"}, ["lib/x.py"], ()))
        self.put("b", stamp(programs=["chrome"]))
        self.assertIn("b ran chrome", R.unread(self.where, {"a", "b"}, ["lib/x.py"], ()))
        (self.where / "b.json").write_text("{")
        self.assertIn("kept no stamp of b", R.unread(self.where, {"a", "b"}, ["lib/x.py"], ()))

    def test_the_parts_are_the_step_entries_of_panels_toml(self) -> None:
        T.write(self.where, {R.PANELS_TOML: panels_toml(("a", "step"), ("g", "guard"), ("b", "step"))})
        self.assertEqual({"a", "b"}, R.stamped_parts(self.where))
        self.assertEqual(frozenset(), R.stamped_parts(self.where / "none"))

    def test_the_hart_panels_step_keeps_its_stamps_and_the_engine_holds_this_file(self) -> None:
        panels = next(s for s in S.BUILD_STEPS if s.name == "panels")
        self.assertEqual(".cache/panel-stamps", panels.reads)
        self.assertIn("factory/pipeline/golden_reads.py", S.ENGINE)
        self.assertTrue({"hands", "tables", "cats"} <= R.stamped_parts(T.ROOT))


class FallbackTest(unittest.TestCase):
    # why: ReuseTest's repo and helpers (not its tests), with a fallback step that leaves a traced stamp
    repo: Path
    base: str
    steps: tuple[S.BuildStep, ...]
    contract: S.Contract
    setUp = T.ReuseTest.setUp
    commit = T.ReuseTest.commit
    golden = T.ReuseTest.golden

    def stamped(self, files: tuple[str, ...], dirs: tuple[str, ...] = ()) -> None:
        text = json.dumps(stamp(files, dirs)).replace("'", "")
        gen = S.BuildStep(
            "gen",
            (
                "sh",
                "-c",
                f"mkdir -p out {STAMPS} && cp a/src.txt out/a.txt && printf '%s' '{text}' > {STAMPS}/gen.json",
            ),
            inputs=("a/**",),
            reads=STAMPS,
        )
        self.steps = (gen, *self.steps[1:])
        T.write(self.repo, {".gitignore": b".cache/\n", R.PANELS_TOML: panels_toml(("gen", "step"), ("chk", "guard"))})
        T.git(self.repo, "add", ".")
        T.git(self.repo, "commit", "-q", "-m", "stamped base")
        self.base = T.git(self.repo, "rev-parse", "HEAD")

    def test_a_changed_file_no_step_reads_reuses_every_step(self) -> None:
        self.stamped(("a/src.txt",))
        self.commit({"lib/x.py": b"y\n"})
        lines, heads = self.golden()
        self.assertEqual({s.name: G.REUSED for s in self.steps}, {s.name: heads[s.name] for s in self.steps})
        self.assertEqual([], lines)

    def test_a_changed_file_the_step_read_builds_it(self) -> None:
        self.stamped(("a/src.txt", "lib/x.py"))
        self.commit({"lib/x.py": b"y\n"})
        _, heads = self.golden()
        self.assertRegex(heads["gen"], r"^built \d+ s$")
        self.assertEqual(G.REUSED, heads["site"])

    def test_an_edited_file_in_a_folder_the_step_listed_reuses_it(self) -> None:
        self.stamped(("a/src.txt",), ("lib",))
        self.commit({"lib/x.py": b"y\n"})
        _, heads = self.golden()
        self.assertEqual(G.REUSED, heads["gen"])

    def test_a_new_file_in_a_folder_the_step_listed_builds_it(self) -> None:
        self.stamped(("a/src.txt",), ("lib",))
        self.commit({"lib/new.py": b"n\n"})
        _, heads = self.golden()
        self.assertRegex(heads["gen"], r"^built \d+ s$")

    def test_a_non_ascii_name_the_step_read_builds_it(self) -> None:
        # why: git quotes such names without -z; a quoted name matches no stamp path
        self.stamped(("a/src.txt", "lib/café.py"))
        self.commit({"lib/café.py": b"y\n"})
        _, heads = self.golden()
        self.assertRegex(heads["gen"], r"^built \d+ s$")

    def test_a_base_without_stamps_builds_the_fallback_step(self) -> None:
        self.stamped(("a/src.txt",))
        T.write(self.repo, {R.PANELS_TOML: panels_toml(("gen", "step"), ("other", "step"))})
        self.commit({"lib/x.py": b"y\n"})
        _, heads = self.golden()
        self.assertRegex(heads["gen"], r"^built \d+ s$")

    # why: G2b: [reuse] stamped names files another step declares (site's www/** here, the map in HART)
    def stamped_www(self, files: tuple[str, ...]) -> None:
        self.stamped(files)
        self.contract = dataclasses.replace(self.contract, stamped=("www/**",))
        self.commit({"www/p.html": b"<p>two\n"})

    def test_a_stamped_file_no_stamp_names_reuses_the_fallback_step(self) -> None:
        self.stamped_www(("a/src.txt",))
        _, heads = self.golden()
        self.assertEqual(G.REUSED, heads["gen"])
        self.assertRegex(heads["site"], r"^built \d+ s$")

    def test_a_stamped_file_a_stamp_names_builds_the_fallback_step(self) -> None:
        self.stamped_www(("a/src.txt", "www/p.html"))
        _, heads = self.golden()
        self.assertRegex(heads["gen"], r"^built \d+ s$")

    def test_a_stamped_file_with_a_base_stamp_missing_builds_the_fallback_step(self) -> None:
        self.stamped(("a/src.txt",))
        self.commit({R.PANELS_TOML: panels_toml(("gen", "step"), ("other", "step"))})
        self.base = T.git(self.repo, "rev-parse", "HEAD")  # why: the base lists a part it kept no stamp of
        self.contract = dataclasses.replace(self.contract, stamped=("www/**",))
        self.commit({"www/p.html": b"<p>two\n"})
        _, heads = self.golden()
        self.assertRegex(heads["gen"], r"^built \d+ s$")

    def test_the_reason_names_the_file_the_stamps_flagged(self) -> None:
        self.stamped(("a/src.txt", "www/p.html"))
        self.contract = dataclasses.replace(self.contract, stamped=("www/**",))
        self.commit({"lib/x.py": b"y\n", "www/p.html": b"<p>two\n"})
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            self.golden()
        why = "gen: built, www/p.html is not an input of this step, and may be read: a step read it"
        self.assertIn(why, said.getvalue())

    def test_without_stamped_a_file_another_step_declares_reuses_the_fallback_step(self) -> None:
        self.stamped(("a/src.txt", "www/p.html"))
        self.commit({"www/p.html": b"<p>two\n"})
        _, heads = self.golden()
        self.assertEqual(G.REUSED, heads["gen"])


class HartMapTest(unittest.TestCase):
    # why: G2b: a map TOML edit builds panels only when the base's stamps show a panels step read it
    def test_a_map_toml_is_no_panels_input_and_the_stamps_decide(self) -> None:
        contract = S.read_contract(T.ROOT / S.GOLDEN_TOML)
        steps = S.contract_build(contract).steps
        path = "factory/pipeline/map/core.toml"
        panels = next(s for s in steps if s.name == contract.fallback)
        self.assertFalse(G.covers(panels.inputs, path))
        self.assertEqual([path], G.uncovered([path], steps, contract))

    def test_build_panels_reads_its_steps_without_opening_the_map(self) -> None:
        # why: build_panels.sh (manifest.py jobs panels) and panel_stamps.py run untraced; no stamp shows their reads
        out = subprocess.run([sys.executable, "-c", DRIVER], cwd=T.ROOT, capture_output=True, text=True, check=True)
        opened = out.stdout.splitlines()
        self.assertIn(R.PANELS_TOML, opened)
        self.assertEqual([], [f for f in opened if f.startswith(MAP) or f == MAP_SCRIPT])

    def test_a_stamped_glob_the_fallback_declares_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            golden = Path(tmp) / "golden.toml"
            golden.write_text('[inputs]\npanels = ["a/**"]\n[reuse]\nfallback = "panels"\nstamped = ["a/b/**"]\n')
            with self.assertRaisesRegex(S.SnapshotError, r"stamped a/b/\*\* is an input of panels"):
                S.read_contract(golden)


class HookList(unittest.TestCase):
    def test_hook_covers_every_trace_hook_file(self) -> None:
        # why: HOOK is a copy of traced.HOOK_FILES; a new part missing here would pass as unread
        hartlib.root.use("factory/audit")
        import traced

        for f in traced.HOOK_FILES:
            self.assertTrue(any(f.startswith(h) if h.endswith("/") else f == h for h in R.HOOK), f)


if __name__ == "__main__":
    unittest.main()
