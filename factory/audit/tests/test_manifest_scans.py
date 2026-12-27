"""The scanners' declarations in factory/pipeline/checks.toml (ADR-037 stage 4c): a check that walks a folder by design
declares the files it reads as quiet_inputs globs, and each list is the script's own scan list (its SCAN_GLOBS, or what
it lists), so the trace audit's cover for a scanner is exactly what the scanner reads and no wider. Also the loader's
rules for those globs, and that git's glob pathspecs, which the scripts list with, match what the manifest's globs
match."""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit", "factory/pipeline", "factory/agent", "tools/hosts/remote")
import build_remote_profile as brp  # noqa: E402
import snapshot_golden as G  # noqa: E402
import snapshot_outputs as S  # noqa: E402
from hartlib.layout import level_masts  # noqa: E402
from hartlib.core import paths  # noqa: E402


def load(name: str, rel: str):
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, ROOT / rel)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module  # the manifest's dataclasses look their module up while the class is made
        spec.loader.exec_module(module)
    return sys.modules[name]


M = load("pipeline_manifest", "factory/pipeline/manifest.py")
REPO = M.repo()
STEPS = {s.name: s for s in M.load(where=REPO)}

# job -> the script's scan list, as repo globs
SCANS = {
    "public-text": lambda: load("check_public_text", "factory/audit/check_public_text.py").SCAN_GLOBS,
    "name-copies": lambda: load("check_name_copies", "factory/audit/check_name_copies.py").SCAN_GLOBS,
    "data-readers": lambda: load("check_data_readers", "factory/audit/check_data_readers.py").SCAN_GLOBS,
    "data-schemas": lambda: load("check_data", "factory/repo/check_data.py").SCAN_GLOBS,
    "retired-paths": lambda: load("check_retired_paths", "factory/audit/check_retired_paths.py").SCAN_GLOBS,
    "action-pins": lambda: load("check_action_pins", "factory/audit/check_action_pins.py").SCAN_GLOBS,
    "hartlib-not-installed": lambda: (
        load("check_hartlib_not_installed", "factory/audit/check_hartlib_not_installed.py").SCAN_GLOBS
    ),
}
# the steps whose pages the site build makes, in the order the portal step lists their reads
PORTAL_PAGES = (
    "tables-browser",
    "repo-guide",
    "jmri-additions",
    "layout-index",
    "layout-index-cats",
    "wiring-json",
)
# what the site's data names outside www/ and the build copies in (prepare_site._vendor_logo, MIRROR_PREFIXES)
PORTAL_VENDORED = ("ops/hart-ops/operator_logos/**", "external/sts-docker-data/Rolling Stock photos/*.jpg")
# what the site build's own views read that no step in PORTAL_PAGES declares (site_views: the LCOS mast sheets,
# docs/wiring/scripts/lcos_head_rules.py, read masts.csv, the SML snapshot and the staging plan)
PORTAL_VIEWS = tuple(
    p.relative_to(paths.REPO_ROOT).as_posix()
    for p in (level_masts.PATH, level_masts.SML_SNAPSHOT, paths.REPO_ROOT / "docs/wiring/lcos-staging-plan.json")
) + (
    # why: the rule page's data (site_views) and the counts on behind/agents.html (agents_page)
    "wiki/rulings.toml",
    "archive/rulings-withdrawn.toml",
    ".claude/agents/*.md",
    ".claude/skills/*/SKILL.md",
    ".claude/commands/done.md",
    ".claude/workflows/*.js",
    ".claude/settings.json",
    "factory/pipeline/checks.toml",
    "factory/ci/guards.sh",
)


# what each golden step reads of PORTAL_VIEWS: site_views.py builds the site data, prepare_site.py all of it
GOLDEN_VIEWS = {
    "site": PORTAL_VIEWS,
    "site-data": tuple(p for p in PORTAL_VIEWS if not p.startswith((".claude/", "factory/"))),
}
# the modules each golden step's script imports, check_rulings.py included, which the builders import when called
GOLDEN_SCRIPTS = {"site": "prepare_site", "site-data": "site_views"}
LOADED = """import sys, hartlib.root
hartlib.root.use("www/scripts", "factory/audit")
import {script}, check_rulings
files = (getattr(m, "__file__", None) or "" for m in list(sys.modules.values()))
print("\\n".join(sorted(f for f in files if f.startswith(str(hartlib.root.REPO_ROOT)))))
"""


