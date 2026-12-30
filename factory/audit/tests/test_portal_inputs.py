"""factory/audit/portal_inputs.py: which changes make check.sh run the portal build check."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/audit")
import portal_inputs  # noqa: E402

# The site build (www/scripts/prepare_site.py) keeps its mirror list with its other shared settings.
COMMON = ROOT / "www/scripts/portal_common.py"


def _constant(path: Path, name: str):
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in {path}")


FOLDER = re.compile(r"[a-z][\w.-]*/[\w./-]+")


def _is_sys_path(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr == "path" and getattr(node.value, "id", None) == "sys"


def _path_args(node: ast.AST) -> list[ast.AST]:
    if isinstance(node, ast.Call):
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        if name == "use" or (
            name in ("insert", "append", "extend") and isinstance(func, ast.Attribute) and _is_sys_path(func.value)
        ):
            return list(node.args)
    if isinstance(node, ast.Assign) and any(
        _is_sys_path(t) or (isinstance(t, ast.Subscript) and _is_sys_path(t.value)) for t in node.targets
    ):
        return [node.value]
    return []


def _imported(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def path_folders_and_unlisted(root: Path, scripts: list[Path]) -> tuple[set[str], list[str]]:
    trees = {s: ast.parse(s.read_text(encoding="utf-8")) for s in scripts}
    folders = {
        c.value
        for tree in trees.values()
        for node in ast.walk(tree)
        for arg in _path_args(node)
        for c in ast.walk(arg)
        if isinstance(c, ast.Constant) and isinstance(c.value, str) and FOLDER.fullmatch(c.value)
    }
    outside = sorted(f for f in folders if not f"{f}/".startswith(portal_inputs.SITE_PREFIXES))
    missing = set()
    for script, tree in trees.items():
        for name in _imported(tree):
            if (root / "www/scripts" / f"{name}.py").is_file() or (root / "www/scripts" / name).is_dir():
                continue
            for folder in outside:
                for rel in (f"{folder}/{name}.py", f"{folder}/{name}/__init__.py"):
                    if (root / rel).is_file() and rel not in portal_inputs.SITE_TOOLS:
                        missing.add(f"{script.relative_to(root).as_posix()} imports {rel}")
    return folders, sorted(missing)


class SiteInputs(unittest.TestCase):
    def test_every_mirror_the_build_copies_from_is_a_site_input(self) -> None:
        # A new mirror folder in the site build must be added to SITE_PREFIXES, or check.sh would skip.
        for prefix in _constant(COMMON, "MIRROR_PREFIXES"):
            folder = prefix.removeprefix("../")
            self.assertTrue(folder.startswith(portal_inputs.SITE_PREFIXES), folder)

    def test_every_folder_the_site_scripts_import_from_is_a_site_input(self) -> None:
        # The build imports www/scripts and site package modules, which add repo folders to sys.path by literal path.
        scripts = [p for d in ("www/scripts", "jmri/build/site") for p in sorted((ROOT / d).glob("*.py"))]
        folders, missing = path_folders_and_unlisted(ROOT, scripts)
        self.assertIn("ops/hart-ops/card_pipeline", folders)
        self.assertIn("tools/hartlib/src", folders)
        self.assertIn("docs/wiring/scripts", folders)
        self.assertEqual([], missing)

    def test_a_sibling_of_a_site_tool_is_not_covered(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "factory/agent").mkdir(parents=True)
            for name in ("ux_facts", "ready"):
                (root / f"factory/agent/{name}.py").write_text("")
            script = root / "site.py"
            script.write_text(
                'import hartlib.root\nhartlib.root.use(\n    "www/scripts",\n    "factory/agent",\n)\n'
                "import ux_facts\nfrom ready import x\n"
            )
            folders, missing = path_folders_and_unlisted(root, [script])
        self.assertEqual({"www/scripts", "factory/agent"}, folders)
        self.assertEqual(["site.py imports factory/agent/ready.py"], missing)

    def test_manifest_sources_count_wherever_they_live(self) -> None:
        sources = portal_inputs.manifest_sources(ROOT)
        self.assertTrue(sources)
        outside = sorted(s for s in sources if not s.startswith(portal_inputs.SITE_PREFIXES))
        self.assertTrue(outside, "expected manifest sources outside the prefixes (jmri/)")
        self.assertEqual([outside[0]], portal_inputs.site_inputs([outside[0]], sources))

    def test_the_site_tools_are_site_inputs(self) -> None:
        for path in portal_inputs.SITE_TOOLS:
            self.assertTrue((ROOT / path).is_file(), path)
            self.assertEqual([path], portal_inputs.site_inputs([path], set()))

    def test_every_renderer_part_is_a_site_input(self) -> None:
        # the schematic PNG on the site is drawn by render_le_layout.py and the parts it imports
        parts = [
            "jmri/layouts/hart/scripts/render_le_layout.py",
            "jmri/layouts/hart/scripts/render_le_geometry.py",
            "jmri/layouts/hart/scripts/render_le_draw.py",
        ]
        self.assertEqual(parts, portal_inputs.site_inputs(parts, set()))
        for path in parts:
            self.assertTrue((ROOT / path).is_file(), path)
        self.assertEqual(
            [], portal_inputs.site_inputs(["jmri/layouts/hart/scripts/tests/test_render_le_layout.py"], set())
        )

    def test_a_tables_or_cats_change_is_not_a_site_input(self) -> None:
        paths = ["jmri/layouts/hart/output/tables.xml", "cats/scripts/digicon_trace.py", "factory/check.sh"]
        self.assertEqual([], portal_inputs.site_inputs(paths, set()))
        # a merge of the same change does deploy the site (D1222-2def): the deployed pages read the tables file
        merged = [*paths, "www/scripts/tests/test_x.py", "docs/benchwork/helix/notes.md"]
        self.assertEqual([paths[0]], portal_inputs.deploy_inputs(ROOT, merged))

    def test_the_industry_master_and_waybill_list_deploy_the_site(self) -> None:
        # the site's industries.json is built from them
        paths = ["ops/hart-ops/data/industries.csv", "ops/hart-ops/data/HART_Spot_Waybills.csv"]
        for path in paths:
            self.assertTrue((ROOT / path).is_file(), path)
        merged = [*paths, "ops/hart-ops/data/spot_assignments.csv"]
        self.assertEqual(paths, portal_inputs.deploy_inputs(ROOT, merged))
        # the System Map page lists the agents and the skills
        listed = [".claude/agents/data-lane.md", ".claude/skills/coordinate/SKILL.md"]
        merged = [*listed, ".claude/skills/coordinate/merging.md"]
        self.assertEqual(listed, portal_inputs.deploy_inputs(ROOT, merged))


class ChangedFiles(unittest.TestCase):
    def git(self, repo: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)

    def init(self, repo: Path) -> None:
        self.git(repo, "init", "-q", "-b", "main")
        self.git(repo, "config", "user.email", "test@example.invalid")
        self.git(repo, "config", "user.name", "test")

    def commit(self, repo: Path, message: str) -> None:
        self.git(repo, "add", ".")
        self.git(repo, "commit", "-qm", message)

    def test_committed_unstaged_and_untracked_changes_all_count(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            self.init(repo)
            (repo / "a.txt").write_text("a")
            (repo / "b.txt").write_text("b")
            self.commit(repo, "base")
            self.git(repo, "branch", "base")
            (repo / "www").mkdir()
            (repo / "www/page.html").write_text("x")
            self.commit(repo, "site")
            (repo / "a.txt").write_text("changed")
            (repo / "new.txt").write_text("new")
            self.assertEqual(["a.txt", "new.txt", "www/page.html"], portal_inputs.changed_files(repo, "base"))

    def test_a_rename_counts_under_both_paths(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            self.init(repo)
            (repo / "www").mkdir()
            (repo / "www/data.json").write_text('{"a": 1}\n' * 20)
            self.commit(repo, "base")
            self.git(repo, "branch", "base")
            (repo / "tools").mkdir()
            self.git(repo, "mv", "www/data.json", "tools/data.json")
            self.commit(repo, "move")
            self.assertEqual(["tools/data.json", "www/data.json"], portal_inputs.changed_files(repo, "base"))

    def test_a_name_outside_ascii_is_read_as_the_file_is_named(self) -> None:
        # a U+202F (narrow no-break space) in a name, as macOS screenshots have: git quotes it unless read with -z
        odd = "docs/Shot 12.52.19 AM.md"
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            self.init(repo)
            self.git(repo, "config", "core.quotePath", "true")
            (repo / "docs").mkdir()
            (repo / "docs/a.md").write_text("a")
            self.commit(repo, "base")
            self.git(repo, "branch", "base")
            (repo / odd).write_text("committed")
            self.commit(repo, "odd name")
            (repo / "docs/new one.md").write_text("untracked")
            self.assertEqual([odd, "docs/new one.md"], portal_inputs.changed_files(repo, "base"))

    def test_a_crash_runs_the_check_and_only_no_change_skips_it(self) -> None:
        text = (ROOT / "factory/check.sh").read_text(encoding="utf-8")
        self.assertIn('"$portal_rc" -eq 3', text)
        self.assertEqual(3, portal_inputs.NO_CHANGE)

    def test_no_merge_base_means_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            self.git(Path(d), "init", "-q")
            with self.assertRaisesRegex(portal_inputs.ChangedFilesError, "no merge base with origin/main"):
                portal_inputs.changed_files(Path(d), "origin/main")

    def test_git_that_cannot_run_is_a_changed_files_error(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(portal_inputs.ChangedFilesError, "no merge base"):
                portal_inputs.changed_files(Path(d) / "nowhere", "origin/main")

    def test_a_git_exit_names_its_last_error_line_and_a_missing_git_is_could_not_run(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(portal_inputs.ChangedFilesError, r"^git rev-parse HEAD failed: .*not a git"):
                portal_inputs.git_lines(Path(d), "rev-parse", "HEAD")
        err = FileNotFoundError("git")
        with mock.patch.object(subprocess, "run", side_effect=err):
            with self.assertRaisesRegex(portal_inputs.GitCouldNotRun, "^git ls-files could not run: git$") as caught:
                portal_inputs.git_paths(ROOT, "ls-files")
        self.assertIs(caught.exception.__cause__, err)


if __name__ == "__main__":
    unittest.main()
