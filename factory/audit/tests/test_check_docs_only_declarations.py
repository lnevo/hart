from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit", "factory/ci")
import changed_kind  # noqa: E402

hartlib.root.use("jmri/build/schematic")
from test_check_docs_only import FIELD_MASTER, ROOT, _glob  # noqa: E402


class RealDeclarations(unittest.TestCase):
    # why: Example paths against the repo's own checks.toml, stamp declarations, live_paths.txt and map.

    d: changed_kind.Declarations

    @classmethod
    def setUpClass(cls) -> None:
        cls.d = changed_kind.load_declarations()

    def why(self, paths: list[str]) -> changed_kind.Verdict:
        return changed_kind.verdict(paths, load=lambda _root: self.d)

    def test_each_example_is_full_with_its_reason(self) -> None:
        for paths, reason in (
            (["www/data/crew.json"], "is written by"),  # a built www/data JSON
            (["www/data/site.json"], "is read by check.sh job portal"),  # a hand-kept one the site build reads
            ([FIELD_MASTER], "is under jmri/"),  # a CSV master
            (["tools/hosts/pi/settings.json"], "ships to the layout hosts"),  # under a live_paths.txt folder
            (["tools/hosts/live_paths.txt"], "may be read by unit-"),  # the list itself: tests read it
            (["factory/ci/changed_kind.py"], "is code or configuration (.py)"),
            (["factory/pipeline/checks.toml"], "is code or configuration (.toml)"),
            (["factory/mk/work.mk"], "is code or configuration (.mk)"),
            (["wiki/a.md", "media/photo.jpg"], "is not a data file"),
            (["notes/x.txt"], "is in no box of"),
        ):
            with self.subTest(paths):
                v = self.why(paths)
                self.assertEqual("full", v.kind, v.why)
                self.assertIn(reason, v.why)
                self.assertEqual((), v.jobs)

    def test_static_jobs_are_make_static_s(self) -> None:
        lines = subprocess.run(
            [sys.executable, str(ROOT / "factory/pipeline/manifest.py"), "jobs", "check", "--group", "static"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        want = [ln.split()[0] for ln in lines if not ln.startswith("panels-")]
        self.assertEqual(want, list(self.d.static))

    def test_public_text_reads_everything_and_is_on_the_docs_path(self) -> None:
        self.assertTrue(self.d.jobs["public-text"].on_light_path)
        self.assertIn("**/*", self.d.jobs["public-text"].patterns)
        self.assertFalse(self.d.jobs["portal"].on_light_path)
        self.assertFalse(self.d.jobs["mypy"].on_light_path)

    def test_unit_declarations_match_as_make_panels_matches_them(self) -> None:
        # the unit jobs' patterns go through manifest.covers here; on plain repo paths it must agree with
        # docs_unit_tests.glob_match, on every declared pattern
        paths = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True
        ).stdout.splitlines()
        paths += [".claude/skills/x/SKILL.md", "a.md", "x/y/z.md", "AGENTS.md.bak"]
        plain = [p for p in paths if changed_kind.plain(p) == p]
        pats = sorted({pat for v in self.d.units.values() for pat in v})
        self.assertTrue(pats)
        differ = [(pat, p) for pat in pats for p in plain if self.d.covers(pat, p) != _glob(p, pat)]
        self.assertEqual([], differ[:5])


class StandIns(unittest.TestCase):
    # why: The light rules one at a time, on declarations made up for the test.

    def decl(self, **over) -> changed_kind.Declarations:
        base = dict(
            jobs={
                "lint": changed_kind.JobDecl(("data/a.csv",), True),
                "panels-x": changed_kind.JobDecl(("data/a.csv",), True),
                "public-text": changed_kind.JobDecl(("**/*",), True),
                "portal": changed_kind.JobDecl(("site/**",), False),
            },
            static=("lint", "other"),
            units={"unit-guards": ("tools/**/*",)},
            live=("ship",),
            nodes=[
                {"id": "data", "path": "data", "kind": "structured"},
                {"id": "site", "path": "site", "kind": "output"},
                {"id": "built.csv", "path": "built.csv", "kind": "output"},
                {"id": "make.py", "path": "make.py", "kind": "generator"},
                {"id": "ship", "path": "ship", "kind": "structured"},
                {"id": "tools", "path": "tools", "kind": "unstructured"},
            ],
            edges=[
                {"from": "make.py", "to": "built.csv"},
                {"from": "data", "to": "make.py"},
                {"from": "make.py", "to": "data", "side": "pointer"},
            ],
            covers=_covers,
        )
        base.update(over)
        return changed_kind.Declarations(**base)

    def test_a_data_file_only_static_checks_read_is_light_and_runs_its_panels_job(self) -> None:
        v = changed_kind.verdict(["data/a.csv", "wiki/x.md"], load=lambda _r: self.decl())
        self.assertEqual("light", v.kind, v.why)
        self.assertEqual(("lint", "other", "panels-x"), v.jobs)

    def test_each_rule_makes_it_full(self) -> None:
        for path, reason in (
            ("ship/a.json", "ships to the layout hosts"),
            ("built.csv", "is written by make.py"),
            ("site/a.json", "is read by check.sh job portal"),
            ("tools/a.json", "unit-guards"),
            ("elsewhere/a.json", "is in no box of"),
        ):
            with self.subTest(path):
                v = changed_kind.verdict([path], load=lambda _r: self.decl())
                self.assertEqual("full", v.kind)
                self.assertIn(reason, v.why)

    def test_declarations_that_cannot_be_read_make_it_full(self) -> None:
        def broken(_root):
            raise ValueError("no manifest")

        v = changed_kind.verdict(["data/a.csv"], load=broken)
        self.assertEqual(("full", "the declarations cannot be read (ValueError: no manifest)"), (v.kind, v.why))

    def test_code_is_full_before_any_declaration_is_read(self) -> None:
        def never(_root):
            raise AssertionError("read")

        self.assertEqual("full", changed_kind.verdict(["data/a.py"], load=never).kind)


def _covers(pattern: str, path: str) -> bool:
    with mock.patch.object(sys, "path", list(sys.path)):
        hartlib.root.use("factory/pipeline")
        import manifest
    return manifest.covers(pattern, path)


class PipelineMap(unittest.TestCase):
    # why: The map is derived at run time from factory/pipeline/map/ (ADR-037, 2026-11-29 amendment): its declarations are
    # why: full, but for the Start presets alone, which are light with the map check; agent docs stay docs, since no
    # why: committed lane changes beside them.

    d: changed_kind.Declarations

    @classmethod
    def setUpClass(cls) -> None:
        cls.d = changed_kind.load_declarations()

    def verdict(self, *paths: str) -> changed_kind.Verdict:
        return changed_kind.verdict(list(paths), load=lambda _r: self.d)

    def test_start_menu_presets_only_is_light_and_runs_the_map_check(self) -> None:
        v = self.verdict(changed_kind.PRESETS)
        self.assertEqual("light", v.kind, v.why)
        self.assertIn("pipeline-map", v.jobs)
        self.assertEqual(self.d.static, v.jobs[: len(self.d.static)])
        self.assertIn(changed_kind.PRESETS, v.why)

    def test_presets_with_docs_are_light_and_with_code_full(self) -> None:
        self.assertEqual("light", self.verdict(changed_kind.PRESETS, "wiki/a.md").kind)
        self.assertEqual(
            "full: tools/x.py is code or configuration (.py)", self.verdict(changed_kind.PRESETS, "tools/x.py").line
        )

    def test_a_lane_or_the_lanes_file_is_full(self) -> None:
        for p in ("factory/pipeline/map/layout.toml", "factory/pipeline/map/domains.toml"):
            with self.subTest(p):
                self.assertEqual(f"full: {p} is code or configuration (.toml)", self.verdict(p).line)

    def test_an_agent_doc_edit_alone_is_docs(self) -> None:
        self.assertEqual("docs", self.verdict(".claude/skills/coordinate/SKILL.md", "AGENTS.md").kind)

    def test_a_data_file_a_generator_writes_is_full_and_names_the_writer(self) -> None:
        v = self.verdict("www/data/crew.json")
        self.assertEqual("full", v.kind)
        self.assertIn("is written by", v.why)

    def test_a_data_file_in_no_box_is_full(self) -> None:
        v = self.verdict("nowhere/new.csv")
        self.assertEqual(
            f"full: nowhere/new.csv is in no box of {changed_kind.MAP}, so whether a build writes it is unknown", v.line
        )

    def test_the_old_graph_file_is_full(self) -> None:
        # why: A branch from before the amendment that still edits it gets the full checks (and the map check's refusal of a
        # why: tracked copy).
        self.assertEqual("full", self.verdict("docs/pipeline-map/pipeline_map.json").kind)


class LightCli(unittest.TestCase):
    SCRIPT = ROOT / "factory/ci/changed_kind.py"

    def cli(self, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(self.SCRIPT), *args], input=stdin, capture_output=True, text=True, timeout=60
        )

    def test_why_and_jobs(self) -> None:
        done = self.cli("--why", stdin="tools/x.py\n")
        self.assertEqual("full: tools/x.py is code or configuration (.py)\n", done.stdout)
        done = self.cli("--jobs", stdin="tools/x.py\n")
        self.assertEqual(1, done.returncode)
        self.assertIn("not a light change: full: tools/x.py", done.stderr)
        self.assertEqual("", done.stdout)

    def test_usage_errors(self) -> None:
        for args in (("--git", "--compare", "HEAD"), ("--git", "--why"), ("--compare", "-x")):
            with self.subTest(args):
                done = self.cli(*args)
                self.assertEqual(2, done.returncode)
                self.assertNotIn("Traceback", done.stderr)
