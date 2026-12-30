"""factory/ci/changed_kind.py's private-reads rule (make ready's gate), its import closure and its NUL-separated stdin."""

from __future__ import annotations

import ast
import functools
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/pipeline", "factory/ci")
import changed_kind  # noqa: E402
import manifest  # noqa: E402

LENGTHS = "panels-plan-lengths"
LEVELS = "levels-page"
TESTS = changed_kind.PLAN_TEST_JOB
BOTH = {LENGTHS, LEVELS}
GROUPS = {
    "jmri/build/schematic/plan_bands.py": BOTH | {TESTS},
    "jmri/build/schematic/a_new_module.py": BOTH,
    "jmri/build/schematic/sub/data.json": BOTH,
    "tools/hartlib/src/hartlib/layout/railroad.py": BOTH | {TESTS},
    "tools/hartlib/src/hartlib/a_new_module.py": BOTH,
    "ops/lib/hartops/map_revision.py": BOTH | {TESTS},
    "jmri/build/anyrail/levels_svg.py": {LEVELS, TESTS},
    "jmri/build/anyrail/a_new_module.py": {LEVELS},
    "jmri/build/anyrail/tests/test_anyplan.py": {TESTS},
    "jmri/layouts/hart/scripts/tests/test_plan_routes.py": {TESTS},
    "jmri/layouts/hart/scripts/tests/lengths_fixture.py": {TESTS},
    "jmri/layouts/hart/scripts/plan_routes.py": {TESTS},
    "jmri/layouts/hart/scripts/infer_block_lengths.py": {TESTS},
    "jmri/build/anyrail/levels/x.py": {LEVELS},
    "external/model-railroad-skills/plugins/schematic-maps/x.py": {LENGTHS},
    "external/model-railroad-skills": {LENGTHS},
    "jmri/layouts/hart/data/schematic/block_overrides.csv": {LENGTHS},
    "jmri/layouts/hart/data/schematic/inputs/parts.json": {LENGTHS},
    "jmri/layouts/hart/data/schematic/inputs/main.json": BOTH,
    "jmri/layouts/hart/data/schematic/inputs/lower.json": BOTH,
    "jmri/layouts/hart/data/devices_generated.csv": BOTH,
    "jmri/layouts/hart/data/block_lengths.csv": BOTH,
    "jmri/layouts/hart/data/schematic/plan_overrides.json": {LEVELS},
    "jmri/layouts/hart/data/schematic/preferences.json": {LEVELS},
    "jmri/layouts/hart/data/schematic/interlockings.csv": {LEVELS},
    "jmri/layouts/hart/data/schematic/stations.csv": {LEVELS},
    "jmri/layouts/hart/data/schematic/plan_generated.json": {LEVELS},
    "jmri/layouts/hart/data/block_lengths_measured.csv": {LEVELS},
    "jmri/layouts/hart/data/devices_field.csv": {LEVELS},
    "jmri/layouts/hart/data/schematic/permanent_numbers.csv": {LENGTHS, LEVELS},
    "jmri/layouts/hart/scripts/speedmatch/routes.json": {LEVELS},
    "www/build/track-plan.html": {LEVELS},
    **dict.fromkeys(changed_kind.STEP_FILES, BOTH),
}


@functools.cache
def used_folders(rel: str) -> frozenset[str]:
    """The constant folders a file passes to hartlib.root.use (its sys.path entries)."""
    try:
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return frozenset()
    return frozenset(
        a.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "use"
        for a in node.args
        if isinstance(a, ast.Constant) and isinstance(a.value, str)
    )


def wide_closure(script: str) -> set[str]:
    """The plan rule's import closure of `script` with every folder the reached files pass to hartlib.root.use added."""
    roots = changed_kind.PLAN_IMPORT_ROOTS
    while True:
        closure = changed_kind.import_closure(script, roots=roots)
        more = {f for rel in (script, *closure) for f in used_folders(rel)} - set(roots)
        if not more:
            return closure
        roots += tuple(sorted(more))


def jobs(path: str) -> set[str]:
    return {h.job for h in changed_kind.private_reads([path])}