def declared_scan(step, scan) -> set[str]:
    """What the step declares of a scan list: its quiet_inputs, and those of its drawn inputs that are in the list (an
    agent doc drawn as a box is not also quiet: the loader refuses a path in both)."""
    return set(step.quiet_inputs) | ({e.path for e in step.inputs} & set(scan))


def git_list(*globs: str) -> set[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", *(f":(glob){g}" for g in globs)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return {p for p in out.split("\0") if p}


class ScanListsTest(unittest.TestCase):
    def test_each_scanner_declares_its_own_scan_list(self) -> None:
        for job, scan in SCANS.items():
            with self.subTest(job=job):
                globs = scan()
                # a path in the manifest must match a tracked file, or be a map node marked local (a built page)
                live = {g for g in globs if REPO.matches_file(g) or g in REPO.local}
                self.assertEqual(
                    declared_scan(STEPS[job], globs),
                    live,
                    f"{job}: its quiet_inputs in factory/pipeline/checks.toml differ from its script's "
                    f"scan list (globs that match a tracked file)",
                )
                self.assertTrue(live, job)

    def test_only_public_text_and_retired_paths_read_the_whole_repo(self) -> None:
        whole = {name for name, s in STEPS.items() if set(s.quiet_inputs) & set(M.WHOLE_REPO)}
        self.assertEqual(whole, {"public-text", "retired-paths"})
        for name in whole:
            self.assertTrue(STEPS[name].reads_all, name)

    def test_the_scripts_list_what_their_globs_match(self) -> None:
        """The scripts list with git's :(glob) pathspecs; the manifest's globs must match the same files, or the
        equality above would not mean the audit covers what the script reads."""
        tracked = M.tracked_files()
        for job, scan in SCANS.items():
            for g in scan():
                with self.subTest(job=job, glob=g):
                    rx = M.glob_regex(g)
                    self.assertEqual({p for p in git_list(g) if p in tracked}, {p for p in tracked if rx.fullmatch(p)})

    def test_docs_index_reads_its_declared_folder(self) -> None:
        bdi = load("build_docs_index", "factory/repo/build_docs_index.py")
        self.assertIn(bdi.DOCS_DIR, {e.path for e in STEPS["docs-index"].inputs})

    def test_the_portal_declares_the_site_its_sources_and_the_pages_it_builds(self) -> None:
        published = json.loads((ROOT / "www/scripts/published-files.json").read_text(encoding="utf-8"))
        want = [
            "www/**",
            *sorted({f"{os.path.dirname(src)}/*{os.path.splitext(src)[1]}" for src in published.values()}),
            *PORTAL_VENDORED,
        ]
        for name in PORTAL_PAGES:
            s = STEPS[name]
            want += [p for p in (*(e.path for e in s.inputs), *s.quiet_inputs) if p not in want]
        want += [p for p in PORTAL_VIEWS if p not in want]
        want = [p for p in want if p == "www/**" or not M.covers("www/**", p)]
        drawn = {e.path for e in STEPS["portal"].inputs}
        self.assertEqual(list(STEPS["portal"].quiet_inputs), [p for p in want if p not in drawn])
        for src in published.values():
            self.assertTrue(any(M.covers(g, src) for g in STEPS["portal"].quiet_inputs), src)

    def test_the_portal_pages_are_the_ones_the_site_build_makes(self) -> None:
        # the site build imports the page fills itself and its built files' builders through site_views (ADR-036)
        sources = [
            (ROOT / f"www/scripts/{f}").read_text(encoding="utf-8") for f in ("prepare_site.py", "site_views.py")
        ]
        imported = {
            a.name
            for source in sources
            for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Import)
            for a in node.names
        }
        made = {
            name for name, s in STEPS.items() if s.script.startswith("www/scripts/") and Path(s.script).stem in imported
        }
        self.assertEqual(made, set(PORTAL_PAGES))


class GoldenInputsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.inputs = {s.name: s.inputs for s in S.contract_build(S.default_contract()).steps}

    def uncovered(self, step: str, files: set[str]) -> list[str]:
        return sorted(p for p in files if not G.covers(self.inputs[step], p))

    def test_each_golden_step_declares_the_portal_views_it_reads(self) -> None:
        for step, globs in GOLDEN_VIEWS.items():
            for g in globs:
                with self.subTest(step=step, glob=g):
                    files = git_list(g)
                    self.assertTrue(files, g)
                    self.assertEqual([], self.uncovered(step, files), f"add to the inputs of {step} in {S.GOLDEN_TOML}")

    def test_each_golden_step_declares_the_modules_it_loads(self) -> None:
        env = {**os.environ, "PYTHONPATH": str(ROOT / "tools/hartlib/src")}
        for step, script in GOLDEN_SCRIPTS.items():
            with self.subTest(step=step):
                code = [sys.executable, "-c", LOADED.format(script=script)]
                out = subprocess.run(code, cwd=ROOT, env=env, capture_output=True, text=True, check=True).stdout
                files = {Path(p).relative_to(ROOT).as_posix() for p in out.split("\n") if p} & git_list("**")
                self.assertIn("factory/audit/check_rulings.py", files)
                self.assertEqual([], self.uncovered(step, files), f"add to the inputs of {step} in {S.GOLDEN_TOML}")

    def test_the_remote_profile_zip_names_the_files_its_builder_reads(self) -> None:
        read: set[Path] = {Path(brp.__file__).resolve()}
        opened = Path.open

        def spy(path: Path, *args: Any, **kw: Any) -> Any:
            read.add(path)
            return opened(path, *args, **kw)

        with mock.patch.object(Path, "open", spy):
            brp.entries()
        files = {p.relative_to(ROOT).as_posix() for p in read}
        source = S.default_contract().kind_of("site/remote/HART_Remote_JMRI.zip").source
        self.assertEqual([], sorted(p for p in files if not G.covers(source, p)))
        self.assertEqual([], [g for g in source if not any(G.covers((g,), p) for p in files)])


TRACKED = {"tools/a.py", "data/x.csv", "data/sub/y.csv", "www/index.html"}


def refused(**fields) -> str:
    base = {
        "name": '"one"',
        "cmd": '["python3", "tools/a.py"]',
        **fields,
    }
    text = "[[step]]\n" + "".join(f"{k} = {v}\n" for k, v in base.items())
    try:
        M.parse(tomllib.loads(text), "t.toml", M.repo_from(TRACKED))
    except M.ManifestError as err:
        return str(err)
    return ""


class ScanGlobRulesTest(unittest.TestCase):
    def test_a_narrow_glob_that_matches_a_file_loads(self) -> None:
        self.assertEqual(refused(quiet_inputs='["data/**/*.csv", "www/*.html"]'), "")

    def test_a_glob_that_matches_nothing_or_only_folders_is_refused(self) -> None:
        self.assertIn(
            "quiet_inputs: data/*.txt names no tracked file or folder", refused(quiet_inputs='["data/*.txt"]')
        )
        self.assertIn("quiet_inputs: dat? matches tracked folders only, no file", refused(quiet_inputs='["dat?"]'))

    def test_the_whole_repo_needs_reads_all_and_reads_all_needs_it(self) -> None:
        for glob in (*M.WHOLE_REPO, "**/**", "*/**/*.*"):  # the last two name every file of TRACKED too
            with self.subTest(glob=glob):
                self.assertIn(f"quiet_inputs: {glob} is the whole repo", refused(quiet_inputs=f'["{glob}"]'))
                self.assertEqual(refused(quiet_inputs=f'["{glob}"]', reads_all='"every file"'), "")
        self.assertIn(
            "reads_all is set, so quiet_inputs must hold **/*",
            refused(quiet_inputs='["data/x.csv"]', reads_all='"every file"'),
        )
        self.assertIn("reads_all: must be a str with text", refused(quiet_inputs='["**/*"]', reads_all='""'))
        self.assertEqual(refused(quiet_inputs='["**/*.csv"]'), "")  # most of the files, not all: a scan glob


if __name__ == "__main__":
    unittest.main()
