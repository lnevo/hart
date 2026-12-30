# why: which test files make ready picks for a change (factory/ship_tests.py), in a scratch repo

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from repo_template import git, plain_repo, shared

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory", "factory/repo", "factory/pipeline")
import ship_tests  # noqa: E402

FILES = {
    "factory/ci/unit_folders.csv": "folder,job\npkg/tests,unit-pkg\n",
    "pkg/deep.py": "X = 1\n",
    "pkg/lib.py": "import deep\n",
    "pkg/run.sh": "exit 0\n",
    "pkg/notes.md": "notes\n",
    "pkg/tool": "a program with no extension\n",
    "pkg/tests/helper.py": 'RUN, TOOL = "pkg/run.sh", "pkg/tool"\n',
    "pkg/tests/test_deep.py": "from deep import X\n",
    "pkg/tests/test_lib.py": "import lib\n",
    "pkg/tests/test_run.py": '"""Not a use: pkg/deep.py"""\nimport helper\nNOTES = "notes.md"\n',
}


class DirectTests(unittest.TestCase):
    def picked(self, edits: dict[str, str | None]) -> list[str]:
        repo = shared(plain_repo).fresh() / "repo"
        for change in (FILES, edits):
            for name, text in change.items():
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                if text is None:
                    (repo / name).unlink()
                else:
                    (repo / name).write_text(text, encoding="utf-8")
            git("add", "-A", cwd=repo)
            git("commit", "-qm", "change", cwd=repo)
        _, tests = ship_tests.direct_tests(repo, git("rev-parse", "HEAD~1", cwd=repo))
        return [Path(t).stem.removeprefix("test_") for t in tests]

    def test_a_change_picks_the_tests_that_use_it_directly(self) -> None:
        for edits, want in (
            ({"pkg/deep.py": "X = 2\n"}, ["deep"]),
            ({"pkg/deep.py": None}, ["deep"]),
            ({"pkg/run.sh": "exit 1\n"}, ["run"]),
            ({"pkg/tool": "changed\n"}, ["run"]),
            ({"pkg/notes.md": "other\n"}, []),
            ({"pkg/tests/test_new.py": "", "pkg/tests/test_lib.py": None}, ["new"]),
        ):
            with self.subTest(edits):
                self.assertEqual(self.picked(edits), want)

    def test_every_chosen_test_runs_and_a_failure_names_the_missing_submodule_and_ops_venv(self) -> None:
        repo, ran = Path(self.enterContext(tempfile.TemporaryDirectory())), []

        def fail(argv: list[str], **_: object) -> subprocess.CompletedProcess:
            ran.append(argv[2:])
            return subprocess.CompletedProcess(argv, 1)

        plain, ops = ["a/tests/test_a.py"], ["a/tests/test_a.py", "ops/hart-ops/tests/test_b.py"]
        for tests, venv_named in ((plain, False), (ops, True)):
            with (
                self.subTest(tests),
                mock.patch.object(ship_tests, "direct_tests", return_value=(None, tests)),
                mock.patch.object(ship_tests.subprocess, "run", fail),
            ):
                with self.assertRaisesRegex(ship_tests.ShipError, "model-railroad-skills is missing here") as caught:
                    ship_tests.unit_tests(repo, "base", lambda: None)
                self.assertEqual(ran[-1], tests)
                self.assertEqual("ops/hart-ops/.venv is missing here" in str(caught.exception), venv_named)


if __name__ == "__main__":
    unittest.main()