class PrivateReads(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # why: private_reads parses the import tree of all five plan readers for every path asked; the repo files do not change during a run
        real = changed_kind.import_closure
        answers: dict[tuple[str, Path, tuple[str, ...]], set[str]] = {}

        def import_closure(
            script: str, root: Path = changed_kind.ROOT, roots: tuple[str, ...] = changed_kind.IMPORT_ROOTS
        ) -> set[str]:
            key = (script, root, roots)
            if key not in answers:
                answers[key] = real(script, root, roots)
            return set(answers[key])

        patch = unittest.mock.patch.object(changed_kind, "import_closure", import_closure)
        patch.start()
        cls.addClassCleanup(patch.stop)

    def test_each_path_group_feeds_its_plan_reading_jobs(self) -> None:
        for path, want in GROUPS.items():
            with self.subTest(path):
                self.assertEqual(want, jobs(path))
                self.assertTrue(changed_kind.private_line([path]).startswith(f"remote: {path} "))

    def test_a_path_outside_the_list_leaves_github_as_the_gate(self) -> None:
        for path in (
            "factory/agent/ready.py",
            "jmri/layouts/hart/data/devices_other.csv",
            "jmri/build/x.py",
            "jmri/build/schematic/tests/test_build_masts.py",
            "jmri/build/schematic/AGENTS.md",
            "jmri/build/anyrail/README.md",
            "jmri/build/anyrail/tests/test_levels_facts.py",
            "tools/hartlib/src/hartlib/tests/test_x.py",
        ):
            with self.subTest(path):
                self.assertEqual(
                    "github: no changed path feeds a check step that reads private files (ext:anyrail-plan)",
                    changed_kind.private_line([path, "wiki/x.md"]),
                )

    def test_the_line_names_the_script_and_counts_every_hit(self) -> None:
        self.assertEqual(
            "remote: jmri/build/anyrail/levels_page.py reads ext:anyrail-plan (check levels-page)",
            changed_kind.private_line(["jmri/build/anyrail/levels_page.py"]),
        )
        self.assertEqual(
            "remote: factory/check.sh feeds jmri/build/schematic/plan_lengths.py, which reads ext:anyrail-plan "
            "(check panels-plan-lengths; 1 more)",
            changed_kind.private_line(["factory/check.sh"]),
        )

    def test_a_list_that_cannot_be_read_answers_remote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (
                ("missing.csv", None),
                ("bad_job.csv", "job,kind,path\nno-such-job,code,x/\n"),
                ("bad_kind.csv", "job,kind,path\nlevels-page,docs,x/\n"),
                ("no_rows.csv", "job,kind,path\nlevels-page,code,x/\nlevels-page,data,y.csv\n"),
            ):
                path = Path(tmp) / name
                if text is not None:
                    path.write_text(text, encoding="utf-8")
                with self.subTest(name), unittest.mock.patch.object(changed_kind, "PLAN_READS", path):
                    self.assertRaises((OSError, ValueError), changed_kind.plan_reads, path)
                    line = changed_kind.private_line(["factory/agent/ready.py"])
                    self.assertTrue(line.startswith("remote: "), line)

    def test_the_line_names_a_job_the_path_really_feeds(self) -> None:
        # build_device_map.py: plan_lengths.py and a plan test import it; it also lies in levels-page's code folder
        self.assertEqual(
            "remote: jmri/build/schematic/build_device_map.py feeds jmri/build/schematic/plan_lengths.py, which reads "
            "ext:anyrail-plan (check panels-plan-lengths; 2 more)",
            changed_kind.private_line(["jmri/build/schematic/build_device_map.py"]),
        )
        self.assertEqual(
            "remote: jmri/build/schematic/a_new_module.py is in jmri/build/schematic/, a code folder of "
            "jmri/build/schematic/plan_lengths.py, which reads ext:anyrail-plan (check panels-plan-lengths; 1 more)",
            changed_kind.private_line(["jmri/build/schematic/a_new_module.py"]),
        )

    def test_the_plan_readers_send_their_inputs_to_the_remote(self) -> None:
        # the AnyRail plan is on the remote box and the Mac, never in CI: make ready runs make remote for these
        for path, what, job in (
            (
                "jmri/build/anyrail/levels_svg.py",
                "jmri/build/anyrail/levels_svg.py feeds jmri/build/anyrail/levels_page.py, which",
                "levels-page",
            ),
            ("jmri/build/schematic/plan_lengths.py", "jmri/build/schematic/plan_lengths.py", "panels-plan-lengths"),
        ):
            with self.subTest(path):
                line = changed_kind.private_line([path])
                self.assertTrue(line.startswith(f"remote: {what} reads ext:anyrail-plan (check {job}"), line)
        line = changed_kind.private_line(["factory/agent/ready.py", "wiki/home.md"])
        self.assertTrue(line.startswith("github: "), line)
        self.assertIn("ext:anyrail-plan", line)

    def test_each_plan_reader_is_a_check_sh_job_running_its_script(self) -> None:
        declared = manifest.declarations()
        for job, script in changed_kind.PLAN_READERS.items():
            with self.subTest(job):
                self.assertEqual(script, declared[job][0].script)
                self.assertTrue((ROOT / script).is_file(), script)

    def test_every_file_a_plan_reader_or_plan_test_reaches_feeds_its_job(self) -> None:
        # the closure here also follows each hartlib.root.use("<folder>") the files make, so a module reached through a
        # folder that PLAN_IMPORT_ROOTS lacks fails this test, not only the ones known today
        rows = [*changed_kind.PLAN_READERS.items(), *((changed_kind.PLAN_TEST_JOB, t) for t in changed_kind.PLAN_TESTS)]
        for job, script in rows:
            closure = sorted(wide_closure(script))
            self.assertTrue(closure, script)
            hits = {(h.path, h.job) for h in changed_kind.private_reads(closure)}
            for f in closure:
                with self.subTest(job=job, script=script, file=f):
                    self.assertIn((f, job), hits)

    def test_every_path_a_plan_reader_declares_feeds_its_job(self) -> None:
        declared = manifest.declarations()
        for job in changed_kind.PLAN_READERS:
            patterns = declared[job][0].patterns
            self.assertTrue(patterns, job)
            for pat in patterns:
                paths = sorted(p.relative_to(ROOT).as_posix() for p in ROOT.glob(pat)) if set("*?[") & set(pat) else []
                for path in [pat, *paths]:
                    with self.subTest(job=job, path=path):
                        self.assertIn(job, jobs(path))


class ImportClosure(unittest.TestCase):
    def test_the_closure_follows_imports_and_leaves_out_what_is_not_in_the_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel, text in (
                ("tools/plan.py", "import os\nimport helper\nfrom hartlib import facts\n"),
                ("tools/helper.py", "import importlib\nm = importlib.import_module('deep')\n"),
                ("tools/deep.py", "X = 1\n"),
                ("tools/hartlib/src/hartlib/__init__.py", ""),
                ("tools/hartlib/src/hartlib/facts.py", "from . import names\n"),
                ("tools/hartlib/src/hartlib/names.py", "import yaml\n"),
                ("tools/unrelated.py", "import deep\n"),
            ):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text)
            self.assertEqual(
                {
                    "tools/helper.py",
                    "tools/deep.py",
                    "tools/hartlib/src/hartlib/__init__.py",
                    "tools/hartlib/src/hartlib/facts.py",
                    "tools/hartlib/src/hartlib/names.py",
                },
                changed_kind.import_closure("tools/plan.py", root),
            )

    def test_a_file_written_after_a_call_is_seen_by_the_next(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("import b\nimport pkg.c\n")
            self.assertEqual(set(), changed_kind.import_closure("a.py", root))
            (root / "b.py").write_text("")
            self.assertEqual({"b.py"}, changed_kind.import_closure("a.py", root))
            (root / "pkg").mkdir()
            (root / "pkg/c.py").write_text("")
            (root / "d.py").write_text("")
            (root / "b.py").write_text("import d\n")
            self.assertEqual({"b.py", "d.py", "pkg/c.py"}, changed_kind.import_closure("a.py", root))
            (root / "d.py").unlink()
            self.assertEqual({"b.py", "pkg/c.py"}, changed_kind.import_closure("a.py", root))

    def test_an_import_in_any_block_is_followed(self) -> None:
        blocks = (
            "def f():\n    import m\n",
            "class A:\n    async def f(self):\n        import m\n",
            "try:\n    pass\nexcept OSError:\n    import m\n",
            "try:\n    pass\nexcept* OSError:\n    import m\n",
            "try:\n    pass\nfinally:\n    import m\n",
            "for x in ():\n    pass\nelse:\n    import m\n",
            "match 1:\n    case 1:\n        with open('x'):\n            import m\n",
            "import importlib\nf = lambda: importlib.import_module('m')\n",
            "import importlib\nimportlib.import_\N{FULLWIDTH LATIN SMALL LETTER M}odule('m')\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "m.py").write_text("")
            for n, text in enumerate(blocks):
                with self.subTest(text):
                    (root / f"t{n}.py").write_text(text)
                    self.assertEqual({"m.py"}, changed_kind.import_closure(f"t{n}.py", root))


class NulSeparatedStdin(unittest.TestCase):
    SCRIPT = ROOT / "factory" / "ci" / "changed_kind.py"

    def run_cli(self, *args: str, stdin: str) -> str:
        return subprocess.run(
            [sys.executable, str(self.SCRIPT), *args],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        ).stdout.strip()

    def test_a_name_with_u202f_is_a_plain_path_with_z(self) -> None:
        # git diff -z prints the name as it is; without -z git would quote it and the verdict would be full
        name = "docs/Screenshot 12.52.19\u202fAM.md"
        self.assertEqual(
            "docs: 2 changed paths, all Markdown docs", self.run_cli("-z", "--why", stdin=f"{name}\0wiki/a.md\0")
        )
        self.assertEqual("full", self.run_cli(stdin='"docs/Screenshot 12.52.19\\342\\200\\257AM.md"\n'))

    def test_z_goes_without_git(self) -> None:
        done = subprocess.run([sys.executable, str(self.SCRIPT), "--git", "-z"], capture_output=True, text=True)
        self.assertEqual(2, done.returncode)
        self.assertIn("go without --git", done.stderr)


if __name__ == "__main__":
    unittest.main()
