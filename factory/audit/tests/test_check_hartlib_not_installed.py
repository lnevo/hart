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
spec = importlib.util.spec_from_file_location(
    "check_hartlib_not_installed", ROOT / "factory/audit/check_hartlib_not_installed.py"
)
assert spec is not None and spec.loader is not None
CHECK = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CHECK)


class RequirementsTest(unittest.TestCase):
    def test_editable_path_and_named_installs_fail(self) -> None:
        text = "ruff==0.8.0\n-e tools/hartlib\n./tools/hartlib\nHartLib>=0.1  # pinned\n--editable=../tools/hartlib\n"
        self.assertEqual(
            CHECK.problems("requirements.txt", text),
            ["-e tools/hartlib", "./tools/hartlib", "HartLib>=0.1", "--editable=../tools/hartlib"],
        )

    def test_third_party_pins_and_comments_pass(self) -> None:
        text = "# hartlib is not installed here\nruff==0.8.0  # not hartlib\nmypy==1.13\n"
        self.assertEqual(CHECK.problems("ops/hart-ops/requirements-test.txt", text), [])

    def test_setup_py_and_pth_lines_fail(self) -> None:
        self.assertEqual(len(CHECK.problems("setup.py", 'setup(install_requires=["hartlib"])\n')), 1)
        self.assertEqual(CHECK.problems("x.pth", "/repo/tools/hartlib/src\n"), ["/repo/tools/hartlib/src"])


class PyprojectTest(unittest.TestCase):
    def test_uv_workspace_source_and_member_fail(self) -> None:
        text = (
            '[project]\nname = "hart-repo"\ndependencies = ["ruff==0.8.0", "hartlib"]\n'
            "[tool.uv.sources]\nhartlib = { workspace = true }\n"
            '[tool.uv.workspace]\nmembers = ["tools/hartlib", "ops/hart-ops"]\n'
        )
        self.assertEqual(
            CHECK.problems("pyproject.toml", text),
            ["project.dependencies: hartlib", "tool.uv.sources: hartlib", "tool.uv.workspace.members: tools/hartlib"],
        )

    def test_a_member_glob_that_takes_in_tools_hartlib_fails_unless_excluded(self) -> None:
        glob = '[tool.uv.workspace]\nmembers = ["tools/*"]\n'
        self.assertEqual(CHECK.problems("pyproject.toml", glob), ["tool.uv.workspace.members: tools/*"])
        self.assertEqual(CHECK.problems("pyproject.toml", glob + 'exclude = ["tools/hartlib"]\n'), [])

    def test_an_exclude_inside_tools_hartlib_does_not_hide_the_member(self) -> None:
        text = '[tool.uv.workspace]\nmembers = ["tools/hartlib"]\nexclude = ["tools/hartlib/tests"]\n'
        self.assertEqual(CHECK.problems("pyproject.toml", text), ["tool.uv.workspace.members: tools/hartlib"])

    def test_paths_resolve_from_the_files_own_folder(self) -> None:
        near = '[tool.uv.sources]\nx = { path = "hartlib", editable = true }\n'
        self.assertEqual(CHECK.problems("tools/pyproject.toml", near), ["tool.uv.sources: x"])
        self.assertEqual(CHECK.problems("pyproject.toml", near), [])
        up = '[project]\ndependencies = ["shared @ file:../hartlib"]\n[tool.uv.workspace]\nmembers = ["../hartlib"]\n'
        self.assertEqual(len(CHECK.problems("tools/audit/pyproject.toml", up)), 2)

    def test_poetry_and_pdm_path_installs_fail(self) -> None:
        text = (
            '[tool.poetry.dependencies]\npython = "^3.11"\nlib = { path = "../tools/hartlib", develop = true }\n'
            '[tool.poetry.group.dev.dependencies]\nhartlib = "*"\n'
            '[tool.pdm.dev-dependencies]\ndev = ["-e file:///repo/tools/hartlib"]\n'
        )
        self.assertEqual(
            CHECK.problems("sub/pyproject.toml", text),
            [
                "tool.pdm.dev-dependencies.dev: -e file:///repo/tools/hartlib",
                "tool.poetry.dependencies: lib",
                "tool.poetry.group.dev.dependencies: hartlib",
            ],
        )

    def test_a_nested_project_reaching_up_to_tools_hartlib_fails(self) -> None:
        text = '[tool.uv.sources]\nshared = { path = "../../tools/hartlib", editable = true }\n'
        self.assertEqual(CHECK.problems("ops/hart-ops/pyproject.toml", text), ["tool.uv.sources: shared"])
        group = '[dependency-groups]\ndev = ["hartlib @ file:///repo/tools/hartlib"]\n'
        self.assertEqual(len(CHECK.problems("ops/hart-ops/pyproject.toml", group)), 1)

    def test_tool_settings_that_name_the_source_folder_pass(self) -> None:
        text = '[project]\nname = "x"\ndependencies = ["ruff"]\n[tool.mypy]\nmypy_path = "tools/hartlib/src"\n'
        self.assertEqual(CHECK.problems("pyproject.toml", text), [])

    def test_hartlibs_own_pyproject_passes(self) -> None:
        rel = "tools/hartlib/pyproject.toml"
        self.assertEqual(CHECK.problems(rel, (ROOT / rel).read_text(encoding="utf-8")), [])

    def test_a_lock_with_hartlib_fails_and_bad_toml_fails_closed(self) -> None:
        lock = 'version = 1\n[[package]]\nname = "ruff"\n[[package]]\nname = "hartlib"\n'
        self.assertEqual(CHECK.problems("uv.lock", lock), ["package hartlib"])
        self.assertEqual(len(CHECK.problems("pyproject.toml", "[project\n")), 1)


class MainTest(unittest.TestCase):
    def run_main(self, files: dict[str, str], delete: str = "") -> tuple[int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            subprocess.run(["git", "-C", tmp, "init", "-q"], check=True)
            for rel, body in files.items():
                (repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (repo / rel).write_text(body, encoding="utf-8")
            (repo / "untracked").mkdir()
            (repo / "untracked/requirements.txt").write_text("-e tools/hartlib\n", encoding="utf-8")
            subprocess.run(["git", "-C", tmp, "add", *files], check=True)
            if delete:
                (repo / delete).unlink()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = CHECK.main(repo)
            return code, out.getvalue()

    def test_an_editable_install_fails_naming_file_and_ruling(self) -> None:
        code, out = self.run_main({"requirements.txt": "ruff==0.8.0\n-e tools/hartlib\n"})
        self.assertEqual(code, 1)
        self.assertIn("requirements.txt: -e tools/hartlib", out)
        self.assertIn("tools/AGENTS.md", out)
        self.assertNotIn("untracked", out)

    def test_third_party_pins_pass(self) -> None:
        code, out = self.run_main(
            {
                "requirements.txt": "ruff==0.8.0\n",
                "ops/hart-ops/requirements-test.txt": "pytest==8\n",
                "tools/hartlib/pyproject.toml": (ROOT / "tools/hartlib/pyproject.toml").read_text(encoding="utf-8"),
            }
        )
        self.assertEqual(code, 0, out)
        self.assertIn("none of 3", out)

    def test_a_tracked_file_deleted_in_the_worktree_passes(self) -> None:
        files = {"requirements.txt": "ruff==0.8.0\n", "old/requirements.txt": "-e ../tools/hartlib\n"}
        code, out = self.run_main(files, delete="old/requirements.txt")
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
